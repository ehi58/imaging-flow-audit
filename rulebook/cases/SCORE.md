# The score of the written cases

Made-up data only. Fifteen rules have two cases each: 30 cases. Each case was built as its text says, on the good month (the clean month of the sample's seed), and run once through the whole review on 27 December 2026. The builders are in `tests/rulebook_cases.py`.

A case that breaks the rule is right when the review makes its report and the rule's check gives one finding, on the exam or trip the case names. A look-alike is right when the review makes its report and the rule's check gives no finding.

## The first run: 27 of 30 right, 1 wrong, 2 not run

| Rule | Check | Breaks the rule | Look-alike |
|---|---|---|---|
| PXR-001 | E12b | **Wrong.** The check gave no finding. The trip was flagged by E12c, the check of PXR-002. | Right |
| PXR-002 | E12c | Right | Right |
| PXR-005 | E23b | Right | Right |
| PXR-006 | E20 | Right | Right |
| PXR-012 | E18 | Right | Right |
| PXR-014 | E25 | Right | Right |
| PXR-015 | E27 | Right | Right |
| PXR-016 | E09 | Right | Right |
| PXR-017 | E17 | **Not run.** No exam in the good month fits the pick. | **Not run.** The same reason. |
| PXR-018 | E21 | Right | Right |
| PXR-019 | E22 | Right | Right |
| PXR-020 | E23a | Right | Right |
| PXR-022 | Your price list | Right | Right |
| PXR-023 | E12a | Right | Right |
| DQ-014 | E02 | Right | Right |

In every case that ran, the review ended as "done", and no other check gave a finding, except PXR-001 A.

Read this score with care. One person wrote the checks. Agents of the same model wrote the cases, each from a text that the same person wrote. The cases show whether a check does what its rule says. They are not an independent recall figure. Fifteen look-alikes are a small number.

## After the first run

- **PXR-001 A stays wrong.** A fix was tried: let the check of PXR-001 take every shared trip with an R0070 line. It moved findings of the sample month from one check to the other, and it broke a planted case of PXR-002. So the fix was taken back. The check is as it was. PXR-001 stays a draft. Its text now says what its check reads, and two new cases are owed for that text.
- **PXR-017 was run on a second text.** The first text asked for an EKG patient with no other exam. The good month has none. The same agent got four facts about the data, and no code, and wrote the two cases again. The second text was committed before it was run. Both cases were right on the one run.

## Now: 29 of 30 right

Fourteen rules have both cases right: PXR-002, PXR-005, PXR-006, PXR-012, PXR-014, PXR-015, PXR-016, PXR-017, PXR-018, PXR-019, PXR-020, PXR-022, PXR-023 and DQ-014. `tests/test_rulebook_cases.py` runs all 30 and pins each answer, the wrong one too.

## Round 5: six more cases, 6 of 6 right on the one run

Made-up data only. On 28 December 2026 three fresh agents that had seen no code each wrote two cases from the text of one rule and the brief. The six texts were committed first. Then the builders were committed. Then each case was run once through the whole review.

| Rule | Check | Breaks the rule | Look-alike |
|---|---|---|---|
| PXR-001, the narrowed text | E12b | Right | Right |
| PXR-007 | E14 | Right | Right |
| PXR-013 | E04 | Right | Right |

In all six runs the review ended as "done", and no other check gave a finding.

- **No rule became active.** PXR-007 and PXR-013 rest on regulations. Four pages of the Code of Federal Regulations were asked for on 28 December 2026. Each answered with the site's menus and no text of the section. So no regulation was read, and both rules stay drafts.
- **PXR-001 stays a draft too.** Its first case of 27 December stays wrong in the table above. The two new cases fit the narrowed text. Whether that is enough to make the rule active is the owner's decision.
- The first score is not changed: 29 of 30 right. With these six, 35 of 36 cases are right. Read it with the same care: agents of the same model wrote the cases, each from a text that one person wrote.

## Later on 28 December 2026: three rules active, the score the same

No case was written or run again. The score stays 35 of 36, and PXR-001 A stays wrong in the first table.

- **PXR-007 and PXR-013 are active.** The four sections of the regulations were read in the government's yearly edition of 1 October 2025, at govinfo.gov. 42 CFR 486.106(a) and 410.32(a) say what the two rules say.
- **PXR-001 is active.** The owner said yes. Its manual section was read again that day. The gate reads the pair written for the rule's current text, and that pair is right. A rule with a wrong case for its current text stays a draft: `tests/test_rulebook.py` holds that.
- Seventeen rules are active: the fourteen of round 4 and these three.
