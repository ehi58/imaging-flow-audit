"""E20: the resident was on a covered skilled stay, and Medicare was billed instead of the home."""
from __future__ import annotations

import sys

from ..findings import CLEAR, GO_BACK, billed_for_exam, refs
from ..model import MEDICARE
from ._base import exam_finding

KEY, CATALOG, GROUP, ORDER = "E20", "E20", 4, 3
RULE_ID = "PXR-006"  # its rule in rulebook/rules
TITLE = "The resident was on a covered skilled stay, and Medicare was billed instead of the home"
UNIT = "exams for a resident on a covered skilled stay"
RULE = "While Medicare Part A covers a resident's skilled stay, the home's payment includes the scan, the set-up and the trip. The company bills the home for them. Only the reading is billed to Medicare apart."
SOURCE = "Medicare Claims Processing Manual, chapter 6, section 20.1.1, and chapter 13, section 90.3.4; 42 CFR 411.15(p)"


def run(month, prices, settings):
    mod = sys.modules[__name__]
    exams = [e for e in month.finished() if month.on_skilled_stay(e.patient_number, e.exam_date)]
    out = []
    for e in exams:
        lines, amount, note = billed_for_exam(month, prices, e)
        lines = [c for c in lines if c.payer == MEDICARE]
        if not lines:
            continue
        invoiced = month.invoice_for(e) is not None
        out.append(exam_finding(
            mod, month, prices, e, payer=MEDICARE,
            what="The coverage file shows a covered skilled stay on the day of the exam. The exam was billed to Medicare." + (" The home was invoiced too." if invoiced else ""),
            claim_lines=refs(lines),
            supports="The coverage file: the skilled stay covers the day of the exam.",
            missing="Nothing is missing. The bill went to the wrong payer." if invoiced else "An invoice to the home.",
            sure=CLEAR, total=GO_BACK, amount=amount, amount_note=note,
            who="Billing",
            next_step="Check the stay dates with the home. If they are right, " + ("correct the Medicare bill." if invoiced else "invoice the home and correct the Medicare bill."),
        ))
    return out, len(exams)
