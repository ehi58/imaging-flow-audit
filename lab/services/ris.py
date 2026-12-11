"""Lab RIS: takes orders over MLLP, keeps them in Postgres as ris_rw, replies AA.

A stand-in for a real RIS. It reads the order's identifiers and nothing else.
"""
from __future__ import annotations

import os
import signal
import threading
import uuid

import psycopg

from monitor import clock, hl7lite, mllp

PORT = int(os.environ.get("RIS_PORT", "6700"))
_local = threading.local()

UPSERT = """
INSERT INTO orders (accession, placer_order_number, filler_order_number, mrn, facility_id, procedure_code, order_control, ordered_at, control_id)
VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
ON CONFLICT (accession) DO UPDATE SET order_control = EXCLUDED.order_control, procedure_code = EXCLUDED.procedure_code
"""


def conn():
    c = getattr(_local, "conn", None)
    if c is None or c.closed or c.broken:
        c = _local.conn = psycopg.connect(autocommit=True, connect_timeout=3)
    return c


def order_row(msg: hl7lite.Message) -> tuple:
    first = lambda v: v.split("^")[0]  # noqa: E731
    accession = first(msg.field("IPC", 1)) or first(msg.field("OBR", 18)) or first(msg.field("ORC", 3))
    ordered = hl7lite.parse_ts(msg.field("ORC", 9))
    return (accession, first(msg.field("ORC", 2)), first(msg.field("ORC", 3)), first(msg.field("PID", 3)), first(msg.field("PV1", 3)),
            first(msg.field("OBR", 4)), msg.field("ORC", 1), ordered.utc if ordered else None, msg.control_id)


def handle(raw: str, peer: str) -> str:
    now = clock.get().now()
    msg = hl7lite.Message(raw)
    reply = lambda code, text="": hl7lite.ack(msg, code, control_id="R" + uuid.uuid4().hex, when=now, app="LABRIS", facility="LAB", text=text)  # noqa: E731
    if msg.kind != "order":
        return reply("AR", "the RIS takes orders only")
    row = order_row(msg)
    if not row[0]:
        return reply("AR", "the order has no accession")
    try:
        with conn().cursor() as cur:
            cur.execute(UPSERT, row)
    except Exception as e:
        _local.conn = None
        print(f"could not store order {msg.control_id}: {type(e).__name__}")
        return reply("AE", "the RIS could not store the order")
    print(f"order {row[0]} stored")
    return reply("AA")


def main() -> None:
    server = mllp.serve(PORT, handle)
    print(f"lab RIS: MLLP on port {PORT}")
    stop = threading.Event()
    signal.signal(signal.SIGTERM, lambda *_: stop.set())
    stop.wait()
    server.shutdown()


if __name__ == "__main__":
    main()
