"""Close an alert by hand, with a name and a reason.

    python -m monitor.alerts.close list
    python -m monitor.alerts.close 000012 --who Ehi --why "The client will send new files next week."

The alert's number stands at the end of its mail. The command puts a note into the outbox. The alert
service closes the alert at its next tick and sends one short mail that says who closed it. The
reason is free text, so it stays in the outbox on the PC and goes into no mail.
"""
from __future__ import annotations

import argparse
from datetime import datetime
from pathlib import Path

from monitor.alerts import core


def open_alerts(outbox: Path) -> list[dict]:
    found = [core.read_json(p) for p in sorted(Path(outbox).glob("alert-*.json"))]
    return [e for e in found if e and e["kind"] == "alert" and not e.get("closed")]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Close one alert by hand, or list the open alerts.")
    ap.add_argument("number", help="the alert's number, such as 000012, or the word: list")
    ap.add_argument("--who", help="your name")
    ap.add_argument("--why", help="the reason, in a sentence")
    ap.add_argument("--outbox", type=Path, default=core.OUTBOX)
    a = ap.parse_args(argv)
    alerts = open_alerts(a.outbox)
    if a.number == "list":
        for e in alerts:
            al = e["alert"]
            who = f"client {al['client']}" if al.get("client") else "our own programs"
            print(f"{e['id']}  {al['reason']}  {who}  since {core.stamp(datetime.fromisoformat(e['first']))} New York time")
        if not alerts:
            print("No alert is open.")
        return 0
    if not (a.who or "").strip() or not (a.why or "").strip():
        ap.error("closing an alert needs --who with your name and --why with the reason")
    if a.number not in {e["id"] for e in alerts}:
        print(f"No open alert has the number {a.number}. See the open ones with: python -m monitor.alerts.close list")
        return 2
    core.Spool(a.outbox).close(a.number, a.who.strip(), a.why.strip())
    print(f"Alert {a.number} will be closed at the alert service's next tick. A short mail will say so.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
