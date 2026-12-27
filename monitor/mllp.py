"""MLLP: the framing HL7 v2 uses on a TCP link. One start byte, the message, two end bytes."""
from __future__ import annotations

import socket
import socketserver
import ssl
import threading
from typing import Callable, NamedTuple

SB, EB, CR = b"\x0b", b"\x1c", b"\x0d"
MAX_BYTES = 5 * 1024 * 1024   # a message larger than this is refused and not held in memory
IDLE_S = 30.0                 # a message that started and then gets no more bytes for this long is cut off


class Problem(NamedTuple):
    """Something the byte stream held that is not a whole message."""
    kind: str    # "cut off", "too large", "too large, ended" (its end mark came, so the sender waits for a reply), or "no start mark"
    size: int


def frame(message: str) -> bytes:
    return SB + message.encode("utf-8") + EB + CR


class Reader:
    """Pulls whole messages out of a byte stream."""

    def __init__(self, max_bytes: int = MAX_BYTES) -> None:
        self._buf = b""
        self._skip = False        # inside a message that was too large: drop bytes until it ends
        self.max_bytes = max_bytes

    @property
    def pending(self) -> bool:
        """A message has started and has not ended yet."""
        return self._skip or self._buf.startswith(SB)

    def feed(self, data: bytes) -> list[str]:
        """The whole messages in the stream. Use `take` to also see what was cut off or too large."""
        return [item for item in self.take(data) if isinstance(item, str)]

    def take(self, data: bytes) -> list:
        """Whole messages (str) and problems (Problem), in the order they came.

        - A new start mark before an end mark: the message before it was cut off. The next one is read as usual.
        - More than `max_bytes` with no end mark: the bytes are dropped at once, and the rest is skipped up to the end mark.
        """
        self._buf += data
        out: list = []
        while True:
            start = self._buf.find(SB)
            end = self._buf.find(EB + CR, 1 if not self._skip else 0)
            if self._skip:
                if end >= 0 and (start < 0 or end < start):
                    out.append(Problem("too large, ended", 0))
                    self._buf, self._skip = self._buf[end + 2:], False
                elif start >= 0:                       # it never ended, and a new message starts
                    self._buf, self._skip = self._buf[start:], False
                else:
                    self._buf = EB if self._buf.endswith(EB) else b""    # an end mark may be split over two reads
                    return out
                continue
            if start < 0:
                if self._buf.strip(b" \t\r\n" + EB):   # bytes with no start mark are not a message. They are counted, not kept
                    out.append(Problem("no start mark", len(self._buf)))
                self._buf = b""
                return out
            if start > 0:
                if self._buf[:start].strip(b" \t\r\n" + EB):
                    out.append(Problem("no start mark", start))
                self._buf = self._buf[start:]
                end = self._buf.find(EB + CR, 1)
            again = self._buf.find(SB, 1)
            if again >= 0 and (end < 0 or again < end):
                if again > 1:
                    out.append(Problem("cut off", again - 1))
                self._buf = self._buf[again:]
                continue
            if end < 0:
                if len(self._buf) - 1 > self.max_bytes:
                    out.append(Problem("too large", len(self._buf) - 1))
                    self._buf, self._skip = (EB if self._buf.endswith(EB) else b""), True
                return out
            body, self._buf = self._buf[1:end], self._buf[end + 2:]
            if len(body) > self.max_bytes:
                out += [Problem("too large", len(body)), Problem("too large, ended", len(body))]
            else:
                out.append(body.decode("utf-8", errors="replace"))

    def drop(self) -> Problem | None:
        """Free what is held of a message that never ended. Returns the problem to report, if it is a new one."""
        held, skipping = len(self._buf), self._skip
        self._buf, self._skip = b"", False
        return Problem("cut off", max(held - 1, 0)) if held and not skipping else None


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
          identify: Callable[[dict | None], object] | None = None, problem: Callable[..., str | None] | None = None, idle_s: float = IDLE_S,
          max_bytes: int = MAX_BYTES) -> socketserver.ThreadingTCPServer:
    """Serve MLLP until shut down. `handle(message, peer)` returns the reply.

    `problem(found, peer, sender)` is told about a message that was cut off or too large. It may
    return a reply. A message that started and then gets no more bytes for `idle_s` seconds is
    reported as cut off, its bytes are freed and the link is closed. The sender opens a new one.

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
            reader = Reader(max_bytes)
            try:
                while True:
                    sock.settimeout(idle_s if reader.pending else None)
                    try:
                        data = sock.recv(65536)
                    except TimeoutError:
                        found = reader.drop()
                        if found and problem:
                            problem(found, peer, sender)
                        return
                    if not data:
                        found = reader.drop()         # the link closed in the middle of a message
                        if found and problem:
                            problem(found, peer, sender)
                        return
                    for item in reader.take(data):
                        if isinstance(item, Problem):
                            reply = problem(item, peer, sender) if problem else None
                        else:
                            reply = handle(item, peer, sender) if identify else handle(item, peer)
                        if reply:
                            sock.sendall(frame(reply))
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
