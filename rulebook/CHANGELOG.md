# Rulebook changelog

The rulebook has one semantic version, in `rulebook/VERSION`. Each rule also has its own version and changelog.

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

Every rule is a draft or retired. No rule is active yet, because no rule has its own check and its own planted cases written from its text (Step 3). The tag `rulebook-v0.1.0` waits for that.
