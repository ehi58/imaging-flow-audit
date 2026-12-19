"""The lab's memory rule. Pure arithmetic: it reads samples and gives a verdict.

The rule of 12 December 2026 judged one figure per container, the one
`docker stats` prints. That figure holds file cache and shared buffers, which
grow as data is written and are given back or capped. It could not tell them
from a process that keeps allocating.

This rule, agreed on 13 December 2026 and written before the first run under it:

  1. Process memory is judged, for each container by itself. After the warm-up,
     a straight line is fitted to the container's process memory. The line's
     rise over the rest of the run must be within 5% of the container's
     average, or within 3 MiB, whichever is larger.
  2. Cache is reported and its slope is not judged. It is held to ceilings:
       - what a container cannot give back (process + shared + other) stays
         within 90% of its memory limit;
       - Postgres's shared memory stays within its shared buffers and a quarter;
       - the whole lab's peak, by Docker's own figure, stays within the budget.
  3. A run too short to fit is a fail, never a pass.

It is stricter on real growth than the rule before it: every container is
judged alone, so growth in one cannot hide in the average of nine.
From 19 December 2026 the engine alone is judged in two parts (heap, and
outside the heap). That rule is at the end of this file.
"""
from __future__ import annotations

RISE_LIMIT = 0.05
FLOOR_MIB = 3.0
WARM_UP_S = 3600
MIN_SAMPLES = 20
UNFREEABLE_SHARE_OF_LIMIT = 0.90
POSTGRES_SHARED_BUFFERS_MIB = 128.0
POSTGRES_SHARED_CEILING_MIB = POSTGRES_SHARED_BUFFERS_MIB * 1.25
BUDGET_MIB = 6 * 1024

OWN = ("monitor-listener", "ris", "facility-inbox", "gateway", "tls-sidecar")   # ours: must pass before PR #4 is ready
ENGINE = "oie"                                                                  # our channels run inside it
DATABASE = "postgres"
STAND_INS = ("hapi", "orthanc")                                                 # stand in for client systems: reported, not blocking
PARTS = ("process", "shared", "cache", "other", "usage", "docker", "limit")


def fit(points: list[tuple[float, float]]) -> tuple[float, float]:
    """Least squares. Returns (slope per second, mean of y)."""
    n = len(points)
    mx, my = sum(x for x, _ in points) / n, sum(y for _, y in points) / n
    sxx = sum((x - mx) ** 2 for x, _ in points)
    return (sum((x - mx) * (y - my) for x, y in points) / sxx if sxx else 0.0), my


def judge(points: list[tuple[float, float]], *, warm_up_s: float = WARM_UP_S, floor_mib: float = FLOOR_MIB, min_samples: int = MIN_SAMPLES) -> dict:
    """Is this series flat after the warm-up? `points` are (elapsed seconds, MiB)."""
    pts = [(x, y) for x, y in points if x >= warm_up_s]
    if len(pts) < min_samples:
        return {"flat": False, "why": f"only {len(pts)} samples after the warm-up; the run was too short to judge"}
    slope, mean = fit(pts)
    span_s = pts[-1][0] - pts[0][0]
    rise = slope * span_s
    limit = max(RISE_LIMIT * mean, floor_mib)
    return {"flat": rise <= limit, "samples": len(pts), "hours_fitted": round(span_s / 3600, 2), "average_mib": round(mean, 1), "rise_mib": round(rise, 1),
            "rise_mib_per_hour": round(slope * 3600, 2), "limit_mib": round(limit, 1), "first_mib": pts[0][1], "last_mib": pts[-1][1]}


def series(samples: list[dict], container: str, part: str) -> list[tuple[float, float]]:
    return [(s["elapsed_s"], s["containers"][container][part]) for s in samples if container in s["containers"]]


def verdict(samples: list[dict], containers: tuple[str, ...], *, warm_up_s: float = WARM_UP_S, min_samples: int = MIN_SAMPLES) -> dict:
    """The whole rule over a run.

    `samples`: [{"elapsed_s": 12.0, "containers": {"oie": {"process": .., "shared": .., "cache": .., "other": .., "usage": .., "docker": .., "limit": ..}}}]
    """
    per, ceilings = {}, []
    for c in containers:
        pts = series(samples, c, "process")
        missing = len(samples) - len(pts)
        j = judge(pts, warm_up_s=warm_up_s, min_samples=min_samples)
        if missing > len(samples) * 0.2:
            j = {"flat": False, "why": f"{missing} of {len(samples)} samples have no reading for this container"}
        first = next((s["containers"][c] for s in samples if c in s["containers"]), None)
        last = next((s["containers"][c] for s in reversed(samples) if c in s["containers"]), None)
        j["first_sample"], j["last_sample"] = first, last
        j["first_sample_at_s"] = next((s["elapsed_s"] for s in samples if c in s["containers"]), None)
        for part in ("shared", "cache", "other"):   # reported, not judged
            p = [(x, y) for x, y in series(samples, c, part) if x >= warm_up_s]
            j[f"{part}_rise_mib_per_hour"] = round(fit(p)[0] * 3600, 2) if len(p) >= min_samples else None
        if pts:
            unfreeable = max(v["process"] + v["shared"] + v["other"] for s in samples if (v := s["containers"].get(c)))
            limit = last["limit"] if last else 0
            j["peak_unfreeable_mib"], j["limit_mib_of_container"] = round(unfreeable, 1), limit
            if not limit or limit > 1e6:
                ceilings.append(f"{c}: no memory limit is set on the container")
            elif unfreeable > UNFREEABLE_SHARE_OF_LIMIT * limit:
                ceilings.append(f"{c}: {unfreeable:.0f} MiB that cannot be given back, over 90% of its {limit:.0f} MiB limit")
        per[c] = j
    if DATABASE in containers:
        shared = max((y for _, y in series(samples, DATABASE, "shared")), default=0.0)
        if shared > POSTGRES_SHARED_CEILING_MIB:
            ceilings.append(f"postgres: shared memory reached {shared:.0f} MiB, over its ceiling of {POSTGRES_SHARED_CEILING_MIB:.0f} MiB")
    peak = max((sum(v["docker"] for v in s["containers"].values()) for s in samples), default=0.0)
    if not 0 < peak <= BUDGET_MIB:
        ceilings.append(f"whole lab: peak {peak:.0f} MiB against a budget of {BUDGET_MIB} MiB")
    group = lambda names: all(per[n]["flat"] for n in names if n in per) and all(n in per for n in names if n in containers)  # noqa: E731
    return {
        "by_container": per, "ceiling_problems": ceilings, "peak_whole_lab_mib": round(peak),
        "own_services_flat": group(OWN), "engine_flat": group((ENGINE,)), "database_flat": group((DATABASE,)), "stand_ins_flat": group(STAND_INS),
        "ceilings_held": not ceilings,
        "growing": {c: j.get("rise_mib_per_hour") for c, j in per.items() if not j["flat"]},
        "limits": {"warm_up_hours": warm_up_s / 3600, "rise_limit_share_of_average": RISE_LIMIT, "floor_mib": FLOOR_MIB, "min_samples": min_samples,
                   "unfreeable_share_of_limit": UNFREEABLE_SHARE_OF_LIMIT, "postgres_shared_ceiling_mib": POSTGRES_SHARED_CEILING_MIB, "budget_mib": BUDGET_MIB},
    }


# ---------------------------------------------------------------------------------------------------------
# The engine's rule, in two parts. Proposed on 18 December 2026, approved by Ehi on 19 December 2026, before
# any run under it. From then on the soak's engine verdict is this rule. Every other container keeps the
# rule above. docs/lab/engine.md gives the reasons and the numbers.
#
# The engine runs on its normal settings and is judged in two parts:
#   a. Heap. One full collection is forced at the 1-hour baseline and one at the end. The heap in use right
#      after the second must not exceed the heap in use right after the first by more than the 3 MiB floor.
#   b. Outside the heap. Process memory minus the heap's resident size (all heap regions), read in the same
#      sample. The rule above is applied to that figure: fitted rise after the baseline within 5% of its
#      average, or within 3 MiB, whichever is larger.
#   c. The address-range reading and the first forced collection are taken at the baseline, so their
#      one-time cost is in the memory before the measured window starts. Part b's window starts at the
#      first sample after they are done.
# Hard limits, unchanged: what the engine cannot give back stays within 90% of its 1,024 MiB limit (the
# ceiling above, 922 MiB), and the heap's maximum stays 512 MiB.
# ---------------------------------------------------------------------------------------------------------
ENGINE_HEAP_MAXIMUM_MIB = 512.0
ENGINE_RULE = "two parts (heap, outside the heap), approved 19 December 2026"


def judge_live_heap(first_mib: float | None, second_mib: float | None, *, floor_mib: float = FLOOR_MIB) -> dict:
    """Part a. Heap in use right after the forced full collection at the baseline, and after the one at the end."""
    if first_mib is None or second_mib is None:
        return {"level": False, "why": "a forced full collection has no reading; the heap part cannot be judged"}
    rise = second_mib - first_mib
    return {"level": rise <= floor_mib, "live_after_first_mib": first_mib, "live_after_second_mib": second_mib, "rise_mib": round(rise, 2), "limit_mib": floor_mib}


def outside_heap(process: list[tuple[float, float]], heap_resident: list[tuple[float, float]]) -> tuple[list[tuple[float, float]], int]:
    """Process memory minus the heap's resident size, for samples that hold both. Returns (points, process samples with no heap reading)."""
    heap = dict(heap_resident)
    points = [(x, round(y - heap[x], 2)) for x, y in process if x in heap]
    return points, len(process) - len(points)


def judge_engine(process: list[tuple[float, float]], heap_resident: list[tuple[float, float]], live_first_mib: float | None, live_second_mib: float | None,
                 *, warm_up_s: float = WARM_UP_S, min_samples: int = MIN_SAMPLES) -> dict:
    """Both parts. The engine passes only when both pass. A missing reading is a fail, never a pass.
    `warm_up_s` is where part b's window starts: the baseline, never earlier than the warm-up."""
    warm_up_s = max(warm_up_s, WARM_UP_S)
    late = [p for p in process if p[0] >= warm_up_s]   # the heap's range is first read at the baseline, so earlier samples are not judged
    points, missing = outside_heap(late, heap_resident)
    b = judge(points, warm_up_s=warm_up_s, min_samples=min_samples)
    if missing > len(late) * 0.2:
        b = {"flat": False, "why": f"{missing} of {len(late)} samples after the baseline have no reading of the heap's resident size"}
    a = judge_live_heap(live_first_mib, live_second_mib)
    return {"rule": ENGINE_RULE, "heap": a, "outside_heap": b, "engine_flat": bool(a["level"] and b["flat"])}


def with_engine_rule(memory: dict, engine: dict) -> dict:
    """Put the engine's two-part verdict into the whole-run verdict. The single-figure result for the engine stays, as a figure to read."""
    out = dict(memory)
    out["engine_flat"] = bool(engine["engine_flat"])
    out["engine_rule"] = engine
    out["growing"] = {c: v for c, v in memory["growing"].items() if c != ENGINE}
    if not engine["engine_flat"]:
        out["growing"][ENGINE] = engine.get("outside_heap", {}).get("rise_mib_per_hour")
    if ENGINE in memory["by_container"]:
        out["by_container"] = {**memory["by_container"], ENGINE: {**memory["by_container"][ENGINE], "flat_is_not_the_verdict": "the engine is judged by engine_rule; this single figure is reported only"}}
    return out
