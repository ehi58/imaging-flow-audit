"""E21: the whole exam was billed, and the outside group did the reading."""
from __future__ import annotations

import sys

from ..findings import CLEAR, DENIED_NO_AMOUNT, GO_BACK, NO_PUBLIC_PRICE, PERSON, NO_AMOUNT, money, refs
from ..model import MEDICARE
from ..prices import EKG_TRACING, EKG_WHOLE, cents, less
from ._base import billed_exams, exam_finding, one_for_each_exam

KEY, CATALOG, GROUP, ORDER = "E21", "E21", 4, 4
RULE_ID = "PXR-018"  # its rule in rulebook/rules
TITLE = "The whole exam was billed, and the outside group did the reading"
UNIT = "exam bill lines"
RULE = "An exam has two parts: the scan and the reading. Each part is billed by the one who did it. A company that only scans bills the scan part (modifier TC, or the tracing-only code for an EKG)."
SOURCE = "Medicare Claims Processing Manual, chapter 13, sections 20.1, 90.1 and 90.2"


def run(month, prices, settings):
    mod = sys.modules[__name__]
    out, read = [], 0
    for e in billed_exams(month):
        report = month.report_for(e)
        group = report.reading_group if report else ""
        for c in month.exam_lines(e):
            kind = prices.kind(c.code)
            if kind not in ("x-ray", "ultrasound", "EKG"):
                continue
            read += 1
            if kind == "EKG":
                if c.code != EKG_WHOLE:
                    continue
                scan_price, billed_as = prices.at(c).scan(EKG_TRACING), f"code {EKG_WHOLE} (tracing and reading)"
                fix = f"Bill code {EKG_TRACING} (tracing only, {money(scan_price)})."
            else:
                if "TC" in c.modifiers:
                    continue
                scan_price = prices.at(c).scan(c.code)
                billed_as = f"code {c.code} with the reading-only modifier 26" if "26" in c.modifiers else f"code {c.code} with no scan-only modifier (TC)"
                fix = f"Bill the scan only: code {c.code} with modifier TC ({money(scan_price)})."
            reading_billed = "26" in c.modifiers
            if reading_billed:
                amount, note, sure = None, NO_AMOUNT, PERSON
            elif c.status != "paid":
                amount, note, sure = None, DENIED_NO_AMOUNT, CLEAR
            elif c.payer != MEDICARE:
                amount, note, sure = None, NO_PUBLIC_PRICE, CLEAR
            else:
                amount = less(prices.line_price(c), scan_price)
                note, sure = "" if amount is not None else NO_PUBLIC_PRICE, CLEAR
            out.append(exam_finding(
                mod, month, prices, e,
                what=f"The bill used {billed_as}. " + (f"The report shows that {group} did the reading." if group else "The company doesn't do the reading."),
                claim_lines=refs([c]),
                supports=(f"The signed report: read by {group}." if group else "The company bills the scan only."),
                missing="Nothing is missing. The bill covers more than the company did.",
                sure=sure, total=GO_BACK, amount=amount, amount_note=note,
                who="Billing",
                next_step="Correct the bill. " + fix,
            ))
    return one_for_each_exam(out), read
