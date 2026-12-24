"""Round 3 of the billing review: ordinary tests for the changes the owner of
the review ruled on (24 December 2026).

Each change has at least one case that must give a finding and one that must
stay quiet. Every case is planted alone in a clean month. These are not
hold-outs: the checks were changed with these cases in mind. The table of the
twelve sealed cases is the record of round 2 and is not scored again here.
"""
import tempfile
from pathlib import Path

from review import reader_csv
from review.checks import run_all
from review.generate import generate
from review.plants import Ctx, plant
from review.prices import Prices
from review.settings import Settings


def alone(change, seed_add: int = 7):
    """Change a clean month with `change(ctx)`. Return (what it returned, the findings)."""
    prices, settings = Prices(), Settings()
    rows, lookalikes = generate(prices=prices, settings=settings)
    ctx = Ctx(rows, 20261222 + seed_add, protected_exams={x for la in lookalikes for x in la["exams"]}, protected_trips={x for la in lookalikes for x in la["trips"]}, prices=prices, settings=settings)
    made = change(ctx)
    with tempfile.TemporaryDirectory() as tmp:
        reader_csv.write_month(rows, Path(tmp))
        month = reader_csv.read_month(Path(tmp))
    return made, run_all(month, prices, settings)[1]


def variant(check: str, name: str):
    return lambda ctx: plant(ctx, check, name)


# ---- E25: the last order on or before the day of the exam decides ----------------

def test_e25_a_late_order_is_a_finding_when_the_early_order_was_for_another_exam():
    for seed_add in (7, 8):
        t, found = alone(variant("E25", "early_order_for_another_exam"), seed_add)
        assert [f.key for f in found] == [t["expected_key"]]
        f = found[0]
        assert f.sure == "A person should check" and f.total == "At risk if Medicare asks for the records" and f.amount is not None
        assert "2 days earlier" in f.what and "is for another exam or side" in f.what


def test_e25_a_late_order_is_a_finding_when_the_early_order_gave_no_reason():
    """The order in force has a reason, so the check for a missing reason says nothing. One finding."""
    def change(ctx):
        before = {o["order_number"] for o in ctx.rows["orders"]}
        plant(ctx, "E25", "early_order_replaced_after_exam")
        first = next(o for o in ctx.rows["orders"] if o["order_number"] not in before)
        assert first["order_status"] == "replaced" and first["reason"]
        first["reason"] = ""
        return first["exam_number"]

    exam, found = alone(change)
    assert [f.key for f in found] == [f"E25:{exam}"] and "gives no reason" in found[0].what


def test_e25_stays_quiet_when_an_order_on_time_covers_the_exam_and_was_replaced_later():
    for seed_add in (7, 8):
        _, found = alone(variant("E25", "early_order_replaced_after_exam"), seed_add)
        assert found == []


def test_e25_still_finds_the_order_that_is_simply_late():
    t, found = alone(variant("E25", "order_dated_after_xray"))
    assert [f.key for f in found] == [t["expected_key"]] and "An earlier order" not in found[0].what


# ---- E23: a whole claim sent twice is one finding ------------------------------------

def test_e23_a_whole_claim_sent_twice_is_one_finding_with_every_extra_line():
    prices = Prices()
    for seed_add in (7, 8):
        t, found = alone(variant("E23a", "whole_claim_with_trip_fee_sent_twice"), seed_add)
        assert [f.key for f in found] == [t["expected_key"]], "one finding, from the first part. The second part says nothing"
        f = found[0]
        assert len(f.claim_lines) == 6, "two exam lines, two set-up lines, two trip fee lines"
        assert "set-up fee and the patient's trip fee were paid twice too" in f.what
        assert f.total == "May have to go back" and f.sure == "Clear from the records"
        # The amount is every extra line: the scan, one set-up fee and one share of the trip fee.
        assert f.amount > prices.setup + prices.trip_share(6)
        shares = [prices.trip_share(n) for n in range(1, 7)]
        scans = [p.scan_only for p in prices.rows if p.kind == "x-ray"]
        assert any(abs(f.amount - (scan + prices.setup + share)) < 0.005 for scan in scans for share in shares)


def test_e23_a_second_trip_fee_by_itself_is_still_named_by_the_second_part():
    t, found = alone(variant("E23b", "two_trip_fees_one_patient"))
    assert [f.key for f in found] == [t["expected_key"]] and found[0].check == "E23b"


def test_e23_stays_quiet_when_the_second_copy_of_the_claim_was_denied():
    def change(ctx):
        plant(ctx, "E23a", "whole_claim_with_trip_fee_sent_twice")
        last = ctx.rows["claims"][-1]["claim_number"]
        for c in ctx.rows["claims"]:
            if c["claim_number"] == last:
                c["status"], c["allowed_amount"] = "denied", "0.00"

    _, found = alone(change)
    assert found == []


# ---- E23: Medicare and another plan both paid for one exam ----------------------------

NOTE = "Medicare and the plan both paid for this exam. One of the two has to go back. If it is Medicare's, this is the amount."


def test_e23_medicare_and_a_plan_both_paid_shows_the_medicare_amount_with_a_note():
    prices = Prices()
    for seed_add in (7, 8):
        t, found = alone(variant("E23a", "paid_by_medicare_and_a_plan"), seed_add)
        assert [f.key for f in found] == [t["expected_key"]]
        f = found[0]
        assert f.amount in [p.scan_only for p in prices.rows if p.kind == "x-ray"] and f.amount_note == ""
        assert f.total == "May have to go back" and f.next_step.startswith(NOTE)
        assert f.payer == "Medicare, Medicare Advantage" and "1 to Medicare and 1 to another plan" in f.what


def test_e23_two_plans_paid_and_medicare_did_not_is_a_finding_with_no_amount():
    def change(ctx):
        t = plant(ctx, "E23a", "paid_by_medicare_and_a_plan")
        exam = t["expected_key"].split(":")[1]
        for c in ctx.rows["claims"]:
            if c["exam_number"] == exam and c["code"] != "Q0092" and c["payer"] == "Medicare":
                c["payer"] = "Commercial"
        return t

    t, found = alone(change)
    mine = [f for f in found if f.key == t["expected_key"]]
    assert len(mine) == 1 and mine[0].amount is None and mine[0].amount_note == "No public price" and NOTE not in mine[0].next_step


def test_e23_stays_quiet_when_the_plan_denied_its_bill():
    def change(ctx):
        plant(ctx, "E23a", "paid_by_medicare_and_a_plan")
        ctx.rows["claims"][-1].update(status="denied", allowed_amount="0.00")

    _, found = alone(change)
    assert found == []


# ---- E24: a mistyped exam number is one finding ------------------------------------------

def test_e24_a_mistyped_exam_number_is_one_finding_that_names_both_numbers():
    for seed_add in (7, 8):
        t, found = alone(variant("E24", "exam_number_mistyped"), seed_add)
        assert [f.key for f in found] == ["E24:X-9999"], "one finding. The check for exams that were never billed says nothing"
        f = found[0]
        real = t["note"].split()[4]
        assert real.startswith("X-") and real != "X-9999" and "X-9999" in f.what and real in f.what and real in f.next_step
        assert f.amount is None and f.amount_note == "No amount" and f.total == "None" and f.sure == "A person should check"
        assert len(f.claim_lines) == 2, "the exam line and its set-up line"


def test_e24_the_fit_must_be_exact_or_the_bill_and_the_exam_stay_two_findings():
    """A control. The number on the bill is not on file, and the bill is for another exam
    code than the exam that has no bill. Then nothing says they belong together."""
    def change(ctx):
        t = plant(ctx, "E24", "exam_number_mistyped")
        line = next(c for c in ctx.rows["claims"] if c["exam_number"] == "X-9999" and c["code"] != "Q0092")
        line["code"] = "74018" if line["code"] != "74018" else "71045"
        line["modifiers"], line["allowed_amount"] = "TC", f"{ctx.prices.scan(line['code']):.2f}"
        return t["note"].split()[4]

    real, found = alone(change)
    assert sorted(f.key for f in found) == sorted(["E24:X-9999", f"E17:{real}"])
    e24 = next(f for f in found if f.check == "E24")
    assert e24.amount is not None and e24.total == "May have to go back"


def test_e24_and_e17_stay_quiet_when_the_bill_names_the_right_exam():
    def change(ctx):
        t = plant(ctx, "E24", "exam_number_mistyped")
        for c in ctx.rows["claims"]:
            if c["exam_number"] == "X-9999":
                c["exam_number"] = t["note"].split()[4]

    _, found = alone(change)
    assert found == []


# ---- the payer sentence of a shared trip (E12b and E12c) ------------------------------------

def test_a_mixed_trip_names_its_payers_and_says_what_the_amount_covers():
    t, found = alone(variant("E12b", "three_patients_two_medicare"))
    assert [f.key for f in found] == [t["expected_key"]]
    f = found[0]
    assert f.what == "3 patients were x-rayed on this trip. 3 bills each carry the one-patient trip fee (R0070). 2 of them went to Medicare and 1 to another plan."
    assert f.next_step == ("Correct each bill to the shared-trip code for 3 patients. The right fee is $88.74 for each patient. "
                           "The amount covers the 2 Medicare bills: $266.22 minus $88.74, twice. The other plan has no public price.")
    assert f.amount == round(2 * (266.22 - 88.74), 2) == 354.96
    assert f.covers == "The amount covers the 2 Medicare bills: $266.22 minus $88.74, twice. The other plan has no public price."

    t, found = alone(variant("E12b", "two_patients_one_medicare"))
    f = found[0]
    assert f.what.endswith("1 of them went to Medicare and 1 to another plan.")
    assert f.next_step.endswith("The amount covers the 1 Medicare bill: $266.22 minus $133.11. The other plan has no public price.")
    assert f.amount == 133.11


def test_a_medicare_only_trip_says_nothing_about_payers():
    t, found = alone(variant("E12b", "two_patients_both_medicare"))
    assert [f.key for f in found] == [t["expected_key"]]
    f = found[0]
    assert f.what == "2 patients were x-rayed on this trip. 2 bills each carry the one-patient trip fee (R0070)."
    assert f.next_step == "Correct each bill to the shared-trip code for 2 patients. The right fee is $133.11 for each patient."
    assert f.amount == 266.22 and f.covers == ""
    for name in ("counted_only_part_b", "billed_for_too_many"):
        _, found = alone(variant("E12c", name))
        assert "went to Medicare" not in found[0].what and "The amount covers" not in found[0].next_step


def test_a_mixed_trip_with_the_wrong_count_says_it_too():
    """Two x-ray patients, one on Medicare and one on another plan. Both bills say three patients."""
    def change(ctx):
        def want(t):
            trip = t["trip_number"]
            lines = ctx.trip_lines(trip)
            return len(ctx.xray_patients(trip)) == 2 and ctx.trip_is_plain(trip) and len(lines) == 2 and sorted(c["payer"] == "Medicare" for c in lines) == [False, True]

        t = ctx.pick_trip(want)
        for c in ctx.trip_lines(t["trip_number"]):
            c.update(ctx.trip_fee(3))
        return t["trip_number"]

    trip, found = alone(change)
    assert [f.key for f in found] == [f"E12c:{trip}"]
    f = found[0]
    assert f.what.endswith("The trip record shows 2 x-ray patients. 1 of the 2 bills went to Medicare and 1 to another plan.")
    assert f.next_step.endswith("The amount covers the 1 Medicare bill: $133.11 minus $88.74. The other plan has no public price.")
    assert f.total == "You could still collect" and f.amount == round(133.11 - 88.74, 2)


# ---- the words of E17 -----------------------------------------------------------------------

def test_e17_starts_with_what_to_check_and_names_the_day_the_claims_file_ends():
    t, found = alone(variant("E17", "xray_solo_trip"))
    f = found[0]
    assert f.rule == "Medicare takes a claim for one calendar year after the day of the exam. After that day Medicare denies the claim, with a few exceptions."
    assert f.next_step.startswith("First check that it wasn't billed after 30 November 2026, and that the patient's coverage is right. Then bill Medicare for the exam ($")
    # The day is read from the settings, not written into the check.
    from review.checks import e17_never_billed
    from review.sample_plan import planted_month

    rows, _, _ = planted_month()
    with tempfile.TemporaryDirectory() as tmp:
        reader_csv.write_month(rows, Path(tmp))
        month = reader_csv.read_month(Path(tmp))
    later, _ = e17_never_billed.run(month, Prices(), Settings(claims_through="31 December 2026"))
    steps = [x.next_step for x in later if x.payer == "Medicare"]
    assert steps and all("after 31 December 2026," in step for step in steps)
