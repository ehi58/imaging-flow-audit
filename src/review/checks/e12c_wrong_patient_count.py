"""A shared trip was billed with the wrong patient count. Catalog: E12 (count modifier), at the export grain."""
from __future__ import annotations

import sys

from ..findings import CLEAR, COLLECT, GO_BACK, NO_PUBLIC_PRICE, money, refs
from ._base import medicare_difference, payer_words, trip_finding
from .e12b_shared_trip_billed_as_single import is_billed_as_single, trips_to_read

KEY, CATALOG, GROUP, ORDER = "E12c", "E12", 2, 2
RULE_ID = "PXR-002"  # its rule in rulebook/rules
TITLE = "A shared trip was billed with the wrong patient count"
UNIT = "x-ray trips with a trip fee on a bill"
RULE = "The count is every patient x-rayed on the trip, whoever pays: Medicare Part A, Medicare Part B, and patients with no Medicare. Six or more patients count as six."
SOURCE = "Medicare Claims Processing Manual, chapter 13, section 90.3.4"


def run(month, prices, settings):
    mod = sys.modules[__name__]
    trips = trips_to_read(month, prices)
    out = []
    for t, patients, lines in trips:
        if is_billed_as_single(patients, lines):
            continue  # listed once, by the check for one-patient trip fees
        n = min(len(patients), 6)
        wrong = [c for c in lines if c.patients_billed != n]
        if not wrong:
            continue
        billed = sorted({c.patients_billed or 0 for c in wrong})
        said = " and ".join(str(b) if b else "no count" for b in billed)
        too_few = any((c.patients_billed or 0) < n for c in wrong)
        diff, priced = medicare_difference(prices, wrong, n)
        if priced:
            total, amount, note = (GO_BACK, diff, "") if diff > 0 else (COLLECT, -diff, "")
        else:
            total, amount, note = (GO_BACK if too_few else COLLECT), None, NO_PUBLIC_PRICE
        who, covers = payer_words(prices, wrong, n, them=f"the {len(wrong)} bills")
        unbilled = [p for p in patients if not month.trip_fee_lines(t.trip_number, p) and not month.on_skilled_stay(p, t.trip_date)]
        step = f"Correct the trip fee to the code for {len(patients)} patient{'s' if len(patients) != 1 else ''}. The right fee is {money(prices.at(t).trip_share(n))} for each patient.{covers}"
        if unbilled:
            step += f" {len(unbilled)} patient{'s' if len(unbilled) != 1 else ''} on the trip had no trip fee billed. Bill that share to the patient's plan."
        out.append(trip_finding(
            mod, month, prices, t.trip_number, wrong,
            what=f"The trip fee was billed for {said} patient{'s' if billed != [1] else ''}. The trip record shows {len(patients)} x-ray patient{'s' if len(patients) != 1 else ''}.{who}",
            claim_lines=refs(wrong),
            supports=f"The trip record, the exam records and the coverage file: {len(patients)} x-ray patient{'s' if len(patients) != 1 else ''}.",
            missing="Nothing is missing. The count on the bill doesn't fit the trip record.",
            sure=CLEAR, total=total, amount=amount, amount_note=note,
            who="Billing", covers=covers.strip(),
            next_step=step,
        ))
    return out, len(trips)
