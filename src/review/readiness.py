"""The one-page answer for the client: can we use these files?

It is made from the file check alone, so it works on blank or sample exports, without a review.
Plain words, one page. It holds file names, column names, row numbers and counts, never a value from a cell.
"""
from __future__ import annotations

import re

from .intake import COVER, DONE, NOT_USABLE, NOTES, QUESTION, STOP_LEVEL, QUESTION_LEVEL, Intake, Issue
from .pdf import Page, write_pdf
from .reader_csv import LAYOUT
from .summary import MARGIN, WIDTH, Flow, TooLong

NAME = "can-we-use-these-files.pdf"
DEFAULT_FOOTER = "Made-up data. Sample file check."
LIMIT = "A limit: this check can't find a name inside a sentence, such as in the reason for an exam. Please look at free text yourself before you send it."
HEAD = {DONE: "Yes. We can use these files as they are.", NOTES: "Yes. We can use these files. We put a few small things right.",
        QUESTION: "Not yet. The files open, but we have a question first.", NOT_USABLE: "No. We can't use these files yet."}
WORD = {DONE: "Usable", NOTES: "Usable, with a note", QUESTION: "A question", NOT_USABLE: "Not usable"}


def for_client(issue: Issue) -> str:
    """What the client should do, in words for the client. The check's own `ask` speaks to us."""
    if issue.reason == "PATIENT-DETAILS":
        return f"Please send a new {issue.file} without patient details. We read no further and we deleted the file we got."
    ask = re.split(r" (?:Answer |If they |If it is)", issue.ask)[0].strip()
    ask = re.sub(r"^Ask the client to ", "Please ", ask)
    ask = re.sub(r"^Ask the client for ", "Please send us ", ask)
    ask = re.sub(r"^Ask the client (which|what|whether|how) ", r"Please tell us \1 ", ask)
    return ask


def one_page(result: Intake, footer: str = DEFAULT_FOOTER, period: str = "") -> bytes:
    for body, most in ((10.5, 3), (9.6, 2), (9.0, 1), (8.4, 1)):
        try:
            return _page(result, footer, period, body, most)
        except TooLong:
            continue
    return _page(result, footer, period, 8.0, 1, short=True)


def _page(result: Intake, footer: str, period: str, body: float, most: int, short: bool = False) -> bytes:
    page = Page()
    f = Flow(page, footer, body=body)
    f.y -= 18
    page.text(MARGIN, f.y, "Can we use these files?", "bold", 20)
    f.space(6)
    f.para(HEAD[result.answer], "bold", 13)
    if period:
        f.para(f"The files are for {period}.")
    f.space(2)
    f.para("We looked at the files before we counted anything. We read the headings, the dates, the amounts and the words, and we compared the files with the cover sheet and with each other.")
    f.heading("File by file")
    for name in list(LAYOUT) + [COVER]:
        mine = [i for i in result.issues if i.file == f"{name}.csv"]
        state = result.files.get(name, DONE)
        f.labelled(f"{name}.csv:", WORD[state] + ".")
        level = STOP_LEVEL if state == NOT_USABLE else QUESTION_LEVEL if state == QUESTION else None
        shown = [i for i in mine if i.level == level] if level else []
        for i in shown[:most]:
            f.para(i.text if short else f"{i.text} {for_client(i)}", indent=14, bullet="-")
        if len(shown) > most:
            f.para(f"And {len(shown) - most} more. The full list comes with this page.", indent=14)
    loose = [i for i in result.issues if not i.file and i.level in (STOP_LEVEL, QUESTION_LEVEL)]
    for i in loose[:most]:
        f.para(i.text, indent=14, bullet="-")
    notes = result.notes
    if notes and not short:
        f.heading("Small things we put right")
        for i in notes[:most + 2]:
            f.para(i.text, indent=14, bullet="-")
        if len(notes) > most + 2:
            f.para(f"And {len(notes) - most - 2} more notes.", indent=14)
    f.heading("What this page does not say")
    f.para("It says whether the files can be read and fit together. It does not say whether a bill is right. That is the review.")
    f.para(LIMIT)
    return write_pdf([page], "Can we use these files?")
