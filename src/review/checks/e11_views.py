"""The views billed don't match the images taken. Catalog: E11, at the export grain."""
from __future__ import annotations

import sys

from ..findings import COLLECT, GO_BACK, NO_AMOUNT, NO_PUBLIC_PRICE, NO_TOTAL, PERSON, refs
from ..model import MEDICARE
from ..prices import cents, less
from ._base import billed_exams, exam_finding, one_for_each_exam

KEY, CATALOG, GROUP, ORDER = "E11", "E11", 4, 2
RULE_ID = "PXR-009"  # its rule in rulebook/rules
TITLE = "The views billed don't match the images taken"
UNIT = "x-ray bill lines"
RULE = "The code on the bill says how many views were taken. It must fit the images on file. A code that names a smallest number of views also covers extra views."
SOURCE = "The code definitions; CMS coding policy manual (NCCI), chapter 9"


def run(month, prices, settings):
    mod = sys.modules[__name__]
    out, read = [], 0
    for e in billed_exams(month):
        for c in month.exam_lines(e):
            if c.code not in prices.views or e.images_taken is None:
                continue
            if not prices.same_exam(c.code, e.exam_done):
                continue  # the bill is for another exam: listed once, by check E26
            read += 1
            low, high = prices.views[c.code]
            if e.images_taken >= low and (high is None or e.images_taken <= high):
                continue
            fit = prices.code_for_images(c.code, e.images_taken)
            total, amount, note = NO_TOTAL, None, NO_AMOUNT
            if c.payer != MEDICARE:
                note = NO_PUBLIC_PRICE
            if fit and c.status == "paid":
                fit_price = prices.at(c).scan(fit) if "TC" in c.modifiers else prices.at(c).whole(fit)
                diff = less(prices.line_price(c), fit_price)
                if diff is None:  # a code that is not in the price list
                    note = NO_PUBLIC_PRICE
                else:
                    total = GO_BACK if diff > 0 else COLLECT
                    if c.payer == MEDICARE:
                        amount, note = abs(diff), ""
            images = f"{e.images_taken} image{'s' if e.images_taken != 1 else ''}"
            out.append(exam_finding(
                mod, month, prices, e,
                what=f"The bill says: {prices.words(c.code)} (code {c.code}). The exam record shows {images}.",
                claim_lines=refs([c]),
                supports=f"The exam record: {images} taken.",
                missing="Nothing is missing. The bill doesn't fit the exam record.",
                sure=PERSON, total=total, amount=amount, amount_note=note,
                who="Billing",
                next_step="Count the images in the exam." + (f" If the count is right, bill code {fit} ({prices.words(fit)})." if fit else " Then bill the code that fits."),
            ))
    return one_for_each_exam(out), read
