"""Monitor listener, version 0.

It receives HL7 over MLLP on a mutual-TLS link, stores the raw message with its
three times (T1), and replies AA. A message whose control ID it already holds is
acknowledged again and not stored twice. If it cannot store a message it replies
AE, so the engine keeps the message in its queue and sends it again.

It reads headers and times only. It never reads a result's content (rule 9).
"""
from __future__ import annotations

import os
import signal
import ssl
import threading
import uuid

from monitor import clock, hl7lite, mllp

PORT = int(os.environ.get("LISTENER_PORT", "6671"))
DEFAULT_OFFSET = os.environ.get("SOURCE_DEFAULT_UTC_OFFSET", "+0000")
FUTURE_SKEW_S = 120  # T9: warn when a source's sent time is this far ahead of our receive time

INSERT = """
INSERT INTO messages (control_id, kind, message_type, sending_app, sending_facility, event_time_utc, sent_time_utc,
                      source_offset, offset_assumed, received_lab_utc, received_real_utc, ack_code, ack_of, raw)
VALUES (%(control_id)s, %(kind)s, %(message_type)s, %(sending_app)s, %(sending_facility)s, %(event_time_utc)s, %(sent_time_utc)s,
        %(source_offset)s, %(offset_assumed)s, %(received_lab_utc)s, %(received_real_utc)s, %(ack_code)s, %(ack_of)s, %(raw)s)
ON CONFLICT (control_id) DO NOTHING
"""


def record(msg: hl7lite.Message, *, received_lab, received_real, default_offset: str = DEFAULT_OFFSET) -> dict:
    """The row for one message: its identity and its three times."""
    sent = hl7lite.parse_ts(msg.field("MSH", 7), default_offset)
    event = hl7lite.parse_ts(hl7lite.event_field(msg), sent.offset if sent else default_offset)
    stamp = sent or event
    return {
        "control_id": msg.control_id,
        "kind": msg.kind,
        "message_type": msg.message_type,
        "sending_app": msg.field("MSH", 3),
        "sending_facility": msg.field("MSH", 4),
        "event_time_utc": event.utc if event else None,
        "sent_time_utc": sent.utc if sent else None,
        "source_offset": stamp.offset if stamp else default_offset,
        "offset_assumed": stamp.assumed if stamp else True,
        "received_lab_utc": received_lab,
        "received_real_utc": received_real,
        "ack_code": msg.field("MSA", 1) if msg.kind == "ack" else None,
        "ack_of": msg.field("MSA", 2) if msg.kind == "ack" else None,
        "raw": msg.raw,
    }


class Store:
    """Postgres, as monitor_rw. One connection per thread; a broken one is replaced."""

    def __init__(self) -> None:
        self._local = threading.local()

    def _conn(self):
        import psycopg

        c = getattr(self._local, "conn", None)
        if c is None or c.closed or c.broken:
            c = psycopg.connect(autocommit=True, connect_timeout=3)  # PGHOST, PGDATABASE, PGUSER, PGPASSWORD
            self._local.conn = c
        return c

    def save(self, row: dict) -> bool:
        """True when the row is new, False when this control ID was already stored."""
        try:
            with self._conn().cursor() as cur:
                cur.execute(INSERT, row)
                new = cur.rowcount == 1
                if not new:
                    cur.execute("INSERT INTO duplicates (control_id, received_real_utc) VALUES (%s, %s)", (row["control_id"], row["received_real_utc"]))
                return new
        except Exception:
            self._local.conn = None
            raise


def make_handler(store, log=print):
    def handle(raw: str, peer: str) -> str:
        c = clock.get()
        received_real, received_lab = c.real_now(), c.now()
        try:
            msg = hl7lite.Message(raw)
        except ValueError as e:
            log(f"rejected a message from {peer}: {e}")
            return "MSH|^~\\&|MONITOR|LAB|||" + hl7lite.fmt_ts(received_lab) + "||ACK|" + uuid.uuid4().hex + "|P|2.8\rMSA|AR||not an HL7 message\r"
        reply = lambda code, text="": hl7lite.ack(msg, code, control_id="M" + uuid.uuid4().hex, when=received_lab, app="MONITOR", facility="LAB", text=text)  # noqa: E731
        if not msg.control_id:
            return reply("AR", "no message control ID")
        row = record(msg, received_lab=received_lab, received_real=received_real)
        try:
            new = store.save(row)
        except Exception as e:  # the store is down: do not acknowledge what we did not keep
            log(f"could not store {msg.control_id}: {type(e).__name__}")
            return reply("AE", "the monitor could not store the message")
        if row["sent_time_utc"] and (row["sent_time_utc"] - received_lab).total_seconds() > FUTURE_SKEW_S:
            log(f"clock warning: {msg.control_id} was sent {(row['sent_time_utc'] - received_lab).total_seconds():.0f} s ahead of our receive time")
        log(f"{'stored' if new else 'duplicate'} {row['kind']} {msg.control_id}")
        return reply("AA")

    return handle


def tls_context() -> ssl.SSLContext:
    """TLS 1.2 or newer, and the client must show a certificate from the lab CA."""
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.minimum_version = ssl.TLSVersion.TLSv1_2
    ctx.load_cert_chain(os.environ["LISTENER_CERT"], os.environ["LISTENER_KEY"])
    ctx.load_verify_locations(os.environ["LISTENER_CA"])
    ctx.verify_mode = ssl.CERT_REQUIRED
    return ctx


def main() -> None:
    server = mllp.serve(PORT, make_handler(Store()), context=tls_context())
    print(f"monitor listener v0: MLLP over mutual TLS on port {PORT}; no plain-text link")
    stop = threading.Event()
    signal.signal(signal.SIGTERM, lambda *_: stop.set())
    signal.signal(signal.SIGINT, lambda *_: stop.set())
    stop.wait()
    server.shutdown()


if __name__ == "__main__":
    main()
