"""Do the seven files fit together? Made-up data in every test.

The file check of round 1 compared claims with exams only. A column that was emptied, moved down one
row or sorted by itself in another file went through, and the review gave untrue findings with no
word. This module looks at every link between the files:

    LINK    a number that two files share is looked up in the other file
    AGREE   for one exam, the files say the same patient, day, trip, home, payer, side and exam
    EMPTY   a column is not empty more often than it is in a good month

`measure(rows)` counts. It judges nothing. `questions(rows)` compares the counts with LIMITS.

Every limit is set from what good months show, not from a guess. LIMITS holds, beside each limit, the
range that scripts/measure_good_months.py measured on 25 December 2026 over 64 good months: 32 months
with no planted mistake and 32 months with the sample's 47 planted mistakes. A test measures again and
fails when a good month falls outside the range written here (tests/test_bad_data_together.py).

A share under its limit is a question, never a stop: it may be true. The question names both files,
the column and the counts. It holds no value from a cell.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date

FEES = ("R0070", "R0075", "Q0092")     # trip and set-up fees: a claim line for one of these names a trip, and often no exam


def loose(v: str) -> str:
    """A number as it reads when zeros at the front, capitals, spaces and dashes are left out."""
    return re.sub(r"(?<!\d)0+(?=\d)", "", re.sub(r"[\s\-_./]", "", v.upper()))


def sides_of(modifiers: str) -> set[str]:
    return {m for m in re.split(r"[^A-Za-z0-9]+", modifiers.upper()) if m in ("LT", "RT")}


@dataclass
class Count:
    hit: int
    of: int
    loose_hit: int = -1          # for a link: the hits when both sides are read loosely. -1 when not counted

    @property
    def share(self) -> float:
        return self.hit / self.of if self.of else 1.0


# name -> (kind, the file asked about, its column, the other file, the words for the question)
FACTS: dict[str, tuple[str, str, str, str, str]] = {
    # ---- LINK: is the number found in the other file?
    "exams.order_number in orders": ("LINK", "exams", "order_number", "orders", "finished exams name an order that orders.csv has"),
    "exams in orders.exam_number": ("LINK", "orders", "exam_number", "exams", "finished exams are named by an order in orders.csv"),
    "orders.exam_number in exams": ("LINK", "orders", "exam_number", "exams", "orders that name an exam name one that exams.csv has"),
    "exams.trip_number in trips": ("LINK", "exams", "trip_number", "trips", "finished exams name a trip that trips.csv has"),
    "trips in exams.trip_number": ("LINK", "trips", "trip_number", "exams", "trips are named by an exam in exams.csv"),
    "reports.exam_number in exams": ("LINK", "reports", "exam_number", "exams", "reports name an exam that exams.csv has"),
    "exams in reports.exam_number": ("LINK", "reports", "exam_number", "exams", "finished exams have a report in reports.csv"),
    "exams.patient_number in coverage": ("LINK", "exams", "patient_number", "coverage", "finished exams name a patient that coverage.csv has"),
    "coverage.patient_number in exams": ("LINK", "coverage", "patient_number", "exams", "patients in coverage.csv have an exam in exams.csv"),
    "claims.trip_number in trips": ("LINK", "claims", "trip_number", "trips", "claim lines that name a trip name one that trips.csv has"),
    "claims.patient_number in exams": ("LINK", "claims", "patient_number", "exams", "claim lines name a patient that exams.csv has"),
    "claims.patient_number in coverage": ("LINK", "claims", "patient_number", "coverage", "claim lines name a patient that coverage.csv has"),
    "home_invoices.exam_number in exams": ("LINK", "home_invoices", "exam_number", "exams", "invoice lines name an exam that exams.csv has"),
    "home_invoices.home in exams": ("LINK", "home_invoices", "home", "exams", "invoice lines name a home that exams.csv has"),
    "exams.home in trips": ("LINK", "exams", "home", "trips", "exams name a home that trips.csv has"),
    "claims lines that name an exam": ("LINK", "claims", "exam_number", "exams", "claim lines that are not a trip fee or a set-up fee name an exam"),
    # ---- AGREE: the same exam, the same facts
    "patient: claims and exams": ("AGREE", "claims", "patient_number", "exams", "claim lines have the patient that exams.csv has for the exam"),
    "day: claims and exams": ("AGREE", "claims", "service_date", "exams", "claim lines have the day that exams.csv has for the exam"),
    "trip: claims and exams": ("AGREE", "claims", "trip_number", "exams", "claim lines have the trip that exams.csv has for the exam"),
    "day: claims and trips": ("AGREE", "claims", "service_date", "trips", "claim lines have the day that trips.csv has for the trip"),
    "home: exams and trips": ("AGREE", "exams", "home", "trips", "exams have the home that trips.csv has for the trip"),
    "day: exams and trips": ("AGREE", "exams", "exam_date", "trips", "exams have the day that trips.csv has for the trip"),
    "home: invoices and exams": ("AGREE", "home_invoices", "home", "exams", "invoice lines have the home that exams.csv has for the exam"),
    "day: invoices after exams": ("AGREE", "home_invoices", "invoice_date", "exams", "invoice lines are dated on or after the exam's day"),
    "order: exams and orders": ("AGREE", "exams", "order_number", "orders", "exams and orders name each other"),
    "day: orders before exams": ("AGREE", "orders", "order_date", "exams", "orders are dated on or before the exam's day"),
    "day: reports after exams": ("AGREE", "reports", "date_signed", "exams", "reports are signed on or after the exam's day"),
    "exam: orders and exams": ("AGREE", "orders", "exam_ordered", "exams", "orders ask for the exam that exams.csv says was done"),
    "side: orders and exams": ("AGREE", "orders", "side", "exams", "orders have the side that exams.csv has"),
    "side: claims and exams": ("AGREE", "claims", "modifiers", "exams", "claim lines with a side have the side that exams.csv has"),
    "code: claims and exams": ("AGREE", "claims", "code", "exams", "billed exams have a claim line with the code that exams.csv says was done"),
    "payer: claims and coverage": ("AGREE", "claims", "payer", "coverage", "claim lines have a payer that coverage.csv has for the patient"),
    "day: exams inside coverage": ("AGREE", "coverage", "start", "exams", "finished exams fall inside a coverage of their patient"),
    "day: coverage start before end": ("AGREE", "coverage", "end", "coverage", "coverage rows end on or after their start"),
    "day: skilled stay inside coverage": ("AGREE", "coverage", "skilled_stay_start", "coverage", "skilled stays start on or after the coverage's start and end on or after their own start"),
    "line: claims count up": ("AGREE", "claims", "line", "claims", "claims number their lines 1, 2, 3 with no gap"),
    "units: one for an exam": ("AGREE", "claims", "units", "claims", "claim lines have 1 unit"),
    "status and amount: claims": ("AGREE", "claims", "status", "claims", "paid lines have an amount and denied lines have none"),
    "images: exams and codes": ("AGREE", "exams", "images_taken", "exams", "exams of one code have the usual number of images for that code"),
    "equipment: trips and exams": ("AGREE", "trips", "equipment", "exams", "trips carry the equipment that most trips with such exams carry"),
    "supplier: claims and codes": ("AGREE", "claims", "supplier_number", "claims", "claim lines of one code have the supplier number that most lines of that code have"),
    "reading group: one a home": ("AGREE", "reports", "reading_group", "reports", "reports have the reading group that the month's reports mostly have"),
    "amount: claims and codes": ("AGREE", "claims", "allowed_amount", "claims", "paid lines of one code and modifier have the amount that most such lines have"),
    "practitioner and reason: orders": ("AGREE", "orders", "reason", "orders", "orders have a reason"),
    "status: reports and exams": ("AGREE", "exams", "status", "reports", "reports are for an exam that exams.csv calls finished"),
    "status: orders and exams": ("AGREE", "orders", "order_status", "exams", "orders are cancelled when their exam is cancelled, and only then"),
    "day: orders close to exams": ("AGREE", "orders", "order_date", "exams", "orders are dated at most 7 days before the exam's day"),
}


def _most(pairs) -> tuple[int, int]:
    """Of (group, value) pairs: how many have the value that is the most common one of their group."""
    by: dict = {}
    for g, v in pairs:
        by.setdefault(g, {}).setdefault(v, 0)
        by[g][v] += 1
    return sum(max(vals.values()) for vals in by.values()), sum(sum(vals.values()) for vals in by.values())


def measure(r: dict[str, list[dict]], price_group=None) -> dict[str, Count]:
    """Count every fact of FACTS on one month. Rows are the file check's clean rows: every value is text, a day is 2026-10-01.

    `price_group(home, day)`: Medicare has more than one price inside a state, and a price can change inside a month.
    With it, the amounts of one code are compared inside one price area and one run of days with one price.
    Without it, the whole month is one group, as it is for a company whose homes are all in one price area."""
    out: dict[str, Count] = {}
    orders, exams, trips, reports, coverage, claims, invoices = (r[n] for n in ("orders", "exams", "trips", "reports", "coverage", "claims", "home_invoices"))
    ex = {e["exam_number"]: e for e in exams}
    fin = [e for e in exams if e["status"] == "finished"]
    od = {o["order_number"]: o for o in orders}
    tr = {t["trip_number"]: t for t in trips}
    rp = {x["exam_number"]: x for x in reports}
    cov: dict[str, list[dict]] = {}
    for x in coverage:
        cov.setdefault(x["patient_number"], []).append(x)

    def link(name: str, vals, target) -> None:
        vals, target = [v for v in vals], set(target)
        lt = {loose(t) for t in target}
        out[name] = Count(sum(1 for v in vals if v in target), len(vals), sum(1 for v in vals if loose(v) in lt))

    def agree(name: str, oks) -> None:
        oks = list(oks)
        out[name] = Count(sum(1 for ok in oks if ok), len(oks))

    link("exams.order_number in orders", (e["order_number"] for e in fin), od)
    link("exams in orders.exam_number", (e["exam_number"] for e in fin), (o["exam_number"] for o in orders))
    link("orders.exam_number in exams", (o["exam_number"] for o in orders if o["exam_number"]), ex)
    link("exams.trip_number in trips", (e["trip_number"] for e in fin), tr)
    link("trips in exams.trip_number", tr, (e["trip_number"] for e in exams))
    link("reports.exam_number in exams", (x["exam_number"] for x in reports), ex)
    link("exams in reports.exam_number", (e["exam_number"] for e in fin), rp)
    link("exams.patient_number in coverage", (e["patient_number"] for e in fin), cov)
    link("coverage.patient_number in exams", cov, (e["patient_number"] for e in exams))
    link("claims.trip_number in trips", (c["trip_number"] for c in claims if c["trip_number"]), tr)
    link("claims.patient_number in exams", (c["patient_number"] for c in claims), (e["patient_number"] for e in exams))
    link("claims.patient_number in coverage", (c["patient_number"] for c in claims), cov)
    link("home_invoices.exam_number in exams", (x["exam_number"] for x in invoices), ex)
    link("home_invoices.home in exams", (x["home"] for x in invoices), (e["home"] for e in exams))
    link("exams.home in trips", (e["home"] for e in exams), (t["home"] for t in trips))
    work = [c for c in claims if c["code"] not in FEES]
    agree("claims lines that name an exam", (bool(c["exam_number"]) for c in work))

    named = [(c, ex[c["exam_number"]]) for c in claims if c["exam_number"] in ex]
    agree("patient: claims and exams", (c["patient_number"] == e["patient_number"] for c, e in named))
    agree("day: claims and exams", (c["service_date"] == e["exam_date"] for c, e in named))
    agree("trip: claims and exams", (c["trip_number"] == e["trip_number"] for c, e in named if c["trip_number"]))
    agree("day: claims and trips", (c["service_date"] == tr[c["trip_number"]]["trip_date"] for c in claims if c["trip_number"] in tr))
    on_trip = [(e, tr[e["trip_number"]]) for e in exams if e["trip_number"] in tr]
    agree("home: exams and trips", (e["home"] == t["home"] for e, t in on_trip))
    agree("day: exams and trips", (e["exam_date"] == t["trip_date"] for e, t in on_trip))
    inv = [(x, ex[x["exam_number"]]) for x in invoices if x["exam_number"] in ex]
    agree("home: invoices and exams", (x["home"] == e["home"] for x, e in inv))
    agree("day: invoices after exams", (bool(x["invoice_date"]) and x["invoice_date"] >= e["exam_date"] for x, e in inv))
    agree("order: exams and orders", (ex[o["exam_number"]]["order_number"] == o["order_number"] for o in orders if o["exam_number"] in ex and o["order_status"] not in ("replaced", "cancelled")))
    ordered = [(od[e["order_number"]], e) for e in fin if e["order_number"] in od]
    agree("day: orders before exams", (bool(o["order_date"]) and o["order_date"] <= e["exam_date"] for o, e in ordered))
    agree("day: reports after exams", (bool(rp[e["exam_number"]]["date_signed"]) and rp[e["exam_number"]]["date_signed"] >= e["exam_date"] for e in fin if e["exam_number"] in rp))
    agree("exam: orders and exams", (o["exam_ordered"][:4] == e["exam_done"][:4] for o, e in ordered))
    agree("side: orders and exams", (o["side"] == e["side"] for o, e in ordered))
    agree("side: claims and exams", (e["side"] in sides_of(c["modifiers"]) or e["side"] == "both" for c, e in named if sides_of(c["modifiers"])))
    codes: dict[str, set] = {}
    for c, e in named:
        codes.setdefault(e["exam_number"], set()).add(c["code"])
    agree("code: claims and exams", (ex[k]["exam_done"] in v for k, v in codes.items() if v - set(FEES)))

    def covered(patient: str, day: str, payer: str | None = None) -> bool:
        return any(x["start"] and x["start"] <= day and (not x["end"] or day <= x["end"]) and (payer is None or x["payer"] == payer) for x in cov.get(patient, []))

    agree("payer: claims and coverage", (any(x["payer"] == c["payer"] for x in cov[c["patient_number"]]) for c in claims if c["patient_number"] in cov))
    agree("day: exams inside coverage", (covered(e["patient_number"], e["exam_date"]) for e in fin if e["patient_number"] in cov and e["exam_date"]))
    agree("day: coverage start before end", (bool(x["start"]) and x["start"] <= x["end"] for x in coverage if x["end"]))
    agree("day: skilled stay inside coverage", (x["start"] <= x["skilled_stay_start"] <= (x["skilled_stay_end"] or "9") for x in coverage if x["skilled_stay_start"] or x["skilled_stay_end"]))
    by_claim: dict[str, list[str]] = {}
    for c in claims:
        by_claim.setdefault(c["claim_number"], []).append(c["line"])
    agree("line: claims count up", (sorted(v, key=lambda x: (len(x), x)) == [str(i) for i in range(1, len(v) + 1)] for v in by_claim.values()))
    agree("units: one for an exam", (c["units"] == "1" for c in claims))
    agree("status and amount: claims", ((c["status"] == "paid") == (c["allowed_amount"] not in ("", "0", "0.0", "0.00")) for c in claims))
    out["images: exams and codes"] = Count(*_most((e["exam_done"], e["images_taken"]) for e in fin))
    kinds: dict[str, set] = {}
    for e in fin:
        kinds.setdefault(e["trip_number"], set()).add(e["exam_done"][:2])
    out["equipment: trips and exams"] = Count(*_most((tuple(sorted(kinds[t["trip_number"]])), t["equipment"]) for t in trips if t["trip_number"] in kinds))
    out["supplier: claims and codes"] = Count(*_most((c["code"], c["supplier_number"]) for c in claims))
    out["reading group: one a home"] = Count(*_most(("all", x["reading_group"]) for x in reports))
    def where(c: dict):
        if price_group is None:
            return ""
        home = (ex.get(c["exam_number"]) or {}).get("home") or (tr.get(c["trip_number"]) or {}).get("home") or ""
        return price_group(home, c["service_date"])

    out["amount: claims and codes"] = Count(*_most(((c["code"], c["modifiers"], c["payer"], where(c)), c["allowed_amount"]) for c in claims if c["status"] == "paid"))
    agree("practitioner and reason: orders", (bool(o["reason"]) for o in orders if o["order_status"] not in ("cancelled",)))
    agree("status: reports and exams", (ex[x["exam_number"]]["status"] == "finished" for x in reports if x["exam_number"] in ex))
    agree("status: orders and exams", ((o["order_status"] == "cancelled") == (ex[o["exam_number"]]["status"] == "cancelled") for o in orders if o["exam_number"] in ex))
    agree("day: orders close to exams", (bool(o["order_date"]) and bool(e["exam_date"]) and 0 <= (date.fromisoformat(e["exam_date"]) - date.fromisoformat(o["order_date"])).days <= 7 for o, e in ordered))
    return out


def empties(r: dict[str, list[dict]]) -> dict[tuple[str, str], Count]:
    """For every column: how many rows are empty. `hit` is the number of rows that are filled in."""
    # An optional column (claims.charged_amount, reports.side) has no measured range: a client may fill it or leave it empty.
    from .reader_csv import OPTIONAL
    return {(name, col): Count(sum(1 for x in rows if x[col].strip()), len(rows)) for name, rows in r.items() for col in (rows[0] if rows else {}) if col not in OPTIONAL.get(name, [])}


# ---------------------------------------------------------------- the limits, each beside its measured range
# Measured by scripts/measure_good_months.py on 25 December 2026: 32 clean months (seeds 1 to 38) and 32 planted
# months (seeds 1 to 147). All of them come from one generator, so the ranges are narrow. A real client's months
# will spread wider: measure again with their good months before trusting a limit.
MARGIN = 0.05        # a limit lies this far outside the measured range, or the width of the range if that is more

# fact -> (the lowest share in a good month, the highest). The limit is the lowest less the margin.
MEASURED: dict[str, tuple[float, float]] = {
    "exams.order_number in orders": (0.989, 1.000),
    "exams in orders.exam_number": (0.989, 1.000),
    "orders.exam_number in exams": (1.000, 1.000),
    "exams.trip_number in trips": (0.994, 1.000),
    "trips in exams.trip_number": (1.000, 1.000),
    "reports.exam_number in exams": (1.000, 1.000),
    "exams in reports.exam_number": (0.983, 1.000),
    "exams.patient_number in coverage": (1.000, 1.000),
    "coverage.patient_number in exams": (0.731, 0.865),
    "claims.trip_number in trips": (0.986, 1.000),
    "claims.patient_number in exams": (1.000, 1.000),
    "claims.patient_number in coverage": (1.000, 1.000),
    "home_invoices.exam_number in exams": (1.000, 1.000),
    "home_invoices.home in exams": (1.000, 1.000),
    "exams.home in trips": (1.000, 1.000),
    "claims lines that name an exam": (1.000, 1.000),
    "patient: claims and exams": (1.000, 1.000),
    "day: claims and exams": (1.000, 1.000),
    "trip: claims and exams": (1.000, 1.000),
    "day: claims and trips": (1.000, 1.000),
    "home: exams and trips": (1.000, 1.000),
    "day: exams and trips": (1.000, 1.000),
    "home: invoices and exams": (1.000, 1.000),
    "day: invoices after exams": (1.000, 1.000),
    "order: exams and orders": (1.000, 1.000),
    "day: orders before exams": (0.994, 1.000),
    "day: reports after exams": (1.000, 1.000),
    "exam: orders and exams": (1.000, 1.000),
    "side: orders and exams": (1.000, 1.000),
    "side: claims and exams": (0.978, 1.000),
    "code: claims and exams": (0.959, 1.000),
    "payer: claims and coverage": (1.000, 1.000),
    "day: exams inside coverage": (1.000, 1.000),
    "day: coverage start before end": (1.000, 1.000),
    "day: skilled stay inside coverage": (1.000, 1.000),
    "line: claims count up": (1.000, 1.000),
    "units: one for an exam": (0.997, 0.997),
    "status and amount: claims": (1.000, 1.000),
    "images: exams and codes": (0.722, 0.789),
    "equipment: trips and exams": (0.918, 0.919),
    "supplier: claims and codes": (0.991, 1.000),
    "reading group: one a home": (1.000, 1.000),
    "amount: claims and codes": (0.994, 0.997),
    "practitioner and reason: orders": (0.978, 1.000),
    "status: reports and exams": (1.000, 1.000),
    "status: orders and exams": (1.000, 1.000),
    "day: orders close to exams": (0.994, 1.000),
}

# Paid Medicare lines that carry the price of our list: (the lowest share in a good month, the highest).
# All 64 months come from one generator that prices from our list, so the share is 100%. A real client's will be lower.
AMOUNTS_MEASURED: tuple[float, float] = (1.000, 1.000)
AMOUNTS_LEAST = 5       # lines, before the amounts are judged
# In 64 good months not one line differed. A share of 95% would let 10 lines pass, and 10 wrong amounts are 10 untrue
# findings. So this limit is a count: the most seen in a good month (0), plus 2. We ask from 3 lines on.
AMOUNTS_MOST_MEASURED = 0
AMOUNTS_MAY_DIFFER = AMOUNTS_MOST_MEASURED + 2

# Cancelled exams that have a signed report. In 64 good months there was none ("status: reports and exams" is 100%).
# A status column that slipped by a few rows gives some. The most seen (0), plus 1: we ask from 2 on.
CANCELLED_WITH_REPORT_MEASURED = 0
CANCELLED_WITH_REPORT_MAY = CANCELLED_WITH_REPORT_MEASURED + 1

# file.column -> (the lowest share of empty rows in a good month, the highest). The limit is the highest plus the margin.
EMPTY_MEASURED: dict[str, tuple[float, float]] = {
    "orders.order_number": (0.000, 0.000),
    "orders.exam_number": (0.000, 0.000),
    "orders.order_date": (0.000, 0.000),
    "orders.exam_ordered": (0.000, 0.000),
    "orders.side": (0.478, 0.637),
    "orders.named_practitioner": (0.000, 0.000),
    "orders.reason": (0.000, 0.022),
    "orders.order_status": (0.000, 0.000),
    "exams.exam_number": (0.000, 0.000),
    "exams.order_number": (0.000, 0.005),
    "exams.trip_number": (0.000, 0.000),
    "exams.patient_number": (0.000, 0.000),
    "exams.home": (0.000, 0.000),
    "exams.exam_date": (0.000, 0.000),
    "exams.exam_done": (0.000, 0.000),
    "exams.side": (0.481, 0.639),
    "exams.images_taken": (0.098, 0.099),
    "exams.status": (0.000, 0.000),
    "trips.trip_number": (0.000, 0.000),
    "trips.trip_date": (0.000, 0.000),
    "trips.home": (0.000, 0.000),
    "trips.equipment": (0.000, 0.000),
    "reports.exam_number": (0.000, 0.000),
    "reports.date_signed": (0.000, 0.000),
    "reports.reading_group": (0.000, 0.000),
    "coverage.patient_number": (0.000, 0.000),
    "coverage.payer": (0.000, 0.000),
    "coverage.start": (0.000, 0.000),
    "coverage.end": (0.000, 0.000),
    "coverage.skilled_stay_start": (0.846, 0.846),
    "coverage.skilled_stay_end": (0.846, 0.846),
    "claims.claim_number": (0.000, 0.000),
    "claims.line": (0.000, 0.000),
    "claims.exam_number": (0.270, 0.280),
    "claims.trip_number": (0.000, 0.000),
    "claims.patient_number": (0.000, 0.000),
    "claims.service_date": (0.000, 0.000),
    "claims.supplier_number": (0.000, 0.000),
    "claims.code": (0.000, 0.000),
    "claims.modifiers": (0.364, 0.411),
    "claims.units": (0.000, 0.000),
    "claims.payer": (0.000, 0.000),
    "claims.status": (0.000, 0.000),
    "claims.allowed_amount": (0.000, 0.000),
    "home_invoices.exam_number": (0.000, 0.000),
    "home_invoices.home": (0.000, 0.000),
    "home_invoices.invoice_date": (0.000, 0.000),
}

# check -> the most findings for each finished exam in a good month. The 32 planted months hold the sample's 47 planted
# mistakes, so this is a month with a usual number of billing mistakes. The limit is this plus MANY_MARGIN.
MANY_MARGIN = 0.04
MANY_MEASURED: dict[str, float] = {
    "E02": 0.006,
    "E04": 0.011,
    "E09": 0.017,
    "E11": 0.011,
    "E12a": 0.006,
    "E12b": 0.017,
    "E12c": 0.011,
    "E14": 0.022,
    "E16": 0.017,
    "E17": 0.034,
    "E18": 0.022,
    "E19": 0.017,
    "E20": 0.017,
    "E21": 0.011,
    "E22": 0.006,
    "E23a": 0.011,
    "E23b": 0.011,
    "E24": 0.006,
    "E25": 0.006,
    "E26": 0.006,
    "E27": 0.0,      # round 4: no good month has an order that names another exam or side than the exam record
    "E28": 0.0,      # round 4: the good months have no column side in the reports file, so this check reads nothing
    "E29": 0.0,      # round 5: the good months have no rule of the client, so this check reads nothing
}

MIN_ROWS = 5         # a fact about fewer rows than this says too little


def limit(name: str) -> float:
    low, high = MEASURED[name]
    return round(low - max(MARGIN, high - low), 3)


def empty_limit(column: str) -> float:
    low, high = EMPTY_MEASURED[column]
    return round(high + max(MARGIN, high - low), 3)


def many_limit(check: str) -> float:
    return round(MANY_MEASURED.get(check, 0.0) + MANY_MARGIN, 3)


@dataclass
class Question:
    reason: str          # FILES-DONT-FIT, FILES-DISAGREE or COLUMN-EMPTY
    name: str            # the fact, or file.column
    file: str
    column: str
    text: str            # safe for a mail: file names, column names and counts
    ask: str


def pct(x: float) -> str:
    return f"{100 * x:.0f}%"


def questions(r: dict[str, list[dict]], price_group=None) -> list[Question]:
    """What does not fit, in a fixed order. An empty list when the files fit together as a good month's do."""
    out: list[Question] = []
    empty_columns = set()
    for (file, col), c in empties(r).items():
        key = f"{file}.{col}"
        share = 1 - c.share
        if c.of >= MIN_ROWS and share > empty_limit(key):
            empty_columns.add((file, col))
            usual = EMPTY_MEASURED[key][1]
            out.append(Question("COLUMN-EMPTY", key, file, col,
                                f"{file}.csv, column {col}: {c.of - c.hit:,} of {c.of:,} rows are empty. " + ("In a good month none is." if usual == 0 else f"In a good month at most {pct(usual)} are."),
                                f"Ask the client whether column {col} of {file}.csv is complete. If it is, answer go-on."))
    signed = {x["exam_number"] for x in r["reports"]}
    odd = sum(1 for e in r["exams"] if e["status"] == "cancelled" and e["exam_number"] in signed)
    if odd > CANCELLED_WITH_REPORT_MAY and ("exams", "status") not in empty_columns:
        out.append(Question("FILES-DISAGREE", "cancelled exams with a report", "exams", "status",
                            f"exams.csv and reports.csv, column status: {odd:,} exams are cancelled in exams.csv and have a signed report in reports.csv. In a good month none has.",
                            "Ask the client whether column status of exams.csv is right: a column may have been moved or sorted by itself. If the files are right, answer go-on."))
    for name, c in measure(r, price_group).items():
        kind, file, col, other, words = FACTS[name]
        if c.of < MIN_ROWS or c.share >= limit(name) or (file, col) in empty_columns:
            continue
        both = f"{file}.csv and {other}.csv" if other != file else f"{file}.csv"
        hint = ""
        if kind == "LINK" and c.loose_hit >= 0 and c.loose_hit / c.of >= limit(name):
            hint = " They fit when zeros at the front, capitals, spaces and dashes are left out: one file writes its numbers another way."
        low = MEASURED[name][0]
        out.append(Question("FILES-DONT-FIT" if kind == "LINK" else "FILES-DISAGREE", name, file, col,
                            f"{both}, column {col}: {c.hit:,} of {c.of:,} {words}. In a good month it is at least {pct(low)}." + hint,
                            (f"Ask the client to export {both} with the same numbers." if hint else
                             f"Ask the client whether column {col} of {file}.csv is right: a column may have been moved, sorted by itself or cut. If the files are right, answer go-on.")))
    return out
