"""The door of the settings check's copy: the only container with a network that has a way out. Synthetic lab.

The copy of the client's engine sits on a network with no way out (compose.yaml: `internal: true`).
Docker can't publish a port from such a network. So this small program stands between the PC and the
engine: it takes a connection on a published port and passes it on to the engine, on the same port.

    8443   the engine's API (the check loads and reads the settings here)
    6661   orders in        6662   reports in        6665   the control's own channel

It passes bytes inward only on a connection that the PC opened. It never opens a connection outward,
and the engine can't use it to get out: the engine can only answer on a connection that came in.
Python standard library only.
"""
from __future__ import annotations

import socket
import threading

PORTS = (8443, 6661, 6662, 6665)
ENGINE = "engine"


def pipe(a: socket.socket, b: socket.socket) -> None:
    try:
        while True:
            data = a.recv(65536)
            if not data:
                break
            b.sendall(data)
    except OSError:
        pass
    finally:
        for s in (a, b):
            try:
                s.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass


def serve(port: int) -> None:
    server = socket.create_server(("0.0.0.0", port), reuse_port=False)
    server.listen(64)
    while True:
        client, _ = server.accept()
        try:
            inner = socket.create_connection((ENGINE, port), timeout=5)
            inner.settimeout(None)
        except OSError:
            client.close()          # the engine is not up yet, or nothing listens on this port
            continue
        threading.Thread(target=pipe, args=(client, inner), daemon=True).start()
        threading.Thread(target=pipe, args=(inner, client), daemon=True).start()


def main() -> None:
    print(f"door: ports {', '.join(map(str, PORTS))} pass inward to the engine; nothing passes outward", flush=True)
    for port in PORTS[1:]:
        threading.Thread(target=serve, args=(port,), daemon=True).start()
    serve(PORTS[0])


if __name__ == "__main__":
    main()
