"""Our price lists: which one is good for a state and a day. A list that is cut off or does not add up is never used.

The register, `data/billing-review/price-lists.csv`, names each list with its state, its source, its number of rows
and the total of all its prices. Each row of a list says the first and the last day it is good for.
A price can change inside a year, so one code can have two rows with different days.

Nothing here falls back: no list for that state or that day means no review.
"""
from __future__ import annotations

import csv
import io
from dataclasses import dataclass
from datetime import date
from pathlib import Path

import re

from .prices import VIEWS_FILE, PriceBook, Prices

ROOT = Path(__file__).resolve().parents[2]
REGISTER = ROOT / "data" / "billing-review" / "price-lists.csv"
MONEY = ("whole_exam", "scan_only", "reading_only", "fee")
NEEDED = ("Q0092", "R0070")         # the set-up fee and the trip fee: no review without them


class PriceTrouble(Exception):
    """Our side: the prices for this month can't be given."""


class NoPrices(PriceTrouble):
    pass


class TwoPrices(PriceTrouble):
    pass


class CutOff(PriceTrouble):
    pass


@dataclass(frozen=True)
class PriceList:
    file: Path
    state: str
    source: str
    rows: int
    total: float
    area: str = ""          # Medicare's number for the price area inside the state. Empty: the list is for the whole state
    area_name: str = ""
    counties: str = ""      # the counties of the area, or "All other counties", or "All counties"

    @property
    def key(self) -> str:
        return f"{self.state.casefold()}|{self.area}"

    @property
    def rest(self) -> bool:
        """The list for every county that no other list of the state names."""
        return not self.counties.strip() or self.counties.strip().casefold() in ("all other counties", "all counties")

    @property
    def named(self) -> list[str]:
        return [] if self.rest else [c.strip() for c in re.split(r",|\band\b", self.counties) if c.strip()]

    @property
    def where(self) -> str:
        return f"{self.area_name} (area {self.area})" if self.area_name and self.area_name.casefold() != self.state.casefold() else self.state


def day_text(d: date) -> str:
    return f"{d.day} {d:%B %Y}"


def whole_rows(path: Path) -> list[dict]:
    """The rows of a list. A file that ends in the middle of a row is cut off, and is not read further."""
    name = Path(path).name
    try:
        text = Path(path).read_bytes().decode("utf-8")
    except UnicodeDecodeError:
        raise CutOff(f"Our price list {name} can't be read as text. It is not used.") from None
    if not text.strip():
        raise CutOff(f"Our price list {name} is cut off: it is empty.")
    if not text.endswith("\n"):
        raise CutOff(f"Our price list {name} is cut off: it ends in the middle of a row.")
    table = list(csv.reader(io.StringIO(text)))
    head = table[0]
    if not {"code", "kind", *MONEY} <= set(head):
        raise CutOff(f"Our price list {name} is cut off: its headings are not whole.")
    for n, row in enumerate(table[1:], 1):
        if len(row) != len(head):
            raise CutOff(f"Our price list {name} is cut off: row {n} has {len(row)} of {len(head)} fields.")
    return [dict(zip(head, row)) for row in table[1:]]


def count(path: Path) -> tuple[int, float]:
    """The number of rows of a list and the total of all its prices. The register holds both."""
    rows = whole_rows(path)
    try:
        return len(rows), round(sum(float(r[k]) for r in rows for k in MONEY if r[k].strip()) + 1e-9, 2)
    except ValueError:
        raise CutOff(f"Our price list {Path(path).name} holds a price that is not a number. It is not used.") from None


def read_register(register: Path = REGISTER) -> list[PriceList]:
    """Every list of the register, each one counted and added up. One broken list stops all of them."""
    register = Path(register)
    out = []
    with register.open(newline="", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            path = register.parent / r["file"]
            if not path.exists():
                raise CutOff(f"Our price list {r['file']} is missing. The register names it.")
            rows, total = count(path)
            if rows != int(r["rows"]):
                raise CutOff(f"Our price list {r['file']} is cut off: it has {rows} rows, and the register says {int(r['rows'])} rows.")
            if abs(total - float(r["total"])) > 0.005:
                raise CutOff(f"Our price list {r['file']} does not add up: its prices give another total than the register says. It is not used.")
            out.append(PriceList(path, r["state"].strip(), r["source"].strip(), rows, total, (r.get("area") or "").strip(), (r.get("area_name") or "").strip(), (r.get("counties") or "").strip()))
    keys = [x.key for x in out]
    if len(set(keys)) != len(keys) and any(x.area for x in out):
        raise CutOff("Our register of price lists names one price area twice. No list is used.")
    return out


def county_key(name: str) -> str:
    """A county's name as we compare it: capitals, dots, dashes and the word "County" do not matter. "Saint" is "St"."""
    t = re.sub(r"[.\'’]", "", str(name or "").casefold())
    t = re.sub(r"[-_/]+", " ", t)
    t = re.sub(r"\b(county|parish|borough)\b", " ", t)
    t = re.sub(r"\bsaint\b", "st", t)
    return " ".join(t.split())


# Names that people write for a county and that are none. Each lies in a county that a list names.
NOT_A_COUNTY = {"new york": ("brooklyn", "staten island", "manhattan", "the bronx", "nyc", "new york city"), "florida": ("miami", "dade"), "texas": ("houston",)}


class CountyUnsure(LookupError):
    """The county is close to one that a list names, and it is not the same. We ask; we do not pick."""


def area_of(state: str, county: str, lists: list[PriceList]) -> PriceList | None:
    """The price list for a county of a state. None when no list of that state takes it. The county is never guessed."""
    said = " ".join(str(state or "").split()).casefold()
    mine = [x for x in lists if x.state.casefold() == said]
    key = county_key(county)
    if not mine or not key:
        return None
    for x in mine:
        if key in {county_key(c) for c in x.named}:
            return x
    words = set(key.split())
    small = {"st", "new", "fort", "san", "de", "la", "and", "the", "of", "city", "suburbs", "northern", "island", "long"}
    for x in mine:
        if x.rest:
            continue
        # "Dade" beside "Miami-Dade", or the area's own name, such as Manhattan or Houston, where the county should
        # stand: close to a named county, and not the same. We hold no list of every county of a state, so a county
        # that is misspelled past this gets the price of the rest of the state. The tab "Prices used" shows each home's area.
        for c in x.named + [x.area_name]:
            theirs = county_key(c)
            if (words & set(theirs.split())) - small:
                raise CountyUnsure(county)
    if key in NOT_A_COUNTY.get(said, ()):
        raise CountyUnsure(county)
    rest = [x for x in mine if x.rest]
    return rest[0] if len(rest) == 1 else None


def when_text(days: list[date]) -> str:
    first, last = min(days), max(days)
    return f"{first:%B %Y}" if (first.year, first.month) == (last.year, last.month) else f"{first:%B %Y} to {last:%B %Y}"


def _good(row: dict, name: str) -> tuple[date, date]:
    try:
        return date.fromisoformat(row["good_from"].strip()), date.fromisoformat(row["good_through"].strip())
    except (KeyError, ValueError):
        raise CutOff(f"Our price list {name} does not say for each code the first and the last day it is good for. It is not used.") from None


def book(homes: dict[str, tuple[str, str]], month, register: Path = REGISTER, views_file: Path = VIEWS_FILE) -> PriceBook:
    """The prices for a month: each home's own list, and each day's own price.

    `homes`: home -> (state, county), as the client's homes.csv says. Every exam and every bill line of the month
    must find a set-up fee and a trip fee for its home and its day, or nothing is reviewed."""
    lists = read_register(register)
    every_day = [d for d in [e.exam_date for e in month.exams] + [c.service_date for c in month.claims] if d] or [date.min]
    areas, home_area = {}, {}
    for home, (state, county) in homes.items():
        x = area_of(state, county, lists)
        if x is None:
            said = " ".join(str(state or "").split())
            raise NoPrices(f"we have no prices for {said} in {when_text(every_day)}")
        home_area[home] = x.key
        if x.key not in areas:
            spans = []
            for row in whole_rows(x.file):
                a, b = _good(row, x.file.name)
                spans.append((a, b, row))
            for code in {row["code"] for _, _, row in spans}:
                mine = sorted((a, b) for a, b, row in spans if row["code"] == code)
                if any(mine[i][1] >= mine[i + 1][0] for i in range(len(mine) - 1)):
                    raise CutOff(f"Our price list {x.file.name} holds two prices for code {code} on the same days. It is not used.")
            areas[x.key] = (x.state, x.area, x.area_name, x.counties, x.source, spans)
    out = PriceBook(areas, home_area, views_file).bind(month)
    uses = {out.home_and_day(r) for r in list(month.exams) + list(month.claims)}
    for home, day in sorted((u for u in uses if u[1]), key=lambda u: (u[1], u[0])):
        key = out.key_of(home)
        if key is None:
            continue
        t = out.table(key, day)
        state = areas[key][0]
        if not t.rows or t.by_code.get("Q0092") is None or t.by_code["Q0092"].fee is None:
            raise NoPrices(f"we have no prices for {state} in {when_text([day])}")
        if t.by_code.get("R0070") is None or t.by_code["R0070"].fee is None:
            raise NoPrices(f"we have no trip fee for {state} in {when_text([day])}")
    out.no_place.clear()
    return out


def pick(state: str, days: list[date], register: Path = REGISTER, views_file: Path = VIEWS_FILE, area: str | None = None) -> Prices:
    """The prices of one price area that are good for every one of these days. A state with one list needs no `area`."""
    lists = read_register(register)
    said = " ".join(str(state or "").split())
    mine = [x for x in lists if x.state.casefold() == said.casefold() and (area is None or x.area == area)]
    if area is None and len({x.area for x in mine}) > 1:
        raise ValueError(f"{said} has more than one price area: name the area")
    nothing = NoPrices(f"we have no prices for {said} in {when_text(days)}")
    if not mine:
        raise nothing
    first, last = min(days), max(days)
    by_code: dict[str, list[tuple[date, date, dict]]] = {}
    for x in mine:
        for row in whole_rows(x.file):
            a, b = _good(row, x.file.name)
            by_code.setdefault(row["code"], []).append((a, b, row))
    chosen = []
    for code, spans in by_code.items():
        whole = [row for a, b, row in spans if a <= first and last <= b]
        if len(whole) == 1:
            chosen.append(whole[0])
            continue
        if len(whole) > 1:
            raise CutOff(f"Our price lists for {said} hold two prices for code {code} on the same days. They are not used.")
        starts = sorted(a for a, b, row in spans if first < a <= last)
        if starts and any(a <= first <= b for a, b, row in spans):
            raise TwoPrices(f"the price of code {code} changes inside this month, on {day_text(starts[0])}. This program can't review a month with two prices for one code yet")
        if code in NEEDED:
            raise nothing
    if not {r["code"] for r in chosen} >= set(NEEDED):
        raise nothing
    return Prices(rows=chosen, views_file=views_file)
