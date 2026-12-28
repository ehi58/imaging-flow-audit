# Rulebook

The billing checks a review runs, written as data. Synthetic data and public sources only.

- `rules/`: one YAML file per rule. `schema/rule.schema.json` says what a rule must hold.
- `lists/`: code lists a rule reads, each with its source.
- `CHANGELOG.md`: what changed in each version. `VERSION`: the rulebook's version.
- `OPEN.md`: rules left out, and why.
- `CHECKS.md`: one line for each check of the billing review, with its rule, its source and the section.
- `cases/`: for a rule, two cases written from its text alone, and `SCORE.md`, the score of the one run.

What a rule is:

- A rule flags something for a person to review. It never says a claim is fraudulent or illegal.
- Each rule says what it checks, what a hit means and what a hit does not prove.
- Each rule cites a primary source, with the date it was read and a SHA-256 of the file as fetched.
- `effective_from` and `effective_to` say which dates of service the rule applies to.
- `status`: `draft`, `active`, or `retired` (kept for lookbacks).
- A rule is `active` only when three things hold. Its source was read again in the session that made it active. It has its own check. Both cases written for its current text get the right answer. A draft says in `open_items` which of the three is missing.
- A rule whose text changed after its first two cases has a second pair, `cases_round_5`, for the new text. The gate reads that pair. The first pair stays in the file and in the score, a wrong answer too. A rule with a wrong case for its current text stays a draft.

Prefixes: `PXR-` portable x-ray billing rules from Medicare sources. `PAY-` one payer's published policy. `DQ-` data-integrity checks.

A source's text is never copied here. Rules paraphrase.
