"""C8, the soak test: synthetic days, one after another, at lab speed 60.

    .venv/Scripts/python lab/driver/soak.py --hours 12 --speed 60

The lab must be up on its main engine with jcmd access (lab\\up.ps1 -JcmdAccess), on freshly wiped volumes. Synthetic data only.

Each cycle plays one 30-exam day: 60 messages through the engine, 120 rows at the
monitor (each message and its destination's reply), and the x-ray unit's images.
The seeds alternate, 1 then 2. Every cycle's control IDs carry the cycle number,
so the monitor's rows add up over the whole run and nothing is reset between
cycles except the RIS orders, the worklist and the PACS.

Once an hour, between two cycles, the stored messages are moved back two days in
the engine's own database and the engine's data pruner is run, as C8 does. A real
engine prunes once a day; this puts a day's pruning into each hour.

Pass, all of:
  1. Nothing lost, nothing doubled. After every cycle the monitor holds exactly
     120 rows per cycle so far, the engine says it delivered the same number,
     no duplicate was seen, and every message was acknowledged AA.
  2. Memory, by the rule in lab/driver/memrule.py: each container's process
     memory is flat after the first hour (5% of its average, or 3 MiB), and the
     ceilings hold. File cache and shared buffers are reported, not judged.
     The engine alone is judged in two parts (approved 19 December 2026): the
     heap in use after a forced full collection at the 1-hour baseline and at
     the end (3 MiB), and its process memory outside the heap (5% or 3 MiB).
  3. Our own services hold no more Postgres connections than their pools allow.
  4. The engine's database stops growing once the pruner runs: from the second
     hourly pruning on, its size before each pruning is never more than 10%
     over its size before the second.
The first rule (12 December 2026) judged the one figure `docker stats` prints, for the
whole lab. The 4-hour soak of that day failed it and stays failed. This rule was agreed
on 13 December 2026 and written before any run under it. It is not tuned to a result.

The run's result is "pass" only when every container passes, the stand-ins for client
systems (HAPI, Orthanc) included. `blocking_failures` leaves those two out: they are
listed as open issues and do not hold the pull request.

It writes, as it goes: lab/logs/soak-memory.tsv (Docker's figure), soak-memory-split.tsv
(the parts), soak-connections.tsv (every 30 seconds), soak-cycles.jsonl (one line per
cycle), soak-prunes.jsonl (one line per pruning), soak-engine-regions.tsv (the engine's
memory by labelled region, every 30 seconds), soak-engine\\ (the baseline and end readings). At the end: soak-gc-oie.tsv and
soak-gc-hapi.tsv (Java heap after each collection), soak-result.json, and one
"C8 soak" line in connection-results.jsonl.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

LAB = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(LAB.parent), str(LAB / "tests")]

import labtools as lt  # noqa: E402
from lab.driver import day as day_mod  # noqa: E402
from lab.driver import engine_regions, memrule, sampling, send  # noqa: E402
from monitor import clock as clock_mod  # noqa: E402

DAY_START = datetime(2026, 1, 5, 8, 0, tzinfo=timezone(timedelta(hours=-5)))
EXAMS = 30
SEEDS = (1, 2)
PRUNE_EVERY_S = 3600
PRUNE_GROWTH_LIMIT = 0.10    # of the engine database's size before the second pruning
CYCLES_FILE = lt.LOGS / "soak-cycles.jsonl"
PRUNES_FILE = lt.LOGS / "soak-prunes.jsonl"
RESULT_FILE = lt.LOGS / "soak-result.json"
SERVICES = ("oie", "postgres", "hapi", "orthanc", "monitor-listener", "ris", "facility-inbox", "tls-sidecar", "gateway")


def engine_message_tables() -> list[str]:
    return [f"d_mm{n}" for n in lt.admin_sql(lt.engine_db(), "SELECT local_channel_id FROM d_channels ORDER BY 1").split()]


def engine_rows(where: str = "true") -> int:
    return sum(int(lt.admin_sql(lt.engine_db(), f"SELECT count(*) FROM {t} WHERE {where}")) for t in engine_message_tables())


def prune(engine, n: int, t0: float) -> dict:
    """Age what the engine has stored, run its data pruner, and record what was left. Between two cycles, with nothing in flight."""
    out = {"prune": n, "elapsed_s": round(time.monotonic() - t0), "engine_db_mib_before": round(lt.db_size(lt.engine_db()) / 1048576, 1), "engine_rows_before": engine_rows()}
    for table in engine_message_tables():
        lt.admin_sql(lt.engine_db(), f"UPDATE {table} SET received_date = received_date - interval '2 days' WHERE received_date > now() - interval '1 day'")
    out["aged_rows"] = engine_rows("received_date < now() - interval '1 day'")
    engine.start_pruner()
    end = time.monotonic() + 600
    while time.monotonic() < end:
        time.sleep(2)
        if engine.pruner_status().get("isRunning") == "false":
            break
    else:
        out["problem"] = "the pruner was still running after 10 minutes"
    out.update(aged_rows_left=engine_rows("received_date < now() - interval '1 day'"), errored_rows_left=engine_rows("status = 'E'"), engine_rows_after=engine_rows(),
               engine_db_mib_after=round(lt.db_size(lt.engine_db()) / 1048576, 1), engine_store_kib_after=round(engine_store_bytes() / 1024),
               pruner_seconds=round(time.monotonic() - t0 - out["elapsed_s"]), last_process=engine.pruner_status().get("lastProcess", "")[:160])
    if out["aged_rows"] == 0:
        out["problem"] = "there was nothing aged to prune"
    elif out["aged_rows_left"] > out["errored_rows_left"]:
        out["problem"] = f"{out['aged_rows_left']} aged rows were left after pruning ({out['errored_rows_left']} of them errored, which the pruner keeps)"
    return out


def engine_db_verdict(prunes: list[dict]) -> dict:
    """Does the engine's database stop growing once the pruner runs?"""
    if any(p.get("problem") for p in prunes):
        return {"stops_growing": False, "why": next(p["problem"] for p in prunes if p.get("problem"))}
    if len(prunes) < 4:
        return {"stops_growing": False, "why": f"only {len(prunes)} prunings; the run was too short to judge (4 are needed)"}
    base = prunes[1]["engine_db_mib_before"]
    later = [p["engine_db_mib_before"] for p in prunes[2:]]
    limit = base * (1 + PRUNE_GROWTH_LIMIT)
    return {"stops_growing": max(later) <= limit, "prunings": len(prunes), "size_before_second_pruning_mib": base, "largest_size_before_a_later_pruning_mib": max(later),
            "limit_mib": round(limit, 1), "size_before_each_pruning_mib": [p["engine_db_mib_before"] for p in prunes], "rows_left_after_each_pruning": [p["engine_rows_after"] for p in prunes]}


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
    # The DICOM sender needs a lab-host library. It is loaded here, where it is used, so the
    # verdict functions in this file can be imported without it. A missing library still stops the run.
    from lab.driver import xray_unit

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
    from lab.driver import tracking
    tracked = tracking.engine_tracking()   # reads the engine itself; the start script's note is the second check
    if tracked["tracking"] != "off" or (lt.LAB / "run" / "nmt").exists():
        print(f"Native memory tracking in the engine: {tracked['tracking']} ({tracked['why']}).")
        print(tracking.REFUSAL.get(tracked["tracking"], tracking.REFUSAL["on"]) + " A soak on a tracking engine cannot be judged.")
        return 2
    lt.LOGS.mkdir(exist_ok=True)
    engine = lt.configure.connect()
    lt.reset(engine)
    CYCLES_FILE.write_text("", encoding="utf-8")
    started = clock_mod.get().real_now()
    t0 = time.monotonic()
    PRUNES_FILE.write_text("", encoding="utf-8")
    db0, store0, db_engine0 = lt.db_size("monitor"), engine_store_bytes(), lt.db_size(lt.engine_db())
    watch = engine_regions.EngineWatch("soak", lt.LOGS)
    try:
        print(f"jcmd reaches the engine: {watch.check().splitlines()[-1][:120]}", flush=True)
    except Exception as e:
        print(f"jcmd could not reach the engine: {e}\nStart the lab with lab\\up.ps1 -JcmdAccess. Stopped: the engine's rule needs two forced collections.")
        return 2
    sampler = sampling.Sampler(t0, SERVICES, "soak", after={memrule.ENGINE: watch.sample})
    sampler.sample()   # the first sample is taken before the first message: the split is recorded from the start
    if not sampler.samples or set(sampler.samples[0]["containers"]) != set(SERVICES):
        print("The memory split could not be read for every container before the run. Stopped: a soak without it cannot be judged.")
        return 2
    if not watch.samples:
        print("The engine's memory regions could not be read before the run. Stopped: the engine's rule needs them in every sample.")
        return 2
    elapsed_now = lambda: time.monotonic() - t0  # noqa: E731
    sampler.start()
    print(f"Soak test: synthetic days at lab speed {a.speed:g} for {a.hours:g} real hours. Memory: {sampler.split_file}. Cycles: {CYCLES_FILE}.", flush=True)
    cycles, failed, prunes = [], None, []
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
                  f"lab memory {sampler.lab_total_now()} MiB  {'ok' if not out['problems'] else 'PROBLEM: ' + '; '.join(out['problems'])}", flush=True)
            if out["problems"]:
                failed = out
                break
            k += 1
            if time.monotonic() - t0 >= (len(prunes) + 1) * PRUNE_EVERY_S:
                try:
                    pr = prune(engine, len(prunes) + 1, t0)
                except Exception as e:
                    pr = {"prune": len(prunes) + 1, "problem": f"the pruning stopped: {type(e).__name__}: {e}"}
                prunes.append(pr)
                with PRUNES_FILE.open("a", encoding="utf-8") as f:
                    f.write(json.dumps(pr, default=str) + "\n")
                print(f"  pruning {pr['prune']}: engine database {pr.get('engine_db_mib_before')} MiB before, {pr.get('engine_db_mib_after')} MiB after; "
                      f"rows {pr.get('engine_rows_before')} -> {pr.get('engine_rows_after')}  {'ok' if not pr.get('problem') else 'PROBLEM: ' + pr['problem']}", flush=True)
            if watch.first is None and not watch.problems and time.monotonic() - t0 >= memrule.WARM_UP_S:
                watch.baseline(elapsed_now)   # between two cycles, after the first pruning: address ranges, then the first forced collection
                print(f"  engine baseline at {elapsed_now() / 3600:.2f} h: " + (f"heap in use after the forced collection {watch.first['used_mib']} MiB, {len(watch.first['labels'])} labelled ranges"
                                                                              if watch.first else "PROBLEM: " + "; ".join(watch.problems)), flush=True)
        if failed is None:
            watch.end(elapsed_now)            # after the last cycle and its pruning: the second forced collection
            print("  engine end reading: " + (f"heap in use after the forced collection {watch.second['used_mib']} MiB" if watch.second else "PROBLEM: " + "; ".join(watch.problems)), flush=True)
    finally:
        sampler.finish()
    elapsed = time.monotonic() - t0
    good = [c for c in cycles if not c["problems"]]
    rows_total = good[-1]["monitor_rows_total"] if good else 0
    source_total = sum(c["sent"] for c in good)
    pushes = [float(x) for x in lt.admin_sql("monitor", "SELECT extract(epoch FROM t - lag(t) OVER (ORDER BY t)) FROM (SELECT control_id, min(sent_real_utc) t FROM engine_stats GROUP BY 1) s").split() if x]
    warm_up = memrule.WARM_UP_S
    memory = memrule.verdict(sampler.samples, SERVICES, warm_up_s=warm_up)
    engine_rule = watch.verdict(memrule.series(sampler.samples, memrule.ENGINE, "process"))
    memory = memrule.with_engine_rule(memory, engine_rule)   # the engine's verdict is the two-part rule; the other eight keep the rule of 13 December
    conns = sampling.connection_summary(sampler.connections)
    engine_db = engine_db_verdict(prunes)
    heap = {s: sampling.gc_summary(s, "soak", warm_up_s=warm_up) for s in ("oie", "hapi")}
    expected_samples = elapsed / sampling.SAMPLE_EVERY_S
    checks = {
        "ran_the_full_time": elapsed >= a.hours * 3600 and failed is None,
        "nothing_lost_or_doubled": failed is None and bool(good) and rows_total == len(good) * EXAMS * 4,
        "memory_was_sampled": len(sampler.samples) >= expected_samples * 0.8 and sampler.missed <= expected_samples * len(SERVICES) * 0.02,
        "split_recorded_from_the_start": bool(sampler.samples) and sampler.samples[0]["elapsed_s"] < 60 and set(sampler.samples[0]["containers"]) == set(SERVICES),
        "own_services_flat": memory["own_services_flat"],
        "engine_flat": memory["engine_flat"],
        "database_flat": memory["database_flat"],
        "stand_ins_flat": memory["stand_ins_flat"],
        "ceilings_held": memory["ceilings_held"],
        "own_connections_within_their_pools": conns["own_roles_within_their_pools"],
        "engine_database_stops_growing": engine_db["stops_growing"],
    }
    not_blocking = {"stand_ins_flat"}   # HAPI and Orthanc stand in for client systems: open issues, not blockers
    result = {
        "test": "C8 soak", "result": "pass" if all(checks.values()) else "fail", "checks": checks,
        "blocking_failures": [k for k, ok in checks.items() if not ok and k not in not_blocking],
        "open_issues_not_blocking": [k for k, ok in checks.items() if not ok and k in not_blocking],
        "rule": "memrule.py, agreed 13 December 2026; the engine by " + memrule.ENGINE_RULE, "engine": lt.engine_name(), "started": started.isoformat(timespec="seconds"),
        "hours_asked": a.hours, "hours_run": round(elapsed / 3600, 2), "speed": a.speed, "cycles": len(good), "cycles_with_problems": len(cycles) - len(good),
        "first_problem": failed["problems"] if failed else None,
        "source_messages": source_total, "monitor_rows": rows_total, "lost": 0 if checks["nothing_lost_or_doubled"] else None, "doubled": good[-1]["duplicates_total"] if good else None,
        "source_messages_per_second": round(source_total / elapsed, 2), "monitor_rows_per_second": round(rows_total / elapsed, 2),
        "engine_ack_ms_median_by_cycle": [c["engine_ack_ms"]["median_ms"] for c in good], "engine_ack_ms_p95_by_cycle": [c["engine_ack_ms"]["p95_ms"] for c in good],
        "peak_memory_mib": memory["peak_whole_lab_mib"], "budget_mib": memrule.BUDGET_MIB, "memory_samples": len(sampler.samples), "memory_readings_missed": sampler.missed,
        "memory": memory, "postgres_connections": conns, "engine_database": engine_db, "java_heap_after_gc": heap,
        "monitor_db_growth_kib_per_1000_rows": round((lt.db_size("monitor") - db0) / 1024 / (rows_total / 1000)) if rows_total else None,
        "engine_store_row_kib_per_1000_source_messages": round((engine_store_bytes() - store0) / 1024 / (source_total / 1000)) if source_total else None,
        "engine_db_growth_mib": round((lt.db_size(lt.engine_db()) - db_engine0) / 1048576, 1),
        "stats_pushes": len(pushes) + 1 if pushes else 0, "stats_push_gap_s": {"min": round(min(pushes), 1), "max": round(max(pushes), 1)} if pushes else None,
    }
    RESULT_FILE.write_text(json.dumps(result, indent=2, default=str) + "\n", encoding="utf-8")
    with (lt.LOGS / "connection-results.jsonl").open("a", encoding="utf-8") as f:
        f.write(json.dumps({**result, "seed": "1 and 2, alternating", "at": clock_mod.get().real_now().isoformat(timespec="seconds")}, default=str) + "\n")
    print(json.dumps({k: result[k] for k in ("result", "checks", "blocking_failures", "open_issues_not_blocking", "hours_run", "cycles", "monitor_rows", "peak_memory_mib")}, indent=2), flush=True)
    print(json.dumps({"engine, two-part rule": {"heap": engine_rule["heap"], "outside_heap": engine_rule["outside_heap"], "heap_maximum": engine_rule.get("heap_maximum"),
                                                "what grew most outside the heap (MiB over the window)": {g["region"]: g["rise_mib"] for g in engine_rule.get("outside_heap_grew_most", [])},
                                                "problems": engine_rule.get("problems")}}, indent=2, default=str), flush=True)
    print(json.dumps({"process memory, rise per hour after warm-up": {c: j.get("rise_mib_per_hour", j.get("why")) for c, j in memory["by_container"].items()},
                      "ceiling problems": memory["ceiling_problems"], "connections": {k: conns.get(k) for k in ("open_at_start", "open_at_end", "peak_by_user")},
                      "engine database": engine_db}, indent=2, default=str), flush=True)
    print(f"The soak test {'passed' if result['result'] == 'pass' else 'FAILED'}. Result: {RESULT_FILE}", flush=True)
    return 0 if result["result"] == "pass" else 1


if __name__ == "__main__":
    sys.exit(main())
