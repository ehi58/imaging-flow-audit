"""C8, the soak test: synthetic days, one after another, for 4 real hours at lab speed 60.

    .venv/Scripts/python lab/driver/soak.py --hours 4 --speed 60

The lab must be up on its main engine (lab\\up.ps1). Synthetic data only.

Each cycle plays one 30-exam day: 60 messages through the engine, 120 rows at the
monitor (each message and its destination's reply), and the x-ray unit's images.
The seeds alternate, 1 then 2. Every cycle's control IDs carry the cycle number,
so the monitor's rows add up over the whole run and nothing is reset between
cycles except the RIS orders, the worklist and the PACS.

Pass, all of:
  1. Nothing lost, nothing doubled. After every cycle the monitor holds exactly
     120 rows per cycle so far, the engine says it delivered the same number,
     no duplicate was seen, and every message was acknowledged AA.
  2. Peak memory of the whole lab stays within the 6 GB budget.
  3. Memory stays flat. The first hour is warm-up. A straight line is fitted to
     the samples after it. The line's rise over the rest of the run must be
     under 5% of the average, for the whole lab. For the monitor listener the
     limit is 5% of its average or 3 MiB, whichever is larger.
These limits were written before the first soak run. They are not tuned to a result.

It writes lab/logs/soak-memory.tsv as it goes (one line every 30 seconds),
lab/logs/soak-cycles.jsonl (one line per cycle) and, at the end,
lab/logs/soak-result.json and one "C8 soak" line in connection-results.jsonl.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

LAB = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(LAB.parent), str(LAB / "tests")]

import labtools as lt  # noqa: E402
from lab.driver import day as day_mod  # noqa: E402
from lab.driver import send, xray_unit  # noqa: E402
from monitor import clock as clock_mod  # noqa: E402

DAY_START = datetime(2026, 1, 5, 8, 0, tzinfo=timezone(timedelta(hours=-5)))
EXAMS = 30
SEEDS = (1, 2)
BUDGET_MIB = 6 * 1024
WARM_UP_S = 3600
RISE_LIMIT = 0.05            # of the average, over the time after the warm-up
LISTENER_FLOOR_MIB = 3.0
SAMPLE_EVERY_S = 30
MEMORY_FILE = lt.LOGS / "soak-memory.tsv"
CYCLES_FILE = lt.LOGS / "soak-cycles.jsonl"
RESULT_FILE = lt.LOGS / "soak-result.json"
SERVICES = ("oie", "postgres", "hapi", "orthanc", "monitor-listener", "ris", "facility-inbox", "tls-sidecar", "gateway")


class Sampler(threading.Thread):
    """`docker stats` every 30 seconds, written to a file at once, so a run that dies keeps its samples."""

    def __init__(self, t0: float):
        super().__init__(daemon=True)
        self.t0, self.rows, self.stop = t0, [], threading.Event()
        MEMORY_FILE.write_text("elapsed_s\ttotal_mib\t" + "\t".join(SERVICES) + "\n", encoding="utf-8")

    def run(self) -> None:
        while not self.stop.is_set():
            try:
                r = subprocess.run([lt.DOCKER, "stats", "--no-stream", "--format", "{{.Name}}\t{{.MemUsage}}"], capture_output=True, text=True, timeout=60)
                per = {n.replace("imaging-lab-", "").removesuffix("-1"): lt.MemorySampler._mib(m) for n, m in (line.split("\t") for line in r.stdout.splitlines() if "\t" in line)
                       if n.startswith("imaging-lab-")}
                if per:
                    row = {"elapsed_s": round(time.monotonic() - self.t0, 1), "total": round(sum(per.values()), 1), **{s: round(per.get(s, 0.0), 1) for s in SERVICES}}
                    self.rows.append(row)
                    with MEMORY_FILE.open("a", encoding="utf-8") as f:
                        f.write(f"{row['elapsed_s']}\t{row['total']}\t" + "\t".join(str(row[s]) for s in SERVICES) + "\n")
            except Exception as e:   # one missed sample is not a failed run; the count of samples is checked at the end
                print(f"  (a memory sample was missed: {type(e).__name__})", flush=True)
            self.stop.wait(SAMPLE_EVERY_S)


def fit(points: list[tuple[float, float]]) -> tuple[float, float]:
    """Least squares. Returns (slope per second, mean of y)."""
    n = len(points)
    mx, my = sum(x for x, _ in points) / n, sum(y for _, y in points) / n
    sxx = sum((x - mx) ** 2 for x, _ in points)
    return (sum((x - mx) * (y - my) for x, y in points) / sxx if sxx else 0.0), my


def flatness(rows: list[dict], key: str, *, floor_mib: float = 0.0) -> dict:
    """The fitted rise after the warm-up, against the limit."""
    pts = [(r["elapsed_s"], r[key]) for r in rows if r["elapsed_s"] >= WARM_UP_S]
    if len(pts) < 20:
        return {"flat": False, "why": f"only {len(pts)} samples after the warm-up hour; the run was too short to judge"}
    slope, mean = fit(pts)
    span_s = pts[-1][0] - pts[0][0]
    rise = slope * span_s
    limit = max(RISE_LIMIT * mean, floor_mib)
    return {"flat": rise <= limit, "samples": len(pts), "hours_fitted": round(span_s / 3600, 2), "average_mib": round(mean, 1), "rise_mib": round(rise, 1),
            "rise_mib_per_hour": round(slope * 3600, 2), "limit_mib": round(limit, 1), "first_mib": pts[0][1], "last_mib": pts[-1][1]}


def engine_store_bytes() -> int:
    tables = lt.admin_sql(lt.engine_db(), "SELECT tablename FROM pg_tables WHERE schemaname = 'public' AND tablename ~ '^d_(m|mm|mc|mcm|ma)[0-9]+$'").split()
    if len(tables) < 16:
        raise RuntimeError(f"expected the message tables of four channels, found {tables}")
    return sum(int(lt.admin_sql(lt.engine_db(), f"SELECT coalesce(sum(pg_column_size(t.*)), 0) FROM {t} t")) for t in tables)


def clear_ris_and_pacs() -> None:
    lt.admin_sql("ris", "TRUNCATE orders")
    lt.compose("exec", "-T", "ris", "sh", "-c", "rm -f /worklists/*.wl")
    for study in lt.orthanc("GET", "/studies").json():
        lt.orthanc("DELETE", f"/studies/{study}")


def cycle(engine, k: int, speed: float) -> dict:
    seed = SEEDS[k % len(SEEDS)]
    clear_ris_and_pacs()
    c = clock_mod.write_lab_clock(lt.CLOCK_FILE, DAY_START - timedelta(minutes=5), speed)
    clock_mod.use(c)
    time.sleep(1.2)
    d = day_mod.build(seed, DAY_START, exams=EXAMS, id_tag=f"S{k:03d}")
    imaged: list = []

    def on_exam(accession):
        try:
            imaged.append(xray_unit.perform(d, accession))
        except Exception as e:
            imaged.append({"accession": accession, "worklist_entries": 0, "images_sent": 0, "images_stored": 0, "note": f"{type(e).__name__}: {e}"})

    t0 = time.monotonic()
    rows = send.play(d, c, on_exam=on_exam)
    expect = (k + 1) * EXAMS * 4
    st = lt.wait_drained(engine, expect_sent=expect, timeout=180)
    by_kind = {kind: int(n) for kind, n in (r.split("|") for r in lt.admin_sql("monitor", "SELECT kind, count(*) FROM messages WHERE client_id = 'CL-A' GROUP BY kind").splitlines() if r)}
    tag = f"S{k:03d}"
    this_cycle = int(lt.admin_sql("monitor", f"SELECT count(*) FROM messages WHERE control_id LIKE 'ORD{tag}%' OR control_id LIKE 'RPT{tag}%' OR ack_of LIKE 'ORD{tag}%' OR ack_of LIKE 'RPT{tag}%'"))
    aa = int(lt.admin_sql("monitor", f"SELECT count(*) FROM messages WHERE kind = 'ack' AND ack_code = 'AA' AND (ack_of LIKE 'ORD{tag}%' OR ack_of LIKE 'RPT{tag}%')"))
    out = {
        "cycle": k + 1, "seed": seed, "real_seconds": round(time.monotonic() - t0), "sent": len(rows), "acked_aa_by_engine": sum(r["ack"] == "AA" for r in rows),
        "engine_ack_ms": lt.summary([r["seconds"] for r in rows]), "driver_late_lab_s_max": max(r["late_lab_s"] for r in rows),
        "monitor_rows_this_cycle": this_cycle, "destination_aa_this_cycle": aa, "monitor_rows_total": by_kind.get("order", 0) + by_kind.get("result", 0) + by_kind.get("ack", 0),
        "expected_total": expect, "engine_sent_to_monitor_total": lt.monitor_copy_sent(st), "queued_after": lt.queued_now(st),
        "duplicates_total": int(lt.admin_sql("monitor", "SELECT count(*) FROM duplicates")), "other_client_rows": int(lt.admin_sql("monitor", "SELECT count(*) FROM messages WHERE client_id <> 'CL-A'")),
        "ris_orders": int(lt.admin_sql("ris", "SELECT count(*) FROM orders")), "exams_imaged": sum(1 for x in imaged if x["worklist_entries"] == 1 and x["images_sent"] >= 1 and x["images_stored"] == x["images_sent"]),
        "at": clock_mod.get().real_now().isoformat(timespec="seconds"),
    }
    problems = []
    if out["acked_aa_by_engine"] != len(rows) or len(rows) != EXAMS * 2:
        problems.append(f"the engine acknowledged {out['acked_aa_by_engine']} of {len(rows)} messages")
    if this_cycle != EXAMS * 4 or aa != EXAMS * 2:
        problems.append(f"this cycle's rows at the monitor: {this_cycle} (expected {EXAMS * 4}); destination AA replies: {aa} (expected {EXAMS * 2})")
    if out["monitor_rows_total"] != expect or out["engine_sent_to_monitor_total"] != expect:
        problems.append(f"totals: monitor {out['monitor_rows_total']}, engine {out['engine_sent_to_monitor_total']}, expected {expect}")
    if out["queued_after"] or out["duplicates_total"] or out["other_client_rows"]:
        problems.append(f"queued {out['queued_after']}, duplicates {out['duplicates_total']}, rows of another client {out['other_client_rows']}")
    if out["ris_orders"] != EXAMS or out["exams_imaged"] != EXAMS:
        problems.append(f"RIS orders {out['ris_orders']}, exams imaged {out['exams_imaged']} (expected {EXAMS} each); image problems: {[x for x in imaged if x.get('note')][:2]}")
    out["problems"] = problems
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--hours", type=float, default=4.0)
    ap.add_argument("--speed", type=float, default=60.0)
    a = ap.parse_args()
    if lt.engine_name() != lt.configure.MAIN_ENGINE:
        print(f"The soak test runs on the lab's main engine only. The engine that is up is {lt.engine_name()}.")
        return 2
    lt.LOGS.mkdir(exist_ok=True)
    engine = lt.configure.connect()
    lt.reset(engine)
    CYCLES_FILE.write_text("", encoding="utf-8")
    started = clock_mod.get().real_now()
    t0 = time.monotonic()
    db0, store0, db_engine0 = lt.db_size("monitor"), engine_store_bytes(), lt.db_size(lt.engine_db())
    sampler = Sampler(t0)
    sampler.start()
    print(f"Soak test: synthetic days at lab speed {a.speed:g} for {a.hours:g} real hours. Memory: {MEMORY_FILE}. Cycles: {CYCLES_FILE}.", flush=True)
    cycles, failed = [], None
    try:
        k = 0
        while time.monotonic() - t0 < a.hours * 3600:
            try:
                out = cycle(engine, k, a.speed)
            except Exception as e:
                out = {"cycle": k + 1, "problems": [f"the cycle stopped: {type(e).__name__}: {e}"]}
            cycles.append(out)
            with CYCLES_FILE.open("a", encoding="utf-8") as f:
                f.write(json.dumps(out, default=str) + "\n")
            print(f"  cycle {out['cycle']:>2}  {(time.monotonic() - t0) / 3600:.2f} h  monitor rows {out.get('monitor_rows_total')}  "
                  f"lab memory {sampler.rows[-1]['total'] if sampler.rows else '?'} MiB  {'ok' if not out['problems'] else 'PROBLEM: ' + '; '.join(out['problems'])}", flush=True)
            if out["problems"]:
                failed = out
                break
            k += 1
    finally:
        sampler.stop.set()
        sampler.join(timeout=90)
    elapsed = time.monotonic() - t0
    good = [c for c in cycles if not c["problems"]]
    rows_total = good[-1]["monitor_rows_total"] if good else 0
    source_total = sum(c["sent"] for c in good)
    pushes = [float(x) for x in lt.admin_sql("monitor", "SELECT extract(epoch FROM t - lag(t) OVER (ORDER BY t)) FROM (SELECT control_id, min(sent_real_utc) t FROM engine_stats GROUP BY 1) s").split() if x]
    total = flatness(sampler.rows, "total")
    listener = flatness(sampler.rows, "monitor-listener", floor_mib=LISTENER_FLOOR_MIB)
    peak = max((r["total"] for r in sampler.rows), default=0.0)
    checks = {
        "ran_the_full_time": elapsed >= a.hours * 3600 and failed is None,
        "nothing_lost_or_doubled": failed is None and bool(good) and rows_total == len(good) * EXAMS * 4,
        "peak_within_budget": 0 < peak <= BUDGET_MIB,
        "memory_flat_whole_lab": total["flat"],
        "memory_flat_listener": listener["flat"],
        "memory_was_sampled": len(sampler.rows) >= elapsed / SAMPLE_EVERY_S * 0.8,
    }
    result = {
        "test": "C8 soak", "result": "pass" if all(checks.values()) else "fail", "checks": checks, "engine": lt.engine_name(), "started": started.isoformat(timespec="seconds"),
        "hours_asked": a.hours, "hours_run": round(elapsed / 3600, 2), "speed": a.speed, "cycles": len(good), "cycles_with_problems": len(cycles) - len(good),
        "first_problem": failed["problems"] if failed else None,
        "source_messages": source_total, "monitor_rows": rows_total, "lost": 0 if checks["nothing_lost_or_doubled"] else None, "doubled": good[-1]["duplicates_total"] if good else None,
        "source_messages_per_second": round(source_total / elapsed, 2), "monitor_rows_per_second": round(rows_total / elapsed, 2),
        "engine_ack_ms_median_by_cycle": [c["engine_ack_ms"]["median_ms"] for c in good], "engine_ack_ms_p95_by_cycle": [c["engine_ack_ms"]["p95_ms"] for c in good],
        "peak_memory_mib": round(peak), "budget_mib": BUDGET_MIB, "memory_samples": len(sampler.rows),
        "memory_whole_lab": total, "memory_listener": listener,
        "memory_by_container": {s: flatness(sampler.rows, s) for s in SERVICES if s != "monitor-listener"},
        "listener_peak_memory_mib": max((r["monitor-listener"] for r in sampler.rows), default=None),
        "monitor_db_growth_kib_per_1000_rows": round((lt.db_size("monitor") - db0) / 1024 / (rows_total / 1000)) if rows_total else None,
        "engine_store_row_kib_per_1000_source_messages": round((engine_store_bytes() - store0) / 1024 / (source_total / 1000)) if source_total else None,
        "engine_db_growth_mib": round((lt.db_size(lt.engine_db()) - db_engine0) / 1048576, 1),
        "stats_pushes": len(pushes) + 1 if pushes else 0, "stats_push_gap_s": {"min": round(min(pushes), 1), "max": round(max(pushes), 1)} if pushes else None,
        "limits": {"warm_up_hours": WARM_UP_S / 3600, "rise_limit_share_of_average": RISE_LIMIT, "listener_floor_mib": LISTENER_FLOOR_MIB},
    }
    RESULT_FILE.write_text(json.dumps(result, indent=2, default=str) + "\n", encoding="utf-8")
    with (lt.LOGS / "connection-results.jsonl").open("a", encoding="utf-8") as f:
        f.write(json.dumps({**result, "seed": "1 and 2, alternating", "at": clock_mod.get().real_now().isoformat(timespec="seconds")}, default=str) + "\n")
    print(json.dumps({k: result[k] for k in ("result", "checks", "hours_run", "cycles", "monitor_rows", "peak_memory_mib", "memory_whole_lab", "memory_listener")}, indent=2), flush=True)
    print(f"The soak test {'passed' if result['result'] == 'pass' else 'FAILED'}. Result: {RESULT_FILE}", flush=True)
    return 0 if result["result"] == "pass" else 1


if __name__ == "__main__":
    sys.exit(main())
