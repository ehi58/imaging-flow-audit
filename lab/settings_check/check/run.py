"""One test run: send the plan through the engine that is up, and write down what happened.

    python -m lab.settings_check.check.run --label clean --seed 1

The engine must be up with a set of channels loaded (lab/settings_check/lab.py).
The run steers the receivers (which message they refuse, which link is cut), sends
every message of the plan in order, waits, reads the engine's settings and counts,
and writes one observation file: lab/run/settings-check/obs/<label>-seed<n>.json.

It judges nothing. The tests read the observation (lab/settings_check/tests).
"""
from __future__ import annotations

import argparse
import json
import socket
import time
from datetime import datetime, timezone
from pathlib import Path

from monitor import clock

from .. import lab
from . import plan as plans
from . import settings as settings_reader
from . import trace
from .compare import LIMIT_S, epoch

IO = lab.IO
OBS = lab.RUN / "obs"
PORTS = {"order": 6661, "report": 6662}
SB, EB, CR = b"\x0b", b"\x1c", b"\x0d"
HOLD_CUT_S = 4.0      # how long a cut link stays down after the last message behind it was sent
SETTLE_S = 3.0        # after the last arrival, wait this long for a second copy that should not come
QUEUES_S = 30.0       # how long the check waits for the engine's queues to be empty before it judges


def now() -> float:
    """The PC's time, in seconds, from the lab's one clock (time rule T2)."""
    return clock.get().real_now().timestamp()


def send(port: int, message: str, timeout: float = 30.0) -> str:
    """Send one message to the engine and return the code of its reply."""
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=timeout) as sock:
            sock.sendall(SB + message.encode("utf-8") + EB + CR)
            buf = b""
            while EB + CR not in buf:
                data = sock.recv(65536)
                if not data:
                    return "no reply (the link closed)"
                buf += data
        reply = buf[buf.find(SB) + 1:buf.find(EB + CR)].decode("utf-8", errors="replace")
        for line in reply.split("\r"):
            if line.startswith("MSA|"):
                return line.split("|")[1]
        return "no MSA in the reply"
    except OSError as e:
        return f"no reply ({type(e).__name__})"


class Receivers:
    """Steers lab/settings_check/endpoints.py through its control file, and reads what it wrote down."""

    def __init__(self, run: str, refuse: dict[str, str], drop: dict[str, int] | None = None):
        self.run, self.refuse, self.down, self.serial = run, refuse, [], int(now() * 1000)
        self.drop = dict(drop or {})
        self.clock_offset = 0.0
        (IO / f"received-{run}.jsonl").unlink(missing_ok=True)
        self.apply()

    def apply(self) -> float:
        """Write the control file and wait until the receivers say they did it. Returns the sender's time when they had."""
        self.serial += 1
        t0 = now()
        (IO / "control.json").write_text(json.dumps({"run": self.run, "refuse": self.refuse, "down": self.down, "drop": self.drop, "serial": self.serial}), encoding="utf-8")
        end = time.monotonic() + 20
        while time.monotonic() < end:
            try:
                state = json.loads((IO / "state.json").read_text(encoding="utf-8"))
            except (OSError, ValueError):
                state = {}
            if state.get("serial") == self.serial:
                t1 = now()
                self.clock_offset = epoch(state["at"]) - (t0 + t1) / 2
                return t1
            time.sleep(0.05)
        raise SystemExit("the receivers did not take the control file; is the made-up client up?")

    def cut(self, link: str) -> float:
        self.down = sorted(set(self.down) | {link})
        return self.apply()

    def restore(self, link: str) -> float:
        self.down = [d for d in self.down if d != link]
        return self.apply()

    def release(self) -> None:
        """Refuse nothing and cut nothing, so nothing of this run hangs on into the next."""
        self.refuse, self.down, self.drop = {}, [], {}
        self.apply()

    def received(self) -> list[dict]:
        path = IO / f"received-{self.run}.jsonl"
        if not path.exists():
            return []
        return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def queues(engine) -> dict[str, int]:
    """What waits in the engine's queues right now: "channel / place" -> how many. Empty when nothing waits."""
    out = {}
    for st in engine.statuses().values():
        for place, c in st["connectors"].items():
            if c.get("QUEUED_NOW"):
                out[f"{st['name']} / {place}"] = c["QUEUED_NOW"]
    return out


def wait_for_queues(engine, limit_s: float = QUEUES_S) -> dict:
    """Wait until nothing waits in the engine, or the time limit. The check judges a run only after this.

    A slow PC must not look like a lost message. When something still waits at the limit, the run is
    "not finished", and the observation says what waits where.
    """
    start = now()
    left = queues(engine)
    while left and now() - start < limit_s:
        time.sleep(0.5)
        left = queues(engine)
    return {"finished": not left, "waited_s": round(now() - start, 1), "limit_s": limit_s, "left_waiting": left}


def run(label: str, seed: int, *, engine=None, plan=None, drop: dict[str, int] | None = None) -> Path:
    """Send a plan and write the observation. With no `plan`, it is the first plan (plan.py), as the frozen tests expect."""
    e = engine or lab.connect()
    plan = plan or plans.build(seed)
    name = f"{label}-seed{seed}"
    rx = Receivers(name, {i.id: i.refuse_code for i in plan.items if i.refuse}, drop)
    sent, cuts, cut_n, n = [], [], 0, 0
    last_event = now()
    for step in plan.steps:
        if step[0] == "cut":
            cut_n += 1
            cuts.append({"link": step[1], "n": cut_n, "cut_at": rx.cut(step[1])})
        elif step[0] == "restore":
            time.sleep(HOLD_CUT_S)
            cuts[-1]["restored_at"] = rx.restore(step[1])
            last_event = cuts[-1]["restored_at"]
            # Let the messages that waited behind the cut arrive before the next step, for as long as "in time" allows.
            waited = {r["id"] for r in sent if r["cut_n"] == cut_n and not r["refuse"]}
            while now() < last_event + LIMIT_S and not waited <= {r["id"] for r in rx.received() if r["reply"] == "AA"}:
                time.sleep(0.25)
        else:
            item = step[1]
            n += 1
            at = now()
            ack = send(PORTS[item.kind], item.message)
            row = {k: getattr(item, k) for k in ("id", "kind", "group", "version", "home", "expect", "refuse", "refuse_code", "cut", "website", "behind")}
            row.update({"n": n, "sent_at": at, "ack": ack, "ack_seconds": round(now() - at, 3), "cut_n": cut_n if item.cut else 0})
            sent.append(row)
            last_event = now()

    # Wait for the last arrival: everything the plan expects, or the time limit, whichever comes first.
    expected = {i.id for i in plan.items if not i.refuse}
    refused = {i.id for i in plan.items if i.refuse}
    deadline = last_event + LIMIT_S + 2
    while now() < deadline:
        rows = rx.received()
        have = {r["id"] for r in rows if r["link"] != "support" and r["reply"] == "AA"}
        told = {r["id"][1:] for r in rows if r["link"] == "support"}
        if expected <= have and refused <= told:
            break
        time.sleep(0.25)
    queue_wait = wait_for_queues(e)
    time.sleep(SETTLE_S)
    settings = settings_reader.read(e)
    obs = {
        "label": label, "seed": seed, "made_up_data": True, "limit_s": LIMIT_S, "clock_offset_s": round(rx.clock_offset, 3),
        "started": datetime.fromtimestamp(sent[0]["sent_at"], timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "sent": sent, "cuts": cuts,
        "settings": settings, "received": rx.received(),
        # Were the engine's queues empty when the check stopped waiting? If not, the run is "not finished".
        "finished": queue_wait["finished"], "queues": queue_wait,
        # For every message: when it came in and when it left, from the engine's side and from the receivers' side.
        "engine_messages": trace.engine_messages(e, settings["channels"]), "receiver_trace": trace.receiver_trace(name),
    }
    rx.release()
    OBS.mkdir(parents=True, exist_ok=True)
    path = OBS / f"{name}.json"
    path.write_text(json.dumps(obs, indent=1), encoding="utf-8")
    return path


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--label", required=True)
    ap.add_argument("--seed", type=int, default=1)
    a = ap.parse_args()
    path = run(a.label, a.seed)
    obs = json.loads(path.read_text(encoding="utf-8"))
    print(f"sent {len(obs['sent'])} messages; the receivers wrote down {len(obs['received'])}; observation: {path}")


if __name__ == "__main__":
    main()
