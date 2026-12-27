"""Bad messages against the running lab: the real listener, over mutual TLS, with the real database.

    .venv\\Scripts\\python -m pytest lab\\tests\\test_bad_messages.py -v

The lab must be up (lab\\up.ps1). The alert service and the stand-in mailbox run inside this test, on this PC.
The listener in its container writes each alert as one small file into lab\\outbox. Made-up data only. No mail leaves the PC.
The cases are MESSAGE_CASES of tests/bad_data/cases.py. The same cases run without the lab in tests/test_bad_data_messages.py.
"""
from __future__ import annotations

import json
import re
import socket
import sys
import threading
import time
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo
from pathlib import Path

import pytest

import labtools as lt

sys.path.insert(0, str(lt.ROOT / "tests"))

from bad_data import cases as c  # noqa: E402
from lab.services.mailbox import Mailbox  # noqa: E402
from monitor import clock as clock_mod  # noqa: E402
from monitor import hl7lite, listener, mllp  # noqa: E402
from monitor.alerts import core, mail  # noqa: E402

OUTBOX = lt.LAB / "outbox"
O = (lt.ROOT / "data" / "samples" / "omi_o23_v2.8.hl7").read_bytes().decode("utf-8")
MB = 1024 * 1024
CLIENT = "CL-A"
EXPECT = {c_.id: c_ for c_ in c.MESSAGE_CASES}


def link():
    raw = socket.create_connection(("127.0.0.1", 6671), timeout=20)
    return lt.client_tls("a").wrap_socket(raw, server_hostname="monitor-listener")


def talk(data: bytes, replies: int, wait: float = 20.0) -> tuple[list[str], bool]:
    """Send bytes on a new link. Returns the reply codes and whether the listener closed the link."""
    codes, closed, reader = [], False, mllp.Reader()
    with link() as s:
        try:
            s.sendall(data)          # the listener reads on, also when it drops what it reads
        except OSError:
            pass
        s.settimeout(wait)
        try:
            while len(codes) < replies or replies == 0:
                got = s.recv(65536)
                if not got:
                    closed = True
                    break
                codes += [hl7lite.Message(m).field("MSA", 1) for m in reader.feed(got)]
        except (TimeoutError, OSError):
            pass
    return codes, closed


def rows(tag: str) -> dict:
    out = lt.admin_sql("monitor", "SELECT m.control_id, m.kind, coalesce(m.priority, ''), coalesce(to_char(m.event_time_utc AT TIME ZONE 'UTC', 'YYYY'), ''), "
                                  "coalesce((SELECT string_agg(n.note, ' / ') FROM notes n WHERE n.client_id = m.client_id AND n.control_id = m.control_id), '') "
                                  f"FROM messages m WHERE m.client_id = '{CLIENT}' AND m.control_id LIKE '{tag}%' ORDER BY m.id")
    return {r.split("|")[0]: dict(zip(("kind", "priority", "event_year", "notes"), r.split("|")[1:])) for r in out.splitlines() if r}


@pytest.fixture(scope="module")
def rig(tmp_path_factory):
    assert "monitor-listener" in lt.compose("ps", "--services", "--status", "running").stdout, "the lab must be up; run lab\\up.ps1"
    for p in [*OUTBOX.glob("alert-*.json"), *OUTBOX.glob("incoming/*.json"), *OUTBOX.glob("*.json"), OUTBOX / "details.log"]:
        p.unlink(missing_ok=True)       # the lab's own outbox: made-up alerts of an earlier run
    clock_mod.use(clock_mod.write_lab_clock(lt.CLOCK_FILE, datetime(2025, 3, 4, 13, 17, tzinfo=timezone.utc), 1.0))   # the lab's time is the test order's time: 8:17 AM in New York
    time.sleep(1.5)
    box = Mailbox(tmp_path_factory.mktemp("mailbox"))
    alerter = core.Alerter(OUTBOX, mail.sender_for(port=box.port))
    stop = threading.Event()

    def service():
        while not stop.wait(1):
            alerter.tick()

    t = threading.Thread(target=service, daemon=True)
    t.start()
    tag = "BD" + clock_mod.get().real_now().strftime("%d%H%M%S")
    yield {"box": box, "alerter": alerter, "tag": tag}
    stop.set()
    t.join(timeout=10)
    box.stop()


def test_bad_messages_over_the_real_link(rig):
    tag, box, alerter = rig["tag"], rig["box"], rig["alerter"]
    order = lambda case: O.replace("ORD0000001", f"{tag}{case}")  # noqa: E731
    f = lambda *m: b"".join(mllp.frame(x) for x in m)  # noqa: E731
    other = lambda m: m.replace("MRN1000001", "MRN2000002").replace("ASHFORD^AVERY", "OTHER^PERSON").replace("PLC0000001", "PLC0000002")  # noqa: E731
    lines = lambda m, drop: "\r".join(x for x in m.split("\r") if not x.startswith(drop))  # noqa: E731
    sends = {
        "M00": f(order("M00")),
        "M01a": f(order("M01a"), other(order("M01a"))),
        "M01b": f(order("M01b"), order("M01b").replace("|20250304081600|", "|20250304081733|", 1)),
        "M02a": mllp.SB + order("M02a-first").encode() + f(other(order("M02a"))),
        "M02b": mllp.SB + b"x" * (26 * MB),
        "M02c": mllp.SB + order("M02c").encode()[:200],
        "M03a": f(order("M03a").split("\r")[0]),
        "M03b": f(order("M03b")[:len(O) // 2]),
        "M03c": f(lines(order("M03c"), "ORC")),
        "M03d": f(lines(order("M03d"), "PID")),
        "M03e": f(re.sub(r"(\d{4})(\d\d)(\d\d)(\d\d)(\d\d)(\d\d)?", r"\1-\2-\3 \4:\5", order("M03e"))),
        "M03f": f(re.sub(r"\d{12,14}([+-]\d{4})?", "", order("M03f"))),
        "M04a": f(order("M04a").replace("2025", "2099")),
        "M04b": f(order("M04b").replace("2025", "1900")),
        "M05a": f("hello"),
        "M05b": f(""),
        "M05c": f(O.replace("|ORD0000001|", "||")),
        "M05d": f(order("M05d").replace("|", "#")),
        "M06a": f(re.sub(r"\|(OMI|ORM)\^O\d\d(\^\w+)?\|", "|ADT^A01^ADT_A01|", order("M06a"))),
        "M06b": f(re.sub(r"\|2\.\d(\.\d)?(?=\r|$)", "|9.9", order("M06b"), count=1)),
        "M06c": f(re.sub(r"\|P\|2\.\d(\.\d)?", "|P|", order("M06c"), count=1)),
        "M07": mllp.SB + order("M07").replace("ASHFORD", "JOS\u00c9").encode("cp1252") + mllp.EB + mllp.CR,
        "M08": f(order("M08") + "NTE|1||" + "x" * (6 * MB) + "\r"),
    }
    result = {}
    for case, data in sends.items():
        want = EXPECT[case].replies
        started = time.perf_counter()
        codes, closed = talk(data, len(want), wait=45 if case == "M02c" else (8 if not want else 30))
        result[case] = {"replies": codes, "closed": closed, "seconds": round(time.perf_counter() - started, 1)}
        assert codes == want, (case, codes)
    assert result["M02c"]["closed"] and 25 <= result["M02c"]["seconds"] <= 40, result["M02c"]     # the 30-second limit, on the real link

    # the database is down: "not stored", and the alert needs no database
    lt.compose("stop", "postgres")
    try:
        down_codes, _ = talk(f(order("M09")), 1, wait=40)
    finally:
        lt.compose("start", "postgres")
    assert down_codes == ["AE"]
    back = []
    for _ in range(30):                       # the client's system sends it again until it is taken
        back, _ = talk(f(order("M09")), 1, wait=20)
        if back == ["AA"]:
            break
        time.sleep(2)
    assert back == ["AA"]

    kept = rows(tag)
    by_case = lambda case: {k: v for k, v in kept.items() if k.startswith(f"{tag}{case}")}  # noqa: E731
    for case, want in EXPECT.items():
        if case == "M05c":
            continue                          # it has no number, so no row can be looked up by one
        mine = by_case(case)
        expect_rows = 1 if case == "M09" else want.kept
        assert len(mine) == expect_rows, (case, mine)
        if want.marked:
            assert any(want.marked in v["notes"] for v in mine.values()), (case, mine)
    assert set(by_case("M01a")) == {f"{tag}M01a"} | {k for k in kept if k.startswith(f"{tag}M01a#other-")} and len(by_case("M01a")) == 2
    assert all(v["kind"] == "other" and v["priority"] == "" for case in ("M06a", "M06b", "M06c") for v in by_case(case).values())
    assert all(v["event_year"] == "2025" for case in ("M04a", "M04b") for v in by_case(case).values())     # our time of receipt, on the lab's clock
    assert by_case("M00")[f"{tag}M00"]["kind"] == "order" and listener.CANT not in by_case("M00")[f"{tag}M00"]["notes"]   # the control: a right order is watched

    # the mails: one for each reason, with a count, after the hold time
    want_mails = {("MESSAGE-CUT-OFF", ""): 2, ("MESSAGE-TOO-LARGE", ""): 2, ("MESSAGE-NOT-USABLE", "not known yet"): 2, ("MESSAGE-NOT-USABLE", "the client's system"): 4,
                  ("MESSAGE-TIME-FAR-OFF", ""): 2, ("MESSAGE-REFUSED", ""): 3,      # 3 since round 3: M05d, other separators, is read and kept
                   ("SAME-NUMBER-OTHER-CONTENT", ""): 1, ("DATABASE-DOWN", ""): 1}
    deadline = time.monotonic() + listener.MESSAGE_HOLD_S + 60
    mails = []
    while time.monotonic() < deadline:
        mails = box.mails()
        if len(mails) >= len(want_mails) + 1:
            break
        time.sleep(3)
    got = {}
    for m in mails:
        reason = re.search(r"Reason ([A-Z -]+)\.", m["body"]).group(1)
        side = re.search(r"Whose side:\s+(.*)", m["body"]).group(1)
        times = re.search(r"How often:\s+([\d,]+) times", m["body"])
        if m["subject"].startswith("Solved"):
            got[("Solved", reason)] = 1
            continue
        key = (reason, next((s for r, s in want_mails if r == reason and s and side.startswith(s)), ""))
        got[key] = int(times.group(1).replace(",", "")) if times else 1
    # While the database is stopped, the engine's own counts and the client's resends are refused too. So this count is 1 or more.
    assert got.pop(("DATABASE-DOWN", ""), 0) >= 1 and want_mails.pop(("DATABASE-DOWN", "")) == 1
    assert got == {**want_mails, ("Solved", "DATABASE-DOWN"): 1}, got
    forbidden = sorted(set(re.findall(r"MRN\d+|PLC\d+|FIL\d+|ACC\d+|ASHFORD|AVERY|PERSON|BARLOW|19420305|1234567893|73562|JOS", O)) | {"MRN2000002", "PERSON", "PLC0000002", tag})
    for m in mails:
        assert [w for w in forbidden if w in m["subject"] + m["body"]] == [], m["subject"]
        assert "CL-A" in m["subject"] or m["subject"].startswith(("Our side failed", "Solved"))
    counts = alerter.state["counts"]
    assert counts.get("messages: refused") == 4 and counts.get("messages: duplicate", 0) >= 1 and counts.get("messages: not watched") == 3 and counts.get("messages: unreadable letters") == 1, counts
    assert f"{tag}M01a" in (OUTBOX / "details.log").read_text(encoding="utf-8")       # the numbers stay on the PC
    lt.LOGS.mkdir(exist_ok=True)
    with (lt.LOGS / "bad-messages-results.jsonl").open("a", encoding="utf-8") as out:
        out.write(json.dumps({"at": clock_mod.get().real_now().isoformat(timespec="seconds"), "tag": tag, "cases": len(result) + 1, "mails": len(mails),
                              "idle_close_seconds": result["M02c"]["seconds"], "counts": counts, "results": result}) + "\n")


def test_round_3_messages_over_the_real_link(rig):
    """Round 3, part 4: the same cases as tests/test_bad_data_round3_messages.py, on the real listener and the real database.

    The zero byte is the one that matters most here: the real database refuses it, and before round 3 the listener
    took that for "our database is down" and answered AE, so the sender would send it again for ever."""
    tag, alerter = "R3" + rig["tag"][2:], rig["alerter"]
    order = lambda case: O.replace("ORD0000001", f"{tag}{case}")  # noqa: E731
    f = lambda *m: b"".join(mllp.frame(x) for x in m)  # noqa: E731
    seg = lambda m, name, fn: "\r".join(fn(l) if l.startswith(name) else l for l in m.split("\r"))  # noqa: E731

    def fld(line: str, n: int, v: str) -> str:
        p = line.split("|")
        i = n - 1 if line.startswith("MSH") else n
        p += [""] * (i + 1 - len(p))
        p[i] = v
        return "|".join(p)

    # The listener sends one mail about stray bytes in an hour. A fresh start gives this test an hour of its own,
    # so a second run within the hour sees the same as the first.
    lt.compose("restart", "monitor-listener")
    for _ in range(30):
        try:
            if talk(f(order("up")), 1, wait=10)[0] == ["AA"]:
                break
        except OSError:
            pass
        time.sleep(2)
    else:
        raise AssertionError("the listener did not come back after its restart")
    before = dict(alerter.state["counts"])
    down_before = sum(1 for e in alerter.entries.values() if e["alert"].get("reason") == "DATABASE-DOWN")
    second = "ORC|NW|PLC0000002^RIS|FIL0000002^RIS||SC||||20250304081500\rTQ1|1||||||||S^STAT^HL70485\rOBR|2|PLC0000002^RIS|FIL0000002^RIS|71046^Chest^C4\r"
    ahead = (clock_mod.get().now() + timedelta(hours=5)).astimezone(ZoneInfo("America/New_York")).strftime("%Y%m%d%H%M%S")
    sends = {
        "zero": (f(order("zero").replace("Fall from bed", "Fall\x00from bed")), ["AR"]),
        "after": (f(order("after")), ["AA"]),                                    # the link and the database still work
        "sepf": (f(order("sepf").replace("|", "#")), ["AA"]),
        "sepc": (f(order("sepc").replace("^~\\&", "\0").replace("^", "*").replace("\0", "*~\\&")), ["AA"]),
        "two": (f(order("two") + second), ["AA"]),
        "canc": (f(seg(order("canc"), "ORC", lambda l: fld(l, 1, "CA"))), ["AA"]),
        "frame": (f(order("frameA") + order("frameB")), ["AA"]),
        "ahead": (f(seg(seg(order("ahead"), "MSH", lambda l: fld(l, 7, ahead)), "ORC", lambda l: fld(l, 9, ahead))), ["AA"]),
        "time": (f(seg(order("time"), "MSH", lambda l: fld(l, 7, "2025-03-04T08:16:00"))), ["AA"]),
        "test": (f(seg(order("test"), "MSH", lambda l: fld(l, 11, "T"))), ["AA"]),
    }
    result = {}
    for case, (data, want) in sends.items():
        codes, _ = talk(data, len(want), wait=30)
        result[case] = codes
        assert codes == want, (case, codes)
    for n in range(3):                                                           # bytes with no start mark: no answer, and the link stays usable
        codes, _ = talk(b"GET / HTTP/1.1\r\nHost: 127.0.0.1\r\n\r\n" + f(order(f"stray{n}")), 1, wait=30)
        assert codes == ["AA"], (n, codes)

    kept = rows(tag)
    assert not any(k.startswith(f"{tag}zero") for k in kept), "a message with a zero byte must not be kept"
    one = lambda case: kept[f"{tag}{case}"]  # noqa: E731
    assert one("after")["kind"] == "order" and one("sepf")["kind"] == "order" and one("sepc")["kind"] == "order"
    assert "other separators" in one("sepf")["notes"] and "other separators" in one("sepc")["notes"]
    assert one("two")["priority"] == "STAT" and "2 orders in one message" in one("two")["notes"]
    assert one("canc")["kind"] == "cancel" and "cancelled order" in one("canc")["notes"]
    assert one("frameA")["kind"] == one("frameB")["kind"] == "order" and "one frame" in one("frameB")["notes"]
    assert one("ahead")["event_year"] == "2025" and "time of receipt" in one("ahead")["notes"]
    assert "MSH-7 can't be read" in one("time")["notes"]
    assert one("test")["kind"] == "test" and "test message on the live link" in one("test")["notes"]
    assert all(kept[f"{tag}stray{n}"]["kind"] == "order" for n in range(3))

    deadline = time.monotonic() + listener.MESSAGE_HOLD_S + 60
    reasons = set()
    while time.monotonic() < deadline:
        reasons = {e["alert"].get("reason") for e in alerter.entries.values()}
        if {"MESSAGES-IN-ONE-FRAME", "BYTES-WITH-NO-START-MARK"} <= reasons:
            break
        time.sleep(3)
    assert {"MESSAGES-IN-ONE-FRAME", "BYTES-WITH-NO-START-MARK", "MESSAGE-TIME-FAR-OFF", "MESSAGE-REFUSED", "MESSAGE-NOT-USABLE"} <= reasons, reasons
    assert sum(1 for e in alerter.entries.values() if e["alert"].get("reason") == "DATABASE-DOWN") == down_before, "the zero byte was blamed on our database"
    more = lambda k: alerter.state["counts"].get(k, 0) - before.get(k, 0)  # noqa: E731
    while time.monotonic() < deadline and not (more("messages: refused") >= 1 and more("messages: no start mark") >= 3 and more("messages: stored") >= 13):
        time.sleep(3)                     # the listener hands its counts over a little later than its alerts
    time.sleep(6)                         # anything that would make a count too high has come by now
    counts = alerter.state["counts"]
    assert more("messages: refused") == 1 and more("messages: no start mark") == 3 and more("messages: cancelled order") == 1 and more("messages: more than one order") == 1, counts
    forbidden = sorted(set(re.findall(r"MRN\d+|PLC\d+|FIL\d+|ACC\d+|ASHFORD|AVERY|BARLOW|19420305|1234567893|73562", O)) | {tag})
    for m in rig["box"].mails():
        assert [w for w in forbidden if w in m["subject"] + m["body"]] == [], m["subject"]
    lt.LOGS.mkdir(exist_ok=True)
    with (lt.LOGS / "bad-messages-results.jsonl").open("a", encoding="utf-8") as out:
        out.write(json.dumps({"at": clock_mod.get().real_now().isoformat(timespec="seconds"), "tag": tag, "round": 3, "cases": len(result) + 3, "results": result,
                              "kinds": {k[len(tag):]: v["kind"] for k, v in kept.items()}}) + "\n")
