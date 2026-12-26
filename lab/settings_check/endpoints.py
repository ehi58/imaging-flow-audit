"""The systems around the made-up client's engine. Synthetic lab. Made-up messages only.

One small program plays four receivers over MLLP:

    schedule   the company's schedule      port 6700
    homeb      home B's inbox              port 6711
    homed      home D's inbox              port 6712
    support    the support desk            port 6720

It writes down every message it gets, with the time, and replies AA. It keeps no
other state and changes nothing in a message.

A test run steers it with one file, /io/control.json:

    {"run": "clean-seed1", "refuse": {"T031": "AE"}, "down": ["schedule"]}

  run      the name of the log file: /io/received-<run>.jsonl
  refuse   message control IDs to refuse, each with its code: AE (error) or AR (reject)
  down     links to cut: the port is closed, and a connection is refused
  drop     message control IDs to take and then close the link on, with no reply and nothing written
           down, each with how many times. It is for one question only: what does the engine do when
           a receiver goes away in the middle of a message? (check/drop_probe.py)

It reads the file ten times a second and writes what it did to /io/state.json.
It uses the Python standard library and the lab's one clock (monitor/clock.py, time rule T2).
"""
from __future__ import annotations

import json
import os
import socketserver
import threading
import time
from pathlib import Path

from monitor import clock

IO = Path(os.environ.get("ENDPOINTS_IO", "/io"))
# The trace: for every message, when it came in, when it was written down and when the reply left.
# It lies on the container's own disk, not in the folder shared with the PC, so that it can't be held up from outside.
TRACE = Path(os.environ.get("ENDPOINTS_TRACE", "/tmp/endpoints-trace.jsonl"))
PORTS = {"schedule": 6700, "homeb": 6711, "homed": 6712, "support": 6720}
SB, EB, CR = b"\x0b", b"\x1c", b"\x0d"

lock = threading.Lock()
control = {"run": "", "refuse": {}, "down": [], "drop": {}}
seq = [0]


def now() -> str:
    return clock.get().real_now().strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"


def field(message: str, segment: str, n: int) -> str:
    for line in message.replace("\n", "\r").split("\r"):
        parts = line.split("|")
        if parts[0] == segment:
            i = n - 1 if segment == "MSH" else n
            return parts[i] if len(parts) > i else ""
    return ""


def ack(message: str, code: str, link: str) -> str:
    stamp = clock.get().real_now().strftime("%Y%m%d%H%M%S") + "+0000"
    cid = field(message, "MSH", 10)
    return f"MSH|^~\\&|{link.upper()}|LAB|ENGINE|XRAYCO|{stamp}||ACK|K{cid}|P|2.5.1\rMSA|{code}|{cid}"


def trace(event: str, link: str, cid: str, **more) -> None:
    row = {"at": now(), "run": control["run"], "link": link, "id": cid, "event": event, **more}
    try:
        with lock, TRACE.open("a", encoding="utf-8") as f:
            f.write(json.dumps(row) + "\n")
    except OSError:
        pass


def record(link: str, message: str) -> str:
    cid = field(message, "MSH", 10)
    with lock:
        code = control["refuse"].get(cid, "AA") if link != "support" else "AA"
        seq[0] += 1
        row = {"seq": seq[0], "link": link, "at": now(), "id": cid, "reply": code, "raw": message}
        run = control["run"] or "none"
        with (IO / f"received-{run}.jsonl").open("a", encoding="utf-8") as f:
            f.write(json.dumps(row) + "\n")
    return ack(message, code, link)


def make_server(link: str) -> socketserver.ThreadingTCPServer:
    class Handler(socketserver.BaseRequestHandler):
        def handle(self) -> None:
            buf = b""
            try:
                while True:
                    data = self.request.recv(65536)
                    if not data:
                        return
                    buf += data
                    while True:
                        start = buf.find(SB)
                        end = buf.find(EB + CR, start + 1) if start >= 0 else -1
                        if start < 0 or end < 0:
                            break
                        message = buf[start + 1:end].decode("utf-8", errors="replace")
                        buf = buf[end + 2:]
                        cid = field(message, "MSH", 10)
                        trace("came in", link, cid)
                        with lock:
                            left = control["drop"].get(cid, 0)
                            if left:
                                control["drop"][cid] = left - 1
                        if left:
                            trace("link closed with no reply, on purpose", link, cid)
                            return
                        try:
                            reply = record(link, message)
                        except OSError as e:
                            trace("not written down", link, cid, error=type(e).__name__, errno=e.errno)
                            raise
                        trace("written down", link, cid)
                        try:
                            self.request.sendall(SB + reply.encode("utf-8") + EB + CR)
                        except OSError as e:
                            trace("reply did not leave", link, cid, error=type(e).__name__)
                            raise
                        trace("reply left", link, cid)
            except OSError:
                return

    class Server(socketserver.ThreadingTCPServer):
        allow_reuse_address = True
        daemon_threads = True

    server = Server(("0.0.0.0", PORTS[link]), Handler)
    threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True).start()
    return server


def write_state(servers: dict, serial) -> None:
    state = {"run": control["run"], "open": sorted(servers), "serial": serial, "at": now()}
    tmp = IO / "state.json.tmp"
    tmp.write_text(json.dumps(state), encoding="utf-8")
    # The folder is shared with the PC. While the test run reads the file, the swap can be refused for a moment.
    for _ in range(200):
        try:
            os.replace(tmp, IO / "state.json")
            return
        except OSError:
            time.sleep(0.02)
    raise OSError("could not write /io/state.json")


def main() -> None:
    IO.mkdir(parents=True, exist_ok=True)
    servers: dict[str, socketserver.ThreadingTCPServer] = {}
    last_text = None
    print("endpoints: schedule 6700, home B 6711, home D 6712, support desk 6720", flush=True)
    while True:
        try:
            text = (IO / "control.json").read_text(encoding="utf-8")
            wanted = json.loads(text)
        except (OSError, ValueError):
            text, wanted = "", {}
        if text != last_text or not servers and not wanted.get("down"):
            with lock:
                control["run"] = str(wanted.get("run", ""))
                control["refuse"] = {k: v for k, v in dict(wanted.get("refuse") or {}).items() if v in ("AE", "AR")}
                control["down"] = [d for d in wanted.get("down", []) if d in PORTS]
                control["drop"] = {k: int(v) for k, v in dict(wanted.get("drop") or {}).items()}
            for link in PORTS:
                if link in control["down"] and link in servers:
                    s = servers.pop(link)
                    s.shutdown()
                    s.server_close()
                elif link not in control["down"] and link not in servers:
                    servers[link] = make_server(link)
            write_state(servers, wanted.get("serial"))
            last_text = text
        time.sleep(0.1)


if __name__ == "__main__":
    main()
