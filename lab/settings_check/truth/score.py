"""Score the settings check against the truth. Made-up client only.

    python -m lab.settings_check.truth.score            engine 4.5.2, seeds 1 and 2

It reads the result files that full_run.py wrote and the truth in this folder, and
says, for each seed:

  controls   the clean set, the two look-alikes and the corrected set must pass every test
  planted    for each of the eight: did a test fail, on rows that the setting explains
  sealed     the same for the eight sealed cases, scored apart. A miss stays a miss.
  together   all eight at once: every problem row is explained by a planted setting
  fixes      for each setting, "all" against "all but this one": rows gone, rows uncovered
             (a row another planted setting explains, which the fixed one had hidden) and
             rows created (a row nothing explains; the target is 0)
  the page   the website's numbers, from the real engine

A false alarm is a test that fails on a control, or a problem row that no planted
setting explains.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from .. import lab
from . import planted

RESULTS = lab.RUN / "results"
PAGE = {"orders_in": {"routine": 18, "stat_old": 6, "stat_new": 6, "refused": 1, "no_zone": 1, "link_cut": 8},
        "today": (0, 6), "first_try": (6, 0), "second_try": (6, 6)}   # STAT orders out as STAT: (of 6 in 2.8, of 6 in 2.5.1)
LISTS = [f"{k}_{p}" for k in ("order", "report") for p in ("lost", "twice", "out_of_order", "late", "field")] + ["unexpected", "left_waiting", "listener_unused", "kept_for_ever"]


def rows(result: dict) -> dict[tuple, tuple[str, dict]]:
    """Every problem row of a result, under a name that does not change from run to run."""
    out = {}
    for key in LISTS:
        for r in result["problems"][key]:
            if key.endswith("_field"):
                ident = (key, r["id"], r["field"])
            elif key == "left_waiting":
                ident = (key, r["channel"], r["destination"])
            elif key in ("listener_unused", "kept_for_ever"):
                ident = (key, r["channel"])
            else:
                ident = (key, r["id"])
            out[ident] = (key, r)
    return out


def explained_by(result: dict, key: str, row: dict, numbers) -> list[int]:
    return [n for n in numbers if planted.explains(n, key, row, result["sent"])]


def stat(result: dict) -> tuple[int, int]:
    web = result["problems"]["website"]
    return (web["stat_new"]["as_STAT"], web["stat_old"]["as_STAT"])


def score_one(result: dict, number: int) -> dict:
    """One planted setting alone: found when a test fails and a row is explained by this kind of setting."""
    rs = rows(result)
    mine = [i for i, (k, r) in rs.items() if explained_by(result, k, r, [number])]
    other = [list(i) for i, (k, r) in rs.items() if not explained_by(result, k, r, [number])]
    return {"found": bool(result["failed"]) and bool(mine), "tests_failed": result["failed"], "rows": len(mine), "rows_not_explained": other}


def score(engine: str, seed: int) -> dict:
    folder = RESULTS / engine / f"seed{seed}"
    get = lambda name: json.loads((folder / f"{name}.json").read_text(encoding="utf-8"))  # noqa: E731
    numbers = list(planted.WRONG)
    out: dict = {"engine": engine, "seed": seed, "made_up_data": True}
    clean = get("clean")
    out["tests"] = len(clean["tests"])
    out["messages"] = clean["problems"]["counts"]
    out["controls"] = {name: {"tests_failed": get(name)["failed"], "rows": [list(i) for i in rows(get(name))]} for name in ("clean", "look-alike-A", "look-alike-B", "corrected")}
    out["planted"] = {n: score_one(get(f"wrong-{n}"), n) for n in numbers}
    out["sealed"] = {n: score_one(get(f"sealed-{n}"), n) for n in numbers if (folder / f"sealed-{n}.json").exists()}

    together = get("all")
    all_rows = rows(together)
    out["together"] = {"tests_failed": together["failed"], "rows": len(all_rows),
                       "rows_by_setting": {n: sum(1 for k, r in all_rows.values() if n in explained_by(together, k, r, numbers)) for n in numbers},
                       "rows_not_explained": [list(i) for i, (k, r) in all_rows.items() if not explained_by(together, k, r, numbers)]}
    fixes = {}
    for n in numbers:
        after = get(f"all-but-{n}")
        after_rows = rows(after)
        rest = [j for j in numbers if j != n]
        gone = [i for i in all_rows if i not in after_rows]
        new = [i for i in after_rows if i not in all_rows]
        fixes[n] = {
            "tests_failed_before": len(together["failed"]), "tests_failed_after": len(after["failed"]),
            "tests_that_now_pass": sorted(set(together["failed"]) - set(after["failed"])), "tests_that_now_fail": sorted(set(after["failed"]) - set(together["failed"])),
            "rows_before": len(all_rows), "rows_after": len(after_rows), "rows_gone": len(gone),
            "rows_gone_not_explained_by_it": [list(i) for i in gone if n not in explained_by(together, *all_rows[i], [n])],
            "rows_of_it_still_there": [list(i) for i, (k, r) in after_rows.items() if explained_by(after, k, r, [n]) and not explained_by(after, k, r, rest)],
            "rows_uncovered": [list(i) for i in new if explained_by(after, *after_rows[i], rest)],
            "rows_created": [list(i) for i in new if not explained_by(after, *after_rows[i], rest)],
        }
    out["fixes"] = fixes
    out["page"] = {"orders_in": clean["problems"]["website"]["orders_in"], "today": stat(get("wrong-1")), "first_try": stat(get("first-try")), "second_try": stat(clean),
                   "today_with_all_eight": stat(together), "first_try_with_the_other_seven": stat(get("all-first-try")), "all_corrected": stat(get("corrected"))}
    out["page_agrees"] = (out["page"]["orders_in"] == PAGE["orders_in"] and tuple(out["page"]["today"]) == PAGE["today"]
                          and tuple(out["page"]["first_try"]) == PAGE["first_try"] and tuple(out["page"]["second_try"]) == PAGE["second_try"])
    first = get("first-try")
    out["first_try_breaks"] = {"tests_failed": first["failed"], "rows": [list(i) for i in rows(first)]}
    false_alarms = sum(len(c["tests_failed"]) for c in out["controls"].values()) + sum(len(p["rows_not_explained"]) for p in out["planted"].values()) + len(out["together"]["rows_not_explained"])
    out["summary"] = {"planted": len(numbers), "found": sum(p["found"] for p in out["planted"].values()), "false_alarms": false_alarms,
                      "sealed": len(out["sealed"]), "sealed_found": sum(p["found"] for p in out["sealed"].values()),
                      "sealed_missed": [n for n, p in out["sealed"].items() if not p["found"]],
                      "rows_created_by_a_fix": sum(len(f["rows_created"]) for f in fixes.values())}
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--engine", default="4.5.2")
    ap.add_argument("--seeds", default="1,2")
    a = ap.parse_args()
    for seed in (int(x) for x in a.seeds.split(",")):
        s = score(a.engine, seed)
        (RESULTS / a.engine / f"score-seed{seed}.json").write_text(json.dumps(s, indent=1), encoding="utf-8")
        print(f"seed {seed}: {s['summary']}")
        print(f"  the page agrees: {s['page_agrees']}  {s['page']}")
        for n, p in s["planted"].items():
            print(f"  planted {n}: {'found' if p['found'] else 'MISSED'}; {len(p['tests_failed'])} tests fail, {p['rows']} rows, {len(p['rows_not_explained'])} not explained")
        for n, p in s["sealed"].items():
            print(f"  sealed  {n}: {'found' if p['found'] else 'MISSED'}; {len(p['tests_failed'])} tests fail, {p['rows']} rows, {len(p['rows_not_explained'])} not explained")
        for n, f in s["fixes"].items():
            print(f"  fix {n}: tests failing {f['tests_failed_before']} -> {f['tests_failed_after']}; rows {f['rows_before']} -> {f['rows_after']}; gone {f['rows_gone']}, uncovered {len(f['rows_uncovered'])}, created {len(f['rows_created'])}, its own left {len(f['rows_of_it_still_there'])}, gone but not its own {len(f['rows_gone_not_explained_by_it'])}")


if __name__ == "__main__":
    main()
