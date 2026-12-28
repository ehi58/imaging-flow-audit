"""E25: the order that covers a billed exam is dated after the exam.

Either no order on file is dated on or before the day of the exam. Or the last
order dated on or before that day is for another exam or side, or gives no
reason, and an order that fits the exam is dated after it.
"""
from __future__ import annotations

import sys

from ..content import long_date
from ..findings import AT_RISK, PERSON, billed_for_exam, refs
from ._base import billed_exams, exam_finding

KEY, CATALOG, GROUP, ORDER = "E25", "E25", 1, 5
RULE_ID = "PXR-014"  # its rule in rulebook/rules
TITLE = "The order is dated after the exam"
UNIT = "billed exams with a dated order"
RULE = "An exam is done on the order of the patient's practitioner, so the order comes first. An order by phone counts. Then both offices note the call in their records."
SOURCE = "42 CFR 486.106(a) and 410.32(a); Medicare Benefit Policy Manual, chapter 15, section 80.6.1"


def dated_orders(month, exam) -> list:
    """Every dated order row for the exam that was not cancelled: the order in
    force, and any order it replaced. In date order. Rows of one day keep the
    order of the file."""
    rows = [o for o in month.orders_for_exam_number(exam.exam_number) if o.status != "cancelled"]
    rows = rows or [o for o in (month.orders_numbered(exam.order_number) if exam.order_number else []) if o.status != "cancelled"]
    return sorted((o for o in rows if o.order_date is not None), key=lambda o: o.order_date)


def fits(prices, order, exam) -> bool:
    """The order names the exam that was done, and the same side."""
    return prices.same_exam(order.exam_ordered, exam.exam_done) and order.side.strip() == exam.side.strip()


def late_order(month, prices, exam):
    """Return (the late order, the earlier order that doesn't cover the exam or
    None), or None when there is no finding."""
    orders = dated_orders(month, exam)
    if not orders:
        return None  # an order with no date can't be compared
    before = [o for o in orders if o.order_date <= exam.exam_date]
    after = [o for o in orders if o.order_date > exam.exam_date]
    if not before:
        return after[0], None
    last = before[-1]
    if fits(prices, last, exam) and last.reason.strip():
        return None  # an order on time covers the exam, even if a later order replaced it
    late = [o for o in after if fits(prices, o, exam)]
    return (late[0], last) if late else None


def run(month, prices, settings):
    mod = sys.modules[__name__]
    out, read = [], 0
    for e in billed_exams(month):
        if month.order_for(e) is None:
            continue  # no order at all: check E04 names it
        if not dated_orders(month, e):
            continue
        read += 1
        hit = late_order(month, prices, e)
        if hit is None:
            continue
        late, earlier = hit
        days = (late.order_date - e.exam_date).days
        what = f"The order is dated {long_date(late.order_date)}. The exam was done on {long_date(e.exam_date)}, {days} day{'s' if days != 1 else ''} earlier."
        supports = "The order, the exam record and the bill."
        if earlier is not None:
            why = "gives no reason" if fits(prices, earlier, e) else "is for another exam or side"
            what = f"The order for this exam is dated {long_date(late.order_date)}. The exam was done on {long_date(e.exam_date)}, {days} day{'s' if days != 1 else ''} earlier. An earlier order, dated {long_date(earlier.order_date)}, {why}."
            supports = "Both orders, the exam record and the bill."
        lines, amount, note = billed_for_exam(month, prices, e)
        out.append(exam_finding(
            mod, month, prices, e,
            what=what,
            claim_lines=refs(lines),
            supports=supports,
            missing="An order for this exam, or a note of a phone order, dated on or before the day of the exam.",
            sure=PERSON, total=AT_RISK, amount=amount, amount_note=note,
            who="The office",
            next_step="Ask if the exam was ordered by phone before it was done. If so, add the note of the call, with its true date, to the record. Don't change the date on the order.",
        ))
    return out, read
