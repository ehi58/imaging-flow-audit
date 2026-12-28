# Bad data: the limits, and what the good months showed

Synthetic data. This page is written by `scripts/write_limits_doc.py` from `src/review/together.py`.

The file check asks a question when the files of a month fit together worse than in any good month.
Each limit was set from 64 good months, measured on 25 December 2026: 32 months with no planted
mistake and 32 months with the sample's 47 planted mistakes. No limit is a first guess.

All 64 months come from one generator. So the ranges are narrow. A real client's months will be wider.
The first real months must be measured the same way before these limits are trusted for that client:
`python scripts/measure_good_months.py`.

How a limit is set: the lowest share seen, less a margin. The margin is 5%, or the width of the range when that is more.
A share is judged only when it rests on at least 5 rows.

## Shared numbers and shared facts

| What must fit | Files | Share that fits, in 64 good months | We ask below |
|---|---|---|---|
| exams.order_number in orders | exams.csv, orders.csv | 98.9% to 100.0% | 93.9% |
| exams in orders.exam_number | orders.csv, exams.csv | 98.9% to 100.0% | 93.9% |
| orders.exam_number in exams | orders.csv, exams.csv | 100.0% to 100.0% | 95.0% |
| exams.trip_number in trips | exams.csv, trips.csv | 99.4% to 100.0% | 94.4% |
| trips in exams.trip_number | trips.csv, exams.csv | 100.0% to 100.0% | 95.0% |
| reports.exam_number in exams | reports.csv, exams.csv | 100.0% to 100.0% | 95.0% |
| exams in reports.exam_number | reports.csv, exams.csv | 98.3% to 100.0% | 93.3% |
| exams.patient_number in coverage | exams.csv, coverage.csv | 100.0% to 100.0% | 95.0% |
| coverage.patient_number in exams | coverage.csv, exams.csv | 73.1% to 86.5% | 59.7% |
| claims.trip_number in trips | claims.csv, trips.csv | 98.6% to 100.0% | 93.6% |
| claims.patient_number in exams | claims.csv, exams.csv | 100.0% to 100.0% | 95.0% |
| claims.patient_number in coverage | claims.csv, coverage.csv | 100.0% to 100.0% | 95.0% |
| home_invoices.exam_number in exams | home_invoices.csv, exams.csv | 100.0% to 100.0% | 95.0% |
| home_invoices.home in exams | home_invoices.csv, exams.csv | 100.0% to 100.0% | 95.0% |
| exams.home in trips | exams.csv, trips.csv | 100.0% to 100.0% | 95.0% |
| claims lines that name an exam | claims.csv, exams.csv | 100.0% to 100.0% | 95.0% |
| patient: claims and exams | claims.csv, exams.csv | 100.0% to 100.0% | 95.0% |
| day: claims and exams | claims.csv, exams.csv | 100.0% to 100.0% | 95.0% |
| trip: claims and exams | claims.csv, exams.csv | 100.0% to 100.0% | 95.0% |
| day: claims and trips | claims.csv, trips.csv | 100.0% to 100.0% | 95.0% |
| home: exams and trips | exams.csv, trips.csv | 100.0% to 100.0% | 95.0% |
| day: exams and trips | exams.csv, trips.csv | 100.0% to 100.0% | 95.0% |
| home: invoices and exams | home_invoices.csv, exams.csv | 100.0% to 100.0% | 95.0% |
| day: invoices after exams | home_invoices.csv, exams.csv | 100.0% to 100.0% | 95.0% |
| order: exams and orders | exams.csv, orders.csv | 100.0% to 100.0% | 95.0% |
| day: orders before exams | orders.csv, exams.csv | 99.4% to 100.0% | 94.4% |
| day: reports after exams | reports.csv, exams.csv | 100.0% to 100.0% | 95.0% |
| exam: orders and exams | orders.csv, exams.csv | 100.0% to 100.0% | 95.0% |
| side: orders and exams | orders.csv, exams.csv | 100.0% to 100.0% | 95.0% |
| side: claims and exams | claims.csv, exams.csv | 97.8% to 100.0% | 92.8% |
| code: claims and exams | claims.csv, exams.csv | 95.9% to 100.0% | 90.9% |
| payer: claims and coverage | claims.csv, coverage.csv | 100.0% to 100.0% | 95.0% |
| day: exams inside coverage | coverage.csv, exams.csv | 100.0% to 100.0% | 95.0% |
| day: coverage start before end | coverage.csv | 100.0% to 100.0% | 95.0% |
| day: skilled stay inside coverage | coverage.csv | 100.0% to 100.0% | 95.0% |
| line: claims count up | claims.csv | 100.0% to 100.0% | 95.0% |
| units: one for an exam | claims.csv | 99.7% to 99.7% | 94.7% |
| status and amount: claims | claims.csv | 100.0% to 100.0% | 95.0% |
| images: exams and codes | exams.csv | 72.2% to 78.9% | 65.5% |
| equipment: trips and exams | trips.csv, exams.csv | 91.8% to 91.9% | 86.8% |
| supplier: claims and codes | claims.csv | 99.1% to 100.0% | 94.1% |
| reading group: one a home | reports.csv | 100.0% to 100.0% | 95.0% |
| amount: claims and codes | claims.csv | 99.4% to 99.7% | 94.4% |
| practitioner and reason: orders | orders.csv | 97.8% to 100.0% | 92.8% |
| status: reports and exams | exams.csv, reports.csv | 100.0% to 100.0% | 95.0% |
| status: orders and exams | orders.csv, exams.csv | 100.0% to 100.0% | 95.0% |
| day: orders close to exams | orders.csv, exams.csv | 99.4% to 100.0% | 94.4% |

## Empty columns

A column that may be empty has a range above zero. The others were never empty.

| File and column | Share empty, in 64 good months | We ask above |
|---|---|---|
| orders.order_number | 0.0% to 0.0% | 5.0% |
| orders.exam_number | 0.0% to 0.0% | 5.0% |
| orders.order_date | 0.0% to 0.0% | 5.0% |
| orders.exam_ordered | 0.0% to 0.0% | 5.0% |
| orders.side | 47.8% to 63.7% | 79.6% |
| orders.named_practitioner | 0.0% to 0.0% | 5.0% |
| orders.reason | 0.0% to 2.2% | 7.2% |
| orders.order_status | 0.0% to 0.0% | 5.0% |
| exams.exam_number | 0.0% to 0.0% | 5.0% |
| exams.order_number | 0.0% to 0.5% | 5.5% |
| exams.trip_number | 0.0% to 0.0% | 5.0% |
| exams.patient_number | 0.0% to 0.0% | 5.0% |
| exams.home | 0.0% to 0.0% | 5.0% |
| exams.exam_date | 0.0% to 0.0% | 5.0% |
| exams.exam_done | 0.0% to 0.0% | 5.0% |
| exams.side | 48.1% to 63.9% | 79.7% |
| exams.images_taken | 9.8% to 9.9% | 14.9% |
| exams.status | 0.0% to 0.0% | 5.0% |
| trips.trip_number | 0.0% to 0.0% | 5.0% |
| trips.trip_date | 0.0% to 0.0% | 5.0% |
| trips.home | 0.0% to 0.0% | 5.0% |
| trips.equipment | 0.0% to 0.0% | 5.0% |
| reports.exam_number | 0.0% to 0.0% | 5.0% |
| reports.date_signed | 0.0% to 0.0% | 5.0% |
| reports.reading_group | 0.0% to 0.0% | 5.0% |
| coverage.patient_number | 0.0% to 0.0% | 5.0% |
| coverage.payer | 0.0% to 0.0% | 5.0% |
| coverage.start | 0.0% to 0.0% | 5.0% |
| coverage.end | 0.0% to 0.0% | 5.0% |
| coverage.skilled_stay_start | 84.6% to 84.6% | 89.6% |
| coverage.skilled_stay_end | 84.6% to 84.6% | 89.6% |
| claims.claim_number | 0.0% to 0.0% | 5.0% |
| claims.line | 0.0% to 0.0% | 5.0% |
| claims.exam_number | 27.0% to 28.0% | 33.0% |
| claims.trip_number | 0.0% to 0.0% | 5.0% |
| claims.patient_number | 0.0% to 0.0% | 5.0% |
| claims.service_date | 0.0% to 0.0% | 5.0% |
| claims.supplier_number | 0.0% to 0.0% | 5.0% |
| claims.code | 0.0% to 0.0% | 5.0% |
| claims.modifiers | 36.4% to 41.1% | 46.1% |
| claims.units | 0.0% to 0.0% | 5.0% |
| claims.payer | 0.0% to 0.0% | 5.0% |
| claims.status | 0.0% to 0.0% | 5.0% |
| claims.allowed_amount | 0.0% to 0.0% | 5.0% |
| home_invoices.exam_number | 0.0% to 0.0% | 5.0% |
| home_invoices.home | 0.0% to 0.0% | 5.0% |
| home_invoices.invoice_date | 0.0% to 0.0% | 5.0% |

## Too many findings of one kind

The limit is the most seen in a good month, plus 4 for each 100 finished exams. An answer "go-on" counts for that month only.

| Check | Most findings for each 100 finished exams, in 64 good months | We ask above |
|---|---|---|
| E02 | 0.6 | 4.6 |
| E04 | 1.1 | 5.1 |
| E09 | 1.7 | 5.7 |
| E11 | 1.1 | 5.1 |
| E12a | 0.6 | 4.6 |
| E12b | 1.7 | 5.7 |
| E12c | 1.1 | 5.1 |
| E14 | 2.2 | 6.2 |
| E16 | 1.7 | 5.7 |
| E17 | 3.4 | 7.4 |
| E18 | 2.2 | 6.2 |
| E19 | 1.7 | 5.7 |
| E20 | 1.7 | 5.7 |
| E21 | 1.1 | 5.1 |
| E22 | 0.6 | 4.6 |
| E23a | 1.1 | 5.1 |
| E23b | 1.1 | 5.1 |
| E24 | 0.6 | 4.6 |
| E25 | 0.6 | 4.6 |
| E26 | 0.6 | 4.6 |
| E27 | 0.0 | 4.0 |
| E28 | 0.0 | 4.0 |
| E29 | 0.0 | 4.0 |

## Two limits that are counts (round 3)

A share lets too much through here: 10 wrong lines are 10 untrue findings. So these two are counts. An answer "go-on" counts for that month only.

| What | Most in 64 good months | We ask from |
|---|---|---|
| Paid Medicare lines whose allowed amount is not the price of our list | 0 | 3 |
| Cancelled exams that have a signed report | 0 | 2 |
