"""Small helpers the checks share."""
from __future__ import annotations

from ..findings import Finding, exam_type
from ..model import MEDICARE, Exam, Month
from ..prices import Prices


def billed_exams(month: Month) -> list[Exam]:
    """Finished exams with at least one exam line on a bill."""
    return [e for e in month.finished() if month.exam_lines(e)]


def payer_of(month: Month, exam: Exam) -> str:
    lines = month.lines_for_exam(exam)
    if lines:
        return lines[0].payer
    cov = month.coverage_on(exam.patient_number, exam.exam_date)
    return cov.payer if cov else "Unknown"


def exam_finding(mod, month: Month, prices: Prices, exam: Exam, **kw) -> Finding:
    return Finding(
        check=mod.KEY,
        key=kw.pop("key", f"{mod.KEY}:{exam.exam_number}"),
        group=mod.GROUP,
        subject=f"Exam {exam.exam_number}",
        day=exam.exam_date,
        home=exam.home,
        exam_type=exam_type(prices, exam.exam_done),
        payer=kw.pop("payer", None) or payer_of(month, exam),
        rule=kw.pop("rule", mod.RULE),
        source=kw.pop("source", mod.SOURCE),
        **kw,
    )


def setup_groups(month: Month, prices: Prices) -> list[dict]:
    """The set-up fees, counted the way they are billed: for one patient on one
    day. A set-up line names one exam, and with 2 units it covers two x-ray
    exams of that patient on that day. So the count is made for the day, not
    for the exam.

    Each group has the patient's finished x-ray exams of the day and the
    set-up lines that name one of them."""
    groups: dict[tuple[str, object], dict] = {}
    for e in month.finished():
        if prices.kind(e.exam_done) == "x-ray":
            g = groups.setdefault((e.patient_number, e.exam_date), {"patient": e.patient_number, "day": e.exam_date, "exams": [], "lines": []})
            g["exams"].append(e)
    for g in groups.values():
        numbers = {e.exam_number for e in g["exams"]}
        g["lines"] = [c for c in month.claims if c.is_setup and c.exam_number in numbers]
    return list(groups.values())


def is_medicare(payer: str) -> bool:
    return payer == MEDICARE


def trip_finding(mod, month: Month, prices: Prices, trip_number: str, lines, **kw) -> Finding:
    trip = month.trip(trip_number)
    day = trip.trip_date if trip else (lines[0].service_date if lines else None)
    home = trip.home if trip else ""
    if not home and lines:
        ex = [e for e in month.exams if e.trip_number == trip_number]
        home = ex[0].home if ex else ""
    payers = sorted({c.payer for c in lines})
    return Finding(
        check=mod.KEY,
        key=kw.pop("key", f"{mod.KEY}:{trip_number}"),
        group=mod.GROUP,
        subject=f"Trip {trip_number}",
        day=day,
        home=home,
        exam_type=kw.pop("exam_type", "Trip fee"),
        payer=", ".join(payers) if payers else "",
        rule=kw.pop("rule", mod.RULE),
        source=kw.pop("source", mod.SOURCE),
        **kw,
    )


def medicare_difference(prices: Prices, lines, right_patients: int):
    """For the paid Medicare trip fee lines: what was billed less what fits the trip
    record. Returns (difference, how many lines had a public price)."""
    diff, priced = 0.0, 0
    for c in lines:
        if c.payer != MEDICARE or c.status != "paid":
            continue
        billed = prices.line_price(c)
        if billed is None:
            continue
        diff += billed - prices.trip_share(right_patients)
        priced += 1
    return round(diff + 1e-9, 2), priced
