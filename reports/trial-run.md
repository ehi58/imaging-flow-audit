# Trial run: catch, correct, re-check

**SYNTHETIC.** Every record here is generated. No patient data, no client data. These numbers measure the rules and the fixes on synthetic data with planted errors. They are not results from any client.

Seed 20261101, window 2024-10-01 to 2026-10-31, 10,108 performed exams, HL7 v2.8 extract.

The audit raised **3,576 flags**. Grouped by root cause, that is **1,567 rows** for a reviewer.

The fixes were applied to two copies of the run. The generated files were not edited. Then the extract and the audit ran again on each copy.

- `corrected-auto`: the auto fixes only.
- `corrected-approved`: the auto fixes plus every draft, as if a person approved them all.

## By mode

| mode | what it means | root causes | flags | cleared in corrected-auto | cleared in corrected-approved |
|---|---|---:|---:|---:|---:|
| auto | The pipeline applies the fix and logs it. | 74 | 74 | 74 | 74 |
| draft | The pipeline drafts the fix. A person approves it. | 643 | 1,547 | 0 | 1,547 |
| person | A person has to decide. The pipeline says what to check. | 568 | 1,533 | 0 | 0 |
| cascade | No fix of its own. It clears with another fix. | 282 | 422 | 0 | 362 |

The pipeline never changes a claim by itself. Every claim fix is a draft.

## By rule

| rule | flags before | root causes (auto / draft / person / cascade) | cleared, auto copy | left, auto copy | cleared, approved copy | left, approved copy | new flags |
|---|---:|---|---:|---:|---:|---:|---:|
| E01 | 153 | 0 / 153 / 0 / 0 | 0 | 153 | 153 | 0 | 0 |
| E02 | 44 | 0 / 0 / 30 / 14 | 0 | 44 | 14 | 30 | 0 |
| E03 | 99 | 74 / 25 / 0 / 0 | 74 | 25 | 99 | 0 | 0 |
| E04 | 79 | 0 / 0 / 79 / 0 | 0 | 79 | 0 | 79 | 0 |
| E05 | 1,218 | 0 / 44 / 16 / 23 | 0 | 1,218 | 819 | 399 | 3 |
| E06 | 859 | 0 / 0 / 136 / 47 | 0 | 859 | 141 | 718 | 0 |
| E07 | 297 | 0 / 99 / 0 / 0 | 0 | 297 | 297 | 0 | 0 |
| E08 | 152 | 0 / 147 / 5 / 0 | 0 | 152 | 147 | 5 | 0 |
| E09 | 181 | 0 / 0 / 121 / 60 | 0 | 181 | 0 | 181 | 0 |
| E11 | 138 | 0 / 100 / 0 / 38 | 0 | 138 | 138 | 0 | 2 |
| E12 | 100 | 0 / 75 / 25 / 0 | 0 | 100 | 75 | 25 | 0 |
| E13 | 60 | 0 / 0 / 60 / 0 | 0 | 60 | 0 | 60 | 0 |
| E14 | 54 | 0 / 0 / 54 / 0 | 0 | 54 | 0 | 54 | 0 |
| E15 | 142 | 0 / 0 / 42 / 100 | 0 | 142 | 100 | 42 | 0 |
| **all** | **3,576** | 1,567 | **74** | **3,502** | **1,983** | **1,593** | **5** |

## New flags the fixes created

The target is zero. These are not zero:

| copy | rule | record |
|---|---|---|
| corrected-approved | E05 | LN00001537 |
| corrected-approved | E05 | LN00001538 |
| corrected-approved | E05 | LN00020985 |
| corrected-approved | E11 | LN00007901 |
| corrected-approved | E11 | LN00010241 |

## What is left, and why

A flag is left in the approved copy when a person has to decide. The pipeline has no safe value to write.
A cascade flag clears when its parent fix is applied. If the parent needs a person, the cascade waits too.

| rule | root causes | what the person does |
|---|---:|---|
| E02 | 30 | Check the side marker on the image. Then correct the header or the order. |
| E04 | 79 | Find the order, or get one, before billing. |
| E05 | 13 | Check each resident's card. One of them has the other's number. |
| E05 | 3 | Check the resident's card, or run an eligibility check. Then fix the coverage on file. |
| E06 | 136 | Run an eligibility check for the date of service. Then fix the coverage dates or the payer. |
| E08 | 5 | The provider list has 2 people with the orderer's name. Call the ordering practitioner's office. |
| E09 | 51 | Chase the reader and log the delay. The claim can go once the report is final. |
| E09 | 20 | Check that the other order covers this one. Then close this order. |
| E09 | 25 | Check the clocks on the modality and on the reporting system. |
| E09 | 25 | Do not bill until the report exists. Chase the reader. |
| E12 | 25 | Find the exam, or void the line. |
| E13 | 60 | Call the supplier now, or send the order to another one. Record who accepted it and when. |
| E14 | 54 | Ask the ordering practitioner for the condition statement. Add it to the order before billing. |
| E15 | 42 | Look for a changed order. If there is none, ask the practitioner to change it, or bill the ordered exam. |

Changes applied: 74 in the auto copy, 2,062 in the approved copy. Each copy carries its own `corrections-log.csv`.

`reports/corrections-sample.csv` holds the first rows of each rule and mode. The full table is written beside the run as `corrections.csv`.
