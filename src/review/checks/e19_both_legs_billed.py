"""E19: both legs were billed and one leg was scanned."""
from __future__ import annotations

import sys

from ..findings import GO_BACK, NO_PUBLIC_PRICE, PERSON, DENIED_NO_AMOUNT, money, refs
from ..model import MEDICARE
from ..prices import LEG_PAIRS, cents
from ._base import billed_exams, exam_finding

KEY, CATALOG, GROUP, ORDER = "E19", "E19", 4, 1
TITLE = "Both legs were billed and one leg was scanned"
UNIT = "leg ultrasound bill lines"
RULE = "A leg ultrasound has two codes: one for a full scan of both legs, and one for a scan of one leg or a short scan. The code must fit what was scanned."
SOURCE = "The code definitions in Medicare's fee schedule (CMS Physician Fee Schedule, 2026)"
SIDES = {"LT": "left", "RT": "right"}


def run(month, prices, settings):
    mod = sys.modules[__name__]
    out, read = [], 0
    for e in billed_exams(month):
        for c in month.exam_lines(e):
            if c.code not in LEG_PAIRS and c.code not in LEG_PAIRS.values():
                continue
            read += 1
            if c.code not in LEG_PAIRS or e.side not in SIDES:
                continue
            one = LEG_PAIRS[c.code]
            if c.status != "paid":
                amount, note = None, DENIED_NO_AMOUNT
            elif c.payer != MEDICARE:
                amount, note = None, NO_PUBLIC_PRICE
            else:
                one_price = prices.scan(one) if "TC" in c.modifiers else prices.whole(one)
                amount, note = cents(prices.line_price(c) - one_price), ""
            out.append(exam_finding(
                mod, month, prices, e,
                what=f"The bill says: {prices.words(c.code)} (code {c.code}). The exam record says the {SIDES[e.side]} leg only.",
                claim_lines=refs([c]),
                supports=f"The exam record: {SIDES[e.side]} leg scanned.",
                missing="Nothing is missing. The bill doesn't fit the exam record.",
                sure=PERSON, total=GO_BACK, amount=amount, amount_note=note,
                who="Billing",
                next_step=f"Look at the images. If one leg was scanned, bill code {one} ({prices.words(one)}, {money(prices.scan(one))}).",
            ))
    return out, read
