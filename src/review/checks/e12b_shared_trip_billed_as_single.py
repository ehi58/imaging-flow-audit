"""A shared trip was billed as one-patient trips. Catalog: E12, at the export grain."""
from __future__ import annotations

import sys

from ..findings import CLEAR, GO_BACK, NO_PUBLIC_PRICE, money, refs, xray_patients
from ._base import medicare_difference, payer_words, trip_finding

KEY, CATALOG, GROUP, ORDER = "E12b", "E12", 2, 1
RULE_ID = "PXR-001"  # its rule in rulebook/rules
TITLE = "A shared trip was billed as one-patient trips"
UNIT = "x-ray trips with a trip fee on a bill"
RULE = "Medicare pays one trip fee for one trip. When more than one patient is x-rayed, the fee is split among all of them. Each bill then uses the shared-trip code (R0075) with the patient count."
SOURCE = "Medicare Claims Processing Manual, chapter 13, section 90.3.4"


def trips_to_read(month, prices):
    """Trips on record with x-ray patients and a trip fee billed for one of them."""
    out = []
    for t in month.trips:
        if any(prices.kind(e.exam_done) == "unknown" for e in month.finished_on_trip(t.trip_number)):
            continue  # an exam with a code that is not in our price list: we can't tell whether it was an x-ray, so we can't count the x-ray patients
        patients = xray_patients(month, prices, t.trip_number)
        lines = [c for c in month.trip_fee_lines(t.trip_number) if c.patient_number in patients]
        if patients and lines:
            out.append((t, patients, lines))
    return out


def is_billed_as_single(patients, lines) -> bool:
    return len(patients) >= 2 and len(lines) >= 2 and all(c.code == "R0070" for c in lines)


def run(month, prices, settings):
    mod = sys.modules[__name__]
    trips = trips_to_read(month, prices)
    out = []
    for t, patients, lines in trips:
        if not is_billed_as_single(patients, lines):
            continue
        n = len(patients)
        diff, priced = medicare_difference(prices, lines, n)
        who, covers = payer_words(prices, lines, n)
        out.append(trip_finding(
            mod, month, prices, t.trip_number, lines,
            what=f"{n} patients were x-rayed on this trip. {len(lines)} bills each carry the one-patient trip fee (R0070).{who}",
            claim_lines=refs(lines),
            supports=f"The trip record and the exam records: {n} x-ray patients.",
            missing="Nothing is missing. The bills don't fit the trip record.",
            sure=CLEAR, total=GO_BACK, amount=diff if priced else None, amount_note="" if priced else NO_PUBLIC_PRICE,
            who="Billing", covers=covers.strip(),
            next_step=f"Correct each bill to the shared-trip code for {n} patients. The right fee is {money(prices.at(t).trip_share(n))} for each patient.{covers}",
        ))
    return out, len(trips)
