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
    a = hl7lite.parse_ts("20260105101500", "+0100")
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


# ---- priority, HL7 versions, offsets, clients and engine stats (Paste 1b)

from dataclasses import replace  # noqa: E402

from lab.driver import day as lab_day  # noqa: E402
from monitor import clients  # noqa: E402

LOCAL = timezone(timedelta(hours=-5))
DAY0 = datetime(2026, 1, 5, 8, 0, tzinfo=LOCAL)
PRIORITY_FIELD = {"2.3": "ORC-7.6", "2.5.1": "ORC-7.6", "2.8": "TQ1-9"}


def _day(**feed):
    return lab_day.build(1, DAY0, exams=10, residents=10, feed=replace(lab_day.DEFAULT_FEED, **feed))


def _rows(d, client=listener.TEST_CLIENT):
    out = {}
    for ev in d.events:
        m = hl7lite.Message(ev.message)
        out[m.control_id] = listener.record(m, received_lab=T0, received_real=T0, client=client)
    return out


@pytest.mark.parametrize("version", lab_day.VERSIONS)
def test_priority_is_read_from_the_field_its_hl7_version_uses(version):
    d = _day(version=version)
    rows = _rows(d)
    orders = {cid: r for cid, r in rows.items() if r["kind"] == "order"}
    assert len(orders) == 10 and len(rows) == 20
    assert {r["hl7_version"] for r in rows.values()} == {version}
    assert {cid: (r["priority"], r["priority_field"]) for cid, r in orders.items()} == {d.order_ids[a]: (p, PRIORITY_FIELD[version]) for a, p in d.priorities.items()}
    assert sorted(d.priorities.values()).count("STAT") == 2          # 20% of 10, the lab's example share
    assert all(r["notes"] == [] for r in rows.values())
    assert all(r["priority"] is None for r in rows.values() if r["kind"] == "result")   # a result has no priority; its content is never read


def test_the_same_times_come_out_of_all_three_hl7_versions():
    per = {}
    for version in lab_day.VERSIONS:
        rows = _rows(_day(version=version))
        per[version] = {cid: (r["kind"], r["event_time_utc"], r["sent_time_utc"]) for cid, r in rows.items()}
        assert all(e and s for _, e, s in per[version].values())
    assert per["2.3"] == per["2.5.1"] == per["2.8"]


def test_an_order_with_no_priority_counts_as_stat_and_gets_a_note():
    rows = _rows(_day(with_priority=False))
    orders = [r for r in rows.values() if r["kind"] == "order"]
    assert len(orders) == 10
    for r in orders:
        assert (r["priority"], r["priority_field"]) == ("STAT", "missing")
        assert r["notes"] == ["priority missing", "counted as STAT (client setting missing_priority=stat)"]
    # The client setting can choose routine instead. The note stays.
    relaxed = clients.Client("CL-X", "x", "UTC", "routine")
    r = next(r for r in _rows(_day(with_priority=False), relaxed).values() if r["kind"] == "order")
    assert r["priority"] == "ROUTINE" and r["notes"][0] == "priority missing"


def test_a_priority_code_that_is_not_stat_or_routine_is_not_guessed():
    d = _day()
    order = next(ev.message for ev in d.events if ev.channel == "orders")
    odd = lab_day.set_field(order, "TQ1", 9, "A^ASAP^HL70485")
    r = listener.record(hl7lite.Message(odd), received_lab=T0, received_real=T0)
    assert (r["priority"], r["priority_field"]) == ("STAT", "missing")
    assert r["notes"][0] == "priority code A in TQ1-9 is not stat or routine"


def test_times_with_and_without_an_offset():
    with_offset, without = _day(), _day(utc_offset=None)
    a, b = _rows(with_offset), _rows(without, clients.Client("CL-X", "x", "America/New_York"))
    assert set(a) == set(b)
    for cid in a:
        assert a[cid]["offset_assumed"] is False and a[cid]["source_offset"] == "-0500" and a[cid]["assumed_time_zone"] is None
        assert b[cid]["offset_assumed"] is True and b[cid]["source_offset"] == "-0500" and b[cid]["assumed_time_zone"] == "America/New_York"
        assert (a[cid]["event_time_utc"], a[cid]["sent_time_utc"]) == (b[cid]["event_time_utc"], b[cid]["sent_time_utc"])
    # The wrong configured zone moves the times: the setting is really used.
    wrong = _rows(without, clients.Client("CL-X", "x", "America/Chicago"))
    assert all(wrong[cid]["sent_time_utc"] - b[cid]["sent_time_utc"] == timedelta(hours=1) for cid in b)


def test_a_time_with_no_offset_follows_the_zone_through_daylight_saving():
    """A fixed offset is right for half the year. The zone's own rules are right all year."""
    ny = "America/New_York"
    winter, summer = hl7lite.parse_ts("20260105101500", ny), hl7lite.parse_ts("20260705101500", ny)
    assert (winter.utc, winter.offset) == (datetime(2026, 1, 5, 15, 15, tzinfo=UTC), "-0500")
    assert (summer.utc, summer.offset) == (datetime(2026, 7, 5, 14, 15, tzinfo=UTC), "-0400")
    assert winter.assumed and summer.assumed and winter.zone == summer.zone == ny and not winter.doubt and not summer.doubt
    # Control: the fixed offset the lab used before gets the July time wrong by one hour.
    assert hl7lite.parse_ts("20260705101500", "-0500").utc - summer.utc == timedelta(hours=1)
    # A time that states its offset is never touched by the setting.
    stated = hl7lite.parse_ts("20260705101500-0700", ny)
    assert (stated.utc, stated.offset, stated.assumed, stated.zone) == (datetime(2026, 7, 5, 17, 15, tzinfo=UTC), "-0700", False, "")
    # The night the clocks go back (1 Nov 2026): 01:30 happens twice. The earlier one is used, and the doubt is kept.
    twice = hl7lite.parse_ts("20261101013000", ny)
    assert (twice.utc, twice.offset, twice.doubt) == (datetime(2026, 11, 1, 5, 30, tzinfo=UTC), "-0400", "twice")
    # The night they go forward (8 Mar 2026): 02:30 never happens.
    never = hl7lite.parse_ts("20260308023000", ny)
    assert (never.utc, never.offset, never.doubt) == (datetime(2026, 3, 8, 7, 30, tzinfo=UTC), "-0500", "never")
    # Either side of the change is ordinary.
    assert hl7lite.parse_ts("20260308015959", ny).doubt == "" and hl7lite.parse_ts("20260308030000", ny).offset == "-0400"


def test_the_listener_reads_an_offsetless_time_in_the_facilitys_zone_and_notes_a_clock_change():
    order = next(ev.message for ev in _day(utc_offset=None).events if ev.channel == "orders")
    facility = hl7lite.Message(order).field("PV1", 3).split("^")[0]
    assert facility   # the control for the facility lookup below: the order names its facility
    july = lab_day.set_field(lab_day.set_field(order, "MSH", 7, "20260705101500"), "ORC", 9, "20260705101400")
    ny = clients.Client("CL-X", "x", "America/New_York")
    r = listener.record(hl7lite.Message(july), received_lab=T0, received_real=T0, client=ny)
    assert (r["sent_time_utc"], r["source_offset"], r["offset_assumed"], r["assumed_time_zone"]) == (datetime(2026, 7, 5, 14, 15, tzinfo=UTC), "-0400", True, "America/New_York")
    assert r["event_time_utc"] == datetime(2026, 7, 5, 14, 14, tzinfo=UTC) and r["notes"] == []
    # A facility with its own zone overrides the client's.
    mixed = clients.Client("CL-X", "x", "America/New_York", "stat", {facility: "America/Chicago"})
    r2 = listener.record(hl7lite.Message(july), received_lab=T0, received_real=T0, client=mixed)
    assert r2["sent_time_utc"] - r["sent_time_utc"] == timedelta(hours=1) and r2["assumed_time_zone"] == "America/Chicago" and r2["source_offset"] == "-0500"
    # A time inside the repeated hour is stored, with a note.
    fall = lab_day.set_field(lab_day.set_field(order, "MSH", 7, "20261101013000"), "ORC", 9, "20261101012900")
    r3 = listener.record(hl7lite.Message(fall), received_lab=T0, received_real=T0, client=ny)
    assert r3["sent_time_utc"] == datetime(2026, 11, 1, 5, 30, tzinfo=UTC) and r3["notes"] == [listener.DOUBT_NOTE["twice"]]
    # MSH-7 states an offset and ORC-9 does not: the event takes the stated offset, not the zone.
    half = lab_day.set_field(lab_day.set_field(order, "MSH", 7, "20260705101500-0700"), "ORC", 9, "20260705101400")
    r4 = listener.record(hl7lite.Message(half), received_lab=T0, received_real=T0, client=ny)
    assert r4["event_time_utc"] == datetime(2026, 7, 5, 17, 14, tzinfo=UTC) and r4["offset_assumed"] is True and r4["assumed_time_zone"] is None


def test_clients_file_and_certificate_names(tmp_path):
    known = clients.load()
    assert {c.id for c in known.values()} == {"CL-A", "CL-B"} and set(known) == {"lab-client-a", "lab-client-b"}
    assert all(c.missing_priority == "stat" for c in known.values())
    assert clients.common_name({"subject": ((("organizationName", "lab"),), (("commonName", "lab-client-b"),))}) == "lab-client-b"
    assert clients.common_name(None) is None and clients.common_name({"subject": ()}) is None
    assert {c.id: c.time_zone for c in known.values()} == {"CL-A": "America/New_York", "CL-B": "America/Chicago"}
    ok = "clients:\n  - {id: A, cert_common_name: a, time_zone: America/New_York, facility_time_zones: {F01: America/Chicago}}"
    f = tmp_path / "clients.yaml"
    f.write_text(ok, encoding="utf-8")
    one = clients.load(f)["a"]   # the control: a good file loads, so each refusal below is about the one thing that differs
    assert one.zone_for("F01") == "America/Chicago" and one.zone_for("F02", "") == "America/New_York"
    row = "clients:\n  - {{id: A, cert_common_name: a, {}}}"
    for bad, why in (("clients: []", "lists no client"),
                     (row.format("time_zone: America/New_York, default_utc_offset: '-0500'"), "fixed offset"),
                     (row.format("missing_priority: stat"), "time_zone is required"),
                     (row.format("time_zone: '-0500'"), "fixed offset"),
                     (row.format("time_zone: EST"), "fixed offset"),
                     (row.format("time_zone: Etc/GMT+5"), "fixed offset"),
                     (row.format("time_zone: Mars/Phobos"), "not a known time zone"),
                     (row.format("time_zone: America/New_York, facility_time_zones: {F01: '-0600'}"), "fixed offset"),
                     (row.format("time_zone: America/New_York, missing_priority: later"), "missing_priority"),
                     ("clients:\n  - {id: A, cert_common_name: a, time_zone: UTC}\n  - {id: A, cert_common_name: b, time_zone: UTC}", "listed twice"),
                     ("clients:\n  - {id: A, cert_common_name: a, time_zone: UTC}\n  - {id: B, cert_common_name: a, time_zone: UTC}", "listed twice")):
        f.write_text(bad, encoding="utf-8")
        with pytest.raises(ValueError, match=why):
            clients.load(f)


def test_rows_carry_the_client_the_certificate_named_not_what_the_message_says():
    clock.use(clock.SimClock(T0))
    try:
        store = FakeStore()
        handle = listener.make_handler(store, log=lambda m: None)
        b = clients.Client("CL-B", "lab-client-b")
        claims_a = ORDER.replace("|RIS|HARBORLINE|", "|CL-A|CL-A|", 1)
        assert hl7lite.Message(handle(claims_a, "test", b)).field("MSA", 1) == "AA"
        assert store.rows["ORD0000001"]["client_id"] == "CL-B"
    finally:
        clock.use(None)


STATS = ("MSH|^~\\&|ENGINE-STATS|ENGINE|MONITOR|MONITOR|20260105130000+0000||ZST^Z01|S-1|P|2.5.1\r"
         "ZST|1|ch-1|Orders|0|Source|Started|60|0|0|60|0\r"
         "ZST|2|ch-1|Orders|2|copy-to-monitor|Started|60|0|7|53|1\r"
         "ZST|3||no channel id|1|x|Started|1|0|0|1|0\r"
         "ZST|4|ch-1|Orders|not-a-number|x|Started|1|0|0|1|0\r")


def test_engine_stats_message_becomes_one_row_per_connector():
    m = hl7lite.Message(STATS)
    assert m.kind == "stats"
    rows = listener.stats_rows(m, received_real=T0, client=clients.Client("CL-A", "lab-client-a"))
    assert [(r["connector_id"], r["connector_name"], r["received"], r["queued"], r["sent"], r["errored"]) for r in rows] == [(0, "Source", 60, 0, 60, 0), (2, "copy-to-monitor", 60, 7, 53, 1)]
    assert {r["client_id"] for r in rows} == {"CL-A"} and rows[0]["sent_real_utc"] == datetime(2026, 1, 5, 13, 0, tzinfo=UTC)

    class StatsStore(FakeStore):
        def save_stats(self, rows):
            if self.fail:
                raise OSError("down")
            self.stats = rows
            return len(rows)

    clock.use(clock.SimClock(T0))
    try:
        store = StatsStore()
        assert hl7lite.Message(listener.make_handler(store, log=lambda m: None)(STATS, "test")).field("MSA", 1) == "AA"
        assert len(store.stats) == 2 and store.rows == {}     # stats never land in the messages table
        assert hl7lite.Message(listener.make_handler(StatsStore(fail=True), log=lambda m: None)(STATS, "test")).field("MSA", 1) == "AE"
    finally:
        clock.use(None)


def test_priority_falls_back_to_obr_27_when_orc_7_is_empty():
    d = _day(version="2.3")
    order = next(ev for ev in d.events if ev.channel == "orders")
    want = d.priorities[order.accession]
    moved = lab_day.set_field(lab_day.set_field(order.message, "ORC", 7, ""), "OBR", 27, lab_day.PRIORITY_CODE[want], component=6)
    r = listener.record(hl7lite.Message(moved), received_lab=T0, received_real=T0)
    assert (r["priority"], r["priority_field"], r["notes"]) == (want, "OBR-27.6", [])


# ---- the committed engine channel exports

import re  # noqa: E402
import xml.etree.ElementTree as ET  # noqa: E402

CHANNELS = ROOT / "lab" / "engine" / "channels"


def test_channel_exports_are_from_the_oldest_engine_and_queue_the_monitor_copy():
    files = sorted(CHANNELS.glob("*.xml"))
    assert [f.stem for f in files] == ["orders", "outcomes", "results", "stats"]
    copies = 0
    for f in files:
        text = f.read_text(encoding="utf-8")
        root = ET.fromstring(text)
        # An engine cannot read a newer engine's export. The one set every engine loads is the oldest engine's.
        assert root.get("version") == "3.12.0" and set(re.findall(r'version="([^"]+)"', text)) == {"3.12.0"}, f.name
        assert not re.search(r"password|passwd|secret|token|BEGIN [A-Z ]*PRIVATE", text, re.I), f.name
        for conn in root.find("destinationConnectors"):
            first = conn.find("properties/destinationConnectorProperties/sendFirst").text
            queued = conn.find("properties/destinationConnectorProperties/queueEnabled").text
            assert queued == "true", (f.name, conn.findtext("name"))
            if conn.findtext("name") == "copy-to-monitor":
                copies += 1
                assert first == "false", f"{f.name}: the monitor copy must be queue-always, or a monitor outage slows the client's traffic"
            else:
                assert first == "true", (f.name, conn.findtext("name"))
    assert copies == 4
    outcomes = ET.fromstring((CHANNELS / "outcomes.xml").read_text(encoding="utf-8"))
    assert outcomes.findtext("sourceConnector/properties/sourceConnectorProperties/respondAfterProcessing") == "false"   # source queue on
