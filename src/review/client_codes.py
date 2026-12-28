"""The client's own exam names and local codes: `codes.csv` in the client's folder.

    theirs,code,side,who,when
    XR WRIST 3V LT,73110,LT,Dana,2026-12-28
    CHEST 1V,71045,,Dana,2026-12-28

`theirs` is what their system writes where we expect a billing code: in orders.csv (exam_ordered), in exams.csv
(exam_done) and in claims.csv (code). `code` is the billing code. `side` is LT, RT, both or empty: the side that
the name itself says, when it says one.

A name is read only when it stands in this list, letter for letter. Capitals and spaces at the ends don't count.
A name that is not in the list is a question. It is never guessed, not even when one letter differs.
A line that we can't read is our side: the run stops and names the line.
"""
from __future__ import annotations

import csv
import re
from dataclasses import dataclass
from pathlib import Path

NAME = "codes.csv"
COLUMNS = ["theirs", "code", "side", "who", "when"]
SIDES = ("LT", "RT", "both", "")
CODE = re.compile(r"^(\d{5}|[A-Z]\d{4})$")       # a CPT code, or a HCPCS code such as R0070
CODE_AS_NUMBER = re.compile(r"^\d{5}\.0+$")       # a spreadsheet wrote 71045.0. The file check reads it as the code


class CodesTrouble(ValueError):
    """A line of the client's list that we can't read. `text` names the file and the line, and holds no value from a cell."""

    def __init__(self, text: str, todo: str = ""):
        super().__init__(text)
        self.text, self.todo = text, todo or f"correct that line of {NAME} in the client's folder. Then run it again with the same command."


@dataclass(frozen=True)
class Entry:
    line: int
    theirs: str
    code: str
    side: str
    who: str
    when: str


def key(name: str) -> str:
    return str(name or "").strip().casefold()


def is_code(value: str) -> bool:
    """Is this cell a billing code already? Then the list is not asked."""
    v = str(value or "").strip().upper()
    return bool(CODE.match(v) or CODE_AS_NUMBER.match(v))


def read(folder: Path | None) -> dict[str, Entry]:
    """The list, by the name in small letters. No file: an empty list."""
    if not folder or not (Path(folder) / NAME).exists():
        return {}
    with (Path(folder) / NAME).open(newline="", encoding="utf-8-sig") as f:
        rows = list(csv.reader(f))
    if not rows:
        return {}
    heading = [h.strip().lower() for h in rows[0]]
    if heading != COLUMNS:
        raise CodesTrouble(f"{NAME}, line 1: the headings are not ours. They must be: {', '.join(COLUMNS)}.")
    out: dict[str, Entry] = {}
    for n, row in enumerate(rows[1:], start=2):
        if not any(c.strip() for c in row):
            continue
        if len(row) != len(COLUMNS):
            raise CodesTrouble(f"{NAME}, line {n}: the line has {len(row)} cells. It must have {len(COLUMNS)}.")
        theirs, code, side, who, when = (c.strip() for c in row)
        if not theirs:
            raise CodesTrouble(f"{NAME}, line {n}: the column theirs is empty.")
        if not CODE.match(code.upper()):
            raise CodesTrouble(f"{NAME}, line {n}: the column code is empty, or it does not hold a billing code. A billing code has five numbers, or one letter and four numbers.")
        side = {"lt": "LT", "rt": "RT", "both": "both", "": ""}.get(side.lower())
        if side is None:
            raise CodesTrouble(f"{NAME}, line {n}: the column side holds a word that is not ours. Our words are LT, RT and both. It may be empty.")
        if not who or not when:
            raise CodesTrouble(f"{NAME}, line {n}: who gave the code, or the day, is missing.")
        if key(theirs) in out:
            raise CodesTrouble(f"{NAME}, line {n}: the same name stands on line {out[key(theirs)].line} too. A name can have one code only.")
        out[key(theirs)] = Entry(n, theirs, code.upper(), side, who, when)
    return out


def add(folder: Path, theirs: str, code: str, side: str, who: str, when: str) -> None:
    Path(folder).mkdir(parents=True, exist_ok=True)
    p = Path(folder) / NAME
    new = not p.exists()
    with p.open("a", newline="", encoding="utf-8") as f:
        w = csv.writer(f, lineterminator="\n")
        if new:
            w.writerow(COLUMNS)
        w.writerow([theirs.strip(), code, side, who, when])
