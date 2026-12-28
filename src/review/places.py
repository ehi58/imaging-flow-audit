"""Where each nursing home is: the client's `homes.csv`. The county finds Medicare's price area.

    home,state,county

Medicare has more than one price inside a state, and the price goes by the place where the exam was done
(Medicare Claims Processing Manual, chapter 1, section 10.1.1; for the trip and set-up fees of a portable x-ray,
chapter 13, section 90.3). So we need the county of each home. It is never guessed: a home with no line, or with a
county that we can't place, is a question.

The file is in the client's folder, beside `settings.csv`. The made-up sample company has its homes in the repo.
"""
from __future__ import annotations

import csv
from dataclasses import dataclass, field
from pathlib import Path

from . import price_lists

NAME = "homes.csv"
COLUMNS = ["home", "state", "county"]
SAMPLE_HOMES = Path(__file__).resolve().parents[2] / "data" / "billing-review" / "sample-homes.csv"


def home_key(name: str) -> str:
    return " ".join(str(name or "").split()).casefold()


@dataclass
class Places:
    homes: dict[str, tuple[str, str]] = field(default_factory=dict)      # the home as the files write it -> (state, county)
    no_line: list[str] = field(default_factory=list)                    # homes of the month that homes.csv does not have
    no_county: list[str] = field(default_factory=list)                  # homes whose line names no state or no county
    unsure: list[str] = field(default_factory=list)                     # homes whose county is close to a named one, and not the same
    no_list: list[str] = field(default_factory=list)                    # homes whose county no list of that state takes
    file_there: bool = True

    @property
    def open(self) -> int:
        return len(self.no_line) + len(self.no_county) + len(self.unsure) + len(self.no_list)


def told(client: str, about: Path | None) -> tuple[dict[str, tuple[str, str]], bool]:
    """What we were told: home -> (state, county), and whether a file was there.

    A client with a folder of its own has its own homes.csv. Only the made-up sample company reads the repo's list."""
    p = Path(about) / NAME if about else None
    own = p is not None and (p.exists() or (Path(about) / "settings.csv").exists())
    out: dict[str, tuple[str, str]] = {}
    if own:
        if not p.exists():
            return {}, False
        with p.open(newline="", encoding="utf-8-sig") as f:
            for r in csv.DictReader(f):
                r = {(k or "").strip().lower(): (v or "").strip() for k, v in r.items()}
                if r.get("home"):
                    out[home_key(r["home"])] = (r.get("state", ""), r.get("county", ""))
        return out, True
    with SAMPLE_HOMES.open(newline="", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            if r["client"].strip() == str(client):
                out[home_key(r["home"])] = (r["state"].strip(), r["county"].strip())
    return out, bool(out)


def place(homes_of_month: list[str], client: str, about: Path | None, default_state: str, register: Path | None = None) -> Places:
    """Place every home of the month. A line with no state takes the client's own state."""
    known, there = told(client, about)
    lists = price_lists.read_register(register or price_lists.REGISTER)
    states = {x.state.casefold() for x in lists}
    out = Places(file_there=there)
    for home in dict.fromkeys(h for h in homes_of_month if h):
        got = known.get(home_key(home))
        if got is None:
            out.no_line.append(home)
            continue
        state, county = got[0] or default_state, got[1]
        one_area = len([x for x in lists if x.state.casefold() == state.casefold()]) == 1
        if not state or (not county and not one_area):
            out.no_county.append(home)
            continue
        if state.casefold() not in states:
            out.homes[home] = (state, county)       # a state we hold no list for: the price step says so, as our side
            continue
        try:
            x = price_lists.area_of(state, county or "-", lists)
        except price_lists.CountyUnsure:
            out.unsure.append(home)
            continue
        if x is None:
            out.no_list.append(home)
            continue
        out.homes[home] = (state, county or "-")
    return out
