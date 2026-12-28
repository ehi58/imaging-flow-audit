"""Look at the files before anything is counted.

    python -m review.intake <folder> [--about <the client's folder>] [--pdf <file>]

The file check reads the seven exports and the cover sheet. It ends with one answer:

    done                 everything can be used as it is
    done, with notes     we put small things right, or left something out; each one is a note
    a question first     the files open, but something doesn't fit; a person answers before a report is made
    files not usable     the data can't be used; no report

Every reason says whose side it is on: "the file", "the client's system", "our side" or
"not known yet". The rules are fixed. The same file gives the same answer every time.
Nothing here guesses a word: an unknown word is a question, and its answer goes into the
client's word list.

A reason's `text` is safe for a mail: it holds file names, column names, row numbers and
counts, never a value from a cell (docs/lab/rules.md, P2). Values go to `local`, which
stays in the run's folder on the PC.

A limit: the check can't find a name inside a sentence, such as in the reason for an exam.
"""
from __future__ import annotations

import csv
import io
import re
import zipfile
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path

from . import together
from .model import MEDICARE_FIRST
from .reader_csv import LAYOUT, OPTIONAL
from .settings import Settings

DONE, NOTES, QUESTION, NOT_USABLE = "done", "done, with notes", "a question first", "files not usable"
NOTE_LEVEL, QUESTION_LEVEL, STOP_LEVEL = "note", "question", "not usable"
FILE, CLIENT, OURS, UNKNOWN = "the file", "the client's system", "our side", "not known yet"

COVER = "about-these-files"
COVER_KEYS = ["period_start", "period_end", "bills_through"] + [f"rows_{n}" for n in LAYOUT] + ["total_allowed_amount"]
TITLE_LINES = 10          # up to this many lines may stand above the headings
MATCH_CLAIMS, MATCH_EXAMS, MATCH_HOME, HOME_MIN = 0.95, 0.80, 0.50, 5
SHOW_ROWS = 10            # a text names this many rows, then says how many more

DATE_COLUMNS = {"orders": ["order_date"], "exams": ["exam_date"], "trips": ["trip_date"], "reports": ["date_signed"],
                "coverage": ["start", "end", "skilled_stay_start", "skilled_stay_end"], "claims": ["service_date"], "home_invoices": ["invoice_date"]}
PERIOD_COLUMNS = {"exams": "exam_date", "trips": "trip_date", "claims": "service_date"}   # these dates must fall in the period on the cover sheet
INT_COLUMNS = {"claims": ["line", "units"], "exams": ["images_taken"]}
CODE_COLUMNS = {"claims": ["code"], "exams": ["exam_done"], "orders": ["exam_ordered"]}
KEYS = {"orders": ["order_number"], "exams": ["exam_number"], "trips": ["trip_number"], "reports": ["exam_number"], "coverage": ["patient_number", "start"],
        "claims": ["claim_number", "line"], "home_invoices": ["exam_number"]}
# Our own words. A client's word that is none of these is a question, never a guess.
WORDS = {
    ("exams", "status"): ["finished", "cancelled"],
    ("orders", "order_status"): ["new", "changed", "replaced", "cancelled", ""],
    ("claims", "status"): ["paid", "denied"],
    ("claims", "payer"): ["Medicare", "Medicare Advantage", "Medicaid", "Commercial", "Private pay"],
    ("coverage", "payer"): ["Medicare", "Medicare Advantage", "Medicaid", "Commercial", "Private pay"],
    ("orders", "named_practitioner"): ["yes", "no", ""],
}
EQUIPMENT = {"x-ray": "x-ray", "ekg": "EKG", "ultrasound": "ultrasound"}     # trips.csv, column equipment: one or more of these
SIDE_COLUMNS = {"exams": "side", "orders": "side"}
SIDES = {"lt": "LT", "left": "LT", "l": "LT", "rt": "RT", "right": "RT", "r": "RT", "both": "both", "bilateral": "both", "": ""}

# Column names that say "patient details". We ask clients to leave these out.
DETAIL_NAME = re.compile(r"(^|_)(name|firstname|lastname|first|last|surname|dob|birth|birthdate|born|address|addr|street|phone|telephone|tel|mobile|cell|ssn|social|mbi|hicn|email|zip)(_|$)")
SSN = re.compile(r"(?<![\dA-Za-z-])\d{3}-\d{2}-\d{4}(?![\dA-Za-z-])")
# The Medicare number (MBI): 11 characters. Positions 1, 4, 7, 10 and 11 are numbers (the first is 1 to 9), positions
# 2, 5, 8 and 9 are letters, positions 3 and 6 are either. The letters S, L, O, I, B and Z are never used. The card shows
# it with two dashes, which are not part of the number.
# Source: CMS, "Understanding the Medicare Beneficiary Identifier (MBI) Format",
# https://www.cms.gov/medicare/new-medicare-card/understanding-the-mbi.pdf (read 25 December 2026).
_A, _AN = "[AC-HJKMNP-RT-Y]", "[AC-HJKMNP-RT-Y0-9]"
MBI = re.compile(rf"(?<![0-9A-Za-z-])[1-9]{_A}{_AN}\d-?{_A}{_AN}\d-?{_A}{_A}\d\d(?![0-9A-Za-z-])", re.I)
SHAPES = [(SSN, "a Social Security number"), (MBI, "a Medicare number")]

# Round 2. Columns of ours that hold free text. With every column that is not ours, they are looked into for patient details.
TEXT_COLUMNS = {"orders": ["reason"], "trips": ["equipment"], "reports": ["reading_group"]}
YEARS_BACK = 10           # a date this many years back, in a text or in a column that is not ours, is read as a date of birth
_DAY = r"(?:(?:19|20)\d\d-\d{1,2}-\d{1,2}|\d{1,2}/\d{1,2}/(?:19|20)\d\d)"
ANY_DAY = re.compile(rf"(?<![\d/-]){_DAY}(?![\d/-])")
BORN = re.compile(r"(?<![a-z])(dob|d\.o\.b\.?|born|birth ?(day|date)?|date of birth)(?![a-z])", re.I)
PHONE = re.compile(r"(?<![\d-])(?:\(\d{3}\) ?|\d{3}[-. ])\d{3}[-. ]\d{4}(?![\d-])")
EMAIL = re.compile(r"[\w.+-]+@[\w-]+(\.[\w-]+)+")
# Hard spaces and long dashes, as word processors and some exports write them. Read as a normal space and a normal dash.
ODD_SPACE = re.compile("[\u00a0\u2007\u2009\u202f\u3000]")
ODD_DASH = re.compile("[\u2010-\u2015\u2212]")


CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")     # not the tab and not a line break: a quoted text may hold those
EMPTY_WORDS = {"null", "(null)", "n/a", "#n/a", "-", "--", "0000-00-00", "00/00/0000"}     # what programs write into an empty cell
CELL_LIMIT = 5000         # letters in one cell. More is not a cell of these files
csv.field_size_limit(2 ** 31 - 1)       # a huge cell is our question to ask, not the reader's error
LABELS = {"patient", "pt", "id", "mrn", "no", "nr", "num", "number"}    # words that a patient number may carry
MONTHS = {m: n for n, names in enumerate(("january", "february", "march", "april", "may", "june", "july", "august", "september", "october", "november", "december"), 1) for m in (names, names[:3])}
MONTHS["sept"] = 9
WITH_TIME = re.compile(r"(\d{4}-\d{1,2}-\d{1,2})[T ](\d{1,2}):(\d{2})(?::(\d{2})(?:[.,]\d+)?)?\s*(Z|[+-]\d{2}(?::?\d{2})?)?", re.I)
DATE_TAGS = {"time": "with a time", "zone": "with a time zone", "short year": "with two-digit years", "word": "with the month as a word"}


def loosen_day(v: str, zone: str) -> tuple[str, str]:
    """A date as programs write it, turned into one that `parse_day` reads: (the value, what was different).

    Only when there is one way to read it. With a time zone, the day is the day in the client's time zone, `zone`.
    When the client's time zone is not known, the day is not guessed: the second part is then "zone not known"."""
    m = WITH_TIME.fullmatch(v)
    if m:
        day, _ = parse_day(m[1])
        hh, mm, ss = int(m[2]), int(m[3]), int(m[4] or 0)
        if day is None or hh > 23 or mm > 59 or ss > 59:
            return v, ""
        if not m[5]:
            return day.isoformat(), "time"
        off = m[5].upper()
        sign, digits = (1, "0000") if off == "Z" else (1 if off[0] == "+" else -1, off[1:].replace(":", "").ljust(4, "0"))
        if int(digits[:2]) > 14 or int(digits[2:]) > 59:
            return v, ""
        if not zone:
            return day.isoformat(), "zone not known"
        from datetime import datetime, timezone
        from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

        try:
            there = ZoneInfo(zone)
        except (ZoneInfoNotFoundError, ValueError):
            return day.isoformat(), "zone not known"
        at = datetime(day.year, day.month, day.day, hh, mm, ss, tzinfo=timezone(sign * timedelta(hours=int(digits[:2]), minutes=int(digits[2:]))))
        return at.astimezone(there).date().isoformat(), "zone"
    m = re.fullmatch(r"(\d{1,2})/(\d{1,2})/(\d{2})", v)
    if m:
        return f"{m[1]}/{m[2]}/20{m[3]}", "short year"
    m = re.fullmatch(r"([A-Za-z]{3,9})\.? (\d{1,2}),? (\d{4})", v)
    d, mon, y = (m[2], m[1], m[3]) if m else (None, None, None)
    if not m:
        m = re.fullmatch(r"(\d{1,2})[ -]([A-Za-z]{3,9})\.?[ -](\d{4})", v)
        d, mon, y = (m[1], m[2], m[3]) if m else (None, None, None)
    if m and mon.lower() in MONTHS:
        try:
            return date(int(y), MONTHS[mon.lower()], int(d)).isoformat(), "word"
        except ValueError:
            return v, ""
    return v, ""


def looks_like_a_name(v: str) -> bool:
    """Two or more words of letters that are no label, as in "Ashford, Avery 017"."""
    return len([w for w in re.findall(r"[^\W\d_]{2,}", v) if w.lower() not in LABELS]) >= 2


def _old_day(digits: str, old_year: int) -> bool:
    for y, m, d in ((digits[:4], digits[4:6], digits[6:]), (digits[4:], digits[:2], digits[2:4]), (digits[4:], digits[2:4], digits[:2])):
        try:
            if 1900 <= int(y) <= old_year and date(int(y), int(m), int(d)):
                return True
        except ValueError:
            pass
    return False


def day_inside(v: str, old_year: int) -> str:
    """"alone": eight digits that stand alone are a day long ago. "inside": such a day stands inside a longer number."""
    for run in re.findall(r"\d{8,}", v):
        if len(run) == 8 and _old_day(run, old_year):
            return "alone"
    for run in re.findall(r"\d{9,}", v):
        if any(_old_day(run[i:i + 8], old_year) for i in range(len(run) - 7)):
            return "inside"
    return ""


def plain_writing(v: str) -> str:
    return re.sub(r" {2,}", " ", ODD_DASH.sub("-", ODD_SPACE.sub(" ", v))).strip()


def year_of(day: str) -> int:
    return int(day[:4]) if day[4:5] == "-" else int(day[-4:])


KINDS = [(b"%PDF", "a PDF"), (b"\xd0\xcf\x11\xe0", "an Excel workbook in the old format"), (b"\x1f\x8b", "a compressed file"), (b"Rar!", "a compressed file"), (b"7z\xbc\xaf", "a compressed file")]


@dataclass
class Issue:
    level: str
    reason: str
    side: str
    file: str = ""
    column: str = ""
    rows: list[int] = field(default_factory=list)
    text: str = ""          # safe for a mail
    ask: str = ""           # what to ask the client for, or what to do
    local: str = ""         # may hold values; stays on the PC
    qid: str = ""           # a question's name, for the answer command
    answer: str = ""        # the answer, when a question was answered
    answered_by: str = ""


@dataclass
class Intake:
    issues: list[Issue] = field(default_factory=list)
    rows: dict[str, list[dict]] | None = None     # the seven files in our layout, when they can be used
    cover: dict = field(default_factory=dict)
    files: dict[str, str] = field(default_factory=dict)   # each file's own answer, for the one-page answer
    counts: dict[str, int] = field(default_factory=dict)

    def of(self, level: str) -> list[Issue]:
        return [i for i in self.issues if i.level == level]

    @property
    def notes(self) -> list[Issue]:
        return self.of(NOTE_LEVEL)

    @property
    def answer(self) -> str:
        if self.of(STOP_LEVEL):
            return NOT_USABLE
        if self.of(QUESTION_LEVEL):
            return QUESTION
        return NOTES if self.issues else DONE

    @property
    def top(self) -> list[Issue]:
        """The reasons behind the answer."""
        for level in (STOP_LEVEL, QUESTION_LEVEL, NOTE_LEVEL):
            if self.of(level):
                return self.of(level)
        return []

    @property
    def side(self) -> str:
        sides = list(dict.fromkeys(i.side for i in self.top))
        return sides[0] if len(sides) == 1 else (UNKNOWN if sides else "")


class About:
    """What we know about one client: their word list and the answers to our questions.

    words.csv    kind, theirs, ours, who, when      kind is "column:claims" or "status:exams"
    answers.csv  period, question, answer, who, when
    """

    def __init__(self, folder: Path | None = None):
        self.folder = Path(folder) if folder else None
        self.words: dict[tuple[str, str], dict] = {}
        self.answers: dict[tuple[str, str], dict] = {}
        if self.folder:
            for r in self._read("words.csv"):
                self.words[(r["kind"], r["theirs"].strip().lower())] = r
            for r in self._read("answers.csv"):
                self.answers[(r["period"], r["question"])] = r

    def _read(self, name: str) -> list[dict]:
        p = self.folder / name
        if not p.exists():
            return []
        with p.open(newline="", encoding="utf-8") as f:
            return list(csv.DictReader(f))

    def word(self, kind: str, theirs: str) -> dict | None:
        return self.words.get((kind, theirs.strip().lower()))

    def answer(self, period: str, qid: str) -> dict | None:
        return self.answers.get((period, qid))

    def _append(self, name: str, columns: list[str], row: dict) -> None:
        self.folder.mkdir(parents=True, exist_ok=True)
        p = self.folder / name
        new = not p.exists()
        with p.open("a", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=columns, lineterminator="\n")
            if new:
                w.writeheader()
            w.writerow(row)

    def add_word(self, kind: str, theirs: str, ours: str, who: str, when: str) -> None:
        row = {"kind": kind, "theirs": theirs, "ours": ours, "who": who, "when": when}
        self._append("words.csv", list(row), row)
        self.words[(kind, theirs.strip().lower())] = row

    def add_answer(self, period: str, question: str, answer: str, who: str, when: str) -> None:
        row = {"period": period, "question": question, "answer": answer, "who": who, "when": when}
        self._append("answers.csv", list(row), row)
        self.answers[(period, question)] = row


# ---------------------------------------------------------------- small helpers

CLIENT_ROWS = ("client", "client_number", "client_id", "client_no")


def client_key(text: str) -> str:
    """A client's number as we compare it: 007, 7 and "Client 007" are one client."""
    digits = re.sub(r"\D", "", text).lstrip("0")
    return digits or text.strip().lower()


def norm(name: str) -> str:
    return re.sub(r"[\s\-]+", "_", name.replace("\ufeff", "").strip().lower())


def rows_text(rows: list[int]) -> str:
    rows = sorted(rows)
    shown = ", ".join(str(r) for r in rows[:SHOW_ROWS])
    more = len(rows) - SHOW_ROWS
    return f"row{'s' if len(rows) != 1 else ''} {shown}" + (f" and {more:,} more" if more > 0 else "")


def n_rows(n: int) -> str:
    return f"{n:,} row{'s' if n != 1 else ''}"


def kind_of(raw: bytes) -> str | None:
    """What a file is, when it is not text."""
    if raw[:4] == b"PK\x03\x04":
        try:
            names = zipfile.ZipFile(io.BytesIO(raw)).namelist()
        except zipfile.BadZipFile:
            names = []
        return "an Excel workbook" if any(n.startswith("xl/") or n == "[Content_Types].xml" for n in names) else "a zip file"
    for magic, what in KINDS:
        if raw.startswith(magic):
            return "an Excel workbook" if "Excel" in what else what
    if b"\x00" in raw[:4096] and not raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        return "not a text file"
    return None


def parse_day(v: str) -> tuple[date | None, str]:
    """(the day, how it was written). The day is None when the value is no date."""
    m = re.fullmatch(r"(\d{4})-(\d{1,2})-(\d{1,2})", v)
    if m:
        try:
            return date(int(m[1]), int(m[2]), int(m[3])), "iso"
        except ValueError:
            return None, "iso"
    if re.fullmatch(r"\d{1,2}/\d{1,2}/\d{4}", v):
        return None, "slash"
    if re.fullmatch(r"[2-6]\d{4}", v):
        return date(1899, 12, 30) + timedelta(days=int(v)), "day number"
    return None, "unknown"


def slash_day(v: str, month_first: bool) -> date | None:
    a, b, y = (int(x) for x in v.split("/"))
    try:
        return date(y, a, b) if month_first else date(y, b, a)
    except ValueError:
        return None


def parse_money(v: str) -> tuple[float | None, bool]:
    """(the amount, was it written our way). The amount is None when the value is no amount."""
    plain = re.fullmatch(r"-?\d+(\.\d+)?", v) is not None
    t = v.replace("$", "").replace(",", "").replace(" ", "")
    if re.fullmatch(r"\(.*\)", t):
        t = "-" + t[1:-1]
    try:
        return float(t), plain
    except ValueError:
        return None, plain


class _Check:
    def __init__(self, folder: Path, about: About, settings: Settings, today: date | None, prices=None):
        self.folder, self.about, self.settings, self.today, self.prices = Path(folder), about, settings, today, prices
        self.out = Intake()
        self.clean: dict[str, list[dict]] = {}
        self.lines: dict[str, list[int]] = {}      # the line in the file of each kept row
        self.raw_count: dict[str, int] = {}        # rows before a repeated row was dropped
        self.stopped: set[str] = set()             # files that can't be read further
        self.letters: dict[str, int] = {}          # cells with a letter our PDF summary can't draw
        self.client = ""                           # the client this run was started for, when the caller says so
        self.period = ""
        self.price_group = None                    # (home, day) -> the price area and the run of days with one price, when the caller knows them
        self.rules: list = []                      # the client's own rules (review/client_rules.py)
        self.codes: dict = {}                      # the client's own exam names (review/client_codes.py)
        self.names: dict[str, dict[str, list[int]]] = {}     # an exam name that is not in their list -> file -> lines

    # ---- reasons
    def add(self, level: str, reason: str, name: str, text: str, *, side: str = FILE, column: str = "", rows=(), ask: str = "", local: str = "", qid: str = "") -> Issue:
        issue = Issue(level, reason, side, f"{name}.csv" if name else "", column, sorted(rows), text, ask, local, qid)
        if level == STOP_LEVEL and name:
            self.stopped.add(name)
        if level == QUESTION_LEVEL:
            issue.qid = qid or ":".join(x for x in (reason, issue.file, column) if x)
            got = self.about.answer(self.period, issue.qid)
            if got:
                issue.level, issue.answer, issue.answered_by = NOTE_LEVEL, got["answer"], f"{got['who']}, {got['when']}"
        self.out.issues.append(issue)
        return issue

    def note(self, reason, name, text, **kw):
        return self.add(NOTE_LEVEL, reason, name, text, **kw)

    def ask(self, reason, name, text, **kw):
        return self.add(QUESTION_LEVEL, reason, name, text, **kw)

    def stop(self, reason, name, text, **kw):
        return self.add(STOP_LEVEL, reason, name, text, **kw)

    # ---- the cover sheet
    def cover(self) -> None:
        path = self.folder / f"{COVER}.csv"
        cover: dict = {}
        if not path.exists():
            self.ask("COVER-SHEET-MISSING", COVER, f"{COVER}.csv is missing. Without it we can't tell whether a file was cut off.",
                     ask=f"Ask the client to fill in {COVER}.csv: the period, the day the bills run to, the number of rows in each file and the total of the allowed amounts.")
            self.out.cover = cover
            return
        extra: list[tuple[int, str]] = []        # rows and cells that are not ours: (the line, the text)
        named: list[str] = []                    # a client that the cover sheet names. The row is not asked for; some sheets have it
        try:
            text = path.read_bytes().decode("utf-8-sig")
            reader = csv.reader(io.StringIO(text))
            for r in reader:
                if len(r) >= 2 and norm(r[0]) in COVER_KEYS:
                    cover[norm(r[0])] = r[1].strip()
                    if any(c.strip() for c in r[2:]):
                        extra.append((reader.line_num, " ".join(r[2:])))
                elif len(r) >= 2 and norm(r[0]) in CLIENT_ROWS and r[1].strip():
                    named.append(r[1])
                elif any(c.strip() for c in r) and [norm(c) for c in r[:2]] != ["what", "value"]:
                    extra.append((reader.line_num, " ".join(r)))
        except UnicodeDecodeError:
            pass
        if self.client and any(client_key(n) != client_key(self.client) for n in named):
            self.stop("COVER-OTHER-CLIENT", COVER, f"{COVER}.csv names another client than the one this run was started for. "
                      "Either the files are in the wrong folder, or the run was started with the wrong client number. No file was reviewed.",
                      side=UNKNOWN, column="client",
                      ask="Find out whose files these are. Then put them into that client's folder, or start the run with that client's number.")
        # Nobody expects patient details on the cover sheet. So we look.
        old_year = (self.today.year if self.today else 2010 + YEARS_BACK) - YEARS_BACK
        hit = [ln for ln, t in extra if (BORN.search(t) and ANY_DAY.search(t)) or any(year_of(d) <= old_year for d in ANY_DAY.findall(t)) or PHONE.search(t) or EMAIL.search(t)
               or any(shape.search(t) for shape, _ in SHAPES)]
        if hit:
            self.details(COVER, f"{COVER}.csv: {n_rows(len(hit))} that {'is' if len(hit) == 1 else 'are'} not ours {'holds' if len(hit) == 1 else 'hold'} what looks like a patient detail: "
                         f"a date of birth, a phone number, an email address or a patient's number.", "value", hit)
        bad = [k for k in COVER_KEYS if not cover.get(k)]
        for k in ("period_start", "period_end", "bills_through"):
            if cover.get(k):
                day, how = parse_day(cover[k])
                if day is None or how != "iso":
                    bad.append(k)
                else:
                    cover[k] = day
        for k in COVER_KEYS[3:]:
            if cover.get(k) and k not in bad:
                amount, _ = parse_money(str(cover[k]))
                if amount is None:
                    bad.append(k)
                else:
                    cover[k] = amount if k == "total_allowed_amount" else int(amount)
        bad = list(dict.fromkeys(bad))
        for k in bad:
            cover.pop(k, None)
        if isinstance(cover.get("period_start"), date):
            self.period = cover["period_start"].isoformat()
        if bad:
            self.ask("COVER-SHEET-INCOMPLETE", COVER, f"{COVER}.csv has no usable value for: {', '.join(bad)}.", ask=f"Ask the client to fill in these lines of {COVER}.csv: {', '.join(bad)}.")
        self.out.cover = cover

    # ---- one file: from bytes to rows of text
    def read(self, name: str) -> None:
        path = self.folder / f"{name}.csv"
        f = f"{name}.csv"
        if not path.exists():
            self.stop("FILE-MISSING", name, f"{f} is missing.", ask=f"Ask the client for {f}.")
            return
        raw = path.read_bytes()
        if not raw.strip():
            self.stop("FILE-EMPTY", name, f"{f} is empty. It has 0 bytes of data.", ask=f"Ask the client to export {f} again.")
            return
        kind = kind_of(raw)
        if kind:
            self.stop("FILE-NOT-CSV", name, f"{f} is {kind}, with .csv in its name. We need plain text with commas.", ask=f"Ask the client to save {f} as CSV (comma separated values).")
            return
        notes: list[tuple[str, str]] = []
        if raw.startswith(b"\xef\xbb\xbf"):
            raw = raw[3:]
            notes.append(("NOTE-HIDDEN-MARK", f"{f} starts with the hidden mark that Excel writes. We read past it."))
        try:
            text = raw.decode("utf-16") if raw.startswith((b"\xff\xfe", b"\xfe\xff")) else raw.decode("utf-8")
        except UnicodeDecodeError:
            text = raw.decode("cp1252", errors="replace")
            notes.append(("NOTE-OLD-TEXT-FORMAT", f"{f} is in the older Windows text format. We read it that way."))
        all_lines = text.splitlines()
        head = self.headings(name, all_lines)
        if head is None:
            return
        at, sep, cells = head
        if at:
            notes.append(("NOTE-TITLE-LINES", f"{f} has {at} title line{'s' if at != 1 else ''} above the headings. We skipped {'them' if at != 1 else 'it'}."))
        if sep != ",":
            notes.append(("NOTE-SEPARATOR", f"{f} has {'tabs' if sep == chr(9) else 'semicolons' if sep == ';' else 'bars'} between the fields, not commas. We read it that way."))
        layout = LAYOUT[name]
        may = OPTIONAL.get(name, [])        # columns that a file may have and need not
        names, renamed = [], []
        for c in cells:
            n = norm(c)
            if n not in layout and n not in may:
                w = self.about.word(f"column:{name}", c)
                if w and (w["ours"] in layout or w["ours"] in may):
                    renamed.append((c.strip(), w))
                    n = w["ours"]
            names.append(n)
        extra = [(i, cells[i].strip()) for i, n in enumerate(names) if n not in layout and n not in may]
        ours = layout + [c for c in may if c in names]
        missing = [c for c in layout if c not in names]
        details = [c for _, c in extra if DETAIL_NAME.search(norm(c))]
        if details:
            self.details(name, f"{f} has {'a column' if len(details) == 1 else 'columns'} for patient details that we asked to leave out: {', '.join(details)}.", details[0])
            return
        if missing:
            unknown = [c for _, c in extra]
            self.ask("COLUMN-UNKNOWN", name, f"{f} has no column {', '.join(missing)}." + (f" It has {'a column' if len(unknown) == 1 else 'columns'} we don't know: {', '.join(unknown)}." if unknown else ""),
                     column=(unknown or missing)[0], ask=f"Ask the client which column of {f} is {', '.join(missing)}." + (f" Is it {unknown[0]}?" if len(unknown) == 1 and len(missing) == 1 else ""),
                     qid=f"COLUMN-UNKNOWN:{f}:{(unknown or missing)[0]}")
            self.stopped.add(name)
            return
        for c, w in renamed:
            notes.append(("NOTE-WORD-LIST", f"{f}: the column {c} was read as {w['ours']}, from the client's word list ({w['who']}, {w['when']})."))
            self.out.issues.append(Issue(NOTE_LEVEL, "NOTE-WORD-LIST", FILE, f, c, [], notes.pop()[1]))
        for reason, t in notes:
            self.note(reason, name, t)
        if [n for n in names if n in layout] != layout:
            self.note("NOTE-COLUMN-ORDER", name, f"{f} has its columns in another order. We read them by name.")
        for _, c in extra:
            self.note("NOTE-EXTRA-COLUMN", name, f"{f} has an extra column, {c}. We left it out.", column=c)
        # ---- the rows
        reader = csv.reader(io.StringIO("\n".join(all_lines[at + 1:])), delimiter=sep)
        width, heading = len(cells), [norm(c) for c in cells]
        kept, lines, wrong, totals, repeats = [], [], [], [], []
        rewritten = controls = emptied = letters = 0
        long: dict[int, list[int]] = {}         # the column -> the lines with a cell that is too long
        for row in reader:
            line = reader.line_num + at + 1 - (0 if not row else row_span(row))
            for i, c in enumerate(row):
                if len(c) > CELL_LIMIT:
                    long.setdefault(i, []).append(line)
                    row[i] = ""
            taken = [CONTROL.sub("", c) for c in row]
            controls += sum(1 for a, b in zip(row, taken) if a != b)
            row = [c.strip() for c in taken]
            plain = [plain_writing(c) for c in row]
            rewritten += sum(1 for a, b in zip(row, plain) if a != b)
            row = plain
            if any(c.lower() in EMPTY_WORDS for c in row) and [norm(c) for c in row] != heading:
                emptied += sum(1 for c in row if c.lower() in EMPTY_WORDS)
                row = ["" if c.lower() in EMPTY_WORDS else c for c in row]
            letters += sum(1 for i, c in enumerate(row) if not c.isascii() and not (i < len(names) and names[i] == "reason"))     # the reason for an exam never stands in the summary
            if not any(row):
                continue
            while len(row) > width and row[-1] == "":
                row.pop()
            if [norm(c) for c in row] == heading:
                repeats.append(line)
            elif re.fullmatch(r"(grand_)?(sub_?)?totals?:?|sum:?", norm(next(c for c in row if c))):
                totals.append(line)
            elif len(row) != width:
                wrong.append(line)
            else:
                kept.append(row)
                lines.append(line)
        if wrong:
            self.stop("ROW-WRONG-LENGTH", name, f"{f}: {rows_text(wrong)} {'has' if len(wrong) == 1 else 'have'} too many or too few fields. The headings have {width}.",
                      rows=wrong, ask=f"Ask the client to export {f} again. A comma inside a text needs quotes around the text.")
            return
        if totals:
            self.note("NOTE-TOTAL-ROW", name, f"{f} has a total row at {rows_text(totals)}. We left it out.", rows=totals)
        if repeats:
            self.note("NOTE-HEADINGS-REPEATED", name, f"{f} repeats its headings at {rows_text(repeats)}. We left {'them' if len(repeats) != 1 else 'it'} out.", rows=repeats)
        for i, at_lines in sorted(long.items()):
            c = cells[i].strip() if i < len(cells) else ""
            self.ask("CELL-TOO-LONG", name, f"{f}{', column ' + c if c else ''}: {rows_text(at_lines)} {'holds' if len(at_lines) == 1 else 'hold'} a cell with more than {CELL_LIMIT:,} letters. We did not read that cell.",
                     column=c, rows=at_lines, ask=f"Ask the client what stands in that cell of {f}, and to export the file again without it.")
        if controls:
            self.note("NOTE-CONTROL-CHARACTER", name, f"{f}: {controls:,} cell{'s hold' if controls != 1 else ' holds'} a control character, a sign that can't be seen or printed. We took {'them' if controls != 1 else 'it'} out.")
        if emptied:
            self.note("NOTE-EMPTY-WORDS", name, f"{f}: {emptied:,} cell{'s say' if emptied != 1 else ' says'} NULL, N/A, a dash or a date of zeros. We read {'them' if emptied != 1 else 'it'} as empty.")
        if letters:
            self.letters[name] = letters
        if rewritten:
            self.note("NOTE-WRITING", name, f"{f}: {rewritten:,} value{'s have' if rewritten != 1 else ' has'} a hard space, a double space or a long dash. We read {'them' if rewritten != 1 else 'it'} as a normal space and a normal dash.")
        # ---- patient details inside a text, or inside a column that is not ours
        ref = self.today or self.out.cover.get("period_end")
        old_year = (ref.year if ref else 2010 + YEARS_BACK) - YEARS_BACK
        for i, c in enumerate(cells):
            if names[i] in ours and names[i] not in TEXT_COLUMNS.get(name, []):
                continue
            for what, test in (("a date of birth", lambda v: bool(BORN.search(v) and ANY_DAY.search(v))),
                               (f"a date more than {YEARS_BACK} years back", lambda v: any(year_of(d) <= old_year for d in ANY_DAY.findall(v))),
                               ("a phone number", lambda v: bool(PHONE.search(v))), ("an email address", lambda v: bool(EMAIL.search(v)))):
                hit = [ln for row, ln in zip(kept, lines) if row[i] and test(row[i])]
                if hit:
                    self.details(name, f"{f}: the column {c.strip()} holds {n_rows(len(hit))} with {what}.", c.strip(), hit)
                    return
        # ---- cells in the shape of a patient's number
        for i, c in enumerate(cells):
            for shape, what in SHAPES:
                hit = [ln for row, ln in zip(kept, lines) if shape.search(row[i])]
                if hit:
                    self.details(name, f"{f}: the column {c.strip()} holds {n_rows(len(hit))} in the shape of {what}.", c.strip(), hit)
                    return
        # ---- a name or a birth date where the patient's number should stand
        for i, c in enumerate(cells):
            if names[i] != "patient_number":
                continue
            named = [ln for row, ln in zip(kept, lines) if looks_like_a_name(row[i])]
            if named:
                self.details(name, f"{f}: the column {c.strip()} holds {n_rows(len(named))} that look like a name.", c.strip(), named)
                return
            found = [(ln, day_inside(row[i], old_year)) for row, ln in zip(kept, lines)]
            dated = [ln for ln, how in found if how == "alone"]
            if len([1 for _, how in found if how]) >= max(5, len(kept) / 2):
                dated = [ln for ln, how in found if how]
            if dated:
                self.details(name, f"{f}: the column {c.strip()} holds {n_rows(len(dated))} with a date more than {YEARS_BACK} years back inside the number. That looks like a date of birth.", c.strip(), dated)
                return
        dicts = [{n: row[i] for i, n in enumerate(names) if n in ours} for row in kept]
        self.raw_count[name] = len(dicts)
        seen, out, out_lines, twice = set(), [], [], []
        for d, ln in zip(dicts, lines):
            key = tuple(d[c] for c in ours)
            if key in seen:
                twice.append(ln)
                continue
            seen.add(key)
            out.append(d)
            out_lines.append(ln)
        if twice:
            self.note("NOTE-ROW-TWICE", name, f"{f} holds {n_rows(len(twice))} a second time, the same in every column. We used each row once.", rows=twice)
        self.clean[name], self.lines[name] = out, out_lines

    def details(self, name: str, text: str, column: str, rows=()) -> None:
        f = f"{name}.csv"
        self.stop("PATIENT-DETAILS", name, text + " We read no further and copied the file nowhere.", column=column, rows=rows,
                  ask=f"Delete {f} from this PC. Then ask the client for a new {f} without patient details.")

    def headings(self, name: str, all_lines: list[str]) -> tuple[int, str, list[str]] | None:
        """Where the headings are: (the line, the separator, the cells). None when the file can't be read; the reason is added."""
        f = f"{name}.csv"

        def score(cells: list[str], layout_name: str) -> int:
            layout = LAYOUT[layout_name]
            got = set()
            for c in cells:
                n = norm(c)
                if n not in layout:
                    w = self.about.word(f"column:{layout_name}", c)
                    n = w["ours"] if w else n
                got.add(n)
            return len(got & set(layout))

        best, other = (0, 0, ",", []), (0, "")
        for at, line in enumerate(all_lines[:TITLE_LINES + 1]):
            for sep in (",", ";", "\t", "|"):
                try:
                    cells = next(csv.reader([line], delimiter=sep), [])
                except csv.Error:
                    continue
                s = score(cells, name)
                if s > best[0]:
                    best = (s, at, sep, cells)
                for o in LAYOUT:
                    if o != name and score(cells, o) == len(LAYOUT[o]) and len(LAYOUT[o]) > other[0]:
                        other = (len(LAYOUT[o]), o)
        full = len(LAYOUT[name])
        if best[0] < full and other[0]:
            self.stop("FILE-SWAPPED", name, f"{f} has the headings of another file. This looks like the {other[1].replace('_', ' ')} file.", ask=f"Ask the client to check which file is which, and to send {f} again.")
            return None
        if best[0] < max(2, (full + 1) // 2):
            self.stop("FILE-NO-HEADINGS", name, f"{f}: we did not find the headings in the first {TITLE_LINES + 1} lines.", ask=f"Ask the client to export {f} with its headings in the first line.")
            return None
        return best[1], best[2], best[3]

    # ---- one file: the values
    def values(self, name: str) -> None:
        f, rows, lines = f"{name}.csv", self.clean[name], self.lines[name]
        # dates
        for col in DATE_COLUMNS[name]:
            tags, no_zone = set(), []
            for r, ln in zip(rows, lines):
                if r[col]:
                    r[col], tag = loosen_day(r[col], self.settings.time_zone)
                    if tag == "zone not known":
                        no_zone.append(ln)
                    elif tag:
                        tags.add(tag)
            if no_zone:
                self.ask("DATE-FORMAT-UNSURE", name, f"{f}, column {col}: {n_rows(len(no_zone))} hold a time with a time zone, and the client's settings name no time zone. "
                         f"The day of an exam is the day in the client's time zone, so we do not guess it.", column=col, side=UNKNOWN,
                         ask="Write the client's time zone into settings.csv in the client's folder, as a line such as \"time_zone,America/New_York\". Then run it again.")
                self.stopped.add(f"{name}:period")
            parsed = [parse_day(r[col]) if r[col] else (None, "empty") for r in rows]
            hows = {h for _, h in parsed} - {"empty"}
            bad = [ln for (d, h), ln in zip(parsed, lines) if h == "unknown" or (h == "iso" and d is None)]
            month_first = True
            if "slash" in hows:
                slashes = [r[col] for r, (_, h) in zip(rows, parsed) if h == "slash"]
                ok = {mf: all(slash_day(v, mf) for v in slashes) for mf in (True, False)}
                start, end = self.out.cover.get("period_start"), self.out.cover.get("period_end")
                fits = {mf: ok[mf] and start and end and PERIOD_COLUMNS.get(name) == col and all(start <= slash_day(v, mf) <= end for v in slashes) for mf in (True, False)}
                month_first = True if fits[True] or (ok[True] and not fits[False]) else False
                bad += [ln for r, (_, h), ln in zip(rows, parsed, lines) if h == "slash" and slash_day(r[col], month_first) is None]
            if bad:
                self.stop("DATE-IMPOSSIBLE", name, f"{f}, column {col}: {rows_text(bad)} {'holds a date' if len(bad) == 1 else 'hold dates'} that can't be read or {'does' if len(bad) == 1 else 'do'} not exist.",
                          column=col, rows=bad, ask=f"Ask the client to correct the date in {rows_text(bad)} of {f}, or to export it again.")
                continue
            days = []
            for r, (d, h) in zip(rows, parsed):
                d = slash_day(r[col], month_first) if h == "slash" else d
                days.append(d)
                r[col] = d.isoformat() if d else ""
            changed = hows - {"iso"}
            if changed or tags:
                how = " and ".join(sorted({"slash": "with slashes" + ("" if month_first else ", the day first"), "day number": "as Excel day numbers"}[h] for h in changed) + sorted(DATE_TAGS[t] for t in tags))
                if "zone" in tags:
                    how += f". The day is the day in the client's time zone, {self.settings.time_zone}"
                unsure = False
                if PERIOD_COLUMNS.get(name) == col and self.out.cover.get("period_start") and self.out.cover.get("period_end"):
                    start, end = self.out.cover["period_start"], self.out.cover["period_end"]
                    unsure = any(d and not start <= d <= end for d in days)
                if unsure:
                    self.ask("DATE-FORMAT-UNSURE", name, f"{f}, column {col}: the dates are written {how}. Read that way, not all of them fall in the period on the cover sheet.", column=col,
                             ask=f"Ask the client how the dates in column {col} of {f} are written, or to export them as 2026-10-14.")
                    self.stopped.add(f"{name}:period")
                else:
                    self.note("NOTE-DATE-FORMAT", name, f"{f}, column {col}: the dates are written {how}. We read them as dates.", column=col)
        # whole numbers
        for col in INT_COLUMNS.get(name, []):
            bad, zero = [], []
            for r, ln in zip(rows, lines):
                v = r[col]
                if not v:
                    continue
                try:
                    n = float(v)
                    if n != int(n):
                        raise ValueError
                except ValueError:
                    bad.append(ln)
                    continue
                if col == "units" and n < 1:
                    zero.append(ln)
                r[col] = str(int(n))
            if bad:
                self.stop("NUMBER-UNREADABLE", name, f"{f}, column {col}: {rows_text(bad)} {'holds' if len(bad) == 1 else 'hold'} no whole number.", column=col, rows=bad, ask=f"Ask the client to correct column {col} in {rows_text(bad)} of {f}.")
            if zero:
                self.stop("UNITS-ZERO", name, f"{f}, column units: {rows_text(zero)} {'has' if len(zero) == 1 else 'have'} 0 units or fewer. A bill line has at least 1.", column=col, rows=zero,
                          ask=f"Ask the client what {rows_text(zero)} of {f} should say for the units.")
        # the optional columns
        if name == "claims" and rows and "charged_amount" in rows[0]:
            bad = []
            for r, ln in zip(rows, lines):
                if r["charged_amount"]:
                    amount, _ = parse_money(r["charged_amount"])
                    if amount is None:
                        bad.append(ln)
                    else:
                        r["charged_amount"] = repr(round(amount, 2))
            if bad:
                self.stop("AMOUNT-UNREADABLE", name, f"{f}, column charged_amount: {rows_text(bad)} {'holds' if len(bad) == 1 else 'hold'} no amount.", column="charged_amount", rows=bad,
                          ask=f"Ask the client to correct the amount in {rows_text(bad)} of {f}, or to send the file without the column charged_amount.")
        if name == "reports" and rows and "side" in rows[0]:
            self.words(name, "side", None)
        # amounts
        if name == "claims":
            bad, minus, odd = [], [], False
            for r, ln in zip(rows, lines):
                v = r["allowed_amount"]
                if not v:
                    continue
                amount, plain = parse_money(v)
                if amount is None:
                    bad.append(ln)
                    continue
                odd = odd or not plain
                if amount < 0:
                    minus.append(ln)
                r["allowed_amount"] = repr(round(amount, 2))
            if bad:
                self.stop("AMOUNT-UNREADABLE", name, f"{f}, column allowed_amount: {rows_text(bad)} {'holds' if len(bad) == 1 else 'hold'} no amount.", column="allowed_amount", rows=bad,
                          ask=f"Ask the client to correct the amount in {rows_text(bad)} of {f}.")
            if odd:
                self.note("NOTE-MONEY-FORMAT", name, f"{f}, column allowed_amount: the amounts have dollar signs or commas. We read them as amounts.", column="allowed_amount")
            self.minus = minus       # asked about below, after the codes are read: a take-back with its paid line is no question
        # codes and modifiers
        for col in CODE_COLUMNS.get(name, []):
            self.exam_names(name, col)
            n = 0
            for r in rows:
                v = re.sub(r"^(\d{5})\.0+$", r"\1", r[col]).upper()
                n += v != r[col]
                r[col] = v
            if n:
                self.note("NOTE-CODE-FORMAT", name, f"{f}, column {col}: {n_rows(n)} had a code written like 71045.0 or in small letters. We read the code.", column=col)
        if name == "claims":
            n = 0
            for r in rows:
                v = " ".join(x for x in re.split(r"[,;/\s]+", r["modifiers"].upper()) if x)
                n += v != " ".join(r["modifiers"].split())
                r["modifiers"] = v
            if n:
                self.note("NOTE-MODIFIER-FORMAT", name, f"{f}, column modifiers: {n_rows(n)} had modifiers with commas or in small letters. We read each modifier.", column="modifiers")
        # equipment: a list of our words with "; " between them
        if name == "trips":
            n, unknown = 0, {}
            for r, ln in zip(rows, lines):
                parts = [p.strip() for p in re.split(r"[;,/+&]", r["equipment"]) if p.strip()]
                for p in parts:
                    if p.lower() not in EQUIPMENT:
                        unknown.setdefault(p, []).append(ln)
                v = "; ".join(EQUIPMENT.get(p.lower(), p) for p in parts)
                n += v != r["equipment"]
                r["equipment"] = v
            for v, where in unknown.items():
                self.ask("WORD-UNKNOWN", name, f"{f}, column equipment: {n_rows(len(where))} hold a word we don't know. The word is in the run's folder.", side=CLIENT, column="equipment", rows=where,
                         ask=f"Ask the client what the word means. Our words for this column are: {', '.join(EQUIPMENT.values())}.", local=f"the word: {v}", qid=f"WORD-UNKNOWN:{f}:equipment:{v}")
            if n and not unknown:
                self.note("NOTE-CAPITALS", name, f"{f}, column equipment: {n_rows(n)} had our words in other capitals or with other marks between them. We read the words.", column="equipment")
        # words
        if name in SIDE_COLUMNS:
            self.words(name, SIDE_COLUMNS[name], None)
        for (file, col), ours in WORDS.items():
            if file == name:
                self.words(name, col, ours)
        if name == "claims" and "allowed_amount" not in self.stopped_columns(name):
            minus = self.take_backs(rows, lines, getattr(self, "minus", []))
            if minus:
                self.ask("AMOUNT-NEGATIVE", name, f"{f}, column allowed_amount: {rows_text(minus)} {'has' if len(minus) == 1 else 'have'} a negative amount, and no paid line that it takes back.", column="allowed_amount", rows=minus,
                         ask=f"Ask the client what the negative amount in {rows_text(minus)} of {f} means: a payment taken back, or a mistake?")
        # a number that comes twice with other content
        seen: dict[tuple, int] = {}
        payer_of: dict[tuple, str] = {}
        twice = []
        for r, ln in zip(rows, lines):
            key = tuple(r[k] for k in KEYS[name])
            if key in seen and all(key):
                # Medicare and Medicaid for one patient from the same day are two true rows: Medicare counts first (see payers()).
                if not (name == "coverage" and {payer_of[key], r["payer"]} == set(MEDICARE_FIRST)):
                    twice.append(ln)
            seen.setdefault(key, ln)
            payer_of.setdefault(key, r.get("payer", ""))
        if twice:
            col = KEYS[name][0]
            q = self.ask("NUMBER-TWICE", name, f"{f}: {rows_text(twice)} {'has' if len(twice) == 1 else 'have'} a {col.replace('_', ' ')} that an earlier row has too, with other content.", column=col, rows=twice,
                         ask=f"Ask the client which row is right. Answer use-first or use-last.")
            if q.answer in ("use-first", "use-last"):
                best: dict[tuple, dict] = {}
                for r in rows:
                    key = tuple(r[k] for k in KEYS[name])
                    if q.answer == "use-last" or key not in best:
                        best[key] = r
                keep = {id(r) for r in best.values()}
                self.lines[name] = [ln for r, ln in zip(rows, lines) if id(r) in keep]
                self.clean[name] = [r for r in rows if id(r) in keep]

    def exam_names(self, name: str, col: str) -> None:
        """An exam name or a local code where we expect a billing code. It is read from the client's list of codes
        (codes.csv), letter for letter. A name that is not in the list is a question. It is never guessed."""
        from . import client_codes
        f, rows, lines = f"{name}.csv", self.clean[name], self.lines[name]
        side_col = SIDE_COLUMNS.get(name)
        read, used, filled, differ = 0, set(), 0, []
        for r, ln in zip(rows, lines):
            v = r[col]
            if not v.strip() or client_codes.is_code(v):
                continue
            e = self.codes.get(client_codes.key(v))
            if e is None:
                self.names.setdefault(v.strip(), {}).setdefault(f, []).append(ln)
                continue
            r[col], read = e.code, read + 1
            used.add(e.line)
            if e.side and side_col:
                has = SIDES.get(r[side_col].strip().lower(), r[side_col].strip())
                if not has:
                    r[side_col], filled = e.side, filled + 1
                elif has != e.side:
                    differ.append(ln)
        if read:
            self.note("NOTE-CODE-LIST", name, f"{f}, column {col}: {n_rows(read)} held one of the client's exam names. We read the code from their list of codes ({len(used):,} name{'s' if len(used) != 1 else ''})."
                      + (f" In {n_rows(filled)} the side came from the name, because the column side was empty." if filled else ""), column=col)
        if differ:
            self.ask("CODE-NAME-SIDE-DIFFERS", name, f"{f}: {len(differ):,} row{'s hold' if len(differ) != 1 else ' holds'} an exam name whose side in the client's list of codes is not the side in the column side.",
                     side=CLIENT, column=col, rows=differ, ask="Ask the client which is right: the side in the name or the side in the column. With the answer go-on we take the column.")

    def unknown_names(self) -> None:
        for v, where in self.names.items():
            total = sum(len(x) for x in where.values())
            first = next(iter(where))
            parts = ", ".join(f"{len(x):,} in {f}" for f, x in where.items())
            self.out.issues.append(Issue(QUESTION_LEVEL, "CODE-NAME-UNKNOWN", CLIENT, first, CODE_COLUMNS[first.removesuffix(".csv")][0], sorted(where[first]),
                                         f"{total:,} row{'s hold' if total != 1 else ' holds'} an exam name that is not in the client's list of codes: {parts}. We don't guess a code, not even when one letter differs. The name is in the run's folder.",
                                         "Ask the client which billing code the name stands for, and whether the name says a side. Store the answer with: python -m review.answer.",
                                         f"the name: {v}", f"CODE-NAME-UNKNOWN:{v}"))

    def stopped_columns(self, name: str) -> set[str]:
        return {i.column for i in self.out.issues if i.file == f"{name}.csv" and i.level == STOP_LEVEL}

    def take_backs(self, rows: list[dict], lines: list[int], minus: list[int]) -> list[int]:
        """A paid line and the line that takes it back cancel each other out. Both are left out, with a note.

        The partner is a paid line for the same patient, day, exam, trip, code, modifiers, units and payer, with the same amount
        above zero. Each take-back takes one partner. The line with the same claim number and line comes first.
        Returns the rows with an amount below zero that have no partner: they stay a question."""
        if not minus:
            return []
        same = ("patient_number", "service_date", "exam_number", "trip_number", "code", "modifiers", "units", "payer")
        at = {ln: i for i, ln in enumerate(lines)}
        taken: set[int] = set()
        alone, pairs = [], []
        for ln in minus:
            i = at[ln]
            r = rows[i]
            fits = [j for j, x in enumerate(rows) if j != i and j not in taken and x["status"] == "paid" and x["allowed_amount"] and float(x["allowed_amount"]) > 0
                    and abs(float(x["allowed_amount"]) + float(r["allowed_amount"])) < 0.005 and all(x[k] == r[k] for k in same)]
            fits.sort(key=lambda j: ((rows[j]["claim_number"], rows[j]["line"]) != (r["claim_number"], r["line"]), j))
            if not fits:
                alone.append(ln)
                continue
            taken |= {i, fits[0]}
            pairs.append((ln, lines[fits[0]]))
        if pairs:
            left_out = sorted(x for pair in pairs for x in pair)
            n = len(pairs)
            self.note("NOTE-TAKE-BACK", "claims", f"claims.csv, column allowed_amount: {n_rows(n)} {'has' if n == 1 else 'have'} an amount below zero and {'takes' if n == 1 else 'take'} back a paid line of the same exam, day and code. "
                      f"The two cancel each other out: {len(left_out)} lines were left out.", column="allowed_amount", rows=left_out)
            for j in sorted(taken, reverse=True):
                del rows[j], lines[j]
            self.out.counts["take_backs"] = n
        return alone

    def stays(self) -> None:
        """A skilled stay with no last day goes on: the patient is still in it. A last day with no first day is a question."""
        if "coverage" not in self.clean or "coverage" in self.stopped:
            return
        rows, lines = self.clean["coverage"], self.lines["coverage"]
        end = self.out.cover.get("period_end")
        open_, no_start = [], []
        stays = 0
        for r, ln in zip(rows, lines):
            stays += bool(r["skilled_stay_start"])
            if r["skilled_stay_start"] and not r["skilled_stay_end"]:
                open_.append(ln)
            elif r["skilled_stay_end"] and not r["skilled_stay_start"]:
                no_start.append(ln)
        if open_:
            n = len(open_)
            reads = f"We read {'it' if n == 1 else 'them'} as a stay that goes on until the last day of the period."
            if n > max(1, stays / 10):
                # One stay or so with no last day is a patient who is still in the stay. Many of them look like a column that was lost.
                q = self.ask("STAYS-NO-END", "coverage", f"coverage.csv, column skilled_stay_end: {n:,} of {stays:,} skilled stays have a first day and no last day. That is more than one in ten.",
                             column="skilled_stay_end", rows=open_,
                             ask="Ask the client whether these patients were still in their skilled stay at the end of the period, or whether the last days are missing from the file. "
                                 "If they were still in the stay, answer go-on: each stay is then read as going on until the last day of the period.")
                go = q.answer == "go-on"
            else:
                self.note("NOTE-STAY-NO-END", "coverage", f"coverage.csv, column skilled_stay_end: {n_rows(n)} {'has' if n == 1 else 'have'} a skilled stay with a first day and no last day. {reads}",
                          column="skilled_stay_end", rows=open_)
                go = True
            if go:
                self.out.counts["stays_with_no_last_day"] = n
                for r, ln in zip(rows, lines):
                    if ln in set(open_) and end and r["skilled_stay_start"] <= end.isoformat():
                        r["skilled_stay_end"] = end.isoformat()
        if no_start:
            self.ask("STAY-NO-START", "coverage", f"coverage.csv, column skilled_stay_start: {rows_text(no_start)} {'has' if len(no_start) == 1 else 'have'} a skilled stay with a last day and no first day.",
                     column="skilled_stay_start", rows=no_start, ask=f"Ask the client for the first day of the skilled stay in {rows_text(no_start)} of coverage.csv.")

    def payers(self) -> None:
        """Two payers for one patient on one day. Medicare with Medicaid: Medicare counts first, with a note. Any other two: a question."""
        if "coverage" not in self.clean or "coverage" in self.stopped:
            return
        rows, lines = self.clean["coverage"], self.lines["coverage"]
        by: dict[str, list[tuple[dict, int]]] = {}
        for r, ln in zip(rows, lines):
            if r["patient_number"]:
                by.setdefault(r["patient_number"], []).append((r, ln))
        both, other = set(), []
        for patient, mine in by.items():
            for a in range(len(mine)):
                for b in range(a + 1, len(mine)):
                    (x, _), (y, ln) = mine[a], mine[b]
                    if x["payer"] == y["payer"] or not (x["start"] or "0") <= (y["end"] or "9") or not (y["start"] or "0") <= (x["end"] or "9"):
                        continue
                    if {x["payer"], y["payer"]} == set(MEDICARE_FIRST):
                        both.add(patient)
                    elif x["start"] != y["start"]:        # two rows from the same day are asked about as a number that comes twice
                        other.append(ln)
        if both:
            n = len(both)
            self.note("NOTE-MEDICARE-FIRST", "coverage", f"coverage.csv: {n:,} patient{'s have' if n != 1 else ' has'} Medicare and Medicaid at the same time. Medicare counts first. "
                      f"A Medicaid line for an exam that Medicare was billed for is read as the second payer's share, not as a second bill.", column="payer")
            self.out.counts["patients_with_medicare_and_medicaid"] = n
        if other:
            other = sorted(set(other))
            self.ask("COVERAGE-TWO-PAYERS", "coverage", f"coverage.csv: {rows_text(other)} {'gives' if len(other) == 1 else 'give'} a patient a second payer for days that an earlier row covers with another payer.",
                     column="payer", rows=other, ask="Ask the client which of the two payers pays first for this patient. We know the answer only for Medicare with Medicaid.")

    def words(self, name: str, col: str, ours: list[str] | None) -> None:
        """Turn the client's words in one column into ours. `ours` None means the side of the body."""
        f, rows, lines = f"{name}.csv", self.clean[name], self.lines[name]
        capitals = sides = 0
        listed: dict[str, dict] = {}
        unknown: dict[str, list[int]] = {}
        lower = {w.lower(): w for w in ours} if ours is not None else {}
        for r, ln in zip(rows, lines):
            v = r[col]
            if ours is None:
                if v in ("LT", "RT", "both", ""):
                    continue
                if v.lower() in SIDES:
                    r[col], sides = SIDES[v.lower()], sides + 1
                    continue
            else:
                if v in ours:
                    continue
                if v.lower() in lower:
                    r[col], capitals = lower[v.lower()], capitals + 1
                    continue
            w = self.about.word(f"{col}:{name}", v)
            if w and (w["ours"] in (ours or ["LT", "RT", "both", ""]) or w["ours"] == "keep"):
                listed[v] = w
                r[col] = v if w["ours"] == "keep" else w["ours"]
                continue
            unknown.setdefault(v, []).append(ln)
        if sides:
            self.note("NOTE-SIDE-WORDS", name, f"{f}, column {col}: {n_rows(sides)} had the side written out, such as Left. We read it as LT, RT or both.", column=col)
        if capitals:
            self.note("NOTE-CAPITALS", name, f"{f}, column {col}: {n_rows(capitals)} had our word in other capitals. We read the word.", column=col)
        for v, w in listed.items():
            self.out.issues.append(Issue(NOTE_LEVEL, "NOTE-WORD-LIST", FILE, f, col, [], f"{f}, column {col}: 1 of the client's words was read from their word list ({w['who']}, {w['when']}).", local=f"{v} = {w['ours']}"))
        for v, where in unknown.items():
            self.ask("WORD-UNKNOWN", name, f"{f}, column {col}: {n_rows(len(where))} hold a word we don't know. The word is in the run's folder.", side=CLIENT, column=col, rows=where,
                     ask=f"Ask the client what the word means. Our words for this column are: {', '.join(w for w in (ours or ['LT', 'RT', 'both']) if w)}.", local=f"the word: {v}", qid=f"WORD-UNKNOWN:{f}:{col}:{v}")

    # ---- the files against the cover sheet, and against each other
    def counts(self) -> None:
        cover = self.out.cover
        for name in LAYOUT:
            if name not in self.clean:
                continue
            f, n, raw = f"{name}.csv", len(self.clean[name]), self.raw_count[name]
            said = cover.get(f"rows_{name}")
            self.out.counts[name] = n
            if said is None:
                if n == 0:
                    self.stop("FILE-NO-ROWS", name, f"{f} has headings and no rows.", ask=f"Ask the client to export {f} again.")
                continue
            if said in (n, raw):
                if n == 0:
                    self.note("NOTE-NO-ROWS-AS-STATED", name, f"{f} has no rows. The cover sheet says 0 rows, so we went on.")
                continue
            if n == 0:
                self.stop("FILE-NO-ROWS", name, f"{f} has headings and no rows. The cover sheet says {n_rows(said)}.", ask=f"Ask the client to export {f} again.")
            elif n < said:
                self.stop("FILE-CUT-OFF", name, f"{f} ends at row {n:,}. The cover sheet says {n_rows(said)}.", ask=f"Ask the client to export {f} again.")
            else:
                self.stop("FILE-MORE-ROWS", name, f"{f} has {n_rows(n)}. The cover sheet says {n_rows(said)}.", ask=f"Ask the client which is right: {f} or the cover sheet.")
        if "claims" in self.clean and "claims" not in self.stopped and cover.get("total_allowed_amount") is not None:
            def total(rows):
                return round(sum(float(r["allowed_amount"]) for r in rows if r["allowed_amount"]) + 1e-9, 2)
            got = total(self.clean["claims"])
            if abs(got - cover["total_allowed_amount"]) > 0.005:
                self.stop("TOTAL-DIFFERS", "claims", f"claims.csv: the allowed amounts add up to {got:,.2f}. The cover sheet says {cover['total_allowed_amount']:,.2f}.", column="allowed_amount",
                          ask="Ask the client which is right: claims.csv or the cover sheet.")

    def period_check(self) -> None:
        start, end = self.out.cover.get("period_start"), self.out.cover.get("period_end")
        for name, col in PERIOD_COLUMNS.items():
            if name not in self.clean or name in self.stopped or f"{name}:period" in self.stopped:
                continue
            f, rows, lines = f"{name}.csv", self.clean[name], self.lines[name]
            days = [(date.fromisoformat(r[col]) if r[col] else None, ln) for r, ln in zip(rows, lines)]
            future = [ln for d, ln in days if d and self.today and d > self.today]
            outside = [ln for d, ln in days if d and start and end and not start <= d <= end and ln not in future]
            dated = sum(1 for d, _ in days if d)
            if dated and len(outside) + len(future) > dated / 2 and start and end:
                self.stop("FILE-OTHER-PERIOD", name, f"{f}, column {col}: {len(outside) + len(future):,} of {dated:,} dates fall outside the period on the cover sheet. This looks like another month's file.", column=col,
                          ask=f"Ask the client for the {f} of the period on the cover sheet.")
                continue
            if future:
                self.ask("DATE-IN-FUTURE", name, f"{f}, column {col}: {rows_text(future)} {'has' if len(future) == 1 else 'have'} a date after the day the files came in.", column=col, rows=future,
                         ask=f"Ask the client what the date in {rows_text(future)} of {f} should be.")
            if outside and name == "claims":
                outside = self.late_bills(rows, lines, days, outside, start)
            if outside:
                many = self.out.counts.get("late_lines_too_many") if name == "claims" else None
                self.ask("DATES-OUTSIDE-PERIOD", name, f"{f}, column {col}: {rows_text(outside)} {'has' if len(outside) == 1 else 'have'} a date outside the period on the cover sheet."
                         + (f" {many:,} of them look like late bills of an earlier month. That is more than one line in ten, so we don't leave them out by ourselves." if many else ""), column=col, rows=outside,
                         ask=f"Ask the client whether {rows_text(outside)} of {f} belong to this period.")
        if "exams" in self.clean and "exams" not in self.stopped:
            rows, lines = self.clean["exams"], self.lines["exams"]
            none = [ln for r, ln in zip(rows, lines) if r["status"] == "finished" and not r["exam_date"]]
            if none:
                q = self.ask("EXAM-NO-DATE", "exams", f"exams.csv, column exam_date: {rows_text(none)} {'is a finished exam' if len(none) == 1 else 'are finished exams'} with no date.", column="exam_date", rows=none,
                             ask=f"Ask the client for the date of the exam in {rows_text(none)} of exams.csv. Answer leave-out to review the month without {'it' if len(none) == 1 else 'them'}.")
                if q.answer == "leave-out":
                    keep = [(r, ln) for r, ln in zip(rows, lines) if ln not in none]
                    self.clean["exams"], self.lines["exams"] = [r for r, _ in keep], [ln for _, ln in keep]

    def order_sides(self) -> None:
        """An order that names no side, for an exam whose record names one: it can't be compared by side. A note with the count."""
        from .checks.e27_exam_not_as_ordered import bills_with_no_side, no_side_on_the_order, side_on_an_exam_with_none
        from .prices import code_sides
        from .reader_csv import month_from_rows
        month = month_from_rows(self.clean)
        none = side_on_an_exam_with_none(month, code_sides())
        if none:
            self.note("NOTE-SIDE-ON-EXAM-WITH-NONE", "exams", f"{none:,} row{'s name' if none != 1 else ' names'} a side for an exam that has none, such as a chest x-ray, a heart ultrasound or an EKG. "
                      f"We left the side out there.", column="side")
            self.out.counts["rows_with_a_side_on_an_exam_with_none"] = none
        bare = bills_with_no_side(month, code_sides())
        if bare:
            b = len(bare)
            self.note("NOTE-BILL-NO-SIDE", "claims", f"{b:,} bill{'s' if b != 1 else ''} for one hand, hip or leg {'don' if b != 1 else 'doesn'}'t name the side. The exam record names it. "
                      f"This is a note, not a finding. No amount changes.", column="modifiers",
                      local="The exams: " + ", ".join(bare[:SHOW_ROWS * 5]) + (f" and {b - SHOW_ROWS * 5:,} more" if b > SHOW_ROWS * 5 else "") + ".")
            self.out.counts["bills_with_no_side"] = b
        n = no_side_on_the_order(month, code_sides())
        if n:
            self.note("NOTE-ORDER-NO-SIDE", "orders", f"orders.csv, column side: {n:,} order{'s name' if n != 1 else ' names'} no side, and the exam record names one. "
                      f"We couldn't compare {'those orders' if n != 1 else 'that order'} with the exam record by side.", column="side")
            self.out.counts["orders_with_no_side"] = n

    def late_bills(self, rows: list[dict], lines: list[int], days: list, outside: list[int], start: date) -> list[int]:
        """Bills that were held last month go out this month. A line is such a late bill when its day is before the period and its
        exam and its trip are in none of our files. It is left out, with a note. More than one line in ten: a question.
        Returns the rows that stay a question."""
        others = ("exams", "trips", "orders", "reports", "home_invoices")
        if any(n not in self.clean or n in self.stopped for n in others):
            return outside
        exams = {r["exam_number"] for n in ("exams", "orders", "reports", "home_invoices") for r in self.clean[n]} | {""}
        trips = {r["trip_number"] for n in ("exams", "trips") for r in self.clean[n]} | {""}
        day_of = {ln: d for d, ln in days}
        late = [ln for r, ln in zip(rows, lines) if ln in set(outside) and day_of[ln] < start and (r["exam_number"] or r["trip_number"])
                and r["exam_number"] not in exams - {""} and r["trip_number"] not in trips - {""}]
        if not late:
            return outside
        if len(late) * 10 > len(rows):
            self.out.counts["late_lines_too_many"] = len(late)
            return outside
        gone = set(late)
        n = len(late)
        self.note("NOTE-LATE-BILLS", "claims", f"claims.csv, column service_date: {n_rows(n)} {'has' if n == 1 else 'have'} a day before the period, for an exam or a trip that is in none of the files. "
                  f"{'It is a late bill' if n == 1 else 'They are late bills'} of an earlier month and {'was' if n == 1 else 'were'} left out.", column="service_date", rows=late)
        self.out.counts["late_lines_left_out"] = n
        keep = [(r, ln) for r, ln in zip(rows, lines) if ln not in gone]
        rows[:], lines[:] = [r for r, _ in keep], [ln for _, ln in keep]
        return [ln for ln in outside if ln not in gone]

    def fit(self) -> None:
        """Do the files belong together? Asked only when nothing else is open, because every count here needs clean words and numbers."""
        exams, claims, invoices = self.clean["exams"], self.clean["claims"], self.clean["home_invoices"]
        known = {e["exam_number"] for e in exams}
        naming = [c for c in claims if c["exam_number"]]
        hit = sum(1 for c in naming if c["exam_number"] in known)
        if naming and hit < MATCH_CLAIMS * len(naming):
            strip = lambda v: re.sub(r"(?<!\d)0+(?=\d)", "", v)  # noqa: E731
            loose = {strip(e) for e in known}
            zeros = sum(1 for c in naming if strip(c["exam_number"]) in loose) >= MATCH_CLAIMS * len(naming)
            self.ask("CLAIMS-DONT-MATCH-EXAMS", "claims", f"claims.csv, column exam_number: {hit:,} of {len(naming):,} claim lines name an exam that exams.csv has."
                     + (" Adding the zeros back would make them fit: one file writes its numbers with leading zeros and the other without." if zeros else ""), side=UNKNOWN, column="exam_number",
                     ask="Ask the client to export claims.csv and exams.csv with the same exam numbers." + (" The zeros at the front were lost in one of them." if zeros else ""))
            return
        billed = {c["exam_number"] for c in claims} | {i["exam_number"] for i in invoices}
        by_rule: set[str] = set()
        if self.rules:
            # Exams that a rule of the client names are not asked about: the client told us why they have no bill.
            from . import client_rules
            from .reader_csv import month_from_rows
            by_rule = {x for xs in client_rules.taken(month_from_rows(self.clean), self.rules).values() for x in xs}
        finished = [e for e in exams if e["status"] == "finished" and e["exam_number"] not in by_rule]
        got = sum(1 for e in finished if e["exam_number"] in billed)
        self.out.counts.update(claim_lines_naming_an_exam=len(naming), claim_lines_that_fit=hit, finished_exams=len(finished), finished_exams_with_a_bill_or_invoice=got)
        if finished and got < MATCH_EXAMS * len(finished):
            self.ask("FEW-EXAMS-BILLED", "claims", f"{got:,} of {len(finished):,} finished exams have a bill or an invoice. That is few. Either a file is short, or many exams were never billed.", side=UNKNOWN,
                     ask="Ask the client whether claims.csv and home_invoices.csv are complete. If they are, answer go-on: the review will list every exam that was never billed.")
            return
        homes = list(dict.fromkeys(e["home"] for e in exams))
        for place, home in enumerate(homes, 1):
            mine = [e for e in finished if e["home"] == home]
            got = sum(1 for e in mine if e["exam_number"] in billed)
            if len(mine) >= HOME_MIN and got < MATCH_HOME * len(mine):
                self.ask("HOME-FEW-BILLED", "claims", f"Home {place} of {len(homes)}, in the order of exams.csv: {got} of {len(mine)} finished exams have a bill or an invoice. Either a file leaves this home out, or its exams were never billed.",
                         side=UNKNOWN, column=f"home {place}", local=f"the home: {home}",
                         ask="Ask the client whether claims.csv and home_invoices.csv hold this home. If they do, answer go-on: the review will list every exam that was never billed.")

    def together(self) -> None:
        """Round 2: every link between the seven files, and every column that is empty too often (review/together.py)."""
        for q in together.questions(self.clean, self.price_group):
            self.ask(q.reason, q.file, q.text, side=UNKNOWN, column=q.column, ask=q.ask, qid=f"{q.reason}:{q.name}")

    def suppliers(self) -> None:
        if "claims" not in self.clean or "claims" in self.stopped:
            return
        known = {self.settings.xray_supplier, self.settings.idtf_supplier}
        rows = [ln for r, ln in zip(self.clean["claims"], self.lines["claims"]) if r["supplier_number"] and r["supplier_number"] not in known]
        if rows:
            self.ask("SUPPLIER-UNKNOWN", "claims", f"claims.csv, column supplier_number: {n_rows(len(rows))} hold a supplier number that the client didn't tell us.", side=CLIENT, column="supplier_number", rows=rows,
                     ask="Ask the client for all their supplier numbers, and which exams each one bills.")

    def twins(self) -> None:
        """A file that is in the folder twice, as claims.csv and claims (1).csv. We do not pick one."""
        for p in sorted(self.folder.glob("*.csv")) if self.folder.is_dir() else []:
            stem = p.stem.strip()
            base = re.sub(r"^copy of\s+", "", stem, flags=re.I)
            base = re.sub(r"(\s*-\s*copy)?\s*(\(\d+\))?$", "", base, flags=re.I).strip().lower()
            if base not in list(LAYOUT) + [COVER] or stem.lower() == base:
                continue
            first = self.folder / f"{base}.csv"
            if not first.exists():
                continue
            if first.read_bytes() == p.read_bytes():
                self.note("NOTE-FILE-TWICE", base, f"{base}.csv and {p.name} are both in the folder, with the same content. We read {base}.csv.")
            else:
                self.ask("FILE-TWICE", base, f"{base}.csv and {p.name} are both in the folder, and they differ. Which one is right? We did not pick one.",
                         ask=f"Ask the client which of the two files is the right one. Then take the other one out of the folder and run it again.")

    def run(self) -> Intake:
        self.cover()
        self.twins()
        for name in LAYOUT:
            self.read(name)
        if self.letters:
            n = sum(self.letters.values())
            self.note("NOTE-LETTERS", next(iter(self.letters)), f"{n:,} cell{'s hold' if n != 1 else ' holds'} a letter that our PDF summary can't draw, such as a letter with an accent or of another alphabet. "
                      f"The summary shows the nearest plain letter, or a question mark. The workbook keeps them.")
        for name in LAYOUT:
            if name in self.clean and name not in self.stopped:
                self.values(name)
        self.unknown_names()
        self.counts()
        self.stays()
        self.payers()
        self.period_check()
        self.suppliers()
        out = self.out
        if not out.of(STOP_LEVEL) and not out.of(QUESTION_LEVEL) and len(self.clean) == len(LAYOUT):
            self.fit()
        if not out.of(STOP_LEVEL) and not out.of(QUESTION_LEVEL) and len(self.clean) == len(LAYOUT):
            self.together()
        if self.prices is not None:
            price_notes_after = True
        else:
            price_notes_after = False
        for name in list(LAYOUT) + [COVER]:
            mine = [i for i in out.issues if i.file == f"{name}.csv"]
            out.files[name] = NOT_USABLE if any(i.level == STOP_LEVEL for i in mine) else QUESTION if any(i.level == QUESTION_LEVEL for i in mine) else NOTES if mine else DONE
        if out.answer in (DONE, NOTES):
            self.order_sides()
            for name in ("orders", "exams", "claims"):
                out.files[name] = NOTES if any(i.file == f"{name}.csv" for i in out.issues) else out.files[name]
            out.rows = {name: self.clean[name] for name in LAYOUT}
            if price_notes_after:
                price_notes(out, self.prices)
        return out


def price_notes(result: Intake, prices) -> None:
    """Add a note for each code that is not in our price list. The review goes on; such a line shows "no public price"."""
    if result.rows is None:
        return
    codes = {r["code"] for r in result.rows["claims"]} | {r["exam_done"] for r in result.rows["exams"]}
    missing = sorted(c for c in codes if c and c not in prices.by_code)
    if missing:
        result.issues.append(Issue(NOTE_LEVEL, "NOTE-NO-PRICE", FILE, "claims.csv", "code", [],
                                   f"{len(missing)} code{'s are' if len(missing) != 1 else ' is'} not in our price list: {', '.join(missing)}. "
                                   f"Lines with {'these codes' if len(missing) != 1 else 'this code'} show \"no public price\"."))


def row_span(row: list[str]) -> int:
    """How many lines of the file a row took, less one. A quoted field can hold a line break."""
    return sum(c.count("\n") for c in row)


def check(folder: Path, about: About | Path | None = None, settings: Settings | None = None, today: date | None = None, prices=None, client: str = "", price_group=None, rules=None, codes=None) -> Intake:
    """Look at the files in `folder`. Nothing is written and nothing is copied. `client` is the client the run was started for."""
    about = about if isinstance(about, About) else About(about)
    c = _Check(Path(folder), about, settings or Settings(), today, prices)
    c.client = client
    c.price_group = price_group
    c.rules = list(rules or [])
    if codes is None:
        from . import client_codes
        codes = client_codes.read(about.folder)
    c.codes = dict(codes)
    return c.run()


def write_cover(folder: Path, rows: dict[str, list[dict]], start: date, end: date, through: date) -> None:
    """The cover sheet for a month we made ourselves."""
    total = sum(float(r["allowed_amount"]) for r in rows.get("claims", []) if r.get("allowed_amount") not in ("", None))
    lines = [("period_start", start.isoformat()), ("period_end", end.isoformat()), ("bills_through", through.isoformat())]
    lines += [(f"rows_{n}", len(rows.get(n, []))) for n in LAYOUT] + [("total_allowed_amount", f"{total:.2f}")]
    Path(folder, f"{COVER}.csv").write_text("what,value\n" + "".join(f"{k},{v}\n" for k, v in lines), encoding="utf-8", newline="\n")


def write_blank_cover(folder: Path) -> None:
    Path(folder, f"{COVER}.csv").write_text("what,value\n" + "".join(f"{k},\n" for k in COVER_KEYS), encoding="utf-8", newline="\n")


def main(argv: list[str] | None = None) -> int:
    import argparse

    ap = argparse.ArgumentParser(description="Look at a folder of exports. Says whether the files can be used, and why not.")
    ap.add_argument("folder", type=Path)
    ap.add_argument("--about", type=Path, default=None, help="the client's folder with words.csv and answers.csv")
    ap.add_argument("--pdf", type=Path, default=None, help="write the one-page answer for the client here")
    ap.add_argument("--today", type=date.fromisoformat, default=None, help="the day the files came in")
    a = ap.parse_args(argv)
    result = check(a.folder, a.about, today=a.today)
    print(f"Answer: {result.answer}." + (f" Whose side: {result.side}." if result.side else ""))
    for i in result.issues:
        print(f"  [{i.level}] {i.reason}: {i.text}" + (f"\n      {i.ask}" if i.ask and i.level != NOTE_LEVEL else "") + (f"\n      Answered: {i.answer} ({i.answered_by})" if i.answer else ""))
    if a.pdf:
        from .readiness import one_page
        a.pdf.write_bytes(one_page(result))
        print(f"wrote {a.pdf}")
    return 0 if result.answer in (DONE, NOTES) else 2


if __name__ == "__main__":
    raise SystemExit(main())
