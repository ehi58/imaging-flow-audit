"""The hold-outs of the billing review checks, scored apart from the sample.

A hold-out is written after its check is frozen. A miss stays a miss: this
test pins the table in docs/error-catalog.md, so a check that starts to catch
its hold-out, or stops, shows up here and the table is corrected. It must
never be fixed by tuning the check to the hold-out.

Round 2 closed the four misses of round 1. Three checks were changed and one
check was added, with those four cases in mind. So those four are ordinary
tests now (the second half of this file). They no longer measure anything a
hold-out measures.
"""
import tempfile
from pathlib import Path

import pytest

from review import holdouts, reader_csv, sample_plan
from review.checks import run_all
from review.generate import generate
from review.plants import Ctx, plant
from review.prices import Prices
from review.settings import Settings

ROOT = Path(__file__).resolve().parents[1]

# check -> (hold-out, caught). The checks E20 to E22 were not changed in round 2.
TABLE = {
    "E20": ("billed_to_medicare_and_invoiced", True),
    "E21": ("reading_only_modifier", True),
    "E22": ("under_xray_number_and_paid", True),
    "E27": ("order_changed_on_the_exam_day_to_the_other_side", True),      # round 4: written after E27 was frozen, scored once
    "E29": ("the_only_bill_for_the_named_exam_was_denied", True),          # round 5: written after E29 was frozen, scored once
}
# The round-1 result of the four that were closed: check -> hold-out. All four were missed.
ROUND_1_MISSES = {
    "E16": "second_setup_names_the_xray",
    "E17": "only_the_setup_fee_was_billed",
    "E18": "one_patient_of_two_has_no_trip_fee",
    "E19": "one_leg_billed_both_scanned",
}
# Where each of the four is planted now, as an ordinary variant.
NOW_ORDINARY = [
    ("E23b", "second_setup_names_the_xray"),
    ("E17", "only_the_fees_were_billed"),
    ("E18", "one_patient_of_two_has_no_trip_fee"),
    ("E19", "one_leg_billed_both_scanned"),
]
# Variants that are in tests only, not in the sample.
TESTS_ONLY = [
    ("E23a", "whole_claim_sent_twice"),
    ("E23b", "one_setup_line_of_two_units_one_xray"),
    ("E24", "exam_not_in_file"),
    ("E26", "chest_billed_as_hip"),
    ("E27", "order_names_other_side"),            # round 4
    ("E27", "order_names_another_body_part"),
]


@pytest.fixture(scope="module")
def scored():
    return holdouts.score()


def test_each_unchanged_check_keeps_its_holdout_and_the_table_is_true(scored):
    assert {r["check"]: (r["holdout"], r["caught"]) for r in scored} == TABLE


def test_a_holdout_makes_no_other_check_fire(scored):
    assert all(r["other_findings"] == [] for r in scored), [(r["check"], r["other_findings"]) for r in scored]


def test_the_holdouts_are_not_in_the_sample():
    assert not [v for _, v in sample_plan.PLAN if v in {name for name, _ in TABLE.values()}]
    _, _, truth = sample_plan.planted_month()
    assert all(t["holdout"] == "0" for t in truth)


def test_the_catalog_keeps_the_round_1_table_as_it_was_scored():
    catalog = (ROOT / "docs" / "error-catalog.md").read_text(encoding="utf-8")
    for check, (name, caught) in TABLE.items():
        row = next(ln for ln in catalog.splitlines() if f"`{name}`" in ln and ln.startswith(f"| {check} "))
        assert "Caught." in row and "**Missed.**" not in row, row
    for check, name in ROUND_1_MISSES.items():
        row = next(ln for ln in catalog.splitlines() if f"`{name}`" in ln and ln.startswith(f"| {check} "))
        assert "**Missed.**" in row, row
    assert "ordinary tests\nnow, not hold-outs" in catalog


def _alone(check: str, variant: str, seed_add: int):
    """Plant one variant alone in a clean month. Return (expected key, the keys found)."""
    prices, settings = Prices(), Settings()
    rows, lookalikes = generate(prices=prices, settings=settings)
    ctx = Ctx(rows, 20261222 + seed_add, protected_exams={x for la in lookalikes for x in la["exams"]}, protected_trips={x for la in lookalikes for x in la["trips"]}, prices=prices, settings=settings)
    t = plant(ctx, check, variant)
    with tempfile.TemporaryDirectory() as tmp:
        reader_csv.write_month(rows, Path(tmp))
        month = reader_csv.read_month(Path(tmp))
    return t["expected_key"], [f.key for f in run_all(month, prices, settings)[1]]


@pytest.mark.parametrize("check,variant", NOW_ORDINARY + TESTS_ONLY)
def test_a_variant_planted_alone_gives_its_one_finding(check, variant):
    for seed_add in (7, 8):
        expected, found = _alone(check, variant, seed_add)
        assert found == [expected], (check, variant, seed_add)


@pytest.mark.parametrize("check,variant", sorted(set(sample_plan.PLAN)))
def test_each_planted_kind_alone_gives_its_one_finding(check, variant):
    expected, found = _alone(check, variant, 7)
    assert found == [expected]


def test_e27_an_order_for_both_sides_planted_alone_is_a_finding_and_with_an_exam_for_each_side_it_is_none():
    # Round 4 expected no finding: an order for both sides covered an exam of either side. Round 5, part 1b, changed the rule:
    # it is a finding when no other finished exam covers the second side.
    for seed_add in (7, 8):
        expected, found = _alone("E27", "order_for_both_sides", seed_add)
        assert expected.startswith("E27:") and found == [expected]
        expected, found = _alone("E27", "order_for_both_sides_and_an_exam_for_each_side", seed_add)
        assert (expected, found) == ("", [])
