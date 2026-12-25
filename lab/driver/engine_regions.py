"""What the soak reads from the engine for the two-part engine rule (approved 19 December 2026).

The engine runs on its normal settings: no Java option is added and native memory tracking stays off.
Three readings are taken, and none of them writes to the engine:

  1. In every 30-second memory sample, the engine's memory regions from /proc/<pid>/smaps, read inside the
     engine's container. From them: the heap's resident size (part b of the rule), and the resident size of
     the code cache and of each other region labelled at the baseline.
  2. At the 1-hour baseline, once: the address ranges (jcmd VM.info), then a forced full collection
     (jcmd GC.run) and the heap in use right after it (jcmd GC.heap_info). Part a's first figure.
  3. At the end, once: a second forced full collection and the heap in use right after it. Part a's second.

jcmd comes from the JDK image pinned in lab\\IMAGES.md, run beside the engine for a few seconds, with no
network, as the engine's user. It reaches the engine through the small /tmp volume both mount
(lab\\compose.jcmd.yaml, started by lab\\up.ps1 -JcmdAccess).

Labels. A region is labelled by where it starts:
  - "java heap", "code cache ...", "class space", "class data archive", "card table": ranges from VM.info;
  - "C library heap" and "main stack": the kernel's own names, [heap] and [stack];
  - "mapped files": every region with a file behind it;
  - "anonymous at <address>": each region with no file behind it that held 1 MiB or more at the baseline
    and is none of the above. The readings cannot say what such a region is;
  - "other anonymous": every other region with no file: small at the baseline, or mapped since.
The labels cover every region once, so their anonymous memory adds up to the Java process's.

The C library unmaps and maps its unnamed regions as it works, so memory moves between an "anonymous at"
label and "other anonymous" without any growth (seen on the saved run of 15 December: 18 MiB left the
labelled regions and 20 MiB appeared under "other anonymous"). The report therefore adds them up as
"all unnamed anonymous regions together" when it names what grew, and keeps each label as detail.
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
import threading
from pathlib import Path

LAB = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(LAB.parent)]

from lab.driver import engine_diagnosis as ed  # noqa: E402
from lab.driver import memrule  # noqa: E402

LABEL_FROM_MIB = 1.0          # an unnamed region this large at the baseline gets its own label
HEAP = "java heap"
OTHER = "other anonymous"
UNNAMED = "all unnamed anonymous regions together"
FILES = "mapped files"

_GEN = re.compile(r"(def new|tenured) generation\s+total (\d+)K, used (\d+)K \[0x([0-9a-f]+), 0x[0-9a-f]+, 0x([0-9a-f]+)\)")
_CODE = re.compile(r"CodeHeap '([^']+)':.*\n\s*bounds \[0x([0-9a-f]+), 0x[0-9a-f]+, 0x([0-9a-f]+)\]")
_CODE_ONE = re.compile(r"CodeCache:.*\n\s*bounds \[0x([0-9a-f]+), 0x[0-9a-f]+, 0x([0-9a-f]+)\]")
_CLASS = re.compile(r"Compressed class space mapped at: 0x([0-9a-f]+)-0x([0-9a-f]+)")
_CDS = re.compile(r"CDS archive\(s\) mapped at: \[0x([0-9a-f]+)-0x[0-9a-f]+-0x([0-9a-f]+)\)")
_CARD = re.compile(r"Card table byte_map: \[0x([0-9a-f]+),0x([0-9a-f]+)\]")


def heap_reading(heap_info: str) -> dict:
    """The heap's address range and what is in use, from "jcmd GC.heap_info" (Serial collector: two generations). Pure.
    Raises ValueError when the two generations are not there: another collector, or jcmd did not answer."""
    gens = {m[1]: {"total_kb": int(m[2]), "used_kb": int(m[3]), "lo": int(m[4], 16), "hi": int(m[5], 16)} for m in _GEN.finditer(heap_info)}
    if set(gens) != {"def new", "tenured"}:
        raise ValueError("the two generations were not found in the heap information: " + " ".join(heap_info.split())[:200])
    lo, hi = min(g["lo"] for g in gens.values()), max(g["hi"] for g in gens.values())
    return {"lo": lo, "hi": hi, "maximum_mib": round((hi - lo) / 1048576, 2),
            "used_mib": round(sum(g["used_kb"] for g in gens.values()) / 1024, 2),
            "new_used_mib": round(gens["def new"]["used_kb"] / 1024, 2), "old_used_mib": round(gens["tenured"]["used_kb"] / 1024, 2),
            "committed_mib": round(sum(g["total_kb"] for g in gens.values()) / 1024, 2)}


def vm_ranges(vm_info: str) -> list[tuple[str, int, int]]:
    """The address ranges VM.info names, as (label, first address, address after the last). Pure.
    Raises ValueError when it names no code cache: the labels would be wrong without it."""
    out = [(f"code cache, {m[1]}", int(m[2], 16), int(m[3], 16)) for m in _CODE.finditer(vm_info)]
    if not out:
        out = [("code cache", int(m[1], 16), int(m[2], 16)) for m in _CODE_ONE.finditer(vm_info)]
    if not out:
        raise ValueError("no code cache range in the VM information")
    for label, pattern in (("class space", _CLASS), ("class data archive", _CDS)):
        m = pattern.search(vm_info)
        if m:
            out.append((label, int(m[1], 16), int(m[2], 16)))
    m = _CARD.search(vm_info)
    if m:
        out.append(("card table", int(m[1], 16), int(m[2], 16) + 1))
    return out


def compact(regions: list[dict]) -> list[tuple[int, int, int, int, str]]:
    """(start, end, resident kB, anonymous kB, path) for each region that holds memory. Pure."""
    out = []
    for r in regions:
        if r["rss_kb"]:
            a, b = (int(x, 16) for x in r["range"].split("-"))
            out.append((a, b, r["rss_kb"], r["anon_kb"], r["path"]))
    return out


def baseline_labels(heap: dict, vm_info: str, regions: list[tuple[int, int, int, int, str]]) -> list[tuple[str, int, int]]:
    """Every address range that gets its own label, fixed at the baseline. Pure."""
    labels = [(HEAP, heap["lo"], heap["hi"])] + vm_ranges(vm_info)
    for a, b, rss, _anon, path in regions:
        if path == "[anonymous]" and rss >= LABEL_FROM_MIB * 1024 and not any(lo <= a < hi for _, lo, hi in labels):
            labels.append((f"anonymous at {a:x}", a, b))
    return labels


def by_label(regions: list[tuple[int, int, int, int, str]], labels: list[tuple[str, int, int]]) -> dict[str, dict]:
    """Resident and anonymous MiB for each label, over all regions. Every region is counted once. Pure."""
    out: dict[str, list[int]] = {}
    for a, _b, rss, anon, path in regions:
        name = next((n for n, lo, hi in labels if lo <= a < hi), None)
        if name is None:
            name = {"[heap]": "C library heap", "[stack]": "main stack", "[anonymous]": OTHER}.get(path, FILES if not path.startswith("[") else path)
        t = out.setdefault(name, [0, 0, 0])
        t[0] += rss
        t[1] += anon
        t[2] += 1
    return {n: {"resident_mib": round(t[0] / 1024, 2), "anon_mib": round(t[1] / 1024, 2), "regions": t[2]} for n, t in out.items()}


def unnamed(label: str) -> bool:
    return label == OTHER or label.startswith("anonymous at ")


def which_grew(samples: list[dict], from_s: float, *, min_samples: int = memrule.MIN_SAMPLES, detail: bool = False) -> list[dict]:
    """The fitted rise of anonymous memory after from_s, by region, largest first. The heap is left out: it is part a's. Pure.
    `samples`: [{"elapsed_s": .., "labels": {label: {"anon_mib": ..}}}]. A label missing from a sample counts as 0 there.
    Unnamed regions are added up as one line, because memory moves between them. `detail=True` gives every label by itself."""
    late = [s for s in samples if s["elapsed_s"] >= from_s]
    if len(late) < min_samples:
        return []
    names = sorted({n for s in late for n in s["labels"]} - {HEAP})
    groups = {n: [n] for n in names} if detail else {**{n: [n] for n in names if not unnamed(n)}, UNNAMED: [n for n in names if unnamed(n)]}
    span = late[-1]["elapsed_s"] - late[0]["elapsed_s"]
    out = []
    for g, members in groups.items():
        if not members:
            continue
        pts = [(s["elapsed_s"], round(sum(s["labels"].get(n, {}).get("anon_mib", 0.0) for n in members), 2)) for s in late]
        slope, mean = memrule.fit(pts)
        out.append({"region": g, "rise_mib": round(slope * span, 2), "average_mib": round(mean, 2), "first_mib": pts[0][1], "last_mib": pts[-1][1]})
    return sorted(out, key=lambda r: r["rise_mib"], reverse=True)


def read_smaps() -> str:
    """The Java process's memory regions, read inside the engine's container. Reads only."""
    out = subprocess.run(["docker", "exec", ed.ENGINE_CONTAINER, "sh", "-c", "cat /proc/$(pidof java)/smaps"], capture_output=True, text=True, timeout=60)
    if out.returncode != 0 or "Rss:" not in out.stdout:
        raise RuntimeError(f"the engine's memory regions could not be read: {' '.join((out.stdout[-100:] + out.stderr).split())[:200]}")
    return out.stdout


def jcmd_all(*commands: str, timeout: int = 120) -> list[str]:
    """Run jcmd commands one after another in one short-lived container, so the second follows the first at once.
    Same container settings as the diagnosis: the pinned JDK image, no network, the engine's user and process list, the shared /tmp."""
    pid = subprocess.run(["docker", "exec", ed.ENGINE_CONTAINER, "pidof", "java"], capture_output=True, text=True, timeout=30).stdout.strip()
    if not pid.isdigit():
        raise RuntimeError("the engine's Java process was not found")
    mark = "@@next-command@@"
    script = f" && echo '{mark}' && ".join(f"jcmd {pid} {c}" for c in commands)
    out = subprocess.run(["docker", "run", "--rm", "--network", "none", "--pid", f"container:{ed.ENGINE_CONTAINER}", "--user", ed.ENGINE_USER, "--memory", "128m",
                          "-v", f"{ed.TMP_VOLUME}:/tmp", ed.JDK_IMAGE, "sh", "-c", script], capture_output=True, text=True, timeout=timeout)
    parts = out.stdout.split(mark)
    if out.returncode != 0 or len(parts) != len(commands):
        raise RuntimeError(f"jcmd failed: {' '.join((out.stdout[-300:] + out.stderr).split())[:400]}")
    return parts


class EngineWatch:
    """Holds the engine's readings for one soak. The sampler's thread calls sample(); the main thread calls baseline() and end()."""

    def __init__(self, stem: str, logs: Path):
        self.lock = threading.Lock()
        self.samples: list[dict] = []          # {"elapsed_s", "regions": compact} until the baseline, then also "labels"
        self.labels: list[tuple[str, int, int]] | None = None
        self.missed = 0
        self.first: dict | None = None         # the baseline reading
        self.second: dict | None = None        # the end reading
        self.problems: list[str] = []
        self.folder = logs / f"{stem}-engine"
        self.folder.mkdir(exist_ok=True)
        self.regions_file = logs / f"{stem}-engine-regions.tsv"
        self.regions_file.write_text("elapsed_s\tregion\tresident_mib\tanon_mib\tregions\n", encoding="utf-8")

    def check(self) -> str:
        """Before the first message: can jcmd reach the engine? It asks for the Java version only. Raises when it cannot."""
        return jcmd_all("VM.version")[0].strip()

    def _write(self, s: dict) -> None:
        with self.regions_file.open("a", encoding="utf-8") as f:
            for name, v in sorted(s["labels"].items()):
                f.write(f"{s['elapsed_s']}\t{name}\t{v['resident_mib']}\t{v['anon_mib']}\t{v['regions']}\n")

    def sample(self, at: float) -> None:
        try:
            regions = compact(ed.parse_smaps(read_smaps()))
        except Exception as e:
            self.missed += 1
            print(f"  (no region reading for the engine: {type(e).__name__}: {str(e)[:120]})", flush=True)
            return
        with self.lock:
            s = {"elapsed_s": at, "regions": regions}
            if self.labels is not None:
                s["labels"] = by_label(regions, self.labels)
                del s["regions"]        # the labelled figures are kept; the raw list is not needed after the baseline
                self._write(s)
            self.samples.append(s)

    def _forced(self, name: str, elapsed: float, extra: tuple[str, ...] = ()) -> dict:
        outs = jcmd_all(*extra, "GC.run", "GC.heap_info")
        (self.folder / f"{name}-jcmd.txt").write_text(f"elapsed_s {elapsed:.0f}\n" + "\n".join(outs), encoding="utf-8")
        raw = read_smaps()
        (self.folder / f"{name}-smaps.txt").write_text(f"elapsed_s {elapsed:.0f}\n{raw}", encoding="utf-8")
        return {"elapsed_s": round(elapsed), **heap_reading(outs[-1]), "_vm_info": outs[0] if extra else "", "_regions": compact(ed.parse_smaps(raw))}

    def baseline(self, elapsed_now) -> None:
        """Once, at the first quiet moment after the warm-up: address ranges, the first forced collection, the labels."""
        try:
            r = self._forced("baseline", elapsed_now(), extra=("VM.info",))
            labels = baseline_labels(r, r.pop("_vm_info"), r.pop("_regions"))
            with self.lock:
                self.labels = labels
                for s in self.samples:      # label what was read before the ranges were known
                    s["labels"] = by_label(s.pop("regions"), labels)
                    self._write(s)
                self.first = {**r, "done_at_s": round(elapsed_now(), 1), "labels": [(n, f"{lo:x}", f"{hi:x}") for n, lo, hi in labels]}
            (self.folder / "labels.json").write_text(json.dumps(self.first, indent=1) + "\n", encoding="utf-8")
        except Exception as e:
            self.problems.append(f"the baseline reading failed: {type(e).__name__}: {e}")
            self.first = self.first or None

    def end(self, elapsed_now) -> None:
        """Once, after the last cycle: the second forced collection."""
        try:
            r = self._forced("end", elapsed_now())
            r.pop("_vm_info"), r.pop("_regions")
            self.second = {**r, "done_at_s": round(elapsed_now(), 1)}
        except Exception as e:
            self.problems.append(f"the end reading failed: {type(e).__name__}: {e}")

    def heap_resident(self) -> list[tuple[float, float]]:
        with self.lock:
            return [(s["elapsed_s"], s["labels"].get(HEAP, {}).get("anon_mib", 0.0)) for s in self.samples if "labels" in s]

    def verdict(self, process: list[tuple[float, float]]) -> dict:
        """The engine's verdict under the two-part rule, with what grew outside the heap."""
        if self.first is None:
            j = memrule.judge_engine(process, [], None, None)
            return {**j, "problems": self.problems, "why": "no baseline reading: the address ranges and the first forced collection are missing"}
        window_from = self.first["done_at_s"]   # rule c: the one-time costs land before the first judged sample
        heap = self.heap_resident()
        j = memrule.judge_engine(process, heap, self.first["used_mib"], self.second["used_mib"] if self.second else None, warm_up_s=window_from)
        peak = max((y for _, y in heap), default=0.0)
        maximum = self.first["maximum_mib"]
        j["heap_maximum"] = {"held": maximum == memrule.ENGINE_HEAP_MAXIMUM_MIB and peak <= maximum, "maximum_mib": maximum, "expected_mib": memrule.ENGINE_HEAP_MAXIMUM_MIB, "peak_resident_mib": peak}
        j["engine_flat"] = bool(j["engine_flat"] and j["heap_maximum"]["held"])
        with self.lock:
            labelled = [s for s in self.samples if "labels" in s]
            grew = which_grew(labelled, window_from)
            j["outside_heap_by_label_detail"] = which_grew(labelled, window_from, detail=True)
        j["outside_heap_by_region"] = grew
        j["outside_heap_region_rises_add_up_to_mib"] = round(sum(g["rise_mib"] for g in grew), 2)
        j["outside_heap_grew_most"] = [g for g in grew if g["rise_mib"] > 0][:5]
        j.update(window_from_s=window_from, baseline=self.first, end=self.second, region_samples=len(heap), region_readings_missed=self.missed, problems=self.problems)
        return j
