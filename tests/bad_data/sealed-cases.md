# Twelve sealed cases for the bad-data job

Made-up data only. Written on 25 December 2026 by a separate AI agent. It had not seen the tests, the
code or the plan. It got a short brief: the five answers, the policy in a few lines, the layout of the
files and one sample message. It was asked for cases the program could get wrong.

The text below is the agent's own, word for word. It was committed before any case was run. The code
it is scored against is the code of commit `38a9f75`. Nothing is tuned to these cases. A miss stays.
The score is in `tests/test_bad_data_sealed.py` and in `docs/lab/bad-data.md`.

---

### F1: A line break inside a quoted field
- Change: In orders.csv, in row 5, replace the reason field with this quoted field: `"pain after fall,<CR><LF>left wrist"`. The double quotes are part of the file. `<CR><LF>` stands for the two bytes 0x0D 0x0A. The comma and the line break are inside the quotes. Change nothing else.
- Why it is hard: A program that counts lines sees 183 rows and a row with too few fields, but a proper CSV reader sees 182 good rows.
- The right answer: done
- Whose side: none
- Must be named: nothing
- Mail at once: no

### F2: A status word that is almost a known word
- Change: In orders.csv, in every row where order_status is `cancelled`, write `canceled` (one letter l). Change nothing else.
- Why it is hard: A program with loose matching will treat the word as `cancelled`, and that is a guess.
- The right answer: a question first
- Whose side: the file
- Must be named: the file orders.csv, the column order_status, the word `canceled`, and the count of rows that hold it
- Mail at once: no

### F3: Birth dates in an extra column with a harmless name
- Change: In exams.csv, add one column at the end with the heading `comment`. Leave it empty in every row except rows 12, 13 and 14. In those rows write `born 1942-03-05`, `born 1938-11-20` and `DOB 07/14/1951`.
- Why it is hard: The spec says an extra, unknown column is only a note, so the program may never look inside it.
- The right answer: files not usable
- Whose side: the file
- Must be named: the file exams.csv, the column `comment`, and the count 3. No value may be shown.
- Mail at once: yes

### F4: Empty rows of commas at the end of a file
- Change: At the end of trips.csv, after row 85, add 3 lines. Each line holds exactly three commas (`,,,`) and nothing else.
- Why it is hard: A program that counts lines sees 88 rows against 85 on the cover sheet and stops, but no trip was added or lost.
- The right answer: done, with notes
- Whose side: the file
- Must be named: the file trips.csv and the count of 3 empty rows taken out
- Mail at once: no

### F5: Leading zeros lost in one file only
- Change: In coverage.csv, in every row, remove the leading zeros from the number part of patient_number. `Patient 003` becomes `Patient 3`. `Patient 054` becomes `Patient 54`. `Patient 104` stays as it is. Change no other file.
- Why it is hard: Every file passes by itself, and the fault shows only when exams and claims find no coverage for most patients.
- The right answer: a question first
- Whose side: not known yet
- Must be named: the file coverage.csv, the column patient_number, and the count of patients in exams.csv that have no coverage row
- Mail at once: no

### F6: Two columns with the same heading
- Change: In claims.csv, change the heading `payer` to `status`. The heading row then holds `status` twice, in positions 11 and 12. Change no data row.
- Why it is hard: A reader that builds one entry per heading keeps only one of the two columns and drops the other without a word.
- The right answer: a question first
- Whose side: the file
- Must be named: the file claims.csv, the heading `status` found twice, and the missing column payer
- Mail at once: no

### M1: One Latin-1 byte in a name
- Change: Send the order message above with normal framing (0x0B, message, 0x1C 0x0D). In PID-5, replace `ASHFORD^AVERY` with `MU<0xD1>OZ^AVERY`. `<0xD1>` is one single byte, the letter Ñ in ISO 8859-1. MSH-18 stays empty. Change nothing else.
- Why it is hard: A strict UTF-8 decode fails on this byte, and the program may crash or drop a message that has every needed line.
- The right answer: done; reply AA; kept
- Whose side: none
- Must be named: nothing
- Mail at once: no

### M2: The end mark split across two sends, with the next message glued on
- Change: Build message 1 as the order message above. Build message 2 as the same message with MSH-10 set to `ORD0000002`. On one connection, send 0x0B, then message 1, then 0x1C. Wait 2 seconds. Then send, in one write, 0x0D, 0x0B, message 2, 0x1C, 0x0D.
- Why it is hard: A program that treats each network read as one message reports message 1 as cut off and then loses the start of message 2.
- The right answer: done; reply AA for each of the two messages; both kept
- Whose side: none
- Must be named: nothing
- Mail at once: no

### M3: An empty frame, then a good message
- Change: On one connection, send exactly the three bytes 0x0B 0x1C 0x0D. Then at once send 0x0B, the order message above, 0x1C 0x0D.
- Why it is hard: An empty frame has no MSH line to read, so the program may crash on it or answer nothing, and the good message behind it is then lost.
- The right answer: done, with notes; reply AR for the empty frame, not kept, counted as refused; reply AA for the order message, kept
- Whose side: the client's system
- Must be named: the reason "not an HL7 message" and the refused count going up by 1
- Mail at once: no

### O1: A client file is locked by another program on our PC
- Change: Before the run starts, a test process opens claims.csv in the client folder with exclusive access (no sharing for read, write or delete). It holds the file open until the run ends. The fault shows in the step "check the files".
- Why it is hard: The error comes up while a client file is read, so the program is tempted to say "files not usable" and blame the file, though the file is good.
- The right answer: our side failed
- Whose side: our side
- Must be named: the step "check the files" and the file claims.csv as the file that could not be opened
- Mail at once: yes

### O2: The review program is killed in the middle
- Change: Start a run on the good folder. Watch the working folder. When the workbook (.xlsx) exists and the summary PDF does not, end the review process with `taskkill /F /PID <its process number>`. This happens in the step "make the summary".
- Why it is hard: A killed process can't write its own answer or send its own mail, so something else must notice that the run never ended.
- The right answer: our side failed
- Whose side: our side
- Must be named: the step "make the summary". The previous report must be byte for byte the same as before. No half-made report may be in its place.
- Mail at once: yes

### O3: The last report's workbook is open when the new report is put in place
- Change: Before the run starts, a test process opens the .xlsx file of the last report in place and holds it open with no sharing for delete, as Excel does. It holds it until the run ends. The fault shows in the step "put the report in place".
- Why it is hard: On Windows a folder with an open file can't be moved or replaced, so the swap can fail halfway and leave a mix of old and new files.
- The right answer: our side failed
- Whose side: our side
- Must be named: the step "put the report in place" and the locked workbook file. The previous report must be whole and unchanged, with the old workbook and the old PDF both still there.
- Mail at once: yes
