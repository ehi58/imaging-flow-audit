"""Connection tests for the lab (Paste 1). They need the lab running: lab\\up.ps1.

    lab\\test.ps1                 both seeds
    lab\\test.ps1 -Seed 1         one seed

C1 listener    a full day's traffic; every message acknowledged; engine sent count = monitor stored count
C2 encryption  the listener refuses plain text and a client with no certificate; the TLS link works
C3 restart     the listener is down for 10 lab minutes mid-run; the engine queues, then sends all; nothing lost or doubled
C5 read-only   the monitor reads Orthanc headers and FHIR coverage through the gateway; every write gets 403;
               the role monitor_ro can read and cannot write
(C4, files, comes with the billing flows.)

Synthetic data only. Each test writes its numbers to lab/logs/connection-results.jsonl.
"""
from __future__ import annotations

import json
import os
import socket
import ssl
import tempfile
import time
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
import requests

import labtools as lt
from lab.driver import day as day_mod
from lab.driver import send
from monitor import clock as clock_mod
from monitor import hl7lite, mllp

UTC = timezone.utc
SPEED = float(os.environ.get("LAB_SPEED", "120"))
SEEDS = [int(s) for s in os.environ.get("LAB_SEEDS", "1,2").split(",")]
DAY_START = datetime(2026, 1, 5, 8, 0, tzinfo=UTC)   # a Monday
EPOCH = DAY_START - timedelta(minutes=5)
EXAMS = 30
EXPECTED = EXAMS * 4   # 30 orders + 30 results + one forwarded reply for each
RESULTS = lt.LOGS / "connection-results.jsonl"


def note(test: str, seed, **numbers) -> None:
    lt.LOGS.mkdir(exist_ok=True)
    with RESULTS.open("a", encoding="utf-8") as f:
        f.write(json.dumps({"test": test, "seed": seed, "at": time.strftime("%Y-%m-%dT%H:%M:%S"), **numbers}) + "\n")


@pytest.fixture(scope="session")
def engine():
    e = lt.configure.connect()
    st = e.statuses()
    assert len(st) == 3 and all(c["state"] == "STARTED" for c in st.values()), "the three channels must be started; run lab\\up.ps1"
    return e


def start_clock() -> clock_mod.LabClock:
    c = clock_mod.write_lab_clock(lt.CLOCK_FILE, EPOCH, SPEED)
    clock_mod.use(c)
    time.sleep(1.2)  # the services pick the new clock file up on their next message
    return c


def stored() -> dict:
    rows = lt.admin_sql("monitor", "SELECT kind, count(*) FROM messages GROUP BY kind ORDER BY kind")
    by_kind = {k: int(n) for k, n in (r.split("|") for r in rows.splitlines() if r)}
    return {"total": sum(by_kind.values()), "by_kind": by_kind, "duplicates": int(lt.admin_sql("monitor", "SELECT count(*) FROM duplicates"))}


def check_everything_arrived(d, sent_rows, st) -> dict:
    """The claims C1 and C3 share. Returns the numbers for the report."""
    not_acked = [r for r in sent_rows if r["ack"] != "AA"]
    assert not not_acked, f"the engine did not acknowledge {len(not_acked)} of {len(sent_rows)} messages: {not_acked[:3]}"
    s = stored()
    engine_sent = lt.monitor_copy_sent(st)
    assert lt.queued_now(st) == 0, "the engine still has messages queued"
    assert engine_sent == EXPECTED, f"engine sent {engine_sent} copies to the monitor; expected {EXPECTED}"
    assert s["total"] == engine_sent, f"monitor stored {s['total']}; engine sent {engine_sent}"
    assert s["by_kind"] == {"ack": EXAMS * 2, "order": EXAMS, "result": EXAMS}, s["by_kind"]
    want = {ev.control_id for ev in d.events}
    have = set(lt.admin_sql("monitor", "SELECT control_id FROM messages WHERE kind IN ('order','result')").split())
    assert have == want, f"missing {sorted(want - have)[:5]}, unexpected {sorted(have - want)[:5]}"
    # Every source message has exactly one acknowledgment from its destination, and it is AA.
    acks = lt.admin_sql("monitor", "SELECT ack_of, count(*), min(ack_code), max(ack_code) FROM messages WHERE kind='ack' GROUP BY ack_of")
    per = {a: (int(n), lo, hi) for a, n, lo, hi in (r.split("|") for r in acks.splitlines())}
    assert set(per) == want and all(v == (1, "AA", "AA") for v in per.values()), "each message needs one AA from its destination"
    # T1: three times on every row.
    assert lt.admin_sql("monitor", "SELECT count(*) FROM messages WHERE event_time_utc IS NULL OR sent_time_utc IS NULL OR received_lab_utc IS NULL OR received_real_utc IS NULL") == "0"
    # The destinations really got them.
    assert int(lt.admin_sql("ris", "SELECT count(*) FROM orders")) == EXAMS
    gaps = lt.admin_sql("monitor", "SELECT round(min(sent_to_received_s)), round(avg(sent_to_received_s)), round(max(sent_to_received_s)) FROM message_gaps WHERE kind IN ('order','result')").split("|")
    return {"sent_by_driver": len(sent_rows), "acked_by_engine": len(sent_rows) - len(not_acked), "engine_sent_to_monitor": engine_sent, "monitor_stored": s["total"],
            "by_kind": s["by_kind"], "duplicates_ignored": s["duplicates"], "ris_orders": EXAMS,
            "sent_to_received_lab_s": {"min": float(gaps[0]), "avg": float(gaps[1]), "max": float(gaps[2])},
            "slowest_engine_ack_s": max(r["seconds"] for r in sent_rows)}


@pytest.mark.parametrize("seed", SEEDS)
def test_c1_listener_full_day(engine, seed):
    lt.reset(engine)
    c = start_clock()
    d = day_mod.build(seed, DAY_START, exams=EXAMS)
    assert len(d.events) == EXAMS * 2
    t0 = time.monotonic()
    with lt.MemorySampler(f"c1-seed{seed}") as mem:
        sent_rows = send.play(d, c)
        st = lt.wait_drained(engine, expect_sent=EXPECTED)
    numbers = check_everything_arrived(d, sent_rows, st)
    assert numbers["duplicates_ignored"] == 0
    note("C1", seed, result="pass", speed=SPEED, real_seconds=round(time.monotonic() - t0), peak_memory_mib=round(mem.peak), **numbers)


def test_c2_encryption(engine):
    host, port = "127.0.0.1", 6671
    probe = "MSH|^~\\&|LABTEST|LAB|MONITOR|LAB|" + hl7lite.fmt_ts(clock_mod.get().now()) + "||ORU^R01^ORU_R01|C2-" + uuid.uuid4().hex[:12] + "|P|2.8\rOBR|1||C2PROBE|00000^probe^L|||||||||||||||||||" + hl7lite.fmt_ts(clock_mod.get().now()) + "|||F\r"
    before = int(lt.admin_sql("monitor", "SELECT count(*) FROM messages"))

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
        mllp.send(host, port, probe, context=lt.client_tls(with_client_cert=False), server_hostname="monitor-listener", timeout=10)

    # 3. A client that trusts some other CA refuses the listener (the certificate check is real).
    other = ssl.create_default_context()
    with pytest.raises(ssl.SSLCertVerificationError):
        mllp.send(host, port, probe, context=other, server_hostname="monitor-listener", timeout=10)

    assert int(lt.admin_sql("monitor", "SELECT count(*) FROM messages")) == before, "a refused link stored a message"

    # 4. Positive control: mutual TLS works, the message is acknowledged and stored.
    ctx = lt.client_tls()
    with socket.create_connection((host, port), timeout=10) as raw, ctx.wrap_socket(raw, server_hostname="monitor-listener") as tls:
        version, cipher = tls.version(), tls.cipher()[0]
    reply = hl7lite.Message(mllp.send(host, port, probe, context=ctx, server_hostname="monitor-listener"))
    assert reply.field("MSA", 1) == "AA" and reply.field("MSA", 2) == hl7lite.Message(probe).control_id
    assert int(lt.admin_sql("monitor", "SELECT count(*) FROM messages")) == before + 1

    # 5. The same message again: acknowledged, not stored twice.
    assert hl7lite.Message(mllp.send(host, port, probe, context=ctx, server_hostname="monitor-listener")).field("MSA", 1) == "AA"
    assert int(lt.admin_sql("monitor", "SELECT count(*) FROM messages")) == before + 1

    # 6. The engine's own path is the TLS one: the sidecar holds the only route, and the engine has no plain route to port 6671.
    conf = (lt.LAB / "tls-sidecar" / "nginx.conf").read_text(encoding="utf-8")
    assert "proxy_ssl on;" in conf and "proxy_ssl_verify on;" in conf
    note("C2", None, result="pass", plain_text="refused", no_client_certificate="refused", wrong_ca="refused by the client", tls=version, cipher=cipher, duplicate="acknowledged, stored once")


@pytest.mark.parametrize("seed", SEEDS)
def test_c3_listener_restart(engine, seed):
    lt.reset(engine)
    c = start_clock()
    d = day_mod.build(seed, DAY_START, exams=EXAMS)
    outage = {"queued_peak": 0}
    min_down_real = 600 / SPEED   # 10 lab minutes

    def mid_run(n, ev):
        if n == len(d.events) // 2:
            outage["stored_before"] = stored()["total"]
            lt.compose("stop", "monitor-listener")
            outage["down_at"], outage["down_lab"] = time.monotonic(), c.now()
        elif "down_at" in outage and "up_at" not in outage:
            q = lt.queued_now(engine.statuses())
            outage["queued_peak"] = max(outage["queued_peak"], q)
            # Up again after 10 lab minutes, and only once the outage has really held something back.
            if time.monotonic() - outage["down_at"] >= min_down_real and outage["queued_peak"] >= 1:
                outage["stored_during"] = stored()["total"]
                lt.compose("start", "monitor-listener")
                outage["up_at"], outage["up_lab"] = time.monotonic(), c.now()

    t0 = time.monotonic()
    with lt.MemorySampler(f"c3-seed{seed}") as mem:
        sent_rows = send.play(d, c, on_sent=mid_run)
        assert "up_at" in outage, "the outage never ended inside the run; the test proved nothing"
        st = lt.wait_drained(engine, expect_sent=EXPECTED, timeout=120)
    down_lab_min = (outage["up_lab"] - outage["down_lab"]).total_seconds() / 60
    assert down_lab_min >= 10, f"the listener was down for {down_lab_min:.1f} lab minutes; the test needs 10"
    assert outage["queued_peak"] >= 1, "nothing was queued while the listener was down; the outage was not exercised"
    assert outage["stored_during"] == outage["stored_before"], "the monitor stored a message while its listener was stopped"
    numbers = check_everything_arrived(d, sent_rows, st)
    note("C3", seed, result="pass", speed=SPEED, real_seconds=round(time.monotonic() - t0), peak_memory_mib=round(mem.peak),
         down_lab_minutes=round(down_lab_min, 1), down_real_seconds=round(outage["up_at"] - outage["down_at"], 1), queued_peak=outage["queued_peak"], **numbers)


def test_c5_read_only(engine):
    e = lt.env()
    d = day_mod.build(SEEDS[0], DAY_START, exams=EXAMS)

    # Set-up, with the facility's and the x-ray unit's own write access (not the monitor's):
    # the day's coverage goes to FHIR, and two studies' images go to Orthanc.
    for cov in d.coverage:
        body = day_mod.coverage_resource(cov)
        r = requests.put(f"http://127.0.0.1:8090/fhir/Coverage/{body['id']}", json=body, headers={"Content-Type": "application/fhir+json"}, timeout=30)
        assert r.status_code in (200, 201), r.text[:300]
    import random
    from flow import modality
    accessions = []
    with tempfile.TemporaryDirectory() as tmp:
        for exam in d.exams[:2]:
            paths = modality.write_study(d.patients[exam.mrn], exam, Path(tmp) / exam.accession, referring=f"{exam.ordering_family}^{exam.ordering_given}", rng=random.Random(7))
            accessions.append(exam.accession)
            for p in paths:
                r = requests.post("http://127.0.0.1:8042/instances", data=p.read_bytes(), auth=("lab", e["ORTHANC_PASSWORD"]), timeout=30)
                assert r.status_code == 200, r.text[:300]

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
    assert instances.status_code == 200 and len(instances.json()) >= 2
    seen = set()
    for iid in instances.json():
        tags = s.get(f"{lt.GATEWAY}/orthanc/instances/{iid}/simplified-tags", headers=token, timeout=30)
        assert tags.status_code == 200
        seen.add(tags.json().get("AccessionNumber"))
    assert set(accessions) <= seen, "the headers read through the gateway must carry the day's accessions"

    # Every write attempt gets 403, and nothing changes behind the gateway.
    fhir_before = requests.get("http://127.0.0.1:8090/fhir/Coverage?_summary=count", timeout=30).json()["total"]
    orthanc_before = len(requests.get("http://127.0.0.1:8042/instances", auth=("lab", e["ORTHANC_PASSWORD"]), timeout=30).json())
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
    codes = {f"{m} {p.split('/')[1]}": s.request(m, lt.GATEWAY + p, headers=token, data=body, timeout=30).status_code for m, p, body in attempts}
    assert len(attempts) == 10 and all(s.request(m, lt.GATEWAY + p, headers=token, data=body, timeout=30).status_code == 403 for m, p, body in attempts), codes
    assert requests.get("http://127.0.0.1:8090/fhir/Coverage?_summary=count", timeout=30).json()["total"] == fhir_before
    assert len(requests.get("http://127.0.0.1:8042/instances", auth=("lab", e["ORTHANC_PASSWORD"]), timeout=30).json()) == orthanc_before
    assert requests.get(f"http://127.0.0.1:8090/fhir/Coverage/{one.json()['id']}", timeout=30).json()["status"] == "active"

    # Postgres: monitor_ro reads and cannot write. Control: monitor_rw can write the same row.
    marker = "C5-" + uuid.uuid4().hex[:10]
    insert = f"INSERT INTO duplicates (control_id, received_real_utc) VALUES ('{marker}', now())"
    ro = e["MONITOR_RO_PASSWORD"]
    read = lt.role_sql("monitor_ro", ro, "SELECT count(*) FROM messages")
    assert read.returncode == 0 and read.stdout.strip().startswith("[("), read.stderr[-300:]
    denied = {}
    for name, sql in {"insert": insert, "update": "UPDATE messages SET raw = 'x'", "delete": "DELETE FROM messages", "truncate": "TRUNCATE duplicates",
                      "create": "CREATE TABLE c5_probe (x int)", "drop": "DROP TABLE messages"}.items():
        r = lt.role_sql("monitor_ro", ro, sql)
        assert r.returncode != 0 and ("permission denied" in r.stderr or "must be owner" in r.stderr), f"{name}: {r.stdout} {r.stderr[-300:]}"
        denied[name] = "denied"
    assert lt.role_sql("monitor_ro", "not-the-password", "SELECT 1").returncode != 0, "a wrong password must not connect"
    rw = lt.role_sql("monitor_rw", e["MONITOR_RW_PASSWORD"], insert)
    assert rw.returncode == 0 and rw.stdout.strip() == "1", rw.stderr[-300:]
    assert lt.admin_sql("monitor", f"SELECT count(*) FROM duplicates WHERE control_id = '{marker}'") == "1"
    lt.admin_sql("monitor", f"DELETE FROM duplicates WHERE control_id = '{marker}'")

    note("C5", None, result="pass", coverage_read=cov.json()["total"], image_headers_read=len(instances.json()), no_token=401, write_attempts=len(attempts), write_attempts_403=len(attempts),
         monitor_ro={"select": "ok", **denied}, monitor_rw_control="insert ok")
