"""A finding, the three totals, and the helpers the checks share."""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import date

from .model import MEDICARE, ClaimLine, Exam, Month
from .prices import Prices, cents

COLLECT = "You could still collect"
GO_BACK = "May have to go back"
AT_RISK = "At risk if Medicare asks for the records"
NO_TOTAL = "None"
TOTALS = (COLLECT, GO_BACK, AT_RISK)

CLEAR = "Clear from the records"
PERSON = "A person should check"

NO_PUBLIC_PRICE = "No public price"
DENIED_NO_AMOUNT = "Denied. Nothing was paid."
NO_AMOUNT = "No amount"

GROUPS = {1: "Missing paperwork", 2: "Trips", 3: "Never billed", 4: "The bill doesn't match the exam"}


@dataclass
class Finding:
    check: str  # the catalog number, such as E04
    key: str  # one finding, one key: the check and the record it is about
    group: int
    what: str
    subject: str  # the exam or the trip
    claim_lines: list[str]
    day: date | None
    home: str
    exam_type: str
    payer: str
    supports: str  # the records that support it
    missing: str
    rule: str
    source: str
    sure: str
    total: str
    amount: float | None
    amount_note: str  # empty when there is an amount
    who: str
    next_step: str
    last_day: date | None = None
    number: int = 0
    covers: str = ""  # what the amount covers, when the bills went to more than one payer

    def as_row(self) -> dict:
        d = asdict(self)
        d["day"] = self.day.isoformat() if self.day else ""
        d["last_day"] = self.last_day.isoformat() if self.last_day else ""
        return d


@dataclass
class CheckResult:
    check: str
    title: str
    group: int
    records_read: int
    unit: str  # what a record is, in plain words
    findings: list[Finding] = field(default_factory=list)


def last_day_to_bill(exam_day: date) -> date:
    """One calendar year after the date of service (42 CFR 424.44(a)(1)). Paragraph (b) lists a few exceptions."""
    try:
        return exam_day.replace(year=exam_day.year + 1)
    except ValueError:  # 29 February
        return exam_day.replace(year=exam_day.year + 1, day=28)


def exam_type(prices: Prices, code: str) -> str:
    return prices.words(code)


def refs(lines: list[ClaimLine]) -> list[str]:
    return [c.ref for c in sorted(lines, key=lambda c: (c.claim_number, c.line))]


def xray_patients(month: Month, prices: Prices, trip_number: str) -> list[str]:
    """Every patient who had a finished x-ray on the trip, whoever pays."""
    seen: list[str] = []
    for e in month.finished():
        if e.trip_number == trip_number and prices.kind(e.exam_done) == "x-ray" and e.patient_number not in seen:
            seen.append(e.patient_number)
    return seen


def billed_for_exam(month: Month, prices: Prices, exam: Exam) -> tuple[list[ClaimLine], float | None, str]:
    """Everything billed for one exam: the exam line, its set-up and the patient's
    share of the trip. Returns the lines, the Medicare price of the paid lines,
    and a note when there is no amount."""
    lines = list(month.lines_for_exam(exam))
    if prices.kind(exam.exam_done) == "x-ray":
        trip_lines = month.trip_fee_lines(exam.trip_number, exam.patient_number)
        billed_xrays = [e for e in month.finished() if e.trip_number == exam.trip_number and e.patient_number == exam.patient_number and prices.kind(e.exam_done) == "x-ray" and month.exam_lines(e)]
        share = max(len(billed_xrays), 1)
    else:
        trip_lines, share = [], 1
    all_lines = lines + trip_lines
    if not all_lines:
        return [], None, NO_AMOUNT
    if any(c.payer != MEDICARE for c in all_lines):
        return all_lines, None, NO_PUBLIC_PRICE
    paid = [c for c in all_lines if c.status == "paid"]
    if not paid:
        return all_lines, None, DENIED_NO_AMOUNT
    amount = 0.0
    for c in paid:
        p = prices.line_price(c) or 0.0
        amount += p / share if c.is_trip_fee else p
    return all_lines, cents(amount), ""


def totals(findings: list[Finding]) -> dict[str, dict]:
    out = {}
    for t in TOTALS:
        mine = [f for f in findings if f.total == t]
        out[t] = {
            "findings": len(mine),
            "amount": cents(sum(f.amount for f in mine if f.amount is not None)),
            "without_amount": sum(1 for f in mine if f.amount is None),
        }
    return out


def money(x: float | None) -> str:
    return "" if x is None else f"${x:,.2f}"
