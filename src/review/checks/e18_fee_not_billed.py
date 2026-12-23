"""E18: a billed x-ray has no set-up fee, or an x-ray trip has no trip fee."""
from __future__ import annotations

import sys

from ..findings import CLEAR, COLLECT, NO_PUBLIC_PRICE, last_day_to_bill, money, refs, xray_patients
from ..model import MEDICARE
from ..prices import cents
from ._base import billed_exams, exam_finding, setup_groups, trip_finding

KEY, CATALOG, GROUP, ORDER = "E18", "E18", 3, 2
TITLE = "A billed x-ray has no set-up fee, or an x-ray trip has no trip fee"
UNIT = "billed x-rays, and x-ray trips"
RULE = "Medicare pays a set-up fee for each portable x-ray exam, and one trip fee for each trip that took the x-ray machine to the patients."
SOURCE = "Medicare Claims Processing Manual, chapter 13, sections 90.3.4 and 90.4"


def run(month, prices, settings):
    mod = sys.modules[__name__]
    out = []
    xrays = [e for e in billed_exams(month) if prices.kind(e.exam_done) == "x-ray"]
    # A set-up line with 2 units covers two x-ray exams of one patient on one day.
    # So count the units for the day. Then list the billed x-rays with no set-up
    # line of their own, as many as the day is short.
    short: list = []
    for g in setup_groups(month, prices):
        billed = [e for e in g["exams"] if month.exam_lines(e)]
        missing = len(billed) - sum(c.units for c in g["lines"])
        bare = [e for e in billed if not month.setup_lines(e)]
        short += bare[:max(missing, 0)]
    for e in xrays:
        if e not in short:
            continue
        lines = month.exam_lines(e)
        medicare = lines[0].payer == MEDICARE
        out.append(exam_finding(
            mod, month, prices, e,
            key=f"{KEY}:setup:{e.exam_number}",
            what="The x-ray was billed. No set-up fee was billed with it.",
            claim_lines=refs(lines),
            supports="The exam record and the bill for the x-ray.",
            missing="A set-up fee line (code Q0092).",
            sure=CLEAR, total=COLLECT, amount=prices.setup if medicare else None, amount_note="" if medicare else NO_PUBLIC_PRICE,
            who="Billing",
            next_step=f"Add the set-up fee ({money(prices.setup)}) to the bill." if medicare else "Add the set-up fee to the bill, if the plan pays it.",
            last_day=last_day_to_bill(e.exam_date) if medicare else None,
        ))
    trips = []
    for t in month.trips:
        patients = xray_patients(month, prices, t.trip_number)
        billed = [p for p in patients if any(month.exam_lines(e) for e in month.finished() if e.trip_number == t.trip_number and e.patient_number == p and prices.kind(e.exam_done) == "x-ray")]
        if not billed or "x-ray" not in t.equipment:
            continue
        trips.append(t)
        if month.trip_fee_lines(t.trip_number):
            continue
        n = len(patients)
        payers = {}
        exam_lines = []
        for e in month.finished():
            if e.trip_number == t.trip_number and e.patient_number in billed and prices.kind(e.exam_done) == "x-ray":
                ls = month.exam_lines(e)
                exam_lines += ls
                if ls:
                    payers[e.patient_number] = ls[0].payer
        medicare_patients = [p for p, payer in payers.items() if payer == MEDICARE]
        amount = cents(prices.trip_share(n) * len(medicare_patients)) if medicare_patients else None
        f = trip_finding(
            mod, month, prices, t.trip_number, exam_lines,
            key=f"{KEY}:trip:{t.trip_number}",
            what=f"The x-ray machine went to the home for {n} patient{'s' if n != 1 else ''}. The x-ray was billed. No trip fee was billed.",
            claim_lines=refs(exam_lines),
            supports="The trip record and the bill for the x-ray.",
            missing="A trip fee line (code R0070 for one patient, R0075 for a shared trip).",
            sure=CLEAR, total=COLLECT, amount=amount, amount_note="" if medicare_patients else NO_PUBLIC_PRICE,
            who="Billing",
            next_step=f"Add the trip fee to the bill: {money(prices.trip_share(n))}" + (" for each patient." if n > 1 else "."),
            last_day=last_day_to_bill(t.trip_date) if medicare_patients else None,
        )
        out.append(f)
    return out, len(xrays) + len(trips)
