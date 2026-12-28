"""The side billed doesn't match the exam. Catalog: E02, at the export grain."""
from __future__ import annotations

import sys

from ..findings import NO_AMOUNT, NO_TOTAL, PERSON, refs
from ._base import billed_exams, exam_finding, one_for_each_exam
from .e27_exam_not_as_ordered import only_the_record_differs

KEY, CATALOG, GROUP, ORDER = "E02", "E02", 4, 6
RULE_ID = "DQ-014"  # its rule in rulebook/rules
TITLE = "The side billed doesn't match the exam"
UNIT = "bill lines with a side"
RULE = "The side on the bill (LT for left, RT for right) must be the side that was examined."
SOURCE = "The modifier definitions: LT is the left side, RT is the right side"
SIDES = {"LT": "left", "RT": "right"}


def run(month, prices, settings):
    mod = sys.modules[__name__]
    out, read = [], 0
    for e in billed_exams(month):
        for c in month.exam_lines(e):
            billed = [m for m in c.modifiers if m in SIDES]
            if not billed or e.side not in SIDES:
                continue
            read += 1
            if billed[0] == e.side:
                continue
            if only_the_record_differs(month, prices, e):
                continue  # the order and the bill agree, and only the exam record differs: check E27 names it. One problem, one finding
            out.append(exam_finding(
                mod, month, prices, e,
                what=f"The bill says the {SIDES[billed[0]]} side. The exam record says the {SIDES[e.side]} side.",
                claim_lines=refs([c]),
                supports=f"The exam record: {SIDES[e.side]} side.",
                missing="Nothing is missing. The bill doesn't fit the exam record.",
                sure=PERSON, total=NO_TOTAL, amount=None, amount_note=NO_AMOUNT,
                who="Billing",
                next_step="Look at the images and the order. Correct whichever record is wrong: the bill or the exam.",
            ))
    return one_for_each_exam(out), read
