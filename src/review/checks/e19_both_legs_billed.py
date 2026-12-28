"""E19: a leg ultrasound was billed for both legs and one leg was scanned, or
billed for one leg and both legs were scanned."""
from __future__ import annotations

import sys

from ..findings import COLLECT, GO_BACK, NO_PUBLIC_PRICE, PERSON, DENIED_NO_AMOUNT, last_day_to_bill, money, refs
from ..model import MEDICARE
from ..prices import LEG_PAIRS, cents, less
from ._base import billed_exams, exam_finding, one_for_each_exam

KEY, CATALOG, GROUP, ORDER = "E19", "E19", 4, 1
RULE_ID = "DQ-015"  # its rule in rulebook/rules
TITLE = "A leg ultrasound was billed for both legs or for one, and the record says the other"
UNIT = "leg ultrasound bill lines"
RULE = "A leg ultrasound has two codes: one for a full scan of both legs, and one for a scan of one leg or a short scan. The code must fit what was scanned."
SOURCE = "The code definitions in Medicare's fee schedule (CMS Physician Fee Schedule, 2026)"
SIDES = {"LT": "left", "RT": "right"}
BOTH_OF = {one: both for both, one in LEG_PAIRS.items()}


def run(month, prices, settings):
    mod = sys.modules[__name__]
    out, read = [], 0
    for e in billed_exams(month):
        for c in month.exam_lines(e):
            if c.code not in LEG_PAIRS and c.code not in LEG_PAIRS.values():
                continue
            read += 1
            both_done = BOTH_OF.get(c.code)
            if both_done is not None and e.exam_done == both_done:
                # The record says a full scan of both legs. The bill says one leg.
                if c.status != "paid":
                    amount, note = None, DENIED_NO_AMOUNT
                elif c.payer != MEDICARE:
                    amount, note = None, NO_PUBLIC_PRICE
                else:
                    both_price = prices.at(c).scan(both_done) if "TC" in c.modifiers else prices.at(c).whole(both_done)
                    amount = less(both_price, prices.line_price(c))
                    note = "" if amount is not None else NO_PUBLIC_PRICE
                out.append(exam_finding(
                    mod, month, prices, e,
                    what=f"The bill says: {prices.words(c.code)} (code {c.code}). The exam record says both legs were scanned.",
                    claim_lines=refs([c]),
                    supports="The exam record: both legs scanned.",
                    missing="Nothing is missing. The bill doesn't fit the exam record.",
                    sure=PERSON, total=COLLECT, amount=amount, amount_note=note,
                    who="Billing",
                    next_step=f"See whether both legs had a full scan. The one-leg code also covers a short scan of both legs. If the scan was full, bill code {both_done} ({prices.words(both_done)}, {money(prices.at(c).scan(both_done))}).",
                    last_day=last_day_to_bill(e.exam_date) if c.payer == MEDICARE and c.status == "paid" else None,
                ))
                continue
            if c.code not in LEG_PAIRS or e.side not in SIDES or e.exam_done not in (c.code, LEG_PAIRS[c.code]):
                continue
            one = LEG_PAIRS[c.code]
            if c.status != "paid":
                amount, note = None, DENIED_NO_AMOUNT
            elif c.payer != MEDICARE:
                amount, note = None, NO_PUBLIC_PRICE
            else:
                one_price = prices.at(c).scan(one) if "TC" in c.modifiers else prices.at(c).whole(one)
                amount = less(prices.line_price(c), one_price)
                note = "" if amount is not None else NO_PUBLIC_PRICE
            out.append(exam_finding(
                mod, month, prices, e,
                what=f"The bill says: {prices.words(c.code)} (code {c.code}). The exam record says the {SIDES[e.side]} leg only.",
                claim_lines=refs([c]),
                supports=f"The exam record: {SIDES[e.side]} leg scanned.",
                missing="Nothing is missing. The bill doesn't fit the exam record.",
                sure=PERSON, total=GO_BACK, amount=amount, amount_note=note,
                who="Billing",
                next_step=f"Look at the images. If one leg was scanned, bill code {one} ({prices.words(one)}, {money(prices.at(c).scan(one))}).",
            ))
    return one_for_each_exam(out), read
