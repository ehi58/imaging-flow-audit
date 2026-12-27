"""E22: an ultrasound was billed under the x-ray supplier number."""
from __future__ import annotations

import sys

from ..findings import CLEAR, COLLECT, GO_BACK, NO_PUBLIC_PRICE, money, refs
from ..model import MEDICARE
from ._base import billed_exams, exam_finding, one_for_each_exam

KEY, CATALOG, GROUP, ORDER = "E22", "E22", 4, 5
RULE_ID = "PXR-019"  # its rule in rulebook/rules
TITLE = "An ultrasound was billed under the x-ray supplier number"
UNIT = "ultrasound bill lines"
RULE = "Medicare's portable x-ray benefit covers x-ray films and EKG tracings. It doesn't cover ultrasound. The company's testing facility number bills the ultrasounds."
SOURCE = "Medicare Benefit Policy Manual, chapter 15, sections 80.4.3 to 80.4.5; 42 CFR 410.33"


def run(month, prices, settings):
    mod = sys.modules[__name__]
    out, read = [], 0
    for e in billed_exams(month):
        for c in month.exam_lines(e):
            if prices.kind(c.code) != "ultrasound":
                continue
            read += 1
            if c.supplier_number != settings.xray_supplier:
                continue
            price = prices.line_price(c)
            medicare = c.payer == MEDICARE
            if c.status == "paid":
                total, what_then = GO_BACK, "It was paid."
                step = f"Correct the bill, and bill the ultrasound again under the testing facility number ({settings.idtf_supplier})."
                last = None
            else:
                total, what_then = COLLECT, "It was denied."
                step = f"Bill the ultrasound again under the testing facility number ({settings.idtf_supplier})" + (f": {money(price)}." if medicare else ".")
                last = None
            out.append(exam_finding(
                mod, month, prices, e,
                what=f"The ultrasound was billed under the x-ray supplier number ({c.supplier_number}). {what_then}",
                claim_lines=refs([c]),
                supports="The exam record and the bill.",
                missing="Nothing is missing. The bill used the wrong supplier number.",
                sure=CLEAR, total=total, amount=price if medicare else None, amount_note="" if medicare else NO_PUBLIC_PRICE,
                who="Billing", next_step=step, last_day=last,
            ))
    return one_for_each_exam(out), read
