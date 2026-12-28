# Export layout for the billing review

The billing review reads one month of a company's records as seven plain CSV
files. This page is the layout. The made-up sample month under
`reports/sample-billing-review/month/` follows it. The blank copies under
`reports/sample-billing-review/blank-exports/` hold the headers only.

Rules for every file:

- UTF-8 text, one header row, commas between fields.
- Dates are written as year-month-day, such as `2026-10-14`.
- No patient names and no birth dates. A patient is a number.
- An empty field means "not on file".
- In part 1 of the review, every file names an exam by the same exam number.
  Matching files that do not share a number is part 2. It is not built yet.

The reader is `src/review/reader_csv.py`. It is the only code that knows this
layout. A company with another layout gets another reader. The checks do not
change.

## orders.csv

One row for each order. A changed order has two rows.

| Column | What it holds |
|---|---|
| `order_number` | The order's own number. |
| `exam_number` | The exam this order is for. |
| `order_date` | The day the order was written. |
| `exam_ordered` | The code of the exam that was ordered. |
| `side` | `LT` for left, `RT` for right, `both`, or empty. |
| `named_practitioner` | `yes` if the order names the practitioner who ordered it. Otherwise `no`. |
| `reason` | The reason for the exam, in the practitioner's words. For an x-ray it says why a portable exam was needed. |
| `order_status` | `new`, `changed` (this row holds the change), `replaced` (a later row changed it) or `cancelled`. |

## exams.csv

One row for each exam, finished or cancelled.

| Column | What it holds |
|---|---|
| `exam_number` | The exam's own number. Every other file uses it. |
| `order_number` | The order the exam was done from. |
| `trip_number` | The trip the exam was done on. |
| `patient_number` | The patient, as a number. |
| `home` | The nursing home. |
| `exam_date` | The day of the exam. |
| `exam_done` | The code of the exam that was done. |
| `side` | The side examined, or the legs scanned: `LT`, `RT`, `both`, or empty. |
| `images_taken` | How many images are on file. Empty for an EKG tracing. |
| `status` | `finished` or `cancelled`. |

### What goes into the column `side`, for each kind of exam

The same holds for `side` in orders.csv and in reports.csv. We read the
word in the column. We never open an image.

| Kind of exam | What goes into `side` |
|---|---|
| An x-ray of a knee, shoulder, wrist, hand, ankle, foot or hip | `LT` or `RT`: the side that was x-rayed. `both` when one exam covered both sides |
| An x-ray of the chest, the belly or the back | Empty. These exams have no side |
| A leg ultrasound of one leg (codes 93971 and 93926) | `LT` or `RT`: the leg that was scanned |
| A leg ultrasound of both legs (codes 93970 and 93925) | `both`, or empty. The code itself says both legs |
| A heart, belly or kidney ultrasound | Empty. These exams have no side |
| An EKG | Empty. An EKG has no side |
| An exam whose code is not in our table | The side as your system has it. We compare it as it is |

Which codes have a side stands in one table,
`data/billing-review/exam-codes.csv`. A side that is typed for an exam with
no side is left out, and the review says how many rows had one. A bill for
one hand, hip or leg that names no side is counted in a note. It is not a
finding.

## trips.csv

One row for each trip to a home.

| Column | What it holds |
|---|---|
| `trip_number` | The trip's own number. |
| `trip_date` | The day of the trip. |
| `home` | The nursing home. |
| `equipment` | What was brought: `x-ray`, `ultrasound`, `EKG`. More than one is split with a semicolon. |

## reports.csv

One row for each signed report.

| Column | What it holds |
|---|---|
| `exam_number` | The exam that was read. |
| `date_signed` | The day the report was signed. |
| `reading_group` | The group that read the exam. |
| `side` (optional) | The side the report names: `LT`, `RT`, `both`, or empty. |

The column `side` may be left out. A file without it is a good file. With it,
the review compares the side in the report with the side in the exam record
(check E28). Without it, the tab "What we checked" says that this was not
checked. The review reads this word only. It never opens an image.

## coverage.csv

One row for each period of a patient's coverage.

| Column | What it holds |
|---|---|
| `patient_number` | The patient, as a number. |
| `payer` | `Medicare` (traditional Medicare), `Medicare Advantage`, `Medicaid` or `Commercial`. |
| `start`, `end` | The first and the last day of the coverage. |
| `skilled_stay_start`, `skilled_stay_end` | The first and the last day of a skilled stay that Medicare Part A covers. Empty if there is none. A stay that is still going on has a start and no end. |

A patient with Medicare and Medicaid at the same time has two rows. Medicare
counts first. The review says so in a note.

## claims.csv

One row for each line of a bill to a payer.

| Column | What it holds |
|---|---|
| `claim_number` | The claim. |
| `line` | The line on the claim, from 1. |
| `exam_number` | The exam the line is for. Empty on a trip fee line. |
| `trip_number` | The trip the line belongs to. |
| `patient_number` | The patient, as a number. |
| `service_date` | The day of the exam. |
| `supplier_number` | The supplier number the line was billed under. |
| `code` | The code billed: an exam code, `Q0092` (set-up fee), `R0070` (trip fee, one patient) or `R0075` (trip fee, shared trip). |
| `modifiers` | Modifiers, split with a space: `TC` (scan only), `26` (reading only), `LT`, `RT`, and the patient count on a shared trip (`UN` 2, `UP` 3, `UQ` 4, `UR` 5, `US` 6 or more). |
| `units` | How many times the service on the line was done. Empty means 1. A set-up line with 2 units covers two x-ray exams of the same patient on the same day. |
| `payer` | The payer the line was sent to. |
| `status` | `paid` or `denied`. |
| `allowed_amount` | The amount the payer allowed. `0.00` on a denied line. A take-back of a paid line is a second row with the same amount and a minus sign. |
| `charged_amount` (optional) | The company's own charge for the line, before the payer's price. |

The column `charged_amount` may be left out. A file without it is a good file.
With it, the review lists each code that the company charged below Medicare's
price, on the tab "Your price list". Medicare pays the lower of the two.
Without it, the tab "What we checked" says that this was not checked.

## home_invoices.csv

One row for each exam that was invoiced to a nursing home.

| Column | What it holds |
|---|---|
| `exam_number` | The exam that was invoiced. |
| `home` | The nursing home. |
| `invoice_date` | The day of the invoice. |

## homes.csv (where each home is)

One small file in the company's own folder. It is not one of the seven
exports. Medicare's price depends on the place where the exam was done.

| Column | What it holds |
|---|---|
| `home` | The nursing home, written as in the exports. |
| `state` | The state. Empty means the company's own state. |
| `county` | The county. It finds Medicare's price area. |

A home with no line, a line with no county, or a county that we can't place is
a question. It names how many homes. No price area is guessed.
`data/billing-review/README.md` says how a county finds its price list.

## The blank files

- `reports/sample-billing-review/blank-exports/`: the seven files and the
  cover sheet, with their headers only.
- `reports/sample-billing-review/blank-optional/`: `claims.csv` with
  `charged_amount`, `reports.csv` with `side`, and `homes.csv`, with their
  headers only.

## What the review also needs to know

Two things are not in the files. The company tells us before the review:

- Which supplier number bills x-rays and EKG tracings, and which one bills
  ultrasounds.
- Whether the company does the reading, or an outside group does.

## about-these-files.csv (the cover sheet)

One small file beside the seven exports. It has two columns, `what` and
`value`. With it, a file that was cut off on the way can't pass as a whole one.

| `what` | `value` |
|---|---|
| `period_start` | The first day of the period, as `2026-10-01`. |
| `period_end` | The last day of the period. |
| `bills_through` | The last day a bill in these files could have been sent. |
| `rows_orders`, `rows_exams`, `rows_trips`, `rows_reports`, `rows_coverage`, `rows_claims`, `rows_home_invoices` | The number of rows in each file, without the headings. |
| `total_allowed_amount` | The sum of `allowed_amount` in `claims.csv`. |

A missing cover sheet is a question, not a stop. A row count or a total that
does not match makes the files not usable.

## What the file check does first

The file check runs before any billing check. `docs/lab/bad-data.md` says what
it accepts, what it asks about and what it stops. One limit: it can't find a
name inside a sentence, such as in the reason for an exam.
