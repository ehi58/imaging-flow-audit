"""MLLP: the framing HL7 v2 uses on a TCP link. One start byte, the message, two end bytes."""
from __future__ import annotations

import socket
import socketserver
import ssl
import threading
from typing import Callable

SB, EB, CR = b"\x0b", b"\x1c", b"\x0d"


def frame(message: str) -> bytes:
    return SB + message.encode("utf-8") + EB + CR


class Reader:
    """Pulls whole messages out of a byte stream."""

    def __init__(self) -> None:
        self._buf = b""

    def feed(self, data: bytes) -> list[str]:
        self._buf += data
        out = []
        while True:
            start = self._buf.find(SB)
            end = self._buf.find(EB + CR, start + 1) if start >= 0 else -1
            if start < 0 or end < 0:
                if start > 0:
                    self._buf = self._buf[start:]
                return out
            out.append(self._buf[start + 1:end].decode("utf-8", errors="replace"))
            self._buf = self._buf[end + 2:]


def send(host: str, port: int, message: str, *, context: ssl.SSLContext | None = None, server_hostname: str | None = None, timeout: float = 10.0) -> str:
    """Send one message and return the reply. Raises on a refused link or no reply."""
    with socket.create_connection((host, port), timeout=timeout) as raw:
        sock = context.wrap_socket(raw, server_hostname=server_hostname or host) if context else raw
        try:
            sock.sendall(frame(message))
            reader = Reader()
            while True:
                data = sock.recv(65536)
                if not data:
                    raise ConnectionError("the link closed before a reply came")
                got = reader.feed(data)
                if got:
                    return got[0]
        finally:
            if context:
                sock.close()


def serve(port: int, handle: Callable[..., str], *, context: ssl.SSLContext | None = None, host: str = "0.0.0.0", log: Callable[[str], None] = print,
          identify: Callable[[dict | None], object] | None = None) -> socketserver.ThreadingTCPServer:
    """Serve MLLP until shut down. `handle(message, peer)` returns the reply.

    With a TLS context, a client that does not complete the handshake gets no
    reply and the link is closed. There is no plain-text fallback.

    With `identify`, the client's certificate decides who the sender is:
    `identify(peer_certificate)` returns the sender, or None to refuse the link.
    The reply then comes from `handle(message, peer, sender)`.
    """

    class Handler(socketserver.BaseRequestHandler):
        def handle(self) -> None:
            peer = f"{self.client_address[0]}:{self.client_address[1]}"
            sock = self.request
            if context:
                try:
                    sock.settimeout(5)
                    sock = context.wrap_socket(sock, server_side=True)
                    sock.settimeout(None)
                except (ssl.SSLError, OSError) as e:
                    log(f"refused {peer}: no TLS handshake ({type(e).__name__})")
                    return
            sender = None
            if identify:
                sender = identify(sock.getpeercert() if context else None)
                if sender is None:
                    log(f"refused {peer}: its certificate names no known client")
                    try:
                        sock.close()
                    except OSError:
                        pass
                    return
            reader = Reader()
            try:
                while True:
                    data = sock.recv(65536)
                    if not data:
                        return
                    for message in reader.feed(data):
                        sock.sendall(frame(handle(message, peer, sender) if identify else handle(message, peer)))
            except (ConnectionError, ssl.SSLError, OSError):
                return
            finally:
                try:
                    sock.close()
                except OSError:
                    pass

    class Server(socketserver.ThreadingTCPServer):
        allow_reuse_address = True
        daemon_threads = True
        request_queue_size = 128   # a burst after an outage opens many links at once

    server = Server((host, port), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server
