"""Run one channel set many times while the PC is kept busy on purpose. Synthetic lab.

    python -m lab.settings_check.busy --set sealed-3 --seed 2 --times 10

Why: on 25 December 2026 one run of 83 differed from its second run (sealed-3, seed 2). This asks
whether a slow PC makes a run differ. It starts its own small programs that keep every processor
busy and read and write the shared folder all the time. It stops them at the end, and only them.

Results: lab/run/settings-check/busy/<engine>/seed<n>/<set>-busy<k>.json, and one line for each run.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys

from . import full_run, lab

SPIN = "while True:\n    pass\n"
# Reads the shared folder's files over and over, as a slow reader on the PC would.
READ = """
import sys, time, pathlib
folder = pathlib.Path(sys.argv[1])
while True:
    for p in list(folder.glob('*.jsonl')) + list(folder.glob('*.json')):
        try:
            with p.open('rb') as f:
                while f.read(64):
                    time.sleep(0.001)
        except OSError:
            pass
"""


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--set", default="sealed-3")
    ap.add_argument("--seed", type=int, default=2)
    ap.add_argument("--times", type=int, default=10)
    ap.add_argument("--engine", choices=list(lab.ENGINES), default="4.5.2")
    ap.add_argument("--spinners", type=int, default=os.cpu_count() or 4, help="programs that keep one processor busy each")
    ap.add_argument("--readers", type=int, default=2, help="programs that read the shared folder all the time")
    ap.add_argument("--tag", default="busy")
    a = ap.parse_args()
    settings = full_run.all_sets()[a.set]
    mine = []
    try:
        for _ in range(a.spinners):
            mine.append(subprocess.Popen([sys.executable, "-c", SPIN]))
        for _ in range(a.readers):
            mine.append(subprocess.Popen([sys.executable, "-c", READ, str(lab.IO)]))
        print(f"{a.set}, seed {a.seed}, engine {a.engine}, {a.times} runs. Busy: {a.spinners} processors, {a.readers} readers of the shared folder.", flush=True)
        for k in range(1, a.times + 1):
            r = full_run.one(a.set, settings, a.seed, a.engine, results=lab.RUN / "busy", tag=f"-{a.tag}{k}")   # one try each: this asks whether a run differs
            print(json.dumps({"run": k, "seconds": r["seconds"], "failed": r["failed"], "why": {n: r["tests"][n][:200] for n in r["failed"]}, "added_failed": r["added_failed"]}), flush=True)
    finally:
        for p in mine:          # only the programs this script started
            p.kill()
        for p in mine:
            p.wait()
        lab.down(quiet=True)


if __name__ == "__main__":
    main()
