"""The plan of round 2: one wrong column at a time, and the answer each change must get. Made-up data only.

Written and committed on 25 December 2026, before the code it tests. The idea and the first numbers are
Claude's (25 December 2026): on the code of round 1, 139 of 375 changes gave other findings with no word
on the sample month, and 16 ended in a program error.

A change takes the good month and changes ONE thing in ONE column of ONE file, as a real export might.
Or it leaves out some rows. The cover sheet is filled in from the changed files, so its counts agree.
Then the whole review runs, up to its answer.

What each change must get (`must`):

    SAME      the review gives the findings of the good month. For a change in writing only (a hard
              space, a doubled space, a long dash) this is the only right answer, and a note says so.
    STOPPED   "a question first" or "files not usable". A reason names the changed file. The side
              is never "our side".

What no change may get:

    ERROR     the program ends with an error, or says "our side failed". A bad file is not our side.
    SILENT    the review ends as "done" or "done, with notes" and gives other findings than the good
              month. With 10 or more untrue findings this is never allowed. With fewer it is allowed
              only for a change that stands in STILL_SILENT below by name, with the reason why a
              program can't see it. STILL_SILENT is empty in this plan. Each entry is added after
              the code, in a commit of its own, and stands in docs/lab/bad-data.md too.

The test is tests/test_bad_data_one_column.py. It runs both seeds of tests/bad_data/harness.py.
"""
from __future__ import annotations

import collections
import csv
import io
import re
from datetime import date, timedelta

SAME, STOPPED, SILENT, ERROR = "same findings", "stopped or asked", "other findings, no word", "program error"
UNTRUE_LIMIT = 10          # this many untrue findings with no word is never allowed
WRITING = ("long dash for dash", "hard space for space", "space inside doubled")


def strip0(v: str) -> str:
    return re.sub(r"(?<!\d)0+(?=\d)", "", v)


def moved(days: int):
    def f(v: str) -> str:
        try:
            return (date.fromisoformat(v) + timedelta(days=days)).isoformat()
        except ValueError:
            return v
    return f


def each(fn):
    return lambda vals: [fn(v) for v in vals]


def every(k: int, fn):
    return lambda vals: [fn(v) if i % k == 0 else v for i, v in enumerate(vals)]


WHOLE = {
    "leading zeros lost": each(strip0),
    "column empty": each(lambda v: ""),
    "every third row empty": every(3, lambda v: ""),
    "cut to 6 letters": each(lambda v: v[:6]),
    "capitals": each(str.upper),
    ".0 added to numbers": each(lambda v: v + ".0" if re.fullmatch(r"\d+", v) else v),
    "moved down one row": lambda vals: [vals[-1]] + vals[:-1],
    "sorted by itself": sorted,
    "first value in every row": lambda vals: [vals[0]] * len(vals),
    "long dash for dash": each(lambda v: v.replace("-", "\u2013")),
    "hard space for space": each(lambda v: v.replace(" ", "\u00a0")),
    "space inside doubled": each(lambda v: v.replace(" ", "  ")),
}
DATE_ONLY = {"one day earlier": each(moved(-1)), "one day later": each(moved(1)), "one month earlier": each(moved(-31))}
ROWS = {
    "last fifth of the rows missing, cover sheet agrees": lambda rs: rs[:len(rs) - len(rs) // 5],
    "every tenth row missing, cover sheet agrees": lambda rs: [r for i, r in enumerate(rs) if i % 10 != 4],
}


def changes(rows0: dict[str, list[dict]], layout: dict[str, list[str]], date_columns: dict[str, list[str]]):
    """Every change of the plan for one month: (file, column, label, the file's changed rows). The column is "" when rows are left out."""
    for name, columns in layout.items():
        for col in columns:
            vals = [r[col] for r in rows0[name]]
            kinds = dict(WHOLE)
            if col in date_columns.get(name, []):
                kinds.update(DATE_ONLY)
            for label, fn in kinds.items():
                new = fn(vals)
                if new != vals:
                    yield name, col, label, [{**r, col: v} for r, v in zip(rows0[name], new)]
        for label, keep in ROWS.items():
            yield name, "", label, keep(rows0[name])


def to_bytes(columns: list[str], rows: list[dict]) -> bytes:
    s = io.StringIO()
    w = csv.DictWriter(s, fieldnames=columns, lineterminator="\n")
    w.writeheader()
    w.writerows(rows)
    return s.getvalue().encode("utf-8")


def must(name: str, col: str, label: str) -> set[str]:
    """The outcomes a change may get."""
    if label in WRITING:
        return {SAME}
    return {SAME, STOPPED}


def as_counter(findings) -> collections.Counter:
    return collections.Counter((x.key, tuple(sorted(str(v) for v in getattr(x, "exams", []) or [])), x.amount, x.total) for x in findings)


# Changes that may stay silent, each with the reason why a program can't see it. Empty in the plan.
# (file, column, label) -> the reason
STILL_SILENT: dict[tuple[str, str, str], str] = {}
