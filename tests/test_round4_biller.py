"""Round 4, part 3: what the biller asked for. Made-up data only.

The cases stand in tests/bad_data/round4/cases.md. They were written and committed before the code.
Each case runs on both seeds. The builders are in tests/bad_data/round4/build.py.
"""
from __future__ import annotations

import io
import sys
from pathlib import Path

import pytest
from openpyxl import load_workbook

ROOT = Path(__file__).resolve().parents[1]
for p in (str(ROOT), str(ROOT / "src"), str(ROOT / "tests")):
    if p not in sys.path:
        sys.path.insert(0, p)

from bad_data import cases as c  # noqa: E402
from bad_data import harness as h  # noqa: E402
from bad_data import round3 as r3  # noqa: E402
from bad_data.round4 import build as b  # noqa: E402

SEEDS = h.SEEDS


def go(fn, seed):
    d, about = fn(seed)
    o, rec, files, same = r3.run(d, seed=seed)
    good = {k for k, _, _ in h.base_findings(seed)}
    got = {f.key for f in o.findings} if o.report else None
    return o, rec, files, same, about, (sorted(got - good), sorted(good - got)) if got is not None else None


def no_report_and_one_mail(o, rec, files, seed):
    assert files == {} and len(rec.alerts) == 1 and h.forbidden_in(r3.mail_text(rec), seed) == []


# ---------------------------------------------------------------- (a) a paid line and its take-back

@pytest.mark.parametrize("seed", SEEDS)
def test_a1_a_take_back_and_a_new_bill_give_the_same_report(seed):
    o, rec, files, same, a, diff = go(b.a1, seed)
    assert (o.answer, o.reasons, same, rec.alerts) == (c.NOTES, ["NOTE-TAKE-BACK"], True, [])
    n = r3.top(o, "NOTE-TAKE-BACK")
    assert (n.file, n.column, len(n.rows)) == ("claims.csv", "allowed_amount", 2) and "1 row has an amount below zero" in n.text and "2 lines were left out" in n.text
    assert o.intake.counts["take_backs"] == 1
    # The exam counts one payment: one paid line for it is left in the month.
    assert sum(1 for r in o.intake.rows["claims"] if r["exam_number"] == a["exam_number"] and r["code"] == a["code"]) == 1


@pytest.mark.parametrize("seed", SEEDS)
@pytest.mark.parametrize("case", [b.a2, b.a3])
def test_a2_a3_a_take_back_with_no_new_bill_leaves_an_exam_that_was_never_billed(case, seed):
    o, rec, files, same, a, diff = go(case, seed)
    assert (o.answer, o.reasons, rec.alerts) == (c.NOTES, ["NOTE-TAKE-BACK"], [])
    assert diff == ([f"E17:{a['exam_number']}"], [])


@pytest.mark.parametrize("seed", SEEDS)
@pytest.mark.parametrize("case", [b.a4, b.a6])
def test_a4_a6_a_take_back_with_no_partner_is_a_question_as_before(case, seed):
    o, rec, files, same, a, diff = go(case, seed)
    assert (o.answer, o.reasons) == (c.QUESTION, ["AMOUNT-NEGATIVE"])
    q = r3.top(o, "AMOUNT-NEGATIVE")
    assert (q.file, q.column, len(q.rows)) == ("claims.csv", "allowed_amount", 1)
    no_report_and_one_mail(o, rec, files, seed)


@pytest.mark.parametrize("seed", SEEDS)
def test_a5_two_take_backs_of_one_paid_line_one_is_a_question(seed):
    o, rec, files, same, a, diff = go(b.a5, seed)
    assert (o.answer, o.reasons) == (c.QUESTION, ["AMOUNT-NEGATIVE"])
    assert len(r3.top(o, "AMOUNT-NEGATIVE").rows) == 1 and len(r3.top(o, "NOTE-TAKE-BACK").rows) == 2
    no_report_and_one_mail(o, rec, files, seed)


# ---------------------------------------------------------------- (b) late bills of the month before

@pytest.mark.parametrize("seed", SEEDS)
def test_l1_three_late_bills_are_left_out_with_a_note(seed):
    o, rec, files, same, _, diff = go(b.l1, seed)
    assert (o.answer, o.reasons, same, rec.alerts) == (c.NOTES, ["NOTE-LATE-BILLS"], True, [])
    n = r3.top(o, "NOTE-LATE-BILLS")
    assert (n.file, n.column, len(n.rows)) == ("claims.csv", "service_date", 3) and "3 rows" in n.text
    assert o.intake.counts["late_lines_left_out"] == 3
    assert not [r for r in o.intake.rows["claims"] if r["service_date"] < "2026-10-01"]


@pytest.mark.parametrize("seed", SEEDS)
@pytest.mark.parametrize("case,rows", [(b.l2, 1), (b.l3, 45), (b.l4, 1), (b.l5, 1)])
def test_l2_to_l5_other_days_outside_the_period_stay_a_question(case, rows, seed):
    o, rec, files, same, _, diff = go(case, seed)
    assert (o.answer, o.reasons) == (c.QUESTION, ["DATES-OUTSIDE-PERIOD"])
    q = r3.top(o, "DATES-OUTSIDE-PERIOD")
    assert (q.file, q.column, len(q.rows)) == ("claims.csv", "service_date", rows)
    assert ("more than one line in ten" in q.text) == (case is b.l3)
    no_report_and_one_mail(o, rec, files, seed)


# ---------------------------------------------------------------- (c) Medicare and Medicaid

@pytest.mark.parametrize("seed", SEEDS)
@pytest.mark.parametrize("case", [b.p1, b.p2])
def test_p1_p2_medicare_counts_first_and_the_report_is_the_same(case, seed):
    o, rec, files, same, a, diff = go(case, seed)
    assert (o.answer, o.reasons, same, rec.alerts) == (c.NOTES, ["NOTE-MEDICARE-FIRST"], True, [])
    n = r3.top(o, "NOTE-MEDICARE-FIRST")
    assert n.file == "coverage.csv" and "1 patient has Medicare and Medicaid" in n.text and o.intake.counts["patients_with_medicare_and_medicaid"] == 1
    # No finding names the Medicaid line, and none calls the exam billed twice.
    assert not [f for f in o.findings if "C-9004" in " ".join(f.claim_lines)]
    assert not [f for f in o.findings if f.check == "E23a" and f.subject == a["exam_number"]] or f"E23a:{a['exam_number']}" in {k for k, _, _ in h.base_findings(seed)}


@pytest.mark.parametrize("seed", SEEDS)
@pytest.mark.parametrize("case,reason", [(b.p3, "NUMBER-TWICE"), (b.p4, "COVERAGE-TWO-PAYERS")])
def test_p3_p4_any_other_two_payers_are_a_question(case, reason, seed):
    o, rec, files, same, a, diff = go(case, seed)
    assert (o.answer, o.reasons) == (c.QUESTION, [reason])
    q = r3.top(o, reason)
    assert q.file == "coverage.csv" and len(q.rows) == 1
    no_report_and_one_mail(o, rec, files, seed)


@pytest.mark.parametrize("seed", SEEDS)
def test_p5_one_payer_after_the_other_is_no_note(seed):
    o, rec, files, same, a, diff = go(b.p5, seed)
    assert (o.answer, o.reasons, same, rec.alerts) == (c.DONE, [], True, [])


# ---------------------------------------------------------------- (d) a skilled stay with no last day

@pytest.mark.parametrize("seed", SEEDS)
def test_s1_an_open_stay_goes_on_until_the_last_day_of_the_period(seed):
    o, rec, files, same, mine, diff = go(b.s1, seed)
    assert (o.answer, o.reasons, rec.alerts) == (c.NOTES, ["NOTE-STAY-NO-END"], [])
    n = r3.top(o, "NOTE-STAY-NO-END")
    assert (n.file, n.column, len(n.rows)) == ("coverage.csv", "skilled_stay_end", 1) and o.intake.counts["stays_with_no_last_day"] == 1
    new, gone = diff
    assert mine and {f"E20:{x}" for x in mine} <= set(new)
    assert all(k.startswith("E20:") for k in new)
    # A trip fee that Medicare isn't owed during the stay is no longer asked for.
    assert all(k.startswith("E18:") for k in gone)


@pytest.mark.parametrize("seed", SEEDS)
def test_s2_an_open_stay_that_starts_after_the_period_changes_no_finding(seed):
    o, rec, files, same, mine, diff = go(b.s2, seed)
    assert (o.answer, o.reasons, same) == (c.NOTES, ["NOTE-STAY-NO-END"], True)


@pytest.mark.parametrize("seed", SEEDS)
def test_s3_a_last_day_with_no_first_day_is_a_question(seed):
    o, rec, files, same, mine, diff = go(b.s3, seed)
    assert (o.answer, o.reasons) == (c.QUESTION, ["STAY-NO-START"])
    q = r3.top(o, "STAY-NO-START")
    assert (q.file, q.column, len(q.rows)) == ("coverage.csv", "skilled_stay_start", 1)
    no_report_and_one_mail(o, rec, files, seed)


@pytest.mark.parametrize("seed", SEEDS)
def test_s4_no_stay_is_no_note(seed):
    o, rec, files, same, mine, diff = go(b.s4, seed)
    assert (o.answer, o.reasons, same) == (c.DONE, [], True)


@pytest.mark.parametrize("seed", SEEDS)
def test_s5_a_lost_column_of_last_days_is_a_question_and_go_on_answers_it(seed):
    """Found by the one-column tests of round 2 after the first run of part 3: an emptied column passed as open stays."""
    d, stays = b.s5(seed)
    o, rec, files, same = r3.run(d, seed=seed)
    assert (o.answer, o.reasons) == (c.QUESTION, ["STAYS-NO-END"])
    q = r3.top(o, "STAYS-NO-END")
    assert (q.file, q.column, len(q.rows)) == ("coverage.csv", "skilled_stay_end", stays) and f"{stays} of {stays}" in q.text
    no_report_and_one_mail(o, rec, files, seed)
    o, rec, files, same = r3.run(d, seed=seed, answers=[(q.qid, "go-on")])
    assert o.answer == c.NOTES and files and o.intake.counts["stays_with_no_last_day"] == stays


# ---------------------------------------------------------------- the notes reach the report

def test_the_notes_stand_in_the_workbook():
    d, _ = b.a1(SEEDS[0])
    o, rec, files, same = r3.run(d)
    wb = load_workbook(io.BytesIO(files["billing-review.xlsx"]))
    text = " ".join(str(v) for ws in wb for row in ws.iter_rows(values_only=True) for v in row if v)
    assert "takes back a paid line" in text
