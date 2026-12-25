"""Round 2: one wrong column at a time. The plan is tests/bad_data/one_column.py, written before the code.

Each change runs the whole review up to its answer, with `review.run.judge`: the file check, the
billing checks, and the question about too many findings of one kind. No report is written.
"""
from __future__ import annotations

import json
import sys
import tempfile
from datetime import date
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))

from bad_data import cases as c  # noqa: E402
from bad_data import harness as h  # noqa: E402
from bad_data import one_column as oc  # noqa: E402
from review import intake, reader_csv, run as review_run  # noqa: E402
from review.checks import run_all  # noqa: E402
from review.prices import Prices  # noqa: E402
from review.settings import Settings  # noqa: E402

TODAY = date(2026, 12, 1)
LOGS = ROOT / "lab" / "logs"


def run_month(seed: int) -> list[dict]:
    """Every change of the plan on one month, with what the review did."""
    prices, settings = Prices(), Settings()
    base = h.base(seed)
    rows0 = {n: c.rows(base[n]) for n in c.FILES}
    _, good = run_all(reader_csv.month_from_rows(rows0), prices, settings)
    want = oc.as_counter(good)
    out = []
    for name, col, label, changed in oc.changes(rows0, reader_csv.LAYOUT, intake.DATE_COLUMNS):
        d = dict(base)
        d[name] = oc.to_bytes(reader_csv.LAYOUT[name], changed)
        d[c.COVER] = h.recount(d)
        row = {"file": name, "column": col, "change": label, "lost": 0, "untrue": 0, "reasons": [], "names_the_file": False, "side": "", "error": ""}
        with tempfile.TemporaryDirectory() as tmp:
            for stem, raw in d.items():
                (Path(tmp) / f"{stem}.csv").write_bytes(raw)
            try:
                j = review_run.judge(Path(tmp), today=TODAY, prices=prices, settings=settings)
            except Exception as e:  # noqa: BLE001
                row.update(outcome=oc.ERROR, error=f"{type(e).__name__}: {str(e)[:80]}")
                out.append(row)
                continue
        row.update(side=j.side, reasons=sorted({i.reason for i in j.top}), notes=sorted({i.reason for i in j.issues if i.file == f"{name}.csv"}))
        if j.answer == review_run.OUR_SIDE:
            row.update(outcome=oc.ERROR, error="our side failed")
        elif j.answer in (intake.QUESTION, intake.NOT_USABLE):
            row.update(outcome=oc.STOPPED, names_the_file=any(i.file == f"{name}.csv" or f"{name}.csv" in i.text for i in j.top))
        else:
            got = oc.as_counter(j.findings)
            row.update(lost=sum((want - got).values()), untrue=sum((got - want).values()))
            row["outcome"] = oc.SAME if got == want else oc.SILENT
        out.append(row)
    return out


@pytest.fixture(scope="module", params=h.SEEDS)
def month(request):
    rows = run_month(request.param)
    LOGS.mkdir(parents=True, exist_ok=True)
    (LOGS / f"one-column-seed{request.param}.json").write_text(json.dumps(rows, indent=1), encoding="utf-8")
    return rows


def name_of(r: dict) -> str:
    return f"{r['file']}.csv, {r['column'] or '(rows)'}: {r['change']}"


def test_the_plan_has_the_changes_claude_tried(month):
    assert len(month) == 375


def test_no_change_ends_in_a_program_error(month):
    bad = [f"{name_of(r)} -> {r['error']}" for r in month if r["outcome"] == oc.ERROR]
    assert not bad, f"{len(bad)}: " + "; ".join(bad[:12])


def test_no_change_gives_ten_or_more_untrue_findings_with_no_word(month):
    bad = [f"{name_of(r)} (lost {r['lost']}, untrue {r['untrue']})" for r in month if r["outcome"] == oc.SILENT and r["untrue"] >= oc.UNTRUE_LIMIT]
    assert not bad, f"{len(bad)}: " + "; ".join(bad[:12])


def test_a_change_that_stays_silent_stands_in_the_list_by_name(month):
    bad = [f"{name_of(r)} (lost {r['lost']}, untrue {r['untrue']})" for r in month if r["outcome"] == oc.SILENT and (r["file"], r["column"], r["change"]) not in oc.STILL_SILENT]
    assert not bad, f"{len(bad)}: " + "; ".join(bad[:12])


def test_a_change_in_writing_only_gives_the_same_findings_and_a_note(month):
    rows = [r for r in month if r["change"] in oc.WRITING]
    assert rows
    bad = [f"{name_of(r)} -> {r['outcome']} {r['reasons']}" for r in rows if r["outcome"] != oc.SAME or not r["notes"]]
    assert not bad, f"{len(bad)}: " + "; ".join(bad[:12])


def test_every_change_gets_an_answer_the_plan_allows(month):
    bad = [f"{name_of(r)} -> {r['outcome']}" for r in month if r["outcome"] not in oc.must(r["file"], r["column"], r["change"]) and (r["file"], r["column"], r["change"]) not in oc.STILL_SILENT]
    assert not bad, f"{len(bad)}: " + "; ".join(bad[:12])


def test_a_stop_names_the_changed_file_and_never_our_side(month):
    stopped = [r for r in month if r["outcome"] == oc.STOPPED]
    bad = [f"{name_of(r)} -> {r['reasons']}, side {r['side']!r}" for r in stopped if not r["names_the_file"] or r["side"] == intake.OURS]
    assert not bad, f"{len(bad)}: " + "; ".join(bad[:12])

