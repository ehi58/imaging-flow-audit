"""The price table: Medicare's public prices and the kind of each code."""
from __future__ import annotations

import csv
from dataclasses import dataclass
from pathlib import Path

from .model import COUNT_MODIFIERS, ClaimLine

ROOT = Path(__file__).resolve().parents[2]
PRICE_FILE = ROOT / "data" / "billing-review" / "sample-review-fees-florida-2026.csv"
VIEWS_FILE = ROOT / "data" / "vocab" / "procedures.csv"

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
        self.sided = {"73562", "73560", "73030", "73110", "73130", "73610", "73630", "73502"}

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
            return self.trip_share(n) if n else None
        if line.is_setup:
            return self.setup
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
