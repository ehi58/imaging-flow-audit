"""Hold the v2.5.1 extract against the v2.8 extract on a run that is already built.

    .venv/Scripts/python scripts/parity_check.py [run_dir] [--report reports/parity.md]

The run directory (default data/generated/injected) must hold the v2.8 audit
that run_all.py wrote. This script reads the same run through the v2.5.1
messages, runs the rules again into audit_v251.duckdb, and compares the
flagged records rule by rule. The v2.8 warehouse and audit are left as they were.

Exit code 0 when every rule flags the same records in both forms, 1 when not.
"""
from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from flow import audit, corrections, extract  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("run_dir", nargs="?", default=str(ROOT / "data" / "generated" / "injected"))
    ap.add_argument("--report", default=str(ROOT / "reports" / "parity.md"))
    args = ap.parse_args()
    out = Path(args.run_dir).resolve()
    wh, aside, other = out / "warehouse", out / "warehouse-v2.8", out / "warehouse-v2.5.1"
    base_db, other_db = out / "audit.duckdb", out / "audit_v251.duckdb"  # no dots: DuckDB names the catalog after the file
    if not base_db.exists() or not wh.exists():
        print(f"No v2.8 audit under {out}. Run run_all.py first.")
        return 2
    if aside.exists():
        print(f"{aside} is left over from a stopped run. Move it back to {wh} first.")
        return 2

    before = corrections.read_flags(base_db)
    t = time.time()
    wh.rename(aside)  # keep the v2.8 warehouse; the extract always writes to warehouse/
    try:
        extract.run(out, hl7_version="2.5.1")
        audit.run(wh, other_db)
        if other.exists():
            import shutil
            shutil.rmtree(other)
        wh.rename(other)
    finally:
        if wh.exists():  # the v2.5.1 pass stopped half way
            import shutil
            shutil.rmtree(wh)
        aside.rename(wh)
    after = corrections.read_flags(other_db)
    took = round(time.time() - t)

    lines = [
        "# Parity: the v2.5.1 extract against the v2.8 extract",
        "",
        "**SYNTHETIC DATA. Not results from any client.**",
        "",
        "The same run was read twice: once from the v2.8 messages and once from the v2.5.1 messages. Each rule must flag the same records both times.",
        "",
        "| rule | flags, v2.8 | flags, v2.5.1 | only in v2.8 | only in v2.5.1 | same records |",
        "|---|---:|---:|---:|---:|---|",
    ]
    differ = []
    for rule in audit.RULE_TEST:
        a, b = before.get(rule, set()), after.get(rule, set())
        same = a == b
        if not same:
            differ.append(rule)
        lines.append(f"| {rule} | {len(a)} | {len(b)} | {len(a - b)} | {len(b - a)} | {'yes' if same else 'NO'} |")
    total_a, total_b = sum(len(v) for v in before.values()), sum(len(v) for v in after.values())
    lines += ["", f"Total flags: {total_a:,} from v2.8 and {total_b:,} from v2.5.1."]
    # A positive control: equal and empty would also read as "same".
    silent = [r for r in audit.RULE_TEST if not before.get(r)]
    lines.append("Every rule raised at least one flag." if not silent else "Rules with no flag in either form (parity says nothing about them): " + ", ".join(silent) + ".")
    lines.append("Result: " + ("the two forms agree on every rule." if not differ else "the two forms DIFFER on " + ", ".join(differ) + "."))
    for rule in differ:
        a, b = before.get(rule, set()), after.get(rule, set())
        lines += ["", f"## {rule}", "", "Only in v2.8: " + ", ".join(sorted(a - b)[:20]), "", "Only in v2.5.1: " + ", ".join(sorted(b - a)[:20])]
    lines += ["", f"Run directory `{out.relative_to(ROOT).as_posix() if out.is_relative_to(ROOT) else out.name}`. The v2.5.1 pass took {took} s."]
    text = "\n".join(lines) + "\n"
    Path(args.report).write_text(text, encoding="utf-8", newline="\n")
    print(text)
    return 1 if differ else 0


if __name__ == "__main__":
    sys.exit(main())
