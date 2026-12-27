"""The watchdog: a separate program with its own way to send.

    python -m monitor.alerts.watchdog

It shares no code path for sending with the main program: it has its own sender address, its own
connection and its own file of what it sent. It reads two things from the outbox folder:

- the main program's sign of life. After two missing ones, it sends a mail. When the sign is back, it says so.
- alerts marked "not delivered". The main program could not mail them, so the watchdog names them.

It writes its own sign of life, which the main program reads. So each one says when the other stops.
"""
from __future__ import annotations

import json
import os
import signal
import smtplib
import threading
from datetime import datetime
from email.message import EmailMessage
from pathlib import Path

from monitor import clock as clock_mod
from monitor.alerts import core, mail

SENT = "watchdog-sent.jsonl"


def own_sender(host: str = "127.0.0.1", port: int = mail.DEFAULT_PORT, to: list[str] | None = None):
    """The watchdog's own way out. The two refusals of the lab hold here too."""
    def go(subject: str, body: str) -> None:
        receivers = list(to) if to else [mail.OWNER]
        mail.allowed(host, mail.WATCHDOG_SENDER, receivers)
        msg = EmailMessage()
        msg["Subject"], msg["From"], msg["To"] = subject, mail.WATCHDOG_SENDER, ", ".join(receivers)
        msg.set_content(body)
        with smtplib.SMTP(host, port, timeout=5.0) as smtp:
            smtp.send_message(msg)
    return go


class Watchdog:
    def __init__(self, outbox: Path, send, clock=None):
        self.outbox, self.send, self._clock = Path(outbox), send, clock
        self.outbox.mkdir(parents=True, exist_ok=True)
        self.state = core.read_json(self.outbox / "watchdog-state.json", {}) or {}
        self.state.setdefault("told", [])

    def now(self) -> datetime:
        return (self._clock or clock_mod.get()).real_now()

    def _mail(self, reason: str, wrong: str, todo: str, did: str, subject: str = core.SUBJECT[core.OUR_SIDE]) -> bool:
        alert = {"answer": core.OUR_SIDE, "subject": subject, "client": "", "period": "", "came_in": "nothing: this mail is from the watchdog, a separate program.", "wrong": wrong,
                 "side": "our side. The client has nothing to do.", "did": did, "todo": todo, "reason": reason, "run": ""}
        head, body = core.render(alert)
        line = {"at": self.now().isoformat(), "reason": reason, "subject": head, "sent": False}
        with (self.outbox / SENT).open("a", encoding="utf-8") as f:     # on file before the mail is tried
            f.write(json.dumps(line) + "\n")
        try:
            self.send(head, body)
        except Exception:
            return False
        with (self.outbox / SENT).open("a", encoding="utf-8") as f:
            f.write(json.dumps({**line, "sent": True}) + "\n")
        return True

    def tick(self) -> None:
        now = self.now()
        mine = core.read_json(self.outbox / core.WATCHDOG_SIGN)
        if mine and (now - datetime.fromisoformat(mine["at"])).total_seconds() > core.GAP_S:
            self.state["woke"] = now.isoformat()        # the watchdog was away itself: the PC slept, or it was stopped
        core.write_json(self.outbox / core.WATCHDOG_SIGN, {"at": now.isoformat()})
        sign = core.read_json(self.outbox / core.SIGN)
        if sign is None and not self.state.get("first_look"):
            self.state["first_look"] = now.isoformat()
        last = datetime.fromisoformat(sign["at"]) if sign else datetime.fromisoformat(self.state["first_look"])
        silent = (now - last).total_seconds() > core.MISSED_BEATS * core.BEAT_S + 15
        woke = self.state.get("woke")
        if silent and woke and (now - datetime.fromisoformat(woke)).total_seconds() <= core.MISSED_BEATS * core.BEAT_S + 15:
            silent = False                              # the main program slept too. It gets two beats to give a sign
        if silent and not self.state.get("silent"):
            if self._mail("NO-SIGN-OF-LIFE", f"the main program gave no sign of life since {core.stamp(last)}. Nothing is watched and no alert can be sent by it.",
                          "start the main program again. Then look at what came in since that time.", "nothing. The watchdog can only tell you.", subject=f"Silent since {core.stamp(last)}"):
                self.state["silent"] = True
        elif not silent and self.state.get("silent"):
            if self._mail("NO-SIGN-OF-LIFE", "nothing any more. The main program gives a sign of life again.", "nothing.", "we closed the alert.", subject=core.SUBJECT["solved"]):
                self.state["silent"] = False
        lost = []
        for p in sorted(self.outbox.glob("alert-*.json")):
            e = core.read_json(p)
            if e and e.get("state") == "not delivered" and e["id"] not in self.state["told"]:
                lost.append(e)
        if lost:
            reasons = ", ".join(sorted({e["alert"]["reason"] for e in lost}))
            if self._mail("MAIL-NOT-DELIVERED", f"{len(lost)} alert{'s' if len(lost) != 1 else ''} could not be mailed by the main program after four tries: {reasons}.",
                          "read the alerts in the outbox folder on the PC. Then see why the main program can't send mail.", "the alerts are kept in the outbox. Nothing was lost."):
                self.state["told"] += [e["id"] for e in lost]
        core.write_json(self.outbox / "watchdog-state.json", self.state)


def main() -> None:
    dog = Watchdog(core.OUTBOX, own_sender(port=int(os.environ.get("LAB_MAIL_PORT", mail.DEFAULT_PORT)), to=[os.environ.get("LAB_MAIL_TO", mail.OWNER)]))
    stop = threading.Event()
    signal.signal(signal.SIGTERM, lambda *_: stop.set())
    signal.signal(signal.SIGINT, lambda *_: stop.set())
    print("watchdog: reading the main program's sign of life every 5 seconds")
    while not stop.is_set():
        dog.tick()
        stop.wait(5)


if __name__ == "__main__":
    main()
