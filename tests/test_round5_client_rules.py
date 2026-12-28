"""Round 5, part 1: the client's own rules (rules.csv in the client's folder). Made-up data only.

The cases stand in tests/bad_data/round5/cases.md. They were written and committed before the code.
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
for p in (str(ROOT), str(ROOT / "src"), str(ROOT / "tests")):
    if p not in sys.path:
        sys.path.insert(0, p)

from bad_data import harness as h  # noqa: E402
from bad_data import round5 as r5  # noqa: E402
from review import client_rules  # noqa: E402
from review import run as review_run  # noqa: E402
from review.intake import DONE, NOTES, QUESTION  # noqa: E402

BASE = h.base_findings(h.SEED_DEFAULT)      # the sample month: 47 findings


def never_billed_on_purpose(n: int = 5):
    """The sample month, with the bills of `n` clean exams taken out. Returns (the files, the exam numbers)."""
    rows = r5.rows_of()
    dirty = {k.split(":")[-1] for k, _, _ in BASE}
    signed = {r["exam_number"] for r in rows["reports"] if r["date_signed"]}
    billed = {r["exam_number"] for r in rows["claims"]}
    pool = [e["exam_number"] for e in rows["exams"] if e["status"] == "finished" and e["exam_number"] in signed and e["exam_number"] in billed and e["exam_number"] not in dirty]
    pick = pool[:12 * n:12]
    assert len(pick) == n
    rows["claims"] = [r for r in rows["claims"] if r["exam_number"] not in pick]
    return r5.as_files(rows), pick


def test_the_sample_month_has_47_findings():
    assert len(BASE) == 47


def test_r2_five_exams_with_no_bill_and_no_rule_are_five_more_findings(tmp_path):
    d, pick = never_billed_on_purpose()
    o = r5.Client(tmp_path).run(d)
    assert o.answer == DONE and len(o.findings) == 52
    assert sorted(set(f.key for f in o.findings) - {k for k, _, _ in BASE}) == sorted(f"E17:{x}" for x in pick)


def test_r1_with_a_rule_for_each_exam_the_month_has_its_47_findings_again(tmp_path):
    d, pick = never_billed_on_purpose()
    cl = r5.Client(tmp_path).rules(*[f"never-billed,exam,{x},the home pays a fixed price each month" for x in pick])
    o = cl.run(d)
    assert o.answer == NOTES
    assert tuple(r5.keys(o.findings)) == BASE
    assert [f.number for f in o.findings] == list(range(1, 48))
    assert [i.reason for i in o.intake.issues].count("NOTE-CLIENT-RULE") == 5
    text = cl.summary_text()
    assert "Not listed as never billed, by your rule" in text and "the home pays a fixed price each month" in text and "A. Owner, 2026-12-20" in text
    wb = cl.workbook()
    assert "Your rules" in wb.sheetnames
    tab = r5.tab_text(wb, "Your rules")
    for x in pick:
        assert x in tab
    assert f"Not listed as never billed, by your rule: exam {pick[0]}." in r5.tab_text(wb, "Start here")
    # nothing in a note holds the client's words or a value from a cell
    for i in o.intake.issues:
        assert "fixed price" not in i.text and not any(x in i.text for x in pick)


def home_never_billed(home: str = "Home C"):
    rows = r5.rows_of()
    exam_home = {e["exam_number"]: e["home"] for e in rows["exams"]}
    trip_home = {t["trip_number"]: t["home"] for t in rows["trips"]}
    rows["claims"] = [r for r in rows["claims"] if (exam_home.get(r["exam_number"]) or trip_home.get(r["trip_number"])) != home]
    rows["home_invoices"] = [r for r in rows["home_invoices"] if r["home"] != home]
    mine = [e["exam_number"] for e in rows["exams"] if e["home"] == home and e["status"] == "finished"]
    return r5.as_files(rows), mine


def test_r16_a_home_that_is_never_billed_is_a_question_without_the_rule(tmp_path):
    d, _ = home_never_billed()
    o = r5.Client(tmp_path).run(d)
    assert o.answer == QUESTION and "HOME-FEW-BILLED" in o.reasons


def test_r3_and_r16_with_the_rule_the_home_is_not_asked_about_and_not_listed(tmp_path):
    d, mine = home_never_billed()
    cl = r5.Client(tmp_path).rules("never-billed,home,Home C,\"Home C pays us a fixed price each month, by contract\"")
    o = cl.run(d)
    assert "HOME-FEW-BILLED" not in o.reasons and "FEW-EXAMS-BILLED" not in o.reasons
    if o.answer == QUESTION:        # the home is more than one exam in ten: that is asked once
        assert o.reasons == ["RULES-TAKE-OUT-MANY"]
        cl.answer(o, "RULES-TAKE-OUT-MANY")
        o = cl.run(d)
    assert o.answer == NOTES, o.reasons
    assert not [f for f in o.findings if f.check in ("E17", "E18") and f.home == "Home C"]
    assert f"{len(mine)} exams at Home C" in cl.summary_text()
    assert "Home C pays us a fixed price each month, by contract" in cl.summary_text()


def test_r4_a_bill_for_an_exam_that_is_never_billed_is_one_finding(tmp_path):
    d, pick = never_billed_on_purpose(1)
    billed = next(e["exam_number"] for e in r5.rows_of()["exams"] if e["status"] == "finished" and e["exam_number"] not in {k.split(":")[-1] for k, _, _ in BASE} and e["exam_number"] != pick[0]
                  and any(c["exam_number"] == e["exam_number"] for c in r5.rows_of()["claims"]))
    cl = r5.Client(tmp_path).rules(f"never-billed,exam,{pick[0]},not billed", f"never-billed,exam,{billed},not billed")
    o = cl.run(d)
    new = [f for f in o.findings if f.key not in {k for k, _, _ in BASE}]
    assert [f.key for f in new] == [f"E29:{billed}"]
    f = new[0]
    assert f.what.startswith("You told us that you never bill this exam. There is a bill.")
    assert f.amount is None and f.total == "None" and f.sure == "A person should check" and f.claim_lines
    assert o.totals == review_run.totals([x for x in o.findings if x.check != "E29"])     # the three amounts don't change


def test_r5_a_rule_by_code_names_the_one_exam_that_has_a_bill(tmp_path):
    rows = r5.rows_of()
    dirty = {k.split(":")[-1] for k, _, _ in BASE}
    code = "76770"
    mine = [e["exam_number"] for e in rows["exams"] if e["exam_done"] == code and e["status"] == "finished" and e["exam_number"] not in dirty]
    assert len(mine) >= 2
    keep = mine[0]
    rows["claims"] = [r for r in rows["claims"] if r["exam_number"] not in mine[1:]]
    cl = r5.Client(tmp_path).rules(f"never-billed,code,{code.lower()},we never bill kidney ultrasounds")
    o = cl.run(r5.as_files(rows))
    new = sorted(f.key for f in o.findings if f.key not in {k for k, _, _ in BASE})
    # every exam with that code that still has a bill: the one we kept, and any exam that the sample month already lists
    with_a_bill = sorted(f"E29:{e['exam_number']}" for e in rows["exams"] if e["exam_done"] == code and any(c["exam_number"] == e["exam_number"] for c in rows["claims"]))
    assert f"E29:{keep}" in new and new == with_a_bill, new
    assert not [f for f in o.findings if f.check == "E17" and f.subject[5:] in mine[1:]]


@pytest.mark.parametrize("seed", h.SEEDS)
def test_r6_a_home_that_is_left_out_has_no_finding_and_the_others_keep_theirs(tmp_path, seed):
    base = h.base_findings(seed)
    d = h.base(seed)
    cl = r5.Client(tmp_path).rules("leave-out,home,home d,another company does the billing for this home")
    o = cl.run(dict(d))
    if o.answer == QUESTION:
        assert o.reasons == ["RULES-TAKE-OUT-MANY"]
        cl.answer(o, "RULES-TAKE-OUT-MANY")
        o = cl.run(dict(d))
    assert o.answer == NOTES
    plain = r5.Client(tmp_path / "plain").run(dict(d))
    at_home = {f.key for f in plain.findings if f.home == "Home D"}
    assert at_home, "the positive control: the month has findings at this home"
    assert {f.key for f in o.findings} == {f.key for f in plain.findings} - at_home
    assert tuple(r5.keys(plain.findings)) == base
    n = len(o.rules.left_out)
    text = cl.summary_text()
    assert f"Left out by your rule: {n} exams at home d." in text
    assert f"We compared {len(plain.intake.rows['exams']) - sum(1 for e in plain.intake.rows['exams'] if e['status'] != 'finished') - n} finished exams" in text


def test_r7_a_payer_that_is_left_out_has_no_exam_finding_and_a_shared_trip_keeps_its_finding(tmp_path):
    seed = 5        # this month has findings for Commercial alone, and one trip that Commercial shares with Medicare
    d = h.base(seed)
    plain = r5.Client(tmp_path / "plain").run(dict(d))
    payer = "Commercial"
    cl = r5.Client(tmp_path).rules(f"leave-out,payer,{payer.upper()},the plan pays us by contract")
    o = cl.run(dict(d))
    if o.answer == QUESTION:
        cl.answer(o, "RULES-TAKE-OUT-MANY")
        o = cl.run(dict(d))
    assert o.answer == NOTES
    alone = {f.key for f in plain.findings if f.payer == payer}
    shared = {f.key for f in plain.findings if f.subject.startswith("Trip ") and payer in f.payer and f.payer != payer}
    assert alone and shared, "the positive control"
    assert not [f for f in o.findings if f.payer == payer]
    assert shared <= {f.key for f in o.findings}
    assert {f.key for f in o.findings} <= {f.key for f in plain.findings}


def test_r8_a_code_that_is_left_out_has_no_finding(tmp_path):
    d = h.base(h.SEED_DEFAULT)
    plain = r5.Client(tmp_path / "plain").run(dict(d))
    code = "93005"
    rows = r5.rows_of()
    exams = {e["exam_number"] for e in rows["exams"] if e["exam_done"] == code}
    # a trip whose every finished exam has the code is left out with them
    trips = {t["trip_number"] for t in rows["trips"] if {e["exam_done"] for e in rows["exams"] if e["trip_number"] == t["trip_number"] and e["status"] == "finished"} == {code}}
    hit = {f.key for f in plain.findings if f.subject[5:] in exams or (f.subject.startswith("Trip ") and f.subject[5:] in trips)}
    assert [k for k in hit if not k.startswith("E16")] and [k for k in hit if k.startswith("E16")], "the positive control"
    cl = r5.Client(tmp_path).rules(f"leave-out,code,{code},we do not review EKGs here")
    o = cl.run(dict(d))
    if o.answer == QUESTION:
        cl.answer(o, "RULES-TAKE-OUT-MANY")
        o = cl.run(dict(d))
    assert {f.key for f in o.findings} == {f.key for f in plain.findings} - hit


def test_r9_a_rule_that_fits_nothing_is_a_note_with_its_line(tmp_path):
    cl = r5.Client(tmp_path).rules("leave-out,home,Home Z,closed last year")
    o = cl.run(dict(h.base(h.SEED_DEFAULT)))
    assert o.answer == NOTES and o.reasons == ["NOTE-RULE-FITS-NOTHING"]
    note = next(i for i in o.intake.issues if i.reason == "NOTE-RULE-FITS-NOTHING")
    assert "line 2" in note.text and "Home Z" not in note.text
    assert tuple(r5.keys(o.findings)) == BASE
    assert "Your rule fits no exam of this month" in cl.summary_text()


def test_r10_rules_that_take_out_more_than_one_exam_in_ten_are_a_question(tmp_path):
    rows = r5.rows_of()
    finished = [e for e in rows["exams"] if e["status"] == "finished"]
    homes = sorted({e["home"] for e in finished}, key=lambda x: -sum(1 for e in finished if e["home"] == x))
    assert sum(1 for e in finished if e["home"] == homes[0]) > len(finished) / 10
    cl = r5.Client(tmp_path).rules(f"leave-out,home,{homes[0]},not ours")
    d = h.base(h.SEED_DEFAULT)
    o = cl.run(dict(d))
    assert o.answer == QUESTION and o.reasons == ["RULES-TAKE-OUT-MANY"] and o.report is None
    q = next(i for i in o.intake.issues if i.qid == "RULES-TAKE-OUT-MANY")
    assert "more than one in ten" in q.text and homes[0] not in h.alert_text(cl.rec.alerts[-1])
    cl.answer(o, "RULES-TAKE-OUT-MANY")
    o = cl.run(dict(d))
    assert o.answer == NOTES and o.report is not None


def test_r11_a_rule_never_hides_a_finding_that_an_earlier_report_showed(tmp_path):
    d = dict(h.base(h.SEED_DEFAULT))
    cl = r5.Client(tmp_path)
    first = cl.run(dict(d))
    assert tuple(r5.keys(first.findings)) == BASE
    target = max((f for f in first.findings if f.check == "E17" and f.amount), key=lambda f: f.amount)
    cl.rules(f"never-billed,exam,{target.subject[5:]},that one is right: the home pays for it")
    o = cl.run(dict(d))
    assert o.answer == NOTES and "NOTE-RULE-KEPT-FINDING" in o.reasons
    assert tuple(r5.keys(o.findings)) == BASE          # the finding and its amount stay
    kept = next(f for f in o.findings if f.key == target.key)
    assert "that one is right: the home pays for it" in kept.what and "A. Owner, 2026-12-20" in kept.what and "earlier report" in kept.what
    assert o.totals == first.totals
    assert "stays in the list against a rule of yours" in cl.summary_text()
    row = next(r for r in cl.workbook()["Findings"].iter_rows(min_row=4, values_only=True) if r[2] == target.subject and "never billed" in str(r[1]).lower() or (r[2] == target.subject and "earlier report" in str(r[1])))
    assert "earlier report" in row[1]


def test_r12_the_same_rule_takes_the_finding_out_when_no_report_showed_it(tmp_path):
    d = dict(h.base(h.SEED_DEFAULT))
    target = max((k for k in BASE if k[0].startswith("E17:") and k[1]), key=lambda k: k[1])
    cl = r5.Client(tmp_path).rules(f"never-billed,exam,{target[0].split(':')[1]},the home pays for it")
    o = cl.run(d)
    assert o.answer == NOTES and "NOTE-RULE-KEPT-FINDING" not in o.reasons
    assert tuple(r5.keys(o.findings)) == tuple(k for k in BASE if k != target)
    assert o.rules.out == {2: 1}


BAD = [
    ("skip,exam,X-0001,why,A. Owner,2026-12-20", "column rule", "skip"),
    ("never-billed,payer,Medicare,why,A. Owner,2026-12-20", "column what", "payer"),
    ("leave-out,exam,X-0001,why,A. Owner,2026-12-20", "column what", "X-0001"),
    ("leave-out,home,,why,A. Owner,2026-12-20", "column value is empty", "A. Owner"),
    ("leave-out,home,Home A,why,,2026-12-20", "who said it", "Home A"),
    ("leave-out,home,Home A,why,A. Owner,20 December", "column when", "20 December"),
    ("leave-out,payer,Blue Plan,why,A. Owner,2026-12-20", "payer", "Blue Plan"),
    ("leave-out,home,Home A,a reason, with a comma,A. Owner,2026-12-20", "fields", "a reason"),
]


@pytest.mark.parametrize("line,says,value", BAD)
def test_r13_r14_a_line_that_we_cant_read_is_our_side_and_names_the_line(tmp_path, line, says, value):
    cl = r5.Client(tmp_path).write("rules.csv", "rule,what,value,why,who,when\nleave-out,home,Home Z,closed,A. Owner,2026-12-20\n" + line + "\n")
    o = cl.run(dict(h.base(h.SEED_DEFAULT)))
    assert o.answer == review_run.OUR_SIDE and o.reasons == ["CLIENT-RULES-NOT-USABLE"] and o.report is None
    text = h.alert_text(cl.rec.alerts[-1])
    assert "rules.csv, line 3" in text and says in text
    assert value not in text, "the text holds no value from a cell"


def test_r13_other_headings_are_our_side_too(tmp_path):
    cl = r5.Client(tmp_path).write("rules.csv", "rule,what,value\nleave-out,home,Home A\n")
    o = cl.run(dict(h.base(h.SEED_DEFAULT)))
    assert o.answer == review_run.OUR_SIDE and "line 1" in h.alert_text(cl.rec.alerts[-1])


@pytest.mark.parametrize("text", [None, "rule,what,value,why,who,when\n", "rule,what,value,why,who,when\n\n,,,,,\n"])
def test_r15_no_rules_is_the_sample_as_it_is(tmp_path, text):
    cl = r5.Client(tmp_path)
    if text is not None:
        cl.write("rules.csv", text)
    o = cl.run(dict(h.base(h.SEED_DEFAULT)))
    assert o.answer == DONE and tuple(r5.keys(o.findings)) == BASE
    assert "Your rules" not in cl.workbook().sheetnames
    assert "your rule" not in cl.summary_text().lower()


def test_a_payer_may_be_written_in_the_clients_own_word(tmp_path):
    cl = r5.Client(tmp_path).write("words.csv", "kind,theirs,ours,who,when\npayer:claims,MCR ADV,Medicare Advantage,Ehi,2026-12-01\n")
    cl.rules("leave-out,payer,mcr adv,by contract")
    assert [r.value for r in client_rules.read(cl.about)] == ["Medicare Advantage"]


def test_judge_uses_the_rules_too(tmp_path):
    d, pick = never_billed_on_purpose()
    cl = r5.Client(tmp_path).rules(*[f"never-billed,exam,{x},fixed price" for x in pick])
    folder = tmp_path / "in"
    folder.mkdir()
    for stem, raw in d.items():
        (folder / f"{stem}.csv").write_bytes(raw)
    from bad_data import cases as c
    from review.prices import Prices
    j = review_run.judge(folder, cl.about, today=c.TODAY, prices=Prices())
    assert j.answer == NOTES and tuple(r5.keys(j.findings)) == BASE and len(j.rules.all_taken) == 5
    cl.write("rules.csv", "rule,what,value,why,who,when\nnope,exam,X,why,A,2026-12-20\n")
    j = review_run.judge(folder, cl.about, today=c.TODAY, prices=Prices())
    assert j.answer == review_run.OUR_SIDE and "line 2" in j.top[0].text


# ---- the planted cases of E29 (review/plants/e29.py), each alone in a good month with no planted mistake

def _planted(seed: int, variant: str, tmp_path, module: str = "e29"):
    import importlib
    from review.generate import generate
    from review.plants import Ctx
    from review.prices import Prices
    from review.settings import Settings
    rows, lookalikes = generate(seed, Prices(), Settings())
    ctx = Ctx(rows, seed + 7, protected_exams={x for la in lookalikes for x in la["exams"]}, protected_trips={x for la in lookalikes for x in la["trips"]})
    mod = importlib.import_module(f"review.plants.{module}")
    t = mod.VARIANTS[variant](ctx) if hasattr(mod, "VARIANTS") and variant in mod.VARIANTS else mod.plant(ctx)
    cl = r5.Client(tmp_path).write("rules.csv", "rule,what,value,why,who,when\n" + "".join(x + "\n" for x in ctx.client_rules))
    return t, cl.run(r5.as_files(rows)), cl


@pytest.mark.parametrize("seed", h.SEEDS)
@pytest.mark.parametrize("variant", ["bill_for_an_exam_named_by_number", "bill_for_an_exam_of_a_code_that_is_never_billed", "no_bill_for_an_exam_that_is_never_billed"])
def test_each_planted_case_of_e29_is_found_and_nothing_else_is(tmp_path, seed, variant):
    from review.plants import e29
    assert set(e29.VARIANTS) == {"bill_for_an_exam_named_by_number", "bill_for_an_exam_of_a_code_that_is_never_billed", "no_bill_for_an_exam_that_is_never_billed"}
    t, o, _ = _planted(seed, variant, tmp_path)
    assert o.answer == NOTES, o.reasons
    assert [f.key for f in o.findings] == ([t["expected_key"]] if t["expected_key"] else [])


def test_without_a_rule_e29_reads_nothing_and_the_good_months_stay_silent(tmp_path):
    from review import reader_csv
    from review.checks import run_all
    from review.generate import generate
    from review.prices import Prices
    from review.settings import Settings
    for seed in h.SEEDS:
        rows, _ = generate(seed, Prices(), Settings())
        reader_csv.write_month(rows, tmp_path / str(seed))
        results, findings = run_all(reader_csv.read_month(tmp_path / str(seed)), Prices(), Settings())
        assert findings == []
        assert next(r for r in results if r.check == "E29").records_read == 0
