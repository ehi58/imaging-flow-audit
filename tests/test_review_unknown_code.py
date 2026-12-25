"""A code that is not in our price list must give no untrue finding. Made-up data only.

Round 2, 25 December 2026. Five checks read "x-ray or not" from our price list and took a missing
code for "not an x-ray". With one chest x-ray code taken out of the list, the sample month gave 109
findings in place of 47. The catalog has the change (docs/error-catalog.md).
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))

from bad_data import cases as c  # noqa: E402
from bad_data import harness as h  # noqa: E402
from review import reader_csv  # noqa: E402
from review.checks import run_all  # noqa: E402
from review.prices import PRICE_FILE, Prices  # noqa: E402
from review.settings import Settings  # noqa: E402

CODES = sorted({r["exam_done"] for seed in h.SEEDS for r in c.rows(h.base(seed)["exams"])})


def test_the_months_hold_many_codes():
    assert len(CODES) >= 20


@pytest.mark.parametrize("code", CODES)
def test_with_one_code_out_of_our_price_list_every_finding_is_one_of_the_right_ones(tmp_path, code):
    short = tmp_path / "prices.csv"
    short.write_text("\n".join(line for line in PRICE_FILE.read_text(encoding="utf-8").splitlines() if not line.startswith(code)) + "\n", encoding="utf-8")
    for seed in h.SEEDS:
        rows = {n: c.rows(h.base(seed)[n]) for n in c.FILES}
        right = {f.key for f in run_all(reader_csv.month_from_rows(rows), Prices(), Settings())[1]}
        got = {f.key for f in run_all(reader_csv.month_from_rows(rows), Prices(short), Settings())[1]}
        assert got <= right, (seed, sorted(got - right))
        assert len(right) == 47
