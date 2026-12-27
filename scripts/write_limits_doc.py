"""Write docs/lab/bad-data-limits.md from the limits in src/review/together.py.

    python scripts/write_limits_doc.py

Each limit stands beside the range that was measured in good months. The numbers come from the code,
so the page can't drift from it. A test compares the page with what this script writes.
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from review import together as t  # noqa: E402

DOC = ROOT / "docs" / "lab" / "bad-data-limits.md"


def text() -> str:
    out = ["# Bad data: the limits, and what the good months showed", "",
           "Synthetic data. This page is written by `scripts/write_limits_doc.py` from `src/review/together.py`.", "",
           "The file check asks a question when the files of a month fit together worse than in any good month.",
           "Each limit was set from 64 good months, measured on 25 December 2026: 32 months with no planted",
           "mistake and 32 months with the sample's 47 planted mistakes. No limit is a first guess.", "",
           "All 64 months come from one generator. So the ranges are narrow. A real client's months will be wider.",
           "The first real months must be measured the same way before these limits are trusted for that client:",
           "`python scripts/measure_good_months.py`.", "",
           f"How a limit is set: the lowest share seen, less a margin. The margin is {t.MARGIN:.0%}, or the width of the range when that is more.",
           f"A share is judged only when it rests on at least {t.MIN_ROWS} rows.", "",
           "## Shared numbers and shared facts", "",
           "| What must fit | Files | Share that fits, in 64 good months | We ask below |", "|---|---|---|---|"]
    for name, (kind, f, col, other, words) in t.FACTS.items():
        lo, hi = t.MEASURED[name]
        files = f"{f}.csv" if f == other else f"{f}.csv, {other}.csv"
        out.append(f"| {name} | {files} | {lo:.1%} to {hi:.1%} | {t.limit(name):.1%} |")
    out += ["", "## Empty columns", "", "A column that may be empty has a range above zero. The others were never empty.", "",
            "| File and column | Share empty, in 64 good months | We ask above |", "|---|---|---|"]
    for name, (lo, hi) in t.EMPTY_MEASURED.items():
        out.append(f"| {name} | {lo:.1%} to {hi:.1%} | {t.empty_limit(name):.1%} |")
    out += ["", "## Too many findings of one kind", "",
            f"The limit is the most seen in a good month, plus {t.MANY_MARGIN * 100:.0f} for each 100 finished exams. An answer \"go-on\" counts for that month only.", "",
            "| Check | Most findings for each 100 finished exams, in 64 good months | We ask above |", "|---|---|---|"]
    for name, hi in t.MANY_MEASURED.items():
        out.append(f"| {name} | {hi * 100:.1f} | {t.many_limit(name) * 100:.1f} |")
    out += ["", "## Two limits that are counts (round 3)", "",
            "A share lets too much through here: 10 wrong lines are 10 untrue findings. So these two are counts. An answer \"go-on\" counts for that month only.", "",
            "| What | Most in 64 good months | We ask from |", "|---|---|---|",
            f"| Paid Medicare lines whose allowed amount is not the price of our list | {t.AMOUNTS_MOST_MEASURED} | {t.AMOUNTS_MAY_DIFFER + 1} |",
            f"| Cancelled exams that have a signed report | {t.CANCELLED_WITH_REPORT_MEASURED} | {t.CANCELLED_WITH_REPORT_MAY + 1} |"]
    return "\n".join(out) + "\n"


if __name__ == "__main__":
    DOC.write_text(text(), encoding="utf-8", newline="\n")
    print(f"written: {DOC}")
