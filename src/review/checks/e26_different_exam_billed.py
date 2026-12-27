"""E26: the bill's code is for another body part, or another kind of exam, than the record shows."""
from __future__ import annotations

import sys
from dataclasses import replace

from ..findings import COLLECT, DENIED_NO_AMOUNT, GO_BACK, NO_AMOUNT, NO_PUBLIC_PRICE, NO_TOTAL, PERSON, last_day_to_bill, money, refs
from ..model import MEDICARE
from ..prices import cents
from ._base import billed_exams, exam_finding, one_for_each_exam

KEY, CATALOG, GROUP, ORDER = "E26", "E26", 4, 12
RULE_ID = "DQ-016"  # its rule in rulebook/rules
TITLE = "A different exam was billed than the record shows"
UNIT = "exam bill lines"
RULE = "The code on the bill must be the code for the exam that was done."
SOURCE = "CMS coding policy manual (NCCI), chapters 9 and 11"


def run(month, prices, settings):
    mod = sys.modules[__name__]
    out, read = [], 0
    for e in billed_exams(month):
        for c in month.exam_lines(e):
            read += 1
            if prices.same_exam(c.code, e.exam_done):
                continue  # the same exam. Views are read by E11, one leg or two by E19, the whole exam by E21.
            billed = prices.line_price(c)
            right = prices.line_price(replace(c, code=e.exam_done))
            total, amount, note = NO_TOTAL, None, NO_AMOUNT
            if c.status != "paid":
                note = DENIED_NO_AMOUNT
            elif billed is not None and right is not None and billed != right:
                diff = cents(billed - right)
                total = GO_BACK if diff > 0 else COLLECT
                amount, note = (abs(diff), "") if c.payer == MEDICARE else (None, NO_PUBLIC_PRICE)
            elif c.payer != MEDICARE:
                note = NO_PUBLIC_PRICE
            kinds = (prices.kind(c.code), prices.kind(e.exam_done))
            what = f"The bill says: {prices.words(c.code)} (code {c.code}). The exam record says: {prices.words(e.exam_done)} (code {e.exam_done})."
            step = "Look at the report and the images to see which exam was done. Then correct the bill, or correct the exam record."
            if right is not None and c.payer == MEDICARE:
                step += f" Medicare's price for the exam in the record is {money(right)}."
            out.append(exam_finding(
                mod, month, prices, e,
                what=what,
                claim_lines=refs([c]),
                supports=f"The exam record: {prices.words(e.exam_done)}." + ("" if kinds[0] == kinds[1] or kinds[0] == "unknown" else f" The bill is for an {kinds[0]}, and the record shows an {kinds[1]}."),
                missing="Nothing is missing. The bill doesn't fit the exam record.",
                sure=PERSON, total=total, amount=amount, amount_note=note,
                who="Billing", next_step=step,
                last_day=last_day_to_bill(e.exam_date) if total == COLLECT and c.payer == MEDICARE else None,
            ))
    return one_for_each_exam(out), read
