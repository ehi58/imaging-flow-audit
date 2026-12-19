"""What the soak and the engine growth test record while they run.

Every 30 seconds, from the first second:
  - each container's memory, split into process memory, shared memory, file cache and the rest;
  - the open Postgres connections, by database, user and state.
Each line is written at once, so a run that dies keeps its samples.
After the run, the Java heap after each garbage collection is read from the containers' logs.
"""
from __future__ import annotations

import re
import subprocess
import sys
import threading
import time
from pathlib import Path

LAB = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(LAB.parent), str(LAB / "tests")]

import labtools as lt  # noqa: E402
from lab.driver import dockerapi, memrule  # noqa: E402

SAMPLE_EVERY_S = 30
CONNECTIONS_SQL = ("SELECT datname || '|' || usename || '|' || coalesce(state, '') || '|' || count(*) FROM pg_stat_activity "
                   "WHERE backend_type = 'client backend' AND pid <> pg_backend_pid() GROUP BY datname, usename, state ORDER BY 1")
# The roles our own services log in with, and the most connections each may hold open: its pool's size.
OWN_ROLES = {"monitor_rw": 2, "ris_rw": 2}
GC_LINE = re.compile(r"\[(\d+(?:\.\d+)?)s\].*?GC\((\d+)\) (Pause [A-Za-z ]+?)(?: \(.*\))? (\d+)M->(\d+)M\((\d+)M\)")


class Sampler(threading.Thread):
    def __init__(self, t0: float, services: tuple[str, ...], stem: str, *, postgres: bool = True, every_s: float = SAMPLE_EVERY_S, after: dict | None = None):
        super().__init__(daemon=True)
        self.t0, self.services, self.postgres, self.every_s = t0, services, postgres, every_s
        self.after = after or {}               # {service: function(elapsed_s)}, called right after that service's reading
        self.samples: list[dict] = []          # the memory rule's input
        self.connections: list[dict] = []      # {"elapsed_s", "rows": [(db, user, state, n)]}
        self.missed = 0
        self.stop = threading.Event()
        self.memory_file, self.split_file, self.connections_file = (lt.LOGS / f"{stem}-{n}.tsv" for n in ("memory", "memory-split", "connections"))
        self.memory_file.write_text("elapsed_s\ttotal_mib\t" + "\t".join(services) + "\n", encoding="utf-8")
        self.split_file.write_text("elapsed_s\tcontainer\t" + "\t".join(memrule.PARTS) + "\n", encoding="utf-8")
        self.connections_file.write_text("elapsed_s\tdatabase\tuser\tstate\topen\n", encoding="utf-8")

    def sample(self) -> None:
        at = round(time.monotonic() - self.t0, 1)
        per = {}
        for s in self.services:
            try:
                per[s] = dockerapi.container_memory(f"imaging-lab-{s}-1")
                if s in self.after:
                    self.after[s](at)   # it handles its own failures: a missed extra reading never drops the memory reading
            except Exception as e:
                self.missed += 1
                print(f"  (no memory reading for {s}: {type(e).__name__}: {str(e)[:120]})", flush=True)
        if per:
            self.samples.append({"elapsed_s": at, "containers": per})
            with self.split_file.open("a", encoding="utf-8") as f:
                for s, p in per.items():
                    f.write(f"{at}\t{s}\t" + "\t".join(str(p[k]) for k in memrule.PARTS) + "\n")
            with self.memory_file.open("a", encoding="utf-8") as f:
                f.write(f"{at}\t{round(sum(p['docker'] for p in per.values()), 1)}\t" + "\t".join(str(per[s]["docker"]) if s in per else "" for s in self.services) + "\n")
        if self.postgres:
            try:
                rows = [tuple(line.split("|")) for line in lt.admin_sql("postgres", CONNECTIONS_SQL).splitlines() if line.count("|") == 3]
                self.connections.append({"elapsed_s": at, "rows": rows})
                with self.connections_file.open("a", encoding="utf-8") as f:
                    for db, user, state, n in rows:
                        f.write(f"{at}\t{db}\t{user}\t{state}\t{n}\n")
                    if not rows:
                        f.write(f"{at}\t\t\t\t0\n")
            except Exception as e:
                print(f"  (no connection count: {type(e).__name__})", flush=True)

    def run(self) -> None:
        while not self.stop.is_set():
            self.sample()
            self.stop.wait(self.every_s)

    def finish(self) -> None:
        self.stop.set()
        self.join(timeout=120)

    def lab_total_now(self):
        return round(sum(p["docker"] for p in self.samples[-1]["containers"].values()), 1) if self.samples else "?"


def connection_summary(connections: list[dict]) -> dict:
    """Open connections at the start and the end, the peak of each of our own roles, and whether each stayed within its pool."""
    def by_user(sample):
        out: dict[str, int] = {}
        for _db, user, _state, n in sample["rows"]:
            out[user] = out.get(user, 0) + int(n)
        return out
    if not connections:
        return {"sampled": False, "own_roles_within_their_pools": False, "why": "no connection count was recorded"}
    peaks: dict[str, int] = {}
    for s in connections:
        for user, n in by_user(s).items():
            peaks[user] = max(peaks.get(user, 0), n)
    seen = {u for u in OWN_ROLES if u in peaks}
    ok = all(peaks.get(u, 0) <= cap for u, cap in OWN_ROLES.items())
    return {"sampled": True, "samples": len(connections), "open_at_start": by_user(connections[0]), "open_at_end": by_user(connections[-1]),
            "total_at_start": sum(by_user(connections[0]).values()), "total_at_end": sum(by_user(connections[-1]).values()),
            "peak_by_user": peaks, "pool_size_by_own_role": OWN_ROLES,
            # A role that was never seen connected proves nothing about its pool: that is a fail, not a pass.
            "own_roles_seen": sorted(seen), "own_roles_within_their_pools": ok and seen == set(OWN_ROLES)}


def gc_points(log_text: str) -> list[dict]:
    """The Java heap after each garbage collection, from unified GC log lines (-Xlog:gc)."""
    return [{"uptime_s": float(m[1]), "gc": int(m[2]), "kind": m[3].strip(), "before_mib": int(m[4]), "after_mib": int(m[5]), "heap_mib": int(m[6])}
            for m in GC_LINE.finditer(log_text)]


def gc_summary(service: str, stem: str, *, warm_up_s: float) -> dict:
    """Read a container's log, save the heap after each collection, and fit its rise. Reported, not judged."""
    r = subprocess.run([lt.DOCKER, "logs", f"imaging-lab-{service}-1"], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300)
    pts = gc_points(r.stdout + "\n" + r.stderr)
    path = lt.LOGS / f"{stem}-gc-{service}.tsv"
    path.write_text("uptime_s\tgc\tkind\tbefore_mib\tafter_mib\theap_mib\n" + "".join(f"{p['uptime_s']}\t{p['gc']}\t{p['kind']}\t{p['before_mib']}\t{p['after_mib']}\t{p['heap_mib']}\n" for p in pts), encoding="utf-8")
    if not pts:
        return {"logged": False, "why": "no garbage collection line was found in the container's log"}
    start = pts[0]["uptime_s"] + warm_up_s
    late = [(p["uptime_s"], float(p["after_mib"])) for p in pts if p["uptime_s"] >= start]
    out = {"logged": True, "collections": len(pts), "kinds": sorted({p["kind"] for p in pts}), "heap_after_first_mib": pts[0]["after_mib"], "heap_after_last_mib": pts[-1]["after_mib"],
           "heap_size_last_mib": pts[-1]["heap_mib"], "lowest_after_in_last_tenth_mib": min(p["after_mib"] for p in pts[-max(1, len(pts) // 10):])}
    if len(late) >= 10:
        slope, mean = memrule.fit(late)
        out.update(collections_after_warm_up=len(late), heap_after_gc_rise_mib_per_hour=round(slope * 3600, 2), heap_after_gc_average_mib=round(mean, 1))
    else:
        out["why_no_fit"] = f"only {len(late)} collections after the warm-up"
    return out
