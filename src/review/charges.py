"""Your price list: a charge below Medicare's price.

Medicare pays the lower of the company's charge and its own price (Medicare Claims Processing Manual, chapter 13,
section 10.1). A company that never raised a charge gets less than Medicare would pay, on every such line.

This is not one of the billing checks, and it is in none of the three totals: it is about the next exams. It says
what the charge left out in this month. It doesn't say that a past bill can be changed.

It reads the optional column `charged_amount` of claims.csv. Only paid lines of traditional Medicare are read. One row
for each code and price area, not one for each line.
"""
from __future__ import annotations

from dataclasses import dataclass

from .model import MEDICARE, Month
from .prices import Prices, cents

TITLE = "Your price list"
RULE_ID = "PXR-022"  # its rule in rulebook/rules
RULE = "Medicare pays the lower of your charge and its own price. A charge below Medicare's price leaves the difference out."
SOURCE = "Medicare Claims Processing Manual, chapter 13, section 10.1"
MEANS = "This is what your charge left out in this month. It doesn't say that a past bill can be changed."
NO_COLUMN = ("Charges below Medicare's price", "The claims file has no column charged_amount, so we couldn't compare your charges with Medicare's prices.")
NONE_BELOW = "No charge on a paid Medicare line was below Medicare's price."


@dataclass
class Charge:
    code: str
    plain_words: str
    where: str            # the price area. Empty when the month has one list
    lines: int            # paid Medicare lines of this code with a charge below the price
    read: int             # paid Medicare lines of this code with a charge
    lowest: float
    highest: float
    price_low: float      # Medicare's price for one such line. Two values when the price differs by modifier or by day
    price_high: float
    difference: float     # the price less the charge, added up over the lines of the month
    refs: list[str]

    @property
    def price_text(self) -> str:
        return f"${self.price_low:,.2f}" if self.price_low == self.price_high else f"${self.price_low:,.2f} to ${self.price_high:,.2f}"

    @property
    def what(self) -> str:
        charge = f"${self.lowest:,.2f}" if self.lowest == self.highest else f"${self.lowest:,.2f} to ${self.highest:,.2f}"
        return (f"Code {self.code} ({self.plain_words}){' in ' + self.where if self.where else ''}: {self.lines} paid Medicare line{'s' if self.lines != 1 else ''} "
                f"had a charge of {charge}. Medicare's price is {self.price_text}. The charge left out ${self.difference:,.2f} in this month.")


def below_price(month: Month, prices: Prices) -> tuple[list[Charge], int]:
    """The codes whose charge was below Medicare's price, and how many lines were read.

    A line is read when it is a paid line of traditional Medicare with a charge and a public price. The price is
    the one of the line as it was billed: its modifiers, its units, its share of a shared trip, its home and its day."""
    groups: dict[tuple[str, str], dict] = {}
    read = 0
    for c in month.claims:
        if c.payer != MEDICARE or c.status != "paid" or c.charged_amount is None:
            continue
        price = prices.line_price(c)
        if price is None:
            continue
        read += 1
        g = groups.setdefault((c.code, prices.where(c)), {"read": 0, "low": []})
        g["read"] += 1
        if c.charged_amount < price - 0.005:
            g["low"].append((c, price))
    out = []
    for (code, where), g in groups.items():
        low = g["low"]
        if not low:
            continue
        out.append(Charge(code, prices.words(code), where, len(low), g["read"], min(c.charged_amount for c, _ in low), max(c.charged_amount for c, _ in low),
                          min(p for _, p in low), max(p for _, p in low), cents(sum(p - c.charged_amount for c, p in low)), [c.ref for c, _ in low]))
    return sorted(out, key=lambda x: (-x.difference, x.code, x.where)), read
