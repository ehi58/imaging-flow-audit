"""An x-ray order doesn't say why a portable exam was needed. Catalog: E14, at the export grain."""
from __future__ import annotations

import sys

from ..findings import AT_RISK, PERSON, billed_for_exam, refs
from ._base import billed_exams, exam_finding

KEY, CATALOG, GROUP, ORDER = "E14", "E14", 1, 2
RULE_ID = "PXR-007"  # its rule in rulebook/rules
TITLE = "An x-ray order doesn't say why a portable exam was needed"
UNIT = "billed x-rays with an order"
RULE = "The order for a portable x-ray must say what is wrong with the patient, and so why the x-ray is needed."
SOURCE = "42 CFR 486.106(a)(2)"


def run(month, prices, settings):
    mod = sys.modules[__name__]
    exams = [e for e in billed_exams(month) if prices.kind(e.exam_done) == "x-ray" and month.order_for(e) is not None]
    out = []
    for e in exams:
        order = month.order_for(e)
        if order.reason.strip():
            continue
        lines, amount, note = billed_for_exam(month, prices, e)
        out.append(exam_finding(
            mod, month, prices, e,
            what=f"Order {order.order_number} has no reason on it.",
            claim_lines=refs(lines),
            supports="The order, the exam record and the bill.",
            missing="The reason on the order.",
            sure=PERSON, total=AT_RISK, amount=amount, amount_note=note,
            who="The office",
            next_step="Look at the paper or faxed order. If the reason is there, add it to the record. If not, ask the practitioner.",
        ))
    return out, len(exams)
