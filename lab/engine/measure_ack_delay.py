"""Measure what a monitor outage does to the client's own traffic, for four channel designs.

    .venv/Scripts/python lab/engine/measure_ack_delay.py

The lab must be up on its main engine. For each design the script loads the channels, sends 30
messages with the monitor up and 30 with the monitor listener stopped, and times two things:
the engine's acknowledgment to the sender, and how long the destination's own reply took to
come back (read from the engine's log of the forwarded reply, through the monitor's rows).
It ends by loading the lab's saved channels again. Synthetic data only.

The four designs are the two settings that changed after the first lab design, each on and off:
  copy tries first   the source thread tries the monitor copy itself before it replies
  Outcomes waits     handing a destination's reply to the Outcomes channel waits for Outcomes to process it
"""
from __future__ import annotations

import json
import sys
import time
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from pathlib import Path

LAB = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(LAB.parent), str(LAB / "tests"), str(LAB / "engine")]

import configure  # noqa: E402
import labtools as lt  # noqa: E402
from lab.driver import day as day_mod  # noqa: E402
from lab.driver import send  # noqa: E402
from monitor import clock as clock_mod  # noqa: E402

START = datetime(2026, 1, 5, 8, 0, tzinfo=timezone(timedelta(hours=-5)))
N, GAP_S = 30, 0.3


def phase(events, c) -> list[float]:
    out, t0 = [], time.monotonic()
    for i, ev in enumerate(events):
        wait = t0 + i * GAP_S - time.monotonic()
        if wait > 0:
            time.sleep(wait)
        row = send.send_one(replace(ev, at=c.now()), c)
        if row["ack"] != "AA":
            raise SystemExit(f"the engine did not acknowledge {ev.control_id}")
        out.append(row["seconds"])
    return out


def measure(e, copy_tries_first: bool, outcomes_waits: bool, tag: str) -> dict:
    configure.load(e, configure.channels(copy_tries_first=copy_tries_first, outcomes_waits=outcomes_waits))
    lt.reset(e)
    c = clock_mod.write_lab_clock(lt.CLOCK_FILE, START, 1.0)
    clock_mod.use(c)
    time.sleep(1.2)
    d = day_mod.build(1, START, exams=35, residents=35, id_tag=tag)
    warm, up, down = d.events[:10], d.events[10:10 + N], d.events[10 + N:10 + 2 * N]
    phase(warm, c)
    up_s = phase(up, c)
    lt.wait_drained(e, expect_sent=(10 + N) * 2)
    lt.compose("stop", "monitor-listener")
    try:
        down_s = phase(down, c)
        queued = lt.queued_now(e.statuses())
    finally:
        lt.compose("start", "monitor-listener")
    st = lt.wait_drained(e, expect_sent=(10 + 2 * N) * 2, timeout=180)
    stored = int(lt.admin_sql("monitor", "SELECT count(*) FROM messages"))
    return {"copy_tries_first": copy_tries_first, "outcomes_waits": outcomes_waits, "engine_ack_monitor_up": lt.summary(up_s), "engine_ack_monitor_down": lt.summary(down_s),
            "queued_while_down": queued, "stored_after_return": stored, "expected": (10 + 2 * N) * 2, "still_queued": lt.queued_now(st)}


def main() -> int:
    if configure.active_engine() != configure.MAIN_ENGINE:
        raise SystemExit("run this on the lab's main engine")
    e = configure.connect()
    rows = []
    try:
        for i, (first, waits) in enumerate([(True, True), (False, True), (True, False), (False, False)]):
            row = measure(e, first, waits, "M%d" % i)
            rows.append(row)
            print(json.dumps(row))
    finally:
        configure.load(e, configure.saved_channels())
        lt.reset(e)
        print("the lab's saved channels are loaded again")
    lt.LOGS.mkdir(exist_ok=True)
    (lt.LOGS / "ack-delay.json").write_text(json.dumps(rows, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
