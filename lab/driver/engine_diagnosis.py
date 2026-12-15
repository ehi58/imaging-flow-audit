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
import threading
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
            **{f"{k}_change": round(b[k] - a[k], 2) for k in ("rss_mib", "rss_anon_mib", "rss_file_mib", "threads", "tmp_kb", "regions") if a.get(k) is not None and b.get(k) is not None},
            "baseline_snapshot": a.get("snapshot"), "baseline_elapsed_s": a["elapsed_s"], "last_snapshot": b.get("snapshot"),
            "categories_rising_more_than_notable": {c: v for c, v in by_cat.items() if v > NOTABLE_MIB},
            "notable_mib": NOTABLE_MIB,
            "note": "Committed memory is what the Java machine has claimed, not what the process has touched, so the tracked total and the process figure differ by a level. Compare their rises, not their sizes."}


_REGION = re.compile(r"^(?P<range>[0-9a-f]+-[0-9a-f]+)\s+(?P<perms>\S{4})\s+\S+\s+\S+\s+\S+\s*(?P<path>.*)$")
_SMAPS_FIELDS = {"Size": "size_kb", "Rss": "rss_kb", "Anonymous": "anon_kb"}


def parse_smaps(text: str) -> list[dict]:
    """The memory regions of one process from /proc/<pid>/smaps. Pure, so it is unit-tested.
    A region with no file behind it is named "[anonymous]". Raises ValueError when the text holds no region."""
    regions, cur = [], None
    for line in text.splitlines():
        m = _REGION.match(line)
        if m:
            cur = {"range": m["range"], "perms": m["perms"], "path": m["path"].strip() or "[anonymous]", "size_kb": 0, "rss_kb": 0, "anon_kb": 0}
            regions.append(cur)
            continue
        key, _, rest = line.partition(":")
        if cur is not None and key in _SMAPS_FIELDS and rest.split():
            cur[_SMAPS_FIELDS[key]] = int(rest.split()[0])
    if not regions:
        raise ValueError("no memory region in the text: " + " ".join(text.split())[:200])
    return regions


def largest_regions(regions: list[dict], n: int = 5) -> list[dict]:
    """The n regions with the most resident memory, largest first. Pure."""
    return sorted(regions, key=lambda r: r["rss_kb"], reverse=True)[:n]


def parse_readings(text: str) -> dict:
    """What engine_readings() printed, as figures. Pure, so it is unit-tested."""
    parts, name = {}, None
    for line in text.splitlines():
        if line.startswith("@@"):
            name = line[2:].strip()
            parts[name] = []
        elif name is not None:
            parts[name].append(line)
    status = {k.strip(): v.strip() for k, _, v in (ln.partition(":") for ln in parts.get("status", [])) if v}
    kb = lambda key: round(int(status[key].split()[0]) / 1024, 2) if key in status else None
    regions = parse_smaps("\n".join(parts.get("smaps", [])))
    return {"rss_mib": kb("VmRSS"), "rss_anon_mib": kb("RssAnon"), "rss_file_mib": kb("RssFile"), "rss_shmem_mib": kb("RssShmem"),
            "threads": int(status["Threads"]) if "Threads" in status else None,
            "tmp_kb": int(parts["tmp_kb"][0]) if parts.get("tmp_kb") else None,
            "tmp_files": int(parts["tmp_files"][0]) if parts.get("tmp_files") else None,
            "tmp_mount": " ".join(parts.get("mount", [])).strip() or None,
            "regions": len(regions), "smaps_rss_mib": round(sum(r["rss_kb"] for r in regions) / 1024, 2),
            "largest_regions": largest_regions(regions)}


_READINGS = ('p=$(pidof java); echo "@@status"; cat /proc/$p/status; echo "@@tmp_kb"; du -sk /tmp | cut -f1; '
             'echo "@@tmp_files"; find /tmp -mindepth 1 | wc -l; echo "@@mount"; grep " /tmp " /proc/mounts; echo "@@smaps"; cat /proc/$p/smaps')


def engine_readings() -> str:
    """Read, inside the engine's container, the Java process's status and memory regions and the size of /tmp. Reads only."""
    out = subprocess.run(["docker", "exec", ENGINE_CONTAINER, "sh", "-c", _READINGS], capture_output=True, text=True, timeout=60)
    if out.returncode != 0 or "@@smaps" not in out.stdout:
        raise RuntimeError(f"the engine's readings failed: {' '.join((out.stdout[-200:] + out.stderr).split())[:300]}")
    return out.stdout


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


def host_free_gb() -> float | None:
    """Free physical memory on this Windows host, in GB. None where it cannot be read. Reads only."""
    try:
        import ctypes

        class Status(ctypes.Structure):
            _fields_ = [("length", ctypes.c_ulong), ("load", ctypes.c_ulong), ("total", ctypes.c_ulonglong), ("avail", ctypes.c_ulonglong),
                        ("a", ctypes.c_ulonglong), ("b", ctypes.c_ulonglong), ("c", ctypes.c_ulonglong), ("d", ctypes.c_ulonglong), ("e", ctypes.c_ulonglong)]
        s = Status()
        s.length = ctypes.sizeof(Status)
        if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(s)):
            return None
        return round(s.avail / 1024 ** 3, 2)
    except Exception:
        return None


def host_free_sampler(path: Path, t0: float, stop: threading.Event, every_s: float = 30.0) -> threading.Thread:
    """Write the host's free memory to a file every 30 seconds, from the start of the run, until stop is set."""
    path.write_text("elapsed_s\ttime\tfree_gb\n", encoding="utf-8")

    def loop() -> None:
        while True:
            with path.open("a", encoding="utf-8") as f:
                f.write(f"{time.monotonic() - t0:.0f}\t{time.strftime('%H:%M:%S')}\t{host_free_gb()}\n")
            if stop.wait(every_s):
                return
    t = threading.Thread(target=loop, daemon=True)
    t.start()
    return t


def main() -> int:
    import labtools as lt
    from lab.driver import memrule, sampling, soak

    ap = argparse.ArgumentParser()
    ap.add_argument("--hours", type=float, default=12.0)
    ap.add_argument("--speed", type=float, default=60.0)
    ap.add_argument("--check", action="store_true", help="only check that tracking is on and jcmd can read it, then stop")
    ap.add_argument("--stem", default=STEM, help="the start of this run's file names in lab\\logs")
    ap.add_argument("--address-ranges", action="store_true", help="save jcmd VM.info once, right after the 1-hour baseline")
    ap.add_argument("--label", default="engine diagnosis, native memory tracking on")
    a = ap.parse_args()
    stem = a.stem
    try:
        first = parse_summary(jcmd("VM.native_memory", "summary", "scale=KB"))
        first_readings = parse_readings(engine_readings())
    except Exception as e:
        print(f"Native memory tracking could not be read: {e}\nStart the lab with lab\\engine-diagnosis.ps1 (it uses lab\\compose.nmt.yaml).")
        return 2
    if a.check:
        print(json.dumps({"tracking_on": True, **first, "readings": first_readings}, indent=2))
        return 0
    if lt.engine_name() != lt.configure.MAIN_ENGINE:
        print(f"The diagnosis runs on the lab's main engine only. The engine that is up is {lt.engine_name()}.")
        return 2
    lt.LOGS.mkdir(exist_ok=True)
    snap_dir = lt.LOGS / f"{stem}-nmt"
    snap_dir.mkdir(exist_ok=True)
    cycles_file, prunes_file, snaps_file, result_file = (lt.LOGS / f"{stem}-{n}" for n in ("cycles.jsonl", "prunes.jsonl", "nmt.jsonl", "result.json"))
    for f in (cycles_file, prunes_file, snaps_file):
        f.write_text("", encoding="utf-8")
    engine = lt.configure.connect()
    lt.reset(engine)
    t0 = time.monotonic()
    sampler = sampling.Sampler(t0, soak.SERVICES, stem)
    host_stop = threading.Event()
    host_free_sampler(lt.LOGS / f"{stem}-host-free.tsv", t0, host_stop)
    sampler.sample()
    sampler.start()
    snapshots: list[dict] = []
    state = {"n": 0, "baseline": False}

    def snapshot() -> None:
        state["n"] += 1
        n, elapsed = state["n"], time.monotonic() - t0
        try:
            text = jcmd("VM.native_memory", "summary", "scale=KB")
            heap = jcmd("GC.heap_info")
            diff = ""
            if state["baseline"]:
                diff = "\n" + jcmd("VM.native_memory", "summary.diff", "scale=KB")
            elif elapsed >= memrule.WARM_UP_S:   # the 1-hour mark: the Java machine keeps this snapshot as its own baseline too
                diff = "\n" + jcmd("VM.native_memory", "baseline")
                state["baseline"] = True
                if a.address_ranges:   # once: the heap, class space and code cache address ranges, to label the regions
                    (snap_dir / f"{n:03d}-vm-info.txt").write_text(jcmd("VM.info"), encoding="utf-8")
            (snap_dir / f"{n:03d}.txt").write_text(f"elapsed_s {elapsed:.0f}\n\n{text}\n{heap}{diff}", encoding="utf-8")
            raw = engine_readings()
            (snap_dir / f"{n:03d}-proc.txt").write_text(f"elapsed_s {elapsed:.0f}\n{raw}", encoding="utf-8")
            s = {"snapshot": n, "elapsed_s": round(elapsed), **parse_summary(text),
                 "process_mib": sampler.samples[-1]["containers"].get("oie", {}).get("process") if sampler.samples else None,
                 **parse_readings(raw)}
        except Exception as e:
            s = {"snapshot": n, "elapsed_s": round(elapsed), "problem": f"{type(e).__name__}: {e}"}
        if "problem" not in s:
            snapshots.append(s)
        with snaps_file.open("a", encoding="utf-8") as f:
            f.write(json.dumps(s) + "\n")
        top = "; ".join(f"{r['path'].rsplit('/', 1)[-1]} {r['rss_kb'] / 1024:.1f}" for r in s.get("largest_regions", []))
        print(f"  snapshot {n}  {elapsed / 3600:.2f} h  tracked {s.get('total_committed_mib', '?')} MiB  process {s.get('process_mib', '?')} MiB  resident {s.get('rss_mib', '?')} MiB  "
              f"threads {s.get('threads', '?')}  /tmp {s.get('tmp_kb', '?')} kB  largest regions (MiB): {top or '?'}  {s.get('problem', 'ok')}", flush=True)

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
        host_stop.set()
    elapsed = time.monotonic() - t0
    warm_up = memrule.WARM_UP_S
    result = {"run": a.label, "judged": False, "engine": lt.engine_name(), "hours_asked": a.hours, "hours_run": round(elapsed / 3600, 2),
              "cycles": len([c for c in cycles if not c["problems"]]), "problems": problems, "snapshots": len(snapshots), "snapshots_asked": state["n"],
              "tmp_mount_in_engine": first_readings["tmp_mount"],
              "growth_after_warm_up": growth(snapshots, warm_up),
              "engine_process_memory": memrule.judge(memrule.series(sampler.samples, memrule.ENGINE, "process"), warm_up_s=warm_up),
              "java_heap_after_gc": sampling.gc_summary("oie", stem, warm_up_s=warm_up),
              "first_snapshot": snapshots[0] if snapshots else None, "last_snapshot": snapshots[-1] if snapshots else None,
              "limit": "Tracking is on in this run and off in the soak, so the engine here is not the soak's engine exactly. The engine_process_memory figure is for reading beside the soak's, not a verdict."}
    result_file.write_text(json.dumps(result, indent=2, default=str) + "\n", encoding="utf-8")
    print(json.dumps({k2: result[k2] for k2 in ("hours_run", "cycles", "problems", "snapshots", "growth_after_warm_up")}, indent=2, default=str), flush=True)
    print(f"The diagnosis run ended. It gives no pass or fail. Result: {result_file}", flush=True)
    return 1 if problems or not result["growth_after_warm_up"]["readable"] else 0


if __name__ == "__main__":
    sys.exit(main())
