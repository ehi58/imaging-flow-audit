"""One page for the client: what we agreed, before the first report.

    python -m review.agreed <the client's folder> --pdf <file>
    python -m review.agreed <the client's folder> --yes "<name>" [--when 2026-12-28]

The page is made from five files in the client's folder: settings.csv, words.csv, codes.csv, rules.csv and homes.csv.
It has six parts: the month, the homes and the kinds of exam; what we leave out and why; how we read your words;
how the list is sorted; what we can't do yet (from wishes.csv: wish, who, when); and a line for the client's yes.

The yes is stored in agreed.csv with the name, the day and a fingerprint of the five files. When one of the five
changes later, the next run asks first: "The rules changed since the client said yes." A new yes lets it go on.
A client's folder without agreed.csv works as before, and the run says so in its notes.
"""
from __future__ import annotations

import csv
import hashlib
import sys
from datetime import date
from pathlib import Path

from . import client_codes, client_rules

FILES = ("settings.csv", "words.csv", "codes.csv", "rules.csv", "homes.csv")
NAME = "agreed.csv"
COLUMNS = ["name", "day", "fingerprint"]
WISHES = "wishes.csv"
WISH_COLUMNS = ["wish", "who", "when"]
FIRST = {"": "as before: by the kind of finding, then by the day of the exam",
         "amount": "the largest amount first", "home": "by nursing home", "kind": "by the kind of exam", "date": "by the day of the exam"}
EXAMPLES = 5
CHANGED = "The rules changed since the client said yes."
NO_YES = "No yes of the client is on file for these rules. The page \"What we agreed\" was not signed yet."
PDF_TITLE = "What we agreed"


class AgreedTrouble(ValueError):
    def __init__(self, text: str, todo: str = ""):
        super().__init__(text)
        self.text, self.todo = text, todo or "correct that line in the client's folder. Then run it again with the same command."


def fingerprint(folder: Path) -> str:
    """One value for the five files as they are now. A file that is not there counts as not there."""
    h = hashlib.sha256()
    for name in FILES:
        p = Path(folder) / name
        h.update(name.encode() + b"\0" + (hashlib.sha256(p.read_bytes().replace(b"\r\n", b"\n")).hexdigest().encode() if p.exists() else b"not there") + b"\n")
    return h.hexdigest()


def _table(folder: Path, name: str, columns: list[str] | None = None) -> list[dict]:
    p = Path(folder) / name
    if not p.exists():
        return []
    with p.open(newline="", encoding="utf-8-sig") as f:
        rows = list(csv.reader(f))
    if not rows:
        return []
    head = [h.strip().lower() for h in rows[0]]
    if columns is not None and head != columns:
        raise AgreedTrouble(f"{name}, line 1: the headings are not ours. They must be: {', '.join(columns)}.")
    out = []
    for n, row in enumerate(rows[1:], start=2):
        if not any(c.strip() for c in row):
            continue
        if len(row) != len(head):
            raise AgreedTrouble(f"{name}, line {n}: the line has {len(row)} cells. It must have {len(head)}.")
        out.append({**{h: c.strip() for h, c in zip(head, row)}, "_line": n})
    return out


def yeses(folder: Path) -> list[dict]:
    return _table(folder, NAME, COLUMNS)


def last_yes(folder: Path | None) -> dict | None:
    if not folder:
        return None
    rows = yeses(folder)
    return rows[-1] if rows else None


def state(folder: Path | None) -> str:
    """"" when the client's folder has no agreed.csv, "yes" when the last yes fits the five files, "changed" when it does not."""
    y = last_yes(folder)
    if y is None:
        return ""
    return "yes" if y["fingerprint"] == fingerprint(folder) else "changed"


def say_yes(folder: Path, name: str, day: str) -> str:
    if not name.strip():
        raise AgreedTrouble("Say who gave the yes.", "give the name with --yes.")
    p = Path(folder) / NAME
    new = not p.exists()
    with p.open("a", newline="", encoding="utf-8") as f:
        w = csv.writer(f, lineterminator="\n")
        if new:
            w.writerow(COLUMNS)
        w.writerow([name.strip(), day, fingerprint(folder)])
    return f"Stored: the yes of {name.strip()} on {day}, for the five files as they are now."


def wishes(folder: Path) -> list[dict]:
    rows = _table(folder, WISHES, WISH_COLUMNS)
    for r in rows:
        if not r["wish"] or not r["who"] or not r["when"]:
            raise AgreedTrouble(f"{WISHES}, line {r['_line']}: the wish, who asked for it, or the day is missing.")
    return rows


def settings_of(folder: Path) -> dict[str, str]:
    return {r.get("what", ""): r.get("value", "") for r in _table(folder, "settings.csv")}


def first_of(told: dict[str, str]) -> str:
    """The setting `first`: amount, home, kind or date. Empty: the order of before."""
    v = (told.get("first") or "").strip().lower()
    if v not in FIRST:
        raise AgreedTrouble("settings.csv: the setting first holds a word that is not ours. Our words are amount, home, kind and date.",
                            "correct the line \"first,...\" of settings.csv in the client's folder, or take it out. Then run it again with the same command.")
    return v


def word_lines(folder: Path) -> list[str]:
    """How we read their words: one sentence for each word of words.csv and each name of codes.csv."""
    out = []
    for r in _table(folder, "words.csv"):
        kind, _, where = r.get("kind", "").partition(":")
        theirs, ours = r.get("theirs", ""), r.get("ours", "")
        if kind == "column":
            out.append(f"In {where}.csv, your column \"{theirs}\" is our column {ours}.")
        elif ours == "keep":
            out.append(f"In {where}.csv, column {kind}: we keep your word \"{theirs}\" as it is.")
        else:
            out.append(f"In {where}.csv, column {kind}: your word \"{theirs}\" means {ours}.")
    try:
        codes = client_codes.read(folder)
    except client_codes.CodesTrouble as e:
        raise AgreedTrouble(e.text, e.todo) from None
    for e in codes.values():
        out.append(f"Your exam name \"{e.theirs}\" is the billing code {e.code}" + (f", side {e.side}." if e.side else "."))
    return out


def rule_lines(folder: Path) -> list[str]:
    from .intake import About
    try:
        rules = client_rules.read(About(folder))
    except client_rules.RulesTrouble as e:
        raise AgreedTrouble(e.text, e.todo) from None
    out = []
    for r in rules:
        what = "We leave out the exams" if r.rule == client_rules.LEAVE else "We don't list as never billed the exams"
        where = r.where if r.what != "exam" else f"with the number {r.value}"
        out.append(f"{what} {where}. You said: \"{r.why}\" ({r.who}, {r.when}).")
    return out


def build(folder: Path, footer: str = "Made-up data. What we agreed.") -> bytes:
    from .pdf import Page, write_pdf
    from .summary import MARGIN, Flow, TooLong

    folder = Path(folder)
    told = settings_of(folder)
    first = first_of(told)
    homes = [r.get("home", "") for r in _table(folder, "homes.csv") if r.get("home")]
    words = word_lines(folder)
    rules = rule_lines(folder)
    wish = wishes(folder)
    yes = last_yes(folder)
    fits = yes is not None and yes["fingerprint"] == fingerprint(folder)

    def pages(body: float) -> list:
        made = [Page()]
        f = Flow(made[0], footer, body=body)

        def para(text, *a, **k):
            """A paragraph. When the page is full it goes on a new page: nothing is dropped."""
            nonlocal f
            try:
                f.para(text, *a, **k)
            except TooLong:
                if len(made) >= 6:
                    raise
                made.append(Page())
                f = Flow(made[-1], footer, body=body)
                f.para(text, *a, **k)

        def heading(text):
            nonlocal f
            try:
                f.heading(text)
            except TooLong:
                made.append(Page())
                f = Flow(made[-1], footer, body=body)
                f.heading(text)

        f.y -= 18
        made[0].text(MARGIN, f.y, PDF_TITLE, "bold", 20)
        f.space(6)
        para(f"{told.get('company') or 'Your company'}. This page says how we will review your files. Please read it and say yes, or tell us what to change.")
        heading("1. The month, the homes and the kinds of exam")
        para(f"The first month: {told.get('month') or 'not said yet'}. The state: {told.get('state') or 'not said yet'}. The kinds of exam: {told.get('kinds') or 'not said yet'}.")
        if homes:
            shown = ", ".join(homes[:12]) + (f" and {len(homes) - 12} more" if len(homes) > 12 else "")
            para(f"{len(homes):,} nursing home{'s' if len(homes) != 1 else ''}: {shown}.")
        else:
            para("The nursing homes: not said yet.")
        heading("2. What we leave out, and why")
        if not rules:
            para("Nothing. Every finished exam is compared.")
        for line in rules:
            para(line, indent=12, bullet="-")
        if rules:
            para("Nothing is left out silently. Each report names every rule and says how many exams it took out.")
        heading("3. How we read your words")
        if not words:
            para("Your files use our words and billing codes. We have no word list for you.")
        for line in words[:EXAMPLES]:
            para(line, indent=12, bullet="-")
        if len(words) > EXAMPLES:
            para(f"These are {EXAMPLES} of {len(words):,}. The next page lists every one.")
        heading("4. How the list is sorted")
        para(f"The list of findings in the workbook is sorted {FIRST[first]}. The findings and the totals are the same in every order.")
        heading("5. What we can't do yet")
        if not wish:
            para("Nothing is open. You asked for nothing that we can't do.")
        for w in wish:
            para(f"{w['wish']} ({w['who']}, {w['when']}).", indent=12, bullet="-")
        heading("6. Your yes")
        if fits:
            para(f"Yes on file: {yes['name']}, {yes['day']}. It is for this page as it is now.")
        elif yes is not None:
            para(f"{CHANGED} The last yes was from {yes['name']}, {yes['day']}. Please read the page again.")
        if not fits:
            f.space(10)
            para("Yes, this is what we agreed.     Name: ____________________________     Day: ________________")
        if len(words) > EXAMPLES:
            made.append(Page())
            f = Flow(made[-1], footer, body=body)
            f.y -= 14
            made[-1].text(MARGIN, f.y, "How we read your words: every one", "bold", 16)
            f.space(6)
            for line in words:
                para(line, indent=12, bullet="-")
        return made

    last = None
    for body in (11.0, 10.2, 9.4, 8.6):
        try:
            made = pages(body)
        except TooLong as e:
            last = e
            continue
        if len(made) <= (2 if len(words) > EXAMPLES else 1) or body == 8.6:
            return write_pdf(made, PDF_TITLE)
        last = made
    if isinstance(last, list):
        return write_pdf(last, PDF_TITLE)
    raise AgreedTrouble("The page does not fit.", "the layout of the page has to be changed for this client.")


def main(argv: list[str] | None = None) -> int:
    import argparse

    ap = argparse.ArgumentParser(description="One page for the client: what we agreed. Or store the client's yes.")
    ap.add_argument("about", type=Path, help="the client's folder")
    ap.add_argument("--pdf", type=Path, default=None, help="write the page here")
    ap.add_argument("--yes", default=None, help="store the client's yes: the name of who said it")
    ap.add_argument("--when", default=None, help="the day of the yes, as 2026-12-28. Today when left out.")
    a = ap.parse_args(argv)
    if not a.pdf and a.yes is None:
        ap.error("give --pdf to write the page, or --yes to store the client's yes")
    if not a.about.is_dir():
        print("Our side failed: the client's folder is not there.", file=sys.stderr)
        return 2
    try:
        if a.yes is not None:
            build(a.about)          # a yes is stored only for a page that can be made
            print(say_yes(a.about, a.yes, a.when or date.today().isoformat()))
        if a.pdf:
            a.pdf.write_bytes(build(a.about))
            print(f"wrote {a.pdf}")
    except AgreedTrouble as e:
        print(f"Our side failed: {e.text} To do: {e.todo}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
