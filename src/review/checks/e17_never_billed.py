"""E17: a finished exam with a signed report has no claim and no home invoice."""
from __future__ import annotations

import sys

from ..findings import CLEAR, COLLECT, NO_PUBLIC_PRICE, last_day_to_bill, money, xray_patients
from ..model import MEDICARE
from ..prices import cents
from ._base import exam_finding

KEY, CATALOG, GROUP, ORDER = "E17", "E17", 3, 1
TITLE = "A finished exam with a signed report was never billed"
UNIT = "finished exams with a signed report"
RULE = "A finished exam with a signed report can be billed. Medicare takes a claim for one calendar year after the day of the exam. After that day Medicare denies the claim, with a few exceptions."
SOURCE = "42 CFR 424.44(a)(1) and (b)"


def run(month, prices, settings):
    mod = sys.modules[__name__]
    exams = [e for e in month.finished() if month.report_for(e) is not None]
    out = []
    for e in exams:
        if month.lines_for_exam(e) or month.invoice_for(e) is not None:
            continue
        cov = month.coverage_on(e.patient_number, e.exam_date)
        payer = cov.payer if cov else "Unknown"
        kind = prices.kind(e.exam_done)
        on_stay = month.on_skilled_stay(e.patient_number, e.exam_date)
        parts = [f"the exam ({money(prices.scan(e.exam_done))})"]
        amount = prices.scan(e.exam_done)
        if kind == "x-ray":
            amount += prices.setup
            parts.append(f"the set-up fee ({money(prices.setup)})")
            if not month.trip_fee_lines(e.trip_number, e.patient_number) and month.trip(e.trip_number) is not None:
                n = len(xray_patients(month, prices, e.trip_number))
                others = [x for x in month.finished() if x.trip_number == e.trip_number and x.patient_number == e.patient_number and x.exam_number != e.exam_number and prices.kind(x.exam_done) == "x-ray"]
                if not others:
                    amount += prices.trip_share(n)
                    parts.append(f"the patient's share of the trip fee ({money(prices.trip_share(n))})")
        if on_stay:
            amount, note = None, NO_PUBLIC_PRICE
            step = "The patient was on a covered skilled stay. Send an invoice to the home."
            who = "Billing"
        elif payer == MEDICARE:
            amount, note = cents(amount), ""
            step = "Bill Medicare for " + ", ".join(parts) + "."
            who = "Billing"
        else:
            amount, note = None, NO_PUBLIC_PRICE
            step = f"Bill the patient's plan ({payer}). Check the plan's own last day to bill."
            who = "Billing"
        out.append(exam_finding(
            mod, month, prices, e, payer=payer,
            what="The exam is finished and the report is signed. No bill and no home invoice names this exam.",
            claim_lines=[],
            supports="The order, the exam record and the signed report.",
            missing="A bill, or an invoice to the home.",
            sure=CLEAR, total=COLLECT, amount=amount, amount_note=note,
            who=who, next_step=step,
            last_day=last_day_to_bill(e.exam_date) if payer == MEDICARE and not on_stay else None,
        ))
    return out, len(exams)
