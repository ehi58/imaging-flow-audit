# Rulebook

The billing checks a review runs, written as data. Synthetic data and public sources only.

- `rules/`: one YAML file per rule. `schema/rule.schema.json` says what a rule must hold.
- `lists/`: code lists a rule reads, each with its source.
- `CHANGELOG.md`: what changed in each version. `VERSION`: the rulebook's version.
- `OPEN.md`: rules left out, and why.

What a rule is:

- A rule flags something for a person to review. It never says a claim is fraudulent or illegal.
- Each rule says what it checks, what a hit means and what a hit does not prove.
- Each rule cites a primary source, with the date it was read and a SHA-256 of the file as fetched.
- `effective_from` and `effective_to` say which dates of service the rule applies to.
- `status`: `draft` (not yet run as its own check), `active`, or `retired` (kept for lookbacks).

Prefixes: `PXR-` portable x-ray billing rules from Medicare sources. `PAY-` one payer's published policy. `DQ-` data-integrity checks.

A source's text is never copied here. Rules paraphrase.
