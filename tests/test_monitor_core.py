"""Simulated-clock tests for the monitor's core pieces. They need no lab and run in CI."""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
import sys  # noqa: E402

sys.path.insert(0, str(ROOT))

from monitor import clock, hl7lite, listener, mllp  # noqa: E402

UTC = timezone.utc
T0 = datetime(2026, 1, 5, 8, 0, tzinfo=UTC)
ORDER = (ROOT / "data" / "samples" / "omi_o23_v2.8.hl7").read_text(encoding="utf-8")
REPORT = (ROOT / "data" / "samples" / "oru_r01_v2.8.hl7").read_text(encoding="utf-8")


def test_sim_clock_moves_only_when_told_and_never_back():
    c = clock.SimClock(T0)
    assert c.now() == c.now() == T0
    assert c.advance(minutes=30) == T0 + timedelta(minutes=30)
    c.sleep(60)
    assert c.now() == T0 + timedelta(minutes=31)
    with pytest.raises(ValueError):
        c.set(T0)
    with pytest.raises(ValueError):
        clock.SimClock(datetime(2026, 1, 5, 8, 0))  # no offset


def test_lab_clock_scales_real_time(tmp_path):
    start = datetime(2026, 12, 11, 12, 0, tzinfo=UTC)
    c = clock.LabClock(T0, 60, start)
    assert c.at(start) == T0
    assert c.at(start + timedelta(seconds=10)) == T0 + timedelta(minutes=10)
    c2 = clock.LabClock(T0, 8640, start)
    assert c2.at(start + timedelta(seconds=10)) == T0 + timedelta(days=1)
    with pytest.raises(ValueError):
        clock.LabClock(T0, 0, start)
    # A run rewrites the clock file; a running service follows it.
    f = tmp_path / "clock.json"
    f.write_text(json.dumps({"epoch": T0.isoformat(), "speed": 60, "start_real": start.isoformat()}))
    live = clock.LabClock.from_file(f)
    assert live.at(start + timedelta(seconds=1)) == T0 + timedelta(minutes=1)
    f.write_text(json.dumps({"epoch": (T0 + timedelta(days=1)).isoformat(), "speed": 120, "start_real": start.isoformat()}))
    import os
    os.utime(f, ns=(f.stat().st_atime_ns, f.stat().st_mtime_ns + 5_000_000_000))
    assert live.at(start + timedelta(seconds=1)) == T0 + timedelta(days=1, minutes=2)


def test_only_the_clock_module_asks_the_system_for_the_time():
    """T2. A source scan is right here: the rule is about the text of the code."""
    offenders = []
    for folder in ("monitor", "lab"):
        for p in (ROOT / folder).rglob("*.py"):
            text = p.read_text(encoding="utf-8")
            if p.name != "clock.py" and any(s in text for s in ("datetime.now(", "datetime.utcnow(", "time.time(", "date.today(")):
                offenders.append(str(p.relative_to(ROOT)))
    assert offenders == []
    assert "datetime.now(" in (ROOT / "monitor" / "clock.py").read_text(encoding="utf-8")  # the scan can see the call it looks for


def test_times_keep_the_source_offset():
    s = hl7lite.parse_ts("20260105101500-0500")
    assert s.utc == datetime(2026, 1, 5, 15, 15, tzinfo=UTC) and s.offset == "-0500" and not s.assumed
    a = hl7lite.parse_ts("20260105101500", default_offset="+0100")
    assert a.utc == datetime(2026, 1, 5, 9, 15, tzinfo=UTC) and a.offset == "+0100" and a.assumed
    assert hl7lite.parse_ts("202601051015").utc == datetime(2026, 1, 5, 10, 15, tzinfo=UTC)
    assert hl7lite.parse_ts("") is None and hl7lite.parse_ts("not a time") is None and hl7lite.parse_ts("20261341000000") is None


def test_message_kinds_and_event_times():
    o, r = hl7lite.Message(ORDER), hl7lite.Message(REPORT)
    assert (o.kind, o.control_id, o.message_type) == ("order", "ORD0000001", "OMI^O23")
    assert (r.kind, r.control_id) == ("result", "RPT0000001")
    assert hl7lite.event_field(o) == "20250304081500"       # ORC-9, when the order was placed
    assert hl7lite.event_field(r) == "20250304144000"       # OBR-22, when the report became final
    with pytest.raises(ValueError):
        hl7lite.Message("PID|1")


class FakeStore:
    def __init__(self, fail: bool = False):
        self.rows, self.duplicates, self.fail = {}, [], fail

    def save(self, row: dict) -> bool:
        if self.fail:
            raise OSError("the database is down")
        if row["control_id"] in self.rows:
            self.duplicates.append(row["control_id"])
            return False
        self.rows[row["control_id"]] = row
        return True


def test_listener_stores_three_times_and_replies_aa():
    c = clock.SimClock(datetime(2025, 3, 4, 8, 16, 5, tzinfo=UTC))
    clock.use(c)
    try:
        store = FakeStore()
        handle = listener.make_handler(store, log=lambda m: None)
        reply = hl7lite.Message(handle(ORDER, "test"))
        assert (reply.kind, reply.field("MSA", 1), reply.field("MSA", 2)) == ("ack", "AA", "ORD0000001")
        row = store.rows["ORD0000001"]
        assert row["event_time_utc"] == datetime(2025, 3, 4, 8, 15, tzinfo=UTC)     # happened
        assert row["sent_time_utc"] == datetime(2025, 3, 4, 8, 16, tzinfo=UTC)      # sent
        assert row["received_lab_utc"] == datetime(2025, 3, 4, 8, 16, 5, tzinfo=UTC)  # received
        assert row["offset_assumed"] is True and row["source_offset"] == "+0000"
        assert row["raw"] == ORDER
    finally:
        clock.use(None)


def test_listener_ignores_a_duplicate_and_still_replies_aa():
    clock.use(clock.SimClock(T0))
    try:
        store = FakeStore()
        handle = listener.make_handler(store, log=lambda m: None)
        first, second = handle(REPORT, "test"), handle(REPORT, "test")
        assert hl7lite.Message(first).field("MSA", 1) == hl7lite.Message(second).field("MSA", 1) == "AA"
        assert list(store.rows) == ["RPT0000001"] and store.duplicates == ["RPT0000001"]
    finally:
        clock.use(None)


def test_listener_does_not_acknowledge_what_it_could_not_store():
    clock.use(clock.SimClock(T0))
    try:
        handle = listener.make_handler(FakeStore(fail=True), log=lambda m: None)
        assert hl7lite.Message(handle(ORDER, "test")).field("MSA", 1) == "AE"
        assert "MSA|AR" in handle("this is not HL7", "test")
        no_id = ORDER.replace("|ORD0000001|", "||")
        assert hl7lite.Message(listener.make_handler(FakeStore(), log=lambda m: None)(no_id, "test")).field("MSA", 1) == "AR"
    finally:
        clock.use(None)


def test_forwarded_reply_is_stored_as_an_outcome():
    clock.use(clock.SimClock(T0))
    try:
        store = FakeStore()
        handle = listener.make_handler(store, log=lambda m: None)
        for code in ("AA", "AE", "AR"):
            ack = hl7lite.ack(hl7lite.Message(REPORT), code, control_id=f"I-{code}", when=T0, app="FACINBOX", facility="LAB")
            handle(ack, "test")
            row = store.rows[f"I-{code}"]
            assert (row["kind"], row["ack_code"], row["ack_of"]) == ("ack", code, "RPT0000001")
            assert row["offset_assumed"] is False and row["sent_time_utc"] == T0
    finally:
        clock.use(None)


def test_mllp_reader_handles_split_and_joined_frames():
    r = mllp.Reader()
    a, b = mllp.frame("MSH|one"), mllp.frame("MSH|two")
    assert r.feed(a[:5]) == []
    assert r.feed(a[5:] + b[:3]) == ["MSH|one"]
    assert r.feed(b[3:]) == ["MSH|two"]
    assert r.feed(b"noise" + a + b) == ["MSH|one", "MSH|two"]


def test_mllp_round_trip_over_a_socket():
    server = mllp.serve(0, lambda m, peer: "MSH|reply to " + m.split("|")[1], host="127.0.0.1", log=lambda m: None)
    try:
        assert mllp.send("127.0.0.1", server.server_address[1], "MSH|hello") == "MSH|reply to hello"
    finally:
        server.shutdown()
        server.server_close()
