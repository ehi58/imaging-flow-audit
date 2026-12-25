"""Part 3: bad messages. The plan is MESSAGE_CASES in tests/bad_data/cases.py, written before the code.

The inputs are the ones of the trial of 25 December 2026, made from the repo's own made-up order.
No network and no database for the cases; the byte layer is also tried over a real socket on this PC.
"""
from __future__ import annotations

import re
import socket
import sys
import threading
import time as real_time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))

from bad_data import cases as c  # noqa: E402
from lab.services.mailbox import Mailbox  # noqa: E402
from monitor import clock, hl7lite, listener, mllp  # noqa: E402
from monitor.alerts import core, mail  # noqa: E402

# The repo's made-up order as it goes over the link: HL7's own line end (a carriage return) after every line.
# Python's read_text turns those into "\n", and the cases cut the message by its lines, so the bytes are read.
O = (ROOT / "data" / "samples" / "omi_o23_v2.8.hl7").read_bytes().decode("utf-8")
assert O.count("\r") == 8 and O.startswith("MSH|") and "\n" not in O
B = O.replace("MRN1000001", "MRN2000002").replace("ASHFORD^AVERY", "OTHER^PERSON").replace("PLC0000001", "PLC0000002")
T0 = datetime(2025, 3, 4, 8, 16, 5, tzinfo=timezone.utc)
MB = 1024 * 1024
# Everything in the test messages that names a patient, an exam, an order or a message. None of it may be in a mail.
FORBIDDEN = sorted(set(re.findall(r"MRN\d+|PLC\d+|FIL\d+|ACC\d+|ORD\d+|ASHFORD|AVERY|OTHER\^PERSON|PERSON|BARLOW|19420305|1234567893|73562", O + B)) | {"JOS", "ORD0000002"})
SIDE = {c.CLIENT: "the client's system.", c.UNKNOWN: "not known yet.", c.OURS: "our side."}


class FakeStore:
    """A store with the real store's rules for a number that comes twice."""
    def __init__(self, fail: bool = False):
        self.rows, self.duplicates, self.fail = {}, [], fail

    def save(self, row: dict):
        if self.fail:
            raise OSError("the database is down")
        kept = True
        if row["control_id"] in self.rows:
            if listener.same_message(self.rows[row["control_id"]]["raw"], row["raw"]):
                self.duplicates.append(row["control_id"])
                return False
            row, kept = listener.second_with_same_number(row), "other"
            if row["control_id"] in self.rows:
                self.duplicates.append(row["control_id"])
                return False
        self.rows[row["control_id"]] = row
        return kept


def wire(case_id: str) -> bytes:
    """The bytes the client's system sends for a case."""
    f = lambda *messages: b"".join(mllp.frame(m) for m in messages)  # noqa: E731
    return {
        "M00": lambda: f(O),
        "M01a": lambda: f(O, B),
        "M01b": lambda: f(O, O.replace("|20250304081600|", "|20250304081733|", 1)),
        "M02a": lambda: mllp.SB + O.encode() + f(B.replace("ORD0000001", "ORD0000002")),
        "M02b": lambda: mllp.SB + b"x" * (26 * MB),
        "M02c": lambda: mllp.SB + O.encode()[:200],
        "M03a": lambda: f(O.split("\r")[0]),
        "M03b": lambda: f(O[:len(O) // 2]),
        "M03c": lambda: f("\r".join(x for x in O.split("\r") if not x.startswith("ORC"))),
        "M03d": lambda: f("\r".join(x for x in O.split("\r") if not x.startswith("PID"))),
        "M03e": lambda: f(re.sub(r"(\d{4})(\d\d)(\d\d)(\d\d)(\d\d)(\d\d)?", r"\1-\2-\3 \4:\5", O)),
        "M03f": lambda: f(re.sub(r"\d{12,14}([+-]\d{4})?", "", O)),
        "M04a": lambda: f(O.replace("2025", "2099")),
        "M04b": lambda: f(O.replace("2025", "1900")),
        "M05a": lambda: f("hello"),
        "M05b": lambda: f(""),
        "M05c": lambda: f(O.replace("|ORD0000001|", "||")),
        "M05d": lambda: f(O.replace("|", "#")),
        "M06a": lambda: f(re.sub(r"\|(OMI|ORM)\^O\d\d(\^\w+)?\|", "|ADT^A01^ADT_A01|", O)),
        "M06b": lambda: f(re.sub(r"\|2\.\d(\.\d)?(?=\r|$)", "|9.9", O, count=1)),
        "M06c": lambda: f(re.sub(r"\|P\|2\.\d(\.\d)?", "|P|", O, count=1)),
        "M07": lambda: mllp.SB + O.replace("ASHFORD", "JOS\u00c9").encode("cp1252") + mllp.EB + mllp.CR,
        "M08": lambda: f(O + "NTE|1||" + "x" * (6 * MB) + "\r"),
        "M09": lambda: f(O),
    }[case_id]()


class Rig:
    """The listener's handler with a fake store, the spool, the alert service and the stand-in mailbox."""
    def __init__(self, tmp: Path, store=None):
        self.sim = clock.SimClock(T0)
        clock.use(self.sim)
        self.box = Mailbox(tmp / "mailbox")
        self.store = store or FakeStore()
        self.logs: list[str] = []
        self.spool = core.Spool(tmp / "outbox", self.sim)
        self.alerter = core.Alerter(tmp / "outbox", mail.sender_for(port=self.box.port), self.sim)
        self.handle = listener.make_handler(self.store, log=self.logs.append, alerts=self.spool)
        self.reader = mllp.Reader()

    def send(self, data: bytes, idle: bool = False) -> list[str]:
        """What the server loop does with the bytes. Returns the reply codes."""
        codes = []
        for start in range(0, len(data), 65536):
            for item in self.reader.take(data[start:start + 65536]):
                reply = self.handle.problem(item, "test") if isinstance(item, mllp.Problem) else self.handle(item, "test")
                if reply:
                    codes.append(hl7lite.Message(reply).field("MSA", 1))
        if idle:                                  # nothing more came for 30 seconds
            found = self.reader.drop()
            if found:
                self.handle.problem(found, "test")
        return codes

    def settle(self, seconds: float = listener.MESSAGE_HOLD_S + 1) -> list[dict]:
        """Let the hold time pass with the alert service running, and give the mails."""
        self.spool.flush()
        end = self.sim.real_now() + timedelta(seconds=seconds)
        while self.sim.real_now() < end:
            self.alerter.tick()
            self.sim.advance(10)
        self.alerter.tick()
        return self.box.mails()

    def close(self):
        self.box.stop()
        clock.use(None)


@pytest.fixture
def rig(tmp_path):
    r = Rig(tmp_path)
    yield r
    r.close()


def test_the_plan_lists_every_message_case_this_file_can_send():
    assert [k.id for k in c.MESSAGE_CASES] == ["M00", "M01a", "M01b", "M02a", "M02b", "M02c", "M03a", "M03b", "M03c", "M03d", "M03e", "M03f", "M04a", "M04b",
                                               "M05a", "M05b", "M05c", "M05d", "M06a", "M06b", "M06c", "M07", "M08", "M09"]
    for k in c.MESSAGE_CASES:
        assert wire(k.id)


@pytest.mark.parametrize("case", c.MESSAGE_CASES, ids=[k.id for k in c.MESSAGE_CASES])
def test_a_message_case_gets_its_answer_its_mark_its_count_and_its_mail(case, tmp_path):
    rig = Rig(tmp_path, FakeStore(fail=case.id == "M09"))
    try:
        codes = rig.send(wire(case.id), idle=case.id == "M02c")
        assert codes == case.replies                                           # 1. the right answer to the sender
        assert len(rig.store.rows) == case.kept
        assert len(rig.reader._buf) < 100, "bytes of a message that never ended are still held"
        notes = [n for row in rig.store.rows.values() for n in row["notes"]]
        if case.marked:                                                        # 2. the mark on the kept row
            assert any(case.marked in n for n in notes), notes
        elif case.id != "M00":
            assert not any(listener.CANT in n or "same number" in n or "far from now" in n for n in notes), notes
        mails = rig.settle()
        counts = rig.alerter.state["counts"]
        if case.counted:                                                       # 3. the count for the daily mail
            assert counts.get(f"messages: {case.counted}") == 1, counts
        if not case.mail:
            assert mails == [] and rig.alerter.open_alerts() == []
            return
        (m,) = mails                                                           # 4. the mail arrived, and it is one mail
        lines = dict((l[:15].strip(), l[15:]) for l in m["body"].splitlines() if l[:15].strip().endswith(":"))
        assert list(lines)[:5] == ["What came in:", "What is wrong:", "Whose side:", "What we did:", "What to do:"]
        assert lines["Whose side:"].startswith(SIDE[case.side]), lines["Whose side:"]      # the right side
        assert f"Reason {case.reason}." in m["body"]                                       # the right reason
        assert m["subject"].startswith("Our side failed" if case.side == c.OURS else "Messages need a look: client CL-TEST")
        text = m["subject"] + "\n" + m["body"]                                 # 5. nothing in the mail that rule P2 forbids
        assert [w for w in FORBIDDEN if w in text] == []
        entry = (tmp_path / "outbox" / f"alert-{rig.alerter.open_alerts()[0]['id']}.json").read_text(encoding="utf-8")
        assert [w for w in FORBIDDEN if w in entry] == []
    finally:
        rig.close()


def test_M01_both_people_are_kept_and_the_same_second_message_again_is_a_duplicate(rig):
    assert rig.send(wire("M01a")) == ["AA", "AA"]
    first, second = rig.store.rows.values()
    assert "MRN1000001" in first["raw"] and "MRN2000002" in second["raw"]
    assert first["control_id"] == "ORD0000001" and second["control_id"].startswith("ORD0000001#other-")
    assert first["notes"] == [n for n in first["notes"] if "same number" not in n]
    assert rig.send(mllp.frame(B)) == ["AA"] and len(rig.store.rows) == 2          # the second one again: a duplicate
    assert rig.send(mllp.frame(O)) == ["AA"] and len(rig.store.rows) == 2          # the first one again: a duplicate
    rig.settle()
    assert rig.alerter.state["counts"] == {"messages: stored": 2, "messages: duplicate": 2}
    details = (rig.spool.outbox / "details.log").read_text(encoding="utf-8")
    assert "SAME-NUMBER-OTHER-CONTENT: ORD0000001" in details                     # the number stays on the PC


def test_M02a_the_message_after_one_with_no_end_mark_is_read_right(rig):
    assert rig.send(wire("M02a")) == ["AA"]
    (row,) = rig.store.rows.values()
    assert row["control_id"] == "ORD0000002" and row["raw"] == B.replace("ORD0000001", "ORD0000002") and "MRN1000001" not in row["raw"]


def test_M02_the_reader_never_holds_more_than_its_limit(rig):
    assert mllp.MAX_BYTES == 5 * MB and mllp.IDLE_S == 30
    reader, most, found = mllp.Reader(), 0, []
    reader.take(mllp.SB)
    for _ in range(400):                          # 26 MB with a start mark and no end
        found += reader.take(b"x" * 65536)
        most = max(most, len(reader._buf))
    assert most <= 5 * MB + 65536 and len(reader._buf) <= 1
    assert found == [mllp.Problem("too large", 5 * MB + 65536 - 1 + 1)] or [p.kind for p in found] == ["too large"]     # told once, not 400 times
    assert reader.take(b"tail" + mllp.EB + mllp.CR) == [mllp.Problem("too large, ended", 0)]
    assert reader.take(mllp.frame(O)) == [O]      # and the next message is read as usual


def test_M04_a_far_off_time_is_kept_and_our_time_of_receipt_is_used(rig):
    rig.send(wire("M04a"))
    (row,) = rig.store.rows.values()
    assert row["event_time_utc"] == T0 == row["received_lab_utc"] and row["sent_time_utc"].year == 2099
    assert "2099" in row["raw"]                   # the message is kept as it came
    # a time that is old, but not far off, is left alone: ten months
    r2 = Rig(rig.spool.outbox.parent / "two")
    try:
        r2.sim.set(T0 + timedelta(days=300))
        r2.send(mllp.frame(O))
        (row,) = r2.store.rows.values()
        assert row["event_time_utc"] == datetime(2025, 3, 4, 8, 15, tzinfo=timezone.utc) and not any("far from now" in n for n in row["notes"])
    finally:
        r2.close()
        clock.use(rig.sim)


def test_M05c_a_message_with_no_number_is_logged(rig):
    assert rig.send(wire("M05c")) == ["AR"]
    assert any("no message control ID" in l for l in rig.logs)


def test_M06_a_message_that_is_not_watched_gets_no_deadline_and_the_daily_mail_shows_the_count(rig):
    for id_ in ("M06a", "M06b", "M06c"):
        rig.store.rows.clear()
        rig.send(wire(id_))
        (row,) = rig.store.rows.values()
        assert row["kind"] == "other" and row["priority"] is None and any(n.startswith("not watched: ") for n in row["notes"]), row["notes"]
    rig.send(mllp.frame(O.replace("ORD0000001", "ORD0000009")))
    assert rig.store.rows["ORD0000009"]["kind"] == "order" and rig.store.rows["ORD0000009"]["priority"] == "STAT"     # the control: a planned version is watched
    rig.spool.flush()
    end = datetime(2025, 3, 4, 12, 0, 5, tzinfo=timezone.utc)          # past 7:00 AM in New York; the messages came at 3:16 AM
    while rig.sim.real_now() < end:
        rig.alerter.tick()
        rig.sim.advance(30)
    rig.alerter.tick()
    mails = rig.box.mails()
    assert len(mails) == 1, [(m["subject"], m["body"]) for m in mails]
    day = mails[0]
    assert day["subject"] == "The day up to 07:00 on March 4" and "messages: not watched: 3" in day["body"] and "messages: stored: 4" in day["body"]
    assert [w for w in FORBIDDEN if w in day["body"]] == []


def test_a_thousand_bad_messages_are_one_mail(rig):
    for _ in range(1000):
        assert rig.send(wire("M05a")) == ["AR"]
    assert len(list((rig.spool.outbox / "incoming").glob("*.json"))) == 1     # and one small file, not a thousand
    mails = rig.settle()
    assert len(mails) == 1 and "How often:     1,000 times" in mails[0]["body"]
    assert rig.alerter.state["counts"] == {"messages: refused": 1000}


def test_M09_the_database_comes_back_and_one_mail_says_so(tmp_path):
    rig = Rig(tmp_path, FakeStore(fail=True))
    try:
        for _ in range(20):                       # the client's system sends it again and again
            assert rig.send(wire("M09")) == ["AE"]
        assert rig.store.rows == {}
        (m,) = rig.settle()
        assert "Reason DATABASE-DOWN." in m["body"] and "How often:     20 times" in m["body"] and "Nothing is lost." in m["body"]
        rig.store.fail = False
        assert rig.send(wire("M09")) == ["AA"] and len(rig.store.rows) == 1
        mails = rig.settle()
        assert len(mails) == 2 and mails[1]["subject"].startswith("Solved") and "DATABASE-DOWN" in mails[1]["body"]
        rig.send(mllp.frame(O.replace("ORD0000001", "ORD0000003")))
        assert len(rig.settle()) == 2             # said once
    finally:
        rig.close()


def test_the_answer_never_waits_for_the_mail_server_or_for_a_broken_outbox(tmp_path):
    """The monitor gets a copy of each message. Its answer must never slow down the client's own traffic."""
    sim = clock.SimClock(T0)
    clock.use(sim)
    hung = Mailbox(tmp_path / "hung", hang=True)     # a mail server that takes the link and never answers
    try:
        spool = core.Spool(tmp_path / "outbox", sim)
        handle = listener.make_handler(FakeStore(), log=lambda m: None, alerts=spool)
        start = real_time.perf_counter()
        for n in range(300):
            assert hl7lite.Message(handle("hello", "test")).field("MSA", 1) == "AR"
            assert hl7lite.Message(handle(O.replace("ORD0000001", f"ORD{n:07d}").replace("2025", "2099"), "test")).field("MSA", 1) == "AA"
        took = real_time.perf_counter() - start
        assert took < 3.0, f"600 answers took {took:.1f} s"

        class Broken:                                # an outbox that can't be written, such as a full disk
            def __getattr__(self, name):
                def fail(*a, **k):
                    raise OSError(28, "No space left on device")
                return fail

        logs = []
        handle = listener.make_handler(FakeStore(), log=logs.append, alerts=Broken())
        assert hl7lite.Message(handle("hello", "test")).field("MSA", 1) == "AR"
        assert hl7lite.Message(handle(O, "test")).field("MSA", 1) == "AA"
        assert any("could not write an alert" in l for l in logs)
    finally:
        hung.stop()
        clock.use(None)


# ---------------------------------------------------------------- over a real socket on this PC

def serve(tmp_path, **kw):
    sim = clock.SimClock(T0)
    clock.use(sim)
    store, problems = FakeStore(), []
    handle = listener.make_handler(store, log=lambda m: None, alerts=core.Spool(tmp_path / "outbox", sim))

    def problem(found, peer, sender=None):
        problems.append(found)
        return handle.problem(found, peer)

    server = mllp.serve(0, handle, host="127.0.0.1", log=lambda m: None, problem=problem, **kw)
    return server, store, problems


def read_reply(sock) -> str:
    reader = mllp.Reader()
    while True:
        data = sock.recv(65536)
        if not data:
            return ""
        got = reader.feed(data)
        if got:
            return hl7lite.Message(got[0]).field("MSA", 1)


def test_M02c_a_message_that_stops_is_cut_off_after_the_idle_time_and_the_link_is_freed(tmp_path):
    server, store, problems = serve(tmp_path, idle_s=0.4)
    try:
        with socket.create_connection(("127.0.0.1", server.server_address[1]), timeout=5) as s:
            s.sendall(mllp.frame(O))
            assert read_reply(s) == "AA"                     # an idle link with no message started stays open
            real_time.sleep(0.8)
            s.sendall(mllp.frame(O.replace("ORD0000001", "ORD0000002")))
            assert read_reply(s) == "AA"
            s.sendall(mllp.SB + O.encode()[:200])            # a start mark, a part of a message, then nothing
            assert s.recv(10) == b""                         # the server closed the link
        assert problems == [mllp.Problem("cut off", 200)] and sorted(store.rows) == ["ORD0000001", "ORD0000002"]
        with socket.create_connection(("127.0.0.1", server.server_address[1]), timeout=5) as s:
            s.sendall(mllp.frame(O.replace("ORD0000001", "ORD0000003")))
            assert read_reply(s) == "AA"                     # a new link works
    finally:
        server.shutdown()
        server.server_close()
        clock.use(None)


def test_M08_and_M02a_over_a_socket_a_large_message_is_refused_and_the_link_goes_on(tmp_path):
    server, store, problems = serve(tmp_path, max_bytes=200_000)
    try:
        with socket.create_connection(("127.0.0.1", server.server_address[1]), timeout=10) as s:
            sender = threading.Thread(target=lambda: s.sendall(mllp.frame(O + "NTE|1||" + "x" * 2_000_000 + "\r")))
            sender.start()
            assert read_reply(s) == "AR"
            sender.join()
            s.sendall(mllp.SB + O.encode() + mllp.frame(B.replace("ORD0000001", "ORD0000002")))
            assert read_reply(s) == "AA"
        assert [p.kind for p in problems] == ["too large", "too large, ended", "cut off"] and list(store.rows) == ["ORD0000002"]
    finally:
        server.shutdown()
        server.server_close()
        clock.use(None)
