"""Store the answer to a question of the file check.

    python -m review.answer <the client's folder> "<question>" "<answer>" --who Ehi [--period 2026-10-01]

The question's name is on the alert, in the run's folder and in the output of `python -m review.intake`.

- A word we didn't know: the answer is our word for it, or `keep` to take the client's word as it is.
  It goes into the client's word list (words.csv) and counts for the next month too.
- A column we didn't know: the answer is our name for that column.
- Any other question: `go-on`, or the answer the question names (`leave-out`, `use-first`, `use-last`).
  It goes into answers.csv with the period, and counts for that period only.

Each answer is stored with who gave it and when.
"""
from __future__ import annotations

import argparse
import sys
from datetime import date
from pathlib import Path

from .intake import SIDE_COLUMNS, WORDS, About
from .reader_csv import LAYOUT

OTHER = {"EXAM-NO-DATE": ["leave-out"], "NUMBER-TWICE": ["use-first", "use-last"]}


class BadAnswer(ValueError):
    pass


def store(about: About, question: str, answer: str, who: str, when: str, period: str = "") -> str:
    """Returns a sentence that says what was stored."""
    parts = question.split(":")
    reason = parts[0]
    if not who.strip():
        raise BadAnswer("say who gave the answer")
    if reason == "WORD-UNKNOWN" and len(parts) >= 4:
        name, col, word = parts[1].removesuffix(".csv"), parts[2], ":".join(parts[3:])
        ours = [w for w in (WORDS.get((name, col)) or (["LT", "RT", "both"] if SIDE_COLUMNS.get(name) == col else [])) if w]
        if answer not in ours + ["keep"]:
            raise BadAnswer(f"the answer must be one of: {', '.join(ours + ['keep'])}")
        about.add_word(f"{col}:{name}", word, answer, who, when)
        return f"Stored in the word list: in {parts[1]}, column {col}, this word means {answer}."
    if reason == "COLUMN-UNKNOWN" and len(parts) >= 3:
        name, col = parts[1].removesuffix(".csv"), ":".join(parts[2:])
        if answer not in LAYOUT.get(name, []):
            raise BadAnswer(f"the answer must be one of our columns of {parts[1]}: {', '.join(LAYOUT.get(name, []))}")
        about.add_word(f"column:{name}", col, answer, who, when)
        return f"Stored in the word list: in {parts[1]}, the column {col} is our {answer}."
    if reason == "CODE-NAME-UNKNOWN" and len(parts) >= 2:
        from . import client_codes
        theirs = ":".join(parts[1:])
        code, _, side = answer.partition(":")
        if not client_codes.CODE.match(code.upper()) or side not in ("", "LT", "RT", "both"):
            raise BadAnswer("the answer must be a billing code, such as 73110, or a code and the side that the name says, such as 73110:LT. The sides are LT, RT and both")
        try:
            if client_codes.key(theirs) in client_codes.read(about.folder):
                raise BadAnswer("this name is in the list of codes already. Change its line in codes.csv by hand")
        except client_codes.CodesTrouble as e:
            raise BadAnswer(e.text.rstrip(".")) from None
        client_codes.add(about.folder, theirs, code.upper(), side, who, when)
        return f"Stored in the list of codes: this name means the code {code.upper()}" + (f", side {side}." if side else ".")
    allowed = OTHER.get(reason, ["go-on"])
    if answer not in allowed:
        raise BadAnswer(f"the answer must be one of: {', '.join(allowed)}")
    about.add_answer(period, question, answer, who, when)
    return f"Stored for the period {period or '(none)'}: {question} = {answer}."


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Store the answer to a question of the file check.")
    ap.add_argument("about", type=Path, help="the client's folder with words.csv and answers.csv")
    ap.add_argument("question")
    ap.add_argument("answer")
    ap.add_argument("--who", required=True)
    ap.add_argument("--when", default=None, help="the day of the answer, as 2026-12-25. Today when left out.")
    ap.add_argument("--period", default="", help="the first day of the period, as on the cover sheet")
    a = ap.parse_args(argv)
    try:
        print(store(About(a.about), a.question, a.answer, a.who, a.when or date.today().isoformat(), a.period))
    except BadAnswer as e:
        print(f"Not stored: {e}.", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
