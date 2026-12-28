# Error catalog

Each error type the flow can plant, the hop where it is planted, the rule that
should catch it, the variants, and the cross-flags the rule is expected to
cause elsewhere. **The rules were written from this catalog before the
injector existed**, and the hold-out variant of each type was added after the
rule was frozen, so recall on the hold-out says whether the rule catches the
error or only the ways of making it that its author had in mind.

The rules live in `dbt/tests/audit/E<nn>_*.sql`. Each is a dbt singular test
with `severity: warn` and `store_failures: true`, so every rule runs, and the
rows it flags are kept for the scorer. The scorer (`score` in `src/flow/audit.py`)
is the only reader of `truth/planted_errors.csv`.

Record keys: an exam is keyed by `accession`; a claim line by `claim_line_id`;
a coverage period by `coverage_id`; a stop by `trip_id`.

## Why these errors cost money

A portable x-ray supplier is paid per exam (the technical component), per trip
(the transport fee, R0070 or R0075 prorated across the patients seen) and per
procedure set-up (Q0092). Every error below either makes a claim deniable,
makes it pay the wrong amount, or leaves work unbilled:

- Identity and order errors (E01, E04, E08) break the chain from a documented
  order to a billed exam. A claim without a valid order from a treating
  practitioner is not payable (42 CFR 410.32(a), 486.106(a)).
- Header errors (E02, E03) make the record of what was done disagree with what
  was billed: a left-side modifier on a right-side image, or an exam with no
  body part, fails a documentation review.
- Coverage errors (E05, E06, E07) send the claim to a payer who will not pay it,
  or to Medicare Part B for a resident in a Part A stay whose imaging belongs on
  the nursing facility's consolidated bill.
- Turnaround errors (E09) are a service-level problem that becomes a billing
  problem when the report never exists: no report, no complete exam.
- View and transport errors (E11, E12) bill the wrong code for what was done:
  two views billed on a one-image study, or a solo-trip transport fee at a stop
  that served several patients.

## The core nine

### E01 — accession number differs between order and image

- **Hop:** image. The DICOM AccessionNumber (0008,0050) is changed after the
  order is written.
- **Rule `E01_accession_mismatch`:** a study whose accession finds no order, or
  finds an order for a different patient or procedure, **while** an unmatched
  order exists for the same MRN, study date and modality. The second clause
  separates a mismatch from an orphan (E04).
- **Variants:** `transposed_digits` (two adjacent digits swapped),
  `prefix_dropped` (`ACC` removed), `other_same_day_accession` (the accession
  of another order on the same day, for a different patient).
- **Hold-out:** `leading_zero_dropped`.
- **Expected cross-flags:** E04 (the study looks orphaned), and the order looks
  unperformed.

### E02 — laterality in the DICOM header disagrees with the order

- **Hop:** image. ImageLaterality (0020,0062) and Laterality (0020,0060) are
  changed.
- **Rule `E02_laterality_disagrees`:** for sided body parts, the order modifier
  (LT = L, RT = R) must equal ImageLaterality, with Laterality as the fallback
  when ImageLaterality is empty. Chest is unpaired, so an empty value there is
  correct and is the negative control inside the rule.
- **Variants:** `lr_swapped`, `image_laterality_blank` (on a sided body part,
  with Laterality also blank), `bilateral_on_single` (B on a one-side order).
- **Hold-out:** `laterality_tag_only_wrong` (ImageLaterality correct,
  Laterality wrong; the rule's fallback order decides whether it fires).

### E03 — missing body part

- **Hop:** image. BodyPartExamined (0018,0015).
- **Rule `E03_body_part_missing_or_undefined`:** the tag must be present,
  non-empty, and in `data/vocab/body_part_terms.csv`.
- **Variants:** `tag_absent`, `tag_empty`, `undefined_term` (a value not in the
  list).
- **Hold-out:** `lowercase_term` (a defined term in the wrong case).

### E04 — image with no order

- **Hop:** image.
- **Rule `E04_study_without_order`:** the study has no order on accession
  **and** no candidate order for the same MRN, study date and modality.
- **Variants:** `never_ordered_accession` (an accession no order carries),
  `blank_accession`, `mrn_without_orders` (a study for a registered patient who
  has no orders at all).
- **Hold-out:** `cancelled_order_accession` (the accession of an order whose
  control code is CA).
- **Expected cross-flags:** none by design; E01 is excluded by the candidate
  clause.

### E05 — wrong or invalid insurance ID

- **Hop:** registration, carried to the claim. The member ID in IN1-36 and on
  the claim line.
- **Rule `E05_member_id_invalid`:** the member ID on the claim must match its
  payer's scheme (prefix, digit count, Luhn check digit) and belong to this
  patient's coverage on the date of service.
- **Variants:** `wrong_payer_prefix`, `failed_check_digit`, `other_members_id`
  (a valid ID that belongs to another patient).
- **Hold-out:** `truncated_id` (one digit short).

### E06 — coverage expired or not yet started on the date of service

- **Hop:** registration (the coverage period), observed on the claim.
- **Rule `E06_coverage_not_in_force`:** a range join of the claim's date of
  service to the patient's coverage periods for the billed payer; no covering
  period means a flag.
- **Variants:** `after_coverage_end`, `before_coverage_start`,
  `end_day_before_service` (the period ends the day before the exam).
- **Hold-out:** `gap_between_periods` (two periods with a gap, the exam in the
  gap).

### E07 — payer wrong for the date of service

- **Hop:** claim.
- **Rule `E07_wrong_payer`:** the expected primary payer from coverage on the
  date of service must equal the payer on the claim.
- **Variants:** `ffs_billed_while_ma` (Medicare fee-for-service billed while
  the resident is in a Medicare Advantage plan), `medicaid_primary_for_dual`
  (Medicaid billed as primary for a dual-eligible), `prior_payer_after_switch`
  (the payer from before a plan switch).
- **Hold-out:** `secondary_billed_as_primary`.
- **Not encoded:** Part B billing during a covered Part A stay. The code-level
  rule must be confirmed against the CMS SNF consolidated billing annual update
  first; until then the Part A stay window is carried in the data and no rule
  reads it.

### E08 — ordering-provider NPI missing or invalid

- **Hop:** order, carried to the claim (box 17b).
- **Rule `E08_ordering_npi_invalid`:** present, Luhn-valid over the 80840
  prefix, and an individual (entity type 1) in the synthetic registry.
- **Variants:** `blank`, `failed_check_digit`, `organization_npi` (a registry
  organization where an individual is required).
- **Hold-out:** `unregistered_valid_npi` (Luhn-valid, not in the registry).

### E09 — report turnaround outlier

- **Hop:** report.
- **Rule `E09_report_turnaround`:** report time minus exam time beyond the SLA
  in `config/error_rates.yaml` (`sla.report_turnaround_hours`), or negative, or
  no report at all (an anti-join of exams to reports).
- **Variants:** `beyond_sla`, `report_before_exam`, `no_report`.
- **Hold-out:** `report_at_sla_plus_one_minute` (a boundary case).

## Two reconciliation types (ruled in on 2026-10-18)

### E11 — views billed differ from views taken

- **Hop:** claim. The CPT on the exam's technical-component line.
- **Rule `E11_views_billed_vs_taken`:** the instance count of the study must
  fall inside the range of views the billed code allows
  (`data/vocab/procedures.csv`, `min_views` and `max_views`): 71046 is two
  views, 71045 is one, 73560 is one or two.
- **Changed 2026-12-06:** the rule compared the count with one number. It now
  reads a range. Five of the thirteen codes say "minimum of N views" and have no
  upper limit (73030, 73110, 73130, 73610, 73630). Three give a range (73560,
  73502, 72100). Extra images on a minimum code are not an error: the CMS NCCI
  Policy Manual, chapter 9, says a code with a stated minimum number of views
  includes any more views taken, when no fuller code exists. The view counts
  were read from the CMS file "Medicare Physician & Other Practitioners - by
  Geography and Service" (2024 release, national rows). No planted case
  stopped being an error: every plant sits on an exact or bounded code.
  `tests/test_trial_run.py` holds the negative control.
- **Variants:** `two_view_billed_one_image`, `single_view_billed_two_images`.
- **Hold-out:** `three_views_billed_two_images` (a three-view code on a
  two-image study).
- **Two misses, masked by E01 (24 months, seed 20261101):** one
  `single_view_billed_two_images` plant and one `three_views_billed_two_images`
  hold-out plant are not caught. Each sits on an exam that also carries an E01
  plant: its study is filed under another accession. E11 reads a claim line
  only when a study is linked to the line's order, so it does not check these
  two lines. They are caught once E01 is fixed. The corrections stage re-links
  the study, E11 then checks the line, and it flags both.
  `reports/trial-run.md` lists them as uncovered flags. The rule is not changed
  for this, and the two misses stay in the recall table.

### E12 — transport line inconsistent with the stop

- **Hop:** claim. The R0070/R0075 line for a trip.
- **Rule `E12_transport_vs_stop`:** group the exams by trip; one patient means
  R0070; more than one means R0075 with the modifier for the count (UN 2, UP 3,
  UQ 4, UR 5, US 6 or more); a transport line on a trip with no exam is a flag
  (Medicare Claims Processing Manual, ch. 13, §90.3.4).
- **Variants:** `r0075_single_patient`, `r0070_multi_patient`,
  `transport_without_exam`.
- **Hold-out:** `modifier_count_mismatch` (R0075 with UP at a two-patient stop).

## Three types from public records (added 2026-12-06)

These three are scored in their own table until they have run once. They are
not in the core recall table. They are planted last, on records no earlier
plant touched, so the counts of the eleven types above do not move.

### E13 — order not accepted

- **Hop:** order. The supplier answers each order with an order response:
  ORI^O24 in v2.8 (the answer to OMI^O23) and ORR^O02 in v2.5.1 (the general
  order response). ORC-1 carries the answer from HL7 table 0119: `OK`, order
  accepted, or `UA`, unable to accept.
- **Rule `E13_order_not_accepted`:** flag a new order that has no answer at
  all. Flag an order answered `UA` when no accepted order for the same resident
  and the same exam follows inside the service level
  (`sla.order_service_level_hours` in `config/error_rates.yaml`).
- **Why it costs:** nobody at the facility can see that the supplier is not
  coming. The exam is late or never done.
- **Variants:** `declined_no_replacement`, `no_answer`.
- **Hold-out:** `replaced_after_service_level` (declined; the same exam was
  accepted, but only after the service level had run out).
- **Negative control:** `declined_then_accepted_in_time`. The order was
  declined, and the same exam was accepted inside the service level. The rule
  must not flag it.
- **Expected cross-flags:** E09 on every order that was not accepted,
  declined or unanswered. The order has no report. "Ordered, but no result" is
  what the facility sees. E13 names the cause. The declined order of the
  negative control has no report either, so E09 flags it and E13 does not.

### E14 — order without its condition statement

- **Hop:** order. OBR-31, reason for study.
- **Rule `E14_order_without_condition`:** flag a new order whose OBR-31 is
  blank. 42 CFR 486.106(a)(2) says the order for a portable x-ray must include
  a statement of the patient's condition that shows why a portable exam is
  needed (as amended at 84 FR 51830, 30 Sept 2019; eCFR read on 2026-12-06).
- **Variants:** `reason_absent` (the field is not sent), `reason_blank_spaces`.
- **Hold-out:** `placeholder_text` (OBR-31 says `N/A`). The rule is expected
  to miss it: the field is not blank. The miss stays in the table.
- **What a hit does not prove:** the rule checks that words are there. It does
  not read them. A statement that is present and says nothing useful passes.

### E15 — billed exam differs from the ordered exam

- **A review flag, not an error.** A hit says the claim and the order name
  different exams. A person reads the record.
- **Hop:** claim. The exam code on the technical-component line against the
  code in OBR-4 of the order.
- **Rule `E15_billed_exam_differs_from_order`:** flag a claim line whose exam
  code is not the ordered code, when no changed order (ORC-1 = `XO`) names the
  billed code.
- **Variants:** `more_views_billed_than_ordered`, `other_exam_billed`. In both,
  the images fit the billed code, so E11 is silent.
- **Hold-out:** `order_changed_original_exam_billed` (the order was changed
  to another exam, and the claim still bills the first one). The rule is
  expected to miss it: it compares the claim with the first order.
- **Negative control:** `order_changed_and_billed_as_changed`.
- **Expected cross-flags:** every E11 plant, because E11 is planted by
  changing the billed code.
- **What a hit does not prove:** it does not prove the claim is wrong. The
  practitioner may have changed the order by phone, and the change may be on
  paper. It does not prove the exam done was the wrong one. It shows only that
  the order on file and the claim disagree.

### Open: the practitioner acknowledges the result

Public citations show results that reached the facility and were not passed
to the practitioner. This flow does not model a practitioner reading and
acknowledging a result. That step lives in the facility's record system, and
no message here carries it. It is listed as open, not built.

## Cascades

A plant at the coverage grain, the claim grain or on another exam's accession
changes more than the one record its truth row names, and a rule that fires on
the others is right:

| plant | what else it reaches | rules that may fire there |
|---|---|---|
| E05, any variant | every claim line of that patient and payer now carries the bad member ID; for `other_members_id`, every claim line of the member whose ID was borrowed as well | E05 (the ID is shared by two patients) |
| E06, any variant | every claim line of that patient and payer, because the coverage period itself was shortened or split | E06 (later or earlier claims now fall outside it) |
| E07, any variant | every line of the claim, because the whole claim went to the wrong payer | E07, E05 (the member ID no longer fits the payer's scheme) |
| E01 `other_same_day_accession`, or any E01 variant whose new accession happens to be a real one | the exam that now holds an image it never took | E01, E11 (two images against one view billed) |
| E13, any variant, and its negative control | the declined or unanswered order itself, which has no report | E09 |

The injector writes a truth row for each of those records with `hop = cascade`
and no before/after of its own, carrying the error id and variant of the plant
that caused it. The scorer never counts a cascade row as planted: recall is
caught over the direct rows, hold-outs apart. Every flag a rule raises is then
one of four things, and the report has a column for each: a **plant** (caught),
a **cascade flag**, a **cross-flag** on a record planted with a different error
(the "expected cross-flags" listed per type above), or **unexplained**. The
target for the last column is zero, and `tests/test_cascade_truth.py` holds it
there.

Measured before cascades were written down (24 months, seed 20261101): E05
raised 1,134 flags on records no truth row named, E06 670, E07 197 and E11 38,
and the report called them "flags matching no plant". Every one was one of the
four mechanisms above.

## Controls

- **Clean run** (`--clean`): the injector plants nothing. Every flag is a false
  positive or a generator defect, and the count is the documented baseline in
  `reports/recall.md`.
- **Injected run:** every rule must flag at least one row; a rule that flags
  nothing fails `tests/test_audit.py`.
- **Vocabulary controls** run before any rule: every code in the procedure,
  body-part and payer vocabularies occurs in the generated data, and every
  generated code is in its vocabulary.
- **Hold-out variants** are scored separately from the variants the rules were
  written against.

## The billing review at the export grain (added 2026-12-23)

The rules above read HL7 messages, DICOM headers and claim lines from the
generated flow. The billing review reads something else: seven plain CSV files,
the way a client would export them (`docs/export-layout.md`). Its checks are
Python functions under `src/review/checks/`. They are **not** dbt tests.
`run_all.py` does not run them, so the 24-month audit and its numbers do not
change. No rule above was changed for them.

The sample month is made up: one company, one month, 180 finished exams
(`src/review/generate.py`, seeded). `src/review/sample_plan.py` plants 47
mistakes in it and keeps twelve look-alikes that no check may flag. Round 1
had 37 mistakes and eight look-alikes. Round 2 (2026-12-23) added ten
mistakes, four look-alikes, the checks E23 to E26 and the `units` column.

Record keys: an exam is keyed by its exam number, a trip by its trip number, a
bill line by its claim number and line.

### Checks that start from a rule above

Each one reads the same idea as its rule, at the export grain. The dbt rule
keeps its own variants and its own hold-out. These export checks have none of
their own yet.

| Check | Starts from | What it flags | Source |
|---|---|---|---|
| E04 | E04 | A billed exam has no order in the orders file. | 42 CFR 486.106(a): a portable x-ray is done only on the order of a physician or of a nonphysician practitioner allowed by State law. Read on 2026-12-23 at govinfo.gov (2025 edition). That section is about portable x-rays. For an ultrasound or an EKG the finding names 42 CFR 410.32(a): every diagnostic test must be ordered by the physician or practitioner who treats the patient, and a test not ordered that way is not reasonable and necessary. Read on 2026-12-23 at govinfo.gov (edition of 2025-10-01). The section does not name ultrasound or EKG. It says "other diagnostic tests", and we read that as covering both. |
| E14 | E14 | The order for a billed x-ray has an empty reason. | 42 CFR 486.106(a)(2): the order includes a statement about the patient's condition that shows why the x-ray is needed. Read on 2026-12-23 at govinfo.gov (2025 edition). |
| E09 | E09, the `no_report` part | A billed exam has no signed report. | Medicare Claims Processing Manual, chapter 13, 20.1 (Rev. 1): the interpretation includes a written report. Read on 2026-12-23. The manual says this of the reading. It does not say that the payment for the scan is lost. So the finding says "a person should check". |
| E12a | E12, `transport_without_exam` | A trip fee names a trip that is not in the trips file. | Chapter 13, 90.3.4 (Rev. 13150): no trip fee is payable unless the x-ray equipment was actually transported. Read on 2026-12-23. |
| E12b | E12, `r0070_multi_patient` | Two or more bills carry R0070 for one trip that x-rayed two or more patients. | Chapter 13, 90.3.4: one trip payment for each trip, split among all patients x-rayed. |
| E12c | E12, `modifier_count_mismatch` | The patient count on a trip fee line differs from the trip record. | Chapter 13, 90.3.4: the count is every patient x-rayed, "Medicare Parts A and B, and non-Medicare". With US, the payment is divided by six, however many patients were served. |
| E11 | E11 | The images on file do not fit the view range of the billed code. | The view ranges in `data/vocab/procedures.csv`. CMS NCCI Policy Manual, chapter 9 (edition effective 2027-01-01, read on 2026-12-23): a code with a stated minimum of views includes extra views. |
| E02 | E02 | The side modifier on the bill (LT or RT) differs from the side in the exam record. | The modifier definitions. No policy page was read for this check. The finding has no amount and says "a person should check". |

E12 is read as three checks so that one trip gives one finding. E12b comes
first: a trip it flags is not flagged again by E12c.

The count in E12b and E12c is the patients with a finished x-ray on the trip.
A patient who had only an EKG or an ultrasound on the trip is not counted.

**Bills to more than one payer (added on 2026-12-24, round 3).** The bills
of one trip can go to Medicare and to other plans. Only the Medicare bills
have a public price, so the amount covers those bills alone. A reader who
adds up every bill gets a larger number. So E12b and E12c now say it:

- "What happened?" names the payers: "2 of them went to Medicare and 1 to
  another plan."
- The next step says what the amount covers: "The amount covers the 2
  Medicare bills: $266.22 minus $88.74, twice. The other plan has no public
  price."
- When every bill went to Medicare, the finding says nothing about payers.
- The two-page summary shows a shared trip as a worked example. Under "How
  sure are we?" it now says what the amount covers too, in one sentence.
  That is where the outside reader added up the wrong number. To keep the
  summary at two pages, one line of "What we couldn't check" was made
  shorter: "Prices of other plans. Only traditional Medicare has a public
  price. The finding has no amount."

No amount changed. Only the words did.

### The money in a finding

Amounts are Medicare's public 2026 prices for Florida
(`data/billing-review/`). Only traditional Medicare has a public price. For
any other payer the finding says "No public price". A denied line has no
amount. Each finding belongs to one of three totals, or to none. The totals
are never added together.

### E16 — a trip fee or a set-up fee billed for an ultrasound or an EKG

- **File:** claims. A trip fee line (R0070, R0075) or a set-up fee line (Q0092).
- **Check `e16_fee_without_xray`:** flag a trip fee line for a patient who had
  no finished x-ray on that trip. Flag a set-up fee line whose exam is not an
  x-ray. A trip fee for a trip that is not on record belongs to E12a.
- **Sources, read on 2026-12-23:** Medicare Claims Processing Manual, chapter
  13, 90.3 (Rev. 13150): the transportation codes are for portable x-ray
  services. 90.3.4: no separate payment for the transportation of EKG
  equipment, by a portable x-ray supplier or any other entity. 90.4 (Rev. 1):
  no set-up payment for EKG services. The Medicare contractor Noridian, page
  "Portable X-Ray Suppliers Billing and Coding Guidelines" (updated 25 July
  2025): a portable x-ray supplier may bill the EKG tracing, and the
  transportation and set-up codes for the EKG equipment are not paid.
  Noridian's page on testing facilities (updated 11 July 2025): a mobile
  testing facility cannot bill R0070 or Q0092 unless it also enrolls as a
  portable x-ray supplier. The two Noridian pages were read through a web
  reader, not saved as files.
- **Variants:** `trip_fee_ekg_only_paid`, `setup_with_ultrasound_denied`,
  `trip_fee_ultrasound_denied`.
- **Money:** a paid line may have to go back. A denied line has no amount.
  The next step is to stop billing it.
- **Look-alike:** an EKG on an x-ray trip, for a patient who also had an
  x-ray. The trip fee is for the x-ray.

### E17 — a finished exam that was never billed

- **Files:** exams, reports, claims, home_invoices.
- **Check `e17_never_billed`:** flag a finished exam with a signed report when
  no bill line names the exam and no home invoice names it.
- **Source, read on 2026-12-23:** 42 CFR 424.44(a)(1), at govinfo.gov (2025
  edition): a claim must be filed no later than one calendar year after the
  date of service. The finding shows that last day. Paragraph (b) lists four
  exceptions: a mistake by Medicare or its contractor, Medicare coverage that
  started after the exam with a back date, the same with a Medicaid payment
  taken back, and a Medicare Advantage plan that took its payment back after
  the patient was moved out of the plan with a back date. So the rule text
  says "Medicare denies the claim, with a few exceptions". It does not say
  the money is lost.
- **Changed on 2026-12-23, round 2:** the check now asks whether a line for
  the exam itself is on a bill. Before, any line that named the exam counted
  as a bill, so an exam with only its set-up fee billed was missed. Now such
  an exam is a finding. Its amount is the scan only, because the fees were
  billed. The finding lists the fee lines.
- **Variants:** `xray_solo_trip`, `xray_shared_trip`, `ultrasound_both_legs`,
  `ekg`, `only_the_fees_were_billed`. The last one was this check's hold-out
  in round 1 and was missed then. The check was changed with it in mind, so
  it is an ordinary variant now and no longer a hold-out.
- **Money:** the exam's scan price. An x-ray also lost its set-up fee. It lost
  the patient's share of the trip fee too, when no trip fee was billed for
  that patient.
- **Look-alikes:** a cancelled exam with no bill. A resident on a covered
  skilled stay, with the exam invoiced to the home and no claim.
- **The words changed on 2026-12-24, round 3.** An outside reader stumbled
  over two sentences.
  - The rule text began "A finished exam with a signed report can be
    billed." That is too broad: coverage, the payer and a skilled stay all
    decide it. The sentence is out. The rule text now begins "Medicare
    takes a claim for one calendar year after the day of the exam."
  - The next step for a Medicare exam now begins with two things to check:
    that the exam wasn't billed after the day the claims file ends, and
    that the patient's coverage is right. The day comes from the settings
    of the review. Then it says what to bill, as before.
- **Not flagged here (added on 2026-12-24, round 3):** an exam whose bill
  carries a mistyped exam number. E24 names the bill and the exam in one
  finding.
- **What a hit does not prove:** the exam may have been billed after the day
  the claims file ends.

### E18 — a billed x-ray with no set-up fee, or an x-ray trip with no trip fee

- **File:** claims, with exams and trips.
- **Check `e18_fee_not_billed`:** flag a billed x-ray exam when no set-up fee
  line names it. Flag a trip that brought the x-ray machine, with at least one
  billed x-ray, when no trip fee line names the trip at all.
- **Sources, read on 2026-12-23:** Medicare Claims Processing Manual, chapter
  13, 90.4 (Rev. 1): a set-up component is paid for each radiologic procedure,
  other than retakes, on single-patient and multiple-patient trips. 90.3.4
  (Rev. 13150): a single transportation payment for each trip.
- **Changed on 2026-12-23, round 2:** the trip part now reads each x-ray
  patient on the trip, not the trip as a whole. On a shared trip, when one or
  more billed x-ray patients have no trip fee line and others have one, the
  trip is a finding. One finding for each trip, whatever the number of
  patients left out. The amount is the missing shares of the Medicare
  patients.
- **One problem, one finding:** when the trip fee lines that were billed
  carry the wrong patient count, E12b or E12c names the trip, and its next
  step says which patients had no trip fee. E18 then stays silent. E18 names
  the trip only when the count on the billed lines is right.
- **Variants:** `no_setup_fee`, `no_trip_fee`,
  `one_patient_of_two_has_no_trip_fee`. The last one was this check's
  hold-out in round 1 and was missed then. The check was changed with it in
  mind, so it is an ordinary variant now and no longer a hold-out.
- **Money:** the set-up fee, or each Medicare patient's share of the trip fee.
- **Not flagged here:** an exam that was never billed at all. That is E17, and
  E17 counts the lost fees in its own amount.

### E19 — both legs billed, one leg scanned

- **File:** claims, with exams.
- **Check `e19_both_legs_billed`:** flag a bill line with a both-legs
  ultrasound code (93970 for veins, 93925 for arteries) when the exam record
  says one leg was scanned.
- **Sources:** the code definitions, in our own words: each pair has one code
  for a complete scan of both legs and one code for a scan of one leg or a
  limited scan. The price file lists them that way (CMS Physician Fee
  Schedule, 2026, read on 2026-12-22). The CMS NCCI Policy Manual, chapters 9
  and 11 (edition effective 2027-01-01), was read on 2026-12-23. **It does not
  cover these two pairs.** So the check rests on the code definitions alone,
  and the finding says "a person should check".
- **Changed on 2026-12-23, round 2:** the check now reads the other
  direction too. When the exam record says both legs were scanned and the
  one-leg code was billed, the line is a finding. It is money the company
  could still collect: the both-legs price less the one-leg price. The
  one-leg code also covers a short scan of both legs. So the finding says "a
  person should check", and the next step is to see whether both legs had a
  full scan.
- **Not flagged:** the record itself says the one-leg code, with both legs.
  That is a short scan of both legs, billed with the right code.
- **Variants:** `vein_both_billed_one_scanned`,
  `artery_both_billed_one_scanned`, `one_leg_billed_both_scanned`. The last
  one was this check's hold-out in round 1 and was missed then. The check
  was changed with it in mind, so it is an ordinary variant now and no
  longer a hold-out.
- **Money:** the both-legs price less the one-leg price, in either direction.
- **Look-alike:** an ultrasound of one leg, billed as one leg, with the side.

### E20 — a resident on a covered skilled stay, billed to Medicare instead of the home

- **Files:** coverage, claims, home_invoices.
- **Check `e20_skilled_stay`:** flag a finished exam when the coverage file
  shows a covered skilled stay on the day of the exam and a bill line for the
  exam, its set-up or the patient's trip share went to traditional Medicare.
- **Sources, read on 2026-12-23:** Medicare Claims Processing Manual, chapter
  6, 20.1.1 (Rev. 12283): the technical component of a diagnostic radiology
  test is subject to consolidated billing, and the professional component
  stays separately billable. Chapter 13, 90.3.4 (Rev. 13150): for a patient in
  a Part A stay, the transportation and set-up costs are subject to
  consolidated billing and not separately billable to Part B. 42 CFR
  411.15(p), at govinfo.gov (2025 edition).
- **Variants:** `xray_billed_to_medicare`, `ultrasound_billed_to_medicare`.
- **Money:** everything billed to Medicare for the exam: the scan, the set-up
  and the patient's share of the trip.
- **Look-alikes:** a resident on a covered skilled stay, with the exam
  invoiced to the home and no claim. A shared trip that was split correctly,
  with a skilled-stay resident in the count.
- **This closes part of an open point.** The catalog says under E07 that no
  rule reads the Part A stay window. That is still true of the dbt rules. E20
  reads the window at the export grain only.
- **What a hit does not prove:** the stay dates come from the client's
  coverage file. They may be wrong. A person checks them with the home.

### E21 — the whole exam billed, when the outside group did the reading

- **File:** claims, with reports.
- **Check `e21_whole_exam_billed`:** the company bills the scan only. Flag an
  x-ray or ultrasound bill line with no TC modifier. Flag an EKG billed as
  93000 (tracing and reading) in place of 93005 (tracing only).
- **Sources, read on 2026-12-23:** Medicare Claims Processing Manual, chapter
  13, 20.1 (Rev. 1): the professional component is the interpretation, with a
  written report. 90.1 and 90.2 (Rev. 1): the professional and the technical
  component of a portable x-ray supplier's service are each paid on their own
  basis.
- **Variants:** `xray_whole_exam`, `ultrasound_whole_exam`.
- **Money:** the whole-exam price less the scan-only price.
- **What the review needs to know first:** that the company does not do the
  reading. A company that reads its own exams may bill the whole exam.

### E22 — an ultrasound billed under the x-ray supplier number

- **File:** claims.
- **Check `e22_wrong_supplier_number`:** flag an ultrasound bill line whose
  supplier number is the company's portable x-ray supplier number.
- **Sources, read on 2026-12-23:** Medicare Benefit Policy Manual, chapter 15,
  80.4.3 (Rev. 71): the portable x-ray benefit covers skeletal, chest and
  abdominal films, and some mammograms. 80.4.5 (Rev. 1): an EKG tracing by a
  portable x-ray supplier may be covered. Ultrasound is not in that scope.
  42 CFR 410.33, at govinfo.gov (2025 edition): a testing facility enrolls for
  the tests it furnishes ((g)(16)).
- **Variant:** `ultrasound_under_xray_number_denied`.
- **Money:** a denied line can still be billed under the testing facility
  number, so it counts as money the company could still collect. A paid line
  may have to go back.
- **What the review needs to know first:** which supplier number is which.

### E23 — billed twice (added 2026-12-23, round 2)

- **Files:** claims, with exams and trips.
- **Check, in two parts, so that each finding sits in its group:**
  - `e23a_exam_billed_twice` (group 4): a finished exam is on two or more
    paid bill lines, or on one paid line with 2 or more units.
  - `e23b_fee_billed_twice` (group 2): one patient has two or more paid trip
    fees for one trip. Or a patient's day has more paid set-up units than
    x-ray exams.
- **Source, read on 2026-12-23:** Medicare Claims Processing Manual, chapter
  1, 120.1 (Rev. 2678) and 120.2 (Rev. 4201). 120.1: exact duplicate claims
  and claim lines are denied or rejected by the system, unless a modifier
  says otherwise. 120.2 B: for a supplier, an exact duplicate is a line that
  matches another on the patient's Medicare number, the provider number, the
  dates of service, the type of service, the procedure code, the place of
  service and the billed amount. Our files don't hold all of those fields. So
  the check reads the exam number: two paid lines for one exam record. For
  the fees it reads chapter 13, 90.3.4 (one trip payment for each trip) and
  90.4 (a set-up for each radiologic procedure).
- **What is not a duplicate:**
  - A second real exam on the same day. It has its own exam number.
  - A line for the scan (TC) and a line for the reading (26) of one exam.
    They are two halves. E21 reads who may bill the reading.
  - Lines for the left and for the right side.
  - A denied second line. Nothing was paid twice.
  - Two set-up fees for two x-ray exams of one patient, or one set-up line
    with 2 units for them.
- **Modifier 76 or 77 on the extra line:** the line says the exam was
  repeated, and the record shows one exam. The finding says "a person should
  check". Without that modifier it says "clear from the records".
- **One problem, one finding:**
  - A whole claim that was sent twice is one finding, in the first part.
    When the exam itself was paid twice, the finding takes every extra line
    with it: the second set-up fee, and the patient's second trip fee for
    that trip. It lists those lines and counts them in the amount.
  - The second part speaks only when the exam itself is not billed twice: a
    second trip fee or a second set-up fee by itself.
  - **Changed on 2026-12-24, round 3.** Before, a trip fee paid twice was
    always its own finding, so a whole claim sent twice gave two findings.
    The owner of the review ruled: one problem, one finding.
  - An exam that was cancelled, or that is not in the exams file, is named
    by E24, not here.
  - A set-up fee that names an ultrasound or an EKG is named by E16. A set-up
    fee that names an x-ray exam is counted here.
  - A trip fee for a patient with no x-ray on the trip is named by E16. A
    trip fee for a trip that is not on record is named by E12a.
- **Variants:** `xray_on_a_second_claim`, `ultrasound_twice_on_one_claim`,
  `two_trip_fees_one_patient`, `two_setup_fees_one_xray`. In tests only:
  `whole_claim_sent_twice`, `whole_claim_with_trip_fee_sent_twice`,
  `paid_by_medicare_and_a_plan`,
  `one_setup_line_of_two_units_one_xray`, and
  `second_setup_names_the_xray`. The last one was the hold-out of E16 in
  round 1 and was missed then. This check was written with it in mind, so it
  is an ordinary variant, not a hold-out.
- **Money:** may have to go back. The amount is the extra line, at
  Medicare's price.
- **Medicare and another plan both paid (changed on 2026-12-24, round 3).**
  One of the two payments has to go back, and the files don't say which.
  The finding shows what Medicare paid for the exam, and its next step
  says: "Medicare and the plan both paid for this exam. One of the two has
  to go back. If it is Medicare's, this is the amount." Before, the finding
  had no amount when the later line was the plan's. When no paid line went
  to Medicare, the finding still has no amount.
- **Look-alikes:** a second chest x-ray on the same day, with its own order,
  its own exam number and modifier 76. Two x-rays for one patient on one
  trip, with two set-up fees and one trip fee. Two x-rays for one patient,
  with one set-up line of 2 units.
- **What a hit does not prove:** the company may have sent the money back
  already. The files don't show refunds.

### E24 — billed and not done (added 2026-12-23, round 2)

- **Files:** claims, with exams.
- **Check `e24_billed_not_done`:** flag a bill line for an exam or a set-up
  when the exam record says the exam was cancelled. Flag it too when the
  exams file has no exam with that number, or when the line names no exam.
  One finding for each exam.
- **Sources, read on 2026-12-23:** 42 CFR 424.5(a), at govinfo.gov (edition
  of 2025-10-01): as a basis for payment, the services must have been
  furnished by a qualified supplier, and the supplier must give enough
  information to decide whether payment is due. The section has no sentence
  that says, in those words, that Medicare pays only for services that were
  done. CMS NCCI Policy Manual, chapters 9 and 11 (edition effective
  2027-01-01): a code is reported only if all services it describes were
  performed.
- **How sure:** a cancelled exam is "clear from the records". An exam that
  is not in the file is "a person should check": the number may be mistyped.
- **Money:** may have to go back. The amount is every line paid for the
  exam: the exam line and its set-up. It includes the patient's trip fee
  when the patient had no finished x-ray on that trip. A denied bill has no
  amount and is in no total.
- **One problem, one finding:**
  - E16 would name that trip fee as a fee with no x-ray. It stays silent
    when the patient's only x-ray on the trip was cancelled and billed. E24
    names it.
  - E23 reads finished exams only. A cancelled exam that was billed twice is
    one finding, here.
  - **A mistyped exam number is one finding (changed on 2026-12-24, round
    3).** A bill line names an exam that is not in the exams file. A
    finished exam with no bill line and no home invoice fits it: the same
    patient, the same day and the same code. Then the check gives one
    finding that names both numbers. It has no amount and is in no total,
    and it says "a person should check". E17 says nothing about that exam.
    Before, this gave two findings: this one with an amount, and E17 for
    the right exam. The owner of the review ruled: one problem, one finding.
  - The fit must be exact, and only one exam may fit. If the patient, the
    day or the code differs, or two exams fit, the bill and the exam stay
    two findings, as before. The next step of this finding says the number
    may be mistyped.
  - A bill line that names no exam at all is not matched this way. It is
    listed as before.
- **Variants:** `cancelled_exam_billed`. In tests only: `exam_not_in_file`
  and `exam_number_mistyped`.
- **Look-alike:** a cancelled exam with no bill.

### E25 — the order is dated after the exam (added 2026-12-23, round 2)

- **Files:** orders, exams, claims.
- **Check `e25_order_after_exam`:** read the dated order rows for a billed
  exam that were not cancelled. A replaced order counts.
  - No order is dated on or before the day of the exam: a finding.
  - Otherwise take the last order dated on or before the day of the exam.
    If it names the same exam and the same side as the exam record, and
    gives a reason, there is no finding. That holds even if a later order
    replaced it.
  - If it doesn't, and an order that names the same exam and side is dated
    after the exam, that is one finding.
- **Changed on 2026-12-24, round 3.** Before, the check looked at the
  earliest order only, and asked nothing about what that order said. So an
  early order for another exam hid a late order for the exam that was done.
  The owner of the review ruled on this after sealed case 6. The line
  "every order is dated after the exam" stays a finding, as before.
- **"The same exam"** is the same code, or another number of views of the
  same body part, or one leg and both legs of the same leg scan
  (`Prices.same_exam`). Views and legs belong to E11 and E19.
- **Sources, read on 2026-12-23:** 42 CFR 486.106(a), at govinfo.gov: a
  portable x-ray is "performed only on the order" of a physician or
  practitioner. 42 CFR 410.32(a): every diagnostic test must be ordered by
  the practitioner who treats the patient. Neither section says in words
  that the order is dated before the test. We read "performed on the order"
  that way. Medicare Benefit Policy Manual, chapter 15, 80.6.1 (Rev. 94): an
  order may be a phone call, and then both the practitioner's office and the
  testing facility must note the call in their records.
- **How sure:** "a person should check". A phone order may have been written
  down later.
- **Money:** at risk. The amount is what was billed for the exam.
- **Not flagged here:** an exam with no order at all (E04). An order with no
  date. An exam that was not billed.
- **Variant:** `order_dated_after_xray`. In tests only:
  `early_order_for_another_exam` (a finding) and
  `early_order_replaced_after_exam` (no finding).
- **Look-alikes:** an order written on the day of the exam. An order that
  the practitioner changed, with a claim that matches the change.

### E26 — a different exam was billed (added 2026-12-23, round 2)

- **Files:** claims, with exams.
- **Check `e26_different_exam_billed`:** flag an exam line when its code is
  for another body part, or another kind of exam, than the exam record
  shows.
- **Source, read on 2026-12-23:** CMS NCCI Policy Manual, chapter 9 and
  chapter 11, introduction (edition effective 2027-01-01): report the code
  that describes the procedure performed, as specifically as possible.
- **One problem, one finding.** Two codes for the same exam are not E26:
  - the number of views of one body part (chest one or two views, knee) is
    E11. E11 now reads a line only when its code is for the same exam as the
    record, so a different body part is not listed twice.
  - one leg or both legs, veins with veins and arteries with arteries, is
    E19.
  - the EKG tracing, reading and whole-exam codes are E21.
  - the side (left or right) is E02.
- **How sure:** "a person should check". The bill may be right and the exam
  record wrong.
- **Money:** the difference between the two Medicare prices. If the billed
  code pays more, it may have to go back. If it pays less, the company could
  still collect it. With no difference, or with a code that is not in the
  price file, the finding has no amount and is in no total.
- **Variant:** `ankle_billed_as_foot`. In tests only: `chest_billed_as_hip`.

### The fixed words of the sample (changed on 2026-12-24, round 3)

An outside reader checked the two-page summary on 23 December 2026. Four
fixed texts changed after that. They are in `src/review/content.py`, and the
summary and the workbook both read them from there.

- **The price note.** "These are full Medicare prices. After the yearly
  deductible, Medicare pays 80%. The patient or a second plan owes the rest.
  So money that goes back may go to more than one payer." Before, it said
  "Medicare pays 80%" with no word about the deductible.
- **What a real review needs.** "A real review needs seven exports for one
  month: orders, exams with the number of images, trips, reports, coverage,
  home invoices, and claims with what each insurer decided and allowed for
  every line. The billing system or the insurer's payment file has that
  last part. It also needs a signed agreement before any file moves."
  Before, it listed the seven files by name only. The layout itself did not
  change (`docs/export-layout.md`).
- **The legal note.** "Our findings may show that an insurer paid you too
  much. If so, you may have a legal duty to report it and return the money
  by a set deadline. We don't give legal advice. Talk to your billing
  manager and your lawyer about any finding." Before, it said "a payer was
  overpaid" and named the lawyer only.
- **A total with findings that have no price.** "$1,318.03 in 9 of 11
  findings. The other 2 have no public price." Before, it said "$1,318.03
  in 11 findings (2 with no public price)", and a reader could take the
  amount for all eleven. `total_line` and the adding-up script
  (`scripts/check_sample_workbook.py`) changed together. The script still
  shares no code with the build.

### Units on a bill line (added 2026-12-23, round 2)

`claims.csv` has a `units` column. Empty means 1. Real claim files carry it.

- **E18 changed with it.** The set-up fee is counted for one patient on one
  day, not for one exam. A set-up line with 2 units covers two x-ray exams of
  that patient on that day. Before this change E18 would have flagged the
  second exam, which is a false alarm. Now it adds the units of the day's
  set-up lines, and lists a billed x-ray with no set-up line of its own only
  when the day is short.
- **The price of a line** is the price of one unit, times the units.
- **Look-alike:** two x-rays for one patient, with one set-up line of 2 units.

### Hold-outs of E16 to E22 (added after the checks were frozen)

One hold-out for each new check. Each was written after its check was frozen.
No check was changed for its hold-out. They are planted in tests only
(`tests/test_review_holdouts.py`), never in the sample. A miss stays in the
table.

**Round 2, 2026-12-23.** The table below is the round-1 result, and it stays
as it was scored: three caught, four missed. In round 2 the four misses were
closed. E17, E18 and E19 were changed, and the new check E23 finds the
second set-up fee that E16 missed. Those four cases are **ordinary tests
now, not hold-outs**, because the checks changed with them in mind. A case
that a check was built for can't measure that check. E20, E21 and E22 were
not changed, so their three hold-outs are still hold-outs. The cases that
measure the round-2 checks are the sealed cases, further down.

| Check | Hold-out | What it plants | Result |
|---|---|---|---|
| E16 | `second_setup_names_the_xray` | A patient had one x-ray and one EKG. Two set-up fees were billed. Both name the x-ray exam. | **Missed.** The check asks if the exam on a set-up line is an x-ray. It does not count set-up lines for one exam. |
| E17 | `only_the_setup_fee_was_billed` | The exam line was never billed. Its set-up fee was. | **Missed.** A bill line names the exam, so the check sees a bill. |
| E18 | `one_patient_of_two_has_no_trip_fee` | Two x-ray patients shared a trip. One bill carries its trip share. The other has none. | **Missed.** The check asks if the trip has any trip fee line. |
| E19 | `one_leg_billed_both_scanned` | Both legs were scanned. The one-leg code was billed. | **Missed.** The check reads the both-legs codes only. |
| E20 | `billed_to_medicare_and_invoiced` | The exam was invoiced to the home and also billed to Medicare. | Caught. |
| E21 | `reading_only_modifier` | The line carries modifier 26 (reading only) in place of TC. | Caught. The finding has no amount. |
| E22 | `under_xray_number_and_paid` | The ultrasound went out under the x-ray supplier number and was paid. | Caught. |
| E27 | `order_changed_on_the_exam_day_to_the_other_side` | Added on 2026-12-27, after E27 was frozen. The order was changed on the day of the exam. The order in force names the other side. The replaced row has the same date. | Caught. Scored once, on one made-up month. |
| E29 | `the_only_bill_for_the_named_exam_was_denied` | Added on 2026-12-28, after E29 was frozen. A rule of the client names the exam as never billed. Its only bill was denied. | Caught. Scored once, on one made-up month. |

Three of seven are caught. The same person wrote the checks and the
hold-outs on the same day, so this split shows the kind of gap each check
has. It is not an independent recall figure. The four misses are listed in
the sample under "What we couldn't check".

### The sealed cases of round 2 (opened 2026-12-23, after the checks were frozen)

Twelve cases were written by a separate AI agent that did not write the checks
of round 2.
The file stayed closed until Steps 1 to 4 were committed and pushed, with CI
green, at commit `04440ed`. After that commit no check was changed. Each case
is planted alone in a clean month, in tests only
(`tests/test_review_sealed.py`), never in the sample. Nothing was tuned to
them. A miss stays in the table.

"Found" means exactly one finding, from the check that should name the case.
"No finding" is right for the three cases that should give none. For those
three, the test also changes the case by one step into a real mistake, and
that must give a finding. So a quiet result is not an empty planting.

| No. | The case | Should give | Result |
|---|---|---|---|
| 1 | One x-ray billed to Medicare and to a Medicare Advantage plan, on two claims, both paid | One finding: billed twice | Found (E23a). No amount: the extra line is the plan's, and a plan has no public price |
| 2 | One ultrasound on two claims: the first denied, the second paid | No finding | No finding |
| 3 | Two x-rays, one patient, one trip, two claims, each with a one-patient trip fee | One finding: a second trip fee. One trip fee | Found (E23b), $266.22 |
| 4 | A paid chest x-ray with set-up names an exam number that isn't in the exams file | One finding: billed, no record | Found (E24), a person should check |
| 5 | A cancelled x-ray, not billed. Its trip fee was billed and paid. No other x-ray on the trip | One finding: a trip fee with no x-ray | Found (E16), $266.22 |
| 6 | Two orders: the first dated before the exam and replaced, the one in force dated two days after | One finding: the order is dated after the exam | **Missed.** E25 reads the earliest order that was not cancelled. The replaced order is dated before the exam, so E25 says nothing |
| 7 | The record is a two-view chest x-ray. The bill says abdomen, one view | One finding, for a different exam. None about views | Found (E26). E11 says nothing |
| 8 | Two x-rays, one patient, one trip. One billed with set-up and trip fee. The other never billed | One finding: the scan and one set-up fee, no trip fee | Found (E17), scan and set-up |
| 9 | Three Medicare patients on one trip. One bill has its third of the trip fee. Two have none | One finding for the trip: two thirds of the trip fee | Found (E18), $177.48 |
| 10 | Two x-ray patients on one trip. One is on a covered skilled stay and was invoiced to the home. The other has the half share | No finding | No finding |
| 11 | Both legs had an artery scan. The one-leg code was billed and denied | One finding, with no amount | Found (E19), no amount |
| 12 | An exam the day after a covered skilled stay ended, billed to Medicare | No finding | No finding |

The score: of nine cases that should give a finding, eight were found and one
was missed. Of three cases that should give none, three gave none. There was
no false alarm. All twelve could be planted in this layout.

In round 2 the miss was listed in the workbook under "What we couldn't
check", and E25 was not changed for it.

**Round 3, 2026-12-24.** The table above is the record of round 2. It stays
as it was scored and is not scored again. The owner of the review then ruled
on case 6, and E25 changed (see E25). By the new rule, case 6 as it is
planted still gives no finding: its first order is dated before the exam,
names the same exam and side, and has a reason. A late order gives a finding
only when no order on or before the exam covers the exam that was done. The
line about a late order is out of "What we couldn't check".

The owner also ruled on case 1. It is still one finding from E23a. It now
shows the Medicare amount, with a note that one of the two payments has to
go back (see E23). The row in the table keeps its round-2 words.

### A code that is not in our price list (added 2026-12-25)

Before, the review stopped with an error when a bill or an exam had a code
that our price list does not hold. Now it goes on.

- E11, E17, E19 and E21 use a price directly. With such a code, the finding
  is still listed. Its amount is empty and it says "No public price". It
  counts in "with no public price" under its total.
- The file check writes a note that names the codes.
- A price list with no price for the set-up fee or the trip fee is a fault on
  our side. The run stops and says so.

Nothing changes for a code that is in the price list. The sample month gives
the same 47 findings and the same three amounts.

### E12b, E12c, E16, E18 and E23b with a code that is not in our price list (changed 2026-12-25, round 2)

These five checks need to know whether an exam was an x-ray. They read that
from our price list. For a code that the list does not hold, they read "not an
x-ray". That was a guess, and it was wrong.

What it did: with one common chest x-ray code taken out of our price list, the
sample month gave 109 findings in place of 47. E16 said 54 times that a fee
was billed with no x-ray, and E12c said 18 times that the patient count was
wrong. None of that was true. On a second month E18 also named one trip
wrongly. The run ended as "done, with notes". The new
question about too many findings of one kind showed it.

Now:

- E16 lists no fee for a patient whose exam on that trip has such a code, and
  no set-up fee for such an exam.
- E12b, E12c and the trip part of E18 do not read a trip that holds an exam
  with such a code. The number of x-ray patients on it can't be counted.
- The count of set-up fees (E18, E23b) leaves out a patient's day that has an
  exam with such a code.
- The note of the file check still names the codes.

So a finding of these checks may be missing for such an exam. No untrue one
is made. Nothing changes for a code that is in the price list. The sample
month gives the same 47 findings and the same three amounts.

### Look-ups by number (changed 2026-12-25)

The checks now find an exam, a trip, an order or a bill line through an
index, not through the whole list. No rule changed. On the sample month
copied five times (900 exams) the findings are the same as before, in every
field. 20,160 exams take under a minute on the Windows PC.

### A charge below Medicare's price: "Your price list" (added 2026-12-27, round 4)

This is not a rule about one bill. It is a look at the company's own price
list, so it has no E number and its own place in the report.

- **The rule:** Medicare pays the lower of the company's charge and its own
  price.
- **Source, read on 2026-12-27:** Medicare Claims Processing Manual, chapter
  13, section 10.1 (Rev. 1, 10-01-03): "Payment is the lower of the charge
  or the Medicare physician fee schedule amount." 42 CFR 414.21 was asked
  for on the same day. The eCFR site refused the request, so the regulation
  was not read here. The manual is the source of this check.
- **Files:** claims. The column `charged_amount` is optional. A file without
  it is a good file. Then "What we couldn't check" says so.
- **What is read:** a line of traditional Medicare that was paid, has a
  charge, and has a price on our list for its day and its place. A line with
  two units is held against two prices. A shared trip is held against its
  share.
- **One row for each code and area**, not one for each line: the code, how
  many lines, the lowest and the highest charge, Medicare's price, and the
  difference for the month.
- **Money:** the difference is in none of the three totals. The report says:
  "This is what your charge left out in this month. It doesn't say that a
  past bill can be changed."
- **Silent for:** a denied line, another payer, a charge equal to the price.
- **Tested on a second made-up month** (seed 12), in
  `tests/test_charge_below_price.py`. The sample month has no charges. It
  keeps its 47 findings and its three amounts, and gains one line under
  "What we couldn't check".

### A month with no finding (fixed 2026-12-27, round 4)

The two-page summary took three example findings of three fixed kinds. A
month with none of a kind ended as "our side failed". A clean month was such
a month. Now the summary shows the examples that the month has, and a month
with no finding says so. The sample's summary is the same, byte for byte.

### E27 — the exam record doesn't match the order (added 2026-12-27, round 4)

This text was written before the check.

- **Files:** orders, with exams.
- **Check `e27_exam_not_as_ordered`:** for every finished exam, compare the
  order in force on the day of the exam with the exam record. Flag the exam
  when the order names another side, or another body part or kind of exam.
  One finding for one exam.
- **We read records, never pictures.** Nothing in this check opens an image.
  Software that analyzes a medical image is treated as a device by the FDA.
  This check compares two rows of text.
- **Sources, read on 2026-12-27:** Medicare Benefit Policy Manual, chapter
  15, section 80.6.1 (Rev. 94): an order is the treating practitioner's
  request for a test, in writing, by phone or by electronic mail. Section
  80.6.2 (Rev. 80): a different test is not done until a new order has come.
  Section 80.6.4 (Rev. 80): the reading physician may correct an order with
  a clear and obvious mistake, and the manual's own example is an x-ray of
  the wrong foot. That physician notes it in the report. 42 CFR 410.32(a)
  and 486.106(a) were asked for on the same day. The eCFR site refused, so
  they were not read again here. Round 2 read them on 2026-12-23 for E25.
- **What a finding says:** two records don't agree. It never says that the
  wrong side was x-rayed. Section 80.6.4 shows why: the order itself may be
  the record with the mistake.
- **The order in force on the day of the exam:** the last order row dated on
  or before that day that was not cancelled. A row that was replaced later
  still counts for its own days. If the order in force has no date, it is
  the one compared.
- **Silent for:**
  - an order for both sides. It covers an exam of either side. (Changed in
    round 5: see "The side, for every kind of exam", point 4.)
  - an order that was changed before the exam, when the row in force fits.
  - another number of views of the same body part (`same_exam`). Section
    80.6.4 leaves the number of views to the reading physician.
  - an exam with no side in its record, such as a chest.
  - an exam with no order at all. E04 names it.
  - an exam whose fitting order is dated after it. E25 names it.
- **An order with no side** for an exam whose record names one: no finding.
  The file check gives a note with the count (`NOTE-ORDER-NO-SIDE`).
- **How sure:** "a person should check".
- **Money:** none. No source we read gives an amount for a record that
  disagrees. The finding is in no total, as in E02.
- **Next step:** look at the side on the images (the side marker of an
  x-ray, the side typed on an ultrasound; changed in round 5), then correct the
  record that is wrong. Nobody changes the date on an order.
- **A code that is not in our price list** (changed on the same day, after
  the first run of an outside test): the first text said the check stays
  silent for such a code. The outside test planted orders for another body
  part, and 40 of 72 used a code that our list doesn't hold. All 40 were
  missed. Now the check gives a finding when the two codes differ. It says
  that the code is not in our list, and that nothing is wrong if it is the
  same body part with another number of views. So this is the one place
  where "another number of views" may still give a finding.
- **Not checked** in round 4, **checked since round 5:** an order for both
  sides when only one side was done.
- **Variants:** `order_names_other_side`,
  `order_names_another_body_part`. Both are in tests only. The sample month
  has neither.
- **Hold-out:** `order_changed_on_the_exam_day_to_the_other_side`, written
  after the check was frozen. It was caught. See the hold-out table.

### E28 — the side in the report doesn't match the exam record (added 2026-12-27, round 4)

This text was written before the check.

- **Files:** reports, with exams. The column `side` of reports.csv is
  optional. A file without it is a good file. Then "What we couldn't check"
  says so.
- **Check `e28_report_side`:** flag a finished exam when its report names a
  side and the exam record names another. One finding for one exam. A report
  or an exam record with no side is not compared.
- **Source:** none. No outside rule was read for this check. It compares two
  of the company's own records. So its rule in the rulebook stays a draft.
- **How sure:** "a person should check". **Money:** none.
- **We read records, never pictures.** The column holds a word: left, right
  or both.

### One finding for one exam, also when the exam was billed twice (changed 2026-12-27, round 4)

E02, E11, E19, E21, E22 and E26 read each bill line of an exam. When an exam was
billed twice and both bills carried the same second mistake, each of these
checks listed the exam twice. The run then ended as "files not usable",
reason `FINDING-TWICE`, and the month got no report. An outside test found
it: 14 of 17 such cases ended that way.

Now each of these checks gives one finding for the exam and lists every bill
line that carries the mistake. The amount is the amount of the first such
line that has one. The second bill's payment is not added: E23a already
lists it as paid twice. `FINDING-TWICE` stays. It still stops a run if a
check lists one thing twice for any other reason.

No rule changed. The sample month gives the same 47 findings and the same
three amounts.

### The client's own rules (added 2026-12-28, round 5)

This text was written before the code.

A client may tell us two things in `rules.csv`, a file in the client's own
folder: `rule,what,value,why,who,when`.

- `never-billed`: exams that the client doesn't bill on purpose. `what` is
  `exam`, `home` or `code`. E17 and E18 stay silent for these exams.
- `leave-out`: a home, a payer or a code that this review doesn't look at.
  No check lists a finding for these exams.

What holds for both:

- **Nothing is left out silently.** The summary and the workbook name each
  rule in the client's words, with the number of exams.
- A rule that fits no exam of the month is a note. Rules that take out more
  than one finished exam in ten are a question.
- **A rule never hides a finding that was shown before.** The run keeps a
  list of the findings of each report. A finding of that list stays in the
  next report, with the client's reason, name and day. Its amount stays in
  its total.
- A word in the file that is not ours stops the run, as our side. The text
  names the line.
- The checks read every record as before. A rule takes findings out. It
  takes no record out, so a trip that is shared with a left-out patient is
  still counted with that patient.

No check changed. The sample month has no `rules.csv` and gives the same 47
findings and the same three amounts.

### E29 — a bill for an exam that the client never bills (added 2026-12-28, round 5)

This text was written before the check.

- **Files:** exams, claims, and the client's `rules.csv`.
- **Check `e29_billed_against_your_rule`:** flag an exam that a rule
  `never-billed` names, by its number, its home or its code, when a bill
  line names that exam. One finding for one exam. It says: "You told us that
  you never bill this exam. There is a bill."
- **Source:** none. The rule is the client's own. So its rule in the
  rulebook stays a draft.
- **How sure:** "a person should check". Either the bill is a mistake, or
  the rule is too wide. **Money:** none. We don't know why the client never
  bills the exam, so we can't say that the payment has to go back.
- Without a rule `never-billed` the check reads nothing.

### The side, for every kind of exam (changed 2026-12-28, round 5)

This text was written before the code. Each point below is one change and
one commit.

**Which codes have a side.** The table of codes says it, not a check:
`data/billing-review/exam-codes.csv`, one line for each code of our price
lists. The column `side` holds one of four words. `left-or-right`: the body
part is on one side, so a record names left, right or both. `one` and
`both`: the code itself says one leg or both legs. `none`: the exam has no
side, such as a chest x-ray, a back x-ray, a belly, a heart or a kidney
ultrasound, and an EKG. A code that is not in the table is compared as
before. Source: the body part in each code's plain words. Medicare's own
mark for it, the bilateral indicator of the fee schedule file, was not read.

1. **E27 and E28 leave the side out for an exam that has none.** An order
   that says left and an exam record that says right, for a chest x-ray, was
   a finding. A side on such an exam means nothing, so it is not compared.
   The file check counts these rows in one note,
   `NOTE-SIDE-ON-EXAM-WITH-NONE`. E02 is not changed: it reads the bill.
2. **The right words for each kind.** E27 and E28 said "Look at the side
   marker on the image." That fits an x-ray, where the marker is a lead
   letter. For an ultrasound they now say "Look at the side typed on the
   images." For every other kind: "Look at the side on the images."
3. **One problem, one finding: E02 and E27.** When the order and the bill
   name the same side and only the exam record names the other, both checks
   listed the exam. Now E27 gives one finding: "The order and the bill name
   the left side. Only the exam record names the right side." E02 stays
   silent for that exam. When the bill alone is different, E02 stays as it
   was.
4. **E27: an order for both sides, and one side was done.** Before, an order
   for both sides covered an exam of either side. Now it is a finding when no
   other finished exam of that patient covers the second side: "The order is
   for both sides. The records show the left side only." The other exam must
   be for the same body part, under the same order or on the same day, and
   name the other side or both. The same holds when the code changes with the
   side: both legs ordered (93970 or 93925), one leg done (93971 or 93926).
   An order for both sides with one exam for each side stays silent. The
   planted case `order_for_both_sides` of E27 expected no finding. It now
   expects one, and a new look-alike has an exam for each side.
5. **A bill that names no side is a note, not a finding.** The exam record
   says left or right, and no line of the bill for that exam does. The file
   check counts these exams in one note, `NOTE-BILL-NO-SIDE`: "12 bills for
   one hand, hip or leg don't name the side." No amount changes. None of the
   sources we read asks for LT or RT on these codes, so this is not a
   finding.

We read records, never pictures. Nothing here opens an image.

### The client's own exam names (added 2026-12-28, round 5)

Made-up data only. Some systems write an exam name or a local code where we
expect a billing code. A word list could not solve that. The client's folder
may now hold `codes.csv`, with the columns `theirs`, `code`, `side`, `who`
and `when`.

- **Where it counts:** in orders.csv (exam_ordered), in exams.csv
  (exam_done) and in claims.csv (code).
- **Read:** a name that stands in the list, letter for letter. Capitals
  don't count. A note says how many rows were read from the list.
- **Never guessed:** a name that is not in the list is a question. It says
  how many rows hold the name. A name that differs by one letter from a
  listed name is a question too.
- **The side in a name:** the list may give the side that a name says. It is
  used when the column side is empty. When the column holds another side, it
  is a question with the count of rows.
- **The answer:** `python -m review.answer` stores a name with its code, with
  who answered and the day.
- **A line we can't read** is our side. The run stops and names the line.
- No check changed. The checks get billing codes, as before.

### A test on known exams, and the page of what we agreed (added 2026-12-28, round 5)

Made-up data only. No check changed for these two.

- **`known.csv`:** exams that the client knows, each with `right` or
  `wrong`. `python -m review.known` compares them with the findings and
  writes one page: four counts, then one line for each exam where we differ,
  with our reason. "We found something" means that a finding names the exam.
  A finding about a whole trip names no exam. An exam that is not in the
  files is listed and not counted. The report is not changed. The summary
  gets one sentence, and none without the file.
- **`python -m review.agreed`:** one page in six parts, from five files of
  the client's folder. When the client has more than five words, a second
  page lists every one. A wish from `wishes.csv` is never dropped.
- **The setting `first`** sorts only the list in the workbook: `amount`,
  `home`, `kind` or `date`. Each finding keeps its number. The findings and
  the totals are the same in every order.
- **The client's yes** is stored in `agreed.csv` with a fingerprint of the
  five files. When one of them changes, the next run asks first. A new yes
  lets it go on. A client's folder with no yes works as before, and the tab
  "This run" of the workbook says so.

### Three rules of the rulebook are active (changed 2026-12-28)

Made-up data only. No check changed, and no finding moved.

- **E14 (PXR-007) and E04 (PXR-013):** 42 CFR 486.106(a) and 410.32(a) were
  read on 28 December 2026 in the government's yearly edition of 1 October
  2025, at govinfo.gov. The text says what the two rules say. Both are active.
- **E12b (PXR-001):** section 90.3.4 of the Claims Processing Manual, chapter
  13, was read again. The two cases for the rule's narrowed text are right.
  The rule is active. Its first case stays wrong in the score.
- **E17 (PXR-017) and the charge below the price (PXR-022):** each has a
  second source, 42 CFR 424.44(a)(1) and 42 CFR 414.21.
- **The gate:** an active rule has both cases for its current text right. A
  rule with a wrong case for its current text stays a draft.
