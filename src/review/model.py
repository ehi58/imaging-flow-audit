"""The records a billing review reads, whatever the export layout was.

A reader turns a client's files into these records. The checks read these
records only. A new export layout needs a new reader and nothing else.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date

MEDICARE = "Medicare"  # traditional Medicare, the only payer with a public price
MEDICARE_FIRST = ("Medicare", "Medicaid")   # a patient with both on one day: Medicare counts first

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
    side: str = ""  # the side that the signed report names: LT, RT, both, or empty. Only when reports.csv has the column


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
    charged_amount: float | None = None  # what the company charged for the line. Only when claims.csv has the column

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
    has_charges: bool = False       # claims.csv has the column charged_amount
    has_report_side: bool = False   # reports.csv has the column side
    second_payer_lines: list[ClaimLine] = field(default_factory=list)   # Medicaid's lines beside Medicare's, set aside (see set_second_payer_aside)
    client_rules: list = field(default_factory=list)   # the client's own rules, from rules.csv (review/client_rules.py). Check E29 reads them

    # ---- look-ups the checks share -------------------------------------
    # Each look-up goes by number through an index, not through the whole list, so a large month stays fast.
    # The index is built on first use and again when a list changes its length. Every list it returns keeps
    # the order of the file, so the findings are the same as with a search through the list.
    def _ix(self) -> dict:
        sig = (len(self.orders), len(self.exams), len(self.trips), len(self.reports), len(self.coverage), len(self.claims), len(self.home_invoices))
        ix = self.__dict__.get("_index")
        if ix is not None and ix["sig"] == sig:
            return ix

        def group(items, key):
            out: dict = {}
            for x in items:
                out.setdefault(key(x), []).append(x)
            return out

        def first(items, key):
            out: dict = {}
            for x in items:
                out.setdefault(key(x), x)
            return out

        finished = [e for e in self.exams if e.status == "finished"]
        ix = {
            "sig": sig,
            "finished": finished,
            "exam": first(self.exams, lambda e: e.exam_number),
            "trip": first(self.trips, lambda t: t.trip_number),
            "orders_by_exam": group(self.orders, lambda o: o.exam_number),
            "orders_by_number": group(self.orders, lambda o: o.order_number),
            "report": first([r for r in self.reports if r.date_signed], lambda r: r.exam_number),
            "invoice": first(self.home_invoices, lambda i: i.exam_number),
            "lines_by_exam": group(self.claims, lambda c: c.exam_number),
            "fees_by_trip": group([c for c in self.claims if c.is_trip_fee], lambda c: c.trip_number),
            "coverage": group(self.coverage, lambda c: c.patient_number),
            "finished_by_trip": group(finished, lambda e: e.trip_number),
            "exams_by_trip": group(self.exams, lambda e: e.trip_number),
            "claim_place": {id(c): n for n, c in enumerate(self.claims)},
        }
        self.__dict__["_index"] = ix
        return ix

    def finished(self) -> list[Exam]:
        return self._ix()["finished"]

    def finished_on_trip(self, trip_number: str) -> list[Exam]:
        """The finished exams of one trip, in the order of the file."""
        return self._ix()["finished_by_trip"].get(trip_number, [])

    def exams_on_trip(self, trip_number: str) -> list[Exam]:
        return self._ix()["exams_by_trip"].get(trip_number, [])

    def in_file_order(self, lines: list[ClaimLine]) -> list[ClaimLine]:
        """Bill lines in the order of the claims file."""
        place = self._ix()["claim_place"]
        return sorted(lines, key=lambda c: place[id(c)])

    def exam(self, exam_number: str) -> Exam | None:
        return self._ix()["exam"].get(exam_number)

    def trip(self, trip_number: str) -> Trip | None:
        return self._ix()["trip"].get(trip_number)

    def orders_for_exam_number(self, exam_number: str) -> list[Order]:
        return self._ix()["orders_by_exam"].get(exam_number, [])

    def orders_numbered(self, order_number: str) -> list[Order]:
        return self._ix()["orders_by_number"].get(order_number, [])

    def order_for(self, exam: Exam) -> Order | None:
        """The order in force for an exam: the last one that was not cancelled."""
        live = [o for o in self.orders_for_exam_number(exam.exam_number) if o.status in LIVE_ORDER]
        live = live or [o for o in (self.orders_numbered(exam.order_number) if exam.order_number else []) if o.status in LIVE_ORDER]
        return live[-1] if live else None

    def report_for(self, exam: Exam) -> Report | None:
        return self._ix()["report"].get(exam.exam_number)

    def invoice_for(self, exam: Exam) -> HomeInvoice | None:
        return self._ix()["invoice"].get(exam.exam_number)

    def lines_for_exam(self, exam: Exam) -> list[ClaimLine]:
        """Every bill line that names the exam: the exam itself and its set-up."""
        return list(self._ix()["lines_by_exam"].get(exam.exam_number, []))

    def exam_lines(self, exam: Exam) -> list[ClaimLine]:
        return [c for c in self._ix()["lines_by_exam"].get(exam.exam_number, []) if c.is_exam_line]

    def setup_lines(self, exam: Exam) -> list[ClaimLine]:
        return [c for c in self._ix()["lines_by_exam"].get(exam.exam_number, []) if c.is_setup]

    def trip_fee_lines(self, trip_number: str, patient_number: str | None = None) -> list[ClaimLine]:
        return [c for c in self._ix()["fees_by_trip"].get(trip_number, []) if patient_number is None or c.patient_number == patient_number]

    def coverages_on(self, patient_number: str, day: date) -> list[Coverage]:
        return [c for c in self._ix()["coverage"].get(patient_number, []) if (c.start is None or c.start <= day) and (c.end is None or day <= c.end)]

    def coverage_on(self, patient_number: str, day: date) -> Coverage | None:
        """The coverage of the day. A patient with Medicare and Medicaid on one day: Medicare counts first."""
        rows = self.coverages_on(patient_number, day)
        if {c.payer for c in rows} == set(MEDICARE_FIRST):
            return next(c for c in rows if c.payer == MEDICARE)
        return rows[0] if rows else None

    def medicare_first(self, patient_number: str, day: date | None) -> bool:
        """The patient has traditional Medicare and Medicaid on this day. Medicare pays first, and Medicaid pays what is left."""
        return day is not None and {c.payer for c in self.coverages_on(patient_number, day)} == set(MEDICARE_FIRST)

    def set_second_payer_aside(self) -> None:
        """A patient with Medicare and Medicaid: the exam is billed to Medicare, and then the same exam, day and code to Medicaid
        for the share that is left. The Medicaid line is no second bill. It is set aside when Medicare's line is in the file."""
        if not any(c.payer == MEDICARE_FIRST[1] for c in self.claims):
            return
        first = {(c.patient_number, c.service_date, c.exam_number, c.trip_number, c.code) for c in self.claims if c.payer == MEDICARE}
        aside = [c for c in self.claims if c.payer == MEDICARE_FIRST[1] and (c.patient_number, c.service_date, c.exam_number, c.trip_number, c.code) in first
                 and self.medicare_first(c.patient_number, c.service_date)]
        if aside:
            gone = {id(c) for c in aside}
            self.claims = [c for c in self.claims if id(c) not in gone]
            self.second_payer_lines += aside

    def on_skilled_stay(self, patient_number: str, day: date) -> bool:
        return any(c.stay_start is not None and c.stay_start <= day and (c.stay_end is None or day <= c.stay_end) for c in self._ix()["coverage"].get(patient_number, []))
