"""Round 5, parts 1b and 1c: the side, for every kind of exam. Made-up data only.

The cases stand in tests/bad_data/round5/cases.md. They were written and committed before the code.
We read records, never pictures: nothing here opens an image. A finding says that two records don't agree.

Claude's two test scripts of 27 December 2026 (us_side.py and no_side.py) are here as made-up cases: each plants one
change on finished exams that are clean before. "Seen" means a new finding that names the exam.
"""
from __future__ import annotations

import collections
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
for p in (str(ROOT), str(ROOT / "src"), str(ROOT / "tests")):
    if p not in sys.path:
        sys.path.insert(0, p)

from bad_data import cases as c  # noqa: E402
from bad_data import harness as h  # noqa: E402
from bad_data import round5 as r5  # noqa: E402
from review import intake, prices as prices_mod, reader_csv  # noqa: E402
from review.checks import all_checks, run_all  # noqa: E402
from review.prices import Prices  # noqa: E402
from review.settings import Settings  # noqa: E402

P, S = Prices(), Settings()
OTHER = {"LT": "RT", "RT": "LT"}
ONE = {"93971": "93970", "93926": "93925"}      # one leg -> both legs
TWO = {v: k for k, v in ONE.items()}
NO_SIDE = ("93005", "93306", "76700", "76770", "71045", "71046", "74018")
SEEDS = [1, 5]          # two of the months of Claude's scripts


def rows_of(seed):
    d = h.base(seed)
    return {n: c.rows(d[n]) for n in c.FILES}


def cp(rows):
    return {n: [dict(r) for r in rs] for n, rs in rows.items()}


def findings(rows):
    return run_all(reader_csv.month_from_rows(rows), P, S)[1]


def clean_exams(rows):
    """Finished exams with one order and a bill, and no finding in the month as it is."""
    dirty = {f.subject for f in findings(rows)}
    lines = collections.defaultdict(list)
    for ln in rows["claims"]:
        lines[ln["exam_number"]].append(ln)
    orders = collections.Counter(o["exam_number"] for o in rows["orders"])
    return [e for e in rows["exams"] if e["status"] == "finished" and orders[e["exam_number"]] == 1 and f"Exam {e['exam_number']}" not in dirty and lines[e["exam_number"]]]


def new(rows, changed):
    keys = {f.key for f in findings(rows)}
    return [f for f in findings(changed) if f.key not in keys]


def set_(rows, table, exam, **kw):
    n = 0
    for r in rows[table]:
        if r["exam_number"] == exam["exam_number"]:
            r.update(kw)
            n += 1
    assert n >= 1
    return rows


def notes(rows, tmp_path, name="m"):
    """The file check on these rows: reason -> the note."""
    folder = tmp_path / name
    folder.mkdir()
    for stem, raw in r5.as_files(rows).items():
        (folder / f"{stem}.csv").write_bytes(raw)
    result = intake.check(folder, today=c.TODAY)
    assert result.answer in (intake.DONE, intake.NOTES), [i.reason for i in result.top]
    return {i.reason: i for i in result.issues}, result


# ---- the table of codes

def test_t8_whether_a_code_has_a_side_stands_in_the_table_of_codes_and_in_no_check():
    table = prices_mod.code_sides()
    listed = {p.code for p in P.rows if p.kind != "fee"}
    assert set(table) == listed, "one line for each exam code of our price list"
    assert {k for k, v in table.items() if v == "none"} == {"71045", "71046", "74018", "72100", "72070", "93306", "76700", "76770", "93005", "93010", "93000"}
    assert {k for k, v in table.items() if v == "both"} == set(TWO) and {k for k, v in table.items() if v == "one"} == set(ONE)
    assert P.sided == {"73562", "73560", "73030", "73110", "73130", "73610", "73630", "73502"}       # the generator's x-rays with a side: unchanged
    assert P.has_side("71045") is False and P.has_side("73110") is True and P.has_side("93971") is True and P.has_side("99999") is None
    for mod in all_checks():
        src = Path(mod.__file__).read_text(encoding="utf-8")
        for code in table:
            assert f'"{code}"' not in src, f"{mod.__name__} holds the code {code}"


# ---- T3, T4: an exam that has no side

@pytest.mark.parametrize("seed", SEEDS)
def test_t3_left_on_the_order_and_right_on_the_record_of_an_exam_with_no_side_is_no_finding(seed, tmp_path):
    rows = rows_of(seed)
    pool = [e for e in clean_exams(rows) if e["side"] == "" and e["exam_done"] in NO_SIDE][:25]
    assert len(pool) == 25 and {P.kind(e["exam_done"]) for e in pool} >= {"x-ray", "ultrasound", "EKG"}
    for e in pool:
        changed = set_(set_(cp(rows), "orders", e, side="LT"), "exams", e, side="RT")
        assert new(rows, changed) == [], e["exam_number"]
    # three at once: the note counts the rows, 3 orders and 3 exam records. (25 at once is a question: a column may have moved.)
    changed = cp(rows)
    for e in pool[:3]:
        set_(set_(changed, "orders", e, side="LT"), "exams", e, side="RT")
    got, result = notes(changed, tmp_path)
    assert "6 rows name a side for an exam that has none" in got["NOTE-SIDE-ON-EXAM-WITH-NONE"].text
    assert "NOTE-ORDER-NO-SIDE" not in got and result.counts["rows_with_a_side_on_an_exam_with_none"] == 6


@pytest.mark.parametrize("where", ["orders", "exams"])
def test_t4_a_side_typed_on_one_record_of_an_exam_with_no_side_is_counted_and_is_no_finding(where, tmp_path):
    rows = rows_of(1)
    pool = [e for e in clean_exams(rows) if e["side"] == "" and e["exam_done"] in NO_SIDE][:25]
    changed = cp(rows)
    for e in pool:
        set_(changed, where, e, side="LT")
    assert new(rows, changed) == []
    changed = cp(rows)
    for e in pool[:3]:
        set_(changed, where, e, side="LT")
    got, _ = notes(changed, tmp_path)
    assert "3 rows name a side for an exam that has none" in got["NOTE-SIDE-ON-EXAM-WITH-NONE"].text
    assert "NOTE-ORDER-NO-SIDE" not in got


def test_t3_the_positive_control_the_same_change_on_an_exam_with_a_side_is_a_finding():
    rows = rows_of(1)
    e = next(e for e in clean_exams(rows) if e["side"] == "LT" and e["exam_done"] in P.sided)
    changed = set_(cp(rows), "orders", e, side="RT")
    assert [f.key for f in new(rows, changed)] == [f"E27:{e['exam_number']}"]


def test_t3_a_report_that_names_a_side_for_an_exam_with_none_is_no_finding(tmp_path):
    rows = rows_of(1)
    e = next(e for e in clean_exams(rows) if e["side"] == "" and e["exam_done"] == "71045")
    sided = next(x for x in clean_exams(rows) if x["side"] == "LT" and x["exam_done"] in P.sided)
    changed = cp(rows)
    for r in changed["reports"]:
        r["side"] = {e["exam_number"]: "LT", sided["exam_number"]: "RT"}.get(r["exam_number"], "")
    set_(changed, "exams", e, side="RT")
    assert [f.key for f in new(rows, changed)] == [f"E28:{sided['exam_number']}"]      # the control beside it is found


# ---- T5, T6, T7: the right words for each kind of exam

def _with_report_side(rows, exam, side):
    changed = cp(rows)
    for r in changed["reports"]:
        r["side"] = side if r["exam_number"] == exam["exam_number"] else ""
    return changed


def test_t5_t6_an_xray_says_side_marker_and_an_ultrasound_says_the_side_typed_on_the_images():
    rows = rows_of(1)
    xray = next(e for e in clean_exams(rows) if e["side"] in OTHER and P.kind(e["exam_done"]) == "x-ray")
    scan = next(e for e in clean_exams(rows) if e["side"] in OTHER and P.kind(e["exam_done"]) == "ultrasound")
    for e, words in ((xray, "Look at the side marker on the image."), (scan, "Look at the side typed on the images.")):
        (f,) = new(rows, set_(cp(rows), "orders", e, side=OTHER[e["side"]]))
        assert f.check == "E27" and f.next_step.startswith(words), f.next_step
        (f,) = new(rows, _with_report_side(rows, e, OTHER[e["side"]]))
        assert f.check == "E28" and f.next_step.startswith(words), f.next_step
        assert ("side marker" in f.next_step) == (e is xray)


def test_t7_every_other_kind_says_the_side_on_the_images():
    assert P.side_look("71045") == "the side marker on the image" and P.side_look("93971") == "the side typed on the images"
    assert P.side_look("93005") == "the side on the images" and P.side_look("99999") == "the side on the images"
    # an exam whose code our price list doesn't hold, with a side on both records
    rows = rows_of(1)
    e = next(e for e in clean_exams(rows) if e["side"] in OTHER and P.kind(e["exam_done"]) == "x-ray")
    changed = set_(set_(cp(rows), "orders", e, exam_ordered="77077", side=OTHER[e["side"]]), "exams", e, exam_done="77077")
    f = next(f for f in new(rows, changed) if f.check == "E27")
    assert f.next_step.startswith("Look at the side on the images."), f.next_step
