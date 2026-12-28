"""The rulebook's 30 written cases, each run through the whole review. Made-up data only.

The texts are in rulebook/cases/. The builders are in tests/rulebook_cases.py. This test pins each answer, the wrong
one too: PXR-001 A is flagged by the check of PXR-002. A miss stays in the table. PXR-001 is active on its second
pair, written for its narrowed text.
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "src"), str(ROOT / "tests")]

import rulebook_cases as rc  # noqa: E402

WRONG = {("PXR-001", "A")}
RULES = {p.stem: yaml.safe_load(p.read_text(encoding="utf-8")) for p in sorted((ROOT / "rulebook" / "rules").glob("*.yaml"))}


@pytest.mark.parametrize("rule,which", [(r, w) for r in rc.CHECK for w in "AB"])
def test_a_written_case_gets_the_answer_that_the_score_says(rule, which):
    x = rc.run_case(rule, which)
    assert x["answer"] == "done", x
    assert x["right"] is ((rule, which) not in WRONG), x
    if (rule, which) in WRONG:
        assert x["others"] == ["E12c:" + x["target"]], "the trip is flagged, by the check of PXR-002"
    else:
        assert x["others"] == [], "no other check fires"


@pytest.mark.parametrize("rule,which", [(r, w) for r in rc.CHECK_R5 for w in "AB"])
def test_a_written_case_of_round_5_gets_the_right_answer(rule, which):
    x = rc.run_case(rule, which, round5=True)
    assert x["answer"] == "done" and x["right"] is True and x["others"] == [], x


def test_the_round_5_cases_are_right_and_their_rules_are_active():
    """Until 28 December 2026 the three rules stayed drafts: no regulation could be read, and PXR-001 waited for its
    owner. That day the four sections were read at govinfo.gov, and the owner said yes to PXR-001."""
    for rule in rc.CHECK_R5:
        r5 = RULES[rule]["cases_round_5"]
        assert (r5["breaks_the_rule"]["now"], r5["look_alike"]["now"]) == ("right", "right") and RULES[rule]["status"] == "active", rule
        assert (ROOT / r5["file"]).exists()
        assert all(str(s["read_on"]) >= "2026-12-28" for s in RULES[rule]["sources"]), rule


def test_the_rule_files_say_what_the_runs_say():
    for rule in rc.CHECK:
        cases = RULES[rule]["cases"]
        assert cases["breaks_the_rule"]["now"] == ("wrong" if (rule, "A") in WRONG else "right"), rule   # the miss stays
        assert cases["look_alike"]["now"] == "right", rule
    assert set(rc.CHECK_R5) == {"PXR-001", "PXR-007", "PXR-013"}
    assert sorted(r for r, x in RULES.items() if x["status"] == "active") == sorted(set(rc.CHECK) | set(rc.CHECK_R5)), "no rule is active without its two cases"


def test_the_good_month_has_no_finding():
    """The control beside the look-alikes: before any change, the review is silent."""
    from review.checks import run_all
    from review.prices import Prices
    from review.settings import Settings
    from review import reader_csv
    _, found = run_all(reader_csv.month_from_rows(rc.good_month()), Prices(), Settings())
    assert found == []
