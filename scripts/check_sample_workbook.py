"""Add up the finished workbook by hand, and compare with what it says about itself.

    .venv/Scripts/python scripts/check_sample_workbook.py [folder]

This script does not use the code that wrote the workbook. It opens the
workbook, adds the rows of the Findings tab, and checks that its sums match
the "Start here" tab and the two-page summary. It exits with 1 on any
difference.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

from openpyxl import load_workbook

ROOT = Path(__file__).resolve().parents[1]
TOTALS = ["You could still collect", "May have to go back", "At risk if Medicare asks for the records"]


def pdf_text(pdf: bytes) -> str:
    """The text drawn in the summary: every string between "(" and ") Tj"."""
    parts = []
    for stream in re.findall(rb"stream\n(.*?)\nendstream", pdf, flags=re.S):
        for m in re.finditer(rb"\((.*?)(?<!\\)\) Tj", stream, flags=re.S):
            parts.append(m.group(1).decode("latin-1").replace("\\(", "(").replace("\\)", ")"))
    return "\n".join(parts)


def add_up(folder: Path) -> tuple[dict, list[str]]:
    problems: list[str] = []
    wb = load_workbook(folder / "sample-billing-review.xlsx")
    for ws in wb.worksheets:
        if not str(ws["A1"].value or "").startswith("Made-up data"):
            problems.append(f'tab "{ws.title}" does not say "Made-up data" at the top')

    ws = wb["Findings"]
    header_row = next(r for r in range(1, 10) if ws.cell(r, 1).value == "No.")
    names = {ws.cell(header_row, c).value: c for c in range(1, ws.max_column + 1)}
    sums = {t: {"amount": 0, "findings": 0, "without": 0} for t in TOTALS}
    rows = 0
    for r in range(header_row + 1, ws.max_row + 1):
        if ws.cell(r, names["No."]).value is None:
            continue
        rows += 1
        total = ws.cell(r, names["Which total"]).value
        amount = ws.cell(r, names["Amount"]).value
        if total not in sums:
            if isinstance(amount, (int, float)):
                problems.append(f"row {r} has an amount and is in no total")
            continue
        sums[total]["findings"] += 1
        if isinstance(amount, (int, float)):
            sums[total]["amount"] += round(amount * 100)  # whole cents
        else:
            sums[total]["without"] += 1

    start = wb["Start here"]
    seen = set()
    for r in range(1, start.max_row + 1):
        label = start.cell(r, 1).value
        if label in sums:
            seen.add(label)
            said = (round((start.cell(r, 2).value or 0) * 100), start.cell(r, 3).value, start.cell(r, 4).value)
            mine = (sums[label]["amount"], sums[label]["findings"], sums[label]["without"])
            if said != mine:
                problems.append(f'"Start here" says {said} for "{label}". The rows add up to {mine}.')
    if seen != set(TOTALS):
        problems.append('"Start here" does not list the three totals')

    text = pdf_text((folder / "sample-billing-review-summary.pdf").read_bytes())
    words = " ".join(text.split("\n"))  # a long sentence is drawn on more than one line
    for label in TOTALS:
        s = sums[label]
        if s["without"]:
            priced = s["findings"] - s["without"]
            line = f"{label}: ${s['amount'] / 100:,.2f} in {priced} of {s['findings']} findings. The other {s['without']} {'has' if s['without'] == 1 else 'have'} no public price."
        else:
            line = f"{label}: ${s['amount'] / 100:,.2f} in {s['findings']} findings"
        if line not in words:
            problems.append(f'the summary does not say "{line}"')
    if f"{rows} things need a look." not in text:
        problems.append(f"the summary does not say that {rows} things need a look")
    return {"rows": rows, **{k: v for k, v in sums.items()}}, problems


def main() -> None:
    folder = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "reports" / "sample-billing-review"
    sums, problems = add_up(folder)
    print(f"{sums['rows']} findings in the workbook")
    for label in TOTALS:
        s = sums[label]
        print(f"{label}: ${s['amount'] / 100:,.2f} in {s['findings']} findings, {s['without']} with no amount")
    if problems:
        print("DIFFERENCES:")
        for p in problems:
            print(" -", p)
        sys.exit(1)
    print("The rows add up to the totals on the Start here tab and in the summary.")


if __name__ == "__main__":
    main()
