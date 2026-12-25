"""The records a billing review reads, whatever the export layout was.

A reader turns a client's files into these records. The checks read these
records only. A new export layout needs a new reader and nothing else.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date

MEDICARE = "Medicare"  # traditional Medicare, the only payer with a public price

TRIP_CODES = ("R0070", "R0075")
SETUP_CODE = "Q0092"
# R0075 says how many patients shared the trip with one modifier.
LIVE_ORDER = ("new", "changed")
COUNT_MODIFIERS = {"UN": 2, "UP": 3, "UQ": 4, "UR": 5, "US": 6}


@dataclass(frozen=True)
class Order:
    order_number: str
    exam_number: str
    order_date: date | None
    exam_ordered: str
    side: str
    named_practitioner: bool
    reason: str
    status: str  # new, changed (this row holds the change), replaced (a later row changed it), cancelled


@dataclass(frozen=True)
class Exam:
    exam_number: str
    order_number: str
    trip_number: str
    patient_number: str
    home: str
    exam_date: date
    exam_done: str
    side: str  # LT, RT, both, or empty
    images_taken: int | None
    status: str  # finished, cancelled


@dataclass(frozen=True)
class Trip:
    trip_number: str
    trip_date: date
    home: str
    equipment: tuple[str, ...]


@dataclass(frozen=True)
class Report:
    exam_number: str
    date_signed: date | None
    reading_group: str


@dataclass(frozen=True)
class Coverage:
    patient_number: str
    payer: str
    start: date | None
    end: date | None
    stay_start: date | None
    stay_end: date | None


@dataclass(frozen=True)
class ClaimLine:
    claim_number: str
    line: int
    exam_number: str
    trip_number: str
    patient_number: str
    service_date: date
    supplier_number: str
    code: str
    modifiers: tuple[str, ...]
    payer: str
    status: str  # paid, denied
    allowed_amount: float | None
    units: int = 1  # how many times the line's service was done. A set-up line with 2 units covers two x-ray exams.

    @property
    def ref(self) -> str:
        return f"{self.claim_number} line {self.line}"

    @property
    def is_trip_fee(self) -> bool:
        return self.code in TRIP_CODES

    @property
    def is_setup(self) -> bool:
        return self.code == SETUP_CODE

    @property
    def is_exam_line(self) -> bool:
        return not self.is_trip_fee and not self.is_setup

    @property
    def patients_billed(self) -> int | None:
        """How many patients this trip fee line says shared the trip."""
        if self.code == "R0070":
            return 1
        if self.code == "R0075":
            counts = [COUNT_MODIFIERS[m] for m in self.modifiers if m in COUNT_MODIFIERS]
            return counts[0] if len(counts) == 1 else None
        return None


@dataclass(frozen=True)
class HomeInvoice:
    exam_number: str
    home: str
    invoice_date: date | None


@dataclass
class Month:
    orders: list[Order] = field(default_factory=list)
    exams: list[Exam] = field(default_factory=list)
    trips: list[Trip] = field(default_factory=list)
    reports: list[Report] = field(default_factory=list)
    coverage: list[Coverage] = field(default_factory=list)
    claims: list[ClaimLine] = field(default_factory=list)
    home_invoices: list[HomeInvoice] = field(default_factory=list)

    # ---- look-ups the checks share -------------------------------------
    def finished(self) -> list[Exam]:
        return [e for e in self.exams if e.status == "finished"]

    def exam(self, exam_number: str) -> Exam | None:
        return next((e for e in self.exams if e.exam_number == exam_number), None)

    def trip(self, trip_number: str) -> Trip | None:
        return next((t for t in self.trips if t.trip_number == trip_number), None)

    def order_for(self, exam: Exam) -> Order | None:
        """The order in force for an exam: the last one that was not cancelled."""
        live = [o for o in self.orders if o.exam_number == exam.exam_number and o.status in LIVE_ORDER]
        live = live or [o for o in self.orders if exam.order_number and o.order_number == exam.order_number and o.status in LIVE_ORDER]
        return live[-1] if live else None

    def report_for(self, exam: Exam) -> Report | None:
        return next((r for r in self.reports if r.exam_number == exam.exam_number and r.date_signed), None)

    def invoice_for(self, exam: Exam) -> HomeInvoice | None:
        return next((i for i in self.home_invoices if i.exam_number == exam.exam_number), None)

    def lines_for_exam(self, exam: Exam) -> list[ClaimLine]:
        """Every bill line that names the exam: the exam itself and its set-up."""
        return [c for c in self.claims if c.exam_number == exam.exam_number]

    def exam_lines(self, exam: Exam) -> list[ClaimLine]:
        return [c for c in self.lines_for_exam(exam) if c.is_exam_line]

    def setup_lines(self, exam: Exam) -> list[ClaimLine]:
        return [c for c in self.lines_for_exam(exam) if c.is_setup]

    def trip_fee_lines(self, trip_number: str, patient_number: str | None = None) -> list[ClaimLine]:
        return [c for c in self.claims if c.is_trip_fee and c.trip_number == trip_number and (patient_number is None or c.patient_number == patient_number)]

    def coverage_on(self, patient_number: str, day: date) -> Coverage | None:
        for c in self.coverage:
            if c.patient_number == patient_number and (c.start is None or c.start <= day) and (c.end is None or day <= c.end):
                return c
        return None

    def on_skilled_stay(self, patient_number: str, day: date) -> bool:
        return any(
            c.patient_number == patient_number and c.stay_start is not None and c.stay_start <= day and (c.stay_end is None or day <= c.stay_end)
            for c in self.coverage
        )
