"""E29: the client told us that an exam is never billed, and a bill names it.

The rule is the client's own, from the client's folder (review/client_rules.py).
Without a rule `never-billed` the check reads nothing, and the workbook says so
under "What we couldn't check".
"""
from __future__ import annotations

import sys

from ..findings import NO_AMOUNT, NO_TOTAL, PERSON, refs
from ._base import exam_finding

KEY, CATALOG, GROUP, ORDER = "E29", "E29", 4, 13
RULE_ID = "DQ-017"  # its rule in rulebook/rules
TITLE = "A bill names an exam that you told us you never bill"
UNIT = "exams that a rule of yours names as never billed"
RULE = "You told us which exams you never bill. A bill for one of them doesn't fit your own rule."
SOURCE = "The client's own rule. No outside rule was read for this check"
NO_RULE = ("Exams that you never bill on purpose", "You gave us no rule for them. An exam that you never bill on purpose is listed here as never billed.")


def run(month, prices, settings):
    mod = sys.modules[__name__]
    rules = [r for r in getattr(month, "client_rules", []) if r.rule == "never-billed"]
    out, read = [], 0
    if not rules:
        return out, read
    for e in month.exams:
        rule = next((r for r in rules if r.takes(month, e)), None)
        if rule is None:
            continue
        read += 1
        lines = month.lines_for_exam(e)
        if not lines:
            continue
        named = f"exam {rule.value}" if rule.what == "exam" else f"exams {rule.where}"
        out.append(exam_finding(
            mod, month, prices, e, payer=lines[0].payer,
            what=f"You told us that you never bill this exam. There is a bill. Your rule names {named}. {rule.said}",
            claim_lines=refs(lines),
            supports="Your rule, and the bill.",
            missing="Nothing is missing. The bill doesn't fit your rule.",
            sure=PERSON, total=NO_TOTAL, amount=None, amount_note=NO_AMOUNT,
            who="Billing",
            next_step="Find out why this exam was billed. If the bill is a mistake, ask your billing manager whether the payment has to go back. If the bill is right, tell us, and we change the rule.",
        ))
    return out, read
