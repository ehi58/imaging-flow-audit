"""The corrections stage: for every flag, the fix and who makes it.

It runs after the audit and the scorer, on the injected run. It never reads
`truth/`: it sees what a reviewer sees, the warehouse and the flags.

Three modes:

- **auto**   the pipeline applies the fix by itself and logs it. Only a safe
             data-mapping fix qualifies. Today that is E03 only.
- **draft**  the pipeline drafts the fix. A person approves it.
- **person** a person has to decide. The pipeline says what to check.

A fourth label, **cascade**, marks a flag that is the shadow of another one
(a member ID that no longer fits after a claim went to the wrong payer). It
gets no fix of its own; it says which fix clears it.

A fifth label, **held**, marks a draft that would write a value another open
flag questions: a member ID under E05, a payer's coverage under E06, an NPI
under E08, an accession under E01. Writing it would move the error, not fix
it. The draft waits, and its row names the flag to clear first.

The pipeline never changes a claim by itself: every claim fix is a draft.

Flags are grouped by ROOT CAUSE first. One bad member ID flags every claim
line of that resident, and a reviewer needs one row per cause, not per line.

The fixes are applied to COPIES, never to the generated files:

    <run>/corrected-auto/      auto fixes only
    <run>/corrected-approved/  auto fixes plus every draft, as if all approved

Then the extract and the audit run again on each copy, and the stage counts
what cleared, what is left, and what the fixes broke (which must be nothing).

A flag that is there after the fixes and was not there before is one of two
things. The stage can tell them apart without the truth table:

- **uncovered**  the rule did not check that record before the fix, and it
                 checks it after. A study filed under the wrong accession hides
                 its exam from E11; re-linking it lets E11 run. The fix did not
                 make the error. It let the rule see it.
- **created**    the rule checked the record before and passed it. The fix
                 broke it. The target is zero.

The scorer then checks each uncovered flag against the planted errors
(`audit.score_new_flags`). One that matches no plant is counted as created.

The fix logic is one function per rule id in FIXERS, so a rulebook can take it
over later.
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
import os
import re
import shutil
import warnings
from collections import Counter, defaultdict
from dataclasses import dataclass, field as dc_field
from datetime import date
from pathlib import Path
from typing import Callable

import duckdb
import pydicom

from flow import audit, ids
from flow import extract as extract_mod
from flow.claims import CHARGES

AUTO, DRAFT, HELD, PERSON, CASCADE = "auto", "draft", "held", "person", "cascade"
MODES = [AUTO, DRAFT, HELD, PERSON, CASCADE]
COPY_DIRS = ["registry", "dispatch", "claims", "hl7", "dicom", "fhir"]
COPIES = {"corrected-auto": {AUTO}, "corrected-approved": {AUTO, DRAFT}}
SAMPLE_ROWS_PER_RULE = 30
R0075_MODIFIER = {2: "UN", 3: "UP", 4: "UQ", 5: "UR"}

UNCOVERED, CREATED = "uncovered", "created"

# The records a rule reads, for the rules that read only some of them. The SQL
# runs on the audit database and repeats the rule's own entry conditions
# (dbt/tests/audit/). A rule with no entry here reads every record of its
# kind, so a new flag of it is never called uncovered: it counts as created.
CHECKED_SQL = {
    "E02": "select study_uid from main.int_exam_spine where study_uid is not null and ordered_laterality in ('L', 'R')",
    "E11": "select tc_claim_line_id, billed_hcpcs from main.int_exam_spine where study_uid is not null and tc_claim_line_id is not null",
}

COLUMNS = [
    "rule", "record_key", "mrn", "lines", "line_count", "what_is_wrong", "suggested_fix",
    "field", "before", "after", "mode", "who", "clears_with", "waits_for",
]


@dataclass
class Action:
    """One edit to one artifact. `kind` is dicom, claim or hl7_orderer."""

    kind: str
    target: str  # study folder, claim_line_id, or accession
    changes: dict[str, str]


@dataclass
class Cause:
    rule: str
    record_key: str
    mrn: str
    lines: list[str]
    what_is_wrong: str
    suggested_fix: str
    mode: str
    who: str
    field: str = ""
    before: str = ""
    after: str = ""
    clears_with: str = ""
    waits_for: str = ""  # for a held draft: the rule and root cause to clear first
    flags: set[str] = dc_field(default_factory=set)  # the raw flag keys this cause explains
    actions: list[Action] = dc_field(default_factory=list)

    def row(self) -> dict[str, str]:
        return {
            "rule": self.rule, "record_key": self.record_key, "mrn": self.mrn, "lines": " ".join(self.lines),
            "line_count": str(len(self.lines)), "what_is_wrong": self.what_is_wrong, "suggested_fix": self.suggested_fix,
            "field": self.field, "before": self.before, "after": self.after, "mode": self.mode, "who": self.who,
            "clears_with": self.clears_with, "waits_for": self.waits_for,
        }


# ---- reading ----------------------------------------------------------------------

def _rows(path: Path) -> list[dict[str, str]]:
    with Path(path).open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def read_flags(duckdb_path: Path) -> dict[str, set[str]]:
    """Raw record keys per rule, as the rules stored them."""
    con = duckdb.connect(str(duckdb_path), read_only=True)
    tables = {r[0] for r in con.execute(f"select table_name from information_schema.tables where table_schema = '{audit.FAILURE_SCHEMA}'").fetchall()}
    out: dict[str, set[str]] = {}
    for rule, test in audit.RULE_TEST.items():
        out[rule] = {r[0] for r in con.execute(f'select record_key from "{audit.FAILURE_SCHEMA}"."{test}"').fetchall()} if test in tables else set()
    con.close()
    return out


def read_checked(duckdb_path: Path) -> dict[str, set[str]]:
    """Record keys each rule in CHECKED_SQL read in this audit."""
    codes = {p["cpt"] for p in _rows(audit.VOCAB_DIR / "procedures.csv")}
    con = duckdb.connect(str(duckdb_path), read_only=True)
    out: dict[str, set[str]] = {}
    for rule, sql in CHECKED_SQL.items():
        rows = con.execute(sql).fetchall()
        out[rule] = {r[0] for r in rows if len(r) == 1 or r[1] in codes}  # E11 reads a line only when its code is in the vocabulary
    con.close()
    return out


def label_new_flag(rule: str, key: str, checked_before: dict[str, set[str]], checked_after: dict[str, set[str]]) -> str:
    """Uncovered: the rule did not read the record before the fix and reads it after. Anything else is created."""
    if rule in checked_before and key not in checked_before[rule] and key in checked_after.get(rule, set()):
        return UNCOVERED
    return CREATED


def new_flag_counts(new_flags: list[dict]) -> dict[str, int]:
    """Distinct records per label. A flag seen in both copies is one flag."""
    return {label: len({(n["rule"], n["record_key"]) for n in new_flags if n["label"] == label}) for label in (CREATED, UNCOVERED)}


@dataclass
class World:
    """The warehouse, indexed the ways the fixers need."""

    orders: dict[str, dict]            # accession -> order (control NW only)
    lines: dict[str, dict]             # claim_line_id -> line
    lines_by_claim: dict[str, list[dict]]
    lines_by_accession: dict[str, list[dict]]
    coverage: list[dict]
    providers: list[dict]
    studies: dict[str, dict]           # study_uid -> study
    studies_by_accession: dict[str, list[dict]]
    stops: dict[str, int]              # trip_id -> patients seen
    dispatch: set[tuple[str, str, str]]
    procedures: dict[str, dict]
    body_part_terms: set[str]
    reports: dict[str, dict]           # placer order number -> report
    payers: dict[str, dict]
    sla_hours: int
    flags: dict[str, set[str]]
    answers: dict[str, str]            # placer order number -> ORC-1 of the supplier's answer

    @classmethod
    def load(cls, wh: Path, flags: dict[str, set[str]], sla_hours: int) -> "World":
        orders = {o["accession"]: o for o in _rows(wh / "orders.csv") if o["control"] == "NW"}
        lines = {l["claim_line_id"]: l for l in _rows(wh / "claim_lines.csv")}
        by_claim: dict[str, list[dict]] = defaultdict(list)
        by_acc: dict[str, list[dict]] = defaultdict(list)
        for l in lines.values():
            by_claim[l["claim_id"]].append(l)
            if l["accession"]:
                by_acc[l["accession"]].append(l)
        studies: dict[str, dict] = {}
        for i in _rows(wh / "dicom_instances.csv"):
            s = studies.setdefault(i["study_uid"], {
                "study_uid": i["study_uid"], "folder": i["study_folder"], "accession": i["accession"], "patient_id": i["patient_id"],
                "study_date": i["study_datetime"][:10], "modality": i["modality"], "body_part": i["body_part_examined"],
                "tag_present": i["body_part_tag_present"] == "1", "laterality": i["laterality"], "image_laterality": i["image_laterality"], "instances": 0,
            })
            s["instances"] += 1
        s_by_acc: dict[str, list[dict]] = defaultdict(list)
        for s in studies.values():
            s_by_acc[s["accession"]].append(s)
        stops: dict[str, set[str]] = defaultdict(set)
        dispatch = set()
        for d in _rows(wh / "dispatch.csv"):
            stops[d["trip_id"]].add(d["mrn"])
            dispatch.add((d["trip_id"], d["mrn"], d["date"]))
        return cls(
            orders=orders, lines=lines, lines_by_claim=by_claim, lines_by_accession=by_acc, coverage=_rows(wh / "coverage.csv"),
            providers=_rows(wh / "providers.csv"), studies=studies, studies_by_accession=s_by_acc,
            stops={k: len(v) for k, v in stops.items()}, dispatch=dispatch,
            procedures={p["cpt"]: p for p in _rows(audit.VOCAB_DIR / "procedures.csv")},
            body_part_terms={t["term"] for t in _rows(audit.VOCAB_DIR / "body_part_terms.csv")},
            reports={r["placer_order_number"]: r for r in _rows(wh / "reports.csv")},
            payers={p["payer_id"]: p for p in _rows(audit.VOCAB_DIR / "payers.csv")}, sla_hours=sla_hours, flags=flags,
            answers={a["placer_order_number"]: a["ack_code"] for a in _rows(wh / "order_acks.csv")},
        )

    # -- small look-ups the fixers share --

    def coverage_in_force(self, mrn: str, dos: str, *, payer: str | None = None, priority: str | None = None) -> list[dict]:
        return [
            c for c in self.coverage
            if c["mrn"] == mrn and c["start_date"] <= dos <= c["end_date"]
            and (payer is None or c["payer_id"] == payer) and (priority is None or c["priority"] == priority)
        ]

    def expected_primary(self, mrn: str, dos: str) -> dict | None:
        rows = sorted(self.coverage_in_force(mrn, dos, priority="1"), key=lambda c: c["payer_id"])
        return rows[0] if rows else None  # the rule takes min(payer_id); so does the fix

    def member_id_ok(self, member_id: str, payer_id: str) -> bool:
        p = self.payers.get(payer_id)
        if not p:
            return False
        return ids.is_valid_member_id(member_id, ids.MemberIdScheme(p["member_id_prefix"], int(p["member_id_digits"])))

    def e07_claims(self) -> set[str]:
        return {self.lines[k]["claim_id"] for k in self.flags.get("E07", set()) if k in self.lines}


# ---- one fixer per rule -----------------------------------------------------------

def fix_e01(w: World) -> list[Cause]:
    matched = {s["accession"] for s in w.studies.values()}
    open_orders = [o for a, o in w.orders.items() if a not in matched]
    out = []
    for uid in sorted(w.flags["E01"]):
        s = w.studies[uid]
        cands = [o for o in open_orders if o["mrn"] == s["patient_id"] and o["scheduled_datetime"][:10] == s["study_date"] and o["modality"] == s["modality"]]
        wrong = f"The image carries accession {s['accession'] or '(blank)'}. No order for this resident has it."
        if len(cands) == 1:
            o = cands[0]
            out.append(Cause(
                "E01", uid, s["patient_id"], [uid], wrong,
                f"Re-link the study to order {o['accession']}. It is the one open order for this resident, date and modality.",
                DRAFT, "PACS administrator", "AccessionNumber", s["accession"], o["accession"], flags={uid},
                actions=[Action("dicom", s["folder"], {"AccessionNumber": o["accession"]})],
            ))
        else:
            out.append(Cause(
                "E01", uid, s["patient_id"], [uid], wrong,
                f"{len(cands)} open orders fit this resident, date and modality. A person picks the order.",
                PERSON, "PACS administrator", "AccessionNumber", s["accession"], "", flags={uid},
            ))
    return out


def fix_e02(w: World) -> list[Cause]:
    out = []
    for uid in sorted(w.flags["E02"]):
        s = w.studies[uid]
        o = w.orders.get(s["accession"], {})
        shown = s["image_laterality"] or s["laterality"] or "(blank)"
        if uid in w.flags.get("E01", set()):
            out.append(Cause("E02", uid, s["patient_id"], [uid], "The image carries another exam's accession, so its side is compared with the wrong order.",
                             "No fix of its own. It clears with E01.", CASCADE, "PACS administrator", clears_with="E01", flags={uid}))
            continue
        out.append(Cause(
            "E02", uid, s["patient_id"], [uid],
            f"The order says side {o.get('laterality') or '?'}. The image header says {shown}.",
            "Check the side marker on the image. Then correct the header or the order.",
            PERSON, "Lead technologist", "ImageLaterality", shown, "", flags={uid},
        ))
    return out


def fix_e03(w: World) -> list[Cause]:
    out = []
    for uid in sorted(w.flags["E03"]):
        s = w.studies[uid]
        o = w.orders.get(s["accession"])
        ordered = w.procedures[o["cpt"]]["body_part_examined"] if o and o["mrn"] == s["patient_id"] and o["cpt"] in w.procedures else None
        value = s["body_part"] if s["tag_present"] else None
        shown = "(tag absent)" if value is None else (value or "(empty)")
        act = lambda term: [Action("dicom", s["folder"], {"BodyPartExamined": term})]  # noqa: E731
        if value and value.upper() in w.body_part_terms and value != value.upper():
            out.append(Cause("E03", uid, s["patient_id"], [uid], f"BodyPartExamined is {shown}. The defined term is upper case.",
                             f"Write the term in upper case: {value.upper()}.", AUTO, "Pipeline, logged", "BodyPartExamined", shown, value.upper(), flags={uid}, actions=act(value.upper())))
        elif not value and ordered:
            out.append(Cause("E03", uid, s["patient_id"], [uid], f"BodyPartExamined is {shown}.",
                             f"Fill it from the ordered procedure: {ordered}.", AUTO, "Pipeline, logged", "BodyPartExamined", shown, ordered, flags={uid}, actions=act(ordered)))
        elif value and ordered:
            out.append(Cause("E03", uid, s["patient_id"], [uid], f"BodyPartExamined is {shown}. That is not a defined term.",
                             f"Replace it with the ordered procedure's term: {ordered}. The header had a value, so a person approves.",
                             DRAFT, "PACS administrator", "BodyPartExamined", shown, ordered, flags={uid}, actions=act(ordered)))
        else:
            out.append(Cause("E03", uid, s["patient_id"], [uid], f"BodyPartExamined is {shown}. No order matches this study.",
                             "Find the order first. Then set the body part.", PERSON, "PACS administrator", "BodyPartExamined", shown, "", flags={uid}))
    return out


def fix_e04(w: World) -> list[Cause]:
    out = []
    for uid in sorted(w.flags["E04"]):
        s = w.studies[uid]
        out.append(Cause(
            "E04", uid, s["patient_id"], [uid], f"This study has no order. Its accession is {s['accession'] or '(blank)'}.",
            "Find the order, or get one, before billing.", PERSON, "Order desk", "AccessionNumber", s["accession"], "", flags={uid},
        ))
    return out


def _cascade_of_e07(w: World, rule: str, keys: set[str]) -> tuple[list[Cause], set[str]]:
    """Flags on a claim that also went to the wrong payer: they clear with E07."""
    wrong_payer = w.e07_claims()
    by_claim: dict[str, list[str]] = defaultdict(list)
    for k in keys:
        if w.lines[k]["claim_id"] in wrong_payer:
            by_claim[w.lines[k]["claim_id"]].append(k)
    out = []
    for claim, ks in sorted(by_claim.items()):
        l = w.lines[ks[0]]
        out.append(Cause(
            rule, claim, l["mrn"], sorted(ks), f"The claim went to the wrong payer, so {'the member ID does' if rule == 'E05' else 'the coverage dates do'} not fit.",
            f"No fix of its own. It clears with E07 on claim {claim}.", CASCADE, "Biller", clears_with="E07", flags=set(ks),
        ))
    return out, {k for ks in by_claim.values() for k in ks}


def fix_e05(w: World) -> list[Cause]:
    keys = w.flags["E05"]
    out, done = _cascade_of_e07(w, "E05", keys)
    groups: dict[tuple[str, str], list[str]] = defaultdict(list)
    for k in keys - done:
        l = w.lines[k]
        groups[(l["payer_id"], l["member_id"])].append(k)
    for (payer, member), ks in sorted(groups.items()):
        ks = sorted(ks)
        mrns = sorted({w.lines[k]["mrn"] for k in ks})
        if len(mrns) > 1:
            out.append(Cause("E05", f"{payer}:{member}", " ".join(mrns), ks, f"{len(mrns)} residents carry member ID {member}.",
                             "Check each resident's card. One of them has the other's number.", PERSON, "Registration", "member_id", member, "", flags=set(ks)))
            continue
        mrn = mrns[0]
        on_file = {c["member_id"] for k in ks for c in w.coverage_in_force(mrn, w.lines[k]["date_of_service"], payer=payer)}
        good = [m for m in on_file if m != member and w.member_id_ok(m, payer)]
        if len(good) == 1:
            out.append(Cause("E05", f"{payer}:{member}", mrn, ks, f"Member ID {member} does not fit payer {payer}.",
                             f"Use the member ID from the coverage on file: {good[0]}.", DRAFT, "Biller", "member_id", member, good[0], flags=set(ks),
                             actions=[Action("claim", k, {"member_id": good[0]}) for k in ks]))
        else:
            out.append(Cause("E05", f"{payer}:{member}", mrn, ks, f"Member ID {member} does not fit payer {payer}. The coverage on file has no better one.",
                             "Check the resident's card, or run an eligibility check. Then fix the coverage on file.", PERSON, "Registration", "member_id", member, "", flags=set(ks)))
    return out


def fix_e06(w: World) -> list[Cause]:
    keys = w.flags["E06"]
    out, done = _cascade_of_e07(w, "E06", keys)
    groups: dict[tuple[str, str, str], list[str]] = defaultdict(list)
    for k in keys - done:
        l = w.lines[k]
        target = w.expected_primary(l["mrn"], l["date_of_service"])
        groups[(l["mrn"], l["payer_id"], target["payer_id"] if target else "")].append(k)
    for (mrn, payer, target), ks in sorted(groups.items()):
        ks = sorted(ks)
        dates = sorted({w.lines[k]["date_of_service"] for k in ks})
        span = dates[0] if len(dates) == 1 else f"{dates[0]} to {dates[-1]}"
        wrong = f"Payer {payer} had no coverage in force on {span}."
        if target and target != payer:
            acts = []
            for k in ks:
                c = w.expected_primary(mrn, w.lines[k]["date_of_service"])
                acts.append(Action("claim", k, {"payer_id": c["payer_id"], "member_id": c["member_id"]}))
            out.append(Cause("E06", f"{mrn}:{payer}", mrn, ks, wrong, f"Bill {target}. Its coverage covers the date of service.",
                             DRAFT, "Biller", "payer_id", payer, target, flags=set(ks), actions=acts))
        else:
            out.append(Cause("E06", f"{mrn}:{payer}", mrn, ks, wrong + " No other coverage on file covers it.",
                             "Run an eligibility check for the date of service. Then fix the coverage dates or the payer.", PERSON, "Registration", "payer_id", payer, "", flags=set(ks)))
    return out


def fix_e07(w: World) -> list[Cause]:
    by_claim: dict[str, list[str]] = defaultdict(list)
    for k in w.flags["E07"]:
        by_claim[w.lines[k]["claim_id"]].append(k)
    out = []
    for claim, ks in sorted(by_claim.items()):
        ks = sorted(ks)
        l = w.lines[ks[0]]
        c = w.expected_primary(l["mrn"], l["date_of_service"])
        all_lines = w.lines_by_claim[claim]
        out.append(Cause(
            "E07", claim, l["mrn"], ks, f"The claim went to {l['payer_id']}. The primary payer on {l['date_of_service']} was {c['payer_id']}.",
            f"Void the claim. Rebill {c['payer_id']} with member ID {c['member_id']}.", DRAFT, "Biller", "payer_id", l["payer_id"], c["payer_id"], flags=set(ks),
            actions=[Action("claim", x["claim_line_id"], {"payer_id": c["payer_id"], "member_id": c["member_id"]}) for x in all_lines],
        ))
    return out


def fix_e08(w: World) -> list[Cause]:
    people: dict[tuple[str, str], list[str]] = defaultdict(list)
    for p in w.providers:
        if p["entity_type"] == "1" and ids.is_valid_npi(p["npi"]):
            people[(p["family"], p["given"])].append(p["npi"])
    out = []
    for acc in sorted(w.flags["E08"]):
        o = w.orders[acc]
        npi = o["ordering_npi"]
        name = (o.get("ordering_family", ""), o.get("ordering_given", ""))
        shown = npi or "(blank)"
        wrong = f"The ordering NPI on the order is {shown}. It is missing, invalid, or not a person in the provider list."
        cands = people.get(name, []) if any(name) else []
        if len(cands) == 1:
            acts = [Action("hl7_orderer", acc, {"npi": cands[0]})]
            exam_lines = w.lines_by_accession.get(acc, [])
            trips = {l["trip_id"] for l in exam_lines}
            acts += [Action("claim", l["claim_line_id"], {"ordering_npi": cands[0]}) for l in exam_lines]
            acts += [
                Action("claim", l["claim_line_id"], {"ordering_npi": cands[0]})
                for l in w.lines.values() if not l["accession"] and l["mrn"] == o["mrn"] and l["trip_id"] in trips and l["ordering_npi"] == npi
            ]
            out.append(Cause("E08", acc, o["mrn"], [acc], wrong, f"Use {cands[0]}. The provider list has one person with the orderer's name.",
                             DRAFT, "Biller", "ordering_npi", shown, cands[0], flags={acc}, actions=acts))
        else:
            out.append(Cause("E08", acc, o["mrn"], [acc], wrong, f"The provider list has {len(cands)} people with the orderer's name. Call the ordering practitioner's office.",
                             PERSON, "Order desk", "ordering_npi", shown, "", flags={acc}))
    return out


def fix_e09(w: World) -> list[Cause]:
    out = []
    not_accepted = w.flags.get("E13", set())
    for acc in sorted(w.flags["E09"]):
        o = w.orders[acc]
        r = w.reports.get(o["placer_order_number"])
        answer = w.answers.get(o["placer_order_number"])
        if acc in not_accepted:
            why = "The supplier declined it, so no exam was done." if answer == "UA" else "The supplier never answered it, so no exam was done."
            out.append(Cause("E09", acc, o["mrn"], [acc], f"The order has no report. {why}",
                             "No fix of its own. It clears with E13.", CASCADE, "Operations lead", clears_with="E13", flags={acc}))
        elif answer == "UA" and r is None:
            out.append(Cause("E09", acc, o["mrn"], [acc], "The order has no report. The supplier declined it. The same exam was accepted on another order in time.",
                             "Check that the other order covers this one. Then close this order.",
                             PERSON, "Facility nurse or order desk", "ORC-1", "UA", "", flags={acc}))
        elif r is None:
            out.append(Cause("E09", acc, o["mrn"], [acc], "The exam has no report.", "Do not bill until the report exists. Chase the reader.",
                             PERSON, "Operations lead", "report_datetime", "(none)", "", flags={acc}))
        elif r["report_datetime"] < r["exam_datetime"]:
            out.append(Cause("E09", acc, o["mrn"], [acc], f"The report time ({r['report_datetime']}) is before the exam time ({r['exam_datetime']}).",
                             "Check the clocks on the modality and on the reporting system.", PERSON, "PACS administrator", "report_datetime", r["report_datetime"], "", flags={acc}))
        else:
            out.append(Cause("E09", acc, o["mrn"], [acc], f"The report came after the {w.sla_hours}-hour service level. Exam {r['exam_datetime']}, report {r['report_datetime']}.",
                             "Chase the reader and log the delay. The claim can go once the report is final.", PERSON, "Operations lead", "report_datetime", r["report_datetime"], "", flags={acc}))
    return out


def _fits(p: dict, n: int) -> bool:
    return int(p["min_views"]) <= n and (p["max_views"] == "" or n <= int(p["max_views"]))


def fix_e11(w: World) -> list[Cause]:
    out = []
    e01 = w.flags.get("E01", set())
    for k in sorted(w.flags["E11"]):
        l = w.lines[k]
        studies = w.studies_by_accession.get(l["accession"], [])
        n = sum(s["instances"] for s in studies)
        if len(studies) > 1 or any(s["study_uid"] in e01 for s in studies):
            out.append(Cause("E11", k, l["mrn"], [k], f"Accession {l['accession']} holds images from {len(studies)} studies. One belongs to another exam.",
                             "No fix of its own. It clears with E01.", CASCADE, "PACS administrator", clears_with="E01", flags={k}))
            continue
        billed = w.procedures[l["hcpcs"]]
        fits = [p for p in w.procedures.values() if p["body_part_examined"] == billed["body_part_examined"] and _fits(p, n)]
        wrong = f"Code {l['hcpcs']} was billed. The study has {n} image{'s' if n != 1 else ''}."
        if len(fits) == 1:
            new = fits[0]["cpt"]
            out.append(Cause("E11", k, l["mrn"], [k], wrong, f"Bill {new}. It is the code for {n} view{'s' if n != 1 else ''} of this body part.",
                             DRAFT, "Coder", "hcpcs", l["hcpcs"], new, flags={k}, actions=[Action("claim", k, {"hcpcs": new, "charge": f"{CHARGES[new]}"})]))
        else:
            out.append(Cause("E11", k, l["mrn"], [k], wrong, f"{len(fits)} codes fit this image count. A coder picks the code from the report.",
                             PERSON, "Coder", "hcpcs", l["hcpcs"], "", flags={k}))
    return out


def fix_e12(w: World) -> list[Cause]:
    out = []
    for k in sorted(w.flags["E12"]):
        l = w.lines[k]
        billed = f"{l['hcpcs']} {l['modifiers']}".strip()
        if (l["trip_id"], l["mrn"], l["date_of_service"]) not in w.dispatch:
            out.append(Cause("E12", k, l["mrn"], [k], f"A transport line for {l['date_of_service']}. The dispatch log has no exam for this resident at this stop that day.",
                             "Find the exam, or void the line.", PERSON, "Biller", "hcpcs", billed, "", flags={k}))
            continue
        n = w.stops[l["trip_id"]]
        code, mod = ("R0070", "") if n == 1 else ("R0075", R0075_MODIFIER.get(n, "US"))
        new = f"{code} {mod}".strip()
        out.append(Cause("E12", k, l["mrn"], [k], f"Transport billed as {billed}. The dispatch log shows {n} resident{'s' if n != 1 else ''} at the stop.",
                         f"Bill {new}.", DRAFT, "Biller", "hcpcs", billed, new, flags={k}, actions=[Action("claim", k, {"hcpcs": code, "modifiers": mod})]))
    return out


def fix_e13(w: World) -> list[Cause]:
    out = []
    for acc in sorted(w.flags.get("E13", set())):
        o = w.orders[acc]
        answer = w.answers.get(o["placer_order_number"])
        wrong = "The supplier never answered this order." if answer is None else f"The supplier answered {answer}: unable to accept. No accepted order replaced it in time."
        out.append(Cause("E13", acc, o["mrn"], [acc], wrong, "Call the supplier now, or send the order to another one. Record who accepted it and when.",
                         PERSON, "Facility nurse or order desk", "ORC-1", answer or "(no answer)", "", flags={acc}))
    return out


def fix_e14(w: World) -> list[Cause]:
    return [
        Cause("E14", acc, w.orders[acc]["mrn"], [acc], "The order does not say why the resident needs a portable exam.",
              "Ask the ordering practitioner for the condition statement. Add it to the order before billing.", PERSON, "Order desk", "OBR-31", w.orders[acc].get("reason", "") or "(blank)", "", flags={acc})
        for acc in sorted(w.flags.get("E14", set()))
    ]


def fix_e15(w: World) -> list[Cause]:
    out = []
    e11 = w.flags.get("E11", set())
    for k in sorted(w.flags.get("E15", set())):
        l = w.lines[k]
        ordered = w.orders.get(l["accession"], {}).get("cpt", "?")
        if k in e11:
            out.append(Cause("E15", k, l["mrn"], [k], f"Code {l['hcpcs']} was billed. The order says {ordered}. The image count does not fit the billed code either.",
                             "No fix of its own. It clears with E11.", CASCADE, "Coder", clears_with="E11", flags={k}))
        else:
            out.append(Cause("E15", k, l["mrn"], [k], f"Code {l['hcpcs']} was billed. The order says {ordered}. No changed order is on file.",
                             "Look for a changed order. If there is none, ask the practitioner to change it, or bill the ordered exam.", PERSON, "Coder", "hcpcs", l["hcpcs"], "", flags={k}))
    return out


FIXERS: dict[str, Callable[[World], list[Cause]]] = {
    "E01": fix_e01, "E02": fix_e02, "E03": fix_e03, "E04": fix_e04, "E05": fix_e05, "E06": fix_e06, "E07": fix_e07,
    "E08": fix_e08, "E09": fix_e09, "E11": fix_e11, "E12": fix_e12, "E13": fix_e13, "E14": fix_e14, "E15": fix_e15,
}


# ---- holding a draft that would write a questioned value --------------------------
#
# A value is a tuple: what kind it is, then what identifies it. An open flag
# QUESTIONS values; an action WRITES values. A draft that writes a value some
# other root cause questions is held.

def _questioned_e05(w: World, c: Cause) -> set[tuple]:
    return {("member_id", w.lines[k]["payer_id"], w.lines[k]["member_id"]) for k in c.flags if w.lines[k]["member_id"]}


def _questioned_e06(w: World, c: Cause) -> set[tuple]:
    return {("coverage", w.lines[k]["mrn"], w.lines[k]["payer_id"], w.lines[k]["date_of_service"]) for k in c.flags}


def _questioned_e08(w: World, c: Cause) -> set[tuple]:
    return {("npi", w.orders[k]["ordering_npi"]) for k in c.flags if w.orders[k]["ordering_npi"]}


def _questioned_e01(w: World, c: Cause) -> set[tuple]:
    return {("accession", w.studies[k]["accession"]) for k in c.flags if w.studies[k]["accession"]}


QUESTIONS: dict[str, Callable[[World, Cause], set[tuple]]] = {
    "E01": _questioned_e01, "E05": _questioned_e05, "E06": _questioned_e06, "E08": _questioned_e08,
}
VALUE_NAME = {"member_id": "member ID", "coverage": "coverage with payer", "npi": "NPI", "accession": "accession"}


def written_values(w: World, a: Action) -> set[tuple]:
    """The questionable values one action would write."""
    out: set[tuple] = set()
    if a.kind == "claim":
        line = {**w.lines[a.target], **a.changes}
        if "member_id" in a.changes or "payer_id" in a.changes:
            out.add(("member_id", line["payer_id"], line["member_id"]))
            out.add(("coverage", line["mrn"], line["payer_id"], line["date_of_service"]))
        if "ordering_npi" in a.changes:
            out.add(("npi", a.changes["ordering_npi"]))
    elif a.kind == "hl7_orderer":
        out.add(("npi", a.changes["npi"]))
    elif a.kind == "dicom" and "AccessionNumber" in a.changes:
        out.add(("accession", a.changes["AccessionNumber"]))
    return out


def hold_questioned(w: World, causes: list[Cause]) -> list[Cause]:
    """Hold every draft that would write a value another open flag questions.

    Every flag is open here: no fix has been applied yet. A cascade row
    questions nothing by itself. Its parent does. A root cause does not hold
    its own draft.
    """
    questioned: dict[tuple, Cause] = {}
    for c in causes:
        if c.mode != CASCADE and c.rule in QUESTIONS:
            for v in sorted(QUESTIONS[c.rule](w, c)):
                questioned.setdefault(v, c)
    for c in causes:
        if c.mode != DRAFT:
            continue
        hits = sorted(
            {(v, id(questioned[v])) for a in c.actions for v in written_values(w, a) if v in questioned and questioned[v] is not c}
        )
        if not hits:
            continue
        v = hits[0][0]
        q = questioned[v]
        c.mode = HELD
        c.waits_for = f"{q.rule} {q.record_key}"
        c.suggested_fix = (
            f"Held. The draft would write {VALUE_NAME[v[0]]} {v[-2] if v[0] == 'coverage' else v[-1]}. "
            f"{q.rule} questions that value ({q.record_key}). Clear that flag first. Then draft this fix again."
        )
    return causes


def root_causes(w: World) -> list[Cause]:
    out: list[Cause] = []
    for rule, fixer in FIXERS.items():
        if rule not in w.flags:
            continue
        causes = fixer(w)
        covered = set().union(*(c.flags for c in causes)) if causes else set()
        if covered != w.flags[rule]:
            raise RuntimeError(f"{rule}: {len(w.flags[rule] - covered)} flags have no root-cause row, {len(covered - w.flags[rule])} rows name no flag")
        out += causes
    return hold_questioned(w, out)


# ---- applying to copies -----------------------------------------------------------

def _replace(path: Path, data: bytes) -> None:
    """Write beside the file and swap it in. The copy may be a hard link to the
    generated file, and writing through a link would edit the original."""
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_bytes(data)
    os.replace(tmp, path)


def _copy_tree(src: Path, dst: Path) -> None:
    if dst.exists():
        shutil.rmtree(dst)
    for name in COPY_DIRS:
        if not (src / name).exists():
            continue
        for root, _dirs, files in os.walk(src / name):
            rel = Path(root).relative_to(src)
            (dst / rel).mkdir(parents=True, exist_ok=True)
            for f in files:
                a, b = Path(root) / f, dst / rel / f
                try:
                    os.link(a, b)
                except OSError:
                    shutil.copy2(a, b)


def _set_first_component(text: str, segment: str, field_no: int, value: str, *, only_if: Callable[[list[str]], bool] | None = None) -> str:
    segs = text.split("\r")
    for i, seg in enumerate(segs):
        fields = seg.split("|")
        if fields[0] != segment or len(fields) <= field_no or (only_if and not only_if(fields)):
            continue
        comps = fields[field_no].split("^")
        comps[0] = value
        fields[field_no] = "^".join(comps)
        segs[i] = "|".join(fields)
    return "\r".join(segs)


def _hl7_orderer(copy: Path, accession: str, npi: str) -> list[str]:
    touched = []
    edits = {
        f"hl7/orders/v2.8/{accession}.hl7": [("PRT", 5, lambda f: len(f) > 4 and f[4].startswith("OP"))],
        f"hl7/orders/v2.5.1/{accession}.hl7": [("ORC", 12, None), ("OBR", 16, None)],
        f"hl7/reports/v2.5.1/{accession}.hl7": [("ORC", 12, None), ("OBR", 16, None)],
    }
    for rel, specs in edits.items():
        p = copy / rel
        if not p.exists():
            continue
        text = p.read_bytes().decode("utf-8")
        for seg, n, cond in specs:
            text = _set_first_component(text, seg, n, npi, only_if=cond)
        _replace(p, text.encode("utf-8"))
        touched.append(rel)
    return touched


def _dicom(copy: Path, folder: str, changes: dict[str, str]) -> list[str]:
    touched = []
    for p in sorted((copy / "dicom" / folder).glob("*.dcm")):
        ds = pydicom.dcmread(p)
        for tag, value in changes.items():
            setattr(ds, tag, value)
        buf = io.BytesIO()
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", UserWarning)
            pydicom.dcmwrite(buf, ds, enforce_file_format=True)
        _replace(p, buf.getvalue())
        touched.append(f"dicom/{folder}/{p.name}")
    return touched


def apply(src: Path, copy: Path, causes: list[Cause], modes: set[str]) -> list[dict[str, str]]:
    """Copy the run and apply every action of the causes in `modes`. Returns the change log."""
    _copy_tree(src, copy)
    log: list[dict[str, str]] = []
    claim_changes: dict[str, dict[str, str]] = {}
    touched: set[str] = set()
    for c in causes:
        if c.mode not in modes:
            continue
        for a in c.actions:
            if a.kind == "claim":
                claim_changes.setdefault(a.target, {}).update(a.changes)
                touched.add("claims/claim_lines.csv")
            elif a.kind == "dicom":
                touched.update(_dicom(copy, a.target, a.changes))
            elif a.kind == "hl7_orderer":
                touched.update(_hl7_orderer(copy, a.target, a.changes["npi"]))
            else:
                raise ValueError(a.kind)
            log.append({"rule": c.rule, "mode": c.mode, "kind": a.kind, "target": a.target, "changes": json.dumps(a.changes, sort_keys=True), "record_key": c.record_key})
    if claim_changes:
        p = copy / "claims" / "claim_lines.csv"
        rows = _rows(p)
        cols = list(rows[0].keys())
        for r in rows:
            r.update(claim_changes.get(r["claim_line_id"], {}))
        buf = io.StringIO()
        wr = csv.DictWriter(buf, fieldnames=cols, lineterminator="\n")
        wr.writeheader()
        wr.writerows(rows)
        _replace(p, buf.getvalue().encode("utf-8"))
    buf = io.StringIO()
    wr = csv.DictWriter(buf, fieldnames=["rule", "mode", "kind", "target", "changes", "record_key"], lineterminator="\n")
    wr.writeheader()
    wr.writerows(log)
    (copy / "corrections-log.csv").write_bytes(buf.getvalue().encode("utf-8"))
    _originals_untouched(src, touched)
    return log


def _originals_untouched(src: Path, touched: set[str]) -> None:
    """Every file a fix rewrote in the copy must still hash to its manifest value in the original."""
    manifest = json.loads((src / "MANIFEST.json").read_text(encoding="utf-8"))["sha256"]
    for rel in sorted(touched):
        if hashlib.sha256((src / rel).read_bytes()).hexdigest() != manifest[rel]:
            raise RuntimeError(f"a correction changed a generated file: {rel}")


# ---- the stage --------------------------------------------------------------------

def run(out: Path, reports_dir: Path | None = None, *, sla_hours: int = 24, hl7_version: str = "2.8", label: str = "") -> dict:
    """Group, draft, apply to two copies, re-audit, count. Writes the corrections
    table under `out`, and the sample and the trial-run report under `reports_dir`.

    The summary labels each new flag uncovered or created. It has not been to
    the scorer: pass `new_flags` through `audit.score_new_flags`, then call
    `write_reports`, to check the uncovered ones against the planted errors."""
    out = Path(out)
    before = read_flags(out / "audit.duckdb")
    checked_before = read_checked(out / "audit.duckdb")
    checked_after: dict[str, dict[str, set[str]]] = {}
    world = World.load(out / "warehouse", before, sla_hours)
    causes = root_causes(world)
    rows = [c.row() for c in causes]
    _write_csv(out / "corrections.csv", rows)

    after: dict[str, dict[str, set[str]]] = {}
    logs: dict[str, int] = {}
    for name, modes in COPIES.items():
        copy = out / name
        logs[name] = len(apply(out, copy, causes, modes))
        wh = extract_mod.run(copy, hl7_version=hl7_version)
        audit.run(wh, copy / "audit.duckdb")
        after[name] = read_flags(copy / "audit.duckdb")
        checked_after[name] = read_checked(copy / "audit.duckdb")

    rules = [r for r in audit.RULE_TEST if r in before]
    by_rule = {}
    for r in rules:
        b = before[r]
        by_rule[r] = {"before": len(b)}
        for name in COPIES:
            a = after[name][r]
            labels = Counter(label_new_flag(r, k, checked_before, checked_after[name]) for k in a - b)
            by_rule[r][name] = {"cleared": len(b - a), "left": len(b & a), "new": len(a - b), UNCOVERED: labels[UNCOVERED], CREATED: labels[CREATED]}
    by_mode = {}
    for m in MODES:
        cs = [c for c in causes if c.mode == m]
        flags = [(c.rule, k) for c in cs for k in c.flags]
        by_mode[m] = {
            "root_causes": len(cs), "flags": len(flags),
            **{name: sum(1 for r, k in flags if k not in after[name][r]) for name in COPIES},
        }
    by_rule_mode = Counter((c.rule, c.mode) for c in causes)
    new_flags = [
        {"copy": name, "rule": r, "record_key": k, "label": label_new_flag(r, k, checked_before, checked_after[name])}
        for name in COPIES for r in rules for k in sorted(after[name][r] - before[r])
    ]
    summary = {
        "flags_before": sum(len(v) for v in before.values()), "root_causes": len(causes), "by_rule": by_rule, "by_mode": by_mode,
        "root_causes_by_rule_mode": {f"{r}:{m}": n for (r, m), n in sorted(by_rule_mode.items())},
        "held": {"root_causes": by_mode[HELD]["root_causes"], "lines": by_mode[HELD]["flags"]},
        "new_flags": new_flags, "new_flags_scored": False, "changes_applied": logs, "hl7_version": hl7_version,
    }
    if reports_dir is not None:
        write_reports(out, summary, reports_dir, label)
    return summary


def write_reports(out: Path, summary: dict, reports_dir: Path, label: str = "") -> None:
    """The committed sample and the trial-run report, from a summary and the table beside the run."""
    rows = _rows(Path(out) / "corrections.csv")
    reports_dir = Path(reports_dir)
    _write_csv(reports_dir / "corrections-sample.csv", sample(rows))
    (reports_dir / "trial-run.md").write_text(render(summary, rows, label), encoding="utf-8", newline="\n")


_NPI_SHAPE = re.compile(r"\b[12]\d{9}\b")


def sample(rows: list[dict[str, str]]) -> list[dict[str, str]]:
    """The first rows of each rule and mode, so the committed sample shows every kind of fix.

    The sample is committed to a public repository, so every NPI-shaped number
    in it is masked to its last four digits. The generated NPIs are synthetic,
    but the publish scan allows only the listed ones, and the list is not
    widened for a report. The full table beside the run keeps the numbers.
    """
    seen: Counter = Counter()
    out = []
    for r in rows:
        seen[(r["rule"], r["mode"])] += 1
        if seen[(r["rule"], r["mode"])] <= SAMPLE_ROWS_PER_RULE // 3:
            out.append({k: _NPI_SHAPE.sub(lambda m: "******" + m.group()[-4:], v) for k, v in r.items()})
    return out


def _write_csv(path: Path, rows: list[dict[str, str]]) -> None:
    buf = io.StringIO()
    wr = csv.DictWriter(buf, fieldnames=COLUMNS, lineterminator="\n")
    wr.writeheader()
    wr.writerows(rows)
    Path(path).write_bytes(buf.getvalue().encode("utf-8"))


def render(summary: dict, rows: list[dict[str, str]], label: str = "") -> str:
    s = summary
    L = [
        "# Trial run: catch, correct, re-check", "",
        "**SYNTHETIC.** Every record here is generated. No patient data, no client data. These numbers measure the rules and the fixes on synthetic data with planted errors. They are not results from any client.", "",
    ]
    if label:
        L += [label, ""]
    L += [
        f"The audit raised **{s['flags_before']:,} flags**. Grouped by root cause, that is **{s['root_causes']:,} rows** for a reviewer.", "",
        "The fixes were applied to two copies of the run. The generated files were not edited. Then the extract and the audit ran again on each copy.", "",
        "- `corrected-auto`: the auto fixes only.",
        "- `corrected-approved`: the auto fixes plus every draft, as if a person approved them all.", "",
        "## By mode", "",
        "| mode | what it means | root causes | flags | cleared in corrected-auto | cleared in corrected-approved |", "|---|---|---:|---:|---:|---:|",
    ]
    meaning = {
        AUTO: "The pipeline applies the fix and logs it.", DRAFT: "The pipeline drafts the fix. A person approves it.",
        HELD: "A draft that would write a value another open flag questions. It waits for that flag.",
        PERSON: "A person has to decide. The pipeline says what to check.", CASCADE: "No fix of its own. It clears with another fix.",
    }
    for m in MODES:
        v = s["by_mode"][m]
        L.append(f"| {m} | {meaning[m]} | {v['root_causes']:,} | {v['flags']:,} | {v['corrected-auto']:,} | {v['corrected-approved']:,} |")
    L += ["", "The pipeline never changes a claim by itself. Every claim fix is a draft.", "", "## By rule", "",
          "| rule | flags before | root causes (auto / draft / held / person / cascade) | cleared, auto copy | left, auto copy | cleared, approved copy | left, approved copy | uncovered | created |",
          "|---|---:|---|---:|---:|---:|---:|---:|---:|"]
    for r, v in s["by_rule"].items():
        counts = " / ".join(str(s["root_causes_by_rule_mode"].get(f"{r}:{m}", 0)) for m in MODES)
        a, p = v["corrected-auto"], v["corrected-approved"]
        mine = new_flag_counts([n for n in s["new_flags"] if n["rule"] == r])
        L.append(f"| {r} | {v['before']:,} | {counts} | {a['cleared']:,} | {a['left']:,} | {p['cleared']:,} | {p['left']:,} | {mine[UNCOVERED]} | {mine[CREATED]} |")
    tot = lambda name, key: sum(v[name][key] for v in s["by_rule"].values())  # noqa: E731
    n_new = new_flag_counts(s["new_flags"])
    L.append(f"| **all** | **{s['flags_before']:,}** | {s['root_causes']:,} | **{tot('corrected-auto', 'cleared'):,}** | **{tot('corrected-auto', 'left'):,}** | **{tot('corrected-approved', 'cleared'):,}** | **{tot('corrected-approved', 'left'):,}** | **{n_new[UNCOVERED]}** | **{n_new[CREATED]}** |")
    L += ["", "## New flags the fixes created", "",
          "A flag that is there after the fixes and was not there before is one of two things.", "",
          "- **Created.** The rule checked the record before the fixes and passed it. A fix broke it. The target is zero.",
          "- **Uncovered.** The rule did not check the record before the fixes, and it checks it after. The fix did not make the error. It let the rule see it.", ""]
    if s.get("new_flags_scored"):
        L += ["The scorer checked each uncovered flag against the planted errors. One that matches no planted error is counted as created.", ""]
    else:
        L += ["The scorer has not checked the uncovered flags against the planted errors in this report.", ""]
    held = [r for r in rows if r["mode"] == HELD]
    held_lines = sum(int(r["line_count"]) for r in held)
    L += [f"- Created: **{n_new[CREATED]}**", f"- Uncovered: **{n_new[UNCOVERED]}**",
          f"- Held: **{len(held)}** ({held_lines} line{'s' if held_lines != 1 else ''})", ""]
    if s["new_flags"]:
        L += ["| copy | rule | record | label | why |", "|---|---|---|---|---|"]
        L += [f"| {n['copy']} | {n['rule']} | {n['record_key']} | {n['label']} | {n.get('why', '')} |" for n in s["new_flags"]]
    else:
        L.append("No rule flagged a record after the fixes that it had not flagged before.")
    L += ["", "## Held drafts", "",
          "A draft may not write a value that another open flag questions. That is a member ID under E05, a payer's coverage under E06, an NPI under E08, or an accession under E01.",
          "Such a draft is held. It is not applied in either copy. Its row names the flag to clear first.", ""]
    if held:
        L += ["| rule | record | lines | waits for | what the row says |", "|---|---|---:|---|---|"]
        L += [f"| {r['rule']} | {r['record_key']} | {r['line_count']} | {r['waits_for']} | {r['suggested_fix']} |" for r in held]
    else:
        L.append("No draft was held.")
    L += ["", "## What is left, and why", "",
          "A flag is left in the approved copy when a person has to decide. The pipeline has no safe value to write.",
          "A cascade flag clears when its parent fix is applied. If the parent needs a person or is held, the cascade waits too.",
          "The flags of a held draft are left as well.", ""]
    left = Counter((r["rule"], r["suggested_fix"]) for r in rows if r["mode"] == PERSON)
    L += ["| rule | root causes | what the person does |", "|---|---:|---|"]
    L += [f"| {rule} | {n:,} | {fix} |" for (rule, fix), n in sorted(left.items())]
    L += ["", f"Changes applied: {s['changes_applied']['corrected-auto']:,} in the auto copy, {s['changes_applied']['corrected-approved']:,} in the approved copy. Each copy carries its own `corrections-log.csv`.",
          "", "`reports/corrections-sample.csv` holds the first rows of each rule and mode. The full table is written beside the run as `corrections.csv`.", ""]
    return "\n".join(L)
