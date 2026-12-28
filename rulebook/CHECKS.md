# The checks and their rules

One line for each check of the billing review. This file is written by `scripts/write_rulebook_checks.py`. A test keeps it current.

A rule is `active` when its source was read again on or after 27 December 2026, it has its own check, and both cases written for its current text got the right answer. The cases are in `rulebook/cases/`.

| Check | What it looks for | Rule | Status | Source | Section |
|---|---|---|---|---|---|
| E02 | The side billed doesn't match the exam | DQ-014 | active | Claims Processing Manual, chapter 1 (read 2026-12-27) | 120.1, Detection of Duplicate Claims: the modifiers RT and LT say that a service was done on the right or the left side |
| E04 | A billed exam has no order on file | PXR-013 | active | 42 CFR 486.106 (read 2026-12-28); 42 CFR 410.32 (read 2026-12-28) | paragraph (a); paragraph (a) |
| E09 | A billed exam has no signed report | PXR-016 | active | Claims Processing Manual, chapter 13 (read 2026-12-27) | 20.1, Professional Component (PC): the reading includes a written report |
| E11 | The views billed don't match the images taken | PXR-009 | draft | National Correct Coding Initiative Policy Manual for Medicare Services (read 2026-12-12) | C. Non-interventional Diagnostic Imaging, items 1 and 2 |
| E12a | A trip fee was billed and no trip is on record | PXR-023 | active | Claims Processing Manual, chapter 13 (read 2026-12-27) | 90.3, Transportation Component (HCPCS codes R0070 - R0075), and 90.3.4, a single transportation payment for a trip |
| E12b | A shared trip was billed as one-patient trips | PXR-001 | active | Claims Processing Manual, chapter 13 (read 2026-12-28) | 90.3.4, Modifiers for Single and Multiple Patients Served at the Same Location |
| E12c | A shared trip was billed with the wrong patient count | PXR-002 | active | Claims Processing Manual, chapter 13 (read 2026-12-27) | 90.3.4, Modifiers for Single and Multiple Patients Served at the Same Location |
| E14 | An x-ray order doesn't say why a portable exam was needed | PXR-007 | active | 42 CFR 486.106 (read 2026-12-28); 42 CFR 410.32 (read 2026-12-28) | paragraph (a); paragraph (a) and (a)(2) |
| E16 | A trip or set-up fee was billed for an ultrasound or an EKG | PXR-004 | draft | Claims Processing Manual, chapter 13 (read 2026-12-12); Benefit Policy Manual, chapter 15 (read 2026-12-13); Portable X-Ray Suppliers Billing and Coding Guidelines - Specialty 63 (read 2026-12-12) | 90.3.4, the sentence that R0075 is billed in conjunction with the radiology codes; 80.4.1, 80.4.3; the list of reimbursable codes; Transportation |
| E17 | A finished exam with a signed report was never billed | PXR-017 | active | Claims Processing Manual, chapter 1 (read 2026-12-27); 42 CFR 424.44 (read 2026-12-28) | 70, Time Limitations for Filing Part A and Part B Claims, and 70.1, the start date is the date of service; paragraph (a)(1) |
| E18 | A billed x-ray has no set-up fee, or an x-ray trip has no trip fee | PXR-012 | active | Claims Processing Manual, chapter 13 (read 2026-12-27) | 90.3, Transportation Component (HCPCS codes R0070 - R0075), and 90.3.4; 90.4, Set-Up Component (HCPCS Code Q0092) |
| E19 | A leg ultrasound was billed for both legs or for one, and the record says the other | DQ-015 | draft | None listed | See the rule's open items |
| E20 | The resident was on a covered skilled stay, and Medicare was billed instead of the home | PXR-006 | active | Claims Processing Manual, chapter 13 (read 2026-12-27) | 90.5, Transportation of Equipment Billed by a SNF to a MAC |
| E21 | The whole exam was billed, and the outside group did the reading | PXR-018 | active | Claims Processing Manual, chapter 13 (read 2026-12-27) | 20.1, Professional Component (PC) |
| E22 | An ultrasound was billed under the x-ray supplier number | PXR-019 | active | Benefit Policy Manual, chapter 15 (read 2026-12-27) | 80.4.3, Scope of Portable X-Ray Benefit |
| E23a | The same exam is on two paid bill lines | PXR-020 | active | Claims Processing Manual, chapter 1 (read 2026-12-27) | 120.1, Detection of Duplicate Claims: overview |
| E23b | A trip fee or a set-up fee was paid twice | PXR-005 | active | Claims Processing Manual, chapter 13 (read 2026-12-27) | 90.4, Set-Up Component (HCPCS Code Q0092); 90.3.4, the sentence that allows a single transportation payment for a trip |
| E24 | An exam was billed, and the record doesn't show it was done | PXR-021 | draft | None listed | See the rule's open items |
| E25 | The order is dated after the exam | PXR-014 | active | Benefit Policy Manual, chapter 15 (read 2026-12-27) | 80.6.1, Definitions: the order |
| E26 | A different exam was billed than the record shows | DQ-016 | draft | None listed | See the rule's open items |
| E27 | The exam record doesn't match the order | PXR-015 | active | Benefit Policy Manual, chapter 15 (read 2026-12-27) | 80.6.1, Definitions: the order |
| E28 | The side in the report doesn't match the exam record | DQ-013 | draft | None listed | See the rule's open items |
| E29 | A bill names an exam that you told us you never bill | DQ-017 | draft | None listed | See the rule's open items |
| Your price list | A charge below Medicare's price | PXR-022 | active | Claims Processing Manual, chapter 13 (read 2026-12-27); 42 CFR 414.21 (read 2026-12-28) | 10.1, Billing Part B Radiology Services and Other Diagnostic Procedures: payment is the lower of the charge or the fee schedule amount; the whole section |

## Rules with no check in the billing review

The data rules (DQ-001 to DQ-012) are run by the tests of the data audit in `dbt/tests/audit/`. They read orders, images and claims of the flow, not the seven export files.

| Rule | Title | Status | Where it runs |
|---|---|---|---|
| DQ-001 | The image carries a different accession number from the order | draft | `dbt/tests/audit/E01_accession_mismatch.sql`, a test of the data audit |
| DQ-002 | The image's side disagrees with the order | draft | `dbt/tests/audit/E02_laterality_disagrees.sql`, a test of the data audit |
| DQ-003 | The body part is missing or not a defined term | draft | `dbt/tests/audit/E03_body_part_missing_or_undefined.sql`, a test of the data audit |
| DQ-004 | An image with no order | draft | `dbt/tests/audit/E04_study_without_order.sql`, a test of the data audit |
| DQ-005 | The member ID is wrong | draft | `dbt/tests/audit/E05_member_id_invalid.sql`, a test of the data audit |
| DQ-006 | Coverage was not in force on the date of service | draft | `dbt/tests/audit/E06_coverage_not_in_force.sql`, a test of the data audit |
| DQ-007 | The wrong payer | draft | `dbt/tests/audit/E07_wrong_payer.sql`, a test of the data audit |
| DQ-008 | The ordering NPI is missing or invalid | draft | `dbt/tests/audit/E08_ordering_npi_invalid.sql`, a test of the data audit |
| DQ-009 | The report is late, early or missing | draft | `dbt/tests/audit/E09_report_turnaround.sql`, a test of the data audit |
| DQ-011 | Views billed differ from views taken | draft | `dbt/tests/audit/E11_views_billed_vs_taken.sql`, a test of the data audit |
| DQ-012 | The transport line disagrees with the stop | draft | `dbt/tests/audit/E12_transport_vs_stop.sql`, a test of the data audit |
| PAY-001 | Highmark RP-026 (archived): portable x-ray transport codes and the patient-count modifiers | retired | No check runs this rule |
| PAY-002 | Highmark RP-008: portable x-ray transport codes and the patient-count modifiers | draft | No check runs this rule |
| PAY-003 | Florida Blue payment policy 10-029: transport and set-up are included in the allowance for the portable x-ray | draft | No check runs this rule |
| PXR-003 | Transport is billed only when the x-ray equipment was actually transported to the location | draft | No check runs this rule |
| PXR-010 | More than one trip to the same location on the same day is flagged for a documentation review | draft | No check runs this rule |
