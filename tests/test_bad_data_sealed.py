"""The twelve sealed cases of a separate AI agent, scored apart. Made-up data only.

The cases are in tests/bad_data/sealed-cases.md, word for word, committed before any was run.
They were scored on 25 December 2026 against the code of commit 38a9f75. Nothing was tuned to them.

The score, as it was written that day:

    found, all of it                    3 of 12    F1, M2, O3
    right answer, one detail differs    7 of 12    F2, F4, F6, M1, M3, O1, O2
    missed                              2 of 12    F3, F5

The two misses:
    F3  Birth dates sit in an extra column with a harmless name. The file check left the column out
        with a note and never looked inside it. The review went on. It should have stopped.
    F5  One file lost the leading zeros of its patient numbers. Every file passed by itself. The review
        went on and gave other findings than the good month, with no word. It should have asked.

The seven differences are in DIFFERS below, each with what the agent's key asked and what the program did.

These tests hold the program to what it did that day, the misses too. A miss stays in this table.
If a later change closes one, the change gets its own commit and its own ordinary test, and this
file keeps the score as it was written, with its date.

Since then (round 2, 25 December 2026, later the same day): the file check looks inside every column
that is not ours and looks up every number that two files share. F3 now gives "files not usable"
and F5 gives "a question first". Their ordinary tests are in tests/test_bad_data_together.py. The
two tests below were changed to what the program does now, and they say what it did when it was
scored. The mail about a locked client file now names the file, so the test of O1 was changed the
same way. A killed run (O2) is still found at the next start, as that test says. The alert service
now also reports it after two minutes without a sign of life (tests/test_bad_data_alerts_round2.py).
The score above is not changed: 3 found, 7 with one detail off, 2 missed.
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))

from bad_data import cases as c  # noqa: E402
from bad_data import harness as h  # noqa: E402
from bad_data import score_sealed as s  # noqa: E402

FOUND = ["F1", "M2", "O3"]
MISSED = ["F3", "F5"]
DIFFERS = {
    "F2": "The key says the cause is on the side of \"the file\". The program says \"the client's system\". The answer, the file, the column and the count are as the key asks. The word itself stays on the PC.",
    "F4": "The key asks for a note about 3 empty rows. The program took them out and said nothing: its answer is \"done\".",
    "F6": "The key asks that the heading found twice is named. The program asks about the missing column only.",
    "M1": "The key says \"done\" with nothing named. The program keeps the message, answers AA, and adds a note that one letter can't be read.",
    "M3": "The key says no mail at once. The program sends one mail for a refused message, as the plan of this job says.",
    "O1": "The key asks that the mail names the file that could not be opened. The mail names the step only. The file's name is in the run's folder.",
    "O2": "The key asks for a mail at once. A killed program can't send one. The next start of the review finds the cut-off run and sends it. "
          "The step on record is \"make the workbook\": the kill came after the workbook file was written and before the next step began.",
}
WINDOWS = pytest.mark.skipif(sys.platform != "win32", reason="the fault needs a file held open the way Windows programs hold it")


def test_the_score_names_all_twelve_cases_once():
    assert sorted(FOUND + MISSED + list(DIFFERS)) == sorted(["F1", "F2", "F3", "F4", "F5", "F6", "M1", "M2", "M3", "O1", "O2", "O3"])
    text = (ROOT / "tests" / "bad_data" / "sealed-cases.md").read_text(encoding="utf-8")
    assert text.count("\n### ") == 12


@pytest.mark.parametrize("seed", h.SEEDS)
def test_F1_found_a_line_break_inside_a_quoted_field_changes_nothing(seed):
    r = s.run_files("F1", seed)
    assert (r["answer"], r["alerts"], r["same_findings_as_the_good_month"]) == (c.DONE, 0, True)


@pytest.mark.parametrize("seed", h.SEEDS)
def test_F2_differs_a_word_that_is_almost_known_is_a_question(seed):
    r = s.run_files("F2", seed)
    (i,) = r["issues"]
    assert (r["answer"], r["report_made"], i["reason"], i["file"], i["column"], len(i["rows"])) == (c.QUESTION, False, "WORD-UNKNOWN", "orders.csv", "order_status", 3)
    assert r["side"] == c.CLIENT                       # the key says "the file"
    assert r["forbidden_in_the_alert"] == []


@pytest.mark.parametrize("seed", h.SEEDS)
def test_F3_was_MISSED_when_scored_and_is_stopped_since_round_2(seed):
    """When scored: "done, with notes", reason NOTE-EXTRA-COLUMN, a report was made, no mail. The key: files not usable, and a mail."""
    r = s.run_files("F3", seed)
    assert (r["answer"], r["reasons"], r["report_made"], r["alerts"]) == (c.NOT_USABLE, ["PATIENT-DETAILS"], False, 1)
    assert r["forbidden_in_the_alert"] == []


@pytest.mark.parametrize("seed", h.SEEDS)
def test_F4_differs_empty_rows_at_the_end_are_taken_out_with_no_note(seed):
    r = s.run_files("F4", seed)
    assert (r["answer"], r["same_findings_as_the_good_month"], r["alerts"]) == (c.DONE, True, 0)                       # the key: done, with a note


@pytest.mark.parametrize("seed", h.SEEDS)
def test_F5_was_MISSED_when_scored_and_is_asked_about_since_round_2(seed):
    """When scored: "done", a report with other findings than the good month, no word. The key: a question first."""
    r = s.run_files("F5", seed)
    assert (r["answer"], r["report_made"], r["alerts"]) == (c.QUESTION, False, 1)
    assert "FILES-DONT-FIT" in r["reasons"] and r["side"] == c.UNKNOWN


@pytest.mark.parametrize("seed", h.SEEDS)
def test_F6_differs_a_heading_that_is_there_twice_is_a_question_about_the_missing_column(seed):
    r = s.run_files("F6", seed)
    (i,) = r["issues"]
    assert (r["answer"], r["side"], r["report_made"], i["reason"], i["file"], i["column"]) == (c.QUESTION, c.FILE, False, "COLUMN-UNKNOWN", "claims.csv", "payer")
    assert "twice" not in i["text"]                    # the key asks for this


def test_M1_differs_one_old_style_letter_is_kept_with_a_note():
    r = s.run_message("M1")
    assert (r["replies"], r["kept"], r["mails"], r["crashed"], r["raw_holds_the_name"]) == (["AA"], ["ORD0000001"], [], "", True)
    assert any("can't be read" in n for n in r["notes"]["ORD0000001"])          # the key says nothing is named


def test_M2_found_an_end_mark_split_over_two_sends_loses_nothing():
    r = s.run_message("M2")
    assert (r["replies"], r["kept"], r["mails"], r["crashed"], r["bytes_still_held"]) == (["AA", "AA"], ["ORD0000001", "ORD0000002"], [], "", 0)
    assert r["counts"] == {"messages: stored": 2}


def test_M3_differs_an_empty_frame_is_refused_and_the_next_message_is_kept():
    r = s.run_message("M3")
    assert (r["replies"], r["kept"], r["crashed"]) == (["AR", "AA"], ["ORD0000001"], "")
    assert r["counts"] == {"messages: refused": 1, "messages: stored": 1}
    (m,) = r["mails"]                                  # the key says no mail at once
    assert "Reason MESSAGE-REFUSED." in m["body"] and "Whose side:    the client's system." in m["body"]


@WINDOWS
def test_O1_differed_when_scored_and_names_the_file_since_round_2():
    """When scored: our side, at the step "check the files", and the mail named no file. The key asks that the file is named."""
    r = s.run_o1(h.SEEDS[0])
    assert (r["answer"], r["side"], r["step"], r["alerts"]) == (c.OUR_SIDE, c.OURS, "check the files", 1)
    assert "claims.csv could not be read" in r["alert_wrong"] and r["reasons"] == ["CLIENT-FILE-LOCKED"]


@WINDOWS
def test_O2_differs_a_killed_run_is_found_at_the_next_start():
    r = s.run_o2(h.SEEDS[0])
    assert r["after_the_kill"]["the_last_report_is_byte_for_byte_the_same"] is True
    n = r["at_the_next_start"]
    assert (n["answer"], n["side"], n["reasons"], n["alerts"]) == (c.OUR_SIDE, c.OURS, ["RUN-CUT-OFF"], 1)
    assert n["the_last_report_is_byte_for_byte_the_same"] is True and n["half_made_folders_left"] == []
    assert n["step"] in ("make the workbook", "make the summary")


@WINDOWS
def test_O3_found_an_open_workbook_leaves_the_last_report_whole():
    r = s.run_o3(h.SEEDS[0])
    assert (r["answer"], r["side"], r["reasons"], r["step"], r["alerts"]) == (c.OUR_SIDE, c.OURS, ["REPORT-IN-USE"], "put the report in place", 1)
    assert r["the_last_report_is_byte_for_byte_the_same"] is True and r["half_made_folders_left"] == []
    assert r["files_in_the_last_report"] == ["billing-review-summary.pdf", "billing-review.xlsx", "run.txt"]
