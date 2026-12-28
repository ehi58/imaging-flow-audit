# Brief: write two test cases for one billing rule

All data here is made up. You write test cases from the text of one rule. You have not seen the program, and you must not look for it. Open no other file. Run nothing. Search nothing. Answer from this brief and the rule you were given.

## The setting

A company takes portable x-ray, ultrasound and EKG machines to nursing homes. Once a month it exports seven CSV files. A review program reads them and flags records for a person to check. Each flag comes from one rule.

## The seven files and their columns

- orders.csv: order_number, exam_number, order_date, exam_ordered, side, named_practitioner, reason, order_status
- exams.csv: exam_number, order_number, trip_number, patient_number, home, exam_date, exam_done, side, images_taken, status
- trips.csv: trip_number, trip_date, home, equipment
- reports.csv: exam_number, date_signed, reading_group (optional extra column: side)
- coverage.csv: patient_number, payer, start, end, skilled_stay_start, skilled_stay_end
- claims.csv: claim_number, line, exam_number, trip_number, patient_number, service_date, supplier_number, code, modifiers, units, payer, status, allowed_amount (optional extra column: charged_amount, the company's own charge for the line)
- home_invoices.csv: exam_number, home, invoice_date

## What a good month looks like (October 2026)

- About 180 finished exams in 8 homes, "Home A" to "Home H". Numbers look like X-0001 (exam), O-0001 (order), T-001 (trip), C-0001 (claim), "Patient 001".
- A trip is one visit of a machine to one home on one day. One to four patients are seen on a trip. trips.equipment says what was brought: x-ray, ultrasound or EKG.
- Every finished exam has one order, dated on or before the exam day, with the same exam code and side as the exam, and a reason. order_status is new, changed, replaced or cancelled. Exam status is finished or cancelled.
- Every finished exam has one signed report. reading_group is "Sample Radiology Group": an outside group does every reading. The company only scans.
- Every finished exam is billed: on a claim, or on an invoice to the home (home_invoices.csv).
- Lines of a claim:
  - the exam line: code is the exam code. An x-ray or an ultrasound carries modifier TC (scan only), and LT or RT when the exam has a side. An EKG is billed as code 93005 (tracing only) with no modifier.
  - the set-up line, for an x-ray only: code Q0092. It names the exam.
  - the trip fee line, for an x-ray trip only: code R0070 for a trip with one x-ray patient. Code R0075 for a shared trip, with modifier UN (2 patients), UP (3), UQ (4), UR (5) or US (6 or more). It names the trip and the patient. Its exam_number is empty.
  - units is 1. status is paid or denied. payer is Medicare, Medicare Advantage, Medicaid, Commercial or Private pay. Modifiers in one cell are separated by a space.
  - supplier_number is PXR-0001 (the portable x-ray supplier number) on x-ray and EKG lines and IDTF-0001 (the testing facility number) on ultrasound lines.
- Exam codes. X-ray: 71045 chest 1 view, 71046 chest 2 views, 74018 belly, 73560 knee 1 or 2 views, 73562 knee 3 views, 73030 shoulder, 73110 wrist, 73130 hand, 73610 ankle, 73630 foot, 73502 hip, 72100 lower back, 72070 mid back. Ultrasound: 93970 leg veins both legs, 93971 leg veins one leg, 93925 leg arteries both legs, 93926 leg arteries one leg, 93306 heart, 76700 belly, 76770 kidney. EKG: 93005 tracing, 93010 reading, 93000 tracing and reading.
- side is LT, RT, both or empty. A chest or belly exam has no side.
- coverage.csv has one row for each patient: the payer, the first and last day of the coverage, and for some patients a covered skilled stay (first and last day). An exam of a resident on a covered skilled stay is invoiced to the home and is not billed to Medicare.
- Medicare's prices here in October 2026, if you need an amount: R0070 266.22. An R0075 line is 266.22 divided by the patient count. Q0092 24.77. 71045 with TC 16.47. 71046 with TC 22.22. For any other line, copy the amount from a line of the same code in the file.

## What to write

Exactly two cases.

- **Case A breaks the rule.** The program must flag it under this rule.
- **Case B is a look-alike.** It looks like case A, and a careless program would flag it. Under the text of the rule nothing is wrong. The program must stay silent under this rule.

For each case write:

- **Change:** exact steps on the files of a good month. Someone must be able to carry them out without guessing. Say how to pick the record, for example "the first row of exams.csv that ...". Name each column you change and its new value. Say which whole rows are added or deleted, with every column. Keep the files consistent, so that no other rule is broken by accident.
- **Why it is realistic:** one sentence.
- **The right answer:** what must be flagged (which exam or which trip), or "no finding under this rule".

Use simple sentences. At most 250 words for each case.

## Output

Only this, and nothing before or after it:

```
### <rule number>-A: <a short title>
- Change: ...
- Why it is realistic: ...
- The right answer: ...

### <rule number>-B: <a short title>
- Change: ...
- Why it is realistic: ...
- The right answer: ...
```
