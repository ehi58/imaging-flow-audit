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


# ---- S1 to S4: one problem, one finding (E02 and E27)

def _sided_with_a_bill_that_names_the_side(rows):
    return [e for e in clean_exams(rows) if e["side"] in OTHER and any(e["side"] in ln["modifiers"].split() for ln in rows["claims"] if ln["exam_number"] == e["exam_number"])]


def _bill_side(rows, exam, side):
    n = 0
    for ln in rows["claims"]:
        m = ln["modifiers"].split()
        if ln["exam_number"] == exam["exam_number"] and (set(m) & set(OTHER)):
            ln["modifiers"] = " ".join(side if x in OTHER else x for x in m)
            n += 1
    assert n >= 1
    return rows


@pytest.mark.parametrize("seed", SEEDS)
def test_s1_the_order_and_the_bill_agree_and_only_the_exam_record_differs_is_one_finding_from_e27(seed):
    rows = rows_of(seed)
    pool = _sided_with_a_bill_that_names_the_side(rows)
    assert len(pool) >= 10
    for e in pool:
        found = new(rows, set_(cp(rows), "exams", e, side=OTHER[e["side"]]))
        assert [f.key for f in found] == [f"E27:{e['exam_number']}"], [f.key for f in found]
        was, now = ("left", "right") if e["side"] == "LT" else ("right", "left")
        assert found[0].what == f"The order and the bill name the {was} side. Only the exam record names the {now} side. The two records don't agree."


@pytest.mark.parametrize("seed", SEEDS)
def test_s2_only_the_bill_differs_is_one_finding_from_e02_as_before(seed):
    rows = rows_of(seed)
    for e in _sided_with_a_bill_that_names_the_side(rows)[:10]:
        found = new(rows, _bill_side(cp(rows), e, OTHER[e["side"]]))
        assert [f.key for f in found] == [f"E02:{e['exam_number']}"]
        assert found[0].what.startswith("The bill says the")


@pytest.mark.parametrize("seed", SEEDS)
def test_s3_only_the_order_differs_is_one_finding_from_e27_with_the_words_of_before(seed):
    rows = rows_of(seed)
    for e in _sided_with_a_bill_that_names_the_side(rows)[:10]:
        found = new(rows, set_(cp(rows), "orders", e, side=OTHER[e["side"]]))
        assert [f.key for f in found] == [f"E27:{e['exam_number']}"]
        assert found[0].what.startswith("The order names the ") and "Only the exam record" not in found[0].what


def test_s4_an_order_with_no_side_and_a_bill_for_the_other_side_is_one_finding_from_e02():
    rows = rows_of(1)
    for e in _sided_with_a_bill_that_names_the_side(rows)[:10]:
        changed = set_(set_(cp(rows), "orders", e, side=""), "exams", e, side=OTHER[e["side"]])
        assert [f.key for f in new(rows, changed)] == [f"E02:{e['exam_number']}"]


def test_s1_all_three_differ_in_no_single_way_keeps_both_findings():
    """The order says left, the record says right, and the bill names no side that fits the order: E02 has nothing to say,
    and when the bill names a third thing both checks speak. Here: order left, record right, bill right is S3. Order left,
    record right, bill left is S1. This is the control that S1 only applies when the bill names the order's side."""
    rows = rows_of(1)
    e = _sided_with_a_bill_that_names_the_side(rows)[0]
    changed = set_(cp(rows), "exams", e, side=OTHER[e["side"]])      # S1
    assert [f.check for f in new(rows, changed)] == ["E27"]
    changed = set_(changed, "orders", e, side="both")                # now the order is for both sides, and the bill and the record differ
    # two things are wrong here, so two findings: the bill against the record (E02), and one side done of two ordered (E27)
    assert sorted(f.check for f in new(rows, changed)) == ["E02", "E27"]


# ---- S5 to S9: an order for both sides, and one side was done

def _alone_that_day(rows, pool):
    """Exams with no other exam of the same patient on the same day: nothing else can cover a second side."""
    days = collections.Counter((e["patient_number"], e["exam_date"]) for e in rows["exams"])
    return [e for e in pool if days[(e["patient_number"], e["exam_date"])] == 1]


def _twin(rows, exam, **kw):
    """A second finished exam of the same patient, under the same order and on the same day, with its report and its bill."""
    n = exam["exam_number"] + "-2"
    rows["exams"].append({**exam, "exam_number": n, **kw})
    for ln in [x for x in rows["claims"] if x["exam_number"] == exam["exam_number"]]:
        rows["claims"].append({**ln, "claim_number": ln["claim_number"] + "-2", "exam_number": n, "modifiers": " ".join(OTHER.get(m, m) for m in ln["modifiers"].split())})
    for r in [x for x in rows["reports"] if x["exam_number"] == exam["exam_number"]]:
        rows["reports"].append({**r, "exam_number": n})
    return rows


@pytest.mark.parametrize("seed", SEEDS)
def test_s5_an_order_for_both_sides_and_one_exam_of_one_side_is_one_finding(seed):
    rows = rows_of(seed)
    pool = _alone_that_day(rows, [e for e in _sided_with_a_bill_that_names_the_side(rows) if e["exam_done"] in P.sided])
    assert len(pool) >= 10
    for e in pool:
        found = new(rows, set_(cp(rows), "orders", e, side="both"))
        assert [f.key for f in found] == [f"E27:{e['exam_number']}"]
        f = found[0]
        assert f.what == f"The order is for both sides. The records show the {'left' if e['side'] == 'LT' else 'right'} side only."
        assert f.amount is None and f.total == "None" and f.sure == "A person should check"
        assert "side marker on the image" in f.next_step and "Don't change the date on the order" in f.next_step


@pytest.mark.parametrize("seed", SEEDS)
def test_s6_an_order_for_both_sides_with_one_exam_for_each_side_is_silent(seed):
    rows = rows_of(seed)
    for e in _alone_that_day(rows, [e for e in _sided_with_a_bill_that_names_the_side(rows) if e["exam_done"] in P.sided])[:10]:
        changed = _twin(set_(cp(rows), "orders", e, side="both"), e, side=OTHER[e["side"]])
        assert not [f for f in new(rows, changed) if f.check == "E27"]
        # the control: a twin that names the same side covers nothing
        changed = _twin(set_(cp(rows), "orders", e, side="both"), e, side=e["side"])
        assert len([f for f in new(rows, changed) if f.check == "E27"]) == 2


def test_s7_an_order_for_both_sides_and_one_exam_of_both_sides_is_silent():
    rows = rows_of(1)
    both = [e for e in clean_exams(rows) if e["exam_done"] in TWO and e["side"] == "both"]
    assert len(both) >= 5       # the good month has them, and it is silent
    assert not [f for f in findings(rows) if f.check == "E27"]
    e = next(e for e in _sided_with_a_bill_that_names_the_side(rows) if e["exam_done"] in P.sided)
    changed = set_(set_(cp(rows), "orders", e, side="both"), "exams", e, side="both")
    assert not [f for f in new(rows, changed) if f.check == "E27"]


@pytest.mark.parametrize("seed", SEEDS)
def test_s8_both_legs_ordered_by_the_code_and_one_leg_done(seed):
    """Row F of Claude's table: 93970 ordered and 93971 done, or 93925 ordered and 93926 done."""
    rows = rows_of(seed)
    pool = _alone_that_day(rows, [e for e in clean_exams(rows) if e["exam_done"] in ONE])
    assert len(pool) >= 5 and {e["exam_done"] for e in pool} <= set(ONE)
    for e in pool:
        for side in ("both", ""):       # the order's side column says both, or it is empty and the code says it
            found = new(rows, set_(cp(rows), "orders", e, exam_ordered=ONE[e["exam_done"]], side=side))
            assert [f.key for f in found] == [f"E27:{e['exam_number']}"], (e["exam_number"], side)
            assert found[0].what == f"The order is for both sides. The records show the {'left' if e['side'] == 'LT' else 'right'} side only."
            assert "the side typed on the images" in found[0].next_step


def test_s8_one_leg_done_with_no_side_in_the_record_says_one_side():
    rows = rows_of(1)
    e = next(e for e in clean_exams(rows) if e["exam_done"] in ONE)
    changed = set_(set_(cp(rows), "orders", e, exam_ordered=ONE[e["exam_done"]], side=""), "exams", e, side="")
    f = next(f for f in new(rows, changed) if f.check == "E27")
    assert f.what == "The order is for both sides. The records show one side only."


def test_s9_both_legs_ordered_by_the_code_and_two_one_leg_exams_are_silent():
    rows = rows_of(1)
    for e in _alone_that_day(rows, [e for e in clean_exams(rows) if e["exam_done"] in ONE])[:5]:
        changed = _twin(set_(cp(rows), "orders", e, exam_ordered=ONE[e["exam_done"]], side="both"), e, side=OTHER[e["side"]])
        assert not [f for f in new(rows, changed) if f.check == "E27"]


# ---- T1, T2: a bill that names no side is a note with a count

def _no_side_on_the_bill(rows, exam):
    n = 0
    for ln in rows["claims"]:
        m = ln["modifiers"].split()
        if ln["exam_number"] == exam["exam_number"] and (set(m) & set(OTHER)):
            ln["modifiers"] = " ".join(x for x in m if x not in OTHER)
            n += 1
    assert n >= 1
    return rows


@pytest.mark.parametrize("seed", SEEDS)
def test_t1_a_bill_that_names_no_side_is_no_finding_and_one_note_with_the_count(seed, tmp_path):
    """Row G of Claude's table, and row 1 of the second script: leg ultrasounds and x-rays."""
    rows = rows_of(seed)
    pool = _sided_with_a_bill_that_names_the_side(rows)
    legs, xrays = [e for e in pool if e["exam_done"] in ONE], [e for e in pool if e["exam_done"] in P.sided]
    assert legs and xrays
    for e in legs + xrays:
        assert new(rows, _no_side_on_the_bill(cp(rows), e)) == []           # no finding, as before
    before, _ = notes(rows, tmp_path, "before")
    assert "NOTE-BILL-NO-SIDE" not in before
    picked = legs[:2] + xrays[:2]
    changed = cp(rows)
    for e in picked:
        _no_side_on_the_bill(changed, e)
    got, result = notes(changed, tmp_path)
    note = got["NOTE-BILL-NO-SIDE"]
    assert note.level == intake.NOTE_LEVEL and note.text.startswith(f"{len(picked)} bills for one hand, hip or leg don't name the side.")
    assert not any(e["exam_number"] in note.text for e in picked), "the text of a note holds no value from a cell"
    assert all(e["exam_number"] in note.local for e in picked)
    assert result.counts["bills_with_no_side"] == len(picked)


def test_t1_one_bill_is_said_in_the_singular(tmp_path):
    rows = rows_of(1)
    e = _sided_with_a_bill_that_names_the_side(rows)[0]
    got, _ = notes(_no_side_on_the_bill(cp(rows), e), tmp_path)
    assert got["NOTE-BILL-NO-SIDE"].text.startswith("1 bill for one hand, hip or leg doesn't name the side.")


def test_t2_an_exam_with_no_side_and_an_exam_of_both_sides_are_not_counted(tmp_path):
    rows = rows_of(1)
    got, result = notes(rows, tmp_path)
    assert "NOTE-BILL-NO-SIDE" not in got
    # the good month has chest x-rays and both-leg ultrasounds whose bills name no side: none of them is counted
    bare = [e for e in rows["exams"] if e["status"] == "finished" and not any(set(ln["modifiers"].split()) & set(OTHER) for ln in rows["claims"] if ln["exam_number"] == e["exam_number"])]
    assert len(bare) > 50 and result.answer == intake.DONE


def test_t1_the_whole_run_keeps_its_findings_and_amounts_and_the_workbook_lists_the_exams(tmp_path):
    rows = r5.rows_of()         # the sample month, with its 47 findings
    dirty = {k.split(":")[-1] for k, _, _ in h.base_findings(h.SEED_DEFAULT)}
    pick = [e for e in rows["exams"] if e["side"] in OTHER and e["status"] == "finished" and e["exam_number"] not in dirty
            and any(e["side"] in ln["modifiers"].split() for ln in rows["claims"] if ln["exam_number"] == e["exam_number"])][:3]
    for e in pick:
        _no_side_on_the_bill(rows, e)
    cl = r5.Client(tmp_path)
    o = cl.run(r5.as_files(rows))
    assert o.answer == intake.NOTES and o.reasons == ["NOTE-BILL-NO-SIDE"]
    assert tuple(r5.keys(o.findings)) == h.base_findings(h.SEED_DEFAULT)      # the same 47 findings and the same three amounts
    tab = r5.tab_text(cl.workbook(), "This run")
    assert "3 bills for one hand, hip or leg don't name the side." in tab and all(e["exam_number"] in tab for e in pick)
