"""The alert, the outbox and the rules of sending.

- Every alert is written to the outbox before the mail is tried.
- Raising an alert never waits for the mail server. It writes one small file. `tick()` sends.
- The mail server is down: try again after 1, 5 and 15 minutes. Then the alert is "not delivered",
  and the watchdog says so by its own way.
- The same reason for the same client within an hour is one mail with a count.
- When the problem is gone, one mail says so.
- Once a day, at a fixed time, one mail says how the day went. It comes on quiet days too.
- A sign of life is written every minute. The watchdog reads it. This program reads the watchdog's.
- If nobody ticked for a while (the PC slept or was off), the next tick says from when to when
  nobody was watching, and then handles everything that came due in that time.

All timers here run on real time (time rule T11). The time comes from the one clock (T2).
"""
from __future__ import annotations

import itertools
import json
import os
import shutil
import threading
from datetime import datetime, time, timedelta
from time import sleep
from pathlib import Path
from zoneinfo import ZoneInfo

from monitor import clock as clock_mod

ROOT = Path(__file__).resolve().parents[2]
OUTBOX = ROOT / "lab" / "outbox"
RETRY_AFTER_S = (60, 300, 900)       # the second, third and fourth try
SAME_WITHIN_S = 3600                 # the same reason for the same client inside this time is one mail
BEAT_S = 60
MISSED_BEATS = 2
GAP_S = 180                          # no tick for this long: nobody was watching
DAILY_AT = time(7, 0)                # the daily mail, in the zone below
ZONE = "America/New_York"
SIGN, WATCHDOG_SIGN = "sign-of-life.json", "watchdog-sign-of-life.json"
RUNS_FOLDERS = "runs-folders.json"   # where the review keeps its runs' folders. A run adds its place here as it starts.
RUN_ALIVE = "alive.json"             # a run's own sign of life, in its folder: its process number, a time and its step
RUNS_LOOK_S = 60                     # the runs' folders are looked at once a minute
RUN_SILENT_S = 120                   # no sign of life from a run for this long: it is reported as cut off
ALL_TIMES = "Every time in this mail is New York time."

OUR_SIDE = "our side failed"
SUBJECT = {"a question first": "A question first", "files not usable": "Files not usable", OUR_SIDE: "Our side failed", "message": "Messages need a look", "solved": "Solved", "closed": "Closed by hand", "daily": "The day"}
PARTS = [("What came in:", "came_in"), ("What is wrong:", "wrong"), ("Whose side:", "side"), ("What we did:", "did"), ("What to do:", "todo")]


def render(alert: dict, count: int = 1, first: str = "", number: str = "") -> tuple[str, str]:
    """The mail: a subject, the same five parts every time, then the reason, the run and the alert's number.

    A mail that asks for an answer ends with the command, alone on the last line."""
    who = f"client {alert['client']}" if alert.get("client") else "our own programs"
    subject = f"{alert.get('subject') or SUBJECT.get(alert['answer'], alert['answer'])}: {who}" + (f", {alert['period']}" if alert.get("period") else "")
    if alert["answer"] == "daily":
        subject = alert["subject"]
    lines = [f"{label:<15}{alert[key]}" for label, key in PARTS]
    if count > 1:
        lines.append(f"{'How often:':<15}{count:,} times since {first}. This is one mail for all of them.")
    tail = f"Reason {alert['reason']}." + (f" Run {alert['run']}." if alert.get("run") else "") + (f" Alert {number}." if number else "") + f" {ALL_TIMES}"
    return subject, "\n".join(lines) + "\n\n" + tail + "\n" + (f"\n{alert['command']}\n" if alert.get("command") else "")


def watch_runs(outbox: Path, runs: Path) -> None:
    """Note where runs keep their folders, so that the alert service looks there. Written at once, not at a flush."""
    known = read_json(Path(outbox) / RUNS_FOLDERS, []) or []
    if str(runs) not in known:
        write_json(Path(outbox) / RUNS_FOLDERS, known + [str(runs)])


def stamp(when: datetime) -> str:
    local = when.astimezone(ZoneInfo(ZONE))
    hour = local.hour % 12 or 12
    return f"{local:%B} {local.day}, {hour}:{local:%M} {'AM' if local.hour < 12 else 'PM'}"


def write_json(path: Path, data) -> None:
    """Write a small file in one move, so a reader never sees half of it."""
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(data, indent=1), encoding="utf-8")
    for _ in range(20):
        try:
            os.replace(tmp, path)
            return
        except PermissionError:   # Windows: a reader has the file open for an instant
            sleep(0.01)
    os.replace(tmp, path)


def read_json(path: Path, default=None):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


class Spool:
    """What a busy program uses to raise an alert: it writes one small file and goes on.

    The listener answers the client's system, so it must never wait for a mail server or for another
    program. It puts each alert into `incoming/` in the outbox. The alert service picks the files up
    at its next tick. A burst of the same alert is held in memory and written as one file with a count
    at the next `flush()`. Counts for the daily mail go the same way.
    """
    BURST_S = 10

    def __init__(self, outbox: Path = OUTBOX, clock=None):
        self.outbox, self._clock = Path(outbox), clock
        self.dir = self.outbox / "incoming"
        self.dir.mkdir(parents=True, exist_ok=True)
        self._n = itertools.count(1)
        self._lock = threading.Lock()
        self._counts: dict[str, int] = {}
        self._recent: dict[str, datetime] = {}
        self._held: dict[str, tuple[dict, int]] = {}

    def now(self) -> datetime:
        return (self._clock or clock_mod.get()).real_now()

    def _put(self, call: str, kw: dict) -> None:
        now = self.now()
        write_json(self.dir / f"{now:%Y%m%dT%H%M%S%f}-{os.getpid()}-{next(self._n):08d}.json", {"call": call, "at": now.isoformat(), "kw": kw})

    def raise_(self, **alert) -> None:
        key = f"{alert.get('client', '')}|{alert['reason']}|{alert.get('variant', '')}"
        now = self.now()
        with self._lock:
            last = self._recent.get(key)
            if last and (now - last).total_seconds() < self.BURST_S:
                self._held[key] = (alert, self._held.get(key, (alert, 0))[1] + 1)
                return
            self._recent[key] = now
        self._put("raise_", alert)

    def ours(self, reason: str, wrong: str, todo: str, **kw) -> None:
        self.raise_(**our_alert(reason, wrong, todo, **kw))

    def watch(self, runs: Path) -> None:
        watch_runs(self.outbox, runs)

    def close(self, number: str, who: str, why: str) -> None:
        self._put("close", {"number": number, "who": who, "why": why})

    def solved(self, client: str, period: str = "", reasons: list[str] | None = None) -> None:
        self.flush()
        self._put("solved", {"client": client, "period": period, "reasons": reasons})

    def count(self, what: str, kind: str = "", n: int = 1) -> None:
        key = f"{what}: {kind}" if kind else what
        with self._lock:
            self._counts[key] = self._counts.get(key, 0) + n

    def local(self, line: str) -> None:
        """A line for the PC only: it may name a message. It never goes into a mail."""
        with self._lock, (self.outbox / "details.log").open("a", encoding="utf-8") as f:
            f.write(f"{self.now().isoformat()} {line}\n")

    def flush(self) -> None:
        with self._lock:
            held, self._held = self._held, {}
            counts, self._counts = self._counts, {}
        for alert, times in held.values():
            self._put("raise_", {**alert, "times": times})
        if counts:
            self._put("counts", {"counts": counts})


def our_alert(reason: str, wrong: str, todo: str, *, did: str = "nothing was lost that we know of.", came_in: str = "nothing: this is about our own programs.", client: str = "", hold: float = 0, **kw) -> dict:
    return dict(hold=hold, answer=OUR_SIDE, subject=SUBJECT[OUR_SIDE], client=client, period="", came_in=came_in, wrong=wrong, side="our side. The client has nothing to do.", did=did, todo=todo,
                reason=reason, run="", **kw)


class Alerter:
    def __init__(self, outbox: Path, send, clock=None):
        """`send(subject, body)` raises when the mail did not go out."""
        self.outbox, self.send, self._clock = Path(outbox), send, clock
        self.outbox.mkdir(parents=True, exist_ok=True)
        self.entries: dict[str, dict] = {}
        for p in sorted(self.outbox.glob("alert-*.json")):
            e = read_json(p)
            if e:
                self.entries[e["id"]] = e
        self.state = read_json(self.outbox / "state.json", {}) or {}
        self.state.setdefault("counts", {})
        self.started = False

    @classmethod
    def for_lab(cls, outbox: Path = OUTBOX) -> "Alerter":
        from monitor.alerts import mail
        return cls(outbox, mail.sender_for(port=int(os.environ.get("LAB_MAIL_PORT", mail.DEFAULT_PORT)), to=[os.environ.get("LAB_MAIL_TO", mail.OWNER)]))

    # ---- small things
    def now(self) -> datetime:
        return (self._clock or clock_mod.get()).real_now()

    def _save(self, e: dict) -> None:
        write_json(self.outbox / f"alert-{e['id']}.json", e)

    def _save_state(self) -> None:
        write_json(self.outbox / "state.json", self.state)

    def open_alerts(self) -> list[dict]:
        return [e for e in self.entries.values() if not e.get("closed") and e["kind"] == "alert"]

    # ---- what the programs call. None of these waits for the mail server.
    def raise_(self, *, hold: float = 0, times: int = 1, at: str = "", **alert) -> dict:
        """Put an alert in the outbox. The mail goes at the next tick, `hold` seconds after the first of its kind."""
        now = datetime.fromisoformat(at) if at else self.now()
        key = f"{alert.get('client', '')}|{alert['reason']}" + (f"|{alert['variant']}" if alert.get("variant") else "")
        for e in self.entries.values():
            if e["kind"] == "alert" and e["key"] == key and not e.get("closed") and (now - datetime.fromisoformat(e["first"])).total_seconds() < SAME_WITHIN_S:
                e["count"] += times
                e["last"] = now.isoformat()
                self._save(e)
                return e
        n = self.state.get("next", 1)
        self.state["next"] = n + 1
        e = {"id": f"{n:06d}", "kind": "alert", "key": key, "alert": alert, "count": times, "first": now.isoformat(), "last": now.isoformat(), "state": "pending", "attempts": 0,
             "due": (now + timedelta(seconds=hold)).isoformat(), "closed": ""}
        self.entries[e["id"]] = e
        self._save(e)           # in the outbox before any mail is tried
        self._save_state()
        return e

    def ours(self, reason: str, wrong: str, todo: str, **kw) -> dict:
        """An alert about a fault on our side."""
        return self.raise_(**our_alert(reason, wrong, todo, **kw))

    def _ingest(self) -> None:
        """Take in what other programs put into the spool."""
        for p in sorted((self.outbox / "incoming").glob("*.json")):
            item = read_json(p)
            try:
                if item and item["call"] == "raise_":
                    self.raise_(at=item["at"], **item["kw"])
                elif item and item["call"] == "solved":
                    self.solved(**item["kw"])
                elif item and item["call"] == "close":
                    self.close(**item["kw"])
                elif item and item["call"] == "counts":
                    for key, n in item["kw"]["counts"].items():
                        self.state["counts"][key] = self.state["counts"].get(key, 0) + n
            finally:
                p.unlink(missing_ok=True)

    def count(self, what: str, kind: str = "", n: int = 1) -> None:
        key = f"{what}: {kind}" if kind else what
        self.state["counts"][key] = self.state["counts"].get(key, 0) + n
        self._save_state()

    def solved(self, client: str, period: str = "", reasons: list[str] | None = None) -> None:
        """The problem is gone: close the client's open alerts and say so in one mail."""
        now = self.now()
        mine = [e for e in self.open_alerts() if e["alert"].get("client", "") == client and (reasons is None or e["alert"]["reason"] in reasons)
                and (reasons is not None or e["alert"].get("scope", "files") == "files")]
        if not mine:
            return
        for e in mine:
            e["closed"] = now.isoformat()
            self._save(e)
        names = sorted({e["alert"]["reason"] for e in mine})
        self._queue("solved", {"answer": "solved", "subject": SUBJECT["solved"], "client": client, "period": period,
                               "came_in": "a later run or check ended well.", "wrong": f"nothing any more. {len(mine)} alert{'s are' if len(mine) != 1 else ' is'} closed.",
                               "side": "nobody's. The problem is gone.", "did": "we closed the alert" + ("s." if len(mine) != 1 else "."), "todo": "nothing.", "reason": " ".join(names), "run": ""})

    def watch(self, runs: Path) -> None:
        watch_runs(self.outbox, runs)

    def close(self, number: str, who: str, why: str) -> bool:
        """A person closes one alert by hand. The reason is free text, so it stays in the outbox and goes into no mail."""
        e = self.entries.get(number)
        if e is None or e["kind"] != "alert" or e.get("closed"):
            return False
        now = self.now()
        e.update(closed=now.isoformat(), closed_by=who, closed_why=why)
        self._save(e)
        a = e["alert"]
        self._queue("closed", {"answer": "closed", "subject": SUBJECT["closed"], "client": a.get("client", ""), "period": a.get("period", ""),
                               "came_in": "a command on our PC.", "wrong": f"nothing any more. alert {number} was closed by hand by {who}.",
                               "side": "nobody's. A person closed it.", "did": "we closed the alert. The reason that was given is kept in the outbox on the PC.", "todo": "nothing.",
                               "reason": a["reason"], "run": a.get("run", "")})
        return True

    def _woke(self, now: datetime, within: float) -> bool:
        """We were away ourselves (the PC slept, or we were stopped) and came back less than `within` seconds ago.

        What is still alive gets that long to say so, before its old sign of life is held against it."""
        woke = self.state.get("woke")
        return bool(woke) and (now - datetime.fromisoformat(woke)).total_seconds() <= within

    def _runs(self, now: datetime) -> None:
        if self._woke(now, RUN_SILENT_S):
            return
        last = self.state.get("runs_looked")
        if last and (now - datetime.fromisoformat(last)).total_seconds() < RUNS_LOOK_S:
            return
        self.state["runs_looked"] = now.isoformat()
        self._runs_look(now)

    def _runs_look(self, now: datetime) -> None:
        """A run that is marked as running and gave no sign of life for two minutes was killed, or the PC went off under it."""
        for runs in read_json(self.outbox / RUNS_FOLDERS, []) or []:
            for marker in sorted(Path(runs).glob("*/run.json")):
                info = read_json(marker)
                if not info or info.get("state") != "running":
                    continue
                sign = read_json(marker.parent / RUN_ALIVE) or {}
                try:
                    last = datetime.fromisoformat(sign.get("at") or info["started"])
                except (KeyError, ValueError):
                    continue
                if last.tzinfo is None or (now - last).total_seconds() <= RUN_SILENT_S:
                    continue
                step = sign.get("step") or info.get("step") or "the start"
                if info.get("tmp") and Path(info["tmp"]).exists():
                    shutil.rmtree(info["tmp"], ignore_errors=True)
                info.update(state="ended", answer=OUR_SIDE, reasons=["RUN-CUT-OFF"], found_cut_off=True, found_by="the alert service")
                write_json(marker, info)
                self.raise_(answer=OUR_SIDE, subject=SUBJECT[OUR_SIDE], client=info.get("client", ""), period=info.get("period", ""),
                            came_in=info.get("came_in") or f"files for a run that started {info.get('started_text', 'at a time not known')}.",
                            wrong=f"the run gave no sign of life since {stamp(last)}. It was at the step \"{step}\". The program was stopped or it hangs.",
                            side="our side. The client has nothing to do.",
                            did="no report was made. The last report is unchanged. What the run left half-made was cleared away. The files are kept as they came.",
                            todo="run it again with the same command.", reason="RUN-CUT-OFF", run=info.get("run", marker.parent.name))

    def _queue(self, kind: str, alert: dict) -> dict:
        now = self.now()
        n = self.state.get("next", 1)
        self.state["next"] = n + 1
        e = {"id": f"{n:06d}", "kind": kind, "key": f"{kind}|{n}", "alert": alert, "count": 1, "first": now.isoformat(), "last": now.isoformat(), "state": "pending", "attempts": 0, "due": now.isoformat(), "closed": ""}
        self.entries[e["id"]] = e
        self._save(e)
        self._save_state()
        return e

    # ---- the clock's work
    def tick(self) -> None:
        now = self.now()
        before = self.state.get("tick")
        if before and (now - datetime.fromisoformat(before)).total_seconds() > GAP_S:
            self.state["woke"] = now.isoformat()
        self._ingest()
        self._runs(now)
        self._gap(now)
        self._watchdog(now)
        self._daily(now)
        self._send_due(now)
        last = self.state.get("beat")
        if not last or (now - datetime.fromisoformat(last)).total_seconds() >= BEAT_S or not self.started:
            self.state["beat"] = now.isoformat()
            write_json(self.outbox / SIGN, {"at": now.isoformat(), "not_delivered": sum(1 for e in self.entries.values() if e["state"] == "not delivered")})
        self.state["tick"] = now.isoformat()
        self.started = True
        self._save_state()

    def _gap(self, now: datetime) -> None:
        last = self.state.get("tick")
        if not last:
            return
        last = datetime.fromisoformat(last)
        if (now - last).total_seconds() > GAP_S:
            self.ours("NOBODY-WATCHED", f"nobody was watching from {stamp(last)} to {stamp(now)}. The PC slept or was off, or the program was stopped.",
                      "look at what came in during that time. Everything that came due in that time is handled now.", did="we started watching again.")

    def _watchdog(self, now: datetime) -> None:
        sign = read_json(self.outbox / WATCHDOG_SIGN)
        if sign is None:
            if not self.state.get("watchdog_seen"):
                return                       # it never ran next to this outbox: nothing to miss
            last = datetime.fromisoformat(self.state["watchdog_seen"])
        else:
            last = datetime.fromisoformat(sign["at"])
            self.state["watchdog_seen"] = sign["at"]
        late = (now - last).total_seconds() > MISSED_BEATS * BEAT_S + 15 and not self._woke(now, MISSED_BEATS * BEAT_S + 15)
        if late and not self.state.get("watchdog_down"):
            self.state["watchdog_down"] = True
            self.ours("WATCHDOG-STOPPED", f"the watchdog gave no sign of life since {stamp(last)}. If the main program stops now, nobody will be told.", "start the watchdog again.", scope="system")
        elif not late and self.state.get("watchdog_down"):
            self.state["watchdog_down"] = False
            self.solved("", reasons=["WATCHDOG-STOPPED"])

    def _daily(self, now: datetime) -> None:
        zone = ZoneInfo(ZONE)
        local = now.astimezone(zone)
        due_day = local.date() if local.time() >= DAILY_AT else local.date() - timedelta(days=1)
        if not self.state.get("daily"):
            self.state["daily"] = due_day.isoformat()     # the first daily mail comes at the next fixed time
        if self.state["daily"] >= due_day.isoformat():
            return
        counts = self.state["counts"]
        open_ = self.open_alerts()
        lost = [e for e in self.entries.values() if e["state"] == "not delivered"]
        lines = [f"{k}: {v:,}" for k, v in sorted(counts.items())] or ["Nothing came in."]
        body_alert = {"answer": "daily", "subject": SUBJECT["daily"], "client": "", "period": "",
                      "came_in": "; ".join(lines), "wrong": f"{len(open_)} alert{'s are' if len(open_) != 1 else ' is'} open" + (": " + ", ".join(sorted({e['alert']['reason'] + (f" ({e['count']:,} times)" if e['count'] > 1 else "") for e in open_})) + "." if open_ else "."),
                      "side": "see each open alert.", "did": f"{len(lost)} mail{'s were' if len(lost) != 1 else ' was'} not delivered.", "todo": "nothing, if no alert is open. A day without this mail is a sign in itself.",
                      "reason": "DAILY", "run": ""}
        body_alert["subject"] = f"The day up to {DAILY_AT:%H:%M} on {due_day:%B} {due_day.day}"
        self._queue("daily", body_alert)
        self.state["daily"] = due_day.isoformat()
        self.state["counts"] = {}

    def _send_due(self, now: datetime) -> None:
        for e in sorted(self.entries.values(), key=lambda e: e["id"]):
            if e["state"] != "pending" or datetime.fromisoformat(e["due"]) > now:
                continue
            subject, body = render(e["alert"], e["count"], stamp(datetime.fromisoformat(e["first"])), e["id"] if e["kind"] == "alert" else "")
            try:
                self.send(subject, body)
            except Exception as err:
                e["attempts"] += 1
                e["error"] = type(err).__name__
                if e["attempts"] > len(RETRY_AFTER_S):
                    e["state"] = "not delivered"
                else:
                    e["due"] = (now + timedelta(seconds=RETRY_AFTER_S[e["attempts"] - 1])).isoformat()
            else:
                e["state"], e["sent"], e["sent_count"] = "delivered", now.isoformat(), e["count"]
            self._save(e)
