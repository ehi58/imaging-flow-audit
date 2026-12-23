"""E23, first part: the same exam is on two paid bill lines.

This module also counts the set-up fees that were paid twice, because a
second set-up fee for an exam that was itself billed twice belongs to the same
finding. The second part of E23 (`e23b_fee_billed_twice`) reads what is left.
"""
from __future__ import annotations

import sys

from ..findings import CLEAR, GO_BACK, NO_PUBLIC_PRICE, PERSON, refs
from ..model import MEDICARE
from ..prices import cents
from ._base import exam_finding, setup_groups

KEY, CATALOG, GROUP, ORDER = "E23a", "E23", 4, 10
TITLE = "The same exam is on two paid bill lines"
UNIT = "finished exams with a paid bill line"
RULE = "One exam is billed once. A second paid line for the same exam is a duplicate. A second exam on the same day is a real exam only if it has its own exam record."
SOURCE = "Medicare Claims Processing Manual, chapter 1, sections 120.1 and 120.2"
SIDES = ("LT", "RT")
REPEAT = ("76", "77")


def _half(c) -> str:
    return "TC" if "TC" in c.modifiers else "26" if "26" in c.modifiers else "whole"


def same_service(a, b) -> bool:
    """Two lines for one exam bill the same thing, unless one is the scan and the
    other the reading, or they name different sides."""
    if "whole" not in (_half(a), _half(b)) and _half(a) != _half(b):
        return False
    side_a, side_b = [m for m in a.modifiers if m in SIDES], [m for m in b.modifiers if m in SIDES]
    return not (side_a and side_b and side_a != side_b)


def billed_twice(month, prices):
    """Return (exams, set_ups, read).

    exams: one entry for each finished exam with more paid lines than one exam
    needs. Each has the exam, its paid lines, the extra lines, the extra units
    on a line that is not extra itself, and the set-up lines it takes with it.

    set_ups: one entry for each patient's day with more paid set-up units than
    x-ray exams, after the exams above took theirs.
    """
    exams, read = {}, 0
    for e in month.finished():
        paid = sorted((c for c in month.exam_lines(e) if c.status == "paid"), key=lambda c: (c.claim_number, c.line))
        if not paid:
            continue
        read += 1
        kept, extra = [], []
        for c in paid:
            (extra if any(same_service(c, k) for k in kept) else kept).append(c)
        more_units = sum(c.units - 1 for c in kept)
        if extra or more_units:
            exams[e.exam_number] = {"exam": e, "paid": paid, "kept": kept, "extra": extra, "more_units": more_units, "setup_lines": [], "setup_units": 0}
    set_ups = []
    for g in setup_groups(month, prices):
        paid = [c for c in g["lines"] if c.status == "paid"]
        left = sum(c.units for c in paid) - len(g["exams"])
        if left <= 0:
            continue
        for e in g["exams"]:
            d = exams.get(e.exam_number)
            mine = [c for c in paid if c.exam_number == e.exam_number]
            take = min(max(sum(c.units for c in mine) - 1, 0), left) if d else 0
            if take:
                d["setup_lines"], d["setup_units"] = mine, take
                left -= take
        if left > 0:
            set_ups.append({"group": g, "lines": paid, "units": left})
    return list(exams.values()), set_ups, read


def run(month, prices, settings):
    mod = sys.modules[__name__]
    exams, _, read = billed_twice(month, prices)
    out = []
    for d in exams:
        e, extra = d["exam"], d["extra"]
        lines = d["paid"] + d["setup_lines"]
        n = len(d["paid"]) + d["more_units"]
        repeat = any(m in REPEAT for c in extra for m in c.modifiers)
        if any(c.payer != MEDICARE for c in lines):
            amount, note = None, NO_PUBLIC_PRICE
        else:
            amount = sum(prices.line_price(c) or 0 for c in extra) + sum((prices.unit_price(c) or 0) * (c.units - 1) for c in d["kept"]) + prices.setup * d["setup_units"]
            amount, note = cents(amount), ""
        what = f"This exam is on {n} paid bill lines. The exam record shows one exam."
        if d["more_units"] and not extra:
            what = f"This exam was billed with {n} units. The exam record shows one exam."
        if d["setup_units"]:
            what += " Its set-up fee was paid twice too."
        step = "Check that one exam was done. If so, the payment for the extra line has to go back."
        if repeat:
            step = "The extra line says the exam was repeated (modifier 76 or 77). The record shows one exam. Ask if a second exam was done and never recorded. If not, the payment for the extra line has to go back."
        out.append(exam_finding(
            mod, month, prices, e,
            what=what,
            claim_lines=refs(lines),
            supports="The exam record: one exam with this number. The bills: more than one paid line for it.",
            missing="Nothing is missing. The exam was paid more than once.",
            sure=PERSON if repeat else CLEAR, total=GO_BACK, amount=amount, amount_note=note,
            who="Billing", next_step=step,
        ))
    return out, read
