# Round 4: the cases of parts 3 and 3b

Made-up data only. These cases were written on 27 December 2026, before the code that answers them.
Each case is a change to a good made-up month. `tests/bad_data/round4/build.py` builds each one as its text says.
The right answer stands here first. The score goes into `docs/lab/bad-data.md` after one run of each case.

Words: "the anchor" is the first row of claims.csv with payer Medicare, status paid, modifiers TC and an exam number.
"The good month" is the month before the change. "The same report" means the same findings and the same three totals.

## Part 3: what the biller asked for

### (a) A paid line and the line that takes it back

| Case | The change | The right answer |
|---|---|---|
| A1 | After the anchor add a copy of it with the amount below zero. Then add a new bill for the same exam: a copy of the anchor with claim number C-9001, line 1. This is the biller's case B1 | Done, with notes. The paid line and its take-back are both left out. The exam counts one payment. The same report. The note names claims.csv, the column allowed_amount and the count: 1 take-back, 2 lines left out |
| A2 | After the anchor add a copy of it with the amount below zero. No new bill | Done, with notes. The two lines are left out. The exam is now a finished exam with no bill, and the report lists it as never billed. That is true: the payment went back and nothing was billed again |
| A3 | The take-back has another claim number (C-9003, line 1). All else is a copy of the anchor, with the amount below zero | Done, with notes. The two lines cancel each other out: a take-back often comes on its own claim number |
| A4 | Add one line with an amount below zero that fits no paid line: the anchor's copy with the amount -1.23 | A question first, as today. It names the row. No report |
| A5 | Add two take-backs of the anchor. There is one paid line | A question first. One take-back has its partner. The other has none, and the question names its row |
| A6 | A look-alike: the take-back is for another code than the paid line (the anchor's copy, the code changed to another code, the amount below zero) | A question first. A line cancels only the same exam, day, code, payer and amount |

A partner is a paid line with the same patient, service day, exam number, trip number, code, modifiers, units and payer,
and the same amount above zero. Each take-back takes one partner. A line with the same claim number and line comes first.

### (b) Late bills for the month before

| Case | The change | The right answer |
|---|---|---|
| L1 | Add three lines to claims.csv with service day 28 September 2026, for exam X-8990 and trip T-890. Neither is in any file. This is the biller's case B9 | Done, with notes. The same report. The three lines are left out. The note names claims.csv, the column service_date and the count 3 |
| L2 | Set the service day of the anchor to 28 September 2026. Its exam is in exams.csv, with a day in October | A question first, as today. The exam is in our files, so this is not a late bill of an older month |
| L3 | Add 45 late lines of September for exams and trips that are in no file. That is more than one line in ten | A question first. So many late lines may be another month's file, or a wrong period on the cover sheet |
| L4 | Add one line with service day 3 November 2026 for an exam that is in no file | A question first, as today. A day after the period is not a late bill |
| L5 | Add one trip fee line with service day 28 September 2026 and no exam number. Its trip number is a trip of October in trips.csv | A question first, as today. The trip is in our files |

### (c) Medicare and Medicaid for one patient on one day

| Case | The change | The right answer |
|---|---|---|
| P1 | The anchor's patient gets a second coverage row: Medicaid, 1 January to 31 December 2026. Medicaid is billed for the same exam: a copy of the anchor with claim number C-9004, payer Medicaid and one fifth of the amount. This is the biller's case B4 | Done, with notes. Medicare counts first. The same report: the exam is not billed twice, the Medicaid line is not checked against Medicare's price, and no payer is called wrong. The note names coverage.csv and the count: 1 patient |
| P2 | As P1, and the Medicaid row starts on another day than the Medicare row (1 March 2026) | Done, with notes. The same answer as P1: the start day changes nothing |
| P3 | The anchor's patient gets a second coverage row: Commercial, same days as the Medicare row | A question first, as today. We don't know which plan pays first |
| P4 | The anchor's patient has Medicare Advantage and Medicaid at the same time (the Medicare row is changed to Medicare Advantage, and the claim lines too) | A question first. The rule we were given is for traditional Medicare with Medicaid |
| P5 | A look-alike: the patient leaves Medicare on 31 October and has Medicaid from 1 November. The rows don't overlap | Done. No note: there is one payer on each day |

### (d) A skilled stay with no last day

| Case | The change | The right answer |
|---|---|---|
| S1 | The anchor's patient gets a skilled stay that starts on 20 September 2026. The last day is empty. This is the biller's case B11 | Done, with notes. The stay goes on until the last day of the period. Every exam of this patient in October that was billed to Medicare with TC is listed as billed during a skilled stay. The note names coverage.csv, the column skilled_stay_end and the count 1 |
| S2 | As S1, and the stay starts on 5 November 2026, after the period | Done, with notes. The note is there. No exam of October falls in the stay, so the same report |
| S3 | A look-alike: a last day with no first day (skilled_stay_end 15 October 2026, the start empty) | A question first. We can't tell when the stay began, and we don't guess |
| S4 | A look-alike: both stay columns empty | Done. No stay, no note |
| S5 | Added after the first run, because the one-column tests of round 2 found it: the column skilled_stay_end is empty in every row, so every stay has no last day | A question first. More than one stay in ten with no last day looks like a lost column. The answer go-on reads them all as stays that go on |

## Part 3b: what was ordered against what was done

We read records, never pictures. A finding here says that two records don't agree. It never says that the wrong side was x-rayed.

### The new check E27: the exam done isn't the one ordered

"A sided exam" is a finished exam with LT or RT in its exam record, one order, and a bill that names the same side.

| Case | The change | The right answer |
|---|---|---|
| O1 | The order of a sided exam names the other side. The exam record and the bill agree with each other | One finding of E27 for the exam. It is for a person to check. It has no amount and is in no total. Its next step: look at the side marker on the image, then correct the record that is wrong. Nobody changes an old date |
| O2 | The order of an exam names another body part (a wrist where a hand was done). The exam record and the bill agree | One finding of E27 for the exam |
| O3 | Silent: the order says "both". There is one exam for each side, each with its own bill | No finding |
| O4 | Silent: the order was changed before the exam. An old row, with status replaced and the other side, is dated before the row in force. The row in force names the side that was done | No finding |
| O5 | Silent: the order names the same body part with another number of views (chest, one view ordered, two views done) | No finding of E27 |
| O6 | Silent: a chest exam. Order, exam and bill have no side | No finding |
| O7 | Silent: the exam has no order at all (E04 names it) | No finding of E27. E04 names the exam |
| O8 | Silent: the only order that fits is dated after the exam, and the order in force on the exam day names the other side (E25 names it) | No finding of E27. E25 names the exam |
| O9 | The order for a hand or a hip has an empty side. The exam record has a side | No finding. A note with the count of such orders |
| O10 | The order was changed after the exam to the other side. The order in force on the exam day fits the exam | No finding: the check reads the order in force on the exam day |

### The side in the report (the optional column `side` in reports.csv): check E28

| Case | The change | The right answer |
|---|---|---|
| R1 | reports.csv has the column `side`. It is filled from the exam record. One report names the other side | One finding of E28 for the exam: the report and the exam record don't agree. For a person to check. No amount |
| R2 | reports.csv has the column, and every side fits | Done. No finding |
| R3 | reports.csv has no column `side` | A good file. "What we couldn't check" says so |
| R4 | Silent: the report of a chest exam has an empty side | No finding |
| R5 | The exam record names the other side. Order, bill and report agree with each other | E02 (the bill), E27 (the order) and E28 (the report) each say that their record doesn't agree with the exam record. That is three findings about one exam record, and each names two records |

### An exam billed twice, with the same second mistake on both bills

The month must get its report. Each check gives one finding for the exam and lists both bill lines.

| Case | The second mistake on both bills | The right answer |
|---|---|---|
| T1 | Both bills name the other side | A report. One finding of E02 for the exam, with both lines. E23a still names the exam as billed twice |
| T2 | Both bills carry the other supplier number | A report. One finding of E22 for the exam, with both lines |
| T3 | Both bills carry another exam code | A report. One finding for the exam by the check that reads the code (E26 or E11), with both lines |
| T4 | Both bills have no TC | A report. One finding of E21 for the exam, with both lines |
| T5 | The exam is cancelled | A report. One finding of E24 for the exam, with both lines |
| T6 | Mixed-up columns: two checks give a finding with the same key for another reason than a copied bill | Files not usable, FINDING-TWICE, as today |

Claude's two scripts are the outside test of this part: `side_test.py` and `twice_test.py`. They are not in this repo.
