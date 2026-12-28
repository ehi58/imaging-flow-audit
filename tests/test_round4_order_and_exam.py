"""Round 4, part 3b: what was ordered against what was done. Made-up data only.

The cases stand in tests/bad_data/round4/cases.md. They were written and committed before the code.
We read records, never pictures: nothing here opens an image. A finding says that two records don't agree.

Each case changes the good made-up month of a seed. "New" means a finding that the good month doesn't have.
"""
from __future__ import annotations

import collections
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
from review import reader_csv  # noqa: E402
from review import run as review_run  # noqa: E402
from review.checks import FindingTwice, all_checks, run_all  # noqa: E402
from review.checks import e27_exam_not_as_ordered as e27  # noqa: E402
from review.checks import e28_report_side as e28  # noqa: E402
from review.findings import NO_TOTAL, PERSON, totals  # noqa: E402
from review.prices import Prices  # noqa: E402
from review.settings import Settings  # noqa: E402

P, S = Prices(), Settings()
SEEDS = h.SEEDS
OTHER = {"LT": "RT", "RT": "LT"}
PART = {"73110": "73130", "73130": "73110", "73562": "73590", "73590": "73562", "73502": "73552", "73552": "73502", "73610": "73630", "73630": "73610", "73030": "73060", "73060": "73030"}
REPORT_COLUMNS = reader_csv.LAYOUT["reports"] + ["side"]


def rows_of(seed):
    d = h.base(seed)
    return {n: c.rows(d[n]) for n in c.FILES}


def findings(rows):
    return run_all(reader_csv.month_from_rows(rows), P, S)[1]


def good(seed):
    return findings(rows_of(seed))


def new(rows, seed):
    keys = {f.key for f in good(seed)}
    return [f for f in findings(rows) if f.key not in keys]


def sided(rows, seed, n=1, want=lambda e: True):
    """Finished exams with LT or RT in the record, one order, a bill that names the same side, and no finding in the good month."""
    dirty = {f.subject for f in good(seed)}
    lines = collections.defaultdict(list)
    for ln in rows["claims"]:
        lines[ln["exam_number"]].append(ln)
    orders = collections.Counter(o["exam_number"] for o in rows["orders"])
    out = [e for e in rows["exams"] if e["side"] in OTHER and e["status"] == "finished" and orders[e["exam_number"]] == 1 and f"Exam {e['exam_number']}" not in dirty
           and any(e["side"] in ln["modifiers"].split() for ln in lines[e["exam_number"]]) and want(e)]
    assert len(out) >= n
    return out[:n]


def order_of(rows, e):
    return next(o for o in rows["orders"] if o["exam_number"] == e["exam_number"])


def whole(rows, seed, report_side=False):
    d = dict(h.base(seed))
    for n in c.FILES:
        d[n] = r3.dump(rows[n], REPORT_COLUMNS if n == "reports" and report_side else reader_csv.LAYOUT[n])
    d[c.COVER] = h.recount(d)
    return r3.run(d, seed=seed)


def with_report_side(rows):
    side = {e["exam_number"]: e["side"] for e in rows["exams"]}
    for r in rows["reports"]:
        r["side"] = side.get(r["exam_number"], "")
    return rows


# ---------------------------------------------------------------- E27: the exam done isn't the one ordered

@pytest.mark.parametrize("seed", SEEDS)
def test_o1_an_order_for_the_other_side_is_one_finding_with_no_amount(seed):
    rows = rows_of(seed)
    (e,) = sided(rows, seed)
    order_of(rows, e)["side"] = OTHER[e["side"]]
    (f,) = new(rows, seed)
    assert (f.key, f.check, f.sure, f.total, f.amount) == (f"E27:{e['exam_number']}", "E27", PERSON, NO_TOTAL, None)
    # Round 5: the words go by the kind of exam. An x-ray has a side marker. On an ultrasound the side is typed on the images.
    assert "The two records don't agree." in f.what and P.side_look(e["exam_done"]) in f.next_step and "Don't change the date" in f.next_step
    # It says that two records differ. It never says that the wrong side was x-rayed.
    text = " ".join((f.what, f.supports, f.missing, f.next_step, f.rule)).lower()
    assert "wrong side" not in text and "x-rayed" not in text
    o, rec, files, same = whole(rows, seed)
    assert o.answer == c.DONE and files and [x.key for x in o.findings if x.check == "E27"] == [f.key]
    assert o.totals == totals(good(seed))          # no amount, so the three totals stay as they were


@pytest.mark.parametrize("seed", SEEDS)
def test_o2_an_order_for_another_body_part_is_one_finding(seed):
    rows = rows_of(seed)
    (e,) = sided(rows, seed, want=lambda e: e["exam_done"] in PART)
    order_of(rows, e)["exam_ordered"] = PART[e["exam_done"]]
    (f,) = new(rows, seed)
    assert (f.key, f.sure, f.total, f.amount) == (f"E27:{e['exam_number']}", PERSON, NO_TOTAL, None)
    assert f"code {PART[e['exam_done']]}" in f.what and f"(code {e['exam_done']})" in f.what
    o, rec, files, same = whole(rows, seed)
    assert o.answer == c.DONE and files


@pytest.mark.parametrize("seed", SEEDS)
def test_o3_an_order_for_both_sides_with_one_exam_for_each_side_is_silent(seed):
    rows = rows_of(seed)
    (e,) = sided(rows, seed)
    order_of(rows, e)["side"] = "both"
    twin = {**e, "exam_number": "X-9301", "side": OTHER[e["side"]]}      # the other side, under the same order
    rows["exams"].append(twin)
    for ln in [x for x in rows["claims"] if x["exam_number"] == e["exam_number"]]:
        rows["claims"].append({**ln, "claim_number": "C-9301", "line": str(1 + sum(1 for x in rows["claims"] if x["claim_number"] == "C-9301")), "exam_number": "X-9301",
                               "modifiers": " ".join(OTHER.get(m, m) for m in ln["modifiers"].split())})
    for r in [x for x in rows["reports"] if x["exam_number"] == e["exam_number"]]:
        rows["reports"].append({**r, "exam_number": "X-9301"})
    assert not [f for f in new(rows, seed) if f.check == "E27"]


@pytest.mark.parametrize("seed", SEEDS)
def test_o4_an_order_changed_before_the_exam_is_silent(seed):
    rows = rows_of(seed)
    (e,) = sided(rows, seed)
    i = next(i for i, o in enumerate(rows["orders"]) if o["exam_number"] == e["exam_number"])
    o = rows["orders"][i]
    old = {**o, "order_number": o["order_number"] + "-1", "order_status": "replaced", "side": OTHER[e["side"]]}
    o["order_status"] = "changed"
    rows["orders"].insert(i, old)       # the old row comes first, with the same date or an earlier one
    assert new(rows, seed) == []


@pytest.mark.parametrize("seed", SEEDS)
def test_o5_another_number_of_views_of_the_same_body_part_is_silent(seed):
    rows = rows_of(seed)
    dirty = {f.subject for f in good(seed)}
    e = next(e for e in rows["exams"] if e["exam_done"] == "71046" and e["status"] == "finished" and f"Exam {e['exam_number']}" not in dirty)
    order_of(rows, e)["exam_ordered"] = "71045"
    assert not [f for f in new(rows, seed) if f.check == "E27"]


@pytest.mark.parametrize("seed", SEEDS)
def test_o6_o7_o8_a_chest_exam_and_exams_that_e04_or_e25_name_are_silent(seed):
    # The good month holds chest exams with no side, an exam with no order (E04) and an order dated after its exam (E25).
    found = good(seed)
    assert {"E04", "E25"} <= {f.check for f in found} and not [f for f in found if f.check == "E27"]
    rows = rows_of(seed)
    # O8: the order in force on the day names the other side, and an order that fits is dated after the exam.
    (e,) = sided(rows, seed)
    i = next(i for i, o in enumerate(rows["orders"]) if o["exam_number"] == e["exam_number"])
    o = rows["orders"][i]
    from datetime import date, timedelta
    day = date.fromisoformat(e["exam_date"])
    rows["orders"].insert(i, {**o, "order_number": o["order_number"] + "-1", "order_status": "replaced", "side": OTHER[e["side"]], "order_date": (day - timedelta(days=1)).isoformat()})
    o.update(order_status="changed", order_date=(day + timedelta(days=2)).isoformat())
    assert [f.key for f in new(rows, seed)] == [f"E25:{e['exam_number']}"]
    # O7: no order at all.
    rows = rows_of(seed)
    (e,) = sided(rows, seed)
    rows["orders"] = [o for o in rows["orders"] if o["exam_number"] != e["exam_number"]]
    assert [f.key for f in new(rows, seed)] == [f"E04:{e['exam_number']}"]


@pytest.mark.parametrize("seed", SEEDS)
def test_o9_an_order_with_no_side_is_a_note_with_a_count_and_no_finding(seed):
    rows = rows_of(seed)
    picked = sided(rows, seed, 3)
    for e in picked:
        order_of(rows, e)["side"] = ""
    assert new(rows, seed) == []
    assert e27.no_side_on_the_order(reader_csv.month_from_rows(rows)) == 3
    o, rec, files, same = whole(rows, seed)
    assert (o.answer, o.reasons, same, rec.alerts) == (c.NOTES, ["NOTE-ORDER-NO-SIDE"], True, [])
    n = r3.top(o, "NOTE-ORDER-NO-SIDE")
    assert (n.file, n.column) == ("orders.csv", "side") and "3 orders" in n.text


@pytest.mark.parametrize("seed", SEEDS)
def test_o10_an_order_changed_after_the_exam_is_silent(seed):
    rows = rows_of(seed)
    (e,) = sided(rows, seed)
    i = next(i for i, o in enumerate(rows["orders"]) if o["exam_number"] == e["exam_number"])
    o = rows["orders"][i]
    from datetime import date, timedelta
    later = {**o, "order_number": o["order_number"] + "-2", "order_status": "changed", "side": OTHER[e["side"]], "order_date": (date.fromisoformat(e["exam_date"]) + timedelta(days=3)).isoformat()}
    o["order_status"] = "replaced"
    rows["orders"].insert(i + 1, later)
    assert not [f for f in new(rows, seed) if f.check == "E27"]


def test_the_order_in_force_on_the_day_is_the_last_one_dated_on_or_before_it():
    rows = rows_of(SEEDS[0])
    (e,) = sided(rows, SEEDS[0])
    month = reader_csv.month_from_rows(rows)
    exam = next(x for x in month.exams if x.exam_number == e["exam_number"])
    assert e27.order_on_the_day(month, exam).order_number == order_of(rows, e)["order_number"]


# ---------------------------------------------------------------- E28: the side in the report

@pytest.mark.parametrize("seed", SEEDS)
def test_r1_a_report_that_names_the_other_side_is_one_finding(seed):
    rows = with_report_side(rows_of(seed))
    (e,) = sided(rows, seed)
    next(r for r in rows["reports"] if r["exam_number"] == e["exam_number"])["side"] = OTHER[e["side"]]
    (f,) = new(rows, seed)
    assert (f.key, f.sure, f.total, f.amount) == (f"E28:{e['exam_number']}", PERSON, NO_TOTAL, None) and "The two records don't agree." in f.what
    o, rec, files, same = whole(rows, seed, report_side=True)
    assert o.answer == c.DONE and [x.key for x in o.findings if x.check == "E28"] == [f.key]


@pytest.mark.parametrize("seed", SEEDS)
def test_r2_r4_a_report_file_with_sides_that_fit_is_a_good_file(seed):
    rows = with_report_side(rows_of(seed))
    assert any(r["side"] == "" for r in rows["reports"]) and any(r["side"] in OTHER for r in rows["reports"])     # chest reports have no side
    assert new(rows, seed) == []
    o, rec, files, same = whole(rows, seed, report_side=True)
    assert (o.answer, o.reasons, same, rec.alerts) == (c.DONE, [], True, [])
    could_not = [r[1] for r in load_workbook(io.BytesIO(files["billing-review.xlsx"]))["What we checked"].iter_rows(values_only=True)]
    assert e28.NO_COLUMN[0] not in could_not


@pytest.mark.parametrize("seed", SEEDS)
def test_r3_without_the_column_the_file_is_good_and_the_report_says_what_we_couldnt_check(seed):
    rows = rows_of(seed)
    o, rec, files, same = whole(rows, seed)
    assert (o.answer, o.reasons, same) == (c.DONE, [], True)
    could_not = [r[1] for r in load_workbook(io.BytesIO(files["billing-review.xlsx"]))["What we checked"].iter_rows(values_only=True)]
    assert e28.NO_COLUMN[0] in could_not


@pytest.mark.parametrize("seed", SEEDS)
def test_r5_an_exam_record_with_the_other_side_differs_from_bill_order_and_report(seed):
    rows = with_report_side(rows_of(seed))
    (e,) = sided(rows, seed)
    e["side"] = OTHER[e["side"]]
    # Round 4 listed the exam three times: E02, E27 and E28. Round 5, part 1b: the order and the bill agree, so E27 says it
    # in one finding and E02 stays silent. E28 still compares the report with the exam record.
    found = sorted(new(rows, seed), key=lambda f: f.key)
    assert [f.key for f in found] == [f"{k}:{e['exam_number']}" for k in ("E27", "E28")]
    assert "Only the exam record names" in found[0].what


def test_the_side_in_a_report_may_be_written_out():
    rows = with_report_side(rows_of(SEEDS[0]))
    for r in rows["reports"]:
        r["side"] = {"LT": "Left", "RT": "right", "both": "Both", "": ""}[r["side"]]
    o, rec, files, same = whole(rows, SEEDS[0], report_side=True)
    assert o.answer in (c.DONE, c.NOTES) and same and not [f for f in o.findings if f.check == "E28"]


# ---------------------------------------------------------------- an exam billed twice, with the same second mistake on both bills

def billed_twice(rows, want=lambda e, code: True):
    """An exam of the good month with two bill lines for its own code."""
    ex = {e["exam_number"]: e for e in rows["exams"]}
    cnt = collections.Counter((ln["exam_number"], ln["code"]) for ln in rows["claims"] if ln["code"] == ex.get(ln["exam_number"], {}).get("exam_done"))
    return [(x, code) for (x, code), n in sorted(cnt.items()) if n == 2 and want(ex[x], code)]


def both_lines(rows, x, code):
    return [ln for ln in rows["claims"] if ln["exam_number"] == x and ln["code"] == code]


def change_side(rows, x, code):
    hit = [ln for ln in both_lines(rows, x, code) if set(ln["modifiers"].split()) & set(OTHER)]
    for ln in hit:
        ln["modifiers"] = " ".join(OTHER.get(m, m) for m in ln["modifiers"].split())
    return len(hit) == 2


def change_supplier(rows, x, code):
    for ln in both_lines(rows, x, code):
        ln["supplier_number"] = S.idtf_supplier if ln["supplier_number"] == S.xray_supplier else S.xray_supplier
    return True


def change_code(rows, x, code):
    swap = {"71045": "71046", "71046": "71045", "73110": "73130", "73130": "73110", "73502": "73552", "93970": "93971", "93971": "93970"}
    if code not in swap:
        return False
    for ln in both_lines(rows, x, code):
        ln["code"] = swap[code]
    return True


def drop_tc(rows, x, code):
    hit = [ln for ln in both_lines(rows, x, code) if "TC" in ln["modifiers"].split()]
    for ln in hit:
        ln["modifiers"] = " ".join(m for m in ln["modifiers"].split() if m != "TC")
    return len(hit) == 2


def cancel(rows, x, code):
    for e in rows["exams"]:
        if e["exam_number"] == x:
            e["status"] = "cancelled"
    return True


SECOND = {"T1 side": change_side, "T2 supplier number": change_supplier, "T3 other exam code": change_code, "T4 no TC": drop_tc, "T5 exam cancelled": cancel}


@pytest.mark.parametrize("seed", [1, 5, 12, SEEDS[0]])
@pytest.mark.parametrize("label", list(SECOND))
def test_t1_to_t5_a_copied_bill_with_a_second_mistake_gets_one_finding_for_each_check_and_a_report(label, seed):
    base = rows_of(seed)
    ran = 0
    for x, code in billed_twice(base)[:4]:
        rows = rows_of(seed)
        if not SECOND[label](rows, x, code):
            continue
        ran += 1
        found = findings(rows)                       # FindingTwice would be raised here
        keys = [f.key for f in found]
        assert len(keys) == len(set(keys))
        mine = [f for f in found if f.key.endswith(f":{x}") and f.key not in {g.key for g in good(seed)}]
        both = {f"{ln['claim_number']}/{ln['line']}" for ln in rows["claims"] if ln["exam_number"] == x and ln["code"] in (code, "71045", "71046", "73110", "73130", "73552", "93970", "93971")}
        for f in mine:
            if f.check in ("E02", "E22", "E26", "E11", "E21", "E24", "E19"):
                assert len(set(f.claim_lines)) >= 2, (label, f.key, f.claim_lines)
        o, rec, files, same = whole(rows, seed)
        assert "FINDING-TWICE" not in o.reasons, (label, seed, x)
        assert o.answer in (c.DONE, c.NOTES) and files, (label, seed, x, o.answer, o.reasons)
    if label in ("T1 side", "T3 other exam code"):
        return          # not every month has a copied bill with a side, or with a code that has a partner
    assert ran, (label, seed)


def test_t6_two_findings_with_one_key_still_end_as_files_not_usable(monkeypatch, tmp_path):
    """FINDING-TWICE stays: if a check lists one thing twice for a reason we didn't think of, no report is made."""
    mod = next(m for m in all_checks() if m.KEY == "E02")
    real = mod.run

    def twice(month, prices, settings):
        out, read = real(month, prices, settings)
        return out + out[:1], read

    monkeypatch.setattr(mod, "run", twice)
    with pytest.raises(FindingTwice):
        findings(rows_of(SEEDS[0]))
    d = h.base(SEEDS[0])
    o, rec, files, same = r3.run(dict(d))
    assert (o.answer, o.reasons, files) == (c.NOT_USABLE, ["FINDING-TWICE"], {})


def test_an_order_code_that_is_not_in_our_price_list_is_a_finding_that_says_so():
    """Changed after the first run of the outside test: 40 of 72 planted orders used such a code and were missed."""
    rows = rows_of(SEEDS[0])
    (e,) = sided(rows, SEEDS[0])
    assert P.kind("79999") == "unknown"
    order_of(rows, e)["exam_ordered"] = "79999"
    (f,) = [x for x in new(rows, SEEDS[0]) if x.check == "E27"]
    assert "The order is for: code 79999." in f.what and "Code 79999 is not in our price list." in f.what and "nothing is wrong" in f.what
