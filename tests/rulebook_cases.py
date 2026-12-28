"""The rulebook's written cases, built as their texts say. Made-up data only.

The texts are in rulebook/cases/<rule>.md. An agent that had seen no code wrote each from the rule's text.
Each builder here follows one text step by step, on the good month (the clean month of the sample's seed).
A builder gives (the rows of the seven files, the exam or trip the case is about).

Run them all once and print the score: python tests/rulebook_cases.py
"""
from __future__ import annotations

import csv
import io
import sys
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "src"), str(ROOT / "tests")]

from bad_data import cases as c, harness as h, round3 as r3  # noqa: E402
from review import charges, reader_csv, sample_plan  # noqa: E402

XRAY = {"71045", "71046", "74018", "73560", "73562", "73030", "73110", "73130", "73610", "73630", "73502", "72100", "72070"}
ULTRASOUND = {"93970", "93971", "93925", "93926", "93306", "76700", "76770"}
OTHER = {"LT": "RT", "RT": "LT"}
# rule -> the check that runs it
CHECK = {"PXR-001": "E12b", "PXR-002": "E12c", "PXR-005": "E23b", "PXR-006": "E20", "PXR-012": "E18", "PXR-014": "E25", "PXR-015": "E27", "PXR-016": "E09", "PXR-017": "E17",
         "PXR-018": "E21", "PXR-019": "E22", "PXR-020": "E23a", "PXR-022": "charges", "PXR-023": "E12a", "DQ-014": "E02"}


def good_month() -> dict[str, list[dict]]:
    rows, _ = sample_plan.clean_month()
    return {n: [{k: ("" if v is None else str(v)) for k, v in r.items()} for r in rows.get(n, [])] for n in reader_csv.LAYOUT}


def day(s: str) -> date:
    return date.fromisoformat(s)


def plus(s: str, days: int) -> str:
    return (day(s) + timedelta(days=days)).isoformat()


def next_number(rows, column: str, prefix: str, width: int) -> str:
    return f"{prefix}{max(int(r[column].split('-')[1]) for r in rows) + 1:0{width}d}"


def renumber(claims, claim_number: str, gone: int) -> None:
    for r in claims:
        if r["claim_number"] == claim_number and int(r["line"]) > gone:
            r["line"] = str(int(r["line"]) - 1)


def coverage_of(t, patient):
    return [x for x in t["coverage"] if x["patient_number"] == patient]


def medicare_no_stay(t, patient) -> bool:
    cov = coverage_of(t, patient)
    return len(cov) == 1 and cov[0]["payer"] == "Medicare" and not cov[0]["skilled_stay_start"] and not cov[0]["skilled_stay_end"]


def exams_of(t, patient):
    return [e for e in t["exams"] if e["patient_number"] == patient]


# ---------------------------------------------------------------- PXR-001

def _two_patient_trip(t):
    for trip in t["trips"]:
        if trip["equipment"] != "x-ray":
            continue
        ex = [e for e in t["exams"] if e["trip_number"] == trip["trip_number"]]
        fees = [r for r in t["claims"] if r["trip_number"] == trip["trip_number"] and r["code"] == "R0075" and r["modifiers"] == "UN"]
        if len(ex) == 2 and all(e["status"] == "finished" for e in ex) and ex[0]["patient_number"] != ex[1]["patient_number"] and len(fees) == 2:
            return trip, ex, fees
    raise LookupError


def pxr001_a():
    t = good_month()
    trip, _, fees = _two_patient_trip(t)
    line = min(fees, key=lambda r: r["claim_number"])
    line.update(code="R0070", modifiers="", allowed_amount="266.22")
    return t, trip["trip_number"]


def pxr001_b():
    t = good_month()
    trip, ex, _ = _two_patient_trip(t)
    gone = max(ex, key=lambda e: e["exam_number"])
    gone.update(status="cancelled", images_taken="0")
    for o in t["orders"]:
        if o["exam_number"] == gone["exam_number"]:
            o["order_status"] = "cancelled"
    t["reports"] = [r for r in t["reports"] if r["exam_number"] != gone["exam_number"]]
    t["claims"] = [r for r in t["claims"] if r["exam_number"] != gone["exam_number"]
                   and not (r["code"] == "R0075" and r["trip_number"] == trip["trip_number"] and r["patient_number"] == gone["patient_number"])]
    for r in t["claims"]:
        if r["trip_number"] == trip["trip_number"] and r["code"] == "R0075":
            r.update(code="R0070", modifiers="", allowed_amount="266.22")
    return t, trip["trip_number"]


# ---------------------------------------------------------------- PXR-002

def _three_patient_trip(t, with_un: bool):
    for trip in t["trips"]:
        if trip["equipment"] != "x-ray":
            continue
        n = trip["trip_number"]
        ex = [e for e in t["exams"] if e["trip_number"] == n]
        fees = [r for r in t["claims"] if r["trip_number"] == n and r["code"] == "R0075"]
        if not (len(ex) == 3 and all(e["status"] == "finished" for e in ex) and len({e["patient_number"] for e in ex}) == 3 and len(fees) == 3 and all(r["modifiers"] == "UP" for r in fees)):
            continue
        fit = sorted(e["patient_number"] for e in ex if medicare_no_stay(t, e["patient_number"]) and len(exams_of(t, e["patient_number"])) == 1)
        if not fit:
            continue
        p = fit[0]
        exam = next(e for e in ex if e["patient_number"] == p)
        coverage_of(t, p)[0].update(skilled_stay_start="2026-10-01", skilled_stay_end="2026-10-31")
        t["claims"] = [r for r in t["claims"] if r["exam_number"] != exam["exam_number"] and not (r["code"] == "R0075" and r["trip_number"] == n and r["patient_number"] == p)]
        t["home_invoices"].append({"exam_number": exam["exam_number"], "home": trip["home"], "invoice_date": "2026-10-31"})
        if with_un:
            for r in t["claims"]:
                if r["trip_number"] == n and r["code"] == "R0075":
                    r["modifiers"] = "UN"
                    if r["allowed_amount"] == "88.74":
                        r["allowed_amount"] = "133.11"
        return t, n
    raise LookupError


def pxr002_a():
    return _three_patient_trip(good_month(), with_un=True)


def pxr002_b():
    return _three_patient_trip(good_month(), with_un=False)


# ---------------------------------------------------------------- PXR-005

def pxr005_a():
    t = good_month()
    for i, r in enumerate(t["claims"]):
        if r["code"] == "Q0092" and r["status"] == "paid" and r["payer"] == "Medicare" \
                and sum(1 for e in t["exams"] if e["patient_number"] == r["patient_number"] and e["exam_date"] == r["service_date"]) == 1:
            top = max(int(x["line"]) for x in t["claims"] if x["claim_number"] == r["claim_number"])
            t["claims"].append({**r, "line": str(top + 1)})
            return t, r["exam_number"]
    raise LookupError


def pxr005_b():
    t = good_month()
    for e in t["exams"]:
        lines = [r for r in t["claims"] if r["exam_number"] == e["exam_number"]]
        if e["status"] == "finished" and e["exam_done"] in XRAY - {"71045", "71046"} and lines and all(r["status"] == "paid" and r["payer"] == "Medicare" for r in lines) \
                and sum(1 for x in t["exams"] if x["patient_number"] == e["patient_number"] and x["exam_date"] == e["exam_date"]) == 1:
            break
    else:
        raise LookupError
    o = next(x for x in t["orders"] if x["order_number"] == e["order_number"])
    exam_line = next(r for r in lines if r["code"] == e["exam_done"])
    claim = exam_line["claim_number"]
    new_exam, new_order = next_number(t["exams"], "exam_number", "X-", 4), next_number(t["orders"], "order_number", "O-", 4)
    t["orders"].append({"order_number": new_order, "exam_number": new_exam, "order_date": o["order_date"], "exam_ordered": "71045", "side": "", "named_practitioner": o["named_practitioner"],
                        "reason": "cough after a fall", "order_status": "new"})
    t["exams"].append({"exam_number": new_exam, "order_number": new_order, "trip_number": e["trip_number"], "patient_number": e["patient_number"], "home": e["home"], "exam_date": e["exam_date"],
                       "exam_done": "71045", "side": "", "images_taken": "1", "status": "finished"})
    rep = next(r for r in t["reports"] if r["exam_number"] == e["exam_number"])
    t["reports"].append({"exam_number": new_exam, "date_signed": rep["date_signed"], "reading_group": "Sample Radiology Group"})
    top = max(int(x["line"]) for x in t["claims"] if x["claim_number"] == claim)
    common = {"claim_number": claim, "exam_number": new_exam, "trip_number": exam_line["trip_number"], "patient_number": exam_line["patient_number"], "service_date": exam_line["service_date"],
              "supplier_number": "PXR-0001", "units": "1", "payer": exam_line["payer"], "status": "paid"}
    t["claims"].append({**common, "line": str(top + 1), "code": "71045", "modifiers": "TC", "allowed_amount": "16.47"})
    t["claims"].append({**common, "line": str(top + 2), "code": "Q0092", "modifiers": "", "allowed_amount": "24.77"})
    return t, e["exam_number"]


# ---------------------------------------------------------------- PXR-006

def _stay_exam(t):
    for e in t["exams"]:
        lines = [r for r in t["claims"] if r["exam_number"] == e["exam_number"]]
        if e["status"] == "finished" and e["exam_done"] in XRAY and medicare_no_stay(t, e["patient_number"]) and len(exams_of(t, e["patient_number"])) == 1 \
                and lines and all(r["payer"] == "Medicare" and r["service_date"] == e["exam_date"] for r in lines):
            return e, coverage_of(t, e["patient_number"])[0]
    raise LookupError


def pxr006_a():
    t = good_month()
    e, cov = _stay_exam(t)
    cov.update(skilled_stay_start=max(plus(e["exam_date"], -5), cov["start"]), skilled_stay_end=plus(e["exam_date"], 5))
    return t, e["exam_number"]


def pxr006_b():
    t = good_month()
    e, cov = _stay_exam(t)
    cov.update(skilled_stay_end=plus(e["exam_date"], -1), skilled_stay_start=max(plus(e["exam_date"], -20), cov["start"]))
    return t, e["exam_number"]


# ---------------------------------------------------------------- PXR-012

def _setups(t):
    return [r for r in t["claims"] if r["code"] == "Q0092" and r["payer"] == "Medicare" and r["status"] == "paid"]


def pxr012_a():
    t = good_month()
    r = _setups(t)[0]
    t["claims"].remove(r)
    renumber(t["claims"], r["claim_number"], int(r["line"]))
    return t, r["exam_number"]


def pxr012_b():
    t = good_month()
    r = _setups(t)[-1]
    old, line = r["claim_number"], int(r["line"])
    new = "C-9001"
    while any(x["claim_number"] == new for x in t["claims"]):
        new = f"C-{int(new[2:]) + 1}"
    r.update(claim_number=new, line="1")
    renumber(t["claims"], old, line)
    return t, r["exam_number"]


# ---------------------------------------------------------------- PXR-014

def _chest_with_one_order(t):
    return [e for e in t["exams"] if e["status"] == "finished" and e["exam_done"] == "71045" and e["exam_date"] <= "2026-10-20"
            and any(r["exam_number"] == e["exam_number"] and r["payer"] == "Medicare" and r["status"] == "paid" for r in t["claims"])
            and sum(1 for o in t["orders"] if o["exam_number"] == e["exam_number"]) == 1]


def pxr014_a():
    t = good_month()
    e = _chest_with_one_order(t)[0]
    next(o for o in t["orders"] if o["exam_number"] == e["exam_number"])["order_date"] = plus(e["exam_date"], 3)
    return t, e["exam_number"]


def pxr014_b():
    t = good_month()
    e = _chest_with_one_order(t)[1]
    first = next(o for o in t["orders"] if o["exam_number"] == e["exam_number"])
    t["orders"].append({**first, "order_number": next_number(t["orders"], "order_number", "O-", 4), "order_date": plus(e["exam_date"], 3), "order_status": "new"})
    return t, e["exam_number"]


# ---------------------------------------------------------------- PXR-015

def _sided(t):
    return [e for e in t["exams"] if e["status"] == "finished" and e["side"] in OTHER]


def pxr015_a():
    t = good_month()
    e = _sided(t)[0]
    next(o for o in t["orders"] if o["order_number"] == e["order_number"])["side"] = OTHER[e["side"]]
    return t, e["exam_number"]


def pxr015_b():
    t = good_month()
    e = _sided(t)[1]
    r = next(o for o in t["orders"] if o["order_number"] == e["order_number"])
    t["orders"].append({**r, "order_number": "O-9001", "exam_number": e["exam_number"], "order_date": plus(r["order_date"], -1), "side": OTHER[e["side"]], "order_status": "cancelled"})
    return t, e["exam_number"]


# ---------------------------------------------------------------- PXR-016

def pxr016_a():
    t = good_month()
    e = next(e for e in t["exams"] if e["status"] == "finished" and e["exam_done"] == "71045"
             and any(r["exam_number"] == e["exam_number"] and r["code"] == "71045" and r["status"] == "paid" for r in t["claims"]))
    t["reports"] = [r for r in t["reports"] if r["exam_number"] != e["exam_number"]]
    return t, e["exam_number"]


def pxr016_b():
    t = good_month()
    invoiced = {r["exam_number"] for r in t["home_invoices"]}
    e = next(e for e in t["exams"] if e["status"] == "finished" and e["exam_done"] == "93971" and any(r["exam_number"] == e["exam_number"] for r in t["claims"])
             and e["exam_number"] not in invoiced
             and any(x["trip_number"] == e["trip_number"] and x["exam_number"] != e["exam_number"] and x["status"] == "finished" for x in t["exams"]))
    e.update(status="cancelled", images_taken="0", exam_done="")
    for o in t["orders"]:
        if o["exam_number"] == e["exam_number"]:
            o["order_status"] = "cancelled"
    t["claims"] = [r for r in t["claims"] if r["exam_number"] != e["exam_number"]]
    t["reports"] = [r for r in t["reports"] if r["exam_number"] != e["exam_number"]]
    return t, e["exam_number"]


# ---------------------------------------------------------------- PXR-017

def _ekgs(t):
    """The second text of the two cases (rulebook/cases/PXR-017.md). The first text fits no exam of the good month."""
    reported = {r["exam_number"] for r in t["reports"]}
    invoiced = {r["exam_number"] for r in t["home_invoices"]}
    return [e for e in t["exams"] if e["status"] == "finished" and e["exam_done"] == "93005" and e["exam_number"] in reported and e["exam_number"] not in invoiced
            and medicare_no_stay(t, e["patient_number"])]


def _drop_claim_line(t, exam_number: str) -> None:
    (line,) = [r for r in t["claims"] if r["exam_number"] == exam_number]
    t["claims"].remove(line)
    renumber(t["claims"], line["claim_number"], int(line["line"]))


def pxr017_a():
    t = good_month()
    e = _ekgs(t)[0]
    _drop_claim_line(t, e["exam_number"])
    return t, e["exam_number"]


def pxr017_b():
    t = good_month()
    first = _ekgs(t)[0]
    e = next(e for e in _ekgs(t) if e is not first and not any(x is not e and x["patient_number"] == e["patient_number"] and x["exam_date"] == e["exam_date"] for x in t["exams"]))
    _drop_claim_line(t, e["exam_number"])
    coverage_of(t, e["patient_number"])[0].update(skilled_stay_start=e["exam_date"], skilled_stay_end=e["exam_date"])
    t["home_invoices"].append({"exam_number": e["exam_number"], "home": e["home"], "invoice_date": "2026-10-31"})
    return t, e["exam_number"]


# ---------------------------------------------------------------- PXR-018

def _first_chest_line(t, payer="Medicare"):
    return next(r for r in t["claims"] if r["code"] == "71045" and r["modifiers"] == "TC" and r["payer"] == payer and r["status"] == "paid")


def pxr018_a():
    t = good_month()
    r = _first_chest_line(t)
    assert [x["reading_group"] for x in t["reports"] if x["exam_number"] == r["exam_number"]] == ["Sample Radiology Group"]
    r["modifiers"] = ""
    return t, r["exam_number"]


def pxr018_b():
    t = good_month()
    r = next(r for r in t["claims"] if r["code"] in {"73560", "73562", "73030", "73110", "73130", "73610", "73630", "73502"}
             and len(r["modifiers"].split()) == 2 and "TC" in r["modifiers"].split() and set(r["modifiers"].split()) & {"LT", "RT"})
    r["modifiers"] = " ".join(reversed(r["modifiers"].split()))
    return t, r["exam_number"]


# ---------------------------------------------------------------- PXR-019

def _first_ultrasound_line(t):
    return next(r for r in t["claims"] if r["code"] in ULTRASOUND and r["status"] == "paid")


def pxr019_a():
    t = good_month()
    r = _first_ultrasound_line(t)
    assert r["supplier_number"] == "IDTF-0001"
    r["supplier_number"] = "PXR-0001"
    return t, r["exam_number"]


def pxr019_b():
    t = good_month()
    r = _first_ultrasound_line(t)
    p, d, y = r["patient_number"], r["service_date"], r["payer"]
    exam = next(e for e in t["exams"] if e["exam_number"] == r["exam_number"])
    order = next(o for o in t["orders"] if o["exam_number"] == exam["exam_number"])
    home = exam["home"]
    ekg_lines = [x for x in t["claims"] if x["code"] == "93005"]
    t["trips"].append({"trip_number": "T-901", "trip_date": d, "home": home, "equipment": "EKG"})
    t["orders"].append({"order_number": "O-9001", "exam_number": "X-9001", "order_date": d, "exam_ordered": "93005", "side": "", "named_practitioner": order["named_practitioner"],
                        "reason": "irregular heartbeat", "order_status": "new"})
    images = next(e["images_taken"] for e in t["exams"] if e["status"] == "finished" and e["exam_done"] == "93005")
    t["exams"].append({"exam_number": "X-9001", "order_number": "O-9001", "trip_number": "T-901", "patient_number": p, "home": home, "exam_date": d, "exam_done": "93005", "side": "",
                       "images_taken": images, "status": "finished"})
    t["reports"].append({"exam_number": "X-9001", "date_signed": d, "reading_group": "Sample Radiology Group"})
    price = next((x for x in ekg_lines if x["payer"] == y), ekg_lines[0])
    t["claims"].append({"claim_number": "C-9001", "line": "1", "exam_number": "X-9001", "trip_number": "T-901" if all(x["trip_number"] for x in ekg_lines) else "", "patient_number": p,
                        "service_date": d, "supplier_number": "PXR-0001", "code": "93005", "modifiers": "", "units": "1", "payer": y, "status": "paid", "allowed_amount": price["allowed_amount"]})
    return t, r["exam_number"]


# ---------------------------------------------------------------- PXR-020

def _second_line(status: str, amount: str):
    t = good_month()
    r = _first_chest_line(t)
    t["claims"].append({"claim_number": next_number(t["claims"], "claim_number", "C-", 4), "line": "1", "exam_number": r["exam_number"], "trip_number": r["trip_number"],
                        "patient_number": r["patient_number"], "service_date": r["service_date"], "supplier_number": "PXR-0001", "code": "71045", "modifiers": "TC", "units": "1",
                        "payer": "Medicare", "status": status, "allowed_amount": amount})
    return t, r["exam_number"]


def pxr020_a():
    return _second_line("paid", "16.47")


def pxr020_b():
    return _second_line("denied", "0.00")


# ---------------------------------------------------------------- PXR-022

def _low_charge(payer: str):
    t = good_month()
    for r in t["claims"]:
        r["charged_amount"] = ""
    r = next((r for r in t["claims"] if r["payer"] == payer and r["status"] == "paid" and r["code"] == "71045" and r["modifiers"] == "TC"), None) \
        or next(r for r in t["claims"] if r["payer"] == payer and r["status"] == "paid" and r["code"] == "71046" and r["modifiers"] == "TC")
    r.update(charged_amount="12.00", allowed_amount="12.00")
    return t, f"{r['claim_number']} line {r['line']}"


def pxr022_a():
    return _low_charge("Medicare")


def pxr022_b():
    return _low_charge("Medicare Advantage")


# ---------------------------------------------------------------- PXR-023

def pxr023_a():
    t = good_month()
    trip = next(r for r in t["claims"] if r["code"] == "R0070")["trip_number"]
    t["trips"] = [x for x in t["trips"] if x["trip_number"] != trip]
    return t, trip


def pxr023_b():
    t = good_month()
    trip = next(x for x in t["trips"] if x["equipment"] == "ultrasound")["trip_number"]
    t["trips"] = [x for x in t["trips"] if x["trip_number"] != trip]
    return t, trip


# ---------------------------------------------------------------- DQ-014

def _left_line(t):
    for r in t["claims"]:
        mods = r["modifiers"].split()
        if "TC" in mods and "LT" in mods and any(e["exam_number"] == r["exam_number"] and e["side"] == "LT" and e["status"] == "finished" for e in t["exams"]):
            return r
    raise LookupError


def dq014_a():
    t = good_month()
    r = _left_line(t)
    r["modifiers"] = " ".join("RT" if m == "LT" else m for m in r["modifiers"].split())
    return t, r["exam_number"]


def dq014_b():
    t = good_month()
    r = _left_line(t)
    r["modifiers"] = " ".join(reversed(r["modifiers"].split()))
    return t, r["exam_number"]


CASES = {rule: (globals()[rule.replace("-", "").lower() + "_a"], globals()[rule.replace("-", "").lower() + "_b"]) for rule in CHECK}


# ---------------------------------------------------------------- round 5: six more cases
# Two new cases for the narrowed text of PXR-001, and the first two cases each for PXR-007 and PXR-013.
# Each builder follows its text in rulebook/cases/, step by step. The texts were committed before these were run.
CHECK_R5 = {"PXR-001": "E12b", "PXR-007": "E14", "PXR-013": "E04"}


def r5_pxr001_a():
    t = good_month()
    for trip in t["trips"]:
        fees = [r for r in t["claims"] if r["trip_number"] == trip["trip_number"] and r["code"] == "R0075" and r["modifiers"] == "UN"]
        if trip["equipment"] == "x-ray" and len(fees) == 2:
            break
    else:
        raise LookupError
    charge = next((r.get("charged_amount", "") for r in t["claims"] if r["code"] == "R0070"), "")
    for r in fees:
        r.update(code="R0070", modifiers="", allowed_amount="266.22")
        if "charged_amount" in r:
            r["charged_amount"] = charge
    return t, trip["trip_number"]


def r5_pxr001_b():
    t = good_month()
    for fee in t["claims"]:
        if fee["code"] != "R0070":
            continue
        mine = [e for e in t["exams"] if e["trip_number"] == fee["trip_number"] and e["patient_number"] == fee["patient_number"] and e["status"] == "finished" and e["exam_done"] in ("71045", "71046")]
        if len(mine) == 1:
            break
    else:
        raise LookupError
    e = mine[0]
    e_order = next(o for o in t["orders"] if o["exam_number"] == e["exam_number"])
    e_report = next(r for r in t["reports"] if r["exam_number"] == e["exam_number"])
    e_line = next(r for r in t["claims"] if r["exam_number"] == e["exam_number"] and r["code"] == e["exam_done"])
    belly = next(x for x in t["exams"] if x["status"] == "finished" and x["exam_done"] == "74018")
    belly_line = next(r for r in t["claims"] if r["code"] == "74018")
    t["exams"].append({**e, "exam_number": "X-9001", "order_number": "O-9001", "exam_done": "74018", "side": "", "images_taken": belly["images_taken"]})
    t["orders"].append({"order_number": "O-9001", "exam_number": "X-9001", "order_date": e_order["order_date"], "exam_ordered": "74018", "side": "", "named_practitioner": e_order["named_practitioner"],
                        "reason": "belly pain", "order_status": "new"})
    t["reports"].append({**{k: "" for k in e_report}, "exam_number": "X-9001", "date_signed": e_report["date_signed"], "reading_group": e_report["reading_group"]})
    last = max(int(r["line"]) for r in t["claims"] if r["claim_number"] == e_line["claim_number"])
    base = {**e_line, "exam_number": "X-9001", "units": "1"}
    t["claims"].append({**base, "line": str(last + 1), "code": "74018", "modifiers": "TC", "allowed_amount": belly_line["allowed_amount"]})
    t["claims"].append({**base, "line": str(last + 2), "code": "Q0092", "modifiers": "", "allowed_amount": "24.77"})
    return t, fee["trip_number"]


def _billed_chest(t):
    return [e for e in t["exams"] if e["status"] == "finished" and e["exam_done"] == "71045" and any(r["exam_number"] == e["exam_number"] and r["code"] == "71045" for r in t["claims"])]


def r5_pxr007_a():
    t = good_month()
    e = _billed_chest(t)[0]
    (o,) = [o for o in t["orders"] if o["order_number"] == e["order_number"]]
    o["reason"] = ""
    return t, e["exam_number"]


def r5_pxr007_b():
    t = good_month()
    trip = next(x for x in t["trips"] if x["equipment"] == "x-ray")
    f = next(e for e in t["exams"] if e["trip_number"] == trip["trip_number"] and e["status"] == "finished")
    n = next(o for o in t["orders"] if o["exam_number"] == f["exam_number"])["named_practitioner"]
    k = "73610" if f["exam_done"] == "73030" else "73030"
    t["orders"].append({"order_number": "O-9001", "exam_number": "X-9001", "order_date": trip["trip_date"], "exam_ordered": k, "side": "LT", "named_practitioner": n, "reason": "", "order_status": "cancelled"})
    t["exams"].append({"exam_number": "X-9001", "order_number": "O-9001", "trip_number": trip["trip_number"], "patient_number": f["patient_number"], "home": trip["home"], "exam_date": trip["trip_date"],
                       "exam_done": k, "side": "LT", "images_taken": "0", "status": "cancelled"})
    return t, "X-9001"


def _billed_chest_on_a_claim(t):
    billed = {r["exam_number"] for r in t["claims"]}
    return [e for e in t["exams"] if e["status"] == "finished" and e["exam_done"] == "71045" and e["exam_number"] in billed]


def r5_pxr013_a():
    t = good_month()
    e = _billed_chest_on_a_claim(t)[0]
    (o,) = [o for o in t["orders"] if o["exam_number"] == e["exam_number"]]
    o["order_status"] = "cancelled"
    return t, e["exam_number"]


def r5_pxr013_b():
    t = good_month()
    new = [e for e in _billed_chest_on_a_claim(t) if [o["order_status"] for o in t["orders"] if o["exam_number"] == e["exam_number"]] == ["new"]]
    e = new[1]
    next(o for o in t["orders"] if o["exam_number"] == e["exam_number"])["order_status"] = "changed"
    return t, e["exam_number"]


CASES_R5 = {rule: (globals()["r5_" + rule.replace("-", "").lower() + "_a"], globals()["r5_" + rule.replace("-", "").lower() + "_b"]) for rule in CHECK_R5}

# ---------------------------------------------------------------- running a case

def as_files(t: dict[str, list[dict]]) -> dict[str, bytes]:
    d = {}
    for name, columns in reader_csv.LAYOUT.items():
        columns = list(columns) + [x for x in reader_csv.OPTIONAL.get(name, []) if any(x in r for r in t[name])]
        s = io.StringIO()
        w = csv.DictWriter(s, fieldnames=columns, lineterminator="\n")
        w.writeheader()
        for row in t[name]:
            w.writerow({col: row.get(col, "") for col in columns})
        d[name] = s.getvalue().encode("utf-8")
    d[c.COVER] = c.make_cover(d)
    return d


def run_case(rule: str, which: str, round5: bool = False) -> dict:
    """One whole run of the review on the case's files. which: 'A' (breaks the rule) or 'B' (the look-alike).
    round5: the six cases of round 5 (CASES_R5) in place of the first thirty."""
    try:
        t, target = (CASES_R5 if round5 else CASES)[rule][0 if which == "A" else 1]()
    except (LookupError, StopIteration):
        # The good month has no record that the text's pick fits. The case was not run.
        return {"rule": rule, "case": which, "target": "", "answer": "not run", "reasons": ["the good month has no record that fits the pick"], "under_rule": [], "others": [], "right": None}
    o = r3.run(as_files(t))[0]
    check = (CHECK_R5 if round5 else CHECK)[rule]
    if check == "charges":
        mine = [x for x in o.charges if any(target == ref or target in ref for ref in x.refs)]
        under_rule = [f"{x.code}: {x.lines} line, left out {x.difference:.2f}" for x in o.charges]
    else:
        mine = [f for f in o.findings if f.check == check and (target in f.key or target in f.subject)]
        under_rule = [f.key for f in o.findings if f.check == check]
    report = o.report is not None
    right = (report and len(mine) == 1 and len(under_rule) == 1) if which == "A" else (report and not under_rule)
    return {"rule": rule, "case": which, "target": target, "answer": o.answer, "reasons": list(o.reasons), "under_rule": under_rule, "others": sorted(f.key for f in o.findings if f.check != check),
            "right": right}


if __name__ == "__main__":
    for rule in CHECK:
        for which in "AB":
            x = run_case(rule, which)
            print(f"{rule}-{which}  {'right' if x['right'] else 'not run' if x['right'] is None else 'WRONG':7}  {x['answer']:18} under the rule: {x['under_rule']}  others: {x['others']}  {x['reasons'] if x['reasons'] else ''}")
    print("round 5:")
    for rule in CHECK_R5:
        for which in "AB":
            x = run_case(rule, which, round5=True)
            print(f"{rule}-{which}  {'right' if x['right'] else 'not run' if x['right'] is None else 'WRONG':7}  {x['answer']:18} under the rule: {x['under_rule']}  others: {x['others']}  {x['reasons'] if x['reasons'] else ''}")
