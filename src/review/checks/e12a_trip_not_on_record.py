"""A trip fee was billed and no trip is on record. Catalog: E12 (transport with no stop), at the export grain."""
from __future__ import annotations

import sys

from ..findings import AT_RISK, CLEAR, NO_PUBLIC_PRICE, refs
from ..model import MEDICARE
from ..prices import cents
from ._base import trip_finding

KEY, CATALOG, GROUP, ORDER = "E12a", "E12", 1, 4
RULE_ID = "PXR-023"  # its rule in rulebook/rules
TITLE = "A trip fee was billed and no trip is on record"
UNIT = "trips with a trip fee on a bill"
RULE = "A trip fee is paid only when the x-ray machine was really taken to the patient. The trip record is the proof."
SOURCE = "Medicare Claims Processing Manual, chapter 13, section 90.3.4"


def run(month, prices, settings):
    mod = sys.modules[__name__]
    by_trip: dict[str, list] = {}
    for c in month.claims:
        if c.is_trip_fee:
            by_trip.setdefault(c.trip_number, []).append(c)
    out = []
    for trip_number, lines in by_trip.items():
        if month.trip(trip_number) is not None:
            continue
        priced = [c for c in lines if c.payer == MEDICARE and c.status == "paid" and prices.line_price(c) is not None]
        amount = cents(sum(prices.line_price(c) for c in priced)) if priced else None
        out.append(trip_finding(
            mod, month, prices, trip_number, lines,
            what=f"A trip fee was billed for trip {trip_number or '(no number)'}. The trips file has no such trip.",
            claim_lines=refs(lines),
            supports="The bill and the exam record.",
            missing="The trip record.",
            sure=CLEAR, total=AT_RISK, amount=amount, amount_note="" if priced else NO_PUBLIC_PRICE,
            who="Dispatch",
            next_step="Find the dispatch log for that day. Add the trip to the record, or correct the bill.",
        ))
    return out, len(by_trip)
