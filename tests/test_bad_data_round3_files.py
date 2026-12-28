"""Round 3, part 3: files that a real company could send. Made-up data only.

The plan, committed before the code:

| Case | The answer it must get |
|---|---|
| A home's name has an accent or another alphabet | The report is made. A letter the PDF can't draw is replaced, with a note. The workbook keeps it |
| A control character in a cell | Taken out, with a note |
| A cell with 200,000 letters | A question about that file and row. Not "our side" |
| A cell that starts with =, +, - or @ | Text in our workbook. No cell of any sheet is a formula |
| Names in patient_number | Files not usable: patient details |
| A birth date inside a number | Files not usable: patient details |
| A birth date in an extra row of the cover sheet (sealed case F11) | Files not usable: patient details |
| claims.csv and claims (1).csv in one folder | A question: which one is right? |
| Dates with a time or a time zone, two-digit years, "Oct 14, 2026" | Read, with a note, when there is only one way to read them |
| A time zone, and the client's settings name none | A question. The day is not guessed |
| "NULL", "N/A", "-" and "0000-00-00" where a cell is empty | Read as empty, with a note |
"""
from __future__ import annotations

import io
import re
import sys
from datetime import date
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
for p in (str(ROOT), str(ROOT / "src"), str(ROOT / "tests")):
    if p not in sys.path:
        sys.path.insert(0, p)

from bad_data import cases as c  # noqa: E402
from bad_data import harness as h  # noqa: E402
from bad_data import round3 as r3  # noqa: E402
from review import run as review_run  # noqa: E402

GOOD = lambda: dict(h.base(h.SEED_DEFAULT))  # noqa: E731
N_GOOD = len(h.base_findings(h.SEED_DEFAULT))


def every_file(fn):
    return lambda d: {k: (fn(v) if k != c.COVER else v) for k, v in d.items()}


def workbook(files):
    from openpyxl import load_workbook
    return load_workbook(io.BytesIO(files[review_run.WORKBOOK_NAME]))


def cells(wb):
    return [x for ws in wb.worksheets for row in ws.iter_rows() for x in row if x.value is not None]


# ---------------------------------------------------------------- letters

@pytest.mark.parametrize("name, in_pdf", [("Residencia Pe\u00f1a", "Residencia Pena"), ("R\u00e9sidence \u00c9toile \u5bb6", "Residence Etoile ?")])
def test_a_homes_name_with_an_accent_or_another_alphabet_gets_its_report(name, in_pdf):
    o, rec, files, _ = r3.run(every_file(lambda v: v.replace(b"Home A", name.encode()))(GOOD()), homes=r3.sample_homes({"Home A": name}))       # since round 4 the client's homes.csv names each home
    assert o.answer == c.NOTES and "NOTE-LETTERS" in o.reasons and len(o.findings) == N_GOOD and rec.alerts == []
    assert "PDF" in r3.top(o, "NOTE-LETTERS").text and "workbook keeps" in r3.top(o, "NOTE-LETTERS").text
    assert any(isinstance(x.value, str) and name in x.value for x in cells(workbook(files)))        # the workbook keeps the letters
    pdf = files[review_run.SUMMARY_NAME].decode("latin-1")
    assert name not in pdf
    if in_pdf in pdf or "Home B" in pdf:            # the summary names a home only when a finding does
        assert "Home A" not in pdf


def test_the_pdf_writer_replaces_a_letter_it_cant_draw_and_never_stops():
    from review import pdf
    assert pdf.drawable("Residencia Pe\u00f1a") == "Residencia Pena"
    assert pdf.drawable("\u00c9toile \u5bb6 \u2013 n\u00ba 5") == "Etoile ? - n? 5" or pdf.drawable("\u00c9toile \u5bb6 \u2013 n\u00ba 5") == "Etoile ? - no 5"
    assert pdf.drawable("plain text, 100%") == "plain text, 100%"
    assert pdf.text_width("Pe\u00f1a", "regular", 10) == pdf.text_width("Pena", "regular", 10)
    page = pdf.Page()
    page.text(10, 10, "Pe\u00f1a \u5bb6")
    assert "Pena ?" in "".join(page.ops)


# ---------------------------------------------------------------- odd cells

def test_a_control_character_in_a_cell_is_taken_out_with_a_note():
    o, rec, files, same = r3.run(r3.col("trips", "home", lambda i, v: v + "\x07" if i == 7 else v)(GOOD()))
    assert (o.answer, same, rec.alerts) == (c.NOTES, True, []) and "NOTE-CONTROL-CHARACTER" in o.reasons
    note = r3.top(o, "NOTE-CONTROL-CHARACTER")
    assert note.file == "trips.csv" and "1 cell" in note.text and "took" in note.text


def test_a_line_break_inside_a_quoted_text_is_no_control_character():
    o, rec, files, same = r3.run(r3.col("orders", "reason", lambda i, v: "Wrist swelling.\nToo weak to leave the home." if i == 7 else v)(GOOD()))
    assert (o.answer, o.reasons, same) == (c.DONE, [], True)


def test_a_cell_with_200_000_letters_is_a_question_about_that_file_and_row():
    o, rec, files, _ = r3.run(r3.col("orders", "reason", lambda i, v: "x" * 200000 if i == 7 else v)(GOOD()))
    assert (o.answer, o.side, o.reasons, files) == (c.QUESTION, c.FILE, ["CELL-TOO-LONG"], {})
    q = r3.top(o, "CELL-TOO-LONG")
    assert (q.file, q.column, q.rows) == ("orders.csv", "reason", [9])          # the line in the file: the headings are line 1
    assert len(r3.mail_text(rec)) < 3000 and "xxxx" not in r3.mail_text(rec)


@pytest.mark.parametrize("start", ["=HYPERLINK(1)", "=1+1", "+1+1", "-1+1", "@SUM(1)", "=cmd|' /C calc'!A0"])
def test_a_cell_that_starts_like_a_formula_is_text_in_every_sheet_of_our_workbook(start):
    o, rec, files, _ = r3.run(every_file(lambda v: v.replace(b"Home A", start.encode()))(GOOD()), homes=r3.sample_homes({"Home A": start}))
    assert o.report and len(o.findings) == N_GOOD
    wb = workbook(files)
    assert len(wb.worksheets) >= 3
    for ws in wb.worksheets:
        assert [x.coordinate for row in ws.iter_rows() for x in row if x.data_type == "f"] == [], ws.title
    held = [x for x in cells(wb) if isinstance(x.value, str) and start in x.value]
    assert held and all(x.data_type == "s" for x in held)


def test_the_sample_workbook_has_no_formula_in_any_sheet():
    o, rec, files, same = r3.run(GOOD())
    assert same and [x.coordinate for x in cells(workbook(files)) if x.data_type == "f"] == []


# ---------------------------------------------------------------- patient details in places nobody looks

PRIVATE = [
    ("names in patient_number", every_file(lambda v: re.sub(rb"Patient (\d{3})", rb'"SAMPLE, RESIDENT \1"', v)), "patient_number", "a name", ["SAMPLE", "RESIDENT"]),
    ("a name with no comma", every_file(lambda v: re.sub(rb"Patient (\d{3})", rb"Avery Ashford \1", v)), "patient_number", "a name", ["Avery", "Ashford"]),
    ("a birth date inside the number", every_file(lambda v: re.sub(rb"Patient (\d{3})", rb"19390314-\1", v)), "patient_number", "a date", ["1939"]),
    ("a birth date inside the number, month first", every_file(lambda v: re.sub(rb"Patient (\d{3})", rb"\g<1>03141939", v)), "patient_number", "a date", ["1939"]),
]


@pytest.mark.parametrize("what, change, column, said, secret", PRIVATE, ids=[x[0] for x in PRIVATE])
def test_patient_details_in_the_patient_number_make_the_files_not_usable(what, change, column, said, secret):
    o, rec, files, _ = r3.run(change(GOOD()))
    assert (o.answer, o.side, o.reasons, files) == (c.NOT_USABLE, c.FILE, ["PATIENT-DETAILS"], {})
    stop = r3.top(o, "PATIENT-DETAILS")
    assert stop.column == column and said in stop.text and re.search(r"\d+ rows?", stop.text)
    shown = r3.mail_text(rec) + "".join(i.text for i in o.intake.issues)
    assert not [w for w in secret if w in shown]


def test_the_good_patient_numbers_are_no_names_and_no_dates():
    for seed in h.SEEDS:
        o, rec, files, same = r3.run(dict(h.base(seed)), seed=seed)
        assert (o.answer, same) == (c.DONE, True)
    o, rec, files, same = r3.run(every_file(lambda v: re.sub(rb"Patient (\d{3})", rb"PT-2026\1", v))(GOOD()))        # a year of today inside a number is no birth date
    assert o.answer in (c.DONE, c.NOTES) and "PATIENT-DETAILS" not in o.reasons


COVER_ROWS = [("note,Patient 017 date of birth 03/14/1939 per the home\n", ["1939", "03/14"]), ("contact,call 555-201-3344\n", ["555-201"]), ("note,born 1939-03-14\n", ["1939"]),
              ("note,,,1939-03-14\n", ["1939"]), ("mbi,3KT4WN5YR62\n", ["3KT4"])]


@pytest.mark.parametrize("row, secret", COVER_ROWS)
def test_sealed_case_F11_patient_details_in_an_extra_row_of_the_cover_sheet(row, secret):
    d = GOOD()
    d[c.COVER] = d[c.COVER] + row.encode()
    o, rec, files, _ = r3.run(d)
    assert (o.answer, o.side, o.reasons, files) == (c.NOT_USABLE, c.FILE, ["PATIENT-DETAILS"], {})
    stop = r3.top(o, "PATIENT-DETAILS")
    assert stop.file == f"{c.COVER}.csv" and stop.rows == [13] and "1 row" in stop.text          # the line in the file: the headings are line 1
    shown = r3.mail_text(rec) + stop.text
    assert not [w for w in secret if w in shown] and len(rec.alerts) == 1


def test_a_harmless_extra_row_of_the_cover_sheet_is_left_alone():
    d = GOOD()
    d[c.COVER] = d[c.COVER] + b"exported_by,billing system\nexported_on,2026-12-01\n"
    o, rec, files, same = r3.run(d)
    assert (o.answer, same) == (c.DONE, True)


# ---------------------------------------------------------------- the same file twice

@pytest.mark.parametrize("second", ["claims (1)", "claims - Copy", "Copy of claims", "claims(2)", "CLAIMS (1)"])
def test_a_file_that_is_there_twice_with_other_rows_is_a_question(second):
    d = GOOD()
    d[second] = b"\n".join(d["claims"].split(b"\n")[:200]) + b"\n"
    o, rec, files, _ = r3.run(d)
    assert (o.answer, o.side, o.reasons, files) == (c.QUESTION, c.FILE, ["FILE-TWICE"], {})
    q = r3.top(o, "FILE-TWICE")
    assert q.file == "claims.csv" and f"{second}.csv" in q.text and "Which one is right" in q.text


def test_a_second_copy_with_the_same_bytes_is_a_note():
    d = GOOD()
    d["claims (1)"] = d["claims"]
    o, rec, files, same = r3.run(d)
    assert (o.answer, same) == (c.NOTES, True) and "NOTE-FILE-TWICE" in o.reasons


# ---------------------------------------------------------------- dates and empty cells as programs write them

iso = date.fromisoformat
DATES = [
    ("a time", "exams", "exam_date", lambda v: v + " 08:15:00", "a time"),
    ("a time with T", "exams", "exam_date", lambda v: v + "T08:15", "a time"),
    ("a time zone", "exams", "exam_date", lambda v: v + "T23:30:00-04:00", "a time zone"),
    ("the time zone Z, early in the day", "exams", "exam_date", lambda v: (iso(v) + (iso("2026-01-02") - iso("2026-01-01"))).isoformat() + "T02:30:00Z", "a time zone"),
    ("two-digit years", "claims", "service_date", lambda v: f"{v[5:7]}/{v[8:]}/{v[2:4]}", "two-digit years"),
    ("words", "claims", "service_date", lambda v: iso(v).strftime("%b %d, %Y"), "the month as a word"),
    ("words, the day first", "claims", "service_date", lambda v: iso(v).strftime("%d %B %Y"), "the month as a word"),
    ("words with dashes", "claims", "service_date", lambda v: iso(v).strftime("%d-%b-%Y"), "the month as a word"),
]


@pytest.mark.parametrize("what, name, column, write, said", DATES, ids=[x[0] for x in DATES])
def test_dates_as_programs_write_them_are_read_with_a_note(what, name, column, write, said):
    o, rec, files, same = r3.run(r3.col(name, column, lambda i, v: write(v) if v else v)(GOOD()))
    assert (o.answer, same, rec.alerts) == (c.NOTES, True, []), (o.answer, o.reasons, [i.text for i in o.intake.issues][:2])
    note = r3.top(o, "NOTE-DATE-FORMAT")
    assert (note.file, note.column) == (f"{name}.csv", column) and said in note.text


def test_the_day_of_an_exam_is_the_day_in_the_clients_time_zone():
    # 02:30 in the night, universal time, is still the evening before in New York.
    late = lambda v: (iso(v) + (iso("2026-01-02") - iso("2026-01-01"))).isoformat() + "T02:30:00+00:00"  # noqa: E731
    change = r3.col("exams", "exam_date", lambda i, v: late(v) if v else v)
    o, rec, files, same = r3.run(change(GOOD()), client="017", client_settings={"state": "Florida", "time_zone": "America/New_York"})
    assert (o.answer, same) == (c.NOTES, True)
    o, rec, files, same = r3.run(change(GOOD()), client="017", client_settings={"state": "Florida", "time_zone": "Asia/Tokyo"})
    assert o.answer != c.DONE and same is not True                    # in Tokyo these are other days: they no longer fit the bills


def test_a_time_zone_in_the_file_and_none_in_the_clients_settings_is_a_question():
    change = r3.col("exams", "exam_date", lambda i, v: v + "T23:30:00-04:00" if v else v)
    o, rec, files, _ = r3.run(change(GOOD()), client="017", client_settings={"state": "Florida"})
    assert (o.answer, o.reasons, files) == (c.QUESTION, ["DATE-FORMAT-UNSURE"], {})
    assert "time zone" in r3.top(o, "DATE-FORMAT-UNSURE").text


@pytest.mark.parametrize("value", ["2026-10-14 25:15:00", "2026-13-14T08:15", "10/14/2", "Octember 14, 2026", "14 Oct", "2026-10-14T08:15:00+99:00"])
def test_a_date_with_no_way_to_read_it_still_stops(value):
    o, rec, files, _ = r3.run(r3.col("exams", "exam_date", lambda i, v: value if i == 3 else v)(GOOD()))
    assert (o.answer, o.reasons) == (c.NOT_USABLE, ["DATE-IMPOSSIBLE"])


EMPTY = [("NULL", "coverage", ["skilled_stay_start", "skilled_stay_end"]), ("null", "coverage", ["skilled_stay_start"]), ("N/A", "claims", ["modifiers"]), ("-", "exams", ["side"]),
         ("0000-00-00", "coverage", ["skilled_stay_start", "skilled_stay_end"]), ("#N/A", "orders", ["side"]), ("(null)", "claims", ["exam_number"])]


@pytest.mark.parametrize("word, name, columns", EMPTY, ids=[x[0] for x in EMPTY])
def test_words_for_an_empty_cell_are_read_as_empty_with_a_note(word, name, columns):
    d = GOOD()
    for col in columns:
        d = r3.col(name, col, lambda i, v: v or word)(d)
    o, rec, files, same = r3.run(d)
    assert (o.answer, same, rec.alerts) == (c.NOTES, True, []), (o.answer, o.reasons)
    note = r3.top(o, "NOTE-EMPTY-WORDS")
    assert note.file == f"{name}.csv" and "empty" in note.text and re.search(r"[\d,]+ cells?", note.text)
