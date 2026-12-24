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
