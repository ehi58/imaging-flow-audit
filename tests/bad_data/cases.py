"""The test plan for bad data: every case and the answer it must get.

Written and committed on 25 December 2026, before the code it tests. Made-up data only.

Each case changes a copy of the made-up sample month (or names a message, a fault on our
side, or a settings file) and says what must come out:

    answer   done | done, with notes | a question first | files not usable | our side failed
    side     the file | the client's system | our side | not known yet
    reason   the reason code that the alert and the mail carry
    file     the file the reason names, if any
    rows     the row numbers the reason names, if any (the line in the file, the headings are line 1)
    column   the column the reason names, if any
    same     True when the review must give the same findings as the untouched month

The sealed cases of a separate agent are not here. They are scored apart.
"""
from __future__ import annotations

import csv
import io
import re
import zipfile
from dataclasses import dataclass, field
from datetime import date, timedelta

DONE, NOTES, QUESTION, NOT_USABLE, OUR_SIDE = "done", "done, with notes", "a question first", "files not usable", "our side failed"
FILE, CLIENT, OURS, UNKNOWN = "the file", "the client's system", "our side", "not known yet"

COVER = "about-these-files"
FILES = ["orders", "exams", "trips", "reports", "coverage", "claims", "home_invoices"]
TODAY = date(2026, 12, 1)          # the day the files came in, in every file case
# CMS prints this example in "Understanding the Medicare Beneficiary Identifier (MBI) Format". It belongs to nobody.
CMS_EXAMPLE_MBI = "1EG4-TE5-MK73"
MADE_UP_SSN = "000-12-3456"        # the Social Security Administration never issues a number that starts with 000
PLANTED_NAME = "SAMPLE RESIDENT"   # a value that must never reach a mail


# ---------------------------------------------------------------- helpers that change a copy of the month

def rows(raw: bytes) -> list[dict]:
    return list(csv.DictReader(io.StringIO(raw.decode("utf-8"))))


def dump(rs: list[dict], cols: list[str] | None = None, **kw) -> bytes:
    s = io.StringIO()
    w = csv.DictWriter(s, fieldnames=cols or list(rs[0]), lineterminator="\n", **kw)
    w.writeheader()
    w.writerows(rs)
    return s.getvalue().encode("utf-8")


def make_cover(d: dict[str, bytes], start: str = "2026-10-01", end: str = "2026-10-31", through: str = "2026-11-30") -> bytes:
    """The cover sheet a client would fill in for these files."""
    out = [("period_start", start), ("period_end", end), ("bills_through", through)]
    for name in FILES:
        out.append((f"rows_{name}", str(len(rows(d[name])))))
    total = sum(float(r["allowed_amount"]) for r in rows(d["claims"]) if r["allowed_amount"])
    out.append(("total_allowed_amount", f"{total:.2f}"))
    return ("what,value\n" + "".join(f"{k},{v}\n" for k, v in out)).encode("utf-8")


def edit(name, fn):
    def go(d):
        rs = rows(d[name])
        out = [r for r in (fn(i, dict(r)) for i, r in enumerate(rs)) if r is not None]
        d[name] = dump(out, list(rs[0]))
        return d
    return go


def put(name, fn):
    def go(d):
        d[name] = fn(d[name])
        return d
    return go


def both(*fns):
    def go(d):
        for fn in fns:
            d = fn(d)
        return d
    return go


def setv(r, **k):
    r.update(k)
    return r


def drop(name):
    def go(d):
        d.pop(name)
        return d
    return go


def line(n: int) -> int:
    """The line in the file of data row n (0-based). The headings are line 1."""
    return n + 2


def xlsx(_):
    m = io.BytesIO()
    with zipfile.ZipFile(m, "w") as z:
        z.writestr("[Content_Types].xml", "<Types/>")
        z.writestr("xl/workbook.xml", "<x/>" * 400)
    return m.getvalue()


def plain_zip(raw):
    m = io.BytesIO()
    with zipfile.ZipFile(m, "w") as z:
        z.writestr("claims.csv", raw)
    return m.getvalue()


us = lambda v: f"{int(v[5:7])}/{int(v[8:10])}/{v[:4]}" if v else v  # noqa: E731
serial = lambda v, base=date(1899, 12, 30): str((date.fromisoformat(v) - base).days) if v else v  # noqa: E731
mac_serial = lambda v: serial(v, date(1904, 1, 1))  # noqa: E731  Excel for Mac counted days from 1904: read the usual way, the date lands four years early
lines = lambda r: r.split(b"\n")  # noqa: E731


def swap(a, b):
    def go(d):
        d[a], d[b] = d[b], d[a]
        return d
    return go


def one_home_out(d):
    homes = {e["exam_number"]: e["home"] for e in rows(d["exams"])}
    trips = {t["trip_number"]: t["home"] for t in rows(d["trips"])}
    d = edit("claims", lambda i, r: None if (homes.get(r["exam_number"]) or trips.get(r["trip_number"])) == "Home C" else r)(d)
    return edit("home_invoices", lambda i, r: None if r["home"] == "Home C" else r)(d)


def sixty_unbilled(d):
    gone = {e["exam_number"] for e in rows(d["exams"])[20:80]}
    d = edit("claims", lambda i, r: None if r["exam_number"] in gone else r)(d)
    return edit("home_invoices", lambda i, r: None if r["exam_number"] in gone else r)(d)


def side_words(d):
    w = {"LT": "Left", "RT": "Right", "both": "Both"}
    d = edit("exams", lambda i, r: setv(r, side=w.get(r["side"], r["side"])))(d)
    return edit("orders", lambda i, r: setv(r, side=w.get(r["side"], r["side"])))(d)


def garble(v: str) -> str:
    return "EX" + v[2:][::-1] + "Q" if v else v


@dataclass
class Case:
    id: str
    part: str            # files, faults, messages, settings
    what: str
    change: object = None        # for a file case: a function on the dict of files
    answer: str = DONE
    side: str = ""
    reason: str = ""
    file: str = ""
    rows: list[int] = field(default_factory=list)
    column: str = ""
    same: bool = False
    recount: bool = False        # the client's cover sheet was filled in from the changed files
    words: list[tuple[str, str, str]] = field(default_factory=list)   # the client's word list: kind, their word, our word
    says: list[str] = field(default_factory=list)                     # words the reason's text must hold
    mail: bool = True            # a mail must arrive at once (never for "done" or "done, with notes")


def F(id, what, change, answer, reason="", file="", side=FILE, **kw):
    mail = answer in (QUESTION, NOT_USABLE, OUR_SIDE)
    return Case(id, "files", what, change, answer, side if answer != DONE else "", reason, file, mail=mail, **kw)


FILE_CASES = [
    # ---- the controls: these must be "done", with no mail
    F("H0", "The month as it is", lambda d: d, DONE, same=True),
    F("H1", "Windows line endings", lambda d: {k: v.replace(b"\n", b"\r\n") for k, v in d.items()}, DONE, same=True),
    F("H2", "Spaces around the values", edit("claims", lambda i, r: {k: f" {v} " for k, v in r.items()}), DONE, same=True),
    F("H3", "Every value in quotes", put("claims", lambda r: dump(rows(r), quoting=csv.QUOTE_ALL)), DONE, same=True),
    # ---- 1 to 4: the file can't be used at all
    F("F01", "The claims file is missing", drop("claims"), NOT_USABLE, "FILE-MISSING", "claims.csv"),
    F("F02", "The claims file has 0 bytes", put("claims", lambda r: b""), NOT_USABLE, "FILE-EMPTY", "claims.csv"),
    F("F03a", "An Excel workbook with .csv in its name", put("claims", xlsx), NOT_USABLE, "FILE-NOT-CSV", "claims.csv", says=["Excel workbook"]),
    F("F03b", "A PDF with .csv in its name", put("claims", lambda r: b"%PDF-1.7\n%\xe2\xe3\xcf\xd3\n1 0 obj\n"), NOT_USABLE, "FILE-NOT-CSV", "claims.csv", says=["PDF"]),
    F("F03c", "A zip file with .csv in its name", put("claims", plain_zip), NOT_USABLE, "FILE-NOT-CSV", "claims.csv", says=["zip"]),
    F("F03d", "An old Excel workbook (.xls) with .csv in its name", put("claims", lambda r: b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\x00" * 600), NOT_USABLE, "FILE-NOT-CSV", "claims.csv", says=["Excel workbook"]),
    F("F04", "The claims file and the trips file are swapped", swap("claims", "trips"), NOT_USABLE, "FILE-SWAPPED", "claims.csv", says=["trips"]),
    # ---- 5 to 9: read it, and write a note
    F("F05", "Excel's hidden mark at the start", put("claims", lambda r: b"\xef\xbb\xbf" + r), NOTES, "NOTE-HIDDEN-MARK", "claims.csv", same=True),
    F("F06", "The older Windows text format, with one accented letter", put("orders", lambda r: r.replace(b"Wrist swelling.", "Wrist swelling. Caf\u00e9 visit.".encode("cp1252"), 1)), NOTES, "NOTE-OLD-TEXT-FORMAT", "orders.csv", same=True),
    F("F07a", "Semicolons between the fields", put("claims", lambda r: r.replace(b",", b";")), NOTES, "NOTE-SEPARATOR", "claims.csv", same=True),
    F("F07b", "Tabs between the fields", put("claims", lambda r: r.replace(b",", b"\t")), NOTES, "NOTE-SEPARATOR", "claims.csv", same=True),
    F("F08a", "One title line above the headings", put("claims", lambda r: b"Claims report October 2026\n" + r), NOTES, "NOTE-TITLE-LINES", "claims.csv", same=True),
    F("F08b", "Ten title lines above the headings", put("claims", lambda r: b"".join(b"Title line %d\n" % i for i in range(10)) + r), NOTES, "NOTE-TITLE-LINES", "claims.csv", same=True),
    F("F08c", "Eleven title lines above the headings", put("claims", lambda r: b"".join(b"Title line %d\n" % i for i in range(11)) + r), NOT_USABLE, "FILE-NO-HEADINGS", "claims.csv"),
    F("F09", "The columns in another order", put("claims", lambda r: dump(rows(r), sorted(rows(r)[0]))), NOTES, "NOTE-COLUMN-ORDER", "claims.csv", same=True),
    # ---- 10 to 12: columns
    F("F10a", "A column has another name", put("claims", lambda r: r.replace(b"service_date", b"dos", 1)), QUESTION, "COLUMN-UNKNOWN", "claims.csv", column="dos", says=["service_date", "dos"]),
    F("F10b", "A column has another name, and the word list knows it", put("claims", lambda r: r.replace(b"service_date", b"dos", 1)), NOTES, "NOTE-WORD-LIST", "claims.csv", column="dos", same=True,
      words=[("column:claims", "dos", "service_date")]),
    F("F11", "An extra column that is harmless", put("exams", lambda r: dump([{**x, "internal_ref": f"R{i}"} for i, x in enumerate(rows(r))])), NOTES, "NOTE-EXTRA-COLUMN", "exams.csv", column="internal_ref", same=True),
    F("F12a", "An extra column with patient names", put("exams", lambda r: dump([{**x, "patient_name": PLANTED_NAME} for x in rows(r)])), NOT_USABLE, "PATIENT-DETAILS", "exams.csv", column="patient_name"),
    F("F12b", "An extra column with birth dates", put("coverage", lambda r: dump([{**x, "DOB": "1931-02-03"} for x in rows(r)])), NOT_USABLE, "PATIENT-DETAILS", "coverage.csv", column="DOB"),
    F("F12c", "Three cells in the shape of a Social Security number", edit("coverage", lambda i, r: setv(r, patient_number=MADE_UP_SSN) if i in (4, 5, 6) else r), NOT_USABLE, "PATIENT-DETAILS", "coverage.csv",
      column="patient_number", says=["3 rows"]),
    F("F12d", "An extra column with numbers in the shape of a Medicare number", put("claims", lambda r: dump([{**x, "member": CMS_EXAMPLE_MBI.replace("-", "")} for x in rows(r)])), NOT_USABLE, "PATIENT-DETAILS", "claims.csv", column="member"),
    F("F12e", "An extra column with phone numbers", put("orders", lambda r: dump([{**x, "Phone Number": "555-0100"} for x in rows(r)])), NOT_USABLE, "PATIENT-DETAILS", "orders.csv", column="Phone Number"),
    F("F12f", "A Medicare number with dashes inside a known column", edit("orders", lambda i, r: setv(r, reason=CMS_EXAMPLE_MBI) if i == 7 else r), NOT_USABLE, "PATIENT-DETAILS", "orders.csv", column="reason", says=["1 row"]),
    # ---- 13 to 15: dates
    F("F13a", "Dates written 10/14/2026", edit("claims", lambda i, r: setv(r, service_date=us(r["service_date"]))), NOTES, "NOTE-DATE-FORMAT", "claims.csv", column="service_date", same=True),
    F("F13b", "Dates turned into Excel day numbers", edit("claims", lambda i, r: setv(r, service_date=serial(r["service_date"]))), NOTES, "NOTE-DATE-FORMAT", "claims.csv", column="service_date", same=True),
    F("F13c", "Excel day numbers counted from 1904, which land four years early", edit("claims", lambda i, r: setv(r, service_date=mac_serial(r["service_date"]))), QUESTION, "DATE-FORMAT-UNSURE", "claims.csv", column="service_date"),
    F("F14", "One date that doesn't exist (2026-10-32)", edit("exams", lambda i, r: setv(r, exam_date="2026-10-32") if i == 90 else r), NOT_USABLE, "DATE-IMPOSSIBLE", "exams.csv", rows=[line(90)], column="exam_date"),
    F("F15", "A finished exam with no date", edit("exams", lambda i, r: setv(r, exam_date="") if i == 90 else r), QUESTION, "EXAM-NO-DATE", "exams.csv", rows=[line(90)], column="exam_date"),
    # ---- 16 to 20: amounts, odd rows
    F("F16a", "Amounts with a dollar sign", edit("claims", lambda i, r: setv(r, allowed_amount="$" + r["allowed_amount"]) if r["allowed_amount"] else r), NOTES, "NOTE-MONEY-FORMAT", "claims.csv", column="allowed_amount", same=True),
    F("F16b", "An amount with a thousands comma", edit("claims", lambda i, r: setv(r, allowed_amount="$1,016.47") if i == 0 else r), NOTES, "NOTE-MONEY-FORMAT", "claims.csv", column="allowed_amount", same=True, recount=True),
    F("F17a", "A \"Total\" row at the bottom", put("claims", lambda r: r + b'Total,,,,,,,,,,,,"23,853.67"\n'), NOTES, "NOTE-TOTAL-ROW", "claims.csv", same=True),
    F("F17b", "The headings again in the middle", put("claims", lambda r: b"\n".join(lines(r)[:180] + [lines(r)[0]] + lines(r)[180:])), NOTES, "NOTE-HEADINGS-REPEATED", "claims.csv", same=True),
    F("F18a", "A row with too many fields (a comma in a reason, without quotes)", put("orders", lambda r: r.replace(b'"Wrist swelling. Too weak to leave the home."', b"Wrist swelling, fell. Too weak to leave the home.", 1)
                                                                                    if b'"Wrist swelling. Too weak to leave the home."' in r else r.replace(b"Wrist swelling. Too weak to leave the home.", b"Wrist swelling, fell. Too weak to leave the home.", 1)),
      NOT_USABLE, "ROW-WRONG-LENGTH", "orders.csv", rows=[2]),
    F("F18b", "A row with too few fields", put("claims", lambda r: b"\n".join(lines(r)[:50] + [b",".join(lines(r)[50].split(b",")[:9])] + lines(r)[51:])), NOT_USABLE, "ROW-WRONG-LENGTH", "claims.csv", rows=[51]),
    F("F19", "A line with 0 units", edit("claims", lambda i, r: setv(r, units="0") if i == 40 else r), NOT_USABLE, "UNITS-ZERO", "claims.csv", rows=[line(40)], column="units"),
    F("F20a", "A negative amount", edit("claims", lambda i, r: setv(r, allowed_amount="-16.47") if i == 0 else r), QUESTION, "AMOUNT-NEGATIVE", "claims.csv", rows=[line(0)], column="allowed_amount", recount=True),
    F("F20b", "An exam dated after the day the files came in", edit("exams", lambda i, r: setv(r, exam_date="2026-12-25") if i == 90 else r), QUESTION, "DATE-IN-FUTURE", "exams.csv", rows=[line(90)], column="exam_date"),
    # ---- 21 to 23: the cover sheet
    F("F21a", "Headings and no rows", put("claims", lambda r: lines(r)[0] + b"\n"), NOT_USABLE, "FILE-NO-ROWS", "claims.csv", says=["359"]),
    F("F21b", "Headings and no rows, and the cover sheet says 0 rows", put("home_invoices", lambda r: lines(r)[0] + b"\n"), NOTES, "NOTE-NO-ROWS-AS-STATED", "home_invoices.csv", recount=True),
    F("F22a", "The file was cut off halfway", put("claims", lambda r: b"\n".join(lines(r)[:180]) + b"\n"), NOT_USABLE, "FILE-CUT-OFF", "claims.csv", says=["179", "359"]),
    F("F22b", "More rows than the cover sheet says", put("claims", lambda r: r + b"".join(l.replace(b"C-", b"D-", 1) + b"\n" for l in lines(r)[1:11])), NOT_USABLE, "FILE-MORE-ROWS", "claims.csv", says=["369", "359"]),
    F("F22c", "The same rows, and another total", edit("claims", lambda i, r: setv(r, allowed_amount="999.99") if i == 0 else r), NOT_USABLE, "TOTAL-DIFFERS", "claims.csv", column="allowed_amount"),
    F("F23", "Another month's claims file", edit("claims", lambda i, r: setv(r, service_date=(date.fromisoformat(r["service_date"]) - timedelta(days=31)).isoformat(), exam_number=r["exam_number"].replace("X-", "W-"),
                                                                             trip_number=r["trip_number"].replace("T-", "S-"))), NOT_USABLE, "FILE-OTHER-PERIOD", "claims.csv", column="service_date"),
    # ---- 24 to 28: rows that repeat, files that don't fit each other
    F("F24a", "The claims file holds every row twice", put("claims", lambda r: r + b"\n".join(lines(r)[1:])), NOTES, "NOTE-ROW-TWICE", "claims.csv", same=True),
    F("F24b", "The exams file holds every row twice", put("exams", lambda r: r + b"\n".join(lines(r)[1:])), NOTES, "NOTE-ROW-TWICE", "exams.csv", same=True),
    F("F25", "The same exam number twice, with different content", put("exams", lambda r: r + lines(r)[5].replace(b"Home", b"Other home") + b"\n"), QUESTION, "NUMBER-TWICE", "exams.csv", column="exam_number", recount=True),
    F("F26a", "Exam numbers lost their zeros in the claims file", edit("claims", lambda i, r: setv(r, exam_number=re.sub(r"X-0+", "X-", r["exam_number"]))), QUESTION, "CLAIMS-DONT-MATCH-EXAMS", "claims.csv", side=UNKNOWN,
      column="exam_number", says=["zeros"]),
    F("F26b", "Exam numbers in the claims file are not ours", edit("claims", lambda i, r: setv(r, exam_number=garble(r["exam_number"]))), QUESTION, "CLAIMS-DONT-MATCH-EXAMS", "claims.csv", side=UNKNOWN, column="exam_number"),
    F("F27", "Sixty finished exams have no bill and no invoice", sixty_unbilled, QUESTION, "FEW-EXAMS-BILLED", "claims.csv", side=UNKNOWN, recount=True, says=["of 180"]),
    F("F28", "One nursing home is left out of the claims file", one_home_out, QUESTION, "HOME-FEW-BILLED", "claims.csv", side=UNKNOWN, recount=True, says=["0 of "]),
    # ---- 29 to 32: words and codes
    F("F29a", "Codes became 71045.0", edit("claims", lambda i, r: setv(r, code=r["code"] + ".0" if r["code"].isdigit() else r["code"])), NOTES, "NOTE-CODE-FORMAT", "claims.csv", column="code", same=True),
    F("F29b", "Modifiers with a comma", edit("claims", lambda i, r: setv(r, modifiers=r["modifiers"].replace(" ", ","))), NOTES, "NOTE-MODIFIER-FORMAT", "claims.csv", column="modifiers", same=True),
    F("F29c", "The side is written Left and Right", side_words, NOTES, "NOTE-SIDE-WORDS", "exams.csv", column="side", same=True),
    F("F29d", "The claims say PAID and DENIED", edit("claims", lambda i, r: setv(r, status=r["status"].upper())), NOTES, "NOTE-CAPITALS", "claims.csv", column="status", same=True),
    F("F30a", "The exams say Completed", edit("exams", lambda i, r: setv(r, status="Completed") if r["status"] == "finished" else r), QUESTION, "WORD-UNKNOWN", "exams.csv", side=CLIENT, column="status"),
    F("F30b", "A payer we don't know", edit("claims", lambda i, r: setv(r, payer="MEDICARE PART B") if r["payer"] == "Medicare" else r), QUESTION, "WORD-UNKNOWN", "claims.csv", side=CLIENT, column="payer"),
    F("F30c", "A side we don't know", edit("exams", lambda i, r: setv(r, side="port") if i == 3 else r), QUESTION, "WORD-UNKNOWN", "exams.csv", side=CLIENT, column="side"),
    F("F30d", "The exams say Completed, and the word list knows it", edit("exams", lambda i, r: setv(r, status="Completed") if r["status"] == "finished" else r), NOTES, "NOTE-WORD-LIST", "exams.csv", column="status", same=True,
      words=[("status:exams", "Completed", "finished")]),
    F("F31", "A supplier number that the client didn't tell us", edit("claims", lambda i, r: setv(r, supplier_number="9" + r["supplier_number"])), QUESTION, "SUPPLIER-UNKNOWN", "claims.csv", side=CLIENT, column="supplier_number"),
    # ---- the cover sheet itself
    F("F33", "The cover sheet is missing", drop(COVER), QUESTION, "COVER-SHEET-MISSING", "about-these-files.csv"),
    F("F34", "The cover sheet has no row count for the claims", put(COVER, lambda r: b"\n".join(l for l in lines(r) if not l.startswith(b"rows_claims"))), QUESTION, "COVER-SHEET-INCOMPLETE", "about-these-files.csv"),
]

# F32 needs our price list changed, not the client's files, so it sits with the faults below.


def O(id, what, answer, side, reason, **kw):
    return Case(id, "faults", what, None, answer, side, reason, mail=answer != NOTES and answer != DONE, **kw)


FAULT_CASES = [
    O("F32", "A code that is not in our price list", NOTES, FILE, "NOTE-NO-PRICE", says=["no public price"]),
    O("O01", "Our price file is missing", OUR_SIDE, OURS, "PRICES-MISSING", says=["read the prices"]),
    O("O02", "The disk is full while the workbook is written", OUR_SIDE, OURS, "DISK-FULL", says=["make the workbook"]),
    O("O03", "The last workbook is open in Excel", OUR_SIDE, OURS, "REPORT-IN-USE", says=["put the report in place"]),
    O("O04", "The program is killed halfway", OUR_SIDE, OURS, "RUN-CUT-OFF"),
    O("O05", "One check has a bug", OUR_SIDE, OURS, "CHECK-FAILED", says=["run the checks"]),
    O("O06", "The database is down when a message comes", OUR_SIDE, OURS, "DATABASE-DOWN"),
    O("O07", "The mail server is down", OUR_SIDE, OURS, "MAIL-NOT-DELIVERED"),
    O("O08", "The watchdog has stopped", OUR_SIDE, OURS, "WATCHDOG-STOPPED"),
    O("O09", "The PC was asleep", OUR_SIDE, OURS, "NOBODY-WATCHED"),
    O("O10", "The main program has stopped", OUR_SIDE, OURS, "NO-SIGN-OF-LIFE"),
    O("O11", "An error nobody planned for, in the file check", OUR_SIDE, OURS, "PROGRAM-ERROR", says=["check the files"]),
]


@dataclass
class MessageCase:
    id: str
    what: str
    replies: list[str]            # the reply code for each message sent, in order
    kept: int                     # how many rows the store holds afterwards
    reason: str = ""              # the alert's reason, empty when no mail may go at once
    side: str = ""
    marked: str = ""              # words a note on the kept row must hold
    counted: str = ""             # the counter that must go up
    mail: bool = True


MESSAGE_CASES = [
    MessageCase("M00", "A right order", ["AA"], 1, mail=False),
    MessageCase("M01a", "Two different messages with the same number", ["AA", "AA"], 2, "SAME-NUMBER-OTHER-CONTENT", CLIENT, marked="same number"),
    MessageCase("M01b", "The same message again, only its sent time differs", ["AA", "AA"], 1, counted="duplicate", mail=False),
    MessageCase("M02a", "The first of two messages has no end mark", ["AA"], 1, "MESSAGE-CUT-OFF", UNKNOWN),
    MessageCase("M02b", "26 MB with a start mark and no end", [], 0, "MESSAGE-TOO-LARGE", CLIENT),
    MessageCase("M02c", "A start mark, then nothing for 30 seconds", [], 0, "MESSAGE-CUT-OFF", UNKNOWN),
    MessageCase("M03a", "Cut off after the first line", ["AA"], 1, "MESSAGE-NOT-USABLE", UNKNOWN, marked="can't be used"),
    MessageCase("M03b", "Cut off in the middle", ["AA"], 1, "MESSAGE-NOT-USABLE", UNKNOWN, marked="can't be used"),
    MessageCase("M03c", "No order line", ["AA"], 1, "MESSAGE-NOT-USABLE", CLIENT, marked="can't be used: no order line"),
    MessageCase("M03d", "No patient line", ["AA"], 1, "MESSAGE-NOT-USABLE", CLIENT, marked="can't be used: no patient line"),
    MessageCase("M03e", "Times written 2025-03-04 08:16", ["AA"], 1, "MESSAGE-NOT-USABLE", CLIENT, marked="can't be used: no time that can be read"),
    MessageCase("M03f", "No times at all", ["AA"], 1, "MESSAGE-NOT-USABLE", CLIENT, marked="can't be used: no time that can be read"),
    MessageCase("M04a", "A time in the year 2099", ["AA"], 1, "MESSAGE-TIME-FAR-OFF", CLIENT, marked="our time of receipt"),
    MessageCase("M04b", "A time in 1900", ["AA"], 1, "MESSAGE-TIME-FAR-OFF", CLIENT, marked="our time of receipt"),
    MessageCase("M05a", "Plain text, not HL7", ["AR"], 0, "MESSAGE-REFUSED", CLIENT, counted="refused"),
    MessageCase("M05b", "An empty message", ["AR"], 0, "MESSAGE-REFUSED", CLIENT, counted="refused"),
    MessageCase("M05c", "No message number", ["AR"], 0, "MESSAGE-REFUSED", CLIENT, counted="refused"),
    # Round 1 refused other separators on purpose. The second sealed set called that wrong (case M4), and round 3 changed it:
    # the message is read as its own first line says.
    MessageCase("M05d", "Other separators", ["AA"], 1, marked="other separators", counted="stored", mail=False),
    MessageCase("M06a", "A type we never planned for (ADT)", ["AA"], 1, counted="not watched", mail=False),
    MessageCase("M06b", "A version that does not exist (9.9)", ["AA"], 1, counted="not watched", mail=False),
    MessageCase("M06c", "No version", ["AA"], 1, counted="not watched", mail=False),
    MessageCase("M07", "One letter that can't be read", ["AA"], 1, marked="1 letter that can't be read", counted="unreadable letters", mail=False),
    MessageCase("M08", "A whole message over 5 MB", ["AR"], 0, "MESSAGE-TOO-LARGE", CLIENT, counted="refused"),
    MessageCase("M09", "Our database is down", ["AE"], 0, "DATABASE-DOWN", OURS),
]


@dataclass
class SettingsCase:
    id: str
    what: str
    answer: str
    side: str = ""
    reason: str = ""
    says: list[str] = field(default_factory=list)


SETTINGS_CASES = [
    SettingsCase("S00", "A good settings export", DONE),
    SettingsCase("S01", "Not a settings export", NOT_USABLE, FILE, "SETTINGS-NOT-AN-EXPORT"),
    SettingsCase("S02", "A settings export that was cut off", NOT_USABLE, FILE, "SETTINGS-CUT-OFF"),
    SettingsCase("S03", "An empty settings file", NOT_USABLE, FILE, "FILE-EMPTY"),
    SettingsCase("S04", "An export from a newer engine version than ours", QUESTION, OURS, "SETTINGS-NEWER-VERSION", says=["4.7.0"]),
    SettingsCase("S05", "A channel that needs a library we don't have", QUESTION, OURS, "SETTINGS-NEEDS-LIBRARY", says=["1 channel"]),
    SettingsCase("S06", "Passwords are still in the settings", NOT_USABLE, FILE, "SETTINGS-HOLD-PASSWORDS", says=["2 places", "delete"]),
    SettingsCase("S07", "An address with no stand-in", NOTES, FILE, "NOTE-CHANNEL-STOPPED", says=["no stand-in"]),
]

ALL = FILE_CASES + FAULT_CASES + MESSAGE_CASES + SETTINGS_CASES
