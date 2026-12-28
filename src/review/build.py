"""Build the sample: the made-up month, the findings, the workbook and the summary.

No network and no outside service is used. The same seed gives the same files.
"""
from __future__ import annotations

import csv
import tempfile
from pathlib import Path

from datetime import date

from . import intake, reader_csv, sample_plan
from .checks import run_all
from .findings import Finding, totals
from .generate import SEED_DEFAULT
from .prices import Prices
from .settings import Settings
from .summary import build_summary
from .workbook import build_workbook

WORKBOOK_NAME = "sample-billing-review.xlsx"
SUMMARY_NAME = "sample-billing-review-summary.pdf"
DEFAULT_FOOTER = "Made-up data. Sample billing review."
SAMPLE_PERIOD = (date(2026, 10, 1), date(2026, 10, 31), date(2026, 11, 30))  # the month, and the day the bills run to


def review(folder: Path, prices: Prices | None = None, settings: Settings | None = None):
    """Read a month of exports and run every check. Returns (month, results, findings)."""
    prices, settings = prices or Prices(), settings or Settings()
    month = reader_csv.read_month(folder)
    results, findings = run_all(month, prices, settings)
    return month, results, findings


def _write_rows(path: Path, rows: list[dict]) -> None:
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]), lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


def build(out: Path, seed: int = SEED_DEFAULT, footer_line: str | None = None, write_data: bool = True) -> dict:
    """Write the sample under `out`. With `footer_line`, the copy carries that
    contact line. With write_data False, only the workbook and the summary are written."""
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    prices, settings = Prices(), Settings()
    rows, lookalikes, truth = sample_plan.planted_month(seed)
    if write_data:
        month_dir = out / "month"
        reader_csv.write_month(rows, month_dir)
        reader_csv.write_blank(out / "blank-exports")
        reader_csv.write_blank_optional(out / "blank-optional")
        # The cover sheet: what the client says about the files. The file check compares the files with it.
        intake.write_cover(month_dir, rows, SAMPLE_PERIOD[0], SAMPLE_PERIOD[1], SAMPLE_PERIOD[2])
        intake.write_blank_cover(out / "blank-exports")
        _write_rows(out / "planted-mistakes.csv", truth)
        _write_rows(out / "look-alikes.csv", [{"n": la["n"], "what": la["what"], "exams": " ".join(la["exams"]), "trips": " ".join(la["trips"])} for la in lookalikes])
        month, results, findings = review(month_dir, prices, settings)
    else:
        with tempfile.TemporaryDirectory() as tmp:
            reader_csv.write_month(rows, Path(tmp))
            month, results, findings = review(Path(tmp), prices, settings)
    footer = f"Made-up data. {footer_line}" if footer_line else DEFAULT_FOOTER
    build_workbook(out / WORKBOOK_NAME, month, prices, settings, results, findings, footer_line)
    (out / SUMMARY_NAME).write_bytes(build_summary(findings, len(month.finished()), settings, footer))
    return {"finished_exams": len(month.finished()), "findings": findings, "results": results, "totals": totals(findings), "truth": truth, "lookalikes": lookalikes}
