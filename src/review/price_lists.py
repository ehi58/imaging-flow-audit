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

from .prices import VIEWS_FILE, Prices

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
            out.append(PriceList(path, r["state"].strip(), r["source"].strip(), rows, total))
    return out


def when_text(days: list[date]) -> str:
    first, last = min(days), max(days)
    return f"{first:%B %Y}" if (first.year, first.month) == (last.year, last.month) else f"{first:%B %Y} to {last:%B %Y}"


def _good(row: dict, name: str) -> tuple[date, date]:
    try:
        return date.fromisoformat(row["good_from"].strip()), date.fromisoformat(row["good_through"].strip())
    except (KeyError, ValueError):
        raise CutOff(f"Our price list {name} does not say for each code the first and the last day it is good for. It is not used.") from None


def pick(state: str, days: list[date], register: Path = REGISTER, views_file: Path = VIEWS_FILE) -> Prices:
    """The prices of one state that are good for every one of these days."""
    lists = read_register(register)
    said = " ".join(str(state or "").split())
    mine = [x for x in lists if x.state.casefold() == said.casefold()]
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
