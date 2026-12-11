"""Fill the README's recall section from the last run's reports.

Reads reports/recall.md and reports/run-summary.json (written by run_all.py)
and replaces everything between the RECALL TABLE markers in README.md. The
numbers are copied, never retyped: the per-rule table is the one the scorer
wrote. Run after `python run_all.py --months 24`.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
START = "<!-- RECALL TABLE -->"
END = "<!-- /RECALL TABLE -->"


def per_rule_table(recall_md: str) -> str:
    lines = recall_md.splitlines()
    head = next(i for i, l in enumerate(lines) if l.startswith("| rule | planted |"))
    end = head
    while end < len(lines) and lines[end].startswith("|"):
        end += 1
    return "\n".join(lines[head:end])


NEW_RULES = ("E13", "E14", "E15")
TRIAL_START, TRIAL_END = "<!-- TRIAL RUN -->", "<!-- /TRIAL RUN -->"


def new_types_table(recall_md: str) -> str:
    """The second per-rule table, and the negative-control table under it."""
    lines = recall_md.splitlines()
    start = lines.index("## New types, first run")
    out = []
    for l in lines[start + 1:]:
        if l.startswith("## "):
            break
        if l.startswith("|") or l.startswith("Negative controls"):
            if l.startswith("Negative controls"):
                out += ["", l, ""]
            else:
                out.append(l)
    return "\n".join(out)


def holdout_misses(recall_md: str) -> list[tuple[str, str, int, int]]:
    out = []
    for l in recall_md.splitlines():
        m = re.match(r"\| (E\d\d) \| ([a-z0-9_]+) \| yes \| (\d+) \| (\d+) \|", l)
        if m and int(m.group(4)) < int(m.group(3)):
            out.append((m.group(1), m.group(2), int(m.group(3)), int(m.group(4))))
    return out


def main() -> None:
    recall_md = (ROOT / "reports" / "recall.md").read_text(encoding="utf-8")
    summary = json.loads((ROOT / "reports" / "run-summary.json").read_text(encoding="utf-8"))
    inj = summary["injected"]["counts"]
    clean_total = sum(summary["clean"]["flags"].values())
    unexplained = sum(r["flags_unexplained"] for r in summary["recall"].values())
    misses = holdout_misses(recall_md)
    # The table's "planted" column counts core variants only; the hold-out plants
    # are the difference from the planted total above it. Both sums come from the
    # same run summary the table is built from (EE, 2026-11-08).
    core = {k: r for k, r in summary["recall"].items() if k not in NEW_RULES}
    core_planted = sum(r["planted"] for r in core.values())
    holdout_planted = sum(r["holdout_planted"] for r in core.values())
    assert core_planted + holdout_planted == inj["planted"], (core_planted, holdout_planted, inj["planted"])
    miss_lines = "\n".join(
        f"- **{rule} `{variant}`** (hold-out): {caught} of {planted} caught. The rule does not see this way of making the error; "
        f"that is what the hold-out is for, and it stays in the table rather than being fixed into the rule after the fact."
        for rule, variant, planted, caught in misses
    ) or "- Every hold-out variant was caught at least as often as its core variants."
    body = f"""{START}

Measured on seed {summary['seed']}, {summary['months']} months ({summary['window'][0]} to {summary['window'][1]}):
{inj['performed']:,} performed exams, {inj['planted']:,} planted errors, {inj.get('cascade', 0):,} cascade records.
**These numbers measure the rules on synthetic data with known planted errors. They are not results from any client.**

{per_rule_table(recall_md)}

The planted column counts core variants only, {core_planted:,} in all; with the {holdout_planted:,} hold-out plants, the total is {inj['planted']:,}.

Recall is caught ÷ planted over the core variants of each rule, with a 95% Wilson interval. Hold-out variants
were written after the rules were frozen and are scored apart. A **cascade flag** is on a record the plant was
expected to reach without being the planted record (the patient's other claim lines after a coverage or member-ID
change, the other lines of a claim sent to the wrong payer, the exam that gained an image); a **cross-flag** is on a
record planted with a different error; an **unexplained flag** is a false positive or a mechanism nobody has
written down. Unexplained flags in this run: **{unexplained}**. The clean run, with nothing planted, raised
**{clean_total}** flags (`reports/clean-baseline.md`).

{miss_lines}

### New types, first run

E13 (order not accepted), E14 (order without its condition statement) and E15 (billed exam differs from the ordered
exam) were added on 2026-12-06. They are scored apart from the table above until they have run once. E15 is a review
flag, not an error. This run planted {inj.get('planted_new_types', 0):,} of them, on records no other plant touched.

{new_types_table(recall_md)}

Per-variant numbers: `reports/recall.md`. How each error is planted and what it costs: `docs/error-catalog.md`.

{END}"""
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    if END in readme:
        pattern = re.compile(re.escape(START) + r".*?" + re.escape(END), re.S)
        assert pattern.search(readme)
        readme = pattern.sub(lambda _: body, readme, count=1)
    else:
        assert readme.count(START) == 1, "README needs exactly one RECALL TABLE marker"
        readme = readme.replace(START, body, 1)
    trial = ROOT / "reports" / "trial-run.md"
    if trial.exists() and TRIAL_START in readme:
        text = trial.read_text(encoding="utf-8")
        head = next(l for l in text.splitlines() if l.startswith("The audit raised"))
        tables = text[text.index("## By mode"):text.index("## What is left, and why")]
        tables = tables.replace("## By mode", "By mode:").replace("## By rule", "By rule:").replace("## New flags the fixes created", "New flags the fixes created:").replace("## Held drafts", "Held drafts:")
        block = f"{TRIAL_START}\n\nFrom the same run (`reports/trial-run.md`). **Synthetic data. Not results from any client.**\n\n{head}\n\n{tables.strip()}\n\n{TRIAL_END}"
        pattern = re.compile(re.escape(TRIAL_START) + r".*?" + re.escape(TRIAL_END), re.S)
        readme = pattern.sub(lambda _: block, readme, count=1)
    (ROOT / "README.md").write_text(readme, encoding="utf-8", newline="\n")
    print(f"README recall section written: {len(summary['recall'])} rules, {unexplained} unexplained, {len(misses)} hold-out miss(es)")


if __name__ == "__main__":
    main()
