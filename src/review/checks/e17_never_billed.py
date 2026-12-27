"""E17: a finished exam with a signed report was never billed. No line for the
exam itself is on a bill, and no home invoice names it. A set-up fee or a trip
fee may have been billed for it all the same."""
from __future__ import annotations

import sys

from ..findings import CLEAR, COLLECT, NO_PUBLIC_PRICE, last_day_to_bill, money, refs, xray_patients
from ..model import MEDICARE
from ..prices import cents
from ._base import exam_finding, setup_groups
from .e24_billed_not_done import mistyped

KEY, CATALOG, GROUP, ORDER = "E17", "E17", 3, 1
RULE_ID = "PXR-017"  # its rule in rulebook/rules
TITLE = "A finished exam with a signed report was never billed"
UNIT = "finished exams with a signed report"
RULE = "Medicare takes a claim for one calendar year after the day of the exam. After that day Medicare denies the claim, with a few exceptions."
SOURCE = "42 CFR 424.44(a)(1) and (b)"


def run(month, prices, settings):
    mod = sys.modules[__name__]
    exams = [e for e in month.finished() if month.report_for(e) is not None]
    out = []
    # Set-up units billed for each patient's day, to see if this exam's set-up is covered.
    day_units = {(g["patient"], g["day"]): (sum(c.units for c in g["lines"]), len(g["exams"])) for g in setup_groups(month, prices)}
    typos = {e.exam_number for e in mistyped(month).values()}
    for e in exams:
        if month.exam_lines(e) or month.invoice_for(e) is not None:
            continue
        if e.exam_number in typos:
            continue  # its bill carries a number that is not on file: check E24 names both in one finding
        cov = month.coverage_on(e.patient_number, e.exam_date)
        fees = list(month.setup_lines(e))
        payer = fees[0].payer if fees else (cov.payer if cov else "Unknown")
        kind = prices.kind(e.exam_done)
        on_stay = month.on_skilled_stay(e.patient_number, e.exam_date)
        here = prices.at(e)        # the prices of this exam's home and day
        priced = here.scan(e.exam_done) is not None  # False for a code that is not in the price list
        parts = [f"the exam ({money(here.scan(e.exam_done))})" if priced else "the exam"]
        amount = here.scan(e.exam_done) or 0.0
        if kind == "x-ray":
            units, needed = day_units.get((e.patient_number, e.exam_date), (0, 1))
            if not fees and units < needed:
                amount += here.setup
                parts.append(f"the set-up fee ({money(here.setup)})")
            trip_fees = month.trip_fee_lines(e.trip_number, e.patient_number)
            if trip_fees and not any(month.exam_lines(x) for x in month.finished_on_trip(e.trip_number) if x.patient_number == e.patient_number and prices.kind(x.exam_done) == "x-ray"):
                fees += trip_fees  # the trip fee was billed for this exam alone
            if not trip_fees and month.trip(e.trip_number) is not None:
                n = len(xray_patients(month, prices, e.trip_number))
                others = [x for x in month.finished_on_trip(e.trip_number) if x.patient_number == e.patient_number and x.exam_number != e.exam_number and prices.kind(x.exam_done) == "x-ray"]
                if not others:
                    amount += here.trip_share(n)
                    parts.append(f"the patient's share of the trip fee ({money(here.trip_share(n))})")
        if on_stay:
            amount, note = None, NO_PUBLIC_PRICE
            step = "The patient was on a covered skilled stay. Send an invoice to the home."
            who = "Billing"
        elif payer == MEDICARE and not priced:
            amount, note = None, NO_PUBLIC_PRICE
            step = f"First check that it wasn't billed after {settings.claims_through}, and that the patient's coverage is right. Then bill Medicare. Our price list has no price for this code."
            who = "Billing"
        elif payer == MEDICARE:
            amount, note = cents(amount), ""
            step = f"First check that it wasn't billed after {settings.claims_through}, and that the patient's coverage is right. Then bill Medicare for " + ", ".join(parts) + "."
            who = "Billing"
        else:
            amount, note = None, NO_PUBLIC_PRICE
            step = f"Bill the patient's plan ({payer}). Check the plan's own last day to bill."
            who = "Billing"
        if fees:
            what = "The exam is finished and the report is signed. A fee was billed for it. The exam itself was not billed."
            supports = "The order, the exam record, the signed report and the bill for the fee."
            missing = "A bill line for the exam itself."
        else:
            what = "The exam is finished and the report is signed. No bill and no home invoice names this exam."
            supports = "The order, the exam record and the signed report."
            missing = "A bill, or an invoice to the home."
        out.append(exam_finding(
            mod, month, prices, e, payer=payer,
            what=what,
            claim_lines=refs(fees),
            supports=supports,
            missing=missing,
            sure=CLEAR, total=COLLECT, amount=amount, amount_note=note,
            who=who, next_step=step,
            last_day=last_day_to_bill(e.exam_date) if payer == MEDICARE and not on_stay else None,
        ))
    return out, len(exams)
