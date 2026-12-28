"""A test on exams that the client knows, before the first real report.

    python -m review.known <folder with the month's files> --about <the client's folder> --pdf <file>

The client's folder holds `known.csv`:

    exam_number,client_says,reason
    X-0002,wrong,billed with the wrong side
    X-0003,right,

`client_says` is `right` or `wrong`. The page has four counts, and then one line for each exam where we differ, with
our reason. It changes nothing in the report: the test reads the findings and writes one page.

"We found something" means: a finding names the exam. A finding about a whole trip names no exam.
A line that we can't read is our side: nothing is written, and the text names the line.
"""
from __future__ import annotations

import csv
import sys
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

NAME = "known.csv"
COLUMNS = ["exam_number", "client_says", "reason"]
RIGHT, WRONG = "right", "wrong"
PDF_NAME = "test-on-known-exams.pdf"
NOTHING = "We found nothing for this exam. No check of ours saw a difference between its records."


class KnownTrouble(ValueError):
    def __init__(self, text: str, todo: str = ""):
        super().__init__(text)
        self.text, self.todo = text, todo or f"correct that line of {NAME} in the client's folder. Then run it again with the same command."


@dataclass(frozen=True)
class Known:
    line: int
    exam_number: str
    says: str
    reason: str


def read(folder: Path | None) -> list[Known]:
    if not folder or not (Path(folder) / NAME).exists():
        return []
    with (Path(folder) / NAME).open(newline="", encoding="utf-8-sig") as f:
        rows = list(csv.reader(f))
    if not rows:
        return []
    if [h.strip().lower() for h in rows[0]] != COLUMNS:
        raise KnownTrouble(f"{NAME}, line 1: the headings are not ours. They must be: {', '.join(COLUMNS)}.")
    out, seen = [], {}
    for n, row in enumerate(rows[1:], start=2):
        if not any(c.strip() for c in row):
            continue
        if len(row) != len(COLUMNS):
            raise KnownTrouble(f"{NAME}, line {n}: the line has {len(row)} cells. It must have {len(COLUMNS)}.")
        number, says, reason = (c.strip() for c in row)
        if not number:
            raise KnownTrouble(f"{NAME}, line {n}: the column exam_number is empty.")
        if says.lower() not in (RIGHT, WRONG):
            raise KnownTrouble(f"{NAME}, line {n}: the column client_says holds a word that is not ours. Our words are right and wrong.")
        if number in seen:
            raise KnownTrouble(f"{NAME}, line {n}: the same exam stands on line {seen[number]} too.")
        seen[number] = n
        out.append(Known(n, number, says.lower(), reason))
    return out


@dataclass
class Compared:
    right_nothing: list = field(default_factory=list)      # you say right, we found nothing
    wrong_found: list = field(default_factory=list)        # you say wrong, we found something
    right_found: list = field(default_factory=list)        # you say right, we found something
    wrong_nothing: list = field(default_factory=list)      # you say wrong, we found nothing
    not_in_files: list = field(default_factory=list)
    reasons: dict = field(default_factory=dict)            # exam number -> our reason, for the exams where we differ

    @property
    def tested(self) -> int:
        return len(self.right_nothing) + len(self.wrong_found) + len(self.right_found) + len(self.wrong_nothing)

    @property
    def agreed(self) -> int:
        return len(self.right_nothing) + len(self.wrong_found)

    def sentence(self) -> str:
        """The line for the summary. Empty when no exam was tested."""
        if not self.tested:
            return ""
        return f"Tested first on {self.tested:,} exam{'s' if self.tested != 1 else ''} that you know. We agreed on {self.agreed:,}."


def exam_of(finding) -> str:
    return finding.subject[5:] if finding.subject.startswith("Exam ") else ""


def compare(known: list[Known], exam_numbers: set[str], findings: list) -> Compared:
    found: dict[str, list] = {}
    for f in findings:
        if exam_of(f):
            found.setdefault(exam_of(f), []).append(f)
    out = Compared()
    for k in known:
        if k.exam_number not in exam_numbers:
            out.not_in_files.append(k)
            continue
        mine = found.get(k.exam_number, [])
        if k.says == RIGHT and not mine:
            out.right_nothing.append(k)
        elif k.says == WRONG and mine:
            out.wrong_found.append(k)
        elif k.says == RIGHT:
            out.right_found.append(k)
            out.reasons[k.exam_number] = " ".join(f.what for f in mine)
        else:
            out.wrong_nothing.append(k)
            out.reasons[k.exam_number] = NOTHING
    return out


def one_page(c: Compared, footer: str = "Made-up data. A test on known exams.", period: str = "") -> bytes:
    from .pdf import Page, write_pdf
    from .summary import MARGIN, Flow, TooLong

    for body in (11.0, 10.0, 9.0, 8.0, 7.2):
        page = Page()
        f = Flow(page, footer, body=body)
        try:
            f.y -= 18
            page.text(MARGIN, f.y, "A test on exams that you know", "bold", 20)
            f.space(6)
            f.para(c.sentence() or "No exam was tested.", "bold", 13)
            if period:
                f.para(f"The files are for {period}.")
            f.para("You gave us a list of exams and said for each one whether its billing is right or wrong. We ran our checks and compared. "
                   "\"We found something\" means that a finding names the exam. This test changes nothing in the report.")
            f.heading("The four counts")
            f.labelled(f"{len(c.right_nothing):,}", "You say right. We found nothing.")
            f.labelled(f"{len(c.wrong_found):,}", "You say wrong. We found something.")
            f.labelled(f"{len(c.right_found):,}", "You say right. We found something.")
            f.labelled(f"{len(c.wrong_nothing):,}", "You say wrong. We found nothing.")
            differ = c.right_found + c.wrong_nothing
            f.heading("Where we differ")
            if not differ:
                f.para("Nowhere. We agreed on every exam.")
            for k in differ:
                yours = f" Your reason: {k.reason}." if k.reason else ""
                f.para(f"{k.exam_number}. You say {k.says}. {c.reasons[k.exam_number]}{yours.replace('..', '.')}", indent=12, bullet="-")
            if c.not_in_files:
                f.heading("Not in the files")
                n = len(c.not_in_files)
                f.para(f"{n:,} exam{'s' if n != 1 else ''} of your list {'are' if n != 1 else 'is'} not in the files of this month. We did not count {'them' if n != 1 else 'it'}: "
                       + ", ".join(k.exam_number for k in c.not_in_files) + ".")
            return write_pdf([page], "A test on exams that you know")
        except TooLong:
            continue
    raise KnownTrouble("The page does not fit on one page.", f"give fewer exams in {NAME}, or ask for a page with smaller letters.")


def main(argv: list[str] | None = None) -> int:
    import argparse

    from . import run as review_run
    from .intake import DONE, NOTES

    ap = argparse.ArgumentParser(description="A test on exams that the client knows. Writes one page. Changes nothing in the report.")
    ap.add_argument("folder", type=Path, help="the folder with the month's files")
    ap.add_argument("--about", type=Path, required=True, help=f"the client's folder, with {NAME}")
    ap.add_argument("--pdf", type=Path, required=True, help="write the page here")
    ap.add_argument("--today", type=date.fromisoformat, default=None, help="the day the files came in. Today when left out.")
    a = ap.parse_args(argv)
    try:
        known = read(a.about)
    except KnownTrouble as e:
        print(f"Our side failed: {e.text} To do: {e.todo}", file=sys.stderr)
        return 2
    if not known:
        print(f"There is no {NAME} in the client's folder, or it lists no exam. Nothing was written.", file=sys.stderr)
        return 2
    j = review_run.judge(a.folder, a.about, today=a.today or date.today())
    if j.answer not in (DONE, NOTES):
        print(f"The files can't be reviewed yet: {j.answer}. Nothing was written.", file=sys.stderr)
        for i in j.top:
            print(f"  {i.reason}: {i.text}", file=sys.stderr)
        return 2
    c = compare(known, {r["exam_number"] for r in j.intake.rows["exams"]}, j.findings)
    cover = j.intake.cover.get("period_start")
    a.pdf.write_bytes(one_page(c, period=review_run.month_text(cover) if cover else ""))
    print(c.sentence())
    print(f"You say right, we found nothing: {len(c.right_nothing)}. You say wrong, we found something: {len(c.wrong_found)}. "
          f"You say right, we found something: {len(c.right_found)}. You say wrong, we found nothing: {len(c.wrong_nothing)}. Not in the files: {len(c.not_in_files)}.")
    print(f"wrote {a.pdf}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
