"""The price table: Medicare's public prices and the kind of each code."""
from __future__ import annotations

import csv
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from .model import COUNT_MODIFIERS, ClaimLine

ROOT = Path(__file__).resolve().parents[2]
PRICE_FILE = ROOT / "data" / "billing-review" / "sample-review-fees-florida-2026.csv"
VIEWS_FILE = ROOT / "data" / "vocab" / "procedures.csv"
CODES_FILE = ROOT / "data" / "billing-review" / "exam-codes.csv"
# The table of codes says whether an exam has a side. No check holds a list of codes for it.
LEFT_OR_RIGHT, ONE_SIDE, BOTH_SIDES, NO_SIDE = "left-or-right", "one", "both", "none"


@lru_cache(maxsize=None)
def code_sides(path: Path = CODES_FILE) -> dict[str, str]:
    """code -> left-or-right, one, both or none. A code that is not in the table has no entry: we don't know."""
    out: dict[str, str] = {}
    with path.open(newline="", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            if r["side"] not in (LEFT_OR_RIGHT, ONE_SIDE, BOTH_SIDES, NO_SIDE):
                raise ValueError(f"{path.name}: the code {r['code']} has a word for the side that is not ours")
            out[r["code"].strip()] = r["side"]
    return out

# The whole-exam code for an EKG is a different code, not a missing modifier.
EKG_TRACING, EKG_WHOLE = "93005", "93000"
# Pairs of leg ultrasound codes: both legs, one leg.
LEG_PAIRS = {"93925": "93926", "93970": "93971"}
# X-ray codes for the same body part, by the number of images they fit.
VIEW_FAMILIES = [{1: "71045", 2: "71046"}, {1: "73560", 2: "73560", 3: "73562"}]


def cents(x: float) -> float:
    return round(x + 1e-9, 2)


def less(a: float | None, b: float | None) -> float | None:
    """a minus b, or None when either has no public price."""
    return None if a is None or b is None else cents(a - b)


@dataclass(frozen=True)
class Price:
    code: str
    plain_words: str
    kind: str  # x-ray, ultrasound, EKG, fee
    whole_exam: float | None
    scan_only: float | None
    reading_only: float | None
    fee: float | None
    note: str


class Prices:
    def __init__(self, price_file: Path = PRICE_FILE, views_file: Path = VIEWS_FILE, rows: list[dict] | None = None):
        """`rows`: the rows that `price_lists.pick` chose for one state and one month. Without them, one file as it is."""
        def num(v: str) -> float | None:
            return float(v) if v.strip() else None

        if rows is None:
            with price_file.open(newline="", encoding="utf-8") as f:
                rows = list(csv.DictReader(f))
        self.rows = [Price(r["code"], r["plain_words"], r["kind"], num(r["whole_exam"]), num(r["scan_only"]), num(r["reading_only"]), num(r["fee"]), r["note"]) for r in rows]
        self.by_code = {p.code: p for p in self.rows}
        self.views: dict[str, tuple[int, int | None]] = {}
        with views_file.open(newline="", encoding="utf-8") as f:
            for r in csv.DictReader(f):
                self.views[r["cpt"]] = (int(r["min_views"]), int(r["max_views"]) if r["max_views"] else None)
        self.side_of = code_sides()
        self.sided = {code for code, side in self.side_of.items() if side == LEFT_OR_RIGHT}

    def has_side(self, code: str) -> bool | None:
        """Does this exam have a left and a right? None when the table of codes doesn't hold the code."""
        side = self.side_of.get(code)
        return None if side is None else side != NO_SIDE

    def side_look(self, code: str) -> str:
        """Where a person looks for the side of this exam. An x-ray carries a lead letter as its side marker.
        On an ultrasound the technologist types the side on the images. We read records, never pictures."""
        kind = self.kind(code)
        return "the side marker on the image" if kind == "x-ray" else "the side typed on the images" if kind == "ultrasound" else "the side on the images"

    def sides_in_code(self, code: str) -> str:
        """"both" or "one" when the code itself says so, as the leg ultrasounds do. Empty for every other code."""
        side = self.side_of.get(code)
        return side if side in (ONE_SIDE, BOTH_SIDES) else ""

    def at(self, record) -> "Prices":
        """The prices for one record: an exam, a trip or a bill line. One list has one answer for all of them.
        A `PriceBook` gives each record the list of its own home and its own day."""
        return self

    def tables(self) -> list:
        """The lists that were used, for the tab "Prices used". One list: no area is named."""
        return []

    def where(self, record) -> str:
        """The price area of a record, in words. Empty with one list."""
        return ""

    def kind(self, code: str) -> str:
        p = self.by_code.get(code)
        return p.kind if p else "unknown"

    def words(self, code: str) -> str:
        p = self.by_code.get(code)
        return p.plain_words if p else code

    def scan(self, code: str) -> float | None:
        """None when the code is not in the price list: the line then shows "no public price"."""
        p = self.by_code.get(code)
        return p.scan_only if p else None

    def whole(self, code: str) -> float | None:
        p = self.by_code.get(code)
        return p.whole_exam if p else None

    @property
    def setup(self) -> float:
        return self.by_code["Q0092"].fee

    @property
    def trip(self) -> float:
        return self.by_code["R0070"].fee

    def trip_share(self, patients: int) -> float:
        """One patient's share of the trip price. Six or more patients divide by six
        (Medicare Claims Processing Manual, chapter 13, 90.3.4)."""
        return cents(self.trip / min(max(patients, 1), 6))

    def trip_code(self, patients: int) -> tuple[str, tuple[str, ...]]:
        if patients <= 1:
            return "R0070", ()
        mod = {v: k for k, v in COUNT_MODIFIERS.items()}[min(patients, 6)]
        return "R0075", (mod,)

    def line_price(self, line: ClaimLine) -> float | None:
        """Medicare's public price for a bill line as it was billed: the price of one unit, times the units."""
        one = self.unit_price(line)
        return None if one is None else cents(one * line.units)

    def unit_price(self, line: ClaimLine) -> float | None:
        if line.is_trip_fee:
            n = line.patients_billed
            return self.trip_share(n) if n and self.by_code.get("R0070") and self.trip is not None else None
        if line.is_setup:
            return self.setup if self.by_code.get("Q0092") else None
        p = self.by_code.get(line.code)
        if p is None:
            return None
        if p.kind == "EKG":
            return p.scan_only if p.scan_only is not None else p.whole_exam
        if "TC" in line.modifiers:
            return p.scan_only
        if "26" in line.modifiers:
            return p.reading_only
        return p.whole_exam

    def same_exam(self, a: str, b: str) -> bool:
        """Two codes for the same exam: the same code, the same body part with
        another number of views, one leg or two of the same leg ultrasound, or
        the tracing, the reading and the whole of an EKG."""
        if a == b:
            return True
        families = [set(fam.values()) for fam in VIEW_FAMILIES] + [{both, one} for both, one in LEG_PAIRS.items()] + [{EKG_TRACING, EKG_WHOLE, "93010"}]
        return any(a in fam and b in fam for fam in families)

    def code_for_images(self, code: str, images: int) -> str | None:
        """The code for the same body part that fits this number of images, if one is listed."""
        for fam in VIEW_FAMILIES:
            if code in fam.values():
                return fam.get(images)
        return None


@dataclass(frozen=True)
class Table:
    """One price list as it was used: where, from when to when, and its prices."""
    state: str
    area: str
    area_name: str
    counties: str
    source: str
    first: object      # the first and the last day that these prices were good for, among the days of this month
    last: object
    prices: Prices
    homes: int = 0


class NoPlace(LookupError):
    """A price was asked for with no record. With more than one list in use, the record decides: its home and its day."""


class PriceBook(Prices):
    """Medicare's prices for a month in which more than one list may count: a price goes by the place where the
    exam was done and by its day (Medicare Claims Processing Manual, chapter 1, 10.1.1 and chapter 13, 90.3).

    `place(home)` gives the key of the home's price area. `rows_of(area)` gives that area's rows with their days.
    Nothing is guessed: a record whose home we can't tell gets no price."""

    def __init__(self, areas: dict, home_area: dict[str, str], views_file: Path = VIEWS_FILE):
        """`areas`: key -> (state, area, area_name, counties, source, rows as (first day, last day, row))."""
        self._areas, self._home_area, self._views_file = areas, dict(home_area), views_file
        self._cache: dict = {}
        self._month = None
        every: dict[str, dict] = {}
        for *_, spans in areas.values():
            for _, _, row in spans:
                every.setdefault(row["code"], row)
        blank = [{**r, "whole_exam": "", "scan_only": "", "reading_only": "", "fee": ""} for r in every.values()]
        super().__init__(views_file=views_file, rows=blank)       # the kinds and the plain words of every code, and no price
        self._blank = Prices(views_file=views_file, rows=blank)
        self.used: dict = {}            # (area key, the rows' identity) -> [first day, last day, Prices]
        self.no_place: set = set()      # bill lines whose home we could not tell

    @property
    def areas(self) -> int:
        return len(self._areas)

    def bind(self, month) -> "PriceBook":
        """The month's records, so that a bill line finds its exam, its trip or its patient."""
        self._month = month
        return self

    # ---- which list
    def home_and_day(self, record) -> tuple[str, object]:
        m = self._month
        if isinstance(record, tuple):
            return record
        if isinstance(record, ClaimLine):
            day, home = record.service_date, ""
            if m is not None:
                e = m.exam(record.exam_number) if record.exam_number else None
                t = m.trip(record.trip_number) if record.trip_number else None
                home = (e.home if e else "") or (t.home if t else "")
                if not home and record.trip_number:
                    on = m.exams_on_trip(record.trip_number)
                    home = on[0].home if on else ""
                if not home:
                    homes = {x.home for x in m.exams if x.patient_number == record.patient_number and x.home}
                    home = next(iter(homes)) if len(homes) == 1 else ""
            return home, day
        day = getattr(record, "exam_date", None) or getattr(record, "trip_date", None)
        home = getattr(record, "home", "")
        if not home and m is not None and getattr(record, "trip_number", ""):
            t = m.trip(record.trip_number)
            home = t.home if t else ""
        return home, day

    def key_of(self, home: str) -> str | None:
        """The price area of a home. With one area in the whole month, every record has it."""
        key = self._home_area.get(home)
        if key is None and len(set(self._home_area.values())) == 1:
            key = next(iter(self._home_area.values()))
        return key

    def at(self, record) -> Prices:
        home, day = self.home_and_day(record)
        key = self.key_of(home)
        if key is None or day is None:
            self.no_place.add(getattr(record, "ref", str(record)))
            return self._blank
        return self.table(key, day)

    def table(self, key: str, day) -> Prices:
        spans = self._areas[key][-1]
        rows = [row for a, b, row in spans if a <= day <= b]
        ident = (key, tuple(id(r) for r in rows))
        got = self.used.get(ident)
        if got is None:
            got = self.used[ident] = [day, day, Prices(views_file=self._views_file, rows=rows)]
        got[0], got[1] = min(got[0], day), max(got[1], day)
        return got[2]

    def where(self, record) -> str:
        if len(self._areas) < 2:
            return ""
        home, _ = self.home_and_day(record)
        key = self.key_of(home)
        if key is None:
            return "place not known"
        state, _, area_name, *_ = self._areas[key]
        return f"{state}, {area_name}" if area_name.casefold() != state.casefold() else state

    def tables(self) -> list:
        out = []
        for (key, _), (first, last, prices) in self.used.items():
            state, area, area_name, counties, source, _ = self._areas[key]
            out.append(Table(state, area, area_name, counties, source, first, last, prices, sum(1 for v in self._home_area.values() if v == key)))
        return sorted(out, key=lambda t: (t.state, t.area, t.first))

    # ---- a price needs a record
    def _one(self) -> Prices:
        tables = {id(v[2]): v[2] for v in self.used.values()}
        if len(tables) == 1:
            return next(iter(tables.values()))
        raise NoPlace("this month uses more than one price list, so a price needs its record: ask prices.at(record)")

    def scan(self, code: str) -> float | None:
        return self._one().scan(code)

    def whole(self, code: str) -> float | None:
        return self._one().whole(code)

    @property
    def setup(self) -> float:
        return self._one().setup

    @property
    def trip(self) -> float:
        return self._one().trip

    def trip_share(self, patients: int) -> float:
        return self._one().trip_share(patients)

    def line_price(self, line: ClaimLine) -> float | None:
        return self.at(line).line_price(line)

    def unit_price(self, line: ClaimLine) -> float | None:
        return self.at(line).unit_price(line)
