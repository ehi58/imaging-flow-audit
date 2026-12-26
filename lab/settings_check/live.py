"""A stand-in for a client's live system: the control of the "no way out" test. Synthetic lab.

It is not on the copy's network. It sits on a network of its own, called `outside`. A copy that is shut
in can't reach it. A copy that is joined to `outside` on purpose can. The test does both and compares:

    open   (the control)   a message from the engine arrives here
    shut   (every real run) nothing arrives here

It writes down every connection it gets, with the time and the number of bytes, in /io/live.jsonl.
It answers an HL7 message with AA, as a live system would. It uses the Python standard library and
the lab's one clock (monitor/clock.py, time rule T2).
"""
from __future__ import annotations

import json
import os
import socketserver
from pathlib import Path

from monitor import clock

IO = Path(os.environ.get("ENDPOINTS_IO", "/io"))
PORT = 6800
SB, EB, CR = b"\x0b", b"\x1c", b"\x0d"


def now() -> str:
    return clock.get().real_now().strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"


class Handler(socketserver.BaseRequestHandler):
    def handle(self) -> None:
        got = b""
        self.request.settimeout(3)
        try:
            while EB + CR not in got and len(got) < 1_000_000:
                data = self.request.recv(65536)
                if not data:
                    break
                got += data
        except OSError:
            pass
        with (IO / "live.jsonl").open("a", encoding="utf-8") as f:
            f.write(json.dumps({"at": now(), "bytes": len(got), "a_message": EB + CR in got}) + "\n")
        if EB + CR in got:
            stamp = clock.get().real_now().strftime("%Y%m%d%H%M%S") + "+0000"
            try:
                self.request.sendall(SB + f"MSH|^~\\&|LIVE|OUTSIDE|ENGINE|XRAYCO|{stamp}||ACK|L1|P|2.5.1\rMSA|AA|".encode() + EB + CR)
            except OSError:
                pass


class Server(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True


def main() -> None:
    IO.mkdir(parents=True, exist_ok=True)
    print(f"live: a stand-in for a live system, on port {PORT}, on the network 'outside'", flush=True)
    Server(("0.0.0.0", PORT), Handler).serve_forever()


if __name__ == "__main__":
    main()
