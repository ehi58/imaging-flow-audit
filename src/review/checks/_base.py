"""Small helpers the checks share."""
from __future__ import annotations

from ..findings import Finding, exam_type, money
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
    f = _exam_finding(mod, month, prices, exam, **kw)
    f.__dict__["_record"] = id(exam)      # which exam record it came from: see one_for_each_exam
    return f


def one_for_each_exam(found: list[Finding]) -> list[Finding]:
    """A check that reads each bill line of an exam gives one finding for the exam, and lists every line that carries the mistake.

    An exam that was billed twice, with the same second mistake on both bills, is one finding here and not two.
    The amount is the one of the first line that has one. The second bill's payment is not added: check E23a
    lists it as paid twice. Two findings from two different exam records are left as they are: the run then
    stops, because a number that names two records means the files don't fit (FINDING-TWICE)."""
    out: list[Finding] = []
    at: dict[tuple, int] = {}
    for f in found:
        k = (f.key, f.__dict__.get("_record"))
        if k[1] is None or k not in at:
            at.setdefault(k, len(out))
            out.append(f)
            continue
        first = out[at[k]]
        lines = list(dict.fromkeys(first.claim_lines + f.claim_lines))
        lead = first if first.amount is not None or f.amount is None else f
        if lead is f:
            f.__dict__["_lines"] = first.__dict__.get("_lines", 1)
            out[at[k]] = f
        lead.claim_lines = lines
        lead.__dict__["_lines"] = lead.__dict__.get("_lines", 1) + 1
    for f in out:
        n = f.__dict__.get("_lines", 1)
        if n > 1:
            f.what += f" {n} bill lines for this exam carry this. They are one finding."
    return out


def _exam_finding(mod, month: Month, prices: Prices, exam: Exam, **kw) -> Finding:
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
    set-up lines that name one of them.

    A patient's day with an exam whose code is not in our price list is left
    out: we can't tell whether that exam was an x-ray, so we can't count."""
    groups: dict[tuple[str, object], dict] = {}
    unknown = {(e.patient_number, e.exam_date) for e in month.finished() if prices.kind(e.exam_done) == "unknown"}
    for e in month.finished():
        if (e.patient_number, e.exam_date) in unknown:
            continue
        if prices.kind(e.exam_done) == "x-ray":
            g = groups.setdefault((e.patient_number, e.exam_date), {"patient": e.patient_number, "day": e.exam_date, "exams": [], "lines": []})
            g["exams"].append(e)
    for g in groups.values():
        numbers = list(dict.fromkeys(e.exam_number for e in g["exams"]))
        g["lines"] = month.in_file_order([c for n in numbers for c in month._ix()["lines_by_exam"].get(n, []) if c.is_setup])
    return list(groups.values())


def is_medicare(payer: str) -> bool:
    return payer == MEDICARE


def trip_finding(mod, month: Month, prices: Prices, trip_number: str, lines, **kw) -> Finding:
    trip = month.trip(trip_number)
    day = trip.trip_date if trip else (lines[0].service_date if lines else None)
    home = trip.home if trip else ""
    if not home and lines:
        ex = month.exams_on_trip(trip_number)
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


TIMES = {1: "", 2: ", twice", 3: ", three times"}


def payer_words(prices: Prices, lines, right_patients: int, them: str = "them") -> tuple[str, str]:
    """Two sentences for a trip whose bills went to Medicare and to other plans:
    one that names the payers, and one that says what the amount covers. Both are
    empty when every bill went to Medicare, or when none did."""
    medicare = [c for c in lines if c.payer == MEDICARE]
    others = len(lines) - len(medicare)
    if not medicare or not others:
        return "", ""
    plan = "another plan" if others == 1 else "other plans"
    who = f" {len(medicare)} of {them} went to Medicare and {others} to {plan}."
    priced = [prices.line_price(c) for c in medicare if c.status == "paid" and prices.line_price(c) is not None]
    no_price = f" The other plan{'s have' if others != 1 else ' has'} no public price."
    if not priced:
        return who, ""
    n = len(priced)
    covers = f" The amount covers the {n} Medicare bill{'s' if n != 1 else ''}"
    share = prices.at(next(c for c in medicare if c.status == "paid" and prices.line_price(c) is not None)).trip_share(right_patients)
    if len(set(priced)) == 1 and priced[0] != share:
        high, low = max(priced[0], share), min(priced[0], share)
        covers += f": {money(high)} minus {money(low)}{TIMES.get(n, f', {n} times')}"
    return who, covers + "." + no_price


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
        diff += billed - prices.at(c).trip_share(right_patients)
        priced += 1
    return round(diff + 1e-9, 2), priced
