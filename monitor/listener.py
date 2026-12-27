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

Bad messages (added 25 December 2026). Nothing is dropped in silence:

- Two different messages with one number: both are kept, the second is marked, and an alert goes out.
  The same message again is a duplicate, also when only its sent time differs.
- A message that can't be used (no patient, order or exam line, or no time that can be read) is kept
  and marked "can't be used", with the reason. So is one whose time is far in the past or the future;
  for that one our time of receipt is used.
- A message of a type or an HL7 version we did not plan for is kept and counted as "not watched".
- A message that is not HL7, has no number, or is over 5 MB is refused, counted, and an alert goes out.
- An alert is one small file in the outbox. The listener never waits for a mail server.
"""
from __future__ import annotations

import hashlib
import os
import re
import signal
import ssl
import threading
import uuid
from pathlib import Path

from monitor import clients as clients_mod
from monitor import clock, dbpool, hl7lite, mllp

PORT = int(os.environ.get("LISTENER_PORT", "6671"))
FUTURE_SKEW_S = 120  # T9: warn when a source's sent time is this far ahead of our receive time
TEST_CLIENT = clients_mod.Client("CL-TEST", "unit-test", "UTC")
# The versions whose field positions hl7lite.priority_fields covers, as the standard published them.
WATCHED_VERSIONS = {"2.3", "2.3.1", "2.4", "2.5", "2.5.1", "2.6", "2.7", "2.7.1", "2.8", "2.8.1", "2.8.2", "2.9"}
FAR_FUTURE_S = 10 * 60            # a time more than 10 minutes ahead of our receipt: the sender's clock is wrong, since no event lies ahead
STRAY_IN_AN_HOUR = 3              # this many times bytes with no start mark in one hour: one mail
FAR_PAST_S = 366 * 24 * 3600      # or more than a year before it
NEEDED = {"order": (("PID", "patient line"), ("ORC", "order line"), ("OBR", "exam line")), "result": (("PID", "patient line"), ("OBR", "exam line"))}
CANT = "can't be used"
MESSAGE_HOLD_S = 60               # a burst of bad messages is one mail with a count
THE_CLIENT, NOT_KNOWN = "the client's system.", "not known yet. It can be the client's system or the link between us."
NOTES_AT = "The message numbers are in the monitor's notes and in details.log, on the PC."
ALERTS = {   # reason: (whose side, what is wrong, what we did, what to do)
    "SAME-NUMBER-OTHER-CONTENT": (THE_CLIENT, "two different messages came with the same message number.", "we kept both and marked the second one. Nothing was thrown away.",
                                  "ask the client why their system uses one message number twice. " + NOTES_AT),
    "MESSAGE-CUT-OFF": (NOT_KNOWN, "a message started and did not end.", "we could not keep it, because it was not whole. The next message was read as usual.",
                        "see if it happens again. If it does, ask the client whether their system or the link stops in the middle of a message."),
    "MESSAGE-TOO-LARGE": (THE_CLIENT, "a message was larger than 5 MB.", "we refused it and did not hold it in memory.",
                          "ask the client what their system sends. An order or a report is a few thousand letters."),
    "MESSAGE-NOT-USABLE": (THE_CLIENT, "a message came that can't be used. A line or a time that we need is missing.", "we kept it and marked it \"can't be used\", with the reason. It is not watched.",
                           "ask the client to send it again. " + NOTES_AT),
    "MESSAGE-NOT-USABLE/cut": (NOT_KNOWN, "a message came that stops early, as if it was cut off.", "we kept it and marked it \"can't be used\", with the reason. It is not watched.",
                               "ask the client to send it again. " + NOTES_AT),
    "MESSAGE-TIME-FAR-OFF": (THE_CLIENT, "a message has a time that is more than 10 minutes ahead of our clock, or more than a year back.", "we kept it and marked it. For its deadline we use our own time of receipt.",
                             "ask the client to check the clock of their system. " + NOTES_AT),
    "MESSAGES-IN-ONE-FRAME": (THE_CLIENT, "two or more messages came in one frame. A frame holds one message.", "we read each of them by itself and kept what could be kept. The sender got one answer for the frame.",
                              "ask the client why their system puts several messages into one frame. " + NOTES_AT),
    "BYTES-WITH-NO-START-MARK": (NOT_KNOWN, "bytes came over the link with no start mark, three times or more in one hour. A message begins with a start mark.",
                                 "we counted them and kept none of them. They got no answer, because they are no message.",
                                 "ask the client what their system sends, and whether another program calls this port. The time of each one is in details.log, on the PC."),
    "MESSAGE-REFUSED": (THE_CLIENT, "something came over the link that is not an HL7 message with a message number.", "we refused it and counted it. The sender got the answer \"refused\".",
                        "ask the client what their system sent. The time of each one is in details.log, on the PC."),
}


class NoAlerts:
    """For a listener with no outbox, as in the older tests."""
    def raise_(self, **kw): pass
    def ours(self, *a, **kw): pass
    def solved(self, *a, **kw): pass
    def count(self, *a, **kw): pass
    def local(self, line): pass


def same_message(a: str, b: str) -> bool:
    """The same message again, also when only the time it was sent (MSH-7) differs."""
    def without_sent_time(raw: str) -> str:
        lines = re.split(r"[\r\n]+", raw.strip())
        f = lines[0].split("|")
        if len(f) > 6:
            f[6] = ""
        return "\r".join(["|".join(f), *lines[1:]])
    return without_sent_time(a) == without_sent_time(b)


def second_with_same_number(row: dict) -> dict:
    """The row for a message whose number another, different message already has. Both are kept.

    The first message keeps the number. The second gets the number with a short mark made from its own
    content, so the same second message sent again is a duplicate of it.
    """
    mark = hashlib.sha256("\r".join(re.split(r"[\r\n]+", row["raw"].strip())[1:]).encode("utf-8")).hexdigest()[:8]
    return {**row, "control_id": f"{row['control_id']}#other-{mark}",
            "notes": [*row["notes"], f"same number as another message with other content ({row['control_id']}); both are kept"]}


def usable(msg: hl7lite.Message, sent, event) -> tuple[str, bool] | None:
    """None when the message can be used. Otherwise why not, and whether it looks cut off."""
    missing = [words for segment, words in NEEDED.get(msg.kind, ()) if msg.seg(segment) is None]
    if missing:
        if not msg.raw.endswith(("\r", "\n")):     # every line of a whole message ends with a line end
            return f"it stops early, as if it was cut off (no {', no '.join(missing)})", True
        return "no " + ", no ".join(missing), False
    if msg.kind in NEEDED and not sent and not event:
        return "no time that can be read", False
    return None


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
        "flags": {},     # what the listener tells a person about. Like `notes`, it is not a column.
    }
    flags = row["flags"]
    letters = msg.raw.count("\ufffd")
    if letters:
        flags["unreadable"] = letters
        row["notes"].append(f"{letters} letter{'s' if letters != 1 else ''} that can't be read (the message is not in UTF-8)")
    version = msg.version
    if msg.kind == "other" or (msg.kind in NEEDED and version not in WATCHED_VERSIONS):
        why = f"message type {msg.message_type[:12] or 'missing'}" if msg.kind == "other" else (f"HL7 version {version[:8]}" if version else "no HL7 version")
        flags["not_watched"] = why
        row["notes"].append(f"not watched: {why} is not one we planned for")
        row["kind"] = "other"        # we do not know where its fields are, so we do not guess a deadline for it
        return row
    if msg.other_separators:
        row["notes"].append("the message names other separators than the usual ones; it was read as it says")
    bad = usable(msg, sent, event)
    # MSH-11 is the processing ID (HL7 table 0103): P is production, T is training, D is debugging. A T or a D on the
    # live link is a test. It is kept and marked, a person is told, and it is not an order to watch.
    processing = msg.field("MSH", 11).split("^")[0].strip().upper()
    if not bad and processing in ("T", "D"):
        bad = (f"a test message on the live link (MSH-11 is {processing})", False)
        flags["test"] = True
    if bad:
        flags["unusable"] = bad
        row["notes"].append(f"{CANT}: {bad[0]}")
    # A time that stands there and can't be read. The note names the field, never what stood in it.
    event_at = {"order": "ORC-9", "result": "OBR-22"}.get(msg.kind, "MSH-7")
    for where, (value, read) in {"MSH-7": (msg.field("MSH", 7), sent), event_at: (hl7lite.event_field(msg), event)}.items():
        if value.strip() and read is None:
            flags["time_unread"] = True
            row["notes"].append(f"the time in {where} can't be read; it is not written as HL7 writes a time")
    if msg.kind == "order":
        default = "STAT" if client.missing_priority == "stat" else "ROUTINE"
        groups = hl7lite.order_groups(msg)
        if len(groups) > 1:
            # Several orders in one message. Each has its own priority. The message is watched by the stricter one.
            found = [hl7lite.group_priority(g, version) for g in groups]
            values = [v or default for v, _, _ in found]
            first_stat = next((n for n, v in enumerate(values) if v == "STAT"), 0)
            row["priority"], row["priority_field"] = values[first_stat], found[first_stat][1]
            flags["orders"] = len(groups)
            row["notes"].append(f"{len(groups)} orders in one message (more than one order): " + ", ".join(f"order {n} is {v}" for n, v in enumerate(values, 1)) + f". The message is watched as {row['priority']}")
            if any(v is None for v, _, _ in found):
                row["notes"].append(f"an order with no priority is counted as {default} (client setting missing_priority={client.missing_priority})")
        else:
            value, where, code = hl7lite.priority(msg)
            if value is None:
                # No priority, or a code that is neither stat nor routine: use the client's setting.
                # The default is the stricter STAT deadline.
                value = default
                row["notes"].append("priority missing" if not code else f"priority code {code[:8]} in {where} is not stat or routine")
                row["notes"].append(f"counted as {value} (client setting missing_priority={client.missing_priority})")
                where = "missing"
            row["priority"], row["priority_field"] = value, where
        control = msg.field("ORC", 1).strip().upper()
        if control in hl7lite.CANCELLED:
            flags["cancelled"] = True
            row["kind"] = "cancel"       # kept, and not an order to watch: no deadline runs for an order that was cancelled
            row["notes"].append(f"a cancelled order (ORC-1 is {control}); it is not watched as an order")
        elif control == "XO":
            row["notes"].append("a change to an order that was sent before (ORC-1 is XO)")
    if flags.get("test"):
        row["kind"] = "test"
    return row


def far_off(row: dict) -> bool:
    """Mark a row whose time is far from our time of receipt, and use our time of receipt for its deadline.

    The listener calls this with the row it is about to store, so the receipt time is the real one.
    """
    if row["kind"] not in NEEDED or "unusable" in row["flags"]:
        return False
    far = []
    for name in ("event", "sent"):
        when = row[f"{name}_time_utc"]
        ahead = (when - row["received_lab_utc"]).total_seconds() if when else 0
        if ahead > FAR_FUTURE_S or -ahead > FAR_PAST_S:
            far.append(f"{name} time in {when.year}")
    if far:
        row["flags"]["far_off"] = True
        row["notes"].append(f"the message's time is far from now ({', '.join(far)}); our time of receipt is used for the deadline")
        row["event_time_utc"] = row["received_lab_utc"]
    return bool(far)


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
    """Postgres, as monitor_rw, through a small fixed pool of connections. A broken one is replaced.

    Every write happens in a transaction that first names the client. The
    database's row-level security then refuses any row for another client.
    """

    def __init__(self, pool: dbpool.Pool | None = None) -> None:
        self.pool = pool or dbpool.Pool(_connect, int(os.environ.get("DB_POOL_SIZE", dbpool.DEFAULT_SIZE)))

    def save(self, row: dict):
        """True when the row is new. False when this client already sent this message.

        "other" when the client already sent a different message with this number: the new one is kept
        too, under the number with a mark (see second_with_same_number).
        """
        with self.pool.connection() as conn, conn.transaction(), conn.cursor() as cur:
            cur.execute("SELECT set_config('monitor.client_id', %s, true)", (row["client_id"],))
            cur.execute(INSERT, row)
            new, kept = cur.rowcount == 1, True
            if not new:
                cur.execute("SELECT raw FROM messages WHERE client_id = %s AND control_id = %s", (row["client_id"], row["control_id"]))
                held = cur.fetchone()
                if held and not same_message(held[0], row["raw"]):
                    row = second_with_same_number(row)
                    cur.execute(INSERT, row)
                    new, kept = cur.rowcount == 1, "other"
            if not new:
                cur.execute("INSERT INTO duplicates (client_id, control_id, received_real_utc) VALUES (%s, %s, %s)", (row["client_id"], row["control_id"], row["received_real_utc"]))
                return False
            for note in row.get("notes", ()):
                cur.execute("INSERT INTO notes (client_id, control_id, note, noted_real_utc) VALUES (%s, %s, %s, %s)", (row["client_id"], row["control_id"], note, row["received_real_utc"]))
            return kept

    def save_stats(self, rows: list[dict]) -> int:
        """How many connector rows were new."""
        if not rows:
            return 0
        new = 0
        with self.pool.connection() as conn, conn.transaction(), conn.cursor() as cur:
            cur.execute("SELECT set_config('monitor.client_id', %s, true)", (rows[0]["client_id"],))
            for row in rows:
                cur.execute(INSERT_STATS, row)
                new += cur.rowcount
        return new


def _connect():
    import psycopg

    return psycopg.connect(autocommit=True, connect_timeout=3)  # PGHOST, PGDATABASE, PGUSER, PGPASSWORD


def make_handler(store, log=print, alerts=None):
    """`handle(raw, peer, client)` answers one message. `handle.problem(found, peer, client)` takes what the byte layer could not read.

    `alerts` is a monitor.alerts.core.Spool (or anything with its methods). Telling it never waits and never fails the answer.
    """
    alerts = alerts or NoAlerts()
    state = {"db_down": False, "stray": [], "stray_told": None}

    def safely(call, *a, **kw) -> None:
        try:
            call(*a, **kw)
        except Exception as e:      # an alert that can't be written must not cost the client an answer
            log(f"could not write an alert: {type(e).__name__}")

    def tell(reason: str, client, local: str, key: str = "") -> None:
        side, wrong, did, todo = ALERTS[key or reason]
        safely(alerts.raise_, hold=MESSAGE_HOLD_S, answer="message", subject="Messages need a look", client=client.id, period="", came_in="messages from the client's system, over the link.",
               wrong=wrong, side=side, did=did, todo=todo, reason=reason, run="", scope="messages", variant=key.partition("/")[2])
        safely(alerts.local, f"{client.id} {reason}: {local}")

    def count(kind: str) -> None:
        safely(alerts.count, "messages", kind)

    def refuse(client, received_lab, why: str, local: str, reason: str = "MESSAGE-REFUSED") -> str:
        log(f"refused a message from {local}: {why}")
        count("refused")
        if reason == "MESSAGE-REFUSED":
            tell(reason, client, f"{local}: {why}")
        return "MSH|^~\\&|MONITOR|LAB|||" + hl7lite.fmt_ts(received_lab) + "||ACK|" + uuid.uuid4().hex + f"|P|2.8\rMSA|AR||{why}\r"

    def database(down: bool, client, what: str, error: str = "") -> None:
        if down:
            log(f"could not store {what} for {client.id}: {error}")
            safely(alerts.ours, "DATABASE-DOWN", "the monitor could not store a message. Its database did not answer.", "start the database again. Then see that the messages come in again.",
                   did="we answered \"not stored\", so the client's system keeps each message and sends it again. Nothing is lost.", came_in="messages from the client's system, over the link.",
                   hold=MESSAGE_HOLD_S, scope="system")
        elif state["db_down"]:
            safely(alerts.solved, "", "", ["DATABASE-DOWN"])
        state["db_down"] = down

    def handle(raw: str, peer: str, client: clients_mod.Client | None = None) -> str:
        """One frame. A frame holds one message. When it holds several, each is read by itself and a person is told."""
        client = client or TEST_CLIENT
        lines = re.split(r"(?<=[\r\n])", raw)
        starts = [n for n, l in enumerate(lines) if n and re.match(r"MSH[^A-Za-z0-9\s]", l) and lines[0].startswith("MSH")]
        if not starts:
            return one(raw, peer, client)
        parts = ["".join(lines[a:b]) for a, b in zip([0] + starts, starts + [len(lines)])]
        replies = [one(part, peer, client, f"it came with {len(parts) - 1} other message{'s' if len(parts) > 2 else ''} in one frame") for part in parts]
        log(f"{client.id}: {len(parts)} messages in one frame from {peer}")
        count("several in one frame")
        tell("MESSAGES-IN-ONE-FRAME", client, f"{peer}: {len(parts)} messages in one frame")
        codes = [hl7lite.Message(r).field("MSA", 1) for r in replies]
        # One frame gets one answer. An error for any of them is the answer, so that none goes lost in silence.
        return next((r for r, code in zip(replies, codes) if code == "AE"), next((r for r, code in zip(replies, codes) if code == "AR"), replies[0]))

    def one(raw: str, peer: str, client: clients_mod.Client, frame_note: str = "") -> str:
        c = clock.get()
        received_real, received_lab = c.real_now(), c.now()
        if "\x00" in raw:
            # The message is to blame, not our database: no database keeps a zero byte in a text. A final no, so that
            # the sender does not send it again for ever and block its own queue.
            return refuse(client, received_lab, "a zero byte inside the message", peer)
        try:
            msg = hl7lite.Message(raw)
        except ValueError:
            return refuse(client, received_lab, "not an HL7 message", peer)
        reply = lambda code, text="": hl7lite.ack(msg, code, control_id="M" + uuid.uuid4().hex, when=received_lab, app="MONITOR", facility="LAB", text=text)  # noqa: E731
        if not msg.control_id:
            refuse(client, received_lab, "no message control ID", peer)
            return reply("AR", "no message control ID")
        if msg.kind == "stats":
            try:
                new = store.save_stats(stats_rows(msg, received_real=received_real, client=client))
            except Exception as e:
                database(True, client, f"stats {msg.control_id}", type(e).__name__)
                return reply("AE", "the monitor could not store the stats")
            database(False, client, "")
            log(f"{client.id} stats {msg.control_id}: {new} connector rows")
            return reply("AA")
        row = record(msg, received_lab=received_lab, received_real=received_real, client=client)
        flags = row["flags"]
        if frame_note:
            row["notes"].append(frame_note)
        far_off(row)
        try:
            new = store.save(row)
        except Exception as e:  # the store is down: do not acknowledge what we did not keep
            database(True, client, msg.control_id, type(e).__name__)
            return reply("AE", "the monitor could not store the message")
        database(False, client, "")
        if row["sent_time_utc"] and (row["sent_time_utc"] - received_lab).total_seconds() > FUTURE_SKEW_S:
            log(f"clock warning: {client.id} {msg.control_id} was sent {(row['sent_time_utc'] - received_lab).total_seconds():.0f} s ahead of our receive time")
        if not new:
            count("duplicate")
            log(f"{client.id} duplicate {row['kind']} {msg.control_id}")
            return reply("AA")
        for note in row["notes"]:
            log(f"note: {client.id} {msg.control_id}: {note}")
        count("stored")
        if new == "other":
            log(f"note: {client.id} {msg.control_id}: a different message already has this number; both are kept")
            tell("SAME-NUMBER-OTHER-CONTENT", client, msg.control_id)
        if "unusable" in flags:
            count(CANT)
            tell("MESSAGE-NOT-USABLE", client, f"{msg.control_id}: {flags['unusable'][0]}", "MESSAGE-NOT-USABLE/cut" if flags["unusable"][1] else "")
        if flags.get("far_off"):
            tell("MESSAGE-TIME-FAR-OFF", client, msg.control_id)
        if "not_watched" in flags:
            count("not watched")
        if flags.get("cancelled"):
            count("cancelled order")
        if flags.get("orders"):
            count("more than one order")
        if flags.get("time_unread"):
            count("a time that can't be read")
        if "unreadable" in flags:
            count("unreadable letters")
        log(f"{client.id} {'stored'} {row['kind']} {msg.control_id}")
        return reply("AA")

    def problem(found: mllp.Problem, peer: str, client: clients_mod.Client | None = None) -> str | None:
        client = client or TEST_CLIENT
        if found.kind == "no start mark":        # no message, so no answer. Counted, and after a few in one hour one mail
            now = clock.get().real_now()
            log(f"bytes with no start mark from {peer}: {found.size:,} bytes were dropped")
            count("no start mark")
            state["stray"] = [t for t in state["stray"] if (now - t).total_seconds() < 3600] + [now]
            if len(state["stray"]) >= STRAY_IN_AN_HOUR and (state["stray_told"] is None or (now - state["stray_told"]).total_seconds() >= 3600):
                state["stray_told"] = now
                tell("BYTES-WITH-NO-START-MARK", client, f"{peer}, {len(state['stray'])} times in one hour")
            return None
        if found.kind == "too large, ended":     # the sender waits for an answer
            return refuse(client, clock.get().now(), "the message is larger than 5 MB", peer, reason="MESSAGE-TOO-LARGE")
        reason = "MESSAGE-TOO-LARGE" if found.kind == "too large" else "MESSAGE-CUT-OFF"
        log(f"{reason.lower()} from {peer}: {found.size:,} bytes were dropped")
        tell(reason, client, f"{peer}, {found.size:,} bytes")
        return None

    handle.problem = problem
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
    alerts = None
    if os.environ.get("ALERT_OUTBOX"):       # the folder the alert service reads; with none, the listener works as before
        from monitor.alerts import core
        alerts = core.Spool(Path(os.environ["ALERT_OUTBOX"]))
    handle = make_handler(Store(), alerts=alerts)
    server = mllp.serve(PORT, handle, context=tls_context(), identify=identify, problem=handle.problem)
    print(f"monitor listener v0: MLLP over mutual TLS on port {PORT}; no plain-text link; clients: {', '.join(sorted(c.id for c in known.values()))}; alerts: {'the outbox' if alerts else 'off'}")
    stop = threading.Event()
    signal.signal(signal.SIGTERM, lambda *_: stop.set())
    signal.signal(signal.SIGINT, lambda *_: stop.set())
    while not stop.wait(5):
        if alerts:
            alerts.flush()               # counts and bursts go to the outbox every five seconds
    if alerts:
        alerts.flush()
    server.shutdown()


if __name__ == "__main__":
    main()
