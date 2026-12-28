"""E24: the bill names an exam that was cancelled, or an exam that is not in the exams file."""
from __future__ import annotations

import sys

from ..findings import CLEAR, DENIED_NO_AMOUNT, GO_BACK, NO_AMOUNT, NO_PUBLIC_PRICE, NO_TOTAL, PERSON, Finding, exam_type, refs
from ..model import MEDICARE
from ..prices import cents
from ._base import exam_finding

KEY, CATALOG, GROUP, ORDER = "E24", "E24", 4, 11
RULE_ID = "PXR-021"  # its rule in rulebook/rules
TITLE = "An exam was billed, and the record doesn't show it was done"
UNIT = "bill lines for an exam or a set-up"
RULE = "Medicare pays for an exam that was done. A code goes on a bill only when the whole service was done. A bill for a cancelled exam, or for an exam with no record, has nothing behind it."
SOURCE = "42 CFR 424.5(a); CMS coding policy manual (NCCI), chapters 9 and 11"


def cancelled_and_billed(month, prices) -> dict:
    """Exams that were not finished and have a bill line. For each: its lines,
    with the patient's trip fee when the patient had no finished x-ray on the trip."""
    out = {}
    for c in month.claims:
        if c.is_trip_fee or not c.exam_number:
            continue
        e = month.exam(c.exam_number)
        if e is not None and e.status != "finished":
            out.setdefault(e.exam_number, {"exam": e, "lines": []})["lines"].append(c)
    for d in out.values():
        e = d["exam"]
        had_xray = any(x.trip_number == e.trip_number and x.patient_number == e.patient_number and prices.kind(x.exam_done) == "x-ray" for x in month.finished())
        if prices.kind(e.exam_done) == "x-ray" and not had_xray:
            d["lines"] += [c for c in month.trip_fee_lines(e.trip_number, e.patient_number) if c not in d["lines"]]
    return out


def not_on_file(month) -> dict[str, list]:
    """Bill lines for an exam or a set-up that name an exam the exams file
    doesn't have, by that exam number. A line that names no exam at all is
    listed by itself, under its claim and line."""
    unknown: dict[str, list] = {}
    for c in month.claims:
        if c.is_trip_fee:
            continue
        if not c.exam_number:
            unknown.setdefault(f"{c.claim_number}:{c.line}", []).append(c)
        elif month.exam(c.exam_number) is None:
            unknown.setdefault(c.exam_number, []).append(c)
    return unknown


def mistyped(month) -> dict[str, object]:
    """Exam numbers on a bill that are not on file, where exactly one finished
    exam with no bill fits: the same patient, the same day and the same code.
    Returns the number on the bill -> that exam. Each exam is matched once."""
    out, used = {}, set()
    for name, lines in not_on_file(month).items():
        line = next((c for c in lines if c.is_exam_line and c.exam_number), None)
        if line is None:
            continue
        fit = [e for e in month.finished()
               if e.patient_number == line.patient_number and e.exam_date == line.service_date and e.exam_done == line.code
               and not month.exam_lines(e) and month.invoice_for(e) is None and e.exam_number not in used]
        if len(fit) == 1:
            out[name] = fit[0]
            used.add(fit[0].exam_number)
    return out


def _money(prices, lines):
    paid = [c for c in lines if c.status == "paid"]
    if not paid:
        return NO_TOTAL, None, DENIED_NO_AMOUNT
    if any(c.payer != MEDICARE for c in paid):
        return GO_BACK, None, NO_PUBLIC_PRICE
    return GO_BACK, cents(sum(prices.line_price(c) or 0 for c in paid)), ""


def run(month, prices, settings):
    mod = sys.modules[__name__]
    out = []
    read = sum(1 for c in month.claims if not c.is_trip_fee)
    for d in cancelled_and_billed(month, prices).values():
        e, lines = d["exam"], d["lines"]
        total, amount, note = _money(prices, lines)
        out.append(exam_finding(
            mod, month, prices, e, payer=lines[0].payer,
            what=f"The bill names this exam. The exam record says it was {e.status}.",
            claim_lines=refs(lines),
            supports=f"The exam record: {e.status}. No signed report.",
            missing="A finished exam.",
            sure=CLEAR, total=total, amount=amount, amount_note=note,
            who="Billing",
            next_step="Check that the exam was not done. If so, every payment for it has to go back." if total == GO_BACK else "The bill was denied, so nothing has to go back. Find out why a cancelled exam was billed.",
        ))
    # Lines that name an exam the exams file doesn't have, or no exam at all.
    typos = mistyped(month)
    for name, lines in not_on_file(month).items():
        first = lines[0]
        real = typos.get(name)
        if real is not None:
            # One problem, one finding: the bill and the exam that fits it.
            out.append(Finding(
                check=KEY, key=f"{KEY}:{name}", group=GROUP,
                what=f"The bill names exam {name}. The exams file has no exam with that number. Exam {real.exam_number} fits the bill: the same patient, the same day and the same exam. No bill names exam {real.exam_number}.",
                subject=f"Exam {name}",
                claim_lines=refs(lines), day=real.exam_date, home=real.home,
                exam_type=exam_type(prices, real.exam_done), payer=first.payer,
                supports=f"The bill, and the record of exam {real.exam_number}.",
                missing=f"A bill that names exam {real.exam_number}.",
                rule=RULE, source=SOURCE, sure=PERSON, total=NO_TOTAL, amount=None, amount_note=NO_AMOUNT,
                who="Billing",
                next_step=f"Check that this bill is for exam {real.exam_number}. The exam number on the bill may be mistyped. If so, correct the number, and nothing has to go back. If not, the bill has no exam behind it, and exam {real.exam_number} was never billed.",
            ))
            continue
        total, amount, note = _money(prices, lines)
        trip = month.trip(first.trip_number)
        named = bool(first.exam_number)
        exam_line = next((c for c in lines if c.is_exam_line), first)
        out.append(Finding(
            check=KEY, key=f"{KEY}:{name}", group=GROUP,
            what=f"The bill names exam {first.exam_number}. The exams file has no exam with that number." if named else "This bill line names no exam.",
            subject=f"Exam {first.exam_number}" if named else f"Claim {first.claim_number}",
            claim_lines=refs(lines), day=first.service_date, home=trip.home if trip else "",
            exam_type=prices.words(exam_line.code), payer=first.payer,
            supports="The bill.", missing="An exam record for this bill.",
            rule=RULE, source=SOURCE, sure=PERSON, total=total, amount=amount, amount_note=note,
            who="Billing",
            next_step="Find the exam this bill is for. The number may be mistyped: then the right exam may be in this list as never billed. If there is no exam, the payment has to go back.",
        ))
    return out, read
