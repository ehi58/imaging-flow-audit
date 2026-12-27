"""The lab's stand-in mailbox: a small mail server that keeps every mail and delivers none.

    python -m lab.services.mailbox [--port 2525] [--folder lab/run/mailbox]

It listens on 127.0.0.1 only. It speaks just enough SMTP for Python's own mail client. Each mail is
kept as a file, and `index.html` in the same folder lists them, newest first. Nothing leaves the PC.
It uses the Python standard library only.
"""
from __future__ import annotations

import html
import socketserver
import threading
from email import message_from_bytes, policy
from pathlib import Path

from monitor import clock


class Mailbox:
    def __init__(self, folder: Path, port: int = 0, host: str = "127.0.0.1", hang: bool = False):
        """`hang` is for tests: the server takes a connection and never answers."""
        if host not in ("127.0.0.1", "localhost"):
            raise ValueError("the stand-in mailbox listens on this PC only")
        self.folder = Path(folder)
        self.folder.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        box = self

        class Handler(socketserver.StreamRequestHandler):
            def handle(self) -> None:
                if hang:
                    threading.Event().wait(30)
                    return
                say = lambda text: self.wfile.write((text + "\r\n").encode())  # noqa: E731
                say("220 lab-mailbox.test stand-in mailbox")
                sender, to = "", []
                while True:
                    line = self.rfile.readline()
                    if not line:
                        return
                    word = line.decode("utf-8", "replace").strip()
                    verb = word[:4].upper()
                    if verb in ("EHLO", "HELO"):
                        say("250 lab-mailbox.test")
                    elif verb == "MAIL":
                        sender, to = word.split(":", 1)[1].strip().split(" ")[0].strip("<>"), []
                        say("250 OK")
                    elif verb == "RCPT":
                        to.append(word.split(":", 1)[1].strip().strip("<>"))
                        say("250 OK")
                    elif verb == "DATA":
                        say("354 end with a line that holds one dot")
                        data = b""
                        while True:
                            part = self.rfile.readline()
                            if not part or part in (b".\r\n", b".\n"):
                                break
                            data += part[1:] if part.startswith(b"..") else part
                        box._keep(sender, to, data)
                        say("250 kept")
                    elif verb == "RSET" or verb == "NOOP":
                        say("250 OK")
                    elif verb == "QUIT":
                        say("221 bye")
                        return
                    else:
                        say("502 not known here")

        class Server(socketserver.ThreadingTCPServer):
            allow_reuse_address = True
            daemon_threads = True

        self.server = Server((host, port), Handler)
        self.port = self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def _keep(self, sender: str, to: list[str], data: bytes) -> None:
        with self._lock:
            n = len(list(self.folder.glob("mail-*.eml"))) + 1
            stamp = clock.get().real_now().strftime("%Y-%m-%d %H:%M:%S UTC")
            (self.folder / f"mail-{n:04d}.eml").write_bytes(f"X-Kept-At: {stamp}\r\nX-Envelope-From: {sender}\r\nX-Envelope-To: {', '.join(to)}\r\n".encode() + data)
            self.page()

    def mails(self) -> list[dict]:
        out = []
        for p in sorted(self.folder.glob("mail-*.eml")):
            m = message_from_bytes(p.read_bytes(), policy=policy.default)
            out.append({"file": p.name, "kept": m["X-Kept-At"], "from": m["From"], "to": m["To"], "subject": m["Subject"], "body": m.get_content().replace("\r\n", "\n")})
        return out

    def page(self) -> Path:
        """A page a person can open: the mails, newest first."""
        rows = []
        for m in reversed(self.mails()):
            rows.append(f"<section><h2>{html.escape(m['subject'])}</h2><p class=meta>From {html.escape(m['from'])} to {html.escape(m['to'])}. Kept {html.escape(m['kept'])}.</p><pre>{html.escape(m['body'])}</pre></section>")
        text = ("<!doctype html><meta charset=utf-8><title>Stand-in mailbox</title><style>body{font:15px/1.45 system-ui,sans-serif;margin:24px;background:#f4f4f2;color:#222}"
                "h1{font-size:20px}section{background:#fff;border:1px solid #ccc;border-radius:6px;padding:12px 16px;margin:12px 0}h2{font-size:16px;margin:0 0 4px}"
                ".meta{color:#666;margin:0 0 8px;font-size:13px}pre{white-space:pre-wrap;font:13px/1.45 ui-monospace,Consolas,monospace;margin:0}</style>"
                f"<h1>Stand-in mailbox of the lab. Made-up data. {len(rows)} mail{'s' if len(rows) != 1 else ''}. Nothing here left this PC.</h1>" + "".join(rows))
        path = self.folder / "index.html"
        path.write_text(text, encoding="utf-8")
        return path

    def stop(self) -> None:
        self.server.shutdown()
        self.server.server_close()


def main() -> None:
    import argparse
    import signal

    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=2525)
    ap.add_argument("--folder", type=Path, default=Path(__file__).resolve().parents[1] / "run" / "mailbox")
    a = ap.parse_args()
    box = Mailbox(a.folder, a.port)
    print(f"stand-in mailbox on 127.0.0.1:{box.port}; mails are kept in {a.folder}")
    stop = threading.Event()
    signal.signal(signal.SIGTERM, lambda *_: stop.set())
    signal.signal(signal.SIGINT, lambda *_: stop.set())
    stop.wait()
    box.stop()


if __name__ == "__main__":
    main()
