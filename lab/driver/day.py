"""One synthetic lab day, built with the repo's generator.

The same seed gives the same day: 3 facilities, 20 residents and 30 exams by
default. Each exam gives one order and one final report. The records come from
`flow.pipeline.build` (clean, no planted errors). Only their times are moved
onto the lab day, and the control IDs carry the seed.

A `Feed` says how the source writes its messages: the HL7 version, whether its
times carry a UTC offset, and whether its orders carry a priority. The default
feed is v2.8 with offsets and priorities. The lab keeps one feed with no offsets
and one with no priority, to exercise the monitor's "assumed" and "priority
missing" paths.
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
VERSIONS = ("2.3", "2.5.1", "2.8")
# The share of orders that are STAT. It is an example for the lab, not a measured rate.
STAT_SHARE = 0.2
PRIORITY_CODE = {"STAT": "S", "ROUTINE": "R"}   # HL7 table 0485 and the TQ priority component


@dataclass(frozen=True)
class Feed:
    version: str = "2.8"                # 2.3, 2.5.1 or 2.8
    utc_offset: str | None = "-0500"    # written on every time; None is the feed with no offsets
    local_offset: str = "-0500"         # the wall clock the source writes its times in
    with_priority: bool = True          # False is the feed whose orders carry no priority
    stat_share: float = STAT_SHARE

    def __post_init__(self):
        if self.version not in VERSIONS:
            raise ValueError(f"the lab writes HL7 {', '.join(VERSIONS)}; not {self.version!r}")


DEFAULT_FEED = Feed()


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
    feed: Feed = DEFAULT_FEED
    priorities: dict | None = None    # accession -> STAT or ROUTINE (what the order was meant to be, whether or not it says so)
    exam_times: dict | None = None    # accession -> when the x-ray unit does the exam, lab time, UTC
    order_ids: dict | None = None     # accession -> the order's control ID

    @property
    def end(self) -> datetime:
        return self.events[-1].at


def _offset_tz(offset: str) -> timezone:
    sign = -1 if offset[0] == "-" else 1
    return timezone(sign * timedelta(hours=int(offset[1:3]), minutes=int(offset[3:5])))


def set_field(message: str, segment: str, number: int, value: str, *, component: int | None = None) -> str:
    """Set one field (or one component of it) in the first `segment` of an ER7 message."""
    out, done = [], False
    for line in message.split("\r"):
        fields = line.split("|")
        if not done and fields[0] == segment:
            i = number - 1 if segment == "MSH" else number
            fields += [""] * (i + 1 - len(fields))
            if component is None:
                fields[i] = value
            else:
                parts = fields[i].split("^")
                parts += [""] * (component - len(parts))
                parts[component - 1] = value
                fields[i] = "^".join(parts)
            line, done = "|".join(fields), True
        out.append(line)
    if not done:
        raise ValueError(f"the message has no {segment} segment")
    return "\r".join(out)


def with_priority(order: str, version: str, priority: str) -> str:
    """Write STAT or ROUTINE into the field this HL7 version uses (docs/lab/hl7-versions.md)."""
    code = PRIORITY_CODE[priority]
    if version == "2.8":
        return set_field(order, "TQ1", 9, f"{code}^{'Stat' if code == 'S' else 'Routine'}^HL70485")
    return set_field(order, "ORC", 7, code, component=6)   # ORM^O01 has no TQ1 segment in v2.3 and v2.5.1


def build_messages(feed: Feed, p, o, r, v, *, order_id: str, report_id: str, order_sent: datetime, report_sent: datetime, priority: str | None) -> tuple[str, str]:
    """The order and the final report for one exam, in the feed's HL7 version. Times are the source's local times."""
    with hl7_messages.utc_offset(feed.utc_offset):
        if feed.version == "2.8":
            order = hl7_messages.order_v28(p, o, v, control_id=order_id, now=order_sent)
            report = hl7_messages.report_v28(p, o, r, v, control_id=report_id, now=report_sent)
        elif feed.version == "2.5.1":
            order = hl7_messages.order_v251(p, o, v, control_id=order_id, now=order_sent)
            report = hl7_messages.report_v251(p, o, r, v, control_id=report_id, now=report_sent)
        else:
            order = hl7_messages.order_v23(p, o, v, control_id=order_id, now=order_sent)
            # The generator has no v2.3 report. A v2.3 sender writes the same fields the v2.5.1 form uses,
            # with MSH-12 = 2.3 and no structure component in MSH-9 (v2.3.1 added it).
            report = hl7_messages.report_v251(p, o, r, v, control_id=report_id, now=report_sent)
            report = set_field(set_field(report, "MSH", 12, "2.3"), "MSH", 9, "ORU^R01")
    if priority and feed.with_priority:
        order = with_priority(order, feed.version, priority)
    return order, report


def build(seed: int, day_start: datetime, *, facilities: int = 3, residents: int = 20, exams: int = 30, order_hours: float = 6.0,
          feed: Feed = DEFAULT_FEED, id_tag: str = "") -> Day:
    """`day_start` is 08:00 on the lab day, with an offset. Orders spread over `order_hours`.

    `id_tag` goes into every control ID, for a second client's day.
    """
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
    chosen_set = set(chosen)
    picked: list = []
    per_resident: dict[str, int] = {}
    for e in pool:
        if e.mrn in chosen_set and per_resident.get(e.mrn, 0) < 2 and len(picked) < exams:
            picked.append(e)
            per_resident[e.mrn] = per_resident.get(e.mrn, 0) + 1
    if len(picked) < exams or len(chosen) < residents:
        raise ValueError(f"the generator gave {len(picked)} exams for {len(chosen)} residents; wanted {exams} and {residents}")

    start = day_start.astimezone(UTC)
    tz = _offset_tz(feed.local_offset)
    local = lambda dt: dt.astimezone(tz).replace(tzinfo=None)  # the source writes its own wall-clock time  # noqa: E731
    offsets = sorted(rng.uniform(0, order_hours * 3600) for _ in picked)
    stat = set(random.Random(seed * 104729 + 7).sample(range(len(picked)), round(len(picked) * feed.stat_share)))
    events: list[Event] = []
    moved, priorities, exam_times, order_ids = [], {}, {}, {}
    for i, (e, off) in enumerate(zip(picked, offsets), start=1):
        ordered = start + timedelta(seconds=round(off))
        exam_at = ordered + timedelta(minutes=rng.randint(30, 60))
        final_at = exam_at + timedelta(minutes=rng.randint(20, 60))
        e2 = replace(e, order_datetime=local(ordered), scheduled_datetime=local(ordered + timedelta(minutes=25)), exam_datetime=local(exam_at))
        moved.append(e2)
        p = patients[e.mrn]
        o = hl7_messages.OrderFacts(e2.placer_order_number, e2.filler_order_number, e2.accession, e2.study_instance_uid, e2.order_datetime, e2.scheduled_datetime,
                                    e2.cpt, e2.description, e2.laterality, e2.ordering_npi, e2.ordering_family, e2.ordering_given, e2.reason)
        r = replace(g.reports[e.accession], exam_datetime=local(exam_at), report_datetime=local(final_at))
        oid, rid = f"ORD{id_tag}{seed:03d}{i:04d}", f"RPT{id_tag}{seed:03d}{i:04d}"
        priority = "STAT" if (i - 1) in stat else "ROUTINE"
        order, report = build_messages(feed, p, o, r, v, order_id=oid, report_id=rid, order_sent=local(ordered + timedelta(seconds=15)),
                                       report_sent=local(final_at + timedelta(seconds=15)), priority=priority)
        priorities[e2.accession], exam_times[e2.accession], order_ids[e2.accession] = priority, exam_at, oid
        # The source sends a little after the event: 20 to 90 lab seconds.
        events.append(Event(ordered + timedelta(seconds=rng.randint(20, 90)), "orders", oid, e2.accession, order))
        events.append(Event(final_at + timedelta(seconds=rng.randint(20, 90)), "results", rid, e2.accession, report))
    events.sort(key=lambda ev: ev.at)
    day_mrns = {e.mrn for e in moved}
    return Day(seed, start, events, moved, patients, [c for c in g.coverage if c.mrn in day_mrns], g, feed, priorities, exam_times, order_ids)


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
