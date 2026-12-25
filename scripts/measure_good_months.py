"""Measure good months, so that every limit of the file check comes from what good months show. Made-up data only.

    .venv/Scripts/python scripts/measure_good_months.py [--months 32] [--json <file>]

A good month is a month whose files fit together. Two kinds are measured:

    clean     a made-up month with no planted mistake (it holds the look-alikes)
    planted   the same kind of month with the sample's 47 planted billing mistakes

For every fact of src/review/together.py it prints the lowest and the highest share over the months.
For every column it prints how often it is empty. For every billing check it prints how many
findings it gives for each 100 finished exams. Nothing is judged here.
"""
from __future__ import annotations

import argparse
import collections
import csv
import io
import json
import sys
import tempfile
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for p in (str(ROOT), str(ROOT / "src"), str(ROOT / "tests")):
    if p not in sys.path:
        sys.path.insert(0, p)

from review import intake, reader_csv, sample_plan, together  # noqa: E402
from review.checks import run_all  # noqa: E402
from review.prices import Prices  # noqa: E402
from review.settings import Settings  # noqa: E402

TODAY = date(2026, 12, 1)


def as_files(rows: dict[str, list[dict]]) -> dict[str, bytes]:
    out = {}
    for name, columns in reader_csv.LAYOUT.items():
        s = io.StringIO()
        w = csv.DictWriter(s, fieldnames=columns, lineterminator="\n")
        w.writeheader()
        for row in rows.get(name, []):
            w.writerow({col: row.get(col, "") for col in columns})
        out[name] = s.getvalue().encode("utf-8")
    return out


def clean_rows(files: dict[str, bytes]) -> dict[str, list[dict]]:
    """The rows as the file check hands them on: text, with the client's writing put right."""
    with tempfile.TemporaryDirectory() as tmp:
        for stem, raw in files.items():
            (Path(tmp) / f"{stem}.csv").write_bytes(raw)
        check = intake._Check(Path(tmp), intake.About(), Settings(), TODAY)
        check.cover()
        for name in reader_csv.LAYOUT:
            check.read(name)
        for name in reader_csv.LAYOUT:
            check.values(name)
        assert not check.out.of(intake.STOP_LEVEL), [i.text for i in check.out.of(intake.STOP_LEVEL)]
        return {name: check.clean[name] for name in reader_csv.LAYOUT}


def good_months(kind: str, n: int) -> list[tuple[int, dict[str, list[dict]]]]:
    """The first `n` seeds from 1 that can make a month of this kind."""
    out, seed = [], 0
    while len(out) < n and seed < 10 * n:
        seed += 1
        try:
            rows = sample_plan.clean_month(seed)[0] if kind == "clean" else sample_plan.planted_month(seed)[0]
        except Exception:  # noqa: BLE001   this seed can't make the month
            continue
        out.append((seed, clean_rows(as_files(rows))))
    return out


def measure(n: int) -> dict:
    prices, settings = Prices(), Settings()
    out: dict = {"months": {}, "facts": {}, "empty": {}, "checks": {}}
    for kind in ("clean", "planted"):
        months = good_months(kind, n)
        out["months"][kind] = [s for s, _ in months]
        for seed, rows in months:
            for name, c in together.measure(rows).items():
                f = out["facts"].setdefault(name, {}).setdefault(kind, {"low": 1.0, "high": 0.0, "least_rows": 10 ** 9})
                f["low"], f["high"], f["least_rows"] = min(f["low"], c.share), max(f["high"], c.share), min(f["least_rows"], c.of)
            for (file, col), c in together.empties(rows).items():
                e = out["empty"].setdefault(f"{file}.{col}", {}).setdefault(kind, {"low": 1.0, "high": 0.0})
                share = 1 - c.share
                e["low"], e["high"] = min(e["low"], share), max(e["high"], share)
            month = reader_csv.month_from_rows(rows)
            _, findings = run_all(month, prices, settings)
            finished = len(month.finished())
            by = collections.Counter(f.check for f in findings)
            for check in sorted({m.KEY for m in __import__("review.checks", fromlist=["all_checks"]).all_checks()}):
                k = out["checks"].setdefault(check, {}).setdefault(kind, {"low": 10 ** 9, "high": 0, "high_share": 0.0})
                k["low"], k["high"], k["high_share"] = min(k["low"], by[check]), max(k["high"], by[check]), max(k["high_share"], by[check] / finished)
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--months", type=int, default=32)
    ap.add_argument("--json", type=Path, default=None)
    a = ap.parse_args()
    m = measure(a.months)
    print(f"clean months: {len(m['months']['clean'])}, planted months: {len(m['months']['planted'])}")
    print("\nFACTS, the share that fits: lowest to highest (clean | planted), least rows")
    for name, f in m["facts"].items():
        print(f"  {name:38s} {f['clean']['low']:.3f}-{f['clean']['high']:.3f} | {f['planted']['low']:.3f}-{f['planted']['high']:.3f}   n>={min(f['clean']['least_rows'], f['planted']['least_rows'])}")
    print("\nEMPTY, the share of rows that are empty: lowest to highest (clean | planted)")
    for name, e in m["empty"].items():
        print(f"  {name:38s} {e['clean']['low']:.3f}-{e['clean']['high']:.3f} | {e['planted']['low']:.3f}-{e['planted']['high']:.3f}")
    print("\nCHECKS, findings in a month: lowest to highest, and the highest share of the finished exams (clean | planted)")
    for name, k in m["checks"].items():
        print(f"  {name:6s} {k['clean']['low']}-{k['clean']['high']} ({k['clean']['high_share']:.3f}) | {k['planted']['low']}-{k['planted']['high']} ({k['planted']['high_share']:.3f})")
    if a.json:
        a.json.write_text(json.dumps(m, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
