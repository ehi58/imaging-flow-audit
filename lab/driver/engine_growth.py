"""Does the engine's memory grow because of our parts? A short test, with and without them.

Our parts inside a client's engine are: the queued copy of each message to the
monitor, the forwarding of each destination's reply through the Outcomes
channel, and the Stats channel. The soak of 12 December 2026 saw the engine's
memory rise about 6 MiB an hour. This test asks whether those parts are why.

    lab\\engine-growth.ps1          runs the three arms below and compares them

  arm "with-1"    the lab as it is                          30 minutes
  arm "without"   Orders and Results only, no monitor parts 30 minutes
  arm "with-2"    the lab as it is, again                   30 minutes

Every arm starts from wiped volumes and a new engine process, plays the same
synthetic days at the same speed, and is sampled every 10 seconds. The first
quarter of an arm is warm-up. A straight line is fitted to the engine's process
memory after it; its rise over the rest of the arm is the arm's figure.

The verdict, fixed before the first run:
  difference = the average rise of the two "with" arms, less the rise of "without"
  noise      = how far the two "with" arms are from each other
  our parts cause the growth   when the difference is over 3 MiB and over the noise
  our parts do not cause it    when the difference is 3 MiB or less and the noise is 3 MiB or less
  undecided                    otherwise
The Java heap after each garbage collection is reported beside it, not judged.
An arm is void if a message was lost, or if the "without" arm sent the monitor anything.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import timedelta
from pathlib import Path

LAB = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(LAB.parent), str(LAB / "tests")]

import labtools as lt  # noqa: E402
from lab.driver import day as day_mod  # noqa: E402
from lab.driver import memrule, sampling, send, soak  # noqa: E402
from monitor import clock as clock_mod  # noqa: E402

ARMS = ("with-1", "without", "with-2")
EVERY_S = 10
DIFFERENCE_LIMIT_MIB = memrule.FLOOR_MIB
RESULT = lt.LOGS / "engine-growth-result.json"


def arm_file(arm: str) -> Path:
    return lt.LOGS / f"engine-growth-{arm}.json"


def run_arm(arm: str, minutes: float, speed: float) -> int:
    parts = "without" if arm == "without" else "with"
    loaded = lt.configure.PARTS_FILE.read_text(encoding="utf-8").strip() if lt.configure.PARTS_FILE.exists() else "?"
    if loaded != parts:
        print(f"Arm {arm} needs the engine loaded {parts} the monitor parts; it was loaded {loaded!r}. Use lab\\engine-growth.ps1.")
        return 2
    engine = lt.configure.connect()
    st = engine.statuses()
    if len(st) != (2 if parts == "without" else 4) or lt.queued_now(st) or lt.monitor_copy_sent(st) or int(lt.admin_sql("monitor", "SELECT count(*) FROM messages")):
        print(f"Arm {arm} needs a new engine on wiped volumes. Found {len(st)} channels, or messages from an earlier run. Use lab\\engine-growth.ps1.")
        return 2
    lt.LOGS.mkdir(exist_ok=True)
    t0 = time.monotonic()
    sampler = sampling.Sampler(t0, soak.SERVICES, f"engine-growth-{arm}", every_s=EVERY_S)
    sampler.sample()
    sampler.start()
    print(f"Engine growth test, arm {arm}: {minutes:g} minutes at lab speed {speed:g}.", flush=True)
    sent, problems, k = 0, [], 0
    try:
        while time.monotonic() - t0 < minutes * 60 and not problems:
            soak.clear_ris_and_pacs()
            c = clock_mod.write_lab_clock(lt.CLOCK_FILE, soak.DAY_START - timedelta(minutes=5), speed)
            clock_mod.use(c)
            time.sleep(1.2)
            d = day_mod.build(soak.SEEDS[k % 2], soak.DAY_START, exams=soak.EXAMS, id_tag=f"G{k:03d}")
            imaged: list = []
            # The DICOM sender needs a lab-host library. It is loaded here, where it is used, so the
            # verdict functions in this file can be imported without it. A missing library still stops the run.
            from lab.driver import xray_unit

            def on_exam(accession):
                try:
                    imaged.append(xray_unit.perform(d, accession))
                except Exception as e:
                    imaged.append({"note": f"{type(e).__name__}: {e}"})

            rows = send.play(d, c, on_exam=on_exam)
            sent += len(rows)
            expect = (k + 1) * soak.EXAMS * 4 if parts == "with" else None
            st = lt.wait_drained(engine, expect_sent=expect, timeout=180)
            at_monitor = int(lt.admin_sql("monitor", "SELECT count(*) FROM messages")) + int(lt.admin_sql("monitor", "SELECT count(*) FROM engine_stats"))
            copies = lt.monitor_copy_sent(st)
            if sum(r["ack"] == "AA" for r in rows) != soak.EXAMS * 2:
                problems.append(f"cycle {k + 1}: the engine acknowledged {sum(r['ack'] == 'AA' for r in rows)} of {len(rows)} messages")
            if lt.queued_now(st):
                problems.append(f"cycle {k + 1}: {lt.queued_now(st)} messages are still queued")
            if parts == "with" and copies != expect:
                problems.append(f"cycle {k + 1}: the engine sent the monitor {copies} copies, expected {expect}")
            if parts == "without" and (copies or at_monitor or len(st) != 2):
                problems.append(f"cycle {k + 1}: the arm without our parts sent the monitor something ({copies} copies, {at_monitor} rows, {len(st)} channels)")
            print(f"  {arm} cycle {k + 1}  {(time.monotonic() - t0) / 60:.1f} min  sent {sent}  engine process "
                  f"{sampler.samples[-1]['containers'].get('oie', {}).get('process', '?')} MiB  {'ok' if not problems else 'PROBLEM: ' + problems[-1]}", flush=True)
            k += 1
    finally:
        sampler.finish()
    elapsed = time.monotonic() - t0
    warm_up = minutes * 60 / 4
    j = memrule.judge(memrule.series(sampler.samples, memrule.ENGINE, "process"), warm_up_s=warm_up)
    out = {"arm": arm, "monitor_parts": parts, "void": bool(problems) or "why" in j, "problems": problems or ([j["why"]] if "why" in j else []), "engine": lt.engine_name(),
           "minutes": round(elapsed / 60, 1), "speed": speed, "cycles": k, "source_messages": sent, "warm_up_minutes": warm_up / 60, "samples": len(sampler.samples),
           "engine_process_memory": j, "java_heap_after_gc": sampling.gc_summary("oie", f"engine-growth-{arm}", warm_up_s=warm_up),
           "engine_parts_first": sampler.samples[0]["containers"].get("oie") if sampler.samples else None, "engine_parts_last": sampler.samples[-1]["containers"].get("oie") if sampler.samples else None,
           "postgres_connections": sampling.connection_summary(sampler.connections), "at": time.strftime("%Y-%m-%dT%H:%M:%S%z")}
    arm_file(arm).write_text(json.dumps(out, indent=2, default=str) + "\n", encoding="utf-8")
    print(json.dumps({k2: out[k2] for k2 in ("arm", "void", "problems", "cycles", "source_messages", "engine_process_memory")}, indent=2, default=str), flush=True)
    return 1 if out["void"] else 0


def compare_arms(arms: dict[str, dict]) -> dict:
    """The verdict from three finished arms. Pure, so it is unit-tested."""
    missing = [a for a in ARMS if a not in arms]
    void = [a for a in ARMS if a in arms and arms[a].get("void")]
    if missing or void:
        return {"verdict": "undecided", "why": f"arms missing: {missing}; arms void: {void}"}
    rise = {a: arms[a]["engine_process_memory"]["rise_mib"] for a in ARMS}
    msgs = {a: arms[a]["source_messages"] for a in ARMS}
    if max(msgs.values()) > min(msgs.values()) * 1.1:
        return {"verdict": "undecided", "why": f"the arms did not carry the same load: {msgs}", "rise_mib": rise}
    difference = (rise["with-1"] + rise["with-2"]) / 2 - rise["without"]
    noise = abs(rise["with-1"] - rise["with-2"])
    if difference > DIFFERENCE_LIMIT_MIB and difference > noise:
        verdict = "our parts cause the growth"
    elif difference <= DIFFERENCE_LIMIT_MIB and noise <= DIFFERENCE_LIMIT_MIB:
        verdict = "our parts do not cause the growth"
    else:
        verdict = "undecided"
    heap = {a: arms[a].get("java_heap_after_gc", {}).get("heap_after_gc_rise_mib_per_hour") for a in ARMS}
    return {"verdict": verdict, "blocks_pr4": verdict == "our parts cause the growth", "difference_mib": round(difference, 1), "noise_mib": round(noise, 1),
            "limit_mib": DIFFERENCE_LIMIT_MIB, "rise_mib": rise, "rise_mib_per_hour": {a: arms[a]["engine_process_memory"]["rise_mib_per_hour"] for a in ARMS},
            "source_messages": msgs, "java_heap_after_gc_rise_mib_per_hour": heap, "minutes_fitted": {a: round(arms[a]["engine_process_memory"]["hours_fitted"] * 60, 1) for a in ARMS}}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--arm", choices=ARMS)
    ap.add_argument("--minutes", type=float, default=30.0)
    ap.add_argument("--speed", type=float, default=240.0)
    ap.add_argument("--compare", action="store_true")
    a = ap.parse_args()
    if a.compare:
        arms = {x: json.loads(arm_file(x).read_text(encoding="utf-8")) for x in ARMS if arm_file(x).exists()}
        out = {"test": "engine growth, with and without the monitor parts", **compare_arms(arms), "at": time.strftime("%Y-%m-%dT%H:%M:%S%z")}
        RESULT.write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8")
        print(json.dumps(out, indent=2))
        return 0 if out["verdict"] == "our parts do not cause the growth" else 1
    if not a.arm:
        ap.error("give --arm or --compare")
    return run_arm(a.arm, a.minutes, a.speed)


if __name__ == "__main__":
    sys.exit(main())
