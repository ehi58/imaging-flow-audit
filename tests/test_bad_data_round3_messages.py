"""Round 3, part 4: messages that a real system could send. Made-up data only.

The real frame reader and the real handler, with a stand-in database. The zero byte is also tried on the
real database, in the lab (lab/tests), because that is where it blamed our database.

The plan, committed before the code:

| Case | The answer it must get |
|---|---|
| Other separators in MSH-1 and MSH-2 (sealed case M4) | Read as the message says. Kept as an order, answer AA |
| Two orders in one message | Both are seen, each with its own priority. The message is watched by the stricter one |
| A cancelled order (ORC-1 is CA or OC) | Seen as cancelled. It is not kept as an order to watch |
| Two messages in one frame | Both are kept, and a person is told. Never one of them in silence |
| A zero byte inside | The message is to blame: a final no (AR), not "our database is down" (AE) |
| The sender's clock is hours or a day ahead | A person is told, and the deadline counts from our time of receipt |
| A time that can't be read | Kept, with a note |
| Bytes with no start mark | Counted. After three in one hour, one mail |
"""
from __future__ import annotations

import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
for p in (str(ROOT), str(ROOT / "tests")):
    if p not in sys.path:
        sys.path.insert(0, p)

from monitor import clock, hl7lite, listener, mllp  # noqa: E402

O = (ROOT / "data" / "samples" / "omi_o23_v2.8.hl7").read_text(encoding="utf-8").replace("\n", "\r")
if not O.endswith("\r"):
    O += "\r"
NOW = datetime(2025, 3, 4, 13, 17, tzinfo=timezone.utc)      # the sample order was placed at 08:15 and sent at 08:16, with no offset: the test client reads that as UTC
SECOND = "ORC|NW|PLC0000002^RIS|FIL0000002^RIS||SC||||20250304081500\rTQ1|1||||||||S^STAT^HL70485\rOBR|2|PLC0000002^RIS|FIL0000002^RIS|71046^Chest^C4\r"


def frame(m, enc="utf-8") -> bytes:
    return mllp.SB + (m if isinstance(m, bytes) else m.encode(enc)) + mllp.EB + mllp.CR


def seg(m: str, name: str, fn) -> str:
    return "\r".join(fn(l) if l.startswith(name) else l for l in m.split("\r"))


def fld(line: str, n: int, v: str) -> str:
    p = line.split("|")
    i = n - 1 if line.startswith("MSH") else n
    p += [""] * (i + 1 - len(p))
    p[i] = v
    return "|".join(p)


class Store:
    """Stands in for the database, with its rule for a number that comes twice and its refusal of a zero byte."""

    def __init__(self):
        self.rows = {}

    def save(self, row):
        if "\x00" in row["raw"]:
            raise ValueError("PostgreSQL text fields cannot contain NUL (0x00) bytes")     # what the real driver does
        old = self.rows.get(row["control_id"])
        if old is not None:
            if listener.same_message(old["raw"], row["raw"]):
                return False
            row = listener.second_with_same_number(row)
            self.rows[row["control_id"]] = row
            return "other"
        self.rows[row["control_id"]] = row
        return True


class Told(listener.NoAlerts):
    def __init__(self):
        self.reasons, self.counts, self.mails = [], [], []

    def raise_(self, **k):
        self.reasons.append(k.get("reason"))
        self.mails.append(k)

    def ours(self, key, *a, **k):
        self.reasons.append(key)

    def count(self, what, kind=""):
        self.counts.append(kind)


class Rig:
    def __init__(self):
        self.sim = clock.SimClock(NOW)
        clock.use(self.sim)
        self.store, self.told, self.logs, self.reader, self.codes = Store(), Told(), [], mllp.Reader(), []
        self.handle = listener.make_handler(self.store, log=self.logs.append, alerts=self.told)

    def send(self, data: bytes):
        for item in self.reader.take(data):
            reply = self.handle.problem(item, "test") if isinstance(item, mllp.Problem) else self.handle(item, "test")
            if reply:
                self.codes.append(hl7lite.Message(reply).field("MSA", 1))
        return self

    @property
    def rows(self):
        return list(self.store.rows.values())

    def notes(self):
        return [n for r in self.rows for n in r["notes"]]


@pytest.fixture
def rig():
    r = Rig()
    yield r
    clock.use(None)


# ---------------------------------------------------------------- separators (sealed case M4)

OTHER_FIELD = O.replace("|", "#")
OTHER_INNER = O.replace("^~\\&", "\0").replace("^", "*").replace("\0", "*~\\&")
BOTH = OTHER_INNER.replace("|", "!")


@pytest.mark.parametrize("message", [OTHER_FIELD, OTHER_INNER, BOTH], ids=["field separator #", "component separator *", "both"])
def test_a_message_with_other_separators_is_read_as_the_message_says(rig, message):
    rig.send(frame(message))
    assert rig.codes == ["AA"] and rig.told.reasons == []
    (row,) = rig.rows
    assert (row["kind"], row["control_id"], row["message_type"], row["hl7_version"], row["priority"]) == ("order", "ORD0000001", "OMI^O23", "2.8", "ROUTINE" if row["priority"] == "ROUTINE" else row["priority"])
    assert row["sending_app"] == "RIS" and row["event_time_utc"] == datetime(2025, 3, 4, 8, 15, tzinfo=timezone.utc)
    assert "unusable" not in row["flags"] and "not_watched" not in row["flags"]
    assert row["raw"] == message                              # kept as it came
    assert any("separator" in n for n in row["notes"])


def test_the_same_order_reads_the_same_with_any_separators(rig):
    rig.send(frame(O))
    plain = rig.rows[0]
    for message in (OTHER_FIELD, OTHER_INNER, BOTH):
        r = Rig()
        r.send(frame(message))
        row = r.rows[0]
        assert {k: row[k] for k in ("kind", "priority", "priority_field", "event_time_utc", "sent_time_utc", "sending_facility")} == {k: plain[k] for k in ("kind", "priority", "priority_field", "event_time_utc", "sent_time_utc", "sending_facility")}


@pytest.mark.parametrize("start", ["MSHA^~\\&|RIS", "MSH", "MSH|", "MSH\r", "MSH1^~\\&1RIS"])
def test_a_first_line_with_no_separator_is_still_refused(rig, start):
    rig.send(frame(start + "\rPID|1\r"))
    assert rig.codes == ["AR"] and rig.rows == []


# ---------------------------------------------------------------- two orders, a cancelled order

def test_two_orders_in_one_message_are_both_seen_each_with_its_own_priority(rig):
    routine_first = O.replace("TQ1|1||||||20250304100000", "TQ1|1||||||20250304100000||R^Routine^HL70485")      # the sample order names no priority
    assert routine_first != O
    rig.send(frame(routine_first + SECOND))
    assert rig.codes == ["AA"]
    (row,) = rig.rows
    note = next(n for n in row["notes"] if "2 orders in one message" in n and "more than one order" in n)
    assert "order 1 is ROUTINE" in note and "order 2 is STAT" in note
    assert row["priority"] == "STAT" and row["kind"] == "order"          # watched by the stricter one
    assert "more than one order" in rig.told.counts


def test_two_orders_with_the_stat_one_first(rig):
    first_stat = O.replace("TQ1|1||||||20250304100000", "TQ1|1||||||20250304100000||S^STAT^HL70485") + SECOND.replace("||S^STAT^HL70485", "||R^Routine^HL70485")
    rig.send(frame(first_stat))
    note = next(n for n in rig.rows[0]["notes"] if "2 orders in one message" in n and "more than one order" in n)
    assert "order 1 is STAT" in note and "order 2 is ROUTINE" in note and rig.rows[0]["priority"] == "STAT"


def test_one_order_gets_no_note_about_several(rig):
    rig.send(frame(O))
    assert not any("orders in one message" in n for n in rig.notes()) and "more than one order" not in rig.told.counts


@pytest.mark.parametrize("code", ["CA", "OC", "ca"])
def test_a_cancelled_order_is_seen_as_cancelled_and_is_not_an_order_to_watch(rig, code):
    rig.send(frame(seg(O, "ORC", lambda l: fld(l, 1, code))))
    assert rig.codes == ["AA"]
    (row,) = rig.rows
    assert row["kind"] == "cancel" and any("cancel" in n and "ORC-1" in n for n in row["notes"])
    assert "cancelled order" in rig.told.counts and rig.told.reasons == []


@pytest.mark.parametrize("code", ["NW", "XO", "SC", ""])
def test_any_other_order_control_is_still_an_order(rig, code):
    rig.send(frame(seg(O, "ORC", lambda l: fld(l, 1, code))))
    assert rig.rows[0]["kind"] == "order"


# ---------------------------------------------------------------- two messages in one frame

def test_two_messages_in_one_frame_are_both_kept_and_a_person_is_told(rig):
    rig.send(frame(O + O.replace("ORD0000001", "ORD0000002")))
    assert sorted(r["control_id"] for r in rig.rows) == ["ORD0000001", "ORD0000002"]
    assert rig.codes == ["AA"] and rig.told.reasons == ["MESSAGES-IN-ONE-FRAME"]
    assert all(r["kind"] == "order" and any("one frame" in n for n in r["notes"]) for r in rig.rows)
    mail = "".join(str(v) for v in rig.told.mails[0].values())
    assert "ORD000000" not in mail and "ASHFORD" not in mail


def test_two_messages_in_one_frame_when_the_second_cant_be_stored_the_sender_gets_an_error(rig):
    rig.send(frame(O + O.replace("ORD0000001", "ORD0000002").replace("Fall from bed", "Fall\x00from bed")))
    assert rig.codes == ["AR"] and "MESSAGES-IN-ONE-FRAME" in rig.told.reasons          # never one of them in silence


# ---------------------------------------------------------------- a zero byte

def test_a_zero_byte_inside_is_the_messages_fault_and_gets_a_final_no(rig):
    rig.send(frame(O.replace("Fall from bed", "Fall\x00from bed")))
    assert rig.codes == ["AR"] and rig.rows == []
    assert "DATABASE-DOWN" not in rig.told.reasons and rig.told.reasons == ["MESSAGE-REFUSED"]
    assert any("zero byte" in l for l in rig.logs)
    rig.send(frame(O))                                         # the next message is read as usual
    assert rig.codes == ["AR", "AA"]


# ---------------------------------------------------------------- the sender's clock

@pytest.mark.parametrize("ahead", [timedelta(minutes=11), timedelta(hours=1), timedelta(hours=5), timedelta(days=1), timedelta(days=3)])
def test_a_senders_clock_that_is_ahead_is_told_and_the_deadline_counts_from_our_receipt(rig, ahead):
    stamp = (NOW + ahead).strftime("%Y%m%d%H%M%S")
    rig.send(frame(seg(seg(O, "MSH", lambda l: fld(l, 7, stamp)), "ORC", lambda l: fld(l, 9, stamp))))
    (row,) = rig.rows
    assert rig.codes == ["AA"] and rig.told.reasons == ["MESSAGE-TIME-FAR-OFF"]
    assert row["event_time_utc"] == row["received_lab_utc"] == NOW and row["flags"].get("far_off")
    assert any("our time of receipt is used for the deadline" in n for n in row["notes"])


@pytest.mark.parametrize("ahead", [timedelta(0), timedelta(minutes=2), timedelta(minutes=9), -timedelta(hours=5), -timedelta(days=30)])
def test_a_clock_that_is_a_little_ahead_or_behind_is_not_told(rig, ahead):
    stamp = (NOW + ahead).strftime("%Y%m%d%H%M%S")
    rig.send(frame(seg(seg(O, "MSH", lambda l: fld(l, 7, stamp)), "ORC", lambda l: fld(l, 9, stamp))))
    assert rig.told.reasons == [] and not rig.rows[0]["flags"].get("far_off")


def test_the_mail_about_a_clock_says_what_the_limit_is():
    side, wrong, did, todo = listener.ALERTS["MESSAGE-TIME-FAR-OFF"]
    assert "10 minutes ahead" in wrong and "a year back" in wrong and "time of receipt" in did


# ---------------------------------------------------------------- a time that can't be read

@pytest.mark.parametrize("field, value", [(7, "2025-03-04T08:16:00"), (7, "2025030408"), (7, "03/04/2025 08:16"), (7, "20251345081600")])
def test_a_sent_time_that_cant_be_read_is_kept_with_a_note(rig, field, value):
    rig.send(frame(seg(O, "MSH", lambda l: fld(l, field, value))))
    (row,) = rig.rows
    assert rig.codes == ["AA"] and row["kind"] == "order" and row["sent_time_utc"] is None
    assert any("MSH-7" in n and "can't be read" in n for n in row["notes"])
    assert value not in "".join(row["notes"])                  # the note names the field, not what stood in it
    assert "a time that can't be read" in rig.told.counts


def test_an_order_time_that_cant_be_read_is_kept_with_a_note(rig):
    rig.send(frame(seg(O, "ORC", lambda l: fld(l, 9, "2025-03-04 08:15"))))
    assert any("ORC-9" in n and "can't be read" in n for n in rig.rows[0]["notes"])


def test_a_time_that_is_left_out_gets_no_note_about_reading(rig):
    rig.send(frame(seg(O, "MSH", lambda l: fld(l, 7, ""))))
    assert not any("can't be read" in n for n in rig.notes())


# ---------------------------------------------------------------- bytes with no start mark

STRAY = [O.encode() + mllp.EB + mllp.CR, b"GET / HTTP/1.1\r\nHost: 127.0.0.1\r\n\r\n", b"\x16\x03\x01\x02\x00\x01\x00\x01\xfc\x03\x03" + b"q" * 300]


@pytest.mark.parametrize("data", STRAY, ids=["a message with no start mark", "a web browser", "a TLS greeting"])
def test_bytes_with_no_start_mark_are_counted(rig, data):
    rig.send(data)
    assert rig.rows == [] and rig.codes == [] and rig.told.counts == ["no start mark"] and rig.told.reasons == []
    assert not rig.reader.pending


def test_after_three_in_one_hour_one_mail_and_no_more_in_that_hour(rig):
    for n in range(7):
        rig.send(STRAY[n % 3])
        rig.sim.advance(60)
    assert rig.told.counts == ["no start mark"] * 7 and rig.told.reasons == ["BYTES-WITH-NO-START-MARK"]
    mail = rig.told.mails[0]
    assert "start" in mail["wrong"] and mail["side"].startswith("not known yet")
    rig.sim.advance(3600)
    for n in range(3):
        rig.send(STRAY[0])
    assert rig.told.reasons == ["BYTES-WITH-NO-START-MARK"] * 2          # a new hour, a new mail


def test_two_in_one_hour_are_only_counted(rig):
    rig.send(STRAY[0])
    rig.sim.advance(3000)
    rig.send(STRAY[1])
    rig.sim.advance(3000)
    rig.send(STRAY[2])                                         # the first one is more than an hour back
    assert rig.told.reasons == [] and len(rig.told.counts) == 3


def test_stray_bytes_before_a_good_message_do_not_cost_the_message(rig):
    rig.send(b"hello\r\n" + frame(O))
    assert rig.codes == ["AA"] and len(rig.rows) == 1 and rig.told.counts == ["no start mark", "stored"]


def test_two_orders_and_one_names_no_priority_it_counts_by_the_clients_setting(rig):
    rig.send(frame(O + SECOND.replace("||S^STAT^HL70485", "||R^Routine^HL70485")))
    notes = rig.rows[0]["notes"]
    assert any("order 1 is STAT, order 2 is ROUTINE" in n for n in notes) and any("an order with no priority is counted as STAT" in n for n in notes)
