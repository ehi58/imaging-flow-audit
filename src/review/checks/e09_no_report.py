"""A billed exam has no signed report. Catalog: E09 (the no-report part), at the export grain."""
from __future__ import annotations

import sys

from ..findings import AT_RISK, PERSON, billed_for_exam, refs
from ._base import billed_exams, exam_finding

KEY, CATALOG, GROUP, ORDER = "E09", "E09", 1, 3
RULE_ID = "PXR-016"  # its rule in rulebook/rules
TITLE = "A billed exam has no signed report"
UNIT = "billed exams"
RULE = "Every exam needs a signed reading. Medicare's manual says the reading includes a written report. With no report on file, the records don't show a finished exam."
SOURCE = "Medicare Claims Processing Manual, chapter 13, section 20.1"


def run(month, prices, settings):
    mod = sys.modules[__name__]
    exams = billed_exams(month)
    out = []
    for e in exams:
        if month.report_for(e) is not None:
            continue
        lines, amount, note = billed_for_exam(month, prices, e)
        out.append(exam_finding(
            mod, month, prices, e,
            what="The exam was billed. The reports file has no signed report for it.",
            claim_lines=refs(lines),
            supports="The order, the exam record and the bill.",
            missing="The signed report.",
            sure=PERSON, total=AT_RISK, amount=amount, amount_note=note,
            who="The reading group",
            next_step="Ask the reading group for the signed report. If the exam was never read, send it to be read.",
        ))
    return out, len(exams)
