"""Play a lab day into the engine, on the lab clock."""
from __future__ import annotations

import time

from monitor import hl7lite, mllp

PORTS = {"orders": 6661, "results": 6662}


def play(day, clock, *, host: str = "127.0.0.1", on_sent=None) -> list[dict]:
    """Send every event when the lab clock reaches its time. Returns one row per message."""
    out = []
    for n, ev in enumerate(day.events, start=1):
        wait = (ev.at - clock.now()).total_seconds() / clock.speed
        if wait > 0:
            time.sleep(wait)
        t0 = time.monotonic()
        try:
            reply = hl7lite.Message(mllp.send(host, PORTS[ev.channel], ev.message, timeout=15))
            code = reply.field("MSA", 1)
        except (OSError, ValueError) as e:
            code = f"no reply ({type(e).__name__})"
        out.append({"control_id": ev.control_id, "channel": ev.channel, "ack": code, "seconds": round(time.monotonic() - t0, 3)})
        if on_sent:
            on_sent(n, ev)
    return out
