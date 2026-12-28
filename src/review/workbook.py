"""The exception workbook: six tabs an owner can filter, print and answer in."""
from __future__ import annotations

import math
from datetime import date, datetime
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.datavalidation import DataValidation

from . import charges, content
from .checks import e28_report_side, e29_billed_against_your_rule, rule_ids
from .findings import GROUPS, TOTALS, CheckResult, Finding, totals, xray_patients
from .model import MEDICARE, Month
from .prices import Prices, cents
from .settings import Settings

ANSWERS = ["Fixed", "Explained", "Not a mistake", "Still open"]
BOLD = Font(bold=True)
HEAD_FILL = PatternFill("solid", fgColor="D9D9D9")
BANNER_FILL = PatternFill("solid", fgColor="EDEDED")
THIN = Side(style="thin", color="999999")
BORDER = Border(left=THIN, right=THIN, top=THIN, bottom=THIN)
WRAP = Alignment(wrap_text=True, vertical="top")
CENTER = Alignment(horizontal="center", vertical="top")
MONEY = '"$"#,##0.00'
DAY = "yyyy-mm-dd"
LINE_PT = 15.0

FINDING_COLUMNS = [
    ("No.", 6), ("What happened", 46), ("Exam or trip", 13), ("Claim lines", 15), ("Date", 12), ("Home", 9), ("Exam type", 24), ("Payer", 16),
    ("Records that support it", 34), ("What is missing", 28), ("The rule in plain words", 52), ("Source", 36), ("How sure we are", 16),
    ("Which total", 22), ("Amount", 14), ("Who acts", 13), ("Next step", 52), ("Last day to bill Medicare", 14), ("Your answer", 15),
    ("Rule number", 10),      # the check's rule in the rulebook. It is the last column, so the columns before it keep their place
]


def _lines(value, width: float) -> int:
    if value is None or value == "":
        return 1
    if isinstance(value, (int, float, date)):
        return 1
    per_line = max(int(width * 1.15) - 1, 4)
    total = 0
    for part in str(value).split("\n"):
        # Words wrap whole, so a line holds a little less than its width.
        line, count = 0, 1
        for word in part.split(" "):
            need = len(word) + (1 if line else 0)
            if line + need > per_line and line:
                count += 1
                line = len(word)
            else:
                line += need
        total += count
    return total


def _banner(ws, text: str, columns: int, width: float) -> None:
    """The first row of every tab. `width` is the width of the columns it spans."""
    ws.cell(1, 1, text).font = Font(bold=True, size=12)
    ws.cell(1, 1).fill = BANNER_FILL
    ws.cell(1, 1).alignment = Alignment(vertical="center", wrap_text=True)
    ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=columns)
    ws.row_dimensions[1].height = 17 * _lines(text, width * 0.85) + 6


def _page(ws, header_row: int | None, pages_wide: int = 1) -> None:
    ws.page_setup.orientation = "landscape"
    ws.page_setup.paperSize = 1  # letter
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.page_setup.fitToWidth = pages_wide
    ws.page_setup.fitToHeight = 0
    ws.page_margins.left = ws.page_margins.right = 0.4
    ws.page_margins.top, ws.page_margins.bottom, ws.page_margins.footer = 0.5, 0.8, 0.35
    ws.oddFooter.center.text = f"{content.MADE_UP} - &A - page &P of &N"
    if header_row:
        ws.print_title_rows = f"1:{header_row}"


def _table(ws, header_row: int, columns: list[tuple[str, float]], rows: list[list], formats: dict[int, str] | None = None, filter_: bool = True) -> int:
    """Write a header and rows. Returns the last row used."""
    formats = formats or {}
    for c, (name, width) in enumerate(columns, 1):
        cell = ws.cell(header_row, c, name)
        cell.font, cell.fill, cell.border, cell.alignment = BOLD, HEAD_FILL, BORDER, Alignment(wrap_text=True, vertical="center")
        ws.column_dimensions[get_column_letter(c)].width = width
    ws.row_dimensions[header_row].height = LINE_PT * max(_lines(n, w) for n, w in columns) + 6
    r = header_row
    for row in rows:
        r += 1
        for c, value in enumerate(row, 1):
            cell = ws.cell(r, c, value)
            cell.alignment, cell.border = WRAP, BORDER
            if c in formats and isinstance(value, (int, float, date)):
                cell.number_format = formats[c]
            elif isinstance(value, int):
                cell.alignment = CENTER
        ws.row_dimensions[r].height = LINE_PT * max(_lines(v, columns[i][1]) for i, v in enumerate(row)) + 3
    ws.freeze_panes = ws.cell(header_row + 1, 1)
    if filter_ and rows:
        ws.auto_filter.ref = f"A{header_row}:{get_column_letter(len(columns))}{r}"
    return r


def _text_rows(ws, start: int, texts: list[tuple[str, bool]], columns: int, width: float) -> int:
    r = start
    for text, bold in texts:
        cell = ws.cell(r, 1, text)
        cell.alignment = WRAP
        if bold:
            cell.font = BOLD
        ws.merge_cells(start_row=r, start_column=1, end_row=r, end_column=columns)
        ws.row_dimensions[r].height = LINE_PT * _lines(text, width) + 3
        r += 1
    return r


def in_order(findings: list[Finding], first: str) -> list[Finding]:
    """The findings in the order the client asked for (the setting `first`). Only the list of the workbook is sorted.
    Each finding keeps its number, and the findings and the totals are the same in every order."""
    if first == "amount":
        return sorted(findings, key=lambda f: (f.amount is None, -(f.amount or 0), f.number))
    if first == "home":
        return sorted(findings, key=lambda f: (f.home, f.number))
    if first == "kind":
        return sorted(findings, key=lambda f: (f.exam_type, f.number))
    if first == "date":
        return sorted(findings, key=lambda f: (f.day is None, f.day.isoformat() if f.day else "", f.number))
    return list(findings)


def finding_row(f: Finding, rules: dict[str, str] | None = None) -> list:
    return [
        f.number, f.what, f.subject, "\n".join(f.claim_lines) if f.claim_lines else "None", f.day, f.home, f.exam_type, f.payer,
        f.supports, f.missing, f.rule, f.source, f.sure, f.total, f.amount if f.amount is not None else f.amount_note,
        f.who, f.next_step, f.last_day if f.last_day else "", "", (rules or {}).get(f.check, ""),
    ]


def records_rows(month: Month, prices: Prices) -> list[list]:
    rows = []
    for e in month.finished():
        order = month.order_for(e)
        kind = prices.kind(e.exam_done)
        reason = ("Yes" if order and order.reason.strip() else "No") if kind == "x-ray" else "Not needed"
        lines = month.lines_for_exam(e)
        invoiced = month.invoice_for(e) is not None
        to = sorted({c.payer for c in lines}) + (["The home"] if invoiced else [])
        cov = month.coverage_on(e.patient_number, e.exam_date)
        rows.append([
            e.exam_number, e.exam_date, e.home, prices.words(e.exam_done), cov.payer if cov else "Unknown",
            "Yes" if order else "No", reason, "Yes" if month.report_for(e) else "No", "Yes" if month.trip(e.trip_number) else "No",
            "Yes" if lines or invoiced else "No", ", ".join(to) if to else "Nobody",
        ])
    return rows


def trip_rows(month: Month, prices: Prices, findings: list[Finding]) -> list[list]:
    by_trip: dict[str, list[int]] = {}
    for f in findings:
        if f.subject.startswith("Trip "):
            by_trip.setdefault(f.subject[5:], []).append(f.number)
    numbers = [t.trip_number for t in month.trips]
    for c in month.claims:
        if c.is_trip_fee and c.trip_number not in numbers:
            numbers.append(c.trip_number)
    rows = []
    for number in sorted(numbers):
        t = month.trip(number)
        lines = month.trip_fee_lines(number)
        groups: dict[tuple, int] = {}
        for c in lines:
            k = (c.code, " ".join(m for m in c.modifiers), c.status)
            groups[k] = groups.get(k, 0) + 1
        billed = "; ".join(f"{n} x {code}{' ' + mods if mods else ''} ({status})" for (code, mods, status), n in sorted(groups.items())) or "No trip fee"
        medicare_billed = sum(prices.line_price(c) or 0 for c in lines if c.payer == MEDICARE and c.status == "paid")
        found = ", ".join(str(n) for n in sorted(by_trip.get(number, [])))
        if t is None:
            rows.append([number, lines[0].service_date if lines else "", "", "No trip record", "", billed, "No trip record", "No trip record", found])
            continue
        patients = xray_patients(month, prices, number)
        n = len(patients)
        billable = [p for p in patients if not month.on_skilled_stay(p, t.trip_date)]
        on_stay = n - len(billable)
        if n == 0:
            fits, fit_amount = "No trip fee", 0.0
        else:
            code, mods = prices.trip_code(n)
            fits = f"{len(billable)} x {code}{' ' + ' '.join(mods) if mods else ''} at ${prices.at(t).trip_share(n):,.2f} each" if billable else "No trip fee on a bill to a payer"
            if on_stay:
                fits += f"; {on_stay} on a skilled stay: the home pays"
            medicare = [p for p in billable if (month.coverage_on(p, t.trip_date) or None) and month.coverage_on(p, t.trip_date).payer == MEDICARE]
            fit_amount = prices.at(t).trip_share(n) * len(medicare)
        rows.append([number, t.trip_date, t.home, "; ".join(t.equipment), n, billed, fits, cents(medicare_billed - fit_amount), found])
    return rows


def charges_tab(wb, banner: str, month: Month, prices: Prices) -> None:
    """Your price list: the codes whose charge was below Medicare's price. Its amounts are in none of the three totals."""
    rows, read = charges.below_price(month, prices)
    ws = wb.create_sheet(charges.TITLE)
    cols = [("Code", 9), ("In plain words", 34), ("Where", 26), ("Paid Medicare lines below the price", 14), ("Lowest charge", 12), ("Highest charge", 12), ("Medicare's price", 20),
            ("Left out in this month", 14), ("Bill lines", 50)]
    _banner(ws, banner, len(cols), sum(w for _, w in cols))
    total = cents(sum(x.difference for x in rows))
    text = (f"{charges.RULE} ({charges.SOURCE}; rule {charges.RULE_ID} of the rulebook). We read {read:,} paid Medicare line{'s' if read != 1 else ''} with a charge. "
            + (f"{len(rows)} code{'s' if len(rows) != 1 else ''} had a charge below Medicare's price: ${total:,.2f} in this month. " if rows else charges.NONE_BELOW + " ")
            + charges.MEANS + " These amounts are in none of the three totals.")
    ws.cell(2, 1, text).alignment = WRAP
    ws.merge_cells(start_row=2, start_column=1, end_row=2, end_column=len(cols))
    ws.row_dimensions[2].height = LINE_PT * (_lines(text, sum(w for _, w in cols)) + 1)
    _table(ws, 4, cols, [[x.code, x.plain_words, x.where, x.lines, x.lowest, x.highest, x.price_low if x.price_low == x.price_high else x.price_text, x.difference, ", ".join(x.refs)] for x in rows],
           {5: MONEY, 6: MONEY, 7: MONEY, 8: MONEY})
    _page(ws, 4)


def run_tab(wb, banner: str, run_notes: dict) -> None:
    """The first tab of a client's run: the answer of the file check, every note, and every question with its answer."""
    ws = wb.create_sheet("This run", 0)
    widths = [26, 22, 18, 78, 40]
    for i, w in enumerate(widths, 1):
        ws.column_dimensions[get_column_letter(i)].width = w
    _banner(ws, banner, 5, sum(widths))
    r = _text_rows(ws, 3, [
        (f"The file check: {run_notes['answer']}.", True),
        (run_notes["line"], False),
    ] + [(run_notes["agreed"], False)] * bool(run_notes.get("agreed")) + [
        ("", False),
        ("Notes and answers", True),
    ], 5, sum(widths))
    rows = [[n["kind"], n["file"], n["column"], n["text"], n["answer"]] for n in run_notes["notes"]] or [["", "", "", "Everything was used as it came. There is nothing to note.", ""]]
    _table(ws, r, [("What", widths[0]), ("File", widths[1]), ("Column", widths[2]), ("In plain words", widths[3]), ("Answer, who gave it and when", widths[4])], rows, filter_=False)
    _page(ws, None)


def rules_tab(wb, banner: str, done) -> None:
    """Your rules: each rule of the client in the client's own words, and what it did in this month. Nothing is left out silently."""
    ws = wb.create_sheet("Your rules")
    cols = [("Line", 6), ("Rule", 14), ("What", 9), ("Value", 22), ("Your reason", 44), ("Who said it", 18), ("When", 12), ("Finished exams this month", 12), ("Findings taken out", 12), ("In plain words", 70)]
    _banner(ws, banner, len(cols), sum(w for _, w in cols))
    text = ("These are the rules you gave us. A rule takes findings out of the list. It takes no record out, and it never hides a finding that an earlier report showed. "
            "The file is rules.csv in your folder with us.")
    ws.cell(2, 1, text).alignment = WRAP
    ws.merge_cells(start_row=2, start_column=1, end_row=2, end_column=len(cols))
    ws.row_dimensions[2].height = LINE_PT * (_lines(text, sum(w for _, w in cols)) + 1)
    rows = [[r.line, r.rule, r.what, r.value, r.why, r.who, r.when, len(done.exams.get(r.line, [])), done.out.get(r.line, 0), done.sentence(r)] for r in done.rules]
    last = _table(ws, 4, cols, rows)
    if done.kept:
        r = _text_rows(ws, last + 2, [("Findings that stay in the list against a rule, because an earlier report showed them", True)]
                       + [(f"Finding {f.number}, {f.subject}: rule in line {rule.line}. {rule.said}", False) for f, rule in done.kept], len(cols), sum(w for _, w in cols))
    _page(ws, 4)


def build_workbook(path: Path, month: Month, prices: Prices, settings: Settings, results: list[CheckResult], findings: list[Finding], footer: str | None = None, run_notes: dict | None = None,
                   client_rules=None) -> None:
    wb = Workbook()
    t = totals(findings)
    banner = f"{content.MADE_UP}. {settings.company}, {settings.state}, {settings.month}. Every record here is made up."

    # ---- 1. Start here ----------------------------------------------------
    ws = wb.active
    ws.title = "Start here"
    widths = [46, 16, 11, 16, 62]
    for i, w in enumerate(widths, 1):
        ws.column_dimensions[get_column_letter(i)].width = w
    full = sum(widths)
    _banner(ws, banner, 5, full)
    r = _text_rows(ws, 3, [
        ("Sample billing review", True),
        (f"{settings.company}, {settings.state}. Exams of {settings.month}. Claims through {settings.claims_through}.", False),
        (content.result_sentence(len(month.finished()) - (len(client_rules.left_out) if client_rules else 0), len(findings)), True),
        ("A finding is one thing to look at. It is not proof of a mistake.", False),
    ] + [(line, False) for line in (client_rules.sentences() if client_rules else [])] + [
        ("", False),
        ("How to read this workbook", True),
        ("Findings: one row for each finding. Filter it, print it, and write your answer in the last column.", False),
        ("Records on file: one row for each finished exam. It shows which papers are on file.", False),
        ("Trips: one row for each trip. It shows what was billed and what fits the trip record.", False),
        ("What we checked: each check, how many records it read, and what we couldn't check.", False),
        ("Prices used: Medicare's public prices behind every amount.", False),
        ("", False),
        ("The three totals", True),
    ], 5, full)
    for c, name in enumerate(["Total", "Amount", "Findings", "With no public price", "What it means"], 1):
        cell = ws.cell(r, c, name)
        cell.font, cell.fill, cell.border, cell.alignment = BOLD, HEAD_FILL, BORDER, Alignment(wrap_text=True, vertical="center")
    ws.row_dimensions[r].height = 2 * LINE_PT + 4
    for label in TOTALS:
        r += 1
        for c, v in enumerate([label, t[label]["amount"], t[label]["findings"], t[label]["without_amount"], content.TOTAL_MEANS[label]], 1):
            cell = ws.cell(r, c, v)
            cell.alignment, cell.border = WRAP, BORDER
        ws.cell(r, 2).number_format = MONEY
        ws.row_dimensions[r].height = LINE_PT + 3
    no_total = sum(1 for f in findings if f.total not in TOTALS)
    r = _text_rows(ws, r + 1, [
        (content.NEVER_ADD + (f" {no_total} findings have no amount and are in no total." if no_total else ""), False),
        (content.PRICE_NOTE, False),
        (content.OTHER_PAYERS, False),
        ("", False),
        ("The five questions each finding answers", True),
        ("1. What happened? See the column \"What happened\".", False),
        ("2. Which records support it? See \"Records that support it\".", False),
        ("3. What is missing? See \"What is missing\".", False),
        ("4. Which rule applies? See \"The rule in plain words\" and \"Source\".", False),
        ("5. How sure are we? See \"How sure we are\": \"Clear from the records\" or \"A person should check\".", False),
        ("", False),
        ("Words used in the files", True),
        ("Set-up fee: Medicare's fee for setting up the portable x-ray machine, once for each x-ray exam (code Q0092).", False),
        ("Trip fee: Medicare's fee for taking the x-ray machine to the patients. Code R0070 is a trip for one patient. Code R0075 is a shared trip. It carries the patient count: UN is 2, UP is 3, UQ is 4, UR is 5, US is 6 or more.", False),
        ("TC: a mark on a bill line that says \"scan only\". The reading is billed by the group that read the exam.", False),
        ("Covered skilled stay: days in the nursing home that Medicare Part A pays the home for. The home's payment includes the scan.", False),
        ("", False),
        (content.LEGAL, False),
        (content.PLANTED, True),
    ] + ([("", False), (footer, False)] if footer else []), 5, full)
    _page(ws, None)
    ws.page_setup.fitToHeight = 1

    # ---- 2. Findings ------------------------------------------------------
    rules = rule_ids()
    ws = wb.create_sheet("Findings")
    _banner(ws, banner + " Groups: " + "; ".join(f"{g}. {n}" for g, n in GROUPS.items()) + ".", len(FINDING_COLUMNS), 150)
    last = _table(ws, 3, FINDING_COLUMNS, [finding_row(f, rules) for f in in_order(findings, getattr(settings, "first", ""))], {5: DAY, 15: MONEY, 18: DAY})
    if findings:
        dv = DataValidation(type="list", formula1='"' + ",".join(ANSWERS) + '"', allow_blank=True, showDropDown=False)
        dv.error, dv.errorTitle = "Choose one: " + ", ".join(ANSWERS) + ".", "Your answer"
        ws.add_data_validation(dv)
        dv.add(f"S4:S{last}")
    _page(ws, 3, pages_wide=2)

    # ---- 3. Records on file -------------------------------------------------
    ws = wb.create_sheet("Records on file")
    cols = [("Exam", 10), ("Date", 12), ("Home", 9), ("Exam type", 32), ("Payer", 20), ("Order", 9), ("Reason on the order (x-rays)", 16), ("Signed report", 10), ("Trip record", 9), ("Bill", 8), ("Billed to", 22)]
    _banner(ws, banner + " One row for each finished exam. Yes: on file. No: not on file. Not needed: this exam doesn't need it.", len(cols), sum(w for _, w in cols))
    _table(ws, 3, cols, records_rows(month, prices), {2: DAY})
    _page(ws, 3)

    # ---- 4. Trips -----------------------------------------------------------
    ws = wb.create_sheet("Trips")
    cols = [("Trip", 8), ("Date", 12), ("Home", 9), ("Equipment brought", 14), ("X-ray patients", 9), ("Trip fee lines that were billed", 34), ("What fits the trip record", 46), ("Billed less what fits, Medicare lines", 16), ("Finding No.", 9)]
    _banner(ws, banner + " R0070: trip fee, one patient. R0075: shared trip, with UN for 2 patients, UP 3, UQ 4, UR 5, US 6 or more.", len(cols), sum(w for _, w in cols))
    _table(ws, 3, cols, trip_rows(month, prices, findings), {2: DAY, 8: MONEY})
    _page(ws, 3)

    # ---- 5. What we checked ---------------------------------------------------
    ws = wb.create_sheet("What we checked")
    cols = [("Check", 8), ("Group", 30), ("What it looks for", 60), ("Records read", 10), ("What a record is", 36), ("Findings", 10), ("Rule number", 10)]
    _banner(ws, banner, len(cols), sum(w for _, w in cols))
    last = _table(ws, 3, cols, [[r_.check, f"{r_.group}. {GROUPS[r_.group]}", r_.title, r_.records_read, r_.unit, len(r_.findings), rules.get(r_.check, "")] for r_ in results])
    r = last + 2
    for c, name in enumerate(["", "What we couldn't check", "Why"], 1):
        cell = ws.cell(r, c, name)
        cell.font, cell.fill, cell.border = BOLD, HEAD_FILL, BORDER
    could_not = list(content.COULD_NOT_CHECK)
    if not month.has_charges:
        could_not.append(charges.NO_COLUMN)
    if not month.has_report_side:
        could_not.append(e28_report_side.NO_COLUMN)
    if not any(r.rule == "never-billed" for r in month.client_rules):
        could_not.append(e29_billed_against_your_rule.NO_RULE)
    for name, why in could_not:
        r += 1
        for c, v in enumerate(["", name, why], 1):
            cell = ws.cell(r, c, v)
            cell.alignment, cell.border = WRAP, BORDER
        ws.row_dimensions[r].height = LINE_PT * max(_lines(name, 30), _lines(why, 60)) + 3
    _page(ws, 3)

    # ---- 6. Prices used ---------------------------------------------------------
    ws = wb.create_sheet("Prices used")
    cols = [("Code", 9), ("In plain words", 40), ("Kind", 12), ("Whole exam", 12), ("Scan only", 12), ("Reading only", 12), ("Fee", 12), ("Note", 62)]
    tables = prices.tables()
    if not tables:
        _banner(ws, banner, len(cols), sum(w for _, w in cols))
        ws.cell(2, 1, "Source: CMS Physician Fee Schedule, 2026, Florida locality 99 (outside the Miami and Fort Lauderdale areas). Read on 22 December 2026. Only traditional Medicare has a public price.").alignment = WRAP
        ws.merge_cells(start_row=2, start_column=1, end_row=2, end_column=len(cols))
        ws.row_dimensions[2].height = LINE_PT * 2
        _table(ws, 4, cols, [[p.code, p.plain_words, p.kind, p.whole_exam, p.scan_only, p.reading_only, p.fee, p.note] for p in prices.rows], {4: MONEY, 5: MONEY, 6: MONEY, 7: MONEY})
        _page(ws, 4)
    else:
        # Medicare has more than one price inside a state, and a price can change inside a year. Every list that was used is shown.
        cols = [("Where", 30), ("Days of this month", 24)] + cols
        _banner(ws, banner, len(cols), sum(w for _, w in cols))
        areas = {(t.state, t.area): t for t in tables}
        said = "; ".join(f"{t.state}, {t.area_name} (area {t.area}: {t.counties}), {t.homes} home{'s' if t.homes != 1 else ''}" for t in areas.values())
        sources = " ".join(dict.fromkeys(t.source if t.source.endswith(".") else t.source + "." for t in areas.values()))
        text = (f"Medicare's price goes by the place where the exam was done and by its day. Used in this review: {said}. Source: {sources} Only traditional Medicare has a public price.")
        ws.cell(2, 1, text).alignment = WRAP
        ws.merge_cells(start_row=2, start_column=1, end_row=2, end_column=len(cols))
        ws.row_dimensions[2].height = LINE_PT * (_lines(text, sum(w for _, w in cols)) + 1)
        rows = []
        for t in tables:
            where = f"{t.state}, {t.area_name}" if t.area_name.casefold() != t.state.casefold() else t.state
            days = t.first.isoformat() if t.first == t.last else f"{t.first.isoformat()} to {t.last.isoformat()}"
            rows += [[where, days, p.code, p.plain_words, p.kind, p.whole_exam, p.scan_only, p.reading_only, p.fee, p.note] for p in t.prices.rows]
        _table(ws, 4, cols, rows, {6: MONEY, 7: MONEY, 8: MONEY, 9: MONEY})
        _page(ws, 4)

    if month.has_charges:
        charges_tab(wb, banner, month, prices)

    if client_rules is not None and client_rules.rules:
        rules_tab(wb, banner, client_rules)

    if run_notes is not None:
        run_tab(wb, banner, run_notes)

    # No cell of ours is a formula. A text from the client's files that starts with "=" stays a text, and is never run.
    for ws in wb.worksheets:
        for row in ws.iter_rows():
            for cell in row:
                if cell.data_type == "f":
                    cell.data_type = "s"
    wb.properties.creator = "Billing review sample"
    wb.properties.created = wb.properties.modified = datetime(2026, 12, 23)
    path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(path)
