"""Engine diagnosis: where does the engine's process memory grow?

The 12-hour soak of 13 December 2026 found the engine's process memory rising about 2.8 MiB an hour while
the Java heap's live data stayed level. This run repeats the soak's load on an engine started with Java
native memory tracking, and every 30 minutes asks the Java machine what it has committed, by category.

It is a diagnosis, not a test. It gives no pass or fail, and it is not judged by the memory rule: tracking
costs the engine some speed and a few MiB of its own. Its files start with "diagnosis-", so it never
overwrites a soak's files, and it writes nothing to connection-results.jsonl.

What it can tell apart, after the warm-up hour:
  - a category of the Java machine's own memory that grows (heap committed, class data, threads, compiled
    code, collector, arenas, other allocations);
  - growth outside what the Java machine tracks: the process grows and the tracked total does not. That
    points at memory the C library holds on to, or at a native library.

Start it with lab\\engine-diagnosis.ps1, which starts the lab with lab\\compose.nmt.yaml on wiped volumes.
jcmd comes from a JDK image with the same Java and Alpine versions as the engine (lab\\IMAGES.md).
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import time
from pathlib import Path

LAB = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(LAB.parent), str(LAB / "tests")]

JDK_IMAGE = "eclipse-temurin@sha256:c4ca466f9ff25bdb4d28ff87199655c027d37b00226469e61d53f5fa11aae873"   # 17.0.21.1+2, JDK, Alpine 3.24.4
ENGINE_CONTAINER = "imaging-lab-oie-1"
TMP_VOLUME = "imaging-lab_oie-nmt-tmp"
ENGINE_USER = "10002:65533"
SNAPSHOT_EVERY_S = 1800
STEM = "diagnosis"
NOTABLE_MIB = 3.0   # a category is listed as growing when it rises more than this after the warm-up. A reading aid, not a rule.

_LINE = re.compile(r"^-\s+(?P<name>[A-Za-z][A-Za-z ]*?)\s+\(reserved=(?P<reserved>\d+)KB, committed=(?P<committed>\d+)KB\)")
_TOTAL = re.compile(r"^Total: reserved=(?P<reserved>\d+)KB, committed=(?P<committed>\d+)KB")


def parse_summary(text: str) -> dict:
    """Committed MiB by category from "jcmd <pid> VM.native_memory summary scale=KB". Pure, so it is unit-tested.
    Raises ValueError when the text holds no total: tracking is off, or jcmd did not reach the engine."""
    total, cats = None, {}
    for line in text.splitlines():
        m = _TOTAL.match(line.strip())
        if m:
            total = round(int(m["committed"]) / 1024, 2)
            continue
        m = _LINE.match(line)
        if m:
            cats[m["name"]] = round(int(m["committed"]) / 1024, 2)
    if total is None or not cats:
        raise ValueError("no native memory summary in the text: " + " ".join(text.split())[:200])
    return {"total_committed_mib": total, "committed_mib": cats}


def growth(snapshots: list[dict], warm_up_s: float) -> dict:
    """First snapshot after the warm-up against the last one. Pure, so it is unit-tested.
    Each snapshot: {"elapsed_s", "total_committed_mib", "committed_mib": {...}, "process_mib"}."""
    after = [s for s in snapshots if s["elapsed_s"] >= warm_up_s]
    if len(after) < 2:
        return {"readable": False, "why": f"{len(after)} snapshots after the warm-up; two are needed"}
    a, b = after[0], after[-1]
    hours = (b["elapsed_s"] - a["elapsed_s"]) / 3600
    by_cat = {c: round(b["committed_mib"].get(c, 0.0) - a["committed_mib"].get(c, 0.0), 2) for c in sorted(set(a["committed_mib"]) | set(b["committed_mib"]))}
    tracked = round(b["total_committed_mib"] - a["total_committed_mib"], 2)
    process = round(b["process_mib"] - a["process_mib"], 2) if a.get("process_mib") is not None and b.get("process_mib") is not None else None
    return {"readable": True, "hours": round(hours, 2), "snapshots": len(after),
            "process_rise_mib": process, "tracked_rise_mib": tracked,
            "untracked_rise_mib": round(process - tracked, 2) if process is not None else None,
            "rise_mib_by_category": by_cat,
            "categories_rising_more_than_notable": {c: v for c, v in by_cat.items() if v > NOTABLE_MIB},
            "notable_mib": NOTABLE_MIB,
            "note": "Committed memory is what the Java machine has claimed, not what the process has touched, so the tracked total and the process figure differ by a level. Compare their rises, not their sizes."}


def jcmd(*command: str, timeout: int = 60) -> str:
    """Run one jcmd command against the engine's Java process from the pinned JDK image.
    The container shares the engine's process list and the small /tmp volume, has no network, and runs as the engine's user."""
    pid = subprocess.run(["docker", "exec", ENGINE_CONTAINER, "pidof", "java"], capture_output=True, text=True, timeout=30).stdout.strip()
    if not pid.isdigit():
        raise RuntimeError("the engine's Java process was not found")
    out = subprocess.run(["docker", "run", "--rm", "--network", "none", "--pid", f"container:{ENGINE_CONTAINER}", "--user", ENGINE_USER, "--memory", "128m",
                          "-v", f"{TMP_VOLUME}:/tmp", JDK_IMAGE, "jcmd", pid, *command], capture_output=True, text=True, timeout=timeout)
    if out.returncode != 0:
        raise RuntimeError(f"jcmd failed: {' '.join((out.stdout + out.stderr).split())[:300]}")
    return out.stdout


def main() -> int:
    import labtools as lt
    from lab.driver import memrule, sampling, soak

    ap = argparse.ArgumentParser()
    ap.add_argument("--hours", type=float, default=12.0)
    ap.add_argument("--speed", type=float, default=60.0)
    ap.add_argument("--check", action="store_true", help="only check that tracking is on and jcmd can read it, then stop")
    a = ap.parse_args()
    try:
        first = parse_summary(jcmd("VM.native_memory", "summary", "scale=KB"))
    except Exception as e:
        print(f"Native memory tracking could not be read: {e}\nStart the lab with lab\\engine-diagnosis.ps1 (it uses lab\\compose.nmt.yaml).")
        return 2
    if a.check:
        print(json.dumps({"tracking_on": True, **first}, indent=2))
        return 0
    if lt.engine_name() != lt.configure.MAIN_ENGINE:
        print(f"The diagnosis runs on the lab's main engine only. The engine that is up is {lt.engine_name()}.")
        return 2
    lt.LOGS.mkdir(exist_ok=True)
    snap_dir = lt.LOGS / f"{STEM}-nmt"
    snap_dir.mkdir(exist_ok=True)
    cycles_file, prunes_file, snaps_file, result_file = (lt.LOGS / f"{STEM}-{n}" for n in ("cycles.jsonl", "prunes.jsonl", "nmt.jsonl", "result.json"))
    for f in (cycles_file, prunes_file, snaps_file):
        f.write_text("", encoding="utf-8")
    engine = lt.configure.connect()
    lt.reset(engine)
    t0 = time.monotonic()
    sampler = sampling.Sampler(t0, soak.SERVICES, STEM)
    sampler.sample()
    sampler.start()
    snapshots: list[dict] = []

    def snapshot() -> None:
        n, elapsed = len(snapshots) + 1, time.monotonic() - t0
        try:
            text = jcmd("VM.native_memory", "summary", "scale=KB")
            heap = jcmd("GC.heap_info")
            (snap_dir / f"{n:03d}.txt").write_text(f"elapsed_s {elapsed:.0f}\n\n{text}\n{heap}", encoding="utf-8")
            s = {"snapshot": n, "elapsed_s": round(elapsed), **parse_summary(text),
                 "process_mib": sampler.samples[-1]["containers"].get("oie", {}).get("process") if sampler.samples else None}
        except Exception as e:
            s = {"snapshot": n, "elapsed_s": round(elapsed), "problem": f"{type(e).__name__}: {e}"}
        if "problem" not in s:
            snapshots.append(s)
        with snaps_file.open("a", encoding="utf-8") as f:
            f.write(json.dumps(s) + "\n")
        print(f"  snapshot {n}  {elapsed / 3600:.2f} h  tracked {s.get('total_committed_mib', '?')} MiB  process {s.get('process_mib', '?')} MiB  {s.get('problem', 'ok')}", flush=True)

    print(f"Engine diagnosis: the soak's load at lab speed {a.speed:g} for {a.hours:g} real hours, a tracking snapshot every {SNAPSHOT_EVERY_S // 60} minutes. Not judged.", flush=True)
    cycles, prunes, problems, taken, k = [], [], [], 0, 0
    snapshot()
    try:
        while time.monotonic() - t0 < a.hours * 3600:
            try:
                out = soak.cycle(engine, k, a.speed)
            except Exception as e:
                out = {"cycle": k + 1, "problems": [f"the cycle stopped: {type(e).__name__}: {e}"]}
            cycles.append(out)
            with cycles_file.open("a", encoding="utf-8") as f:
                f.write(json.dumps(out, default=str) + "\n")
            print(f"  cycle {out['cycle']:>2}  {(time.monotonic() - t0) / 3600:.2f} h  {'ok' if not out['problems'] else 'PROBLEM: ' + '; '.join(out['problems'])}", flush=True)
            if out["problems"]:
                problems = out["problems"]
                break
            k += 1
            if time.monotonic() - t0 >= (len(prunes) + 1) * soak.PRUNE_EVERY_S:
                try:
                    pr = soak.prune(engine, len(prunes) + 1, t0)
                except Exception as e:
                    pr = {"prune": len(prunes) + 1, "problem": f"the pruning stopped: {type(e).__name__}: {e}"}
                prunes.append(pr)
                with prunes_file.open("a", encoding="utf-8") as f:
                    f.write(json.dumps(pr, default=str) + "\n")
            if time.monotonic() - t0 >= (taken + 1) * SNAPSHOT_EVERY_S:
                taken += 1
                snapshot()
        snapshot()
    finally:
        sampler.finish()
    elapsed = time.monotonic() - t0
    warm_up = memrule.WARM_UP_S
    result = {"run": "engine diagnosis, native memory tracking on", "judged": False, "engine": lt.engine_name(), "hours_asked": a.hours, "hours_run": round(elapsed / 3600, 2),
              "cycles": len([c for c in cycles if not c["problems"]]), "problems": problems, "snapshots": len(snapshots),
              "growth_after_warm_up": growth(snapshots, warm_up),
              "engine_process_memory": memrule.judge(memrule.series(sampler.samples, memrule.ENGINE, "process"), warm_up_s=warm_up),
              "java_heap_after_gc": sampling.gc_summary("oie", STEM, warm_up_s=warm_up),
              "first_snapshot": snapshots[0] if snapshots else None, "last_snapshot": snapshots[-1] if snapshots else None,
              "limit": "Tracking is on in this run and off in the soak, so the engine here is not the soak's engine exactly. The engine_process_memory figure is for reading beside the soak's, not a verdict."}
    result_file.write_text(json.dumps(result, indent=2, default=str) + "\n", encoding="utf-8")
    print(json.dumps({k2: result[k2] for k2 in ("hours_run", "cycles", "problems", "snapshots", "growth_after_warm_up")}, indent=2, default=str), flush=True)
    print(f"The diagnosis run ended. It gives no pass or fail. Result: {result_file}", flush=True)
    return 1 if problems or not result["growth_after_warm_up"]["readable"] else 0


if __name__ == "__main__":
    sys.exit(main())
