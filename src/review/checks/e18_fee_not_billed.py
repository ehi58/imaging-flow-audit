"""E18: a billed x-ray has no set-up fee, or an x-ray trip has no trip fee."""
from __future__ import annotations

import sys

from ..findings import CLEAR, COLLECT, NO_PUBLIC_PRICE, last_day_to_bill, money, refs, xray_patients
from ..model import MEDICARE
from ..prices import cents
from ._base import billed_exams, exam_finding, setup_groups, trip_finding

KEY, CATALOG, GROUP, ORDER = "E18", "E18", 3, 2
RULE_ID = "PXR-012"  # its rule in rulebook/rules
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
            sure=CLEAR, total=COLLECT, amount=prices.at(e).setup if medicare else None, amount_note="" if medicare else NO_PUBLIC_PRICE,
            who="Billing",
            next_step=f"Add the set-up fee ({money(prices.at(e).setup)}) to the bill." if medicare else "Add the set-up fee to the bill, if the plan pays it.",
            last_day=last_day_to_bill(e.exam_date) if medicare else None,
        ))
    trips = []
    for t in month.trips:
        if any(prices.kind(e.exam_done) == "unknown" for e in month.finished_on_trip(t.trip_number)):
            continue  # an exam with a code that is not in our price list: we can't count the x-ray patients of this trip
        patients = xray_patients(month, prices, t.trip_number)
        billed = [p for p in patients if any(month.exam_lines(e) for e in month.finished_on_trip(t.trip_number) if e.patient_number == p and prices.kind(e.exam_done) == "x-ray")]
        if not billed or "x-ray" not in t.equipment:
            continue
        trips.append(t)
        n = len(patients)
        fee_lines = [c for c in month.trip_fee_lines(t.trip_number) if c.patient_number in patients]
        if fee_lines:
            # Some patients have a trip fee. Who was left out? A patient the home pays for is not.
            left_out = [p for p in billed if not month.trip_fee_lines(t.trip_number, p) and not month.on_skilled_stay(p, t.trip_date)]
            if not left_out or any(c.patients_billed != min(n, 6) for c in fee_lines):
                continue  # nobody was left out, or the count is wrong and E12b or E12c names the trip
            payer_of = {}
            for e in month.finished():
                if e.trip_number == t.trip_number and e.patient_number in left_out and prices.kind(e.exam_done) == "x-ray" and month.exam_lines(e):
                    payer_of.setdefault(e.patient_number, month.exam_lines(e)[0].payer)
            on_medicare = [p for p in left_out if payer_of.get(p) == MEDICARE]
            others = len(left_out) - len(on_medicare)
            k = len(left_out)
            step = f"Add the trip fee for {'that patient' if k == 1 else 'those patients'}, with the code for {n} patients: {money(prices.at(t).trip_share(n))} for each."
            if others and on_medicare:
                step += f" {others} of them {'is' if others == 1 else 'are'} on another plan, with no public price."
            out.append(trip_finding(
                mod, month, prices, t.trip_number, fee_lines,
                key=f"{KEY}:trip:{t.trip_number}",
                what=f"{n} patients were x-rayed on this trip. {k} of them {'has' if k == 1 else 'have'} no trip fee on the bill ({', '.join(left_out)}).",
                claim_lines=refs(fee_lines),
                supports=f"The trip record and the exam records: {n} x-ray patients. The bills of the other patients carry the trip fee.",
                missing=f"A trip fee line for {', '.join(left_out)}.",
                sure=CLEAR, total=COLLECT,
                amount=cents(prices.at(t).trip_share(n) * len(on_medicare)) if on_medicare else None, amount_note="" if on_medicare else NO_PUBLIC_PRICE,
                who="Billing", next_step=step,
                last_day=last_day_to_bill(t.trip_date) if on_medicare else None,
            ))
            out[-1].payer = ", ".join(sorted({payer_of[p] for p in left_out if p in payer_of}))  # the payers of the patients left out
            continue
        payers = {}
        exam_lines = []
        for e in month.finished():
            if e.trip_number == t.trip_number and e.patient_number in billed and prices.kind(e.exam_done) == "x-ray":
                ls = month.exam_lines(e)
                exam_lines += ls
                if ls:
                    payers[e.patient_number] = ls[0].payer
        medicare_patients = [p for p, payer in payers.items() if payer == MEDICARE]
        amount = cents(prices.at(t).trip_share(n) * len(medicare_patients)) if medicare_patients else None
        f = trip_finding(
            mod, month, prices, t.trip_number, exam_lines,
            key=f"{KEY}:trip:{t.trip_number}",
            what=f"The x-ray machine went to the home for {n} patient{'s' if n != 1 else ''}. The x-ray was billed. No trip fee was billed.",
            claim_lines=refs(exam_lines),
            supports="The trip record and the bill for the x-ray.",
            missing="A trip fee line (code R0070 for one patient, R0075 for a shared trip).",
            sure=CLEAR, total=COLLECT, amount=amount, amount_note="" if medicare_patients else NO_PUBLIC_PRICE,
            who="Billing",
            next_step=f"Add the trip fee to the bill: {money(prices.at(t).trip_share(n))}" + (" for each patient." if n > 1 else "."),
            last_day=last_day_to_bill(t.trip_date) if medicare_patients else None,
        )
        out.append(f)
    return out, len(xrays) + len(trips)
