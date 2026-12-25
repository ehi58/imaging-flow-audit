"""Play a lab day into the engine, on the lab clock."""
from __future__ import annotations

import threading
import time
from concurrent.futures import ThreadPoolExecutor

from monitor import hl7lite, mllp

PORTS = {"orders": 6661, "results": 6662}


def send_one(ev, clock, *, host: str = "127.0.0.1", timeout: float = 30.0) -> dict:
    """Send one message to the engine and time the engine's acknowledgment."""
    late = (clock.now() - ev.at).total_seconds()
    sent_lab = clock.now()
    t0 = time.monotonic()
    try:
        reply = hl7lite.Message(mllp.send(host, PORTS[ev.channel], ev.message, timeout=timeout))
        code = reply.field("MSA", 1)
    except (OSError, ValueError) as e:
        code = f"no reply ({type(e).__name__})"
    return {"control_id": ev.control_id, "channel": ev.channel, "ack": code, "seconds": round(time.monotonic() - t0, 4),
            "sent_lab": sent_lab, "late_lab_s": round(late, 1)}


def play(day, clock, *, host: str = "127.0.0.1", on_sent=None, on_exam=None, workers: int = 1, exam_workers: int = 2) -> list[dict]:
    """Send every event when the lab clock reaches its time. Returns one row per message, in the day's order.

    With `workers` above 1 the sends overlap, as a busy source's do. `on_exam(accession)`
    is called at each exam's time, on its own threads, so image work never delays a message.
    `on_sent(n, event)` is called after message n was sent.
    """
    steps = [(ev.at, 0, i, ev) for i, ev in enumerate(day.events)]
    if on_exam:
        steps += [(at, 1, i, acc) for i, (acc, at) in enumerate(sorted((day.exam_times or {}).items(), key=lambda kv: kv[1]))]
    steps.sort(key=lambda s: s[:3])
    rows: list[dict | None] = [None] * len(day.events)
    count = [0]
    lock = threading.Lock()

    def do_send(i, ev):
        rows[i] = send_one(ev, clock, host=host)
        with lock:
            count[0] += 1
            n = count[0]
        if on_sent:
            on_sent(n, ev)

    with ThreadPoolExecutor(max_workers=workers) as pool, ThreadPoolExecutor(max_workers=exam_workers) as exam_pool:
        futures = []
        for at, kind, i, item in steps:
            wait = (at - clock.now()).total_seconds() / clock.speed
            if wait > 0:
                time.sleep(wait)
            futures.append(pool.submit(do_send, i, item) if kind == 0 else exam_pool.submit(on_exam, item))
        for f in futures:
            f.result()
    return [r for r in rows if r is not None]
