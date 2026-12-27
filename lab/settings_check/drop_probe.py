"""One question: what does the client's engine do when a receiver goes away in the middle of a message? Synthetic lab.

    python -m lab.settings_check.drop_probe --seed 2

Why: on 25 December 2026 one run of 83 differed. Two reports that had waited behind a cut link did not
arrive, and the third one behind the same cut did. A queue that keeps its order can't do that, unless
the engine no longer held the first two. This sends the first plan through the clean channels and tells
the receiver to take the reports P018 and P019 once, write nothing down, and close the link with no
reply. Then it reads the engine's own record of those two messages.

It writes lab/run/settings-check/drop-probe-seed<n>.json. It leaves the client stopped.
"""
from __future__ import annotations

import argparse
import json

from . import lab
from .check import run as runner

IDS = ("P018", "P019")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--seed", type=int, default=2)
    ap.add_argument("--engine", choices=list(lab.ENGINES), default="4.5.2")
    a = ap.parse_args()
    lab.down(quiet=True)
    try:
        e = lab.up(a.engine, settings={}, quiet=True)
        version = e.version()
        obs = json.loads(runner.run("drop-probe", a.seed, engine=e, drop={i: 1 for i in IDS}).read_text(encoding="utf-8"))
    finally:
        lab.down(quiet=True)
    out = {"made_up_data": True, "engine": version, "seed": a.seed, "dropped_once": list(IDS), "finished": obs["finished"], "queues": obs["queues"]}
    for i in (*IDS, "P020"):
        out[i] = {"the_engine_says": [{k: r[k] for k in ("place", "status", "tries", "sent", "reply", "error")} for r in obs["engine_messages"] if r.get("id") == i and r.get("meta") != "0"],
                  "the_receiver_says": [r["event"] for r in obs["receiver_trace"] if r.get("id") == i],
                  "written_down_by_the_receiver": sum(1 for r in obs["received"] if r["id"] == i and r["link"] != "support")}
    path = lab.RUN / f"drop-probe-seed{a.seed}.json"
    path.write_text(json.dumps(out, indent=1), encoding="utf-8")
    print(json.dumps(out, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
