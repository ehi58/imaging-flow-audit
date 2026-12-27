"""The score of the twelve sealed cases of round 2, as it was on 25 December 2026. Made-up data only.

The cases: tests/bad_data/sealed-cases-round2.md, written by a separate agent that had seen no test and
no code, and committed before any case was run. They were run once, on the code of commit 0046ab0.
The first score (3 found, 7 with one detail off, 2 missed) is a score of its own and is not changed.

    Found, all of it                  2 of 12   F12, F13
    Right answer, one detail differs  8 of 12   F7, F8, F9, F10, F14, M5, O4, O5
    Missed                            2 of 12   F11, M4

These tests hold the program to what it did that day, the misses too. A miss stays in this table.
If a later change closes one, the change gets its own commit and its own ordinary test.

Two cases could not be built to the letter. O4 asks for a full virtual disk: the write gets "no space
left" instead. M5 asks to stop our database: a stand-in store is down for the first send.
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))

from bad_data import cases as c  # noqa: E402
from bad_data import harness as h  # noqa: E402
from bad_data import score_sealed_round2 as s  # noqa: E402

SEEDS = pytest.mark.parametrize("seed", h.SEEDS)


def top(r):
    return next(i for i in r["issues"] if i["reason"] == r["reasons"][0])


@SEEDS
def test_F7_differs_day_first_dates_are_read_with_a_note_that_gives_no_count(seed):
    r = s.run_files("F7", seed)
    assert (r["answer"], r["reasons"], r["same_findings_as_the_good_month"], r["alerts"]) == (c.NOTES, ["NOTE-DATE-FORMAT"], True, 0)
    note = top(r)
    assert (note["file"], note["column"]) == ("reports.csv", "date_signed") and "day first" in note["text"]
    assert "177" not in note["text"]                       # the key asks for the count


@SEEDS
def test_F8_differs_long_dashes_in_a_shared_number_are_read_with_a_note_that_names_no_column(seed):
    r = s.run_files("F8", seed)
    assert (r["answer"], r["reasons"], r["same_findings_as_the_good_month"], r["alerts"]) == (c.NOTES, ["NOTE-WRITING"], True, 0)
    note = top(r)
    assert note["file"] == "orders.csv" and "182 values" in note["text"] and "long dash" in note["text"]
    assert note["column"] == "" and "order_number" not in note["text"]      # the key asks for the column


@SEEDS
def test_F9_differs_service_dates_a_day_late_are_asked_about_for_another_reason(seed):
    r = s.run_files("F9", seed)
    assert (r["answer"], r["side"], r["report_made"], r["alerts"], r["forbidden_in_the_alert"]) == (c.QUESTION, c.FILE, False, 1, [])
    assert r["reasons"] == ["DATES-OUTSIDE-PERIOD"]        # the rows that moved into the next month
    q = top(r)
    assert q["file"] == "claims.csv" and q["column"] == "service_date"
    assert "exams.csv" not in q["text"]                    # the key asks for both files and for the count of rows that do not fit


@SEEDS
def test_F10_differs_a_file_cut_inside_its_last_value_stops_as_a_date_that_cant_be_read(seed):
    r = s.run_files("F10", seed)
    assert (r["answer"], r["side"], r["reasons"], r["report_made"], r["alerts"]) == (c.NOT_USABLE, c.FILE, ["DATE-IMPOSSIBLE"], False, 1)
    stop = top(r)
    assert (stop["file"], stop["column"], len(stop["rows"])) == ("home_invoices.csv", "invoice_date", 1)
    assert "cut" not in stop["text"] and "middle of a row" not in stop["text"]        # the key asks that it says the file was cut off


@SEEDS
def test_F11_closed_in_round_3_a_birth_date_in_an_extra_row_of_the_cover_sheet_stops(seed):
    """When it was scored, the month passed as "done": a miss. Round 3 closed it. The score above is unchanged.
    The ordinary test is in tests/test_bad_data_round3_files.py."""
    r = s.run_files("F11", seed)
    assert (r["answer"], r["side"], r["reasons"], r["report_made"], r["alerts"], r["forbidden_in_the_alert"]) == (c.NOT_USABLE, c.FILE, ["PATIENT-DETAILS"], False, 1, [])


@SEEDS
def test_F12_found_a_fall_date_in_the_reason_text_is_no_birth_date(seed):
    r = s.run_files("F12", seed)
    assert (r["answer"], r["reasons"], r["same_findings_as_the_good_month"], r["alerts"]) == (c.DONE, [], True, 0)


@SEEDS
def test_F13_found_a_number_shaped_like_a_medicare_number_in_a_column_of_ours(seed):
    r = s.run_files("F13", seed)
    assert (r["answer"], r["side"], r["reasons"], r["report_made"], r["alerts"], r["forbidden_in_the_alert"]) == (c.NOT_USABLE, c.FILE, ["PATIENT-DETAILS"], False, 1, [])
    stop = top(r)
    assert (stop["file"], stop["column"]) == ("coverage.csv", "patient_number") and "1 row" in stop["text"] and s.MBI_SHAPED not in stop["text"]


@SEEDS
def test_F14_differs_an_unknown_word_for_the_side_is_a_question_on_another_side(seed):
    r = s.run_files("F14", seed)
    assert (r["answer"], r["reasons"], r["report_made"], r["alerts"], r["forbidden_in_the_alert"]) == (c.QUESTION, ["WORD-UNKNOWN"], False, 1, [])
    q = top(r)
    assert (q["file"], q["column"], q["rows"]) == ("exams.csv", "side", [61]) and "1 row" in q["text"] and "BIL" not in q["text"]
    assert r["side"] == c.CLIENT                           # the key says: the file


def test_M4_closed_in_round_3_a_correct_message_with_another_field_separator_is_kept():
    """When it was scored, the listener refused it: a miss. Round 3 closed it. The score above is unchanged.
    The ordinary test is in tests/test_bad_data_round3_messages.py."""
    r = s.run_message("M4")
    assert (r["replies"], r["kept"], r["crashed"], r["mails"]) == (["AA"], ["ORD0000777"], "", [])
    assert r["counts"] == {"messages: stored": 1}


def test_M5_differs_the_same_message_after_the_database_came_back_is_kept_once_and_one_more_mail_goes_out():
    r = s.run_message("M5")
    assert (r["replies"], r["kept"], r["crashed"]) == (["AE", "AA"], ["ORD0000778"], "")
    assert not any("same" in n or "second" in n or "twice" in n for n in r["notes"]["ORD0000778"])
    assert [m["subject"].split(":")[0] for m in r["mails"]] == ["Our side failed", "Solved"]     # the key: no new mail at the second send


def test_O4_differs_a_full_disk_is_our_side_and_the_mail_names_the_step_not_the_folder():
    r = s.run_o4(h.SEEDS[0])
    assert r["built_to_the_letter"] is False
    assert (r["answer"], r["side"], r["reasons"], r["alerts"]) == (c.OUR_SIDE, c.OURS, ["DISK-FULL"], 1)
    assert r["the_last_report_is_byte_for_byte_the_same"] is True and r["left_beside_the_report"] == [] and r["left_in_the_report_folder"] == []
    assert "The disk is full." in r["alert_wrong"] and "folder" not in r["alert_wrong"]         # the key asks that the report folder is named


def test_O5_closed_in_round_3_a_price_list_that_is_cut_off_is_named():
    """When it was scored, the run stopped as PROGRAM-ERROR and the mail did not name the price list: one detail off.
    Round 3 closed it. The score above is unchanged. The ordinary test is in tests/test_bad_data_round3_prices.py."""
    r = s.run_o5(h.SEEDS[0])
    assert r["last_row_fields"] < r["fields_in_a_whole_row"] and r["price_rows_kept"] < r["price_rows_in_all"]
    assert (r["answer"], r["side"], r["step"], r["report_made"], r["alerts"]) == (c.OUR_SIDE, c.OURS, "read the prices", False, 1)
    assert r["the_last_report_is_byte_for_byte_the_same"] is True and r["alert_side"].startswith(c.OURS)
    assert r["reasons"] == ["PRICES-CUT-OFF"] and "price list" in r["alert_wrong"] and "cut off" in r["alert_wrong"]
