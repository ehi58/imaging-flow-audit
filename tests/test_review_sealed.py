"""Twelve sealed cases, written by a separate AI agent that did not write the checks.

The cases were written after reading the first seven new checks, and were
opened only after the checks of round 2 were committed, pushed and frozen
(commit 04440ed). Each case is planted alone in a clean month, here in the
tests and nowhere else. No check was changed for a case. A miss stays a miss:
the table below pins what the frozen checks really do, and
docs/error-catalog.md shows the same table.

"found": the case should give one finding, and gives exactly that one.
"missed": the case should give one finding, and gives none.
"no finding": the case should give none, and gives none.
"false alarm": the case should give none, and gives one or more.
"""
import tempfile
from datetime import date, timedelta
from pathlib import Path

import pytest

from review import reader_csv
from review.checks import run_all
from review.generate import generate
from review.model import MEDICARE
from review.plants import Ctx
from review.prices import Prices
from review.settings import Settings

ROOT = Path(__file__).resolve().parents[1]


def _day(e: dict, add: int) -> str:
    return (date.fromisoformat(e["exam_date"]) + timedelta(days=add)).isoformat()


def _copy(ln: dict, **change) -> dict:
    row = {k: v for k, v in ln.items() if k not in ("claim_number", "line")}
    row.update(change)
    return row


def _solo_xray(ctx: Ctx) -> dict:
    """A traditional Medicare x-ray, the only exam on its trip, billed and paid."""
    return ctx.pick_exam(lambda e: ctx.kind(e["exam_done"]) == "x-ray" and ctx.billed_medicare(e) and len(ctx.on_trip(e["trip_number"])) == 1)


def _second_xray(ctx: Ctx, first: dict) -> dict:
    """Add a second finished x-ray for the same patient on the same trip, with its
    own order and its own signed report. It is not billed here."""
    code = "73030" if first["exam_done"] != "73030" else "73610"
    exam = dict(first, exam_number="X-9001", order_number="O-9001", exam_done=code, side="LT", images_taken=3)
    ctx.rows["exams"].append(exam)
    order = dict(next(o for o in ctx.rows["orders"] if o["exam_number"] == first["exam_number"]), order_number="O-9001", exam_number="X-9001", exam_ordered=code, side="LT")
    ctx.rows["orders"].append(order)
    ctx.rows["reports"].append(dict(next(r for r in ctx.rows["reports"] if r["exam_number"] == first["exam_number"]), exam_number="X-9001"))
    return exam


def _only_exam_this_month(ctx: Ctx, e: dict) -> bool:
    return sum(1 for x in ctx.rows["exams"] if x["patient_number"] == e["patient_number"]) == 1


# ---- the twelve cases. Each returns the checks that may name it. ----------------

def case_1(ctx):
    """One finished x-ray, billed to Medicare and also to a Medicare Advantage plan, on two claims. Both paid."""
    e = ctx.pick_exam(lambda e: ctx.kind(e["exam_done"]) == "x-ray" and ctx.billed_medicare(e) and ctx.alone_for_patient(e))
    ctx.add_line(None, **_copy(ctx.exam_line(e["exam_number"]), payer="Medicare Advantage"))


def case_2(ctx):
    """One finished ultrasound on two claims. The first was denied. The second was paid."""
    e = ctx.pick_exam(lambda e: ctx.kind(e["exam_done"]) == "ultrasound" and ctx.billed_medicare(e) and ctx.alone_for_patient(e))
    ln = ctx.exam_line(e["exam_number"])
    paid = _copy(ln)
    ln["status"], ln["allowed_amount"] = "denied", "0.00"
    ctx.add_line(None, **paid)
    return ln


def case_3(ctx):
    """One patient, two x-rays, one trip. Each x-ray has its own claim, and each claim carries a trip fee for one patient. Both paid."""
    first = _solo_xray(ctx)
    second = _second_xray(ctx, first)
    line = ctx.exam_line(first["exam_number"])
    a = ctx.add_line(None, **_copy(line, exam_number=second["exam_number"], code=second["exam_done"], modifiers="TC LT", allowed_amount=ctx.prices.scan(second["exam_done"])))
    ctx.add_line(a, code="Q0092", modifiers="", allowed_amount=ctx.prices.setup)
    ctx.add_line(a, exam_number="", **ctx.trip_fee(1))


def case_4(ctx):
    """A paid Medicare bill for a chest x-ray with set-up names an exam number that isn't in the exams file. Its trip and patient are real."""
    e = _solo_xray(ctx)
    a = ctx.add_line(None, **_copy(ctx.exam_line(e["exam_number"]), exam_number="X-9999", code="71045", modifiers="TC", allowed_amount=ctx.prices.scan("71045")))
    ctx.add_line(a, code="Q0092", modifiers="", allowed_amount=ctx.prices.setup)


def case_5(ctx):
    """An x-ray was cancelled at the bedside. The exam and the set-up were not billed. The trip fee was billed and paid. No one else had an x-ray on that trip."""
    e = _solo_xray(ctx)
    e["status"], e["images_taken"] = "cancelled", ""
    ctx.remove("claims", lambda c: c["exam_number"] == e["exam_number"])
    ctx.remove("reports", lambda r: r["exam_number"] == e["exam_number"])
    for o in ctx.rows["orders"]:
        if o["exam_number"] == e["exam_number"]:
            o["order_status"] = "cancelled"
    ctx.renumber()


def case_6(ctx):
    """An x-ray has two orders. The first is dated before the exam and was replaced. The one in force is dated two days after the exam."""
    e = ctx.pick_exam(lambda e: ctx.kind(e["exam_done"]) == "x-ray" and ctx.billed_medicare(e) and ctx.alone_for_patient(e))
    i = next(i for i, o in enumerate(ctx.rows["orders"]) if o["exam_number"] == e["exam_number"])
    first = dict(ctx.rows["orders"][i], order_number=ctx.rows["orders"][i]["order_number"] + "-1", order_status="replaced", order_date=_day(e, -1))
    ctx.rows["orders"][i].update(order_status="changed", order_date=_day(e, 2))
    ctx.rows["orders"].insert(i, first)


def case_7(ctx):
    """The record shows a chest x-ray with two views and two images. The bill says abdomen x-ray, one view."""
    e = ctx.pick_exam(lambda e: e["exam_done"] == "71046" and str(e["images_taken"]) == "2" and ctx.billed_medicare(e) and ctx.alone_for_patient(e))
    ln = ctx.exam_line(e["exam_number"])
    ln["code"], ln["allowed_amount"] = "74018", f"{ctx.prices.scan('74018'):.2f}"


def case_8(ctx):
    """One patient, two x-rays, one trip. One was billed with its set-up fee and the trip fee. The other was never billed."""
    first = _solo_xray(ctx)
    _second_xray(ctx, first)


def case_9(ctx):
    """Three Medicare patients were x-rayed on one trip. One bill carries its third of the trip fee. The other two have no trip fee."""
    def want(t):
        trip = t["trip_number"]
        exams = ctx.on_trip(trip)
        return len(ctx.xray_patients(trip)) == 3 and len(exams) == 3 and all(ctx.kind(e["exam_done"]) == "x-ray" and not ctx.on_stay(e) for e in exams)

    t = ctx.pick_trip(want)
    trip = t["trip_number"]
    # Make all three traditional Medicare patients: their coverage and every line of their bills on this trip.
    for e in ctx.on_trip(trip):
        next(c for c in ctx.rows["coverage"] if c["patient_number"] == e["patient_number"])["payer"] = MEDICARE
    for c in ctx.rows["claims"]:
        if c["trip_number"] == trip:
            code = c["code"]
            price = ctx.prices.setup if code == "Q0092" else ctx.prices.trip_share(3) if code == "R0075" else ctx.prices.scan(code)
            c["payer"], c["allowed_amount"] = MEDICARE, f"{price:.2f}"
    keep = ctx.trip_lines(trip)[0]
    ctx.remove("claims", lambda c: c in ctx.trip_lines(trip) and c is not keep)
    ctx.renumber()


def case_10(ctx):
    """Two patients were x-rayed on one trip. One is on a covered skilled stay, and her exam was invoiced to the home. The other has the right half share."""
    def near(e):
        # The patient's other exams within a day of this one: the stay must not cover them.
        return [x for x in ctx.rows["exams"] if x["patient_number"] == e["patient_number"] and x is not e and _day(e, -1) <= x["exam_date"] <= _day(e, 1)]

    def candidates(trip):
        exams = ctx.on_trip(trip)
        if not (len(exams) == 2 and len(ctx.xray_patients(trip)) == 2 and len(ctx.trip_lines(trip)) == 2):
            return []
        if not all(ctx.kind(e["exam_done"]) == "x-ray" and not ctx.on_stay(e) for e in exams):
            return []
        return [e for e in exams if ctx.billed_medicare(e) and not near(e)]

    t = ctx.pick_trip(lambda t: bool(candidates(t["trip_number"])))
    stay = candidates(t["trip_number"])[0]
    cov = next(c for c in ctx.rows["coverage"] if c["patient_number"] == stay["patient_number"])
    cov["skilled_stay_start"], cov["skilled_stay_end"] = _day(stay, -1), _day(stay, 1)
    ctx.remove("claims", lambda c: c["patient_number"] == stay["patient_number"] and c["trip_number"] == t["trip_number"])
    ctx.rows["home_invoices"].append({"exam_number": stay["exam_number"], "home": stay["home"], "invoice_date": _day(stay, 6)})
    ctx.renumber()
    return stay


def case_11(ctx):
    """Both legs had an artery scan. The one-leg code was billed and denied."""
    e = ctx.pick_exam(lambda e: e["exam_done"] == "93925" and ctx.billed_medicare(e))
    ln = ctx.exam_line(e["exam_number"])
    ln["code"], ln["status"], ln["allowed_amount"] = "93926", "denied", "0.00"


def case_12(ctx):
    """An exam was done the day after a covered skilled stay ended. It was billed to Medicare."""
    e = ctx.pick_exam(lambda e: ctx.billed_medicare(e) and not ctx.on_stay(e) and _only_exam_this_month(ctx, e))
    cov = next(c for c in ctx.rows["coverage"] if c["patient_number"] == e["patient_number"])
    cov["skilled_stay_start"], cov["skilled_stay_end"] = _day(e, -20), _day(e, -1)
    return cov


# No.: (the planting function, how many findings the case should give, the checks that may give it)
CASES = {
    1: (case_1, 1, {"E23a"}),
    2: (case_2, 0, set()),
    3: (case_3, 1, {"E23b"}),
    4: (case_4, 1, {"E24"}),
    5: (case_5, 1, {"E16"}),
    6: (case_6, 1, {"E25"}),
    7: (case_7, 1, {"E26"}),
    8: (case_8, 1, {"E17"}),
    9: (case_9, 1, {"E18"}),
    10: (case_10, 0, set()),
    11: (case_11, 1, {"E19"}),
    12: (case_12, 0, set()),
}

# What the frozen checks really did. A miss is not fixed here. It is listed in the
# catalog, and in the workbook under "What we couldn't check".
RESULT = {
    1: "found",
    2: "no finding",
    3: "found",
    4: "found",
    5: "found",
    6: "missed",
    7: "found",
    8: "found",
    9: "found",
    10: "no finding",
    11: "found",
    12: "no finding",
}


def plant_sealed(number: int, seed_add: int = 11, after=None):
    prices, settings = Prices(), Settings()
    rows, lookalikes = generate(prices=prices, settings=settings)
    ctx = Ctx(rows, 20261222 + seed_add, protected_exams={x for la in lookalikes for x in la["exams"]}, protected_trips={x for la in lookalikes for x in la["trips"]}, prices=prices, settings=settings)
    made = CASES[number][0](ctx)
    if after:
        after(ctx, made)
    with tempfile.TemporaryDirectory() as tmp:
        reader_csv.write_month(rows, Path(tmp))
        month = reader_csv.read_month(Path(tmp))
    return run_all(month, prices, settings)[1]


def score(number: int, findings: list) -> str:
    _, should, checks = CASES[number]
    if should == 0:
        return "no finding" if not findings else "false alarm"
    if not findings:
        return "missed"
    if len(findings) == 1 and findings[0].check in checks:
        return "found"
    return "found, with something else" if any(f.check in checks for f in findings) else "missed, with a false alarm"


@pytest.mark.parametrize("number", sorted(CASES))
def test_a_sealed_case_scores_as_the_table_says(number):
    for seed_add in (11, 12, 13):
        findings = plant_sealed(number, seed_add)
        assert score(number, findings) == RESULT[number], (number, seed_add, [f.key for f in findings])


def test_each_case_that_gives_no_finding_is_one_step_from_a_finding():
    """A control for the three quiet cases. A case that was planted wrongly, or not at
    all, would also give no finding. So each one is changed by one step into a real
    mistake, and that must give a finding."""
    def first_line_paid_too(ctx, ln):
        ln["status"], ln["allowed_amount"] = "paid", f"{ctx.prices.scan(ln['code']):.2f}"

    def no_invoice(ctx, stay):
        ctx.remove("home_invoices", lambda i: i["exam_number"] == stay["exam_number"])

    def stay_one_day_longer(ctx, cov):
        cov["skilled_stay_end"] = (date.fromisoformat(cov["skilled_stay_end"]) + timedelta(days=1)).isoformat()

    assert [f.check for f in plant_sealed(2, after=first_line_paid_too)] == ["E23a"]
    assert [f.check for f in plant_sealed(10, after=no_invoice)] == ["E17"]
    assert [f.check for f in plant_sealed(12, after=stay_one_day_longer)] == ["E20"]


def test_the_amounts_the_sealed_cases_name():
    prices = Prices()
    assert plant_sealed(3)[0].amount == prices.trip, "one trip fee"
    f8 = plant_sealed(8)[0]
    assert f8.amount == round(prices.scan("73030") + prices.setup, 2) or f8.amount == round(prices.scan("73610") + prices.setup, 2), "the scan and one set-up fee, and no trip fee"
    assert plant_sealed(9)[0].amount == round(2 * prices.trip_share(3), 2), "two thirds of the trip fee"
    f11 = plant_sealed(11)[0]
    assert f11.amount is None and f11.amount_note == "Denied. Nothing was paid."
    # Case 1 had no amount in round 2. The owner of the review then ruled that it shows
    # the Medicare amount with a note (round 3). The score of the case did not change.
    f1 = plant_sealed(1)[0]
    assert f1.amount in [p.scan_only for p in prices.rows if p.kind == "x-ray"] and f1.amount_note == ""
    assert "If it is Medicare's, this is the amount." in f1.next_step


def test_the_score_itself_can_tell_the_four_results_apart():
    """A control on the scoring: a table that could only ever say "found" would prove nothing."""
    class F:
        def __init__(self, check):
            self.check = check

    assert score(1, [F("E23a")]) == "found" and score(1, []) == "missed" and score(1, [F("E02")]) == "missed, with a false alarm"
    assert score(1, [F("E23a"), F("E02")]) == "found, with something else"
    assert score(2, []) == "no finding" and score(2, [F("E23a")]) == "false alarm"


def test_the_catalog_shows_the_same_table():
    catalog = (ROOT / "docs" / "error-catalog.md").read_text(encoding="utf-8")
    section = catalog[catalog.index("### The sealed cases of round 2"):]
    for number, result in RESULT.items():
        row = next(ln for ln in section.splitlines() if ln.startswith(f"| {number} |"))
        shown = row.split("|")[-2].strip()
        assert shown.lower().replace("*", "").startswith(result), (number, shown)
