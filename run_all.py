"""Run the whole milestone-1 audit end to end and write the reports.

    .venv/Scripts/python run_all.py [--months 24] [--seed 20261101] [--no-validate] [--hl7-version 2.8|2.5.1] [--no-corrections]

1. clean run:    generate (no plants) -> extract -> dbt build -> reports/clean-baseline.md
2. injected run: generate (plants)    -> extract -> dbt build -> score -> reports/recall.md
3. corrections:  group the flags by root cause, draft the fixes, apply them to two
                 copies, re-run extract and audit -> reports/trial-run.md, reports/corrections-sample.csv

`--hl7-version` picks the message form the extract reads: 2.8 (default) or 2.5.1.

Both runs are written under data/generated/{clean,injected}/ (gitignored). The
two reports and the run manifest summary under reports/ are committed.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import date, timedelta
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "src"))

from flow import audit, corrections, extract, pipeline  # noqa: E402

REPORTS = ROOT / "reports"


def window_for(months: int) -> tuple[date, date]:
    end = date(2026, 10, 31)
    start = date(end.year, end.month, 1) - timedelta(days=31 * (months - 1))
    return date(start.year, start.month, 1), end


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--months", type=int, default=None)
    ap.add_argument("--seed", type=int, default=None)
    ap.add_argument("--no-validate", action="store_true")
    ap.add_argument("--hl7-version", choices=extract.VERSIONS, default="2.8", help="the HL7 form the extract reads")
    ap.add_argument("--no-corrections", action="store_true", help="skip the corrections stage")
    args = ap.parse_args()
    cfg = yaml.safe_load((ROOT / "config" / "error_rates.yaml").read_text(encoding="utf-8"))
    seed = args.seed if args.seed is not None else cfg["seed_default"]
    months = args.months or cfg["scale"]["months"]
    window = window_for(months)
    REPORTS.mkdir(exist_ok=True)
    timings: dict[str, float] = {}
    summary: dict = {"seed": seed, "months": months, "window": [window[0].isoformat(), window[1].isoformat()], "hl7_version": args.hl7_version}

    for mode, inject in (("clean", False), ("injected", True)):
        out = ROOT / "data" / "generated" / mode
        t = time.time()
        m = pipeline.generate(seed=seed, window=window, out_dir=out, inject=inject, validate=not args.no_validate, config=cfg)
        timings[f"{mode}_generate_s"] = round(time.time() - t, 1)
        t = time.time()
        wh = pipeline.extract(out, args.hl7_version)
        timings[f"{mode}_extract_s"] = round(time.time() - t, 1)
        t = time.time()
        result = audit.run(wh, out / "audit.duckdb")
        timings[f"{mode}_audit_s"] = round(time.time() - t, 1)
        summary[mode] = {"counts": m["counts"], "validation": m["validation"], "flags": result.flags, "vocab_controls": result.vocab_controls}
        if mode == "clean":
            lines = ["# Clean-run baseline", "", "The injector planted nothing in this run. Every flag below is a false positive or a generator defect; zero is the target.", "", "| rule | flags |", "|---|---:|"]
            lines += [f"| {r} | {n} |" for r, n in result.flags.items()]
            lines += ["", "Vocabulary controls: " + ", ".join(f"{k}={v}" for k, v in result.vocab_controls.items()), "", f"Seed {seed}, window {window[0]} to {window[1]}, {m['counts']['performed']} performed exams."]
            (REPORTS / "clean-baseline.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
        else:
            t = time.time()
            report = audit.score(out / "audit.duckdb", out / "truth" / "planted_errors.csv", wh, REPORTS / "recall.md")
            timings["score_s"] = round(time.time() - t, 1)
            summary["recall"] = {k: {kk: vv for kk, vv in v.items() if kk != "variants"} for k, v in report["types"].items()}
            summary["recall_variants"] = {k: v["variants"] for k, v in report["types"].items()}
            summary["negative_controls"] = report["negative_controls"]
            if not args.no_corrections:
                t = time.time()
                label = f"Seed {seed}, window {window[0]} to {window[1]}, {m['counts']['performed']:,} performed exams, HL7 v{args.hl7_version} extract."
                fixed = corrections.run(out, None, sla_hours=cfg["sla"]["report_turnaround_hours"], hl7_version=args.hl7_version)
                # The stage never reads truth/. The scorer checks its uncovered flags against the planted errors.
                fixed["new_flags"] = audit.score_new_flags(fixed["new_flags"], out / "truth" / "planted_errors.csv", wh)
                fixed["new_flags_scored"] = True
                fixed["new_flag_counts"] = corrections.new_flag_counts(fixed["new_flags"])
                corrections.write_reports(out, fixed, REPORTS, label)
                summary["corrections"] = fixed
                timings["corrections_s"] = round(time.time() - t, 1)
    summary["timings_s"] = timings
    (REPORTS / "run-summary.json").write_text(json.dumps(summary, indent=1, default=str) + "\n", encoding="utf-8")
    print(json.dumps({"timings_s": timings, "clean_flags": summary["clean"]["flags"], "planted": summary["injected"]["counts"]["planted"]}, indent=1))
    print((REPORTS / "recall.md").read_text(encoding="utf-8")[:3000])
    if "corrections" in summary:
        n = summary["corrections"]["new_flag_counts"]
        h = summary["corrections"]["held"]
        print(f"CORRECTIONS: created {n['created']} (target 0), uncovered {n['uncovered']}, held {h['root_causes']} ({h['lines']} lines)")
        if n["created"]:
            print("STOP: a fix created a flag. See reports/trial-run.md.")
            sys.exit(3)


if __name__ == "__main__":
    main()
