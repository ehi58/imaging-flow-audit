"""Monitor listener, version 0.

It receives HL7 over MLLP on a mutual-TLS link, stores the raw message with its
three times (T1), and replies AA. A message whose control ID it already holds
for that client is acknowledged again and not stored twice. If it cannot store a
message it replies AE, so the engine keeps the message in its queue and sends it
again.

The sender's TLS certificate says which client a message belongs to
(monitor/config/clients.yaml). Nothing in the message can change that. Each row
is written inside a transaction that names the client, and the database's
row-level security refuses a row for any other client.

It also takes the engine's own counts, which the engine's stats channel pushes
every real minute. The monitor holds no login on the engine.

It reads headers, times and the order's priority field only. It never reads a
result's content (rule 9).
"""
from __future__ import annotations

import os
import signal
import ssl
import threading
import uuid

from monitor import clients as clients_mod
from monitor import clock, hl7lite, mllp

PORT = int(os.environ.get("LISTENER_PORT", "6671"))
FUTURE_SKEW_S = 120  # T9: warn when a source's sent time is this far ahead of our receive time
TEST_CLIENT = clients_mod.Client("CL-TEST", "unit-test", "UTC")
DOUBT_NOTE = {"twice": "a time with no offset falls in the hour the clocks repeat; the earlier time was used",
              "never": "a time with no offset falls in the hour the clocks skip; it was read with the offset before the change"}

INSERT = """
INSERT INTO messages (client_id, control_id, kind, message_type, hl7_version, sending_app, sending_facility, event_time_utc, sent_time_utc,
                      source_offset, offset_assumed, assumed_time_zone, received_lab_utc, received_real_utc, ack_code, ack_of, priority, priority_field, raw)
VALUES (%(client_id)s, %(control_id)s, %(kind)s, %(message_type)s, %(hl7_version)s, %(sending_app)s, %(sending_facility)s, %(event_time_utc)s, %(sent_time_utc)s,
        %(source_offset)s, %(offset_assumed)s, %(assumed_time_zone)s, %(received_lab_utc)s, %(received_real_utc)s, %(ack_code)s, %(ack_of)s, %(priority)s, %(priority_field)s, %(raw)s)
ON CONFLICT (client_id, control_id) DO NOTHING
"""
INSERT_STATS = """
INSERT INTO engine_stats (client_id, control_id, sent_real_utc, received_real_utc, channel_id, channel_name, connector_id, connector_name, state,
                          received, filtered, queued, sent, errored)
VALUES (%(client_id)s, %(control_id)s, %(sent_real_utc)s, %(received_real_utc)s, %(channel_id)s, %(channel_name)s, %(connector_id)s, %(connector_name)s, %(state)s,
        %(received)s, %(filtered)s, %(queued)s, %(sent)s, %(errored)s)
ON CONFLICT (client_id, control_id, channel_id, connector_id) DO NOTHING
"""


def record(msg: hl7lite.Message, *, received_lab, received_real, client: clients_mod.Client = TEST_CLIENT) -> dict:
    """The row for one message: whose it is, its identity, its three times and, for an order, its priority.

    `notes` lists what the monitor wants on record about the message. It is not a column.
    """
    # A time with no offset is read in the facility's time zone (its own, or the client's), never with a fixed offset.
    zone = client.zone_for(msg.field("PV1", 3).split("^")[0], msg.field("MSH", 4).split("^")[0])
    sent = hl7lite.parse_ts(msg.field("MSH", 7), zone)
    # If the message states its offset in MSH-7 and leaves it off the event time, the event takes the stated offset.
    event = hl7lite.parse_ts(hl7lite.event_field(msg), sent.offset if sent and not sent.assumed else zone)
    stamp = sent or event
    stamps = [s for s in (sent, event) if s]
    row = {
        "client_id": client.id,
        "control_id": msg.control_id,
        "kind": msg.kind,
        "message_type": msg.message_type,
        "hl7_version": msg.version,
        "sending_app": msg.field("MSH", 3),
        "sending_facility": msg.field("MSH", 4),
        "event_time_utc": event.utc if event else None,
        "sent_time_utc": sent.utc if sent else None,
        "source_offset": stamp.offset if stamp else None,
        # A row is "assumed" when any time it keeps had no offset of its own.
        "offset_assumed": any(s.assumed for s in stamps) if stamp else True,
        "assumed_time_zone": next((s.zone for s in stamps if s.zone), None),
        "received_lab_utc": received_lab,
        "received_real_utc": received_real,
        "ack_code": msg.field("MSA", 1) if msg.kind == "ack" else None,
        "ack_of": msg.field("MSA", 2) if msg.kind == "ack" else None,
        "priority": None,
        "priority_field": None,
        "raw": msg.raw,
        "notes": [DOUBT_NOTE[d] for d in dict.fromkeys(s.doubt for s in stamps if s.doubt)],
    }
    if msg.kind == "order":
        value, where, code = hl7lite.priority(msg)
        if value is None:
            # No priority, or a code that is neither stat nor routine: use the client's setting.
            # The default is the stricter STAT deadline.
            value = "STAT" if client.missing_priority == "stat" else "ROUTINE"
            row["notes"].append("priority missing" if not code else f"priority code {code[:8]} in {where} is not stat or routine")
            row["notes"].append(f"counted as {value} (client setting missing_priority={client.missing_priority})")
            where = "missing"
        row["priority"], row["priority_field"] = value, where
    return row


def _count(text: str) -> int | None:
    try:
        return int(text)
    except ValueError:
        return None


def stats_rows(msg: hl7lite.Message, *, received_real, client: clients_mod.Client = TEST_CLIENT) -> list[dict]:
    """One row per ZST segment of an engine stats message. The engine stamps real time, not lab time."""
    sent = hl7lite.parse_ts(msg.field("MSH", 7), "+0000")
    rows = []
    for seg in msg.all("ZST"):
        f = seg + [""] * (12 - len(seg))
        connector = _count(f[4])
        if not f[2] or connector is None:
            continue
        rows.append({"client_id": client.id, "control_id": msg.control_id, "sent_real_utc": sent.utc if sent else None, "received_real_utc": received_real,
                     "channel_id": f[2], "channel_name": f[3], "connector_id": connector, "connector_name": f[5], "state": f[6],
                     "received": _count(f[7]), "filtered": _count(f[8]), "queued": _count(f[9]), "sent": _count(f[10]), "errored": _count(f[11])})
    return rows


class Store:
    """Postgres, as monitor_rw. One connection per thread; a broken one is replaced.

    Every write happens in a transaction that first names the client. The
    database's row-level security then refuses any row for another client.
    """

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
        """True when the row is new, False when this client already sent this control ID."""
        try:
            conn = self._conn()
            with conn.transaction(), conn.cursor() as cur:
                cur.execute("SELECT set_config('monitor.client_id', %s, true)", (row["client_id"],))
                cur.execute(INSERT, row)
                new = cur.rowcount == 1
                if not new:
                    cur.execute("INSERT INTO duplicates (client_id, control_id, received_real_utc) VALUES (%s, %s, %s)", (row["client_id"], row["control_id"], row["received_real_utc"]))
                else:
                    for note in row.get("notes", ()):
                        cur.execute("INSERT INTO notes (client_id, control_id, note, noted_real_utc) VALUES (%s, %s, %s, %s)", (row["client_id"], row["control_id"], note, row["received_real_utc"]))
                return new
        except Exception:
            self._local.conn = None
            raise

    def save_stats(self, rows: list[dict]) -> int:
        """How many connector rows were new."""
        if not rows:
            return 0
        try:
            conn = self._conn()
            new = 0
            with conn.transaction(), conn.cursor() as cur:
                cur.execute("SELECT set_config('monitor.client_id', %s, true)", (rows[0]["client_id"],))
                for row in rows:
                    cur.execute(INSERT_STATS, row)
                    new += cur.rowcount
            return new
        except Exception:
            self._local.conn = None
            raise


def make_handler(store, log=print):
    def handle(raw: str, peer: str, client: clients_mod.Client | None = None) -> str:
        client = client or TEST_CLIENT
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
        if msg.kind == "stats":
            try:
                new = store.save_stats(stats_rows(msg, received_real=received_real, client=client))
            except Exception as e:
                log(f"could not store stats {msg.control_id} for {client.id}: {type(e).__name__}")
                return reply("AE", "the monitor could not store the stats")
            log(f"{client.id} stats {msg.control_id}: {new} connector rows")
            return reply("AA")
        row = record(msg, received_lab=received_lab, received_real=received_real, client=client)
        try:
            new = store.save(row)
        except Exception as e:  # the store is down: do not acknowledge what we did not keep
            log(f"could not store {msg.control_id} for {client.id}: {type(e).__name__}")
            return reply("AE", "the monitor could not store the message")
        if row["sent_time_utc"] and (row["sent_time_utc"] - received_lab).total_seconds() > FUTURE_SKEW_S:
            log(f"clock warning: {client.id} {msg.control_id} was sent {(row['sent_time_utc'] - received_lab).total_seconds():.0f} s ahead of our receive time")
        for note in row["notes"] if new else ():
            log(f"note: {client.id} {msg.control_id}: {note}")
        log(f"{client.id} {'stored' if new else 'duplicate'} {row['kind']} {msg.control_id}")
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
    known = clients_mod.load()
    identify = lambda cert: known.get(clients_mod.common_name(cert) or "")  # noqa: E731
    server = mllp.serve(PORT, make_handler(Store()), context=tls_context(), identify=identify)
    print(f"monitor listener v0: MLLP over mutual TLS on port {PORT}; no plain-text link; clients: {', '.join(sorted(c.id for c in known.values()))}")
    stop = threading.Event()
    signal.signal(signal.SIGTERM, lambda *_: stop.set())
    signal.signal(signal.SIGINT, lambda *_: stop.set())
    stop.wait()
    server.shutdown()


if __name__ == "__main__":
    main()
