"""E16: a trip fee or a set-up fee was billed for an ultrasound or an EKG."""
from __future__ import annotations

import sys

from ..findings import CLEAR, DENIED_NO_AMOUNT, GO_BACK, NO_PUBLIC_PRICE, NO_TOTAL, refs, xray_patients
from ..model import MEDICARE
from ._base import exam_finding, trip_finding
from .e24_billed_not_done import cancelled_and_billed

KEY, CATALOG, GROUP, ORDER = "E16", "E16", 2, 3
RULE_ID = "PXR-004"  # its rule in rulebook/rules
TITLE = "A trip or set-up fee was billed for an ultrasound or an EKG"
UNIT = "trip fee and set-up fee lines"
RULE = "The trip fee and the set-up fee are for a portable x-ray machine only. Medicare doesn't pay either fee for an ultrasound or for an EKG."
SOURCE = "Medicare Claims Processing Manual, chapter 13, sections 90.3.4 and 90.4; Noridian's pages for portable x-ray suppliers and for testing facilities"


def _money(prices, line):
    if line.status != "paid":
        return NO_TOTAL, None, DENIED_NO_AMOUNT, "The line was denied, so nothing has to go back. Stop billing this fee with an ultrasound or an EKG."
    if line.payer != MEDICARE:
        return GO_BACK, None, NO_PUBLIC_PRICE, "Ask the plan what it paid for this fee. Stop billing it with an ultrasound or an EKG."
    return GO_BACK, prices.line_price(line), "", "Correct the bill. Stop billing this fee with an ultrasound or an EKG."


def run(month, prices, settings):
    mod = sys.modules[__name__]
    out, read = [], 0
    named_by_e24 = {x.ref for d in cancelled_and_billed(month, prices).values() for x in d["lines"]}
    for c in month.claims:
        if c.ref in named_by_e24:
            continue  # a fee for a cancelled exam that was billed: listed once, by check E24
        if c.is_trip_fee:
            if month.trip(c.trip_number) is None:
                continue  # no trip on record: listed once, by check E12a
            read += 1
            if c.patient_number in xray_patients(month, prices, c.trip_number):
                continue
            exams = [e for e in month.finished_on_trip(c.trip_number) if e.patient_number == c.patient_number]
            if any(prices.kind(e.exam_done) == "unknown" for e in exams):
                continue  # a code that is not in our price list: we can't tell whether it was an x-ray, so we don't say it was none
            kinds = sorted({prices.kind(e.exam_done) for e in exams})
            had = " and ".join(("an " if k == "EKG" else "an ") + k for k in kinds) if kinds else "no exam"
            total, amount, note, step = _money(prices, c)
            out.append(trip_finding(
                mod, month, prices, c.trip_number, [c],
                key=f"{KEY}:{c.claim_number}:{c.line}",
                exam_type=", ".join(prices.words(e.exam_done) for e in exams) or "Trip fee",
                what=f"A trip fee was billed for {c.patient_number}. On this trip the patient had {had} and no x-ray.",
                claim_lines=refs([c]),
                supports="The trip record and the exam records: no x-ray for this patient on this trip.",
                missing="Nothing is missing. The fee doesn't fit the exam.",
                sure=CLEAR, total=total, amount=amount, amount_note=note,
                who="Billing", next_step=step,
            ))
        elif c.is_setup:
            read += 1
            e = month.exam(c.exam_number)
            if e is None or prices.kind(e.exam_done) in ("x-ray", "unknown"):
                continue  # "unknown": a code that is not in our price list. We can't tell what kind of exam it was.
            total, amount, note, step = _money(prices, c)
            kind = prices.kind(e.exam_done)
            out.append(exam_finding(
                mod, month, prices, e,
                key=f"{KEY}:{c.claim_number}:{c.line}",
                what=f"A set-up fee was billed with an {kind}. The set-up fee is for an x-ray machine.",
                claim_lines=refs([c]),
                supports=f"The exam record: the exam was an {kind}.",
                missing="Nothing is missing. The fee doesn't fit the exam.",
                sure=CLEAR, total=total, amount=amount, amount_note=note,
                who="Billing", next_step=step,
            ))
    return out, read
