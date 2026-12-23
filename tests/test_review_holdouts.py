"""The hold-outs of the new billing review checks, scored apart from the sample.

Each hold-out was written after its check was frozen. A miss stays a miss:
this test pins the table in docs/error-catalog.md, so a check that starts to
catch its hold-out, or stops, shows up here and the table is corrected. It
must never be fixed by tuning the check to the hold-out.
"""
from pathlib import Path

import pytest

from review import holdouts, sample_plan

ROOT = Path(__file__).resolve().parents[1]

# check -> (hold-out, caught)
TABLE = {
    "E16": ("second_setup_names_the_xray", False),
    "E17": ("only_the_setup_fee_was_billed", False),
    "E18": ("one_patient_of_two_has_no_trip_fee", False),
    "E19": ("one_leg_billed_both_scanned", False),
    "E20": ("billed_to_medicare_and_invoiced", True),
    "E21": ("reading_only_modifier", True),
    "E22": ("under_xray_number_and_paid", True),
}


@pytest.fixture(scope="module")
def scored():
    return holdouts.score()


def test_each_new_check_has_one_holdout_and_the_table_is_true(scored):
    assert {r["check"]: (r["holdout"], r["caught"]) for r in scored} == TABLE
    assert sum(r["caught"] for r in scored) == 3


def test_a_holdout_makes_no_other_check_fire(scored):
    assert all(r["other_findings"] == [] for r in scored), [(r["check"], r["other_findings"]) for r in scored]


def test_the_holdouts_are_not_in_the_sample():
    assert not [v for _, v in sample_plan.PLAN if v in {name for name, _ in TABLE.values()}]
    _, _, truth = sample_plan.planted_month()
    assert all(t["holdout"] == "0" for t in truth)


def test_the_catalog_shows_each_miss():
    catalog = (ROOT / "docs" / "error-catalog.md").read_text(encoding="utf-8")
    for check, (name, caught) in TABLE.items():
        row = next(ln for ln in catalog.splitlines() if f"`{name}`" in ln and ln.startswith(f"| {check} "))
        assert ("Caught." in row) == caught and ("**Missed.**" in row) == (not caught), row
