"""E28: the side in the report isn't the side in the exam record.

It reads the optional column `side` of the reports file. Without the column the
check reads nothing, and the workbook says so under "What we couldn't check".
It compares two records. It reads no image.
"""
from __future__ import annotations

import sys

from ..findings import NO_AMOUNT, NO_TOTAL, PERSON, refs
from ._base import exam_finding

KEY, CATALOG, GROUP, ORDER = "E28", "E28", 1, 7
RULE_ID = "DQ-013"  # its rule in rulebook/rules
TITLE = "The side in the report doesn't match the exam record"
UNIT = "reports that name a side"
RULE = "The report and the exam record name the same side."
SOURCE = "No outside rule was read for this check. It compares two of the company's own records"
SIDES = {"LT": "the left side", "RT": "the right side", "both": "both sides"}
NO_COLUMN = ("The side in the report", "The reports file has no column side, so we couldn't compare the side in the report with the exam record.")


def run(month, prices, settings):
    mod = sys.modules[__name__]
    out, read = [], 0
    if not month.has_report_side:
        return out, read
    for e in month.finished():
        r = month.report_for(e)
        if r is None or r.side.strip() not in SIDES or e.side.strip() not in SIDES:
            continue  # no report, or one of the two names no side: nothing to compare
        if prices.has_side(e.exam_done) is False:
            continue  # an exam that has no side, such as a chest x-ray: the table of codes says so
        read += 1
        if r.side.strip() == e.side.strip():
            continue
        out.append(exam_finding(
            mod, month, prices, e,
            what=f"The report names {SIDES[r.side.strip()]}. The exam record names {SIDES[e.side.strip()]}. The two records don't agree.",
            claim_lines=refs(month.exam_lines(e)),
            supports="The report and the exam record.",
            missing="Nothing is missing. One of the two records is wrong, and the records don't show which.",
            sure=PERSON, total=NO_TOTAL, amount=None, amount_note=NO_AMOUNT,
            who="The office",
            next_step=f"Look at {prices.side_look(e.exam_done)}. Then correct the record that is wrong. If the report is wrong, ask the reading group to correct it. Don't change a signed report yourself.",
        ))
    return out, read
