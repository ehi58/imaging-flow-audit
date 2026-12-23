"""Build the sample billing review from made-up data.

    .venv/Scripts/python scripts/build_sample_billing_review.py
    .venv/Scripts/python scripts/build_sample_billing_review.py --out <folder> --footer-file <text file> --no-data

Writes the made-up month (seven CSV files), the blank exports, the exception
workbook and the two-page summary under reports/sample-billing-review/.
It uses no network. The same seed gives the same files.

With --footer-file, the first line of that file is printed in the footer of
the summary and at the end of the workbook's first tab. That file is never
committed here.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from review import build as b  # noqa: E402
from review.content import total_line  # noqa: E402
from review.generate import SEED_DEFAULT  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, default=ROOT / "reports" / "sample-billing-review")
    ap.add_argument("--seed", type=int, default=SEED_DEFAULT)
    ap.add_argument("--footer-file", type=Path, default=None)
    ap.add_argument("--no-data", action="store_true", help="write the workbook and the summary only")
    args = ap.parse_args()
    footer = args.footer_file.read_text(encoding="utf-8").strip().splitlines()[0] if args.footer_file else None
    r = b.build(args.out, args.seed, footer, write_data=not args.no_data)
    print(f"{r['finished_exams']} finished exams, {len(r['findings'])} findings, {len(r['truth'])} planted")
    for label, t in r["totals"].items():
        print(total_line(label, t))
    print(f"wrote {args.out}")


if __name__ == "__main__":
    main()
