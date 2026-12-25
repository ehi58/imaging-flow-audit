"""The main program's loop: one tick a second.

    python -m monitor.alerts.service

A tick sends what is due, writes the sign of life, reads the watchdog's, and sends the daily mail when its time has come.
"""
from __future__ import annotations

import signal
import threading

from monitor.alerts import core


def main() -> None:
    alerter = core.Alerter.for_lab()
    stop = threading.Event()
    signal.signal(signal.SIGTERM, lambda *_: stop.set())
    signal.signal(signal.SIGINT, lambda *_: stop.set())
    print(f"alerts: one tick a second; the outbox is {alerter.outbox}")
    while not stop.is_set():
        alerter.tick()
        stop.wait(1)


if __name__ == "__main__":
    main()
