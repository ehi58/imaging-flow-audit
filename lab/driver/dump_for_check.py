"""Make the material for the independent check (rule D8).

    .venv/Scripts/python lab/driver/dump_for_check.py

The lab must be up. The script plays five short synthetic feeds through the engine:
HL7 v2.3, v2.5.1 and v2.8, then v2.8 with no UTC offsets, then v2.8 with no priority.
It writes to lab/logs/check/:

    sent/NNN-<control id>.hl7   every message exactly as the driver sent it
    feeds.csv                   which control IDs belong to which feed
    client-settings.txt         the client's settings the monitor was given
    monitor_rows.csv            what the monitor stored for each message
    monitor_notes.csv           the notes the monitor wrote

A checker that has never read monitor/ can work out, from the sent messages and
docs/lab/hl7-versions.md alone, what the monitor should have stored, and compare.
Synthetic data only.
"""
from __future__ import annotations

import csv
import shutil
import sys
import time
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from pathlib import Path

LAB = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(LAB.parent), str(LAB / "tests")]

import labtools as lt  # noqa: E402
from lab.driver import day as day_mod  # noqa: E402
from lab.driver import send  # noqa: E402
from monitor import clock as clock_mod  # noqa: E402

START = datetime(2026, 1, 5, 8, 0, tzinfo=timezone(timedelta(hours=-5)))
OUT = lt.LOGS / "check"
FEEDS = [
    ("A", "HL7 v2.3", replace(day_mod.DEFAULT_FEED, version="2.3")),
    ("B", "HL7 v2.5.1", replace(day_mod.DEFAULT_FEED, version="2.5.1")),
    ("C", "HL7 v2.8", day_mod.DEFAULT_FEED),
    ("E", "HL7 v2.8, no UTC offsets", replace(day_mod.DEFAULT_FEED, utc_offset=None)),
    ("F", "HL7 v2.8, no priority", replace(day_mod.DEFAULT_FEED, with_priority=False)),
]
COLUMNS = ("client_id, control_id, kind, message_type, hl7_version, priority, priority_field, source_offset, offset_assumed, ack_code, ack_of, "
           "to_char(event_time_utc AT TIME ZONE 'UTC', 'YYYY-MM-DD\"T\"HH24:MI:SS\"Z\"') AS event_time_utc, "
           "to_char(sent_time_utc AT TIME ZONE 'UTC', 'YYYY-MM-DD\"T\"HH24:MI:SS\"Z\"') AS sent_time_utc")


def table(sql: str, header: list[str], path: Path) -> int:
    rows = [r.split("|") for r in lt.admin_sql("monitor", sql).splitlines() if r]
    with path.open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(header)
        w.writerows(rows)
    return len(rows)


def main() -> int:
    engine = lt.configure.connect()
    lt.reset(engine)
    shutil.rmtree(OUT, ignore_errors=True)
    (OUT / "sent").mkdir(parents=True)
    c = clock_mod.write_lab_clock(lt.CLOCK_FILE, START - timedelta(minutes=5), 600)
    clock_mod.use(c)
    time.sleep(1.2)
    n, sent_total = 0, 0
    with (OUT / "feeds.csv").open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["file", "control_id", "feed", "channel"])
        for tag, label, feed in FEEDS:
            d = day_mod.build(1, START, exams=10, residents=10, order_hours=1.0, feed=feed, id_tag=tag)
            for ev in d.events:
                row = send.send_one(replace(ev, at=c.now()), c)
                if row["ack"] != "AA":
                    raise SystemExit(f"the engine did not acknowledge {ev.control_id}")
                n += 1
                name = f"{n:03d}-{ev.control_id}.hl7"
                (OUT / "sent" / name).write_bytes(ev.message.encode("utf-8"))
                w.writerow([name, ev.control_id, label, ev.channel])
            sent_total += len(d.events)
    st = lt.wait_drained(engine, expect_sent=sent_total * 2, timeout=120)
    if lt.queued_now(st) or lt.monitor_copy_sent(st) != sent_total * 2:
        raise SystemExit(f"the engine sent {lt.monitor_copy_sent(st)} copies; expected {sent_total * 2}")
    header = ["client_id", "control_id", "kind", "message_type", "hl7_version", "priority", "priority_field", "source_offset", "offset_assumed", "ack_code", "ack_of", "event_time_utc", "sent_time_utc"]
    rows = table(f"SELECT {COLUMNS} FROM messages ORDER BY id", header, OUT / "monitor_rows.csv")
    notes = table("SELECT client_id, control_id, note FROM notes ORDER BY id", ["client_id", "control_id", "note"], OUT / "monitor_notes.csv")
    (OUT / "client-settings.txt").write_text(
        "The sender is client CL-A.\nWhen a time in a message has no UTC offset, the monitor is set to read it in the time zone America/New_York for this client (-0500 on these January dates).\n"
        "When an order has no priority, the monitor is set to count it as STAT for this client, and to write a note.\n", encoding="utf-8")
    print(f"sent {sent_total} messages in {len(FEEDS)} feeds; the monitor holds {rows} rows and {notes} notes; material is in {OUT}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
