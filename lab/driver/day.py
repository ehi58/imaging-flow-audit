"""One synthetic lab day, built with the repo's generator.

The same seed gives the same day: 3 facilities, 20 residents and 30 exams by
default. Each exam gives one order and one final report. The records come from
`flow.pipeline.build` (clean, no planted errors). Only their times are moved
onto the lab day, and the control IDs carry the seed.
"""
from __future__ import annotations

import random
import sys
from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from flow import hl7_messages, pipeline, vocab  # noqa: E402

UTC = timezone.utc
SOURCE_WINDOW = (date(2025, 1, 1), date(2025, 6, 30))  # where the generator's exams are taken from


@dataclass(frozen=True)
class Event:
    at: datetime          # lab time, UTC
    channel: str          # "orders" or "results"
    control_id: str
    accession: str
    message: str


@dataclass
class Day:
    seed: int
    start: datetime
    events: list[Event]
    exams: list           # flow.orders.Exam, re-timed
    patients: dict        # mrn -> flow.registration.Patient
    coverage: list        # flow.registration.Coverage for the day's residents
    generated: object

    @property
    def end(self) -> datetime:
        return self.events[-1].at


def build(seed: int, day_start: datetime, *, facilities: int = 3, residents: int = 20, exams: int = 30, order_hours: float = 6.0) -> Day:
    """`day_start` is 08:00 on the lab day, with an offset. Orders spread over `order_hours`."""
    g = pipeline.build(seed, SOURCE_WINDOW, inject=False)
    v = vocab.load()
    rng = random.Random(seed * 7919 + 11)
    patients = {p.mrn: p for p in g.patients}
    performed = [e for e in g.exams if e.control == "NW" and e.accession in g.reports]
    fac = sorted({e.facility_id for e in performed})[:facilities]
    pool = [e for e in performed if e.facility_id in fac]
    mrns: list[str] = []
    for e in pool:  # residents in order of first exam, spread over the facilities
        if e.mrn not in mrns:
            mrns.append(e.mrn)
    by_fac = {f: [m for m in mrns if patients[m].facility_id == f] for f in fac}
    chosen: list[str] = []
    while len(chosen) < residents and any(by_fac.values()):
        for f in fac:
            if by_fac[f] and len(chosen) < residents:
                chosen.append(by_fac[f].pop(0))
    picked: list = []
    per_resident: dict[str, int] = {}
    for e in pool:
        if e.mrn in chosen and per_resident.get(e.mrn, 0) < 2 and len(picked) < exams:
            picked.append(e)
            per_resident[e.mrn] = per_resident.get(e.mrn, 0) + 1
    if len(picked) < exams or len(chosen) < residents:
        raise ValueError(f"the generator gave {len(picked)} exams for {len(chosen)} residents; wanted {exams} and {residents}")

    start = day_start.astimezone(UTC)
    naive = lambda dt: dt.astimezone(UTC).replace(tzinfo=None)  # the generator writes times with no offset  # noqa: E731
    offsets = sorted(rng.uniform(0, order_hours * 3600) for _ in picked)
    events: list[Event] = []
    moved = []
    for i, (e, off) in enumerate(zip(picked, offsets), start=1):
        ordered = start + timedelta(seconds=round(off))
        exam_at = ordered + timedelta(minutes=rng.randint(30, 60))
        final_at = exam_at + timedelta(minutes=rng.randint(20, 60))
        e2 = replace(e, order_datetime=naive(ordered), scheduled_datetime=naive(ordered + timedelta(minutes=25)), exam_datetime=naive(exam_at))
        moved.append(e2)
        p = patients[e.mrn]
        o = hl7_messages.OrderFacts(e2.placer_order_number, e2.filler_order_number, e2.accession, e2.study_instance_uid, e2.order_datetime, e2.scheduled_datetime,
                                    e2.cpt, e2.description, e2.laterality, e2.ordering_npi, e2.ordering_family, e2.ordering_given, e2.reason)
        r = replace(g.reports[e.accession], exam_datetime=naive(exam_at), report_datetime=naive(final_at))
        oid, rid = f"ORD{seed:03d}{i:04d}", f"RPT{seed:03d}{i:04d}"
        # The source sends a little after the event: 20 to 90 lab seconds.
        events.append(Event(ordered + timedelta(seconds=rng.randint(20, 90)), "orders", oid, e2.accession,
                            hl7_messages.order_v28(p, o, v, control_id=oid, now=naive(ordered + timedelta(seconds=15)))))
        events.append(Event(final_at + timedelta(seconds=rng.randint(20, 90)), "results", rid, e2.accession,
                            hl7_messages.report_v28(p, o, r, v, control_id=rid, now=naive(final_at + timedelta(seconds=15)))))
    events.sort(key=lambda ev: ev.at)
    day_mrns = {e.mrn for e in moved}
    return Day(seed, start, events, moved, patients, [c for c in g.coverage if c.mrn in day_mrns], g)


def coverage_resource(c) -> dict:
    """A FHIR R4 Coverage for the facility's census. IDs only; synthetic."""
    body = {
        "resourceType": "Coverage", "id": "cov-" + c.coverage_id.replace("_", "-"), "status": "active",
        "meta": {"tag": [{"system": "urn:lab", "code": "synthetic"}]},
        "subscriberId": c.member_id,
        "beneficiary": {"identifier": {"system": "urn:lab:mrn", "value": c.mrn}},
        "payor": [{"identifier": {"system": "urn:lab:payer", "value": c.payer_id}}],
        "order": c.priority,
        "period": {"start": c.start_date.isoformat(), "end": c.end_date.isoformat()},
    }
    return body
