"""Round 5, part 6: the sample month, written the way other software might write it. Made-up data only.

Claude's script of 27 December 2026 asked: does the program find the same mistakes when the files look different?
Here its two made-up systems are tests. System A: other headings, other words, American dates, dollar signs,
semicolons, Windows line ends and a title line. System B: tabs, months as words, L and R, Windows text.
Each is run with its word list, without and with the client's own rules.
"""
from __future__ import annotations

import csv
import io
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
for p in (str(ROOT), str(ROOT / "src"), str(ROOT / "tests")):
    if p not in sys.path:
        sys.path.insert(0, p)

from bad_data import cases as c  # noqa: E402
from bad_data import harness as h  # noqa: E402
from bad_data import round5 as r5  # noqa: E402
from review import intake, reader_csv  # noqa: E402

L = reader_csv.LAYOUT
SAMPLE = h.base_findings(h.SEED_DEFAULT)
DAYS = ("order_date", "exam_date", "trip_date", "date_signed", "start", "end", "skilled_stay_start", "skilled_stay_end", "service_date", "invoice_date")
MON = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()
ISO = re.compile(r"\d{4}-\d\d-\d\d")

HEADS_A = {
    "orders": dict(order_number="Order ID", exam_number="Accession", order_date="Ordered On", exam_ordered="CPT Ordered", side="Laterality", named_practitioner="Provider On Order", reason="Indication", order_status="State"),
    "exams": dict(exam_number="Accession", order_number="Order ID", trip_number="Route No", patient_number="Pt Ref", home="Facility", exam_date="DOS", exam_done="CPT", side="Laterality", images_taken="Image Count", status="Exam State"),
    "trips": dict(trip_number="Route No", trip_date="Route Date", home="Facility", equipment="Modality"),
    "reports": dict(exam_number="Accession", date_signed="Finalized", reading_group="Read By"),
    "coverage": dict(patient_number="Pt Ref", payer="Plan Type", start="Eff", end="Term", skilled_stay_start="Part A From", skilled_stay_end="Part A To"),
    "claims": dict(claim_number="Claim ID", line="Ln", exam_number="Accession", trip_number="Route No", patient_number="Pt Ref", service_date="DOS", supplier_number="Billing ID", code="HCPCS", modifiers="Mods", units="Qty",
                   payer="Plan Type", status="Claim State", allowed_amount="Allowed"),
    "home_invoices": dict(exam_number="Accession", home="Facility", invoice_date="Inv Date"),
}
HEADS_B = {n: {col: col.replace("_", " ").title().replace("Exam", "Study").replace("Number", "#") for col in L[n]} for n in L}
SYSTEMS = {
    "A": dict(heads=HEADS_A, sep=";", eol="\r\n", enc="utf-8", title="Export {}",
              day=lambda v: f"{int(v[5:7])}/{int(v[8:])}/{v[:4]}", side={"LT": "Left", "RT": "Right", "both": "Bilateral"},
              status={"finished": "Completed", "cancelled": "Void"}, claim={"paid": "PAID", "denied": "Rejected"}, listed_claim={"denied": "Rejected"},
              pay={"Medicare": "MCR B", "Medicare Advantage": "MCR ADV", "Medicaid": "MCD", "Commercial": "COMM", "Private pay": "SELF"}, amount=lambda v: f"${float(v):,.2f}"),
    "B": dict(heads=HEADS_B, sep="\t", eol="\n", enc="cp1252", title=None,
              day=lambda v: f"{int(v[8:])}-{MON[int(v[5:7]) - 1]}-{v[:4]}", side={"LT": "L", "RT": "R", "both": "BILATERAL"},
              status={"finished": "F", "cancelled": "X"}, claim={"paid": "1", "denied": "4"}, listed_claim={"paid": "1", "denied": "4"},
              pay={"Medicare": "Part B", "Medicare Advantage": "Part C", "Medicaid": "State", "Commercial": "Private Ins", "Private pay": "Cash"}, amount=lambda v: v),
}


def as_system(rows, s) -> dict[str, bytes]:
    """The same month as this system would export it. The cover sheet is the one of the plain files: the counts are the same."""
    d = {c.COVER: r5.as_files(rows)[c.COVER]}
    for n in L:
        b = io.StringIO()
        w = csv.writer(b, delimiter=s["sep"], lineterminator=s["eol"])
        if s["title"]:
            w.writerow([s["title"].format(n)])
        w.writerow([s["heads"][n][col] for col in L[n]])
        for r in rows[n]:
            r = {col: (s["day"](v) if col in DAYS and ISO.fullmatch(v) else v) for col, v in r.items()}
            if "side" in r:
                r["side"] = s["side"].get(r["side"], r["side"])
            if n == "exams":
                r["status"] = s["status"][r["status"]]
            if n == "claims":
                r["status"] = s["claim"][r["status"]]
                r["allowed_amount"] = s["amount"](r["allowed_amount"]) if r["allowed_amount"] else r["allowed_amount"]
            if "payer" in r:
                r["payer"] = s["pay"].get(r["payer"], r["payer"])
            w.writerow([r[col] for col in L[n]])
        d[n] = b.getvalue().encode(s["enc"])
    return d


def word_list(s) -> str:
    e = [(f"column:{n}", s["heads"][n][col], col) for n in L for col in L[n]]
    e += [(f"payer:{n}", t, o) for n in ("claims", "coverage") for o, t in s["pay"].items()]
    e += [("status:exams", t, o) for o, t in s["status"].items()] + [("status:claims", t, o) for o, t in s["listed_claim"].items()]
    return "kind,theirs,ours,who,when\n" + "".join(f"{k},{t},{o},test,2026-12-27\n" for k, t, o in e)


def rules_for_the_sample():
    """Two rules that take out few exams: one exam that the sample lists as never billed, and one kind of exam."""
    never = next(k.split(":")[1] for k, _, _ in SAMPLE if k.startswith(("E17:", "E18:")) and k.split(":")[1].startswith("X-"))
    return [f"never-billed,exam,{never},This exam was a free repeat", "leave-out,code,76770,We bill kidney ultrasounds another way"]


@pytest.mark.parametrize("name", ["A", "B"])
def test_a_system_with_its_word_list_gives_the_sample_months_findings_and_amounts(tmp_path, name):
    cl = r5.Client(tmp_path).write("words.csv", word_list(SYSTEMS[name]))
    o = cl.run(as_system(r5.rows_of(), SYSTEMS[name]))
    assert o.answer == intake.NOTES, o.reasons
    assert tuple(r5.keys(o.findings)) == SAMPLE and len(o.findings) == 47


@pytest.mark.parametrize("name", ["A", "B"])
def test_a_system_with_the_clients_rules_gives_what_the_plain_files_give_with_the_same_rules(tmp_path, name):
    rules = rules_for_the_sample()
    plain = r5.Client(tmp_path / "plain").rules(*rules)
    o0 = plain.run(r5.as_files(r5.rows_of()))
    assert o0.answer == intake.NOTES and 0 < len(o0.findings) < 47
    cl = r5.Client(tmp_path / "system").write("words.csv", word_list(SYSTEMS[name])).rules(*rules)
    o = cl.run(as_system(r5.rows_of(), SYSTEMS[name]))
    assert o.answer == intake.NOTES, o.reasons
    assert r5.keys(o.findings) == r5.keys(o0.findings)
    assert o.rules.sentences() == o0.rules.sentences()          # the same rules, the same counts, in the client's words


def test_system_a_without_its_word_list_is_not_usable_and_with_a_part_of_it_is_a_question(tmp_path):
    """The control: the word list is what makes the files readable. Nothing is guessed without it."""
    s = SYSTEMS["A"]
    o = r5.Client(tmp_path / "none").run(as_system(r5.rows_of(), s))
    assert o.answer == intake.NOT_USABLE and not o.findings
    part = "".join(ln + "\n" for ln in word_list(s).splitlines() if not ln.startswith("status:exams"))
    o = r5.Client(tmp_path / "part").write("words.csv", part).run(as_system(r5.rows_of(), s))
    assert o.answer == intake.QUESTION and not o.findings
