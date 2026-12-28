# Rulebook changelog

The rulebook has one semantic version, in `rulebook/VERSION`. Each rule also has its own version and changelog.

## 0.3.0 (28 December 2026)

Round 5 of the billing review. Synthetic data and public sources only.

- A new rule, DQ-017, for check E29: a bill names an exam that the client told us is never billed. The rule is the client's own, so it has no outside source and stays a draft.
- PXR-001, PXR-007 and PXR-013: two written cases each, from an agent that had seen no code. All six got the right answer on the one run. The three rules stay drafts.
- PXR-015, DQ-013 and DQ-014: their checks read the side for every kind of exam. The table of codes says which exams have a side. An order for both sides with one side done is now a finding. One problem gives one finding when only the exam record names the other side.

## 0.2.0 (27 December 2026)

Round 4 of the billing review. Synthetic data and public sources only.

- Each check of the billing review names its rule (`RULE_ID`). `rulebook/CHECKS.md` has one line for each check: its rule, its source and the section.
- New rules for checks that had none: PXR-012 to PXR-023 and DQ-013 to DQ-016. Each was written from its source.
- Sources read again on 27 December 2026: the Medicare Claims Processing Manual, chapters 1 and 13, the Medicare Benefit Policy Manual, chapter 15, and the CMS page on consolidated billing. Each rule that rests on one of the three manuals has the new date and the hash of the file.
- The eCFR site refused the request for 42 CFR 410.32, 414.21, 424.44 and 486.106. The request was not changed to get past it. A rule that rests on a regulation alone stays a draft and says so.
- For each rule with a check and a source read that day, an agent that had seen no code wrote two cases from the rule's text: one that breaks the rule and one look-alike. The texts are in `rulebook/cases/`. They were committed before any was run. Each was run once. `rulebook/cases/SCORE.md` has the score.
- A rule is `active` when its source was read that day, it has its own check, and both cases get the right answer. The schema and the tests hold that gate.
- PXR-001, PXR-002 and PXR-005 were reworded to say what their checks read. PXR-003 has no check: the export has no field for stored equipment. The check for a trip fee with no trip record has its own rule, PXR-023.
- PAY-002 and PAY-003 stay drafts. The data rules DQ-001 to DQ-012 stay drafts: their sources were not read again.

## 0.1.0 (not released yet)

Written on 12 December 2026. Synthetic data and public sources only.

- The rule format: one YAML file per rule in `rulebook/rules/`, checked against `rulebook/schema/rule.schema.json` by `tests/test_rulebook.py`.
- Nine portable x-ray rules as drafts: PXR-001 to PXR-007, PXR-009 and PXR-010. Each was written from a primary source read on 12 December 2026.
- Three payer-policy rules: PAY-001 (retired; the payer archived the policy on 28 September 2026), PAY-002 (its successor) and PAY-003.
- The prototype's eleven data checks (E01 to E09, E11, E12) moved into the format as DQ-001 to DQ-009, DQ-011 and DQ-012. The checks themselves did not change.
- One Medicare contractor's list of payable radiology codes, as data: `rulebook/lists/pxr-payable-codes-JE.yaml`.
- Left out, with the reason, in `rulebook/OPEN.md`: PXR-008 and PXR-011.
- 13 December 2026: looked for the payable lists of Jurisdictions L, K and N for PXR-004. None was found; `rulebook/OPEN.md` records what was checked. PAY-003 stays a Florida Blue rule only.
- 13 December 2026: PXR-004 split into a national part and a Jurisdiction E part, after reading the Benefit Policy Manual, chapter 15, 80.4 and the Claims Processing Manual, chapter 13, 90.3. The national text supports "R0075 is billed with a radiology code". It gives no list of codes.

At version 0.1.0 every rule was a draft or retired. No rule was active, because no rule has its own check and its own planted cases written from its text (Step 3). The tag `rulebook-v0.1.0` waits for that.
