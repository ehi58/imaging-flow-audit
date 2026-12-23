"""E25: every order on file for a billed exam is dated after the exam."""
from __future__ import annotations

import sys

from ..content import long_date
from ..findings import AT_RISK, PERSON, billed_for_exam, refs
from ._base import billed_exams, exam_finding

KEY, CATALOG, GROUP, ORDER = "E25", "E25", 1, 5
TITLE = "The order is dated after the exam"
UNIT = "billed exams with a dated order"
RULE = "An exam is done on the order of the patient's practitioner, so the order comes first. An order by phone counts. Then both offices note the call in their records."
SOURCE = "42 CFR 486.106(a) and 410.32(a); Medicare Benefit Policy Manual, chapter 15, section 80.6.1"


def order_days(month, exam) -> list:
    """The dates of every order row for the exam that was not cancelled: the order
    in force, and any order it replaced."""
    rows = [o for o in month.orders if o.exam_number == exam.exam_number and o.status != "cancelled"]
    rows = rows or [o for o in month.orders if exam.order_number and o.order_number == exam.order_number and o.status != "cancelled"]
    return [o.order_date for o in rows if o.order_date is not None]


def run(month, prices, settings):
    mod = sys.modules[__name__]
    out, read = [], 0
    for e in billed_exams(month):
        if month.order_for(e) is None:
            continue  # no order at all: check E04 names it
        days = order_days(month, e)
        if not days:
            continue  # an order with no date can't be compared
        read += 1
        first = min(days)
        if first <= e.exam_date:
            continue
        late = (first - e.exam_date).days
        lines, amount, note = billed_for_exam(month, prices, e)
        out.append(exam_finding(
            mod, month, prices, e,
            what=f"The order is dated {long_date(first)}. The exam was done on {long_date(e.exam_date)}, {late} day{'s' if late != 1 else ''} earlier.",
            claim_lines=refs(lines),
            supports="The order, the exam record and the bill.",
            missing="An order, or a note of a phone order, dated on or before the day of the exam.",
            sure=PERSON, total=AT_RISK, amount=amount, amount_note=note,
            who="The office",
            next_step="Ask if the exam was ordered by phone before it was done. If so, add the note of the call, with its true date, to the record. Don't change the date on the order.",
        ))
    return out, read
