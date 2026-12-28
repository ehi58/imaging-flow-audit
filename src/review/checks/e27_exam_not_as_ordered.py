"""E27: the exam done isn't the one ordered, by side or by body part.

It compares two records: the order in force on the day of the exam, and the
exam record. It reads no image. A finding says that the two records don't
agree. It never says which one is wrong.
"""
from __future__ import annotations

import sys

from ..findings import NO_AMOUNT, NO_TOTAL, PERSON, refs
from ._base import exam_finding
from .e25_order_after_exam import dated_orders, late_order

KEY, CATALOG, GROUP, ORDER = "E27", "E27", 1, 6
RULE_ID = "PXR-015"  # its rule in rulebook/rules
TITLE = "The exam record doesn't match the order"
UNIT = "finished exams with an order in force on the day of the exam"
RULE = ("An exam is done as the patient's practitioner ordered it. The reading physician may correct an order with a clear mistake, "
        "such as the wrong foot, and writes that in the report.")
SOURCE = "Medicare Benefit Policy Manual, chapter 15, sections 80.6.1 and 80.6.4"
SIDES = {"LT": "the left side", "RT": "the right side", "both": "both sides"}


def order_on_the_day(month, exam):
    """The order in force on the day of the exam: the last dated order on or
    before that day that was not cancelled. An order that was changed later
    doesn't count. When the order in force has no date, it is the one compared."""
    live = month.order_for(exam)
    orders = dated_orders(month, exam)
    if not orders or live is None or live.order_date is None:
        return live
    if exam.exam_date is None:
        return None
    before = [o for o in orders if o.order_date <= exam.exam_date]
    return before[-1] if before else None


def differs(prices, order, exam) -> tuple[bool, bool]:
    """(another body part or kind of exam, another side). An order for both
    sides covers each side. An order or an exam record with no side is not
    compared by side. Neither is an exam that has no side, such as a chest
    x-ray or an EKG: the table of codes says which exams those are."""
    part = not prices.same_exam(order.exam_ordered, exam.exam_done)
    o, e = order.side.strip(), exam.side.strip()
    side = o in SIDES and e in SIDES and o != e and o != "both" and prices.has_side(exam.exam_done) is not False
    return part, side


def bill_sides(month, exam) -> set[str]:
    """The sides that the bill lines of the exam name: LT, RT, both of them, or none."""
    return {m for c in month.exam_lines(exam) for m in c.modifiers if m in ("LT", "RT")}


def only_the_record_differs(month, prices, exam) -> bool:
    """This check lists the exam for its side, and the bill names the side of the order. Then the order and the bill
    agree, and only the exam record names the other side. Check E02 stays silent for the exam: one problem, one finding."""
    if month.order_for(exam) is None:
        return False
    o = order_on_the_day(month, exam)
    if o is None or (month.exam_lines(exam) and late_order(month, prices, exam) is not None):
        return False
    return differs(prices, o, exam)[1] and bill_sides(month, exam) == {o.side.strip()}


def _name(prices, code: str) -> str:
    return f"code {code}" if prices.kind(code) == "unknown" else f"{prices.words(code)} (code {code})"


def no_side_on_the_order(month, sides: dict | None = None) -> int:
    """Finished exams whose record names a side, and whose order names none. They can't be compared by side.
    `sides` is the table of codes: an exam that has no side is not counted here."""
    n = 0
    for e in month.finished():
        if (sides or {}).get(e.exam_done) == "none":
            continue
        o = order_on_the_day(month, e)
        n += o is not None and e.side.strip() in SIDES and not o.side.strip()
    return n


def side_on_an_exam_with_none(month, sides: dict) -> int:
    """Rows that name a side for an exam that has none: orders, exam records and reports. The side is left out there."""
    n = sum(1 for o in month.orders if o.side.strip() in SIDES and sides.get(o.exam_ordered) == "none")
    n += sum(1 for e in month.exams if e.side.strip() in SIDES and sides.get(e.exam_done) == "none")
    by_exam = {e.exam_number: e for e in month.exams}
    n += sum(1 for r in month.reports if r.side.strip() in SIDES and r.exam_number in by_exam and sides.get(by_exam[r.exam_number].exam_done) == "none")
    return n


def run(month, prices, settings):
    mod = sys.modules[__name__]
    out, read = [], 0
    for e in month.finished():
        if month.order_for(e) is None:
            continue  # no order at all: check E04 names it
        o = order_on_the_day(month, e)
        if o is None:
            continue  # no order on or before the day of the exam: check E25 names it
        if month.exam_lines(e) and late_order(month, prices, e) is not None:
            continue  # one problem, one finding: check E25 names this exam
        read += 1
        part, side = differs(prices, o, e)
        if not part and not side:
            continue
        says = []
        if part:
            says.append(f"The order is for: {_name(prices, o.exam_ordered)}. The exam record says: {_name(prices, e.exam_done)}.")
            not_ours = [x for x in (o.exam_ordered, e.exam_done) if prices.kind(x) == "unknown"]
            if not_ours:
                # We can't name a code that our price list doesn't hold, so we can't rule out the same body part.
                says.append(f"Code {not_ours[0]} is not in our price list. If it is the same body part with another number of views, nothing is wrong.")
        if side and bill_sides(month, e) == {o.side.strip()}:
            says.append(f"The order and the bill name {SIDES[o.side.strip()]}. Only the exam record names {SIDES[e.side.strip()]}.")
        elif side:
            says.append(f"The order names {SIDES[o.side.strip()]}. The exam record names {SIDES[e.side.strip()]}.")
        look = prices.side_look(e.exam_done) if side and not part else "the image and the report"
        out.append(exam_finding(
            mod, month, prices, e,
            what=" ".join(says) + " The two records don't agree.",
            claim_lines=refs(month.exam_lines(e)),
            supports="The order" + (f" of {o.order_date.day} {o.order_date:%B %Y}" if o.order_date else "") + " and the exam record.",
            missing="Nothing is missing. One of the two records is wrong, and the records don't show which.",
            sure=PERSON, total=NO_TOTAL, amount=None, amount_note=NO_AMOUNT,
            who="The office",
            next_step=f"Look at {look}. Then correct the record that is wrong: the order or the exam record. "
                      "If the reading physician corrected a clear mistake in the order, the report says so. Don't change the date on the order.",
        ))
    return out, read
