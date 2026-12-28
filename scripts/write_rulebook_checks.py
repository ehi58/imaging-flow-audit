"""Write rulebook/CHECKS.md: one line for each check of the billing review, with its rule, its source and the section.

Run: python scripts/write_rulebook_checks.py           (writes the file)
     python scripts/write_rulebook_checks.py --print   (prints it, for the test that keeps it current)
"""
from __future__ import annotations

import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from review import charges  # noqa: E402
from review.checks import all_checks  # noqa: E402

BOOK = ROOT / "rulebook"
SHORT = {"Medicare Claims Processing Manual (Pub. 100-04), chapter 13": "Claims Processing Manual, chapter 13", "Medicare Claims Processing Manual (Pub. 100-04), chapter 1,": "Claims Processing Manual, chapter 1",
         "Medicare Claims Processing Manual (Pub. 100-04), chapter 6": "Claims Processing Manual, chapter 6", "Medicare Benefit Policy Manual (Pub. 100-02), chapter 15": "Benefit Policy Manual, chapter 15"}


def rules() -> dict[str, dict]:
    return {p.stem: yaml.safe_load(p.read_text(encoding="utf-8")) for p in sorted((BOOK / "rules").glob("*.yaml"))}


def source_cells(rule: dict) -> tuple[str, str]:
    if not rule["sources"]:
        return "None listed", "See the rule's open items"
    names, sections = [], []
    for s in rule["sources"]:
        name = next((v for k, v in SHORT.items() if s["title"].startswith(k)), s["title"].split(",")[0])
        names.append(f"{name} (read {s['read_on']})")
        sections.append(s["section"].split(" (Rev")[0].split(", as current")[0])
    return "; ".join(dict.fromkeys(names)), "; ".join(sections)


def text() -> str:
    book = rules()
    lines = ["# The checks and their rules", "",
             "One line for each check of the billing review. This file is written by `scripts/write_rulebook_checks.py`. A test keeps it current.", "",
             "A rule is `active` when its source was read again on or after 27 December 2026, it has its own check, and both cases written for its current text got the right answer. The cases are in `rulebook/cases/`.", "",
             "| Check | What it looks for | Rule | Status | Source | Section |", "|---|---|---|---|---|---|"]
    named = set()
    rows = [(m.KEY, m.TITLE, m.RULE_ID) for m in sorted(all_checks(), key=lambda m: (int(m.KEY[1:3]), m.KEY))] + [("Your price list", "A charge below Medicare's price", charges.RULE_ID)]
    for key, title, rid in rows:
        rule = book[rid]
        named.add(rid)
        source, section = source_cells(rule)
        lines.append(f"| {key} | {title} | {rid} | {rule['status']} | {source} | {section} |")
    lines += ["", "## Rules with no check in the billing review", "",
              "The data rules (DQ-001 to DQ-012) are run by the tests of the data audit in `dbt/tests/audit/`. They read orders, images and claims of the flow, not the seven export files.", "",
              "| Rule | Title | Status | Where it runs |", "|---|---|---|---|"]
    for rid, rule in book.items():
        if rid not in named:
            where = f"`{rule['check']}`, a test of the data audit" if rule["check"] else "No check runs this rule"
            lines.append(f"| {rid} | {rule['title']} | {rule['status']} | {where} |")
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    if "--print" in sys.argv:
        sys.stdout.write(text())
    else:
        (BOOK / "CHECKS.md").write_text(text(), encoding="utf-8", newline="\n")
        print(f"written: {BOOK / 'CHECKS.md'}")
