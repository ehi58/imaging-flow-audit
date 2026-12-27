# Twelve more sealed cases for the bad-data job (round 2)

Made-up data only. Written on 25 December 2026 by a separate AI agent, after the code of round 2 was
committed. It had not seen the tests, the code or the plan, and it was told to open no file. It got a
short brief: the five answers, the policy in a few lines, the layout of the files with one row of
each, one sample message, and the titles of the first twelve cases so that it would not repeat them.
It was asked for cases the program could get wrong: 8 about the files, 2 about messages, 2 about our side.

The text below is the agent's own, word for word. It was committed before any case was run. The code
it is scored against is the code of commit `0046ab0`. Nothing is tuned to these cases. A miss stays.
The first score (3 found, 7 with one detail off, 2 missed) stays as it was written. This score is kept
apart from it, in `tests/test_bad_data_sealed_round2.py` and in `docs/lab/bad-data.md`.

---

### F7: Signed dates written day first
- Change: In reports.csv, rewrite every date_signed value from YYYY-MM-DD to DD/MM/YYYY. Row 1 changes from `2026-10-02` to `02/10/2026`. A value such as `2026-10-13` becomes `13/10/2026`. Change all 177 rows. Change nothing else.
- Why it is hard: A program that expects the month first fails on days above 12, or it reads `02/10/2026` as February 10 without a word, yet the column as a whole shows clearly which part is the month.
- The right answer: done, with notes
- Whose side: none
- Must be named: reports.csv, the column date_signed, and the count 177, in a note that says the dates were read day first.
- Mail at once: no

### F8: Long dashes inside the order numbers of one file
- Change: In orders.csv, in the order_number column of all 182 rows, replace the hyphen (byte 0x2D) with an en dash (bytes 0xE2 0x80 0x93). Row 1 changes from `O-0001` to `O–0001`. The file stays UTF-8. Leave the order_number column of exams.csv as it is.
- Why it is hard: The long dash sits in a number that two files share, so a program that only cleans text columns finds 182 orders with no exam and asks a question for nothing.
- The right answer: done, with notes
- Whose side: none
- Must be named: orders.csv, the column order_number, and the count 182, in a note that says long dashes were read as normal ones.
- Mail at once: no

### F9: Every service date is one day late
- Change: In claims.csv, in every row that has an exam_number, set service_date one day later. Row 1 changes from `2026-10-01` to `2026-10-02`. A row with `2026-10-31` becomes `2026-11-01`. Leave the trip fee rows (empty exam_number) as they are. Change nothing else.
- Why it is hard: Each row alone looks like a small billing finding, and each date is still a real date before bills_through, so the program may write a report with hundreds of findings where one question is due.
- The right answer: a question first
- Whose side: the file
- Must be named: claims.csv and exams.csv, the columns service_date and exam_date, the count of claim rows that do not fit and the count of claim rows that have an exam number. It is one question, not one finding per row. The mail holds no date and no exam or claim number.
- Mail at once: yes

### F10: A file cut inside its last value, with the right row count
- Change: In home_invoices.csv, remove the last 5 characters of the invoice_date value in row 21, and remove the line end after it. The file now ends with the bytes `2026-` and nothing after them. Row 21 still has three fields. The file still has 21 rows. Leave the cover sheet as it is (rows_home_invoices 21).
- Why it is hard: The row count agrees with the cover sheet and this file has no allowed amount, so only the broken last value and the missing line end show that the file was cut off.
- The right answer: files not usable
- Whose side: the file
- Must be named: home_invoices.csv, row 21, the column invoice_date, and that the file ends in the middle of a row.
- Mail at once: yes

### F11: A birth date in an extra row of the cover sheet
- Change: In about-these-files.csv, add one row at the end, as row 12: `note,Patient 017 date of birth 03/14/1939 per the home`. Change nothing else. All seven data files stay good.
- Why it is hard: The cover sheet is read for known keys only, so a row with an unknown key is easy to skip, and nobody looks for patient details there.
- The right answer: files not usable
- Whose side: the file
- Must be named: about-these-files.csv, the column value, row 12, and the count 1. The answer and the mail do not show the date.
- Mail at once: yes

### F12: A fall date in the reason text
- Change: In orders.csv, row 25, set reason to `Fell on 2026-09-28. Hip pain. Too weak to leave the home.` Change nothing else.
- Why it is hard: A date in a free-text column looks like a birth date to a simple check, but a date three days before the period starts is the day of an event, not the birth date of a patient in a nursing home.
- The right answer: done
- Whose side: none
- Must be named: nothing
- Mail at once: no

### F13: A number shaped like a Medicare number in the patient column
- Change: In coverage.csv, row 12, set patient_number to `3KT4WN5YR62`. Change nothing else.
- Why it is hard: patient_number is a column of the layout and not free text, so the program may only see one patient that fits no other file and report a small mismatch, while the value has the shape of a Medicare number.
- The right answer: files not usable
- Whose side: the file
- Must be named: coverage.csv, the column patient_number, and the count 1. The answer and the mail do not show the value.
- Mail at once: yes

### F14: One unknown word in the side column
- Change: In exams.csv, row 60, set side to `BIL`, whatever the row held before. Change nothing else.
- Why it is hard: The program may treat the cell as a normal side that does not agree with the order and list one finding, or read it as empty, but `BIL` is a word it does not know and it must not guess what it means.
- The right answer: a question first
- Whose side: the file
- Must be named: exams.csv, the column side, row 60, and the count 1. The mail does not show the word.
- Mail at once: yes

### M4: A good order with another field separator
- Change: Take the sample message. Replace every `|` (byte 0x7C) with `#` (byte 0x23) in all segments, so the first line starts with `MSH#^~\&#RIS#HARBORLINE#`. Set the control number to `ORD0000777`. Send it in normal framing (0x0B, message, 0x1C 0x0D) to a listener that holds no message with this control number.
- Why it is hard: HL7 lets the sender name its field separator in the fourth byte of the MSH line, so this is a correct message, but a listener that splits on `|` finds no fields and refuses it or marks it "can't be used".
- The right answer: done; reply AA; the message is kept, and it is not marked "can't be used", because the patient line, the order line and the time can all be read.
- Whose side: none
- Must be named: nothing
- Mail at once: no

### M5: The same message sent again after our database was down
- Change: Stop our own database. Send the sample message with the control number `ORD0000778`. The listener answers AE. Start the database again. Send exactly the same bytes a second time. The case is about the second send.
- Why it is hard: A listener that remembers the control number before the write has worked sees the second send as a second message with the same control number, and marks it or drops it, though the first one was never kept.
- The right answer: done; reply AA; the message is kept exactly once, and it is not marked as a second message with the same control number.
- Whose side: none
- Must be named: nothing
- Mail at once: no (the mail for "our side failed" went out at the first send, and no new mail goes out at the second send)

### O4: The disk is full when the report is written
- Change: Make a virtual disk of 64 MB. Put the last report on it and set the report folder to this disk. Fill the disk with one filler file until 0 bytes are free. Then run the review on the good sample month.
- Why it is hard: The files are good and all checks pass, so the failure comes at the very last step, where a program can leave a half-written report, an empty file, or stop with no word at all.
- The right answer: our side failed
- Whose side: our side
- Must be named: the report folder, and that the disk is full. The last report is the same as before, byte for byte. No new file, no temp file and no half file from this run stays in the report folder.
- Mail at once: yes

### O5: Our own price list is cut off
- Change: Take our own price list file. Keep about the first half of its bytes. Then remove more bytes from the end until the file ends in the middle of a row, with no line end. Leave the client's files and all other settings as they are. Run the review on the good sample month.
- Why it is hard: The program checks the client's files for a cut, but it trusts its own files, so it may load half the prices and write a report that looks complete with many amounts missing or wrong.
- The right answer: our side failed
- Whose side: our side
- Must be named: the price list file, and that it ends in the middle of a row. The answer does not blame the client's files. The last report stays as it was.
- Mail at once: yes
