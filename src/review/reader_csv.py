"""Read the seven plain CSV exports into the model.

This file is the only one that knows the export layout (`docs/export-layout.md`).
A client with another layout gets another reader. The checks do not change.
"""
from __future__ import annotations

import csv
from datetime import date
from pathlib import Path

from .model import ClaimLine, Coverage, Exam, HomeInvoice, Month, Order, Report, Trip

LAYOUT: dict[str, list[str]] = {
    "orders": ["order_number", "exam_number", "order_date", "exam_ordered", "side", "named_practitioner", "reason", "order_status"],
    "exams": ["exam_number", "order_number", "trip_number", "patient_number", "home", "exam_date", "exam_done", "side", "images_taken", "status"],
    "trips": ["trip_number", "trip_date", "home", "equipment"],
    "reports": ["exam_number", "date_signed", "reading_group"],
    "coverage": ["patient_number", "payer", "start", "end", "skilled_stay_start", "skilled_stay_end"],
    "claims": ["claim_number", "line", "exam_number", "trip_number", "patient_number", "service_date", "supplier_number", "code", "modifiers", "units", "payer", "status", "allowed_amount"],
    "home_invoices": ["exam_number", "home", "invoice_date"],
}

# Columns a file may have, and need not. A file without them stays a good file.
OPTIONAL: dict[str, list[str]] = {
    "claims": ["charged_amount"],     # what the company charged for the line
    "reports": ["side"],              # the side that the signed report names
}


class LayoutError(ValueError):
    pass


def _day(v: str) -> date | None:
    v = (v or "").strip()
    return date.fromisoformat(v) if v else None


def _units(v: str) -> int:
    """Empty means 1."""
    v = (v or "").strip()
    if not v:
        return 1
    n = int(float(v))
    if n < 1:
        raise LayoutError(f"claims.csv has a line with {v} units")
    return n


def _rows(folder: Path, name: str) -> list[dict[str, str]]:
    path = folder / f"{name}.csv"
    if not path.exists():
        raise LayoutError(f"{name}.csv is missing")
    with path.open(newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        if [c for c in reader.fieldnames or [] if c not in OPTIONAL.get(name, [])] != LAYOUT[name]:
            raise LayoutError(f"{name}.csv has columns {reader.fieldnames}. Expected {LAYOUT[name]}.")
        return [{k: (v or "").strip() for k, v in r.items()} for r in reader]


def read_month(folder: Path) -> Month:
    """Read the seven files as they are. This reader is strict: the file check (`review.intake`) comes first for a client's files."""
    folder = Path(folder)
    return month_from_rows({name: _rows(folder, name) for name in LAYOUT})


def month_from_rows(rows: dict[str, list[dict[str, str]]]) -> Month:
    """Rows in our layout, as text, into the model."""
    m = Month()
    for r in rows["orders"]:
        m.orders.append(Order(r["order_number"], r["exam_number"], _day(r["order_date"]), r["exam_ordered"], r["side"], r["named_practitioner"].lower() == "yes", r["reason"], r["order_status"] or "new"))
    for r in rows["exams"]:
        m.exams.append(Exam(r["exam_number"], r["order_number"], r["trip_number"], r["patient_number"], r["home"], _day(r["exam_date"]), r["exam_done"], r["side"], int(r["images_taken"]) if r["images_taken"] else None, r["status"]))
    for r in rows["trips"]:
        m.trips.append(Trip(r["trip_number"], _day(r["trip_date"]), r["home"], tuple(x.strip() for x in r["equipment"].split(";") if x.strip())))
    for r in rows["reports"]:
        m.reports.append(Report(r["exam_number"], _day(r["date_signed"]), r["reading_group"], r.get("side") or ""))
    for r in rows["coverage"]:
        m.coverage.append(Coverage(r["patient_number"], r["payer"], _day(r["start"]), _day(r["end"]), _day(r["skilled_stay_start"]), _day(r["skilled_stay_end"])))
    for r in rows["claims"]:
        m.claims.append(ClaimLine(r["claim_number"], int(r["line"]), r["exam_number"], r["trip_number"], r["patient_number"], _day(r["service_date"]), r["supplier_number"], r["code"], tuple(x for x in r["modifiers"].split() if x), r["payer"], r["status"], float(r["allowed_amount"]) if r["allowed_amount"] else None, _units(r["units"]), float(r["charged_amount"]) if r.get("charged_amount") else None))
    for r in rows["home_invoices"]:
        m.home_invoices.append(HomeInvoice(r["exam_number"], r["home"], _day(r["invoice_date"])))
    m.has_charges = any("charged_amount" in r for r in rows["claims"])
    m.has_report_side = any("side" in r for r in rows["reports"])
    m.set_second_payer_aside()
    return m


def write_month(month_rows: dict[str, list[dict]], folder: Path) -> None:
    """Write rows (already in export form) as the seven files. Used by the generator."""
    folder.mkdir(parents=True, exist_ok=True)
    for name, columns in LAYOUT.items():
        with (folder / f"{name}.csv").open("w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=columns, lineterminator="\n")
            w.writeheader()
            for row in month_rows.get(name, []):
                w.writerow({c: row.get(c, "") for c in columns})


def write_blank(folder: Path) -> None:
    """The seven files with headers only. The readiness check starts from these."""
    write_month({}, folder)


def write_blank_optional(folder: Path) -> None:
    """Headers only, for what a client may add: the two files that can carry one more column, and the list of homes.
    The list of homes goes into the client's own folder, not among the seven exports."""
    from .places import COLUMNS as HOME_COLUMNS, NAME as HOMES_NAME
    folder.mkdir(parents=True, exist_ok=True)
    for name, more in OPTIONAL.items():
        (folder / f"{name}.csv").write_text(",".join(LAYOUT[name] + more) + "\n", encoding="utf-8", newline="\n")
    (folder / HOMES_NAME).write_text(",".join(HOME_COLUMNS) + "\n", encoding="utf-8", newline="\n")
