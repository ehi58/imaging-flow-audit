"""Part 1: every bad file gets its answer. The plan is tests/bad_data/cases.py, written before the code.

For each file case, on two seeds: the right answer, the right side, the right reason with its file, rows
and column, no report unless the files can be used, and nothing in the alert that rule P2 forbids.
"""
from __future__ import annotations

import csv
import json
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))

from bad_data import cases as c  # noqa: E402
from bad_data import harness as h  # noqa: E402
from review import intake, readiness, run as review_run  # noqa: E402
from review.pdf import read_text  # noqa: E402

FIRST = h.SEEDS[0]
PARAMS = [pytest.param(case, seed, id=f"{case.id}-seed{n}") for case in c.FILE_CASES for n, seed in enumerate(h.SEEDS, 1)]


def says(case, seed):
    """The words the reason must hold. A count of the first seed's month is not asked of the second seed."""
    return [s for s in case.says if seed == FIRST or not any(ch.isdigit() for ch in s)]


@pytest.mark.parametrize("case,seed", PARAMS)
def test_a_file_case_gets_its_answer(case, seed, tmp_path):
    o, rec = h.run_case(case, seed, tmp_path)
    assert o.answer == case.answer, [f"{i.level} {i.reason} {i.text}" for i in o.intake.issues]
    report = tmp_path / "report"
    if case.answer in (c.DONE, c.NOTES):
        assert (report / review_run.WORKBOOK_NAME).is_file() and (report / review_run.SUMMARY_NAME).is_file()
        assert rec.alerts == [] and ("runs", case.answer) in rec.counts
        if case.same:
            assert tuple(sorted((f.key, f.amount, f.total) for f in o.findings)) == h.base_findings(seed)
    else:
        assert not report.exists(), "a report was made from files that can't be used"
        assert not list(tmp_path.glob(".report*")), "something half-made was left behind"
        assert o.side == case.side
        assert sorted({i.reason for i in o.intake.top}) == [case.reason]
        assert len(rec.alerts) == 1
    if case.answer == c.DONE:
        assert o.intake.issues == []
        return
    level = {c.NOTES: intake.NOTE_LEVEL, c.QUESTION: intake.QUESTION_LEVEL, c.NOT_USABLE: intake.STOP_LEVEL}[case.answer]
    rows = case.rows
    if case.id == "F18a":   # the plan's row is where the first seed's month has this reason; another seed has it elsewhere
        rows = [c.line(next(n for n, r in enumerate(c.rows(h.base(seed)["orders"])) if r["reason"] == "Wrist swelling. Too weak to leave the home."))]
        assert seed != FIRST or rows == case.rows
    match = [i for i in o.intake.issues if i.level == level and i.reason == case.reason and i.file == case.file and (not case.column or i.column == case.column)
             and (not rows or i.rows == rows) and all(s in i.text for s in says(case, seed))]
    assert match, [f"{i.level} {i.reason} {i.file} {i.column} {i.rows[:6]} {i.text}" for i in o.intake.issues]
    assert all(i.side == case.side for i in match)
    if case.answer == c.NOTES:
        assert {i.reason for i in o.intake.issues} == {case.reason}, "a fix made a second note that the plan does not name"
        return
    # the alert: five parts, the side, the reason, the run, and nothing that rule P2 forbids
    alert = rec.alerts[0]
    assert alert["answer"] == case.answer and alert["client"] == h.CLIENT and alert["run"] == o.run
    assert case.reason in alert["reason"].split() and alert["side"].startswith(case.side)
    assert all(alert[k] for k in ("came_in", "wrong", "side", "did", "todo"))
    assert h.forbidden_in(h.alert_text(alert), seed) == []
    for i in o.intake.issues:
        assert h.forbidden_in(i.text + " " + i.ask, seed) == [], i.reason
    # the run's folder: the list, a message for the client, the one-page answer
    assert (o.folder / review_run.DETAILS).is_file()
    message = (o.folder / review_run.MESSAGE).read_text(encoding="utf-8")
    assert h.forbidden_in(message, seed) == [] and "Ask the client" not in message
    pages = read_text((o.folder / readiness.NAME).read_bytes())
    assert len(pages) == 1 and h.forbidden_in(" ".join(pages[0]), seed) == []
    state = json.loads((o.folder / "run.json").read_text(encoding="utf-8"))
    assert state["state"] == "ended" and state["answer"] == case.answer


def test_the_plan_covers_all_32_rows_of_the_list():
    numbers = {int(k.id[1:3]) for k in c.FILE_CASES if k.id.startswith("F")} | {32}
    assert set(range(1, 33)) <= numbers
    assert any(k.id == "F32" for k in c.FAULT_CASES)


def test_the_same_bad_file_gives_the_same_answer_every_time(tmp_path):
    for case in [k for k in c.FILE_CASES if k.id in ("F12c", "F22a", "F27", "F30a")]:
        a, _ = h.run_case(case, FIRST, tmp_path / f"{case.id}-a")
        b, _ = h.run_case(case, FIRST, tmp_path / f"{case.id}-b")
        assert [(i.level, i.reason, i.file, i.column, i.rows, i.text, i.ask) for i in a.intake.issues] == [(i.level, i.reason, i.file, i.column, i.rows, i.text, i.ask) for i in b.intake.issues]


def test_the_sample_month_keeps_its_published_numbers(tmp_path):
    """Rule 5 of the job: good files keep their results."""
    o, _ = h.run_case(c.FILE_CASES[0], FIRST, tmp_path)
    assert o.answer == c.DONE and len(o.findings) == 47
    assert [v["amount"] for v in o.totals.values()] == [1533.44, 2360.58, 1318.03]
    assert o.intake.counts["claim_lines_that_fit"] == o.intake.counts["claim_lines_naming_an_exam"] == 260
    assert (o.intake.counts["finished_exams_with_a_bill_or_invoice"], o.intake.counts["finished_exams"]) == (175, 180)


def test_the_file_check_never_writes_into_the_clients_folder(tmp_path):
    case = next(k for k in c.FILE_CASES if k.id == "F12a")
    h.write_case(case, FIRST, tmp_path / "in")
    before = {p.name: (p.stat().st_size, p.read_bytes()) for p in (tmp_path / "in").iterdir()}
    o = review_run.run(tmp_path / "in", h.CLIENT, tmp_path / "report", tmp_path / "state", now=h.NOW, alerter=h.Recorder())
    assert {p.name: (p.stat().st_size, p.read_bytes()) for p in (tmp_path / "in").iterdir()} == before
    # A file with patient details is copied nowhere: no file we wrote holds the planted value.
    for p in tmp_path.rglob("*"):
        if p.is_file() and tmp_path / "in" not in p.parents:
            assert c.PLANTED_NAME.encode() not in p.read_bytes(), p
    assert "copied nowhere" in o.alert["did"] and "Delete exams.csv" in " ".join(i.ask for i in o.intake.top)


# ---------------------------------------------------------------- questions and answers

def answer(tmp, question, value, period="2026-10-01"):
    from review import answer as answer_mod
    return answer_mod.store(intake.About(tmp / "about"), question, value, "Ehi", "2026-12-02", period)


def rerun(tmp):
    return review_run.run(tmp / "in", h.CLIENT, tmp / "report", tmp / "state", about=tmp / "about", now=h.NOW, alerter=h.Recorder())


def test_an_unknown_word_is_a_question_and_its_answer_counts_from_then_on(tmp_path):
    case = next(k for k in c.FILE_CASES if k.id == "F30a")
    o, _ = h.run_case(case, FIRST, tmp_path)
    q = o.intake.top[0]
    assert q.qid == "WORD-UNKNOWN:exams.csv:status:Completed" and "Completed" not in q.text and "Completed" in q.local
    from review.answer import BadAnswer
    with pytest.raises(BadAnswer):
        answer(tmp_path, q.qid, "done")          # not one of our words: never guessed, never stored
    answer(tmp_path, q.qid, "finished")
    again = rerun(tmp_path)
    assert again.answer == c.NOTES and len(again.findings) == 47
    words = list(csv.DictReader((tmp_path / "about" / "words.csv").open(encoding="utf-8")))
    assert words == [{"kind": "status:exams", "theirs": "Completed", "ours": "finished", "who": "Ehi", "when": "2026-12-02"}]
    # The first tab of the workbook lists the answer, with who gave it and when.
    from openpyxl import load_workbook
    ws = load_workbook(tmp_path / "report" / review_run.WORKBOOK_NAME).worksheets[0]
    text = " ".join(str(v) for row in ws.iter_rows(values_only=True) for v in row if v)
    assert ws.title == "This run" and "done, with notes" in text and "word list (Ehi, 2026-12-02)" in text


def test_a_question_about_the_files_is_answered_with_one_command_and_listed(tmp_path):
    case = next(k for k in c.FILE_CASES if k.id == "F28")
    o, _ = h.run_case(case, FIRST, tmp_path)
    q = o.intake.top[0]
    homes = list(dict.fromkeys(r["home"] for r in c.rows(h.base(FIRST)["exams"])))
    # The mail names the home by its place in the list, never by its name. The name stays on the PC.
    assert "Home C" not in q.text and "Home C" in q.local and q.text.startswith(f"Home {homes.index('Home C') + 1} of {len(homes)}, in the order of exams.csv")
    answer(tmp_path, q.qid, "go-on")
    again = rerun(tmp_path)
    assert again.answer == c.NOTES and (tmp_path / "report" / review_run.WORKBOOK_NAME).is_file()
    listed = [i for i in again.intake.issues if i.reason == "HOME-FEW-BILLED"]
    assert listed and listed[0].answer == "go-on" and listed[0].answered_by == "Ehi, 2026-12-02"
    # The answer was a true finding: the review now lists the home's exams that were never billed.
    assert len(again.findings) > 47


def test_a_finished_exam_with_no_date_can_be_left_out(tmp_path):
    case = next(k for k in c.FILE_CASES if k.id == "F15")
    o, _ = h.run_case(case, FIRST, tmp_path)
    answer(tmp_path, o.intake.top[0].qid, "leave-out")
    again = rerun(tmp_path)
    assert again.answer == c.NOTES and len(again.intake.rows["exams"]) == 182


def test_an_answer_for_one_period_does_not_count_for_the_next(tmp_path):
    case = next(k for k in c.FILE_CASES if k.id == "F28")
    o, _ = h.run_case(case, FIRST, tmp_path)
    answer(tmp_path, o.intake.top[0].qid, "go-on", period="2026-09-01")
    assert rerun(tmp_path).answer == c.QUESTION


# ---------------------------------------------------------------- the one-page answer and the blank exports

def test_the_one_page_answer_works_on_blank_exports_without_a_review(tmp_path):
    from review import reader_csv
    reader_csv.write_blank(tmp_path)
    intake.write_blank_cover(tmp_path)
    result = intake.check(tmp_path, today=c.TODAY)
    # Blank exports have headings and no rows, and a cover sheet that is not filled in.
    assert result.answer == c.NOT_USABLE and {i.reason for i in result.top} == {"FILE-NO-ROWS"} and len(result.top) == 7
    assert {i.reason for i in result.of(intake.QUESTION_LEVEL)} == {"COVER-SHEET-INCOMPLETE"}
    pages = read_text(readiness.one_page(result))
    assert len(pages) == 1
    text = " ".join(pages[0])
    assert "Can we use these files?" in text and "can't find a name inside a sentence" in text and "Made-up data" in text


def test_the_one_page_answer_stays_one_page_when_everything_is_wrong(tmp_path):
    d = dict(h.base(FIRST))
    for name in c.FILES:
        (tmp_path / f"{name}.csv").write_bytes(b"\xef\xbb\xbf" + d[name].replace(b",", b";")[: len(d[name]) // 2])
    result = intake.check(tmp_path, today=c.TODAY)
    assert result.answer == c.NOT_USABLE and len(result.issues) > 15
    assert len(read_text(readiness.one_page(result))) == 1


def test_the_committed_sample_has_a_cover_sheet_and_passes_the_file_check():
    sample = ROOT / "reports" / "sample-billing-review"
    assert intake.check(sample / "month", today=c.TODAY).answer == c.DONE
    blank = (sample / "blank-exports" / "about-these-files.csv").read_text(encoding="utf-8")
    assert blank.splitlines()[0] == "what,value" and all(f"rows_{n}," in blank for n in c.FILES)


# ---------------------------------------------------------------- speed

def test_twenty_thousand_exams_finish_in_under_a_minute_with_the_same_findings(tmp_path):
    """The month of the sample, 112 times over: 20,160 finished exams. The findings are the sample's, 112 times."""
    times = 112
    d = h.base(FIRST)
    for name in c.FILES:
        rows = c.rows(d[name])
        big = []
        for i in range(times):
            for r in rows:
                q = dict(r)
                for k in ("exam_number", "order_number", "trip_number", "claim_number", "patient_number"):
                    if q.get(k):
                        q[k] = f"{q[k]}-{i}"
                big.append(q)
        (tmp_path / "in").mkdir(exist_ok=True)
        (tmp_path / "in" / f"{name}.csv").write_bytes(c.dump(big, list(rows[0])))
    (tmp_path / "in" / f"{c.COVER}.csv").write_bytes(h.recount({**{n: (tmp_path / 'in' / f'{n}.csv').read_bytes() for n in c.FILES}, c.COVER: d[c.COVER]}))
    start = time.perf_counter()
    o = review_run.run(tmp_path / "in", h.CLIENT, tmp_path / "report", tmp_path / "state", now=h.NOW, alerter=h.Recorder())
    took = time.perf_counter() - start
    assert o.answer == c.DONE and len(o.intake.rows["exams"]) == 183 * times
    assert len(o.findings) == 47 * times
    assert [v["amount"] for v in o.totals.values()] == [round(a * times, 2) for a in (1533.44, 2360.58, 1318.03)]
    assert took < 60, f"{took:.1f} s"
