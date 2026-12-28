"""E23, second part: a trip fee or a set-up fee was paid twice.

One patient has two paid trip fees for one trip. Or a patient's day has more
paid set-up fees than x-ray exams. This part speaks only when the exam itself
is not billed twice. A whole claim sent twice is one finding, in the first part.
"""
from __future__ import annotations

import sys

from ..findings import CLEAR, GO_BACK, NO_PUBLIC_PRICE, refs, xray_patients
from ..model import MEDICARE
from ..prices import cents
from ._base import exam_finding, trip_finding
from .e23a_exam_billed_twice import billed_twice, extra_trip_fees

KEY, CATALOG, GROUP, ORDER = "E23b", "E23", 2, 4
RULE_ID = "PXR-005"  # its rule in rulebook/rules
TITLE = "A trip fee or a set-up fee was paid twice"
UNIT = "paid trip fee and set-up fee lines"
RULE = "Medicare pays one share of the trip fee for each patient on a trip, and one set-up fee for each x-ray exam. A second paid fee is a duplicate."
SOURCE = "Medicare Claims Processing Manual, chapter 1, sections 120.1 and 120.2; chapter 13, sections 90.3.4 and 90.4"


def run(month, prices, settings):
    mod = sys.modules[__name__]
    out = []
    read = sum(1 for c in month.claims if c.status == "paid" and (c.is_trip_fee or c.is_setup))
    twice, set_ups, _ = billed_twice(month, prices)
    with_the_exam = {(d["exam"].trip_number, d["exam"].patient_number) for d in twice if d["trip_lines"]}
    # Trip fees: one patient, one trip, more than one paid fee.
    for t in month.trips:  # a trip that is not on record is listed once, by check E12a
        for p in xray_patients(month, prices, t.trip_number):  # a patient with no x-ray is listed by check E16
            paid = sorted((c for c in month.trip_fee_lines(t.trip_number, p) if c.status == "paid"), key=lambda c: (c.claim_number, c.line))
            units = sum(c.units for c in paid)
            if units < 2 or (t.trip_number, p) in with_the_exam:
                continue  # the exam was billed twice too: the first part names it all
            if any(c.payer != MEDICARE for c in paid):
                amount, note = None, NO_PUBLIC_PRICE
            else:
                amount, note = cents(extra_trip_fees(prices, paid)), ""
            out.append(trip_finding(
                mod, month, prices, t.trip_number, paid,
                key=f"{KEY}:trip:{t.trip_number}:{p}",
                what=f"{units} trip fees were paid for {p} on this trip. A patient has one share of one trip.",
                claim_lines=refs(paid),
                supports="The trip record: one trip. The bills: more than one paid trip fee for this patient.",
                missing="Nothing is missing. The trip fee was paid more than once.",
                sure=CLEAR, total=GO_BACK, amount=amount, amount_note=note,
                who="Billing", next_step="The payment for the extra trip fee has to go back. Bill one trip fee for each patient on a trip.",
            ))
    # Set-up fees: more paid for the patient's day than x-ray exams were done.
    for s in set_ups:
        g, lines = s["group"], s["lines"]
        exams = len(g["exams"])
        units = sum(c.units for c in lines)
        e = next(x for x in g["exams"] if x.exam_number == lines[-1].exam_number)
        if any(c.payer != MEDICARE for c in lines):
            amount, note = None, NO_PUBLIC_PRICE
        else:
            amount, note = cents(prices.at(e).setup * s["units"]), ""
        out.append(exam_finding(
            mod, month, prices, e,
            key=f"{KEY}:setup:{e.exam_number}",
            what=f"{units} set-up fees were paid for {g['patient']} on this day. The patient had {exams} x-ray exam{'s' if exams != 1 else ''}.",
            claim_lines=refs(lines),
            supports=f"The exam records: {exams} x-ray exam{'s' if exams != 1 else ''} for this patient on this day.",
            missing="Nothing is missing. The set-up fee was paid more often than x-rays were done.",
            sure=CLEAR, total=GO_BACK, amount=amount, amount_note=note,
            who="Billing", next_step="The payment for the extra set-up fee has to go back. Bill one set-up fee for each x-ray exam.",
        ))
    return out, read
