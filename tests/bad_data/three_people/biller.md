### B1: A take-back and a new bill for the same exam
- Change: In claims.csv find the first row with payer Medicare, status paid, modifiers TC and an exam_number. Call it the anchor. Add two rows right after it. The first new row is a copy of the anchor, but allowed_amount is the anchor's amount with a minus sign. The second new row is a copy of the anchor, but claim_number is C-9001 and line is 1. On the cover sheet set the claims row count to 361. Leave total_allowed_amount as it is, because the two new amounts add up to zero.
- Why it is hard: When Medicare takes money back and we send a corrected bill, the export shows the old line, a minus line and the new line, and it looks like the exam was billed two or three times.
- The right answer: done, with notes. The report must not show this exam as billed twice. It must count one payment for the exam. The note says that one line has an amount below zero and was read as a take-back.
- Whose side: the file
- Must be named: claims.csv, the column allowed_amount, the count of rows with an amount below zero (1)
- Mail at once: no

### B2: A denied bill that was sent again and paid
- Change: In claims.csv find the first row with payer Medicare, status paid, modifiers TC and an exam_number. Add one row right before it. The new row is a copy of that row, but claim_number is C-9002, line is 1, status is denied and allowed_amount is 0.00. On the cover sheet set the claims row count to 360. Leave total_allowed_amount as it is.
- Why it is hard: A first bill is often denied for a small reason, and the second bill for the same exam is the one that is paid.
- The right answer: done. The report must not show this exam as billed twice. It must not show it as never billed. It must count the paid line once.
- Whose side: none
- Must be named: nothing
- Mail at once: no

### B3: A second supplier number that we were never told about
- Change: In trips.csv count the rows for each home. Take the home with the fewest rows. On a tie take the home whose name comes first. In claims.csv, on every row whose trip_number is a trip to that home and whose supplier_number is PXR-0001, set supplier_number to PXR-0002. Change nothing else.
- Why it is hard: A portable x-ray company gets a new supplier number when it opens a second base, and all the bills of the homes served from that base carry the new number from one day to the next.
- The right answer: a question first. The program must not show all these lines as "wrong supplier number". It must ask if PXR-0002 is a real supplier number of the client and what it is for.
- Whose side: not known yet
- Must be named: claims.csv, the column supplier_number, the count of rows that carry a supplier number we do not know
- Mail at once: yes

### B4: A second payer pays the rest
- Change: In claims.csv find the first row with payer Medicare, status paid, modifiers TC and an exam_number, whose patient has exactly one row in coverage.csv. Call it the anchor. Add one row to coverage.csv: the anchor's patient_number, payer Medicaid, start 2026-01-01, end 2026-12-31, both skilled stay columns empty. Add one row to claims.csv right after the anchor. It is a copy of the anchor, but claim_number is C-9004, line is 1, payer is Medicaid, and allowed_amount is the anchor's amount times 0.20, rounded to cents. On the cover sheet set the coverage row count to 105 and the claims row count to 360. Add the new amount to total_allowed_amount.
- Why it is hard: Many nursing home patients have Medicare and Medicaid, and after Medicare pays we bill the same exam, the same day and the same code to Medicaid for the share that is left.
- The right answer: done. The report must not show this exam as billed twice. It must not check the Medicaid line against Medicare's public price. It must not show a wrong payer for this patient.
- Whose side: none
- Must be named: nothing
- Mail at once: no

### B5: The billing system adds a column for what the patient owes
- Change: In claims.csv add a 14th column at the end. Its name is patient_owes. On each row with status paid its value is allowed_amount times 0.20, rounded to cents. On each row with status denied its value is 0.00. Change nothing else. The cover sheet stays as it is.
- Why it is hard: After a system update the claims export often gains a column for the deductible and the patient's share, and the amounts in it look like a second price.
- The right answer: done, with notes. The report must be the same as for the good month. The note says that one column was not expected and was not used.
- Whose side: the file
- Must be named: claims.csv, the column patient_owes
- Mail at once: no

### B6: A patient moves to another home in the middle of the month
- Change: In exams.csv find the first trip, by trip_number, that meets all of this: the trip has exactly one exam; that exam has status finished; that exam is not in home_invoices.csv; the patient of that exam has another finished exam on an earlier exam_date. From trips.csv take the home name that comes first by name and is not the home of this trip. Write that home name in the home column of this trip's row in trips.csv. Write the same home name in the home column of this exam's row in exams.csv. Change nothing else.
- Why it is hard: Patients move from one home to another all the time, so the same patient has exams in two homes in one month and nothing is wrong.
- The right answer: done. The report must show no finding for this patient's exams or for this trip. The trip fee for one patient stays right.
- Whose side: none
- Must be named: nothing
- Mail at once: no

### B7: The same exam is done again on the same day
- Change: In exams.csv find the first row with exam_done 71045 and status finished that is the only exam on its trip and has a paid Medicare line with code 71045 in claims.csv. Call it the anchor exam. Add these rows. In trips.csv: a copy of the anchor's trip row with trip_number T-9007. In orders.csv: a copy of the anchor's order row with order_number O-9007, exam_number X-9007, order_date equal to the anchor's exam_date, and reason "Check the tube after it was moved. Too weak to leave the home." In exams.csv: a copy of the anchor exam row with exam_number X-9007, order_number O-9007 and trip_number T-9007. In reports.csv: a copy of the anchor's report row with exam_number X-9007. In claims.csv: a copy of each line of the anchor's claim (the exam line, the Q0092 line and the trip fee line) with claim_number C-9007 and trip_number T-9007. On the copied lines that carry the anchor's exam number, write X-9007. On the copied 71045 line the modifiers are TC and 76. Join them the way the file joins two modifiers. If no row in the file has two modifiers, join them with one space. On the cover sheet raise the row counts of orders, exams, trips and reports by 1 each. Raise the claims row count by the number of copied lines. Add the copied amounts to total_allowed_amount.
- Why it is hard: A chest x-ray is often done again later the same day, for example after a tube was moved, and the second bill is right when it has modifier 76 and its own order and report.
- The right answer: done. The report must not show the two chest exams as the same exam billed twice. It must not call modifier 76 unknown. It must not show the second trip fee or the second set-up fee as a finding.
- Whose side: none
- Must be named: nothing
- Mail at once: no

### B8: A trip that was made for nothing
- Change: Add one row to trips.csv: `T-9008,2026-10-15,Home A,x-ray`. Add one row to orders.csv: `O-9008,X-9008,2026-10-14,71046,,yes,Cough and fever. Too weak to leave the home.,new`. Add one row to exams.csv: `X-9008,O-9008,T-9008,Patient 003,Home A,2026-10-15,71046,,0,cancelled`. If the file writes the side of a chest exam in another way than an empty cell, write it that way in both new rows. Add no report, no claim line and no home invoice. On the cover sheet set the row counts to 183 for orders, 184 for exams and 86 for trips.
- Why it is hard: The tech drives to the home, the patient was sent to the hospital an hour before, and we may bill nothing at all for that trip.
- The right answer: done. The report must not show the exam as never billed. It must not show a missing trip fee for this trip. It must not show a missing report.
- Whose side: none
- Must be named: nothing
- Mail at once: no

### B9: Late bills for September sit in the October file
- Change: Add three rows at the end of claims.csv. All three have claim_number C-9009, trip_number T-890, patient_number Patient 003, service_date 2026-09-28, supplier_number PXR-0001, units 1, payer Medicare and status paid. Line 1 has exam_number X-8990, code 71045, modifiers TC and allowed_amount 16.47. Line 2 has exam_number X-8990 and code Q0092. Its modifiers and allowed_amount are copied from the first paid Medicare Q0092 row in the file. If Q0092 rows in the file have an empty exam_number, leave it empty here too. Line 3 has an empty exam_number. Its code, modifiers and allowed_amount are copied from the first paid Medicare R0070 row in the file. Exam X-8990 and trip T-890 are in no other file. On the cover sheet set the claims row count to 362. Add the three amounts to total_allowed_amount.
- Why it is hard: Bills that were held last month go out this month, so each month's claims export holds some lines for exams of the month before.
- The right answer: done, with notes. The report for October must be the same as for the good month. The three lines must not be shown as bills with no order, no exam or no report. The note says that three lines have a service date before the period and were left out.
- Whose side: the file
- Must be named: claims.csv, the column service_date, the count of rows left out (3)
- Mail at once: no

### B10: The claims were pulled before the month was billed
- Change: In about-these-files.csv set bills_through to 2026-10-20. In claims.csv delete every row with a service_date after 2026-10-20. On the cover sheet set the claims row count and total_allowed_amount to what is left in the file. Change nothing in the other files.
- Why it is hard: When the client pulls the claims too early, every exam of the last days looks like an exam that was never billed, and in truth it is only not billed yet.
- The right answer: a question first. The program must not report the exams after 2026-10-20 as never billed. It must ask for a claims file that runs past the end of the month, or ask if the early date is meant.
- Whose side: the file
- Must be named: about-these-files.csv, the fields bills_through and period_end, exams.csv, the count of finished exams with an exam_date after bills_through
- Mail at once: yes

### B11: A skilled stay that has a start and no end
- Change: In claims.csv find the first row with payer Medicare, status paid, modifiers TC and an exam_number, whose patient has exactly one row in coverage.csv and both skilled stay columns empty there. In that patient's row in coverage.csv set skilled_stay_start to 2026-09-20. Leave skilled_stay_end empty. Change nothing else.
- Why it is hard: A patient who is still in a skilled stay has no end date yet, so the census shows a start and an empty end, and an empty end is easy to read as "no stay".
- The right answer: done. The report must show every October exam of this patient that was billed to Medicare with TC as billed during a skilled stay. It must say that the stay has no end date in the file.
- Whose side: none
- Must be named: nothing
- Mail at once: no

### B12: A shared trip where the other patient is billed to the home
- Change: In exams.csv find the first trip, by trip_number, with exactly two finished exams for two different patients, where one exam is in home_invoices.csv and the other exam has a paid Medicare line in claims.csv. If there is no such trip, take the first trip with exactly two finished exams for two different patients, where one patient's exam is billed to Medicare and the other patient's exam is billed to a payer that is not Medicare. In claims.csv find the trip fee row of the Medicare patient for this trip. Set its code to R0070 and empty its modifiers. Leave the amount as it is. If the row already has code R0070, change nothing.
- Why it is hard: Medicare counts every patient seen on the trip, whoever pays for that patient, so a trip for one Medicare patient and one patient billed to the home is still a shared trip.
- The right answer: done. The report must show this trip fee as billed for one patient when two patients shared the trip.
- Whose side: none
- Must be named: nothing
- Mail at once: no

### B13: A wrist exam with four pictures
- Change: In exams.csv row 1 (exam X-0001, exam_done 73110) change images_taken from 3 to 4. Change nothing else.
- Why it is hard: The wrist code 73110 means three views or more, so four pictures are right, and a tech also takes one more picture when the first one is cut off.
- The right answer: done. The report must not show a wrong number of views for this exam. It must show no other finding for it.
- Whose side: none
- Must be named: nothing
- Mail at once: no

### B14: The patient leaves traditional Medicare on the first of next month
- Change: In claims.csv find the first row with payer Medicare, status paid, modifiers TC and an exam_number, whose patient has exactly one row in coverage.csv with payer Medicare. In that coverage row set end to 2026-10-31. Add one row to coverage.csv for the same patient: payer Medicare Advantage, start 2026-11-01, end 2026-12-31, both skilled stay columns empty. On the cover sheet set the coverage row count to 105. Change nothing else.
- Why it is hard: Nursing home patients may change their plan in any month, so a patient often has two coverage rows, and the right payer is the one that covers the day of the exam.
- The right answer: done. The report must treat this patient's October lines as traditional Medicare and check them against the public price as before. It must not show a wrong payer. It must not drop the lines from the price check.
- Whose side: none
- Must be named: nothing
- Mail at once: no

### B15: The claims carry the billing system's account numbers
- Change: In claims.csv, in every row, replace the text "Patient " in patient_number with "ACCT-". So "Patient 054" becomes "ACCT-054". Change nothing else. The other files keep "Patient 054".
- Why it is hard: The billing system and the dispatch system each have their own number for a patient, and an export from the billing side often carries the wrong one.
- The right answer: files not usable. No patient in the claims can be matched to coverage.csv or to exams.csv, so the payer and the skilled stay can't be checked for any line. The program must not make a report from the exam numbers alone.
- Whose side: the file
- Must be named: claims.csv, the column patient_number, coverage.csv, the count of claims rows whose patient is in no other file (359 of 359)
- Mail at once: yes
