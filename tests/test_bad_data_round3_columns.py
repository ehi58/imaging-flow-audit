"""Round 3: the four one-column faults that still gave 10 or more untrue findings with no word. Made-up data only.

They come from the second one-column test (two seeds, 1,081 faults). Each must now stop with a question.
The limits are counts measured on the 64 good months, not shares, because 10 wrong lines are 10 untrue findings.
"""
from __future__ import annotations

import random
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
for p in (str(ROOT), str(ROOT / "src"), str(ROOT / "tests"), str(ROOT / "scripts")):
    if p not in sys.path:
        sys.path.insert(0, p)

from bad_data import cases as c  # noqa: E402
from bad_data import harness as h  # noqa: E402
import measure_good_months as mg  # noqa: E402
from bad_data import round3 as r3  # noqa: E402
from review import intake, run as review_run, together  # noqa: E402
from review.prices import Prices  # noqa: E402


def column(d: dict, name: str, k: str, fn) -> dict:
    rs = r3.rows(d[name])
    for r, v in zip(rs, fn([r[k] for r in rs])):
        r[k] = v
    d[name] = r3.dump(rs, r3.L[name])
    return d


def some_rows_hold_another_rows_value(share: float, seed: int):
    def f(vs):
        R = random.Random(seed)
        idx = [i for i in range(len(vs)) if R.random() < share]
        vals = [vs[i] for i in idx]
        R.shuffle(vals)
        out = list(vs)
        for i, v in zip(idx, vals):
            out[i] = v
        return out
    return f


FAULTS = [
    ("exams.status moved up five rows", "exams", "status", lambda vs: vs[5:] + vs[:5]),
    ("claims.modifiers, every twentieth row empty", "claims", "modifiers", lambda vs: ["" if i % 20 == 0 else v for i, v in enumerate(vs)]),
    ("claims.code, one row in ten holds another row's value", "claims", "code", some_rows_hold_another_rows_value(0.10, 36)),
]


@pytest.mark.parametrize("seed", h.SEEDS)
@pytest.mark.parametrize("what, name, k, fn", FAULTS, ids=[f[0] for f in FAULTS])
def test_a_column_that_slipped_a_little_stops_with_a_question(what, name, k, fn, seed):
    o, rec, files, _ = r3.run(column(dict(h.base(seed)), name, k, fn), seed=seed)
    assert o.answer in (c.QUESTION, c.NOT_USABLE) and files == {}, (o.answer, o.reasons)
    assert len(rec.alerts) == 1 and h.forbidden_in(r3.mail_text(rec), seed) == []


def test_lost_modifiers_are_named_as_what_it_looks_like():
    o, _, _, _ = r3.run(column(dict(h.base(h.SEEDS[0])), "claims", "modifiers", FAULTS[1][3]), seed=h.SEEDS[0])
    q = r3.top(o, "AMOUNTS-DONT-FIT-PRICES")
    assert "perhaps the file lost modifiers" in q.text and "$" not in q.text


def test_cancelled_exams_with_a_report_are_named():
    o, _, _, _ = r3.run(column(dict(h.base(h.SEEDS[0])), "exams", "status", FAULTS[0][3]), seed=h.SEEDS[0])
    assert any("are cancelled in exams.csv and have a signed report" in i.text for i in o.intake.issues if i.reason == "FILES-DISAGREE")


@pytest.mark.parametrize("kind", ["clean", "planted"])
def test_in_64_good_months_no_amount_differs_and_no_cancelled_exam_has_a_report(kind):
    prices = Prices()
    months = mg.good_months(kind, 32)
    assert len(months) == 32
    for seed, rows in months:
        month = review_run.reader_csv.month_from_rows(rows)
        lines = [(l, prices.line_price(l)) for l in month.claims if l.status == "paid" and l.payer == "Medicare" and l.allowed_amount is not None]
        assert sum(1 for l, p in lines if p and abs(l.allowed_amount - p) >= 0.005) == together.AMOUNTS_MOST_MEASURED == 0, (kind, seed)
        signed = {x["exam_number"] for x in rows["reports"]}
        assert sum(1 for e in rows["exams"] if e["status"] == "cancelled" and e["exam_number"] in signed) == together.CANCELLED_WITH_REPORT_MEASURED == 0, (kind, seed)
        assert review_run.amounts_fit(intake.Intake(), month, prices, None, "Florida") is None


def test_both_limits_are_counts_just_above_what_the_good_months_show():
    assert (together.AMOUNTS_MAY_DIFFER, together.CANCELLED_WITH_REPORT_MAY) == (2, 1)
