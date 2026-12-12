"""Connection tests for the lab. They need the lab running: lab\\up.ps1.

    lab\\test.ps1                 every test, both seeds, on the engine that is up
    lab\\test.ps1 -Seed 1         one seed
    lab\\test-versions.ps1        C9: the version set on each of the three engines, one at a time

C1  listener        a full day's traffic; every message acknowledged; engine sent count = monitor stored count
C2  encryption      the listener refuses plain text and a client with no certificate; the TLS link works
C3  restart         the listener is down for 10 lab minutes mid-run while traffic goes on; the engine queues, then sends all
C5  read-only       the monitor reads Orthanc headers and FHIR coverage through the gateway; every write gets 403
C6  no added delay  the client's acknowledgment takes the same time with the monitor up and with it down
C7  separate clients  two clients, two certificates; row-level security keeps their rows apart
C8  volume          10 and 50 times the day, with a burst after a one-hour monitor outage, and the data pruner running
C9  engine versions lab\\test-versions.ps1 runs C1, C2, C3, C5 and C6 on each engine
C10 HL7 versions    C1 with orders and results in HL7 v2.3, v2.5.1 and v2.8
(C4, files, comes with the billing flows.)

Also: the feed with no UTC offsets, the feed with no priority, the engine's pushed stats, and
recovery of the copy link after the engine's process is killed.

Synthetic data only. Each test writes its numbers to lab/logs/connection-results.jsonl.
"""
from __future__ import annotations

import json
import os
import socket
import ssl
import threading
import time
import uuid
from dataclasses import replace
from datetime import datetime, timedelta, timezone

import pytest
import requests

import labtools as lt
from lab.driver import day as day_mod
from lab.driver import send, xray_unit
from monitor import clock as clock_mod
from monitor import hl7lite, mllp

UTC = timezone.utc
SPEED = float(os.environ.get("LAB_SPEED", "120"))
SEEDS = [int(s) for s in os.environ.get("LAB_SEEDS", "1,2").split(",")]
VOLUMES = [int(s) for s in os.environ.get("LAB_VOLUMES", "300,1500").split(",")]
DAY_START = datetime(2026, 1, 5, 8, 0, tzinfo=timezone(timedelta(hours=-5)))   # a Monday, 08:00 where the facilities are
EXAMS = 30
RESULTS = lt.LOGS / "connection-results.jsonl"
MEMORY_BUDGET_MIB = 6 * 1024
PRIORITY_FIELD = {"2.3": "ORC-7.6", "2.5.1": "ORC-7.6", "2.8": "TQ1-9"}
ISO = "to_char({} AT TIME ZONE 'UTC', 'YYYY-MM-DD\"T\"HH24:MI:SS.US+00:00')"
versions, main = pytest.mark.versions, pytest.mark.main


def note(test: str, seed, **numbers) -> None:
    lt.LOGS.mkdir(exist_ok=True)
    with RESULTS.open("a", encoding="utf-8") as f:
        f.write(json.dumps({"test": test, "seed": seed, "engine": lt.engine_name(), "at": clock_mod.get().real_now().isoformat(timespec="seconds"), **numbers}, default=str) + "\n")


@pytest.fixture(scope="session")
def engine():
    e = lt.configure.connect()
    st = e.statuses()
    assert len(st) == 4 and all(c["state"] == "STARTED" for c in st.values()), "the four channels must be started; run lab\\up.ps1"
    return e


def start_clock(speed: float = SPEED) -> clock_mod.LabClock:
    c = clock_mod.write_lab_clock(lt.CLOCK_FILE, DAY_START - timedelta(minutes=5), speed)
    clock_mod.use(c)
    time.sleep(1.2)  # the services pick the new clock file up on their next message
    return c


def stored(client: str = "CL-A") -> dict:
    rows = lt.admin_sql("monitor", f"SELECT kind, count(*) FROM messages WHERE client_id = '{client}' GROUP BY kind ORDER BY kind")
    by_kind = {k: int(n) for k, n in (r.split("|") for r in rows.splitlines() if r)}
    return {"total": sum(by_kind.values()), "by_kind": by_kind, "duplicates": int(lt.admin_sql("monitor", f"SELECT count(*) FROM duplicates WHERE client_id = '{client}'"))}


def images(d, done: list):
    """The x-ray unit's part of a day: worklist query, then images, for each exam."""
    def on_exam(accession):
        try:
            done.append(xray_unit.perform(d, accession))
        except Exception as e:  # keep the reason; the check below fails on it
            done.append({"accession": accession, "worklist_entries": 0, "images_sent": 0, "images_stored": 0, "note": f"{type(e).__name__}: {e}"})
    return on_exam


def check_images(done: list, expected: int) -> dict:
    bad = [x for x in done if x["worklist_entries"] != 1 or x["images_stored"] != x["images_sent"] or x["images_sent"] < 1]
    assert len(done) == expected and not bad, f"x-ray unit: {len(done)} of {expected} exams done; problems: {bad[:3]}"
    studies = lt.orthanc("GET", "/statistics").json()
    assert studies["CountStudies"] == expected and studies["CountInstances"] == sum(x["images_stored"] for x in done), studies
    return {"exams_imaged": len(done), "worklist_found": len(done), "images_stored_by_c_store": studies["CountInstances"]}


def check_everything_arrived(d, sent_rows, st, *, exams: int = EXAMS) -> dict:
    """The claims C1, C3, C8 and C10 share. Returns the numbers for the report."""
    expected = exams * 4   # one order and one result per exam, and one forwarded reply for each
    not_acked = [r for r in sent_rows if r["ack"] != "AA"]
    assert not not_acked, f"the engine did not acknowledge {len(not_acked)} of {len(sent_rows)} messages: {not_acked[:3]}"
    s = stored()
    engine_sent = lt.monitor_copy_sent(st)
    assert lt.queued_now(st) == 0, "the engine still has messages queued"
    assert engine_sent == expected, f"engine sent {engine_sent} copies to the monitor; expected {expected}"
    assert s["total"] == engine_sent, f"monitor stored {s['total']}; engine sent {engine_sent}"
    assert s["by_kind"] == {"ack": exams * 2, "order": exams, "result": exams}, s["by_kind"]
    assert lt.admin_sql("monitor", "SELECT count(*) FROM messages WHERE client_id <> 'CL-A'") == "0", "a row carries another client's ID"
    want = {ev.control_id for ev in d.events}
    have = set(lt.admin_sql("monitor", "SELECT control_id FROM messages WHERE kind IN ('order','result')").split())
    assert have == want, f"missing {sorted(want - have)[:5]}, unexpected {sorted(have - want)[:5]}"
    # Every source message has exactly one acknowledgment from its destination, and it is AA.
    acks = lt.admin_sql("monitor", "SELECT ack_of, count(*), min(ack_code), max(ack_code) FROM messages WHERE kind='ack' GROUP BY ack_of")
    per = {a: (int(n), lo, hi) for a, n, lo, hi in (r.split("|") for r in acks.splitlines())}
    assert set(per) == want and all(v == (1, "AA", "AA") for v in per.values()), "each message needs one AA from its destination"
    # T1: three times on every row, and the HL7 version each message says it is.
    assert lt.admin_sql("monitor", "SELECT count(*) FROM messages WHERE event_time_utc IS NULL OR sent_time_utc IS NULL OR received_lab_utc IS NULL OR received_real_utc IS NULL") == "0"
    assert lt.admin_sql("monitor", "SELECT DISTINCT hl7_version FROM messages WHERE kind IN ('order','result')") == d.feed.version
    # Each order's event time is the time the order was placed, in UTC, whether or not the message carried an offset.
    tz = day_mod._offset_tz(d.feed.local_offset)
    placed = {d.order_ids[e.accession]: e.order_datetime.replace(tzinfo=tz).astimezone(UTC) for e in d.exams}
    got = {cid: datetime.fromisoformat(ts) for cid, ts in (r.split("|") for r in lt.admin_sql("monitor", f"SELECT control_id, {ISO.format('event_time_utc')} FROM messages WHERE kind='order'").splitlines())}
    assert got == placed, "an order's event time is not the time it was placed"
    assumed = lt.admin_sql("monitor", "SELECT DISTINCT offset_assumed FROM messages WHERE kind IN ('order','result')")
    assert assumed == ("f" if d.feed.utc_offset else "t"), f"offset_assumed is {assumed!r} for a feed with offset {d.feed.utc_offset!r}"
    # Each order's priority, from the field its HL7 version uses.
    pr = {cid: (p, f) for cid, p, f in (r.split("|") for r in lt.admin_sql("monitor", "SELECT control_id, priority, priority_field FROM messages WHERE kind='order'").splitlines())}
    if d.feed.with_priority:
        assert pr == {d.order_ids[a]: (p, PRIORITY_FIELD[d.feed.version]) for a, p in d.priorities.items()}, "an order's priority does not match the plan"
    else:
        assert set(pr.values()) == {("STAT", "missing")}, "an order with no priority must count as STAT"
    stat = sum(p == "STAT" for p, _ in pr.values())
    # The destinations really got them.
    assert int(lt.admin_sql("ris", "SELECT count(*) FROM orders")) == exams
    gaps = lt.admin_sql("monitor", "SELECT round(min(sent_to_received_s)), round(avg(sent_to_received_s)), round(max(sent_to_received_s)) FROM message_gaps WHERE kind IN ('order','result')").split("|")
    return {"sent_by_driver": len(sent_rows), "acked_by_engine": len(sent_rows) - len(not_acked), "engine_sent_to_monitor": engine_sent, "monitor_stored": s["total"],
            "by_kind": s["by_kind"], "duplicates_ignored": s["duplicates"], "ris_orders": exams, "stat_orders": stat, "hl7_version": d.feed.version,
            "sent_to_received_lab_s": {"min": float(gaps[0]), "avg": float(gaps[1]), "max": float(gaps[2])},
            "engine_ack": lt.summary([r["seconds"] for r in sent_rows]), "driver_late_lab_s_max": max(r["late_lab_s"] for r in sent_rows)}


def full_day(engine, seed: int, label: str, *, feed=day_mod.DEFAULT_FEED, speed: float = SPEED, **day_kw) -> tuple:
    lt.reset(engine)
    c = start_clock(speed)
    d = day_mod.build(seed, DAY_START, feed=feed, **day_kw)
    done: list = []
    t0 = time.monotonic()
    with lt.MemorySampler(label) as mem:
        sent_rows = send.play(d, c, on_exam=images(d, done))
        st = lt.wait_drained(engine, expect_sent=len(d.events) * 2)
    numbers = check_everything_arrived(d, sent_rows, st, exams=len(d.exams))
    numbers.update(check_images(done, len(d.exams)))
    numbers.update(speed=speed, real_seconds=round(time.monotonic() - t0), peak_memory_mib=round(mem.peak))
    return d, numbers


# ------------------------------------------------------------------ C1


@versions
@pytest.mark.parametrize("seed", SEEDS)
def test_c1_listener_full_day(engine, seed):
    d, numbers = full_day(engine, seed, f"c1-seed{seed}")
    assert len(d.events) == EXAMS * 2 and numbers["duplicates_ignored"] == 0
    assert numbers["stat_orders"] == round(EXAMS * day_mod.STAT_SHARE)
    note("C1", seed, result="pass", **numbers)


@main
@pytest.mark.parametrize("seed", SEEDS)
def test_feed_without_offsets(engine, seed):
    """The test feed whose times carry no UTC offset. The monitor uses the client's configured offset and marks every row "assumed"."""
    d, numbers = full_day(engine, seed, f"no-offset-seed{seed}", feed=replace(day_mod.DEFAULT_FEED, utc_offset=None), speed=SPEED * 4, exams=10, residents=10, order_hours=1.5)
    sent_time = d.events[0].message.split("\r")[0].split("|")[6]
    assert sent_time.isdigit() and len(sent_time) == 14, f"the feed wrote an offset: {sent_time}"
    assert lt.admin_sql("monitor", "SELECT DISTINCT source_offset FROM messages WHERE kind IN ('order','result')") == "-0500"
    note("feed without offsets", seed, result="pass", offset_assumed_rows=numbers["by_kind"]["order"] + numbers["by_kind"]["result"], **numbers)


@main
@pytest.mark.parametrize("seed", SEEDS)
def test_feed_without_priority(engine, seed):
    """The test feed whose orders carry no priority. Each counts as STAT (the client's setting), with a "priority missing" note."""
    d, numbers = full_day(engine, seed, f"no-priority-seed{seed}", feed=replace(day_mod.DEFAULT_FEED, with_priority=False), speed=SPEED * 4, exams=10, residents=10, order_hours=1.5)
    notes = lt.admin_sql("monitor", "SELECT note, count(*) FROM notes GROUP BY note ORDER BY note").splitlines()
    assert notes == ["counted as STAT (client setting missing_priority=stat)|10", "priority missing|10"], notes
    assert numbers["stat_orders"] == 10
    note("feed without priority", seed, result="pass", priority_missing_notes=10, **numbers)


# ------------------------------------------------------------------ C2


@versions
def test_c2_encryption(engine):
    host, port = "127.0.0.1", 6671
    now = hl7lite.fmt_ts(clock_mod.get().now())
    probe = "MSH|^~\\&|LABTEST|LAB|MONITOR|LAB|" + now + "||ORU^R01^ORU_R01|C2-" + uuid.uuid4().hex[:12] + "|P|2.8\rOBR|1||C2PROBE|00000^probe^L|||||||||||||||||||" + now + "|||F\r"
    count = lambda: int(lt.admin_sql("monitor", "SELECT count(*) FROM messages"))  # noqa: E731
    before = count()

    # 1. Plain text: no reply, and the listener closes the link.
    with socket.create_connection((host, port), timeout=10) as s:
        s.sendall(mllp.frame(probe))
        s.settimeout(10)
        try:
            got = s.recv(4096)
        except (ConnectionError, socket.timeout):
            got = b""
    assert got == b"", "the listener answered a plain-text link"

    # 2. TLS, but no client certificate: refused.
    with pytest.raises((ssl.SSLError, ConnectionError, OSError)):
        mllp.send(host, port, probe, context=lt.client_tls(None), server_hostname="monitor-listener", timeout=10)

    # 3. A client that trusts some other CA refuses the listener (the certificate check is real).
    other = ssl.create_default_context()
    with pytest.raises(ssl.SSLCertVerificationError):
        mllp.send(host, port, probe, context=other, server_hostname="monitor-listener", timeout=10)

    assert count() == before, "a refused link stored a message"

    # 4. Positive control: mutual TLS works, the message is acknowledged and stored.
    ctx = lt.client_tls("a")
    with socket.create_connection((host, port), timeout=10) as raw, ctx.wrap_socket(raw, server_hostname="monitor-listener") as tls:
        version, cipher = tls.version(), tls.cipher()[0]
    reply = hl7lite.Message(mllp.send(host, port, probe, context=ctx, server_hostname="monitor-listener"))
    assert reply.field("MSA", 1) == "AA" and reply.field("MSA", 2) == hl7lite.Message(probe).control_id
    assert count() == before + 1

    # 5. The same message again: acknowledged, not stored twice.
    assert hl7lite.Message(mllp.send(host, port, probe, context=ctx, server_hostname="monitor-listener")).field("MSA", 1) == "AA"
    assert count() == before + 1

    # 6. The engine's own path is the TLS one: the sidecar holds the only route, and it checks the listener's certificate.
    conf = (lt.LAB / "tls-sidecar" / "nginx.conf").read_text(encoding="utf-8")
    assert "proxy_ssl on;" in conf and "proxy_ssl_verify on;" in conf
    note("C2", None, result="pass", plain_text="refused", no_client_certificate="refused", wrong_ca="refused by the client", tls=version, cipher=cipher, duplicate="acknowledged, stored once")


# ------------------------------------------------------------------ C3


class Outage(threading.Thread):
    """Takes the monitor listener down on its own thread, so the traffic driver never pauses."""

    def __init__(self, engine, clock, *, lab_seconds: float, need_queue: bool = True, max_lab_seconds: float = 3 * 3600):
        super().__init__(daemon=True)
        self.engine, self.clock, self.lab_seconds, self.need_queue, self.max_lab_seconds = engine, clock, lab_seconds, need_queue, max_lab_seconds
        self.queued_peak, self.error = 0, None
        self.down_lab = self.up_lab = self.down_at = self.up_at = self.stored_before = self.stored_during = None

    def run(self):
        try:
            lt.compose("stop", "monitor-listener")
            self.down_at, self.down_lab = time.monotonic(), self.clock.now()
            self.stored_before = stored()["total"]   # counted once the listener is stopped: rows that land while it shuts down are not "during"
            while True:
                self.queued_peak = max(self.queued_peak, lt.queued_now(self.engine.statuses()))
                gone = (self.clock.now() - self.down_lab).total_seconds()
                if gone >= self.lab_seconds and (self.queued_peak >= 1 or not self.need_queue):
                    break
                if gone > self.max_lab_seconds:
                    raise RuntimeError("nothing was queued during the outage")
                time.sleep(0.25)
            self.stored_during = stored()["total"]
            lt.compose("start", "monitor-listener")
            self.up_at, self.up_lab = time.monotonic(), self.clock.now()
        except Exception as e:
            self.error = e

    @property
    def lab_minutes(self) -> float:
        return (self.up_lab - self.down_lab).total_seconds() / 60

    def numbers(self) -> dict:
        return {"down_lab_minutes": round(self.lab_minutes, 1), "down_real_seconds": round(self.up_at - self.down_at, 1), "queued_peak": self.queued_peak}


def reply_lag(sent_rows, outage: Outage, speed: float) -> dict:
    """How long after each message was sent its destination replied, in real milliseconds, in and out of the outage."""
    sent = {r["control_id"]: r["sent_lab"] for r in sent_rows}
    inside, outside = [], []
    for row in lt.admin_sql("monitor", f"SELECT ack_of, {ISO.format('sent_time_utc')} FROM messages WHERE kind='ack'").splitlines():
        of, ts = row.split("|")
        lag = (datetime.fromisoformat(ts) - sent[of]).total_seconds() / speed
        (inside if outage.down_lab <= sent[of] <= outage.up_lab else outside).append(max(lag, 0.0))
    in_outage = lambda r: outage.down_lab <= r["sent_lab"] <= outage.up_lab  # noqa: E731
    return {"destination_reply_during_outage": lt.summary(inside), "destination_reply_outside": lt.summary(outside),
            "engine_ack_during_outage": lt.summary([r["seconds"] for r in sent_rows if in_outage(r)]),
            "engine_ack_outside": lt.summary([r["seconds"] for r in sent_rows if not in_outage(r)]),
            "driver_late_during_outage_ms_max": round(max((r["late_lab_s"] / speed for r in sent_rows if in_outage(r)), default=0) * 1000, 1)}


def day_with_outage(engine, seed: int, label: str, *, lab_seconds: float = 600):
    lt.reset(engine)
    c = start_clock()
    d = day_mod.build(seed, DAY_START, exams=EXAMS)
    outage = Outage(engine, c, lab_seconds=lab_seconds)
    done: list = []

    def mid_run(n, ev):
        if n == len(d.events) // 2:
            outage.start()   # on its own thread: the driver goes on sending

    t0 = time.monotonic()
    with lt.MemorySampler(label) as mem:
        sent_rows = send.play(d, c, on_sent=mid_run, on_exam=images(d, done))
        outage.join(timeout=600)
        assert outage.error is None, f"the outage thread failed: {outage.error!r}"
        assert outage.up_at is not None, "the outage never ended inside the run; the test proved nothing"
        st = lt.wait_drained(engine, expect_sent=EXAMS * 4, timeout=120)
    return d, c, outage, sent_rows, st, done, mem, round(time.monotonic() - t0)


@versions
@pytest.mark.parametrize("seed", SEEDS)
def test_c3_listener_restart(engine, seed):
    d, c, outage, sent_rows, st, done, mem, real = day_with_outage(engine, seed, f"c3-seed{seed}")
    assert outage.lab_minutes >= 10, f"the listener was down for {outage.lab_minutes:.1f} lab minutes; the test needs 10"
    assert outage.queued_peak >= 1, "nothing was queued while the listener was down; the outage was not exercised"
    assert outage.stored_during == outage.stored_before, "the monitor stored a message while its listener was stopped"
    numbers = check_everything_arrived(d, sent_rows, st)
    numbers.update(check_images(done, EXAMS))
    note("C3", seed, result="pass", speed=SPEED, real_seconds=real, peak_memory_mib=round(mem.peak), **outage.numbers(), **reply_lag(sent_rows, outage, SPEED), **numbers)


# ------------------------------------------------------------------ C5


@versions
def test_c5_read_only(engine):
    e = lt.env()
    lt.reset(engine)
    c = start_clock()
    d = day_mod.build(SEEDS[0], DAY_START, exams=EXAMS)

    # Set-up, with the facility's and the x-ray unit's own access (not the monitor's): the day's coverage goes
    # to FHIR. Two orders go through the engine to the RIS, and the x-ray unit does those two exams:
    # worklist by C-FIND, images by C-STORE.
    for cov in d.coverage:
        body = day_mod.coverage_resource(cov)
        r = requests.put(f"http://127.0.0.1:8090/fhir/Coverage/{body['id']}", json=body, headers={"Content-Type": "application/fhir+json"}, timeout=30)
        assert r.status_code in (200, 201), r.text[:300]
    accessions = [x.accession for x in d.exams[:2]]
    for ev in d.events:
        if ev.channel == "orders" and ev.accession in accessions:
            assert send.send_one(replace(ev, at=c.now()), c)["ack"] == "AA"
    lt.wait_drained(engine, expect_sent=4)
    done = [xray_unit.perform(d, a) for a in accessions]
    assert all(x["worklist_entries"] == 1 and x["images_stored"] == x["images_sent"] >= 1 for x in done), done
    # The PACS takes DICOM from the registered x-ray unit only.
    old_aet, xray_unit.UNIT_AET = xray_unit.UNIT_AET, "STRANGER"
    try:
        with pytest.raises(ConnectionError):
            xray_unit.perform(d, accessions[0])
    finally:
        xray_unit.UNIT_AET = old_aet

    s = requests.Session()
    s.verify = str(lt.CERTS / "ca.crt")
    token = {"Authorization": f"Bearer {e['GATEWAY_TOKEN']}"}

    # No token: nothing.
    assert s.get(f"{lt.GATEWAY}/fhir/Coverage", timeout=15).status_code == 401
    assert s.get(f"{lt.GATEWAY}/fhir/Coverage", headers={"Authorization": "Bearer wrong"}, timeout=15).status_code == 401

    # Reads work: coverage from FHIR, image headers from Orthanc.
    cov = s.get(f"{lt.GATEWAY}/fhir/Coverage?_summary=count", headers=token, timeout=30)
    assert cov.status_code == 200 and cov.json()["total"] >= len(d.coverage)
    one = s.get(f"{lt.GATEWAY}/fhir/Coverage/{day_mod.coverage_resource(d.coverage[0])['id']}", headers=token, timeout=30)
    assert one.status_code == 200 and one.json()["beneficiary"]["identifier"]["value"] == d.coverage[0].mrn
    assert s.head(f"{lt.GATEWAY}/fhir/metadata", headers=token, timeout=30).status_code == 200
    instances = s.get(f"{lt.GATEWAY}/orthanc/instances", headers=token, timeout=30)
    assert instances.status_code == 200 and len(instances.json()) == sum(x["images_stored"] for x in done)
    seen = set()
    for iid in instances.json():
        tags = s.get(f"{lt.GATEWAY}/orthanc/instances/{iid}/simplified-tags", headers=token, timeout=30)
        assert tags.status_code == 200
        seen.add(tags.json().get("AccessionNumber"))
    assert seen == set(accessions), "the headers read through the gateway must carry the two exams' accessions"

    # Every write attempt gets 403, and nothing changes behind the gateway.
    fhir_before = requests.get("http://127.0.0.1:8090/fhir/Coverage?_summary=count", timeout=30).json()["total"]
    orthanc_before = len(lt.orthanc("GET", "/instances").json())
    attempts = [
        ("POST", "/fhir/Coverage", '{"resourceType":"Coverage","status":"active"}'),
        ("PUT", f"/fhir/Coverage/{one.json()['id']}", '{"resourceType":"Coverage","status":"cancelled"}'),
        ("PATCH", f"/fhir/Coverage/{one.json()['id']}", "[]"),
        ("DELETE", f"/fhir/Coverage/{one.json()['id']}", None),
        ("POST", "/fhir", '{"resourceType":"Bundle","type":"transaction","entry":[]}'),
        ("POST", "/orthanc/instances", "x"),
        ("PUT", "/orthanc/modalities/evil", "{}"),
        ("DELETE", f"/orthanc/instances/{instances.json()[0]}", None),
        ("POST", "/orthanc/tools/find", '{"Level":"Study","Query":{}}'),
        ("POST", "/orthanc/tools/reset", None),
    ]
    codes = {f"{m} {p}": s.request(m, lt.GATEWAY + p, headers=token, data=body, timeout=30).status_code for m, p, body in attempts}
    assert len(codes) == 10 and set(codes.values()) == {403}, codes
    assert requests.get("http://127.0.0.1:8090/fhir/Coverage?_summary=count", timeout=30).json()["total"] == fhir_before
    assert len(lt.orthanc("GET", "/instances").json()) == orthanc_before
    assert requests.get(f"http://127.0.0.1:8090/fhir/Coverage/{one.json()['id']}", timeout=30).json()["status"] == "active"

    # Postgres: monitor_ro reads and cannot write. Control: monitor_rw can write the same row for its client.
    marker = "C5-" + uuid.uuid4().hex[:10]
    insert = f"INSERT INTO duplicates (client_id, control_id, received_real_utc) VALUES ('CL-A', '{marker}', now())"
    ro = e["MONITOR_RO_PASSWORD"]
    read = lt.role_sql("monitor_ro", ro, "SELECT count(*) FROM messages")
    assert read.returncode == 0 and read.stdout.strip() == "[(4,)]", read.stdout + read.stderr[-300:]   # the two orders and their two replies
    denied = {}
    for name, sql in {"insert": insert, "update": "UPDATE messages SET raw = 'x'", "delete": "DELETE FROM messages", "truncate": "TRUNCATE duplicates",
                      "create": "CREATE TABLE c5_probe (x int)", "drop": "DROP TABLE messages"}.items():
        r = lt.role_sql("monitor_ro", ro, sql)
        assert r.returncode != 0 and ("permission denied" in r.stderr or "must be owner" in r.stderr), f"{name}: {r.stdout} {r.stderr[-300:]}"
        denied[name] = "denied"
    assert lt.role_sql("monitor_ro", "not-the-password", "SELECT 1").returncode != 0, "a wrong password must not connect"
    rw = lt.role_sql("monitor_rw", e["MONITOR_RW_PASSWORD"], insert, client="CL-A")
    assert rw.returncode == 0 and rw.stdout.strip() == "1", rw.stderr[-300:]
    assert lt.admin_sql("monitor", f"SELECT count(*) FROM duplicates WHERE control_id = '{marker}'") == "1"
    lt.admin_sql("monitor", f"DELETE FROM duplicates WHERE control_id = '{marker}'")

    note("C5", None, result="pass", coverage_read=cov.json()["total"], image_headers_read=len(instances.json()), images_arrived_by="DICOM C-STORE from the x-ray unit, after a worklist C-FIND",
         unregistered_dicom_sender="refused", no_token=401, write_attempts=len(attempts), write_attempts_403=len(attempts), monitor_ro={"select": "ok", **denied}, monitor_rw_control="insert ok")


# ------------------------------------------------------------------ C6


@versions
@pytest.mark.parametrize("seed", SEEDS)
def test_c6_no_added_delay(engine, seed):
    """The client's acknowledgment must not wait for the monitor.

    The same kind of traffic is sent twice at the same pace: once with the monitor
    up, once with it down for 10 lab minutes. The engine's acknowledgment to the
    sender is timed for every message.
    """
    speed, phase_lab_s, n = 30.0, 600.0, 100
    lt.reset(engine)
    c = start_clock(speed)
    up_day = day_mod.build(seed, DAY_START, exams=55, residents=55)                      # 10 warm-up messages, then 100 measured
    down_day = day_mod.build(seed + 100, DAY_START, exams=50, residents=50, id_tag="D")  # 100 measured
    orders = lambda d: [ev for ev in d.events if ev.channel == "orders"]    # noqa: E731
    results = lambda d: [ev for ev in d.events if ev.channel == "results"]  # noqa: E731
    mix = lambda d, a, b: [ev for pair in zip(orders(d)[a:b], results(d)[a:b]) for ev in pair]  # noqa: E731
    warm, up_events, down_events = mix(up_day, 0, 5), mix(up_day, 5, 55), mix(down_day, 0, 50)   # the same order, result, order, result pattern
    assert len(warm) == 10 and len(up_events) == len(down_events) == n
    gap = phase_lab_s / speed / n

    def phase(events) -> list[dict]:
        rows, t0 = [], time.monotonic()
        for i, ev in enumerate(events):
            wait = t0 + i * gap - time.monotonic()
            if wait > 0:
                time.sleep(wait)
            rows.append(send.send_one(replace(ev, at=c.now()), c))
        return rows

    with lt.MemorySampler(f"c6-seed{seed}") as mem:
        for ev in warm:
            assert send.send_one(replace(ev, at=c.now()), c)["ack"] == "AA"
        up_rows = phase(up_events)
        lt.wait_drained(engine, expect_sent=(10 + n) * 2)
        stored_before = stored()["total"]
        assert stored_before == (10 + n) * 2
        lt.compose("stop", "monitor-listener")
        down_lab, down_real = c.now(), time.monotonic()
        down_rows = phase(down_events)
        queued = lt.queued_now(engine.statuses())
        while (c.now() - down_lab).total_seconds() < phase_lab_s:
            time.sleep(0.2)
        stored_during = stored()["total"]
        lt.compose("start", "monitor-listener")
        down_lab_min = (c.now() - down_lab).total_seconds() / 60
        down_real_s = time.monotonic() - down_real
        st = lt.wait_drained(engine, expect_sent=(10 + 2 * n) * 2, timeout=180)

    assert all(r["ack"] == "AA" for r in up_rows + down_rows), "the engine did not acknowledge every message"
    up, down = lt.summary([r["seconds"] for r in up_rows]), lt.summary([r["seconds"] for r in down_rows])
    assert down_lab_min >= 10 and stored_during == stored_before, "the monitor must be down for the whole second phase"
    assert queued >= n, f"only {queued} copies were queued while the monitor was down; the outage was not exercised"
    assert abs(up["median_ms"] - down["median_ms"]) <= 100, f"median moved: up {up['median_ms']} ms, down {down['median_ms']} ms"
    assert abs(up["p95_ms"] - down["p95_ms"]) <= 100, f"95th percentile moved: up {up['p95_ms']} ms, down {down['p95_ms']} ms"
    # Nothing is lost when the monitor returns.
    s = stored()
    want = {ev.control_id for ev in warm + up_events + down_events}
    have = set(lt.admin_sql("monitor", "SELECT control_id FROM messages WHERE kind IN ('order','result')").split())
    assert lt.queued_now(st) == 0 and have == want and s["total"] == len(want) * 2 and s["duplicates"] == 0, f"stored {s}, missing {sorted(want - have)[:5]}"
    note("C6", seed, result="pass", speed=speed, messages_per_phase=n, monitor_up=up, monitor_down=down,
         median_difference_ms=round(abs(up["median_ms"] - down["median_ms"]), 1), p95_difference_ms=round(abs(up["p95_ms"] - down["p95_ms"]), 1),
         down_lab_minutes=round(down_lab_min, 1), down_real_seconds=round(down_real_s, 1), queued_while_down=queued,
         stored_after_return=s["total"], lost=len(want - have), doubled=s["duplicates"], peak_memory_mib=round(mem.peak))


# ------------------------------------------------------------------ C7


@main
@pytest.mark.parametrize("seed", SEEDS)
def test_c7_separate_clients(engine, seed):
    """Two clients, two certificates. Client A sends through the engine. Client B has its own sender and certificate.

    Both send the same day, so every control ID is used by both. That is on purpose: one client's
    IDs must never collide with, hide or overwrite the other's.
    """
    e = lt.env()
    lt.reset(engine)
    c = start_clock(SPEED * 4)
    d = day_mod.build(seed, DAY_START, exams=10, residents=10, order_hours=1.5)
    rows = send.play(d, c)
    st = lt.wait_drained(engine, expect_sent=40)
    assert all(r["ack"] == "AA" for r in rows) and lt.monitor_copy_sent(st) == 40

    ctx_b = lt.client_tls("b")
    to_monitor = lambda message: hl7lite.Message(mllp.send("127.0.0.1", 6671, message, context=ctx_b, server_hostname="monitor-listener")).field("MSA", 1)  # noqa: E731
    assert [to_monitor(ev.message) for ev in d.events] == ["AA"] * 20
    # Client B's extra traffic, so every table holds client B rows: a repeat, an order with no priority, a stats message.
    assert to_monitor(d.events[0].message) == "AA"
    bare = next(ev for ev in d.events if ev.channel == "orders").message
    bare = day_mod.set_field(day_mod.set_field(bare, "TQ1", 9, ""), "MSH", 10, "B-NO-PRIORITY")
    assert to_monitor(bare) == "AA"
    assert to_monitor("MSH|^~\\&|ENGINE-STATS|ENGINE|MONITOR|MONITOR|20260105130000+0000||ZST^Z01|B-STATS-1|P|2.5.1\rZST|1|b-channel|B channel|0|source|Started|5|0|0|5|0\r") == "AA"
    # Client B's certificate cannot write as client A, whatever the message says about itself.
    spoof = day_mod.set_field(d.events[1].message, "MSH", 10, "SPOOF-AS-A")
    spoof = day_mod.set_field(day_mod.set_field(spoof, "MSH", 3, "CL-A"), "MSH", 4, "CL-A")
    assert to_monitor(spoof) == "AA"
    assert lt.admin_sql("monitor", "SELECT client_id FROM messages WHERE control_id = 'SPOOF-AS-A'") == "CL-B"

    # 1. Every stored row carries the right client ID.
    ids = {ev.control_id for ev in d.events}
    by_client = {cl: set(lt.admin_sql("monitor", f"SELECT control_id FROM messages WHERE client_id = '{cl}' AND kind IN ('order','result')").split()) for cl in ("CL-A", "CL-B")}
    assert by_client["CL-A"] == ids and by_client["CL-B"] == ids | {"B-NO-PRIORITY", "SPOOF-AS-A"}
    assert lt.admin_sql("monitor", "SELECT DISTINCT client_id FROM messages WHERE kind = 'ack'") == "CL-A"      # the replies came through client A's engine
    assert lt.admin_sql("monitor", "SELECT count(*) FROM messages WHERE client_id NOT IN ('CL-A','CL-B')") == "0"
    totals = {t: {cl: int(lt.admin_sql("monitor", f"SELECT count(*) FROM {t} WHERE client_id = '{cl}'")) for cl in ("CL-A", "CL-B")} for t in ("messages", "duplicates", "notes", "engine_stats")}
    assert totals["messages"] == {"CL-A": 40, "CL-B": 22} and all(v["CL-B"] >= 1 for v in totals.values()), totals   # control: client B rows exist in every table

    # 2. The database itself refuses a row for another client. Control: the same row for the named client is taken.
    rw = e["MONITOR_RW_PASSWORD"]
    row = "INSERT INTO duplicates (client_id, control_id, received_real_utc) VALUES ('{}', 'C7-PROBE', now())"
    as_a = lt.role_sql("monitor_rw", rw, row.format("CL-A"), client="CL-B")
    assert as_a.returncode != 0 and "row-level security" in as_a.stderr, as_a.stdout + as_a.stderr[-300:]
    no_client = lt.role_sql("monitor_rw", rw, row.format("CL-A"))
    assert no_client.returncode != 0 and "row-level security" in no_client.stderr
    assert lt.role_sql("monitor_rw", rw, "SELECT count(*) FROM messages").stdout.strip() == "[(0,)]", "with no client named, the writer must see nothing"
    assert lt.role_sql("monitor_rw", rw, "SELECT count(*) FROM messages", client="CL-B").stdout.strip() == "[(22,)]"
    own = lt.role_sql("monitor_rw", rw, row.format("CL-B"), client="CL-B")
    assert own.returncode == 0 and own.stdout.strip() == "1", own.stderr[-300:]
    lt.admin_sql("monitor", "DELETE FROM duplicates WHERE control_id = 'C7-PROBE'")

    # 3. Client A's read-only role sees every client A row and no client B row, in every table and in the view.
    seen = {}
    for role, mine, theirs in (("client_a_ro", "CL-A", "CL-B"), ("client_b_ro", "CL-B", "CL-A")):
        pw = e[f"CLIENT_{mine[-1]}_RO_PASSWORD"]
        for table in ("messages", "duplicates", "notes", "engine_stats"):
            got = lt.role_sql(role, pw, f"SELECT count(*) FILTER (WHERE client_id = '{mine}'), count(*) FILTER (WHERE client_id <> '{mine}') FROM {table}")
            assert got.returncode == 0 and got.stdout.strip() == f"[({totals[table][mine]}, 0)]", f"{role} on {table}: {got.stdout} {got.stderr[-200:]}"
        view = lt.role_sql(role, pw, f"SELECT count(*) FILTER (WHERE client_id = '{mine}'), count(*) FILTER (WHERE client_id <> '{mine}') FROM message_gaps")
        assert view.stdout.strip() == f"[({totals['messages'][mine]}, 0)]", view.stdout + view.stderr[-200:]
        # Naming another client does not help a reader, and a reader cannot write.
        assert lt.role_sql(role, pw, f"SELECT count(*) FROM messages WHERE client_id = '{theirs}'", client=theirs).stdout.strip() == "[(0,)]"
        denied = lt.role_sql(role, pw, row.format(mine))
        assert denied.returncode != 0 and "permission denied" in denied.stderr
        seen[role] = {t: totals[t][mine] for t in totals}
    note("C7", seed, result="pass", rows_by_client=totals["messages"], same_control_ids_used_by_both=len(ids), spoofed_message_stored_as="CL-B",
         insert_as_other_client="refused by row-level security", insert_with_no_client="refused by row-level security", reader_rows_seen=seen, reader_rows_of_other_client=0)


# ------------------------------------------------------------------ C8


def engine_message_tables() -> list[str]:
    """The engine's per-channel message tables (one d_mm table per channel)."""
    return [f"d_mm{n}" for n in lt.admin_sql(lt.engine_db(), "SELECT local_channel_id FROM d_channels ORDER BY 1").split()]


def engine_store_bytes() -> int:
    """The bytes of the rows in the engine's message tables: messages, connector messages, content, metadata, attachments.

    Row data only, without indexes or free space. The database's file size cannot be used here: the pruner
    frees space in the same run.
    """
    tables = lt.admin_sql(lt.engine_db(), "SELECT tablename FROM pg_tables WHERE schemaname = 'public' AND tablename ~ '^d_(m|mm|mc|mcm|ma)[0-9]+$'").split()
    assert len(tables) >= 16, f"expected the message tables of four channels, found {tables}"
    return sum(int(lt.admin_sql(lt.engine_db(), f"SELECT coalesce(sum(pg_column_size(t.*)), 0) FROM {t} t")) for t in tables)


def engine_rows(where: str = "true") -> int:
    return sum(int(lt.admin_sql(lt.engine_db(), f"SELECT count(*) FROM {t} WHERE {where}")) for t in engine_message_tables())


@main
@pytest.mark.parametrize("seed", SEEDS)
@pytest.mark.parametrize("exams", VOLUMES)
def test_c8_volume(engine, seed, exams):
    """The day at 10 and 50 times its volume, with a burst: the monitor is down for one lab hour and the queue then drains at once.

    The engine's data pruner runs in the middle of the traffic. To give it something to remove, the test first
    sends 200 messages and moves their stored dates back two days in the engine's own database. That is test
    set-up in the lab's engine only.
    """
    lt.reset(engine)
    c = start_clock()
    old = day_mod.build(seed + 200, DAY_START, exams=50, residents=50, id_tag="Y")
    for ev in old.events:
        assert send.send_one(replace(ev, at=c.now()), c)["ack"] == "AA"
    lt.wait_drained(engine, expect_sent=200)
    for t in engine_message_tables():
        lt.admin_sql(lt.engine_db(), f"UPDATE {t} SET received_date = received_date - interval '2 days'")
    old_rows = engine_rows("received_date < now() - interval '1 day'")
    assert old_rows >= 400, f"only {old_rows} aged rows; the pruner would have nothing to do"

    d = day_mod.build(seed, DAY_START, exams=exams, residents=min(1000, exams * 2 // 3), facilities=12)
    lt.reset(engine)
    c = start_clock()
    imaged = set(sorted(d.exam_times, key=d.exam_times.get)[:EXAMS])   # the x-ray unit images the first 30 exams; the volume test is about messages
    d_images = replace(d, exam_times={a: t for a, t in d.exam_times.items() if a in imaged})
    size0 = lt.db_size("monitor")
    outage = Outage(engine, c, lab_seconds=3600)
    pruner: dict = {}
    done: list = []

    def run_pruner():
        try:
            pruner["rows_before"] = engine_rows()
            pruner["started_lab"] = c.now()
            engine.start_pruner()
            end = time.monotonic() + 240
            while time.monotonic() < end:
                time.sleep(1)
                if engine.pruner_status().get("isRunning") == "false":
                    break
            pruner["ended_lab"], pruner["status"] = c.now(), engine.pruner_status()
        except Exception as e:
            pruner["error"] = repr(e)

    pruner_thread = threading.Thread(target=run_pruner, daemon=True)

    def mid_run(n, ev):
        if n == len(d.events) // 4:
            pruner_thread.start()
        if n == len(d.events) // 2:
            outage.start()

    t0 = time.monotonic()
    with lt.MemorySampler(f"c8-{exams}-seed{seed}", every=3.0) as mem:
        sent_rows = send.play(d_images, c, on_sent=mid_run, on_exam=images(d, done), workers=8)
        played = time.monotonic() - t0
        outage.join(timeout=900)
        pruner_thread.join(timeout=300)
        assert outage.error is None and outage.up_at is not None, f"the outage did not complete: {outage.error!r}"
        st = lt.wait_drained(engine, expect_sent=exams * 4, timeout=600)
    numbers = check_everything_arrived(d, sent_rows, st, exams=exams)
    numbers.update(check_images(done, len(imaged)))
    assert numbers["duplicates_ignored"] == 0
    assert outage.lab_minutes >= 60 and outage.stored_during == outage.stored_before
    assert mem.peak <= MEMORY_BUDGET_MIB, f"peak memory {mem.peak:.0f} MiB is over the 6 GB budget"

    # The burst: how fast the monitor took the backlog once it was back.
    up = outage.up_lab.isoformat()
    drain = lt.admin_sql("monitor", "SELECT count(*), extract(epoch FROM max(received_real_utc) - min(received_real_utc)) FROM messages "
                                    f"WHERE sent_time_utc <= '{up}' AND received_lab_utc >= '{up}'").split("|")
    burst_rows, burst_s = int(drain[0]), float(drain[1] or 0)
    assert burst_rows >= outage.queued_peak * 0.5 and burst_rows >= 10, f"the burst was {burst_rows} rows; queued peak was {outage.queued_peak}"

    # The pruner ran in the middle of the traffic, removed the aged rows, and no acknowledgment stalled.
    assert "error" not in pruner and pruner.get("ended_lab"), f"the pruner did not finish: {pruner}"
    assert engine_rows("received_date < now() - interval '1 day'") == 0, "aged rows are still in the engine after pruning"
    in_prune = lambda r: pruner["started_lab"] <= r["sent_lab"] <= pruner["ended_lab"]  # noqa: E731
    assert max(r["seconds"] for r in sent_rows) < 10, "an engine acknowledgment took 10 seconds or more: traffic stalled"

    growth = lt.db_size("monitor") - size0
    # The aged rows are gone (checked above), so the engine's message tables now hold this run's messages
    # and the few stats messages of the same minutes.
    engine_bytes = engine_store_bytes()
    note("C8", seed, result="pass", exams=exams, source_messages=len(sent_rows), monitor_rows=numbers["monitor_stored"], real_seconds=round(time.monotonic() - t0),
         messages_per_second_sent=round(len(sent_rows) / played, 1), burst_rows=burst_rows, burst_seconds=round(burst_s, 2),
         burst_rows_per_second=round(burst_rows / burst_s, 1) if burst_s else None, **outage.numbers(),
         peak_memory_mib=round(mem.peak), listener_peak_memory_mib=round(mem.peak_by.get("monitor-listener", 0), 1), engine_peak_memory_mib=round(mem.peak_by.get("oie", 0)),
         monitor_db_growth_kib_per_1000_rows=round(growth / 1024 / (numbers["monitor_stored"] / 1000)),
         engine_store_row_kib_per_1000_source_messages=round(engine_bytes / 1024 / (len(sent_rows) / 1000)),
         pruner={"aged_rows_before": old_rows, "aged_rows_after": 0, "engine_rows_before": pruner["rows_before"],
                 "ack_during_pruning": lt.summary([r["seconds"] for r in sent_rows if in_prune(r)]), "ack_outside_pruning": lt.summary([r["seconds"] for r in sent_rows if not in_prune(r)]),
                 "last_process": pruner["status"].get("lastProcess", "")[:160]},
         lost=0, doubled=0, speed=SPEED, **{k: v for k, v in numbers.items() if k != "speed"})


# ------------------------------------------------------------------ C10


@main
@pytest.mark.parametrize("seed", SEEDS)
@pytest.mark.parametrize("version", day_mod.VERSIONS)
def test_c10_hl7_versions(engine, seed, version):
    """C1 with orders and results in each HL7 version. The monitor reads the message ID, the times and the priority from that version's fields."""
    d, numbers = full_day(engine, seed, f"c10-{version}-seed{seed}", feed=replace(day_mod.DEFAULT_FEED, version=version), speed=SPEED * 2)
    types = set(lt.admin_sql("monitor", "SELECT DISTINCT message_type FROM messages WHERE kind IN ('order','result')").split())
    assert types == ({"OMI^O23", "ORU^R01"} if version == "2.8" else {"ORM^O01", "ORU^R01"}), types
    assert numbers["stat_orders"] == round(EXAMS * day_mod.STAT_SHARE)
    note("C10", seed, result="pass", priority_field=PRIORITY_FIELD[version], message_types=sorted(types), **numbers)


# ------------------------------------------------------------------ the engine's pushed stats


@main
def test_engine_pushes_its_stats(engine):
    """The engine's stats channel sends its counts every real minute. The monitor holds no engine login."""
    lt.reset(engine)
    c = start_clock()
    d = day_mod.build(SEEDS[0], DAY_START, exams=5, residents=5)
    for ev in d.events:
        assert send.send_one(replace(ev, at=c.now()), c)["ack"] == "AA"
    lt.wait_drained(engine, expect_sent=20)
    latest = lambda: lt.admin_sql("monitor", "SELECT count(DISTINCT control_id), max(control_id) FROM engine_stats").split("|")  # noqa: E731
    end = time.monotonic() + 200
    while time.monotonic() < end and int(latest()[0]) < 3:   # the first push after a reset may be from before the traffic
        time.sleep(5)
    n, last = latest()
    assert int(n) >= 3, f"only {n} stats pushes arrived in 200 real seconds"
    pushed = {(cid, int(conn)): {"received": int(r), "queued": int(q), "sent": int(s), "errored": int(er), "state": state}
              for cid, conn, state, r, q, s, er in (row.split("|") for row in lt.admin_sql("monitor", f"SELECT channel_id, connector_id, state, received, queued, sent, errored FROM engine_stats WHERE control_id = '{last}'").splitlines())}
    api = {}
    for cid, ch in engine.statuses().items():
        api[(cid, 0)] = ch["stats"]
        for conn in ch["connectors"].values():
            api[(cid, conn["META_ID"])] = conn
    # The same connectors, both ways: nothing the engine has is missing from the push, and the push invents none.
    assert set(pushed) == set(api) and len(pushed) == 10, f"pushed {sorted(pushed)}, the engine's API lists {sorted(api)}"
    for key in api:
        if key[0] in lt.COPY_CHANNELS:   # the Stats channel's own counts move with every push
            assert (pushed[key]["received"], pushed[key]["sent"], pushed[key]["errored"], pushed[key]["queued"]) == (api[key].get("RECEIVED", 0), api[key].get("SENT", 0), api[key].get("ERROR", 0), api[key]["QUEUED_NOW"]), (key, pushed[key], api[key])
    gaps = [float(x) for x in lt.admin_sql("monitor", "SELECT extract(epoch FROM t - lag(t) OVER (ORDER BY t)) FROM (SELECT control_id, min(sent_real_utc) t FROM engine_stats GROUP BY 1) s").split() if x]
    assert gaps and all(55 <= g <= 65 for g in gaps), f"the pushes are not one real minute apart: {gaps}"
    # The monitor's container holds no engine login.
    env_names = lt.compose("exec", "-T", "monitor-listener", "sh", "-c", "env | cut -d= -f1").stdout.split()
    assert env_names and not [name for name in env_names if "OIE" in name or "ENGINE" in name or "ADMIN" in name], env_names
    note("engine stats", None, result="pass", pushes=int(n), connectors_per_push=len(pushed), seconds_between_pushes=gaps, counts_match_engine_api=True, engine_login_in_monitor="none")


# ------------------------------------------------------------------ recovery after an engine crash


@main
def test_copy_link_recovers_after_the_engine_process_is_killed(engine):
    """Kill the engine's Java process, not the lab. Docker restarts the engine, the sidecar moves itself
    into the engine's new network, and the copies flow again. The test restarts nothing by hand."""
    lt.reset(engine)
    c = start_clock()
    d = day_mod.build(SEEDS[0], DAY_START, exams=10, residents=10)
    first, second = d.events[:10], d.events[10:]
    for ev in first:
        assert send.send_one(replace(ev, at=c.now()), c)["ack"] == "AA"
    lt.wait_drained(engine, expect_sent=20)
    before = {s: lt.container_state(s) for s in ("oie", "tls-sidecar")}
    t0 = time.monotonic()
    assert lt.kill_engine_process().startswith("killed 1"), "the test must kill exactly one Java process"
    # Wait for the engine to answer again and for its channels to start. Nothing is restarted by the test.
    e2, back = None, None
    end = time.monotonic() + 300
    while time.monotonic() < end:
        time.sleep(2)
        try:
            e2 = lt.configure.Engine()
            if e2.login("admin", lt.env()["OIE_ADMIN_PASSWORD"]):
                st = e2.statuses()
                if len(st) == 4 and all(ch["state"] == "STARTED" for ch in st.values()):
                    back = time.monotonic() - t0
                    break
        except requests.RequestException:
            pass
    assert back is not None, "the engine did not come back with its channels started"
    for ev in second:
        assert send.send_one(replace(ev, at=c.now()), c)["ack"] == "AA"
    end = time.monotonic() + 120
    while time.monotonic() < end and stored()["total"] < 40:
        time.sleep(1)
    link_back = time.monotonic() - t0
    after = {s: lt.container_state(s) for s in ("oie", "tls-sidecar")}
    s = stored()
    assert s["total"] == 40 and s["by_kind"] == {"ack": 20, "order": 10, "result": 10}, f"after the crash the monitor holds {s}"
    assert after["oie"]["restarts"] == before["oie"]["restarts"] + 1, "Docker should have restarted the engine once"
    assert after["tls-sidecar"]["restarts"] > before["tls-sidecar"]["restarts"], "the sidecar should have restarted itself into the engine's new network"
    assert after["tls-sidecar"]["status"] == "running"
    engine.s = e2.s   # the old API session died with the engine
    note("engine crash recovery", None, result="pass", engine_back_real_seconds=round(back), copies_flowing_again_real_seconds=round(link_back),
         engine_restarts=after["oie"]["restarts"] - before["oie"]["restarts"], sidecar_restarts=after["tls-sidecar"]["restarts"] - before["tls-sidecar"]["restarts"],
         sidecar_health=after["tls-sidecar"]["health"], stored_after=s["total"], lost=0, doubled=s["duplicates"], restarted_by_hand="nothing")
