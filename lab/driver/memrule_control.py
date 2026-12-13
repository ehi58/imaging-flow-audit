"""The memory rule's control, on two real containers. Not the lab: no engine, no messages.

    .venv/Scripts/python lab/driver/memrule_control.py

  allocator   a process that keeps 1 MiB more every 4 seconds     -> the rule must FAIL it
  reader      a process that writes and reads files, and keeps    -> the rule must PASS it,
              nothing itself                                         while its file cache grows

Both run from the lab's own Python image, with no network and a 256 MiB limit,
for about 6 minutes. The rule is the soak's rule with a 1-minute warm-up.
If either comes out the other way, the sampler or the rule is wrong and the
soak's verdict cannot be trusted.
"""
from __future__ import annotations

import json
import subprocess
import sys
import time
from pathlib import Path

LAB = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(LAB.parent)]

from lab.driver import dockerapi, memrule  # noqa: E402

IMAGE = "imaging-lab-py:paste1b"
NAMES = {"allocator": "memrule-control-allocator", "reader": "memrule-control-reader"}
CODE = {
    "allocator": "import time\nkeep=[]\nwhile True:\n    keep.append(bytearray(1048576))\n    time.sleep(4)\n",
    "reader": ("import os,time\nn=0\nwhile True:\n    open(f'/tmp/f{n}','wb').write(os.urandom(1048576)); n+=1\n"
               "    for i in range(n):\n        with open(f'/tmp/f{i}','rb') as f:\n            while f.read(65536): pass\n    time.sleep(4)\n"),
}
SECONDS, EVERY_S, WARM_UP_S = 360, 5, 60
RESULT = LAB / "logs" / "memrule-control.json"


def docker(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["docker", *args], capture_output=True, text=True, timeout=120)


def main() -> int:
    for name in NAMES.values():
        docker("rm", "-f", name)   # only containers this script made, by their fixed names
    try:
        for kind, name in NAMES.items():
            r = docker("run", "-d", "--name", name, "--network", "none", "--memory", "256m", IMAGE, "python", "-c", CODE[kind])
            if r.returncode:
                print(f"could not start the {kind}: {r.stderr.strip()[:300]}")
                return 2
        samples, t0 = [], time.monotonic()
        print(f"Memory rule control: two containers for {SECONDS} seconds.", flush=True)
        while time.monotonic() - t0 < SECONDS:
            samples.append({"elapsed_s": round(time.monotonic() - t0, 1), "containers": {kind: dockerapi.container_memory(name) for kind, name in NAMES.items()}})
            time.sleep(EVERY_S)
    finally:
        for name in NAMES.values():
            docker("rm", "-f", name)
    v = memrule.verdict(samples, tuple(NAMES), warm_up_s=WARM_UP_S)
    a, r = v["by_container"]["allocator"], v["by_container"]["reader"]
    cache_grew = r["last_sample"]["cache"] - r["first_sample"]["cache"]
    checks = {
        "allocator_fails_the_rule": a["flat"] is False and "why" not in a,
        "reader_passes_the_rule": r["flat"] is True,
        "reader_cache_really_grew": cache_grew >= 20,       # or the reader proved nothing
        "allocator_process_really_grew": a.get("rise_mib", 0) >= 20,
    }
    out = {"test": "memory rule control", "result": "pass" if all(checks.values()) else "fail", "checks": checks, "samples": len(samples),
           "allocator": a, "reader": r, "reader_cache_growth_mib": round(cache_grew, 1), "at": time.strftime("%Y-%m-%dT%H:%M:%S%z")}
    RESULT.parent.mkdir(exist_ok=True)
    RESULT.write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(out, indent=2))
    return 0 if out["result"] == "pass" else 1


if __name__ == "__main__":
    sys.exit(main())
