"""Apply the engine's two-part rule (memrule.py, approved 19 December 2026) to a saved diagnosis run. Reads files only.

    python lab/driver/engine_rule_check.py lab/logs/diagnosis-2026-12-14 diagnosis
    python lab/driver/engine_rule_check.py lab/logs/cause-test-2026-12-15 diagnosis-pretouch

The saved runs were not made for this rule, so two things differ from it, and the output says so:
  - the heap's resident size was read every 30 minutes, not in every 30-second sample. Between two snapshots
    it is taken as a straight line. The rule itself needs the reading in every sample;
  - no full collection was forced. The full collections the engine ran by itself are listed instead.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from lab.driver import engine_diagnosis as ed, memrule  # noqa: E402

_GEN = re.compile(r"(def new|tenured) generation\s+total \d+K, used \d+K \[0x([0-9a-f]+), 0x[0-9a-f]+, 0x([0-9a-f]+)\)")


def heap_range(heap_info: str) -> tuple[int, int]:
    """The heap's reserved address range from "jcmd GC.heap_info" (Serial collector: two generations). Pure."""
    gens = [(int(m[2], 16), int(m[3], 16)) for m in _GEN.finditer(heap_info)]
    if len(gens) < 2:
        raise ValueError("the two generations were not found in the heap information")
    return min(a for a, _ in gens), max(b for _, b in gens)


def heap_resident_mib(smaps_text: str, lo: int, hi: int) -> float:
    """Resident MiB of every region that starts inside the heap's range. Pure."""
    return round(sum(r["rss_kb"] for r in ed.parse_smaps(smaps_text) if lo <= int(r["range"].split("-")[0], 16) < hi) / 1024, 2)


def interpolate(points: list[tuple[float, float]], xs: list[float]) -> list[tuple[float, float]]:
    """Straight lines between the points; nothing outside the first and last point. Pure."""
    out, i = [], 0
    for x in xs:
        if not points or x < points[0][0] or x > points[-1][0]:
            continue
        while i + 1 < len(points) - 1 and points[i + 1][0] < x:
            i += 1
        (x0, y0), (x1, y1) = points[i], points[min(i + 1, len(points) - 1)]
        out.append((x, round(y0 + (y1 - y0) * (x - x0) / (x1 - x0), 2) if x1 > x0 else y0))
    return out


def main() -> int:
    folder, stem = Path(sys.argv[1]), sys.argv[2]
    until_s = float(sys.argv[3]) if len(sys.argv) > 3 else None
    snaps = [json.loads(x) for x in (folder / f"{stem}-nmt.jsonl").read_text(encoding="utf-8").splitlines() if x.strip()]
    heap = []
    for s in snaps:
        if "problem" in s:
            continue
        n = s["snapshot"]
        lo, hi = heap_range((folder / f"{stem}-nmt" / f"{n:03d}.txt").read_text(encoding="utf-8"))
        heap.append((float(s["elapsed_s"]), heap_resident_mib((folder / f"{stem}-nmt" / f"{n:03d}-proc.txt").read_text(encoding="utf-8").split("@@smaps", 1)[1], lo, hi)))
    lines = (folder / f"{stem}-memory-split.tsv").read_text(encoding="utf-8").splitlines()
    col = lines[0].split("\t").index("process")
    process = [(float(c[0]), float(c[col])) for c in (ln.split("\t") for ln in lines[1:]) if c[1] == "oie"]
    if until_s:
        process = [p for p in process if p[0] <= until_s]
    heap_each = interpolate(sorted(set(heap)), [x for x, _ in process])
    points, missing = memrule.outside_heap(process, heap_each)
    gc = [ln.split("\t") for ln in (folder / f"{stem}-gc-oie.tsv").read_text(encoding="utf-8").splitlines()[1:]]
    full = [{"uptime_h": round(float(g[0]) / 3600, 2), "before_mib": int(g[3]), "after_mib": int(g[4])} for g in gc if "Full" in g[2]]
    out = {"run": f"{folder.name}/{stem}", "rule": memrule.ENGINE_RULE, "judged": False, "fitted_until_s": until_s,
           "heap_range": [hex(lo), hex(hi)], "heap_resident_mib_at_snapshots": heap,
           "old_single_rule_on_process_memory": memrule.judge(process),
           "part_b_outside_heap": memrule.judge(points), "process_samples_without_a_heap_figure": missing,
           "part_b_note": "heap resident size is a straight line between half-hour snapshots here; the rule needs it in every sample",
           "part_a_heap": {"forced_full_collections": 0, "full_collections_the_engine_ran": full,
                           "note": "no collection was forced at the baseline or at the end, so part a cannot be judged on this run"}}
    print(json.dumps(out, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
