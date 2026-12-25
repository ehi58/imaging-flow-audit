"""Play one synthetic day into the running lab and print what arrived.

    .venv/Scripts/python lab/driver/run_day.py --speed 60 --seed 1
"""
from __future__ import annotations

import argparse
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

LAB = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(LAB.parent), str(LAB / "tests")]

import labtools as lt  # noqa: E402
from lab.driver import day as day_mod  # noqa: E402
from lab.driver import send, xray_unit  # noqa: E402
from monitor import clock as clock_mod  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--speed", type=float, default=60)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--faults", default="")
    a = ap.parse_args()
    if a.faults:
        print(f"Fault plans ({a.faults}) are not built yet. They come with the scenarios. Nothing was run.")
        return 2
    engine = lt.configure.connect()
    lt.reset(engine)
    start = datetime(2026, 1, 5, 8, 0, tzinfo=timezone(timedelta(hours=-5)))   # 08:00 where the facilities are
    c = clock_mod.write_lab_clock(lt.CLOCK_FILE, start - timedelta(minutes=5), a.speed)
    clock_mod.use(c)
    d = day_mod.build(a.seed, start)
    real_minutes = (d.end - c.epoch).total_seconds() / a.speed / 60
    print(f"Synthetic day, seed {a.seed}: {len(d.exams)} exams, {len(d.events)} messages. Lab speed {a.speed:g}. About {real_minutes:.0f} real minutes.")
    imaged: list = []
    rows = send.play(d, c, on_sent=lambda n, ev: print(f"  {c.now():%H:%M} lab  {ev.channel:<7} {ev.control_id}") if n % 10 == 0 else None,
                     on_exam=lambda accession: imaged.append(xray_unit.perform(d, accession)))
    st = lt.wait_drained(engine, expect_sent=len(d.events) * 2)
    acked = sum(r["ack"] == "AA" for r in rows)
    print(f"Engine acknowledged {acked} of {len(rows)}. Engine sent {lt.monitor_copy_sent(st)} copies to the monitor. Still queued: {lt.queued_now(st)}.")
    print("Monitor stored: " + lt.admin_sql("monitor", "SELECT kind || ' ' || count(*) FROM messages GROUP BY kind ORDER BY kind").replace("\n", ", "))
    print(f"X-ray unit: {len(imaged)} exams found on the worklist and imaged; {sum(x['images_stored'] for x in imaged)} images stored by C-STORE.")
    return 0 if acked == len(rows) and lt.queued_now(st) == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
