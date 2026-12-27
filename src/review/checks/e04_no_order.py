"""A billed exam has no order on file. Catalog: E04, read at the export grain."""
from __future__ import annotations

import sys

from ..findings import AT_RISK, PERSON, billed_for_exam, refs
from ._base import billed_exams, exam_finding

KEY, CATALOG, GROUP, ORDER = "E04", "E04", 1, 1
RULE_ID = "PXR-013"  # its rule in rulebook/rules
TITLE = "A billed exam has no order on file"
UNIT = "billed exams"
RULE = "Every exam needs an order from a physician or another practitioner who may order it. The order comes before the bill."
SOURCE = "42 CFR 486.106(a)"
# 486.106 is the rule for portable x-rays. 410.32(a) is the rule for every diagnostic test.
SOURCE_OTHER = "42 CFR 410.32(a)"


def run(month, prices, settings):
    exams = billed_exams(month)
    out = []
    for e in exams:
        if month.order_for(e) is not None:
            continue
        lines, amount, note = billed_for_exam(month, prices, e)
        out.append(exam_finding(
            sys.modules[__name__], month, prices, e,
            source=SOURCE if prices.kind(e.exam_done) == "x-ray" else SOURCE_OTHER,
            what="The exam was billed. The orders file has no order for it.",
            claim_lines=refs(lines),
            supports="The exam record, the signed report and the bill.",
            missing="The order.",
            sure=PERSON, total=AT_RISK, amount=amount, amount_note=note,
            who="The office",
            next_step="Find the order. If there is none, ask the practitioner for the record of the order. Don't write a new order with an old date.",
        ))
    return out, len(exams)
