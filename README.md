# imaging-flow-audit

A synthetic imaging data flow for a small portable x-ray provider, with known
errors planted at set rates and SQL audit rules that try to catch them. Because
the planted errors are known, the repository reports **recall per error type**:
of the errors planted, how many each rule caught.

The question it answers: when the record of an exam moves from registration to
order to image to report to FHIR resource to claim line, which errors can an
independent review of the data catch, and which pass through quietly?

**Everything here is synthetic.** No patient data, no real images, no real
company and no real person's identifiers. Every report body reads
`SYNTHETIC - NOT A READ`. No model reads any image. The numbers below measure
the rules on synthetic data with planted errors; they are not results from any
client.

## The flow

```mermaid
flowchart LR
  SY["Synthea v4.0.0<br/>residents, coverage"] --> ADT["1 Registration<br/>ADT^A04"]
  REG["Synthetic registry<br/>NPIs absent from NPPES"] --> ORD
  ADT --> ORD["2 Order<br/>OMI^O23 / ORM^O01"] --> IMG["3 Image<br/>DICOM DX"] --> RPT["4 Report<br/>ORU^R01"] --> FHIR["5 FHIR R4"]
  ORD --> CLM["6 Claim lines"]
  LOG["Dispatch log"] --> CLM
  ADT & ORD & IMG & RPT & FHIR & CLM & LOG --> EXT["Extract (files only)"] --> WH[("Warehouse CSVs")] --> DBT["dbt on DuckDB<br/>14 rules"] --> SC["Scorer"] --> FIX["Corrections<br/>auto / draft / person"]
  INJ{{"Seeded injector"}} -.-> ADT & ORD & IMG & RPT & CLM
  INJ --> TR[("truth")] --> SC
```

`docs/flow.md` has the full diagram and the keys that join the hops.

## Recall

<!-- RECALL TABLE -->

Measured on seed 20261101, 24 months (2024-10-01 to 2026-10-31):
10,108 performed exams, 1,128 planted errors, 3,720 cascade records.
**These numbers measure the rules on synthetic data with known planted errors. They are not results from any client.**

| rule | planted | caught | recall | 95% interval | hold-out planted | hold-out caught | cascade flags | cross-flags on other plants | unexplained flags |
|---|---:|---:|---:|---|---:|---:|---:|---:|---:|
| E01 | 114 | 114 | 1.00 | 0.97 to 1.00 | 38 | 38 | 0 | 1 | 0 |
| E02 | 30 | 30 | 1.00 | 0.89 to 1.00 | 9 | 0 | 0 | 14 | 0 |
| E03 | 75 | 75 | 1.00 | 0.95 to 1.00 | 24 | 24 | 0 | 0 | 0 |
| E04 | 60 | 59 | 0.98 | 0.91 to 1.00 | 20 | 20 | 0 | 0 | 0 |
| E05 | 45 | 45 | 1.00 | 0.92 to 1.00 | 15 | 15 | 1133 | 25 | 0 |
| E06 | 107 | 103 | 0.96 | 0.91 to 0.99 | 36 | 36 | 669 | 51 | 0 |
| E07 | 75 | 75 | 1.00 | 0.95 to 1.00 | 25 | 24 | 198 | 0 | 0 |
| E08 | 114 | 114 | 1.00 | 0.97 to 1.00 | 38 | 38 | 0 | 0 | 0 |
| E09 | 76 | 76 | 1.00 | 0.95 to 1.00 | 25 | 25 | 20 | 60 | 0 |
| E11 | 68 | 67 | 0.99 | 0.92 to 1.00 | 34 | 33 | 36 | 2 | 0 |
| E12 | 75 | 75 | 1.00 | 0.95 to 1.00 | 25 | 25 | 0 | 0 | 0 |

The planted column counts core variants only, 839 in all; with the 289 hold-out plants, the total is 1,128.

Recall is caught ÷ planted over the core variants of each rule, with a 95% Wilson interval. Hold-out variants
were written after the rules were frozen and are scored apart. A **cascade flag** is on a record the plant was
expected to reach without being the planted record (the patient's other claim lines after a coverage or member-ID
change, the other lines of a claim sent to the wrong payer, the exam that gained an image); a **cross-flag** is on a
record planted with a different error; an **unexplained flag** is a false positive or a mechanism nobody has
written down. Unexplained flags in this run: **0**. The clean run, with nothing planted, raised
**0** flags (`reports/clean-baseline.md`).

- **E02 `laterality_tag_only_wrong`** (hold-out): 0 of 9 caught. The rule does not see this way of making the error; that is what the hold-out is for, and it stays in the table rather than being fixed into the rule after the fact.
- **E07 `secondary_billed_as_primary`** (hold-out): 24 of 25 caught. The rule does not see this way of making the error; that is what the hold-out is for, and it stays in the table rather than being fixed into the rule after the fact.
- **E11 `three_views_billed_two_images`** (hold-out): 33 of 34 caught. The rule does not see this way of making the error; that is what the hold-out is for, and it stays in the table rather than being fixed into the rule after the fact.
- **E14 `placeholder_text`** (hold-out): 0 of 27 caught. The rule does not see this way of making the error; that is what the hold-out is for, and it stays in the table rather than being fixed into the rule after the fact.
- **E15 `order_changed_original_exam_billed`** (hold-out): 0 of 20 caught. The rule does not see this way of making the error; that is what the hold-out is for, and it stays in the table rather than being fixed into the rule after the fact.

### New types, first run

E13 (order not accepted), E14 (order without its condition statement) and E15 (billed exam differs from the ordered
exam) were added on 2026-12-06. They are scored apart from the table above until they have run once. E15 is a review
flag, not an error. This run planted 201 of them, on records no other plant touched.

| rule | planted | caught | recall | 95% interval | hold-out planted | hold-out caught | cascade flags | cross-flags on other plants | unexplained flags |
|---|---:|---:|---:|---|---:|---:|---:|---:|---:|
| E13 | 40 | 40 | 1.00 | 0.91 to 1.00 | 20 | 20 | 0 | 0 | 0 |
| E14 | 54 | 54 | 1.00 | 0.93 to 1.00 | 27 | 0 | 0 | 0 | 0 |
| E15 | 40 | 40 | 1.00 | 0.91 to 1.00 | 20 | 0 | 0 | 102 | 0 |

Negative controls: records built to look like the error and not be one. A rule must not flag them.

| rule | kind | built | flagged |
|---|---|---:|---:|
| E13 | declined_then_accepted_in_time | 20 | 0 |
| E15 | order_changed_and_billed_as_changed | 20 | 0 |

Per-variant numbers: `reports/recall.md`. How each error is planted and what it costs: `docs/error-catalog.md`.

<!-- /RECALL TABLE -->

## Corrections

After the audit, the corrections stage says what to do about every flag and who does it. It first groups the flags by root cause. One bad member ID flags every claim line of that resident, and a reviewer needs one row for it.

Each root cause gets one of three modes:

- **Auto.** The pipeline applies the fix by itself and logs the change. Only a safe data-mapping fix qualifies. Today that is E03 only: a missing body part is filled from the ordered procedure, and a lower-case term is put in upper case.
- **Draft.** The pipeline drafts the fix. A person approves it.
- **Person.** A person has to decide. The pipeline says what to check.

A draft may not write a value that another open flag questions. That covers a member ID under E05, a payer's coverage under E06, an NPI under E08 and an accession under E01. Such a draft is **held**. It is not applied, and its row names the flag to clear first. One case: a claim went to the wrong payer (E07), and the resident's member ID with the right payer is one that E05 flags on another claim. Rebilling with that ID would move the error, not fix it.

The pipeline never changes a claim by itself. Every claim fix is a draft. A flag that is the shadow of another error (a member ID that no longer fits after a claim went to the wrong payer) gets no fix of its own. Its row says which fix clears it.

The fixes are then tested. They are applied to two copies of the run, never to the generated files: one copy with the auto fixes only, one with the auto fixes and every draft. The extract and the audit run again on both. `reports/trial-run.md` shows what cleared and what is left. It also lists every flag that is there after the fixes and was not there before. Such a flag is **created** when the rule checked the record before the fix and passed it. The target for created flags is zero. It also gives the number of held drafts. A new flag is **uncovered** when the rule did not check the record before the fix and checks it after: the fix let the rule see an error that another error hid. The corrections stage makes that call without the truth table. The scorer then checks each uncovered flag against the planted errors, and one that matches no planted error is counted as created. `reports/corrections-sample.csv` shows sample rows: the rule, the record, what is wrong, the suggested fix, the field before and after, the mode and the role.

<!-- TRIAL RUN -->

From the same run (`reports/trial-run.md`). **Synthetic data. Not results from any client.**

The audit raised **3,576 flags**. Grouped by root cause, that is **1,567 rows** for a reviewer.

By mode:

| mode | what it means | root causes | flags | cleared in corrected-auto | cleared in corrected-approved |
|---|---|---:|---:|---:|---:|
| auto | The pipeline applies the fix and logs it. | 74 | 74 | 74 | 74 |
| draft | The pipeline drafts the fix. A person approves it. | 642 | 1,544 | 0 | 1,544 |
| held | A draft that would write a value another open flag questions. It waits for that flag. | 1 | 3 | 0 | 0 |
| person | A person has to decide. The pipeline says what to check. | 568 | 1,533 | 0 | 0 |
| cascade | No fix of its own. It clears with another fix. | 282 | 422 | 0 | 362 |

The pipeline never changes a claim by itself. Every claim fix is a draft.

By rule:

| rule | flags before | root causes (auto / draft / held / person / cascade) | cleared, auto copy | left, auto copy | cleared, approved copy | left, approved copy | uncovered | created |
|---|---:|---|---:|---:|---:|---:|---:|---:|
| E01 | 153 | 0 / 153 / 0 / 0 / 0 | 0 | 153 | 153 | 0 | 0 | 0 |
| E02 | 44 | 0 / 0 / 0 / 30 / 14 | 0 | 44 | 14 | 30 | 0 | 0 |
| E03 | 99 | 74 / 25 / 0 / 0 / 0 | 74 | 25 | 99 | 0 | 0 | 0 |
| E04 | 79 | 0 / 0 / 0 / 79 / 0 | 0 | 79 | 0 | 79 | 0 | 0 |
| E05 | 1,218 | 0 / 44 / 0 / 16 / 23 | 0 | 1,218 | 819 | 399 | 0 | 0 |
| E06 | 859 | 0 / 0 / 0 / 136 / 47 | 0 | 859 | 141 | 718 | 0 | 0 |
| E07 | 297 | 0 / 98 / 1 / 0 / 0 | 0 | 297 | 294 | 3 | 0 | 0 |
| E08 | 152 | 0 / 147 / 0 / 5 / 0 | 0 | 152 | 147 | 5 | 0 | 0 |
| E09 | 181 | 0 / 0 / 0 / 121 / 60 | 0 | 181 | 0 | 181 | 0 | 0 |
| E11 | 138 | 0 / 100 / 0 / 0 / 38 | 0 | 138 | 138 | 0 | 2 | 0 |
| E12 | 100 | 0 / 75 / 0 / 25 / 0 | 0 | 100 | 75 | 25 | 0 | 0 |
| E13 | 60 | 0 / 0 / 0 / 60 / 0 | 0 | 60 | 0 | 60 | 0 | 0 |
| E14 | 54 | 0 / 0 / 0 / 54 / 0 | 0 | 54 | 0 | 54 | 0 | 0 |
| E15 | 142 | 0 / 0 / 0 / 42 / 100 | 0 | 142 | 100 | 42 | 0 | 0 |
| **all** | **3,576** | 1,567 | **74** | **3,502** | **1,980** | **1,596** | **2** | **0** |

New flags the fixes created:

A flag that is there after the fixes and was not there before is one of two things.

- **Created.** The rule checked the record before the fixes and passed it. A fix broke it. The target is zero.
- **Uncovered.** The rule did not check the record before the fixes, and it checks it after. The fix did not make the error. It let the rule see it.

The scorer checked each uncovered flag against the planted errors. One that matches no planted error is counted as created.

- Created: **0**
- Uncovered: **2**
- Held: **1** (3 lines)

| copy | rule | record | label | why |
|---|---|---|---|---|
| corrected-approved | E11 | LN00007901 | uncovered | Planted E11 `single_view_billed_two_images`, the planted record. Another error hid it from the rule until the fix. |
| corrected-approved | E11 | LN00010241 | uncovered | Planted E11 `three_views_billed_two_images`, the planted record. Another error hid it from the rule until the fix. |

Held drafts:

A draft may not write a value that another open flag questions. That is a member ID under E05, a payer's coverage under E06, an NPI under E08, or an accession under E01.
Such a draft is held. It is not applied in either copy. Its row names the flag to clear first.

| rule | record | lines | waits for | what the row says |
|---|---|---:|---|---|
| E07 | CLM0000769 | 3 | E05 MAA:MAA02546968 | Held. The draft would write member ID MAA02546968. E05 questions that value (MAA:MAA02546968). Clear that flag first. Then draft this fix again. |

<!-- /TRIAL RUN -->

## What is in the box

| area | where | note |
|---|---|---|
| residents and coverage | `data/synthea-sample/` | 2,000 living residents from Synthea v4.0.0 with generic payers and fictitious facilities; `MANIFEST.json` carries the seed and hashes |
| the generators, hop by hop | `src/flow/` | `registration.py`, `orders.py`, `modality.py`, `reports.py`, `fhir_map.py`, `claims.py`; `hl7_messages.py` writes every message in its v2.8 form and the older form real systems still send, with the supplier's answer to each order |
| HL7 encoding and validation | `src/flow/er7.py`, `src/flow/validate_hl7.py`, `tools/hl7-validate/` | fields placed by the standard's numbers; every file validated with HAPI HL7v2 2.6.0; hl7apy strict as a second opinion on v2.5.1 |
| the injector | `src/flow/inject_errors.py`, `config/error_rates.yaml` | eleven core error types, two or three variants each plus a hold-out written after the rules were frozen; three newer types (E13 to E15) scored apart |
| the review | `src/flow/extract.py`, `dbt/`, `src/flow/audit.py` | the extract reads files, never memory, in the v2.8 form or the v2.5.1 form (`--hl7-version`); dbt stages, builds the exam spine and runs one singular test per rule with stored failures; the scorer is the only reader of `truth/` |
| the corrections stage | `src/flow/corrections.py` | one fix function per rule; applies fixes to copies and re-runs the audit |
| the rule book | `docs/error-catalog.md` | each rule, its variants, its cross-flags, and why the error costs money |
| HL7 study notes | `docs/hl7-field-notes.md`, `data/samples/` | every segment and field the flow uses, with data type and optionality from the standard's tables, and nine sample messages, one of them from a v2.3 sender |
| data dictionary | `docs/data-dictionary.md` | every table and key |

## Run it

Python 3.12 and a JDK 17 or later (for HAPI, and for Synthea if you regenerate the sample). No containers.

```
py -3.12 -m venv .venv && .venv/Scripts/pip install -r requirements.txt   # Windows
bash tools/hl7-validate/fetch_hapi.sh      # pinned HAPI jars, SHA-256 checked, compiled
.venv/Scripts/pytest -q                    # unit and integration tests
.venv/Scripts/python run_all.py --months 3 # clean + injected runs, dbt, scorer, corrections -> reports/
.venv/Scripts/python run_all.py --months 3 --hl7-version 2.5.1   # the same audit from the older message form
```

`run_all.py --months 24` is the run the reports here come from. To regenerate
the Synthea sample: `bash synthea/fetch_jar.sh`, `synthea/run_synthea.sh 2000 20261101`,
then `python synthea/distill.py --population 2000 --seed 20261101`.

## Controls

Every negative result has a positive control beside it, because a check that
cannot see reports absence exactly like a check that looked and found nothing:

- the clean run is the negative control for every rule (`reports/clean-baseline.md`), and on the injected run every rule must fire;
- hold-out variants are scored apart from the variants the rules were written against;
- the v2.5.1 extract must give the same flags as the v2.8 extract, record for record (`tests/test_trial_run.py`);
- E11 has a negative control (an extra image on a "minimum of" code must not flag) beside a positive one (an extra image on an exact code must);
- E13 and E15 each carry planted records that look like the error and are not, and must stay silent on them;
- a fix must not create a flag (a new flag counts as uncovered, not created, only when the rule did not check the record before the fix and the scorer finds its planted error), and the generated files must still match their manifest hashes after the corrections stage;
- the vocabulary controls assert every configured code occurs and every generated code is configured;
- the HL7 validators are each fed a deliberately broken message that must fail (`tests/test_validate_hl7.py`);
- the synthetic NPIs are checked against the NPI Registry with a known-assigned control (`scripts/check_nppes.py`); the first run of that check found two generated numbers that were real, assigned NPIs, which is why every synthetic NPI now takes the 2 prefix;
- the publish scan (`tests/test_publish_scan.py`) plants one line of each thing it forbids and must flag it, and proves it catches a REAL NPI by reading one from the registry at test time (the NPPES data file when `NPPES_FILE` names one, otherwise the registry API) — a real NPI is never committed here;
- the same seed gives byte-identical artifacts (`MANIFEST.json`), and the Synthea sample scan for default insurer names carries a planted sentinel.

## Billing review sample

A second, smaller thing lives beside the audit: a sample billing review on
made-up data, for owners of mobile imaging companies.

- It reads seven plain CSV exports of one month (`docs/export-layout.md`),
  not HL7 or DICOM. The reader is apart from the checks.
- The made-up month has 180 finished exams. 47 mistakes are planted in it and
  twelve look-alikes are kept. The checks find the 47, each once, and nothing
  else. The clean month gives no finding.
- 20 checks under `src/review/checks/`: eight start from the rules E02, E04,
  E09, E11, E12 and E14, and the others are new (E16 to E26; E23 is read in
  two parts). They are Python, not dbt tests. `run_all.py` does not run
  them, so the numbers above do not move.
- The output is an exception workbook and a two-page summary under
  `reports/sample-billing-review/`. Every amount is Medicare's public price.

```
python scripts/build_sample_billing_review.py     # the month, the workbook, the summary
python scripts/check_sample_workbook.py           # adds up the workbook with separate code
```

In round 1 the hold-outs of the seven new checks were scored apart: three of
seven were caught. Round 2 closed the four misses, so those four cases are
ordinary tests now. `docs/error-catalog.md` keeps the round-1 table.

Round 2 also scored twelve sealed cases, written by a separate AI agent that
did not write the checks: of nine that should give a finding, eight were found and one was
missed. Round 3 (2026-12-24) changed E23, E24 and E25 on the rulings of the
owner of the review, and fixed words that a second reader stumbled over. The
table of the sealed cases stays as it was scored. The new cases are ordinary
tests (`tests/test_review_round3.py`). The sample month, its 47 findings and
its three totals did not move.

Round 5 (2026-12-28) lets a client tell us things in small files of its own
folder: its own rules (`rules.csv`), its exam names (`codes.csv`), exams it
knows (`known.csv`) and how the list is sorted. `docs/export-layout.md` has
the section "What the client may tell us". Nothing is left out silently, and
a name that is not in the list is never guessed. The checks now read the side
for every kind of exam, from one table of codes
(`data/billing-review/exam-codes.csv`). One new check, E29, finds a bill for
an exam that the client said it never bills. The sample month still has its
47 findings and its three totals.

Later that day three rules of the rulebook became active: PXR-001, PXR-007
and PXR-013. Four sections of the regulations were read in the government's
yearly edition of 1 October 2025. Seventeen rules are active now. No check
changed. `rulebook/CHANGELOG.md` has the details, under 0.3.1.

## Limits

- Milestone 1: files on a laptop, no containers. No PACS, interface engine or FHIR server is running; those are the next steps, and the audit is built to read from them instead of from files.
- The clinical content is a fixed template. Nothing here reads an image or makes a finding.
- Part B billing during a Part A nursing-facility stay is carried in the data, but no rule reads it until the code-level rule is confirmed against CMS's consolidated billing update.
- Coverage comes from Synthea's yearly periods, with Medicare split into fee-for-service and Advantage per resident by the registration step.
- The charges are a flat synthetic schedule, not a fee schedule.
- The corrections stage tests fixes against the same rules that raised the flags. A cleared flag shows the fix satisfies the rule. It does not show the fix is right for a real record.
- No step models a practitioner reading and acknowledging a result. It is open.
- In the billing review, a client's own rule names a home or a code, not both. "We never bill EKGs at Home A" needs the exams one by one today. We build that when a client asks.

## Licence

MIT, Ehi Eromosele. HAPI HL7v2 (MPL 1.1 / GPL dual) and Synthea (Apache-2.0) are downloaded at build time and never vendored.
