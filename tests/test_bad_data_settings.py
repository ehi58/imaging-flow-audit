"""Part 4 without Docker: a client's settings files are looked at before anything is loaded.

The plan is SETTINGS_CASES in tests/bad_data/cases.py, written before the code. Made-up settings only.
"""
from __future__ import annotations

import re
import sys
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))
sys.path.insert(0, str(ROOT))

from bad_data import cases as c  # noqa: E402
from lab.services.mailbox import Mailbox  # noqa: E402
from lab.settings_check.check import files as sf  # noqa: E402
from lab.settings_check.client import as_received, channels as client  # noqa: E402
from monitor import clock  # noqa: E402
from monitor.alerts import core, mail  # noqa: E402

MADE_UP_SECRETS = ["Tr0ub4dor-made-up", "hunter2-made-up"]      # made up for this test; they open nothing
SIDE = {c.FILE: sf.FILE, c.OURS: sf.OURS}
HEAD = {c.QUESTION: "A question first", c.NOT_USABLE: "Files not usable"}
T0 = datetime(2026, 12, 1, 14, 12, tzinfo=timezone.utc)


def good() -> dict[str, str]:
    return as_received.build(fax=False)


def with_passwords() -> dict[str, str]:
    """Two places: a password in a field, and one written into a script."""
    files = good()
    files["Reports.xml"] = files["Reports.xml"].replace("<serverMode>false</serverMode>", f"<serverMode>false</serverMode><password>{MADE_UP_SECRETS[0]}</password>", 1)
    files["Orders.xml"] = files["Orders.xml"].replace("<postprocessingScript>return;</postprocessingScript>",
                                                      f"<postprocessingScript>var password = '{MADE_UP_SECRETS[1]}'; return;</postprocessingScript>")
    return files


def case_files(case_id: str) -> dict:
    files = good()
    if case_id == "S01":
        files["Orders.xml"] = "Channel,Port\nOrders,6661\n"
    elif case_id == "S02":
        files["Reports.xml"] = files["Reports.xml"][:len(files["Reports.xml"]) // 2]
    elif case_id == "S03":
        files["Notices.xml"] = ""
    elif case_id == "S04":
        files["Orders.xml"] = files["Orders.xml"].replace(f'<channel version="{client.V}">', '<channel version="4.9.1">', 1)
    elif case_id == "S05":
        files["Reports.xml"] = files["Reports.xml"].replace("<string>Default Resource</string><string>[Default Resource]</string>",
                                                            "<string>5f2c1d6e-made-up</string><string>pdf-tools</string>", 1)
    elif case_id == "S06":
        files = with_passwords()
    elif case_id == "S07":
        files = as_received.build()
    assert case_id == "S00" or files != good(), case_id
    return files


def write(tmp: Path, files: dict) -> list[Path]:
    tmp.mkdir(parents=True, exist_ok=True)
    out = []
    for name, content in files.items():
        p = tmp / name
        p.write_bytes(content if isinstance(content, bytes) else content.encode("utf-8"))
        out.append(p)
    return out


def test_the_plan_lists_the_settings_cases_this_file_runs():
    assert [k.id for k in c.SETTINGS_CASES] == ["S00", "S01", "S02", "S03", "S04", "S05", "S06", "S07"]


@pytest.mark.parametrize("case", c.SETTINGS_CASES, ids=[k.id for k in c.SETTINGS_CASES])
def test_a_settings_case_gets_its_answer_its_side_its_reason_and_its_mail(case, tmp_path):
    files = write(tmp_path / "in", case_files(case.id))
    result = sf.check(files, as_received.STAND_INS)
    assert result.answer == case.answer, [(i.reason, i.text) for i in result.issues]      # 1. the right answer
    if case.answer == c.DONE:
        assert result.issues == [] and len(result.channels) == 3
        return
    top = result.top
    assert result.side == SIDE[case.side]                                                  # 2. the right side
    assert [i.reason for i in top] == [case.reason]                                        # 3. the right reason
    text = top[0].text + " " + top[0].ask
    for word in case.says:
        assert word in text, (word, text)
    assert result.channels == {} or case.answer == c.NOTES                                 # nothing is loaded from files that can't be used
    sim = clock.SimClock(T0)
    clock.use(sim)
    box = Mailbox(tmp_path / "mailbox")
    try:
        alerter = core.Alerter(tmp_path / "outbox", mail.sender_for(port=box.port), sim)
        alert = sf.alert(result, "003", "2026-12-01-003-1", f"{len(files)} settings files, {core.stamp(T0)}.")
        if alert:
            alerter.raise_(**alert)
        alerter.tick()
        mails = box.mails()
        if case.answer == c.NOTES:
            assert alert is None and mails == []                                           # a note is no mail
            return
        (m,) = mails                                                                       # 4. the mail arrived
        assert m["subject"] == f"{HEAD[case.answer]}: client 003"
        assert f"Reason {case.reason}. Run 2026-12-01-003-1." in m["body"] and f"Whose side:    {SIDE[case.side]}." in m["body"]
        whole = m["subject"] + m["body"] + (tmp_path / "outbox" / "alert-000001.json").read_text(encoding="utf-8")
        forbidden = [*MADE_UP_SECRETS, *as_received.THEIRS.values(), as_received.FAX_ADDRESS[0], "pdf-tools", "5f2c1d6e"]
        assert [w for w in forbidden if w in whole] == []                                  # 5. no password, no address and no value in the mail
    finally:
        box.stop()
        clock.use(None)


def test_S06_the_places_are_named_and_no_password_is_kept_anywhere(tmp_path):
    result = sf.check(write(tmp_path / "in", with_passwords()), as_received.STAND_INS)
    (issue,) = result.issues
    assert issue.local == ['Orders.xml: channel "Orders", the postprocessingScript', 'Reports.xml: channel "Reports", destination "to-home-b", the field <password>']
    assert "On this PC, delete Orders.xml, Reports.xml now." in issue.ask
    assert result.channels == {} and result.addresses == []
    assert not any(s in repr(result) for s in MADE_UP_SECRETS)
    # a name that points at a value kept elsewhere is not a password; neither is an empty field
    files = good()
    files["Reports.xml"] = files["Reports.xml"].replace("<serverMode>false</serverMode>", "<serverMode>false</serverMode><password>${db_password}</password><keyPassword></keyPassword>", 1)
    assert sf.check(write(tmp_path / "two", files), as_received.STAND_INS).answer == c.DONE
    # a password inside an address counts too
    files = good()
    files["Notices.xml"] = files["Notices.xml"].replace("<serverMode>false</serverMode>", f"<serverMode>false</serverMode><url>ftp://scans:{MADE_UP_SECRETS[0]}@files.homeb.example/in</url>", 1)
    r = sf.check(write(tmp_path / "three", files), as_received.STAND_INS)
    assert r.answer == c.NOT_USABLE and "1 place," in r.issues[0].text and MADE_UP_SECRETS[0] not in repr(r)


def test_every_address_is_listed_and_pointed_at_its_stand_in(tmp_path):
    result = sf.check(write(tmp_path / "in", as_received.build()), as_received.STAND_INS)
    got = {(a["channel"], a["address"]): a["stand_in"] for a in result.addresses}
    assert got == {("Orders", "schedule.xrayco.example:6700"): "endpoints:6700", ("Reports", "10.20.0.11:6711"): "endpoints:6711", ("Reports", "ehr.homed.example:6712"): "endpoints:6712",
                   ("Notices", "support.xrayco.example:6720"): "endpoints:6720", ("Fax copy", "fax.vendor.example:2575"): ""}
    loaded = {name: xml for name, xml in result.channels.values()}
    for name in ("Orders", "Reports", "Notices"):
        assert not re.search(r"\.example|10\.20\.0\.11", loaded[name]), name                 # no address of the client is left in what we load
        assert ET.fromstring(loaded[name]).findtext("exportData/metadata/enabled") == "true"
        hosts = {d.findtext("properties/remoteAddress") for d in ET.fromstring(loaded[name]).findall("destinationConnectors/connector")}
        assert hosts == {"endpoints"}
    fax = ET.fromstring(loaded["Fax copy"])
    assert fax.findtext("exportData/metadata/enabled") == "false"                            # switched off before the load
    assert list(result.stopped) == ["Fax copy"] and "no stand-in" in result.stopped["Fax copy"]
    (note,) = result.issues
    assert note.local == ['destination "to-fax-service": fax.vendor.example:2575'] and "fax.vendor" not in note.text
    # what we load for the three known channels is what the made-up client's channels are with our stand-ins in them
    ours = {name: xml for name, xml in client.build().values()}
    canon = lambda x: ET.tostring(ET.fromstring(x), encoding="unicode")  # noqa: E731
    assert all(canon(loaded[n]) == canon(ours[n]) for n in ("Orders", "Reports", "Notices"))


@pytest.mark.parametrize("what,edit,says", [
    ("a destination of a kind with no stand-in", lambda x: x.replace("<transportName>TCP Sender</transportName>", "<transportName>HTTP Sender</transportName>", 1), 'is a "HTTP Sender"'),
    ("a source that fetches", lambda x: x.replace("<transportName>TCP Listener</transportName>", "<transportName>File Reader</transportName>", 1), 'its source is a "File Reader"'),
    ("an address inside a script", lambda x: x.replace("<postprocessingScript>return;</postprocessingScript>", "<postprocessingScript>var u = 'https://hooks.vendor.example/in'; return;</postprocessingScript>"),
     "holds an address with no stand-in"),
    ("an IP address inside a script", lambda x: x.replace("<deployScript>return;</deployScript>", "<deployScript>var h = '203.0.113.9'; return;</deployScript>"), "holds an address with no stand-in"),
    ("a script that opens its own connection", lambda x: x.replace("<deployScript>return;</deployScript>", "<deployScript>var s = new java.net.Socket(host, 99); return;</deployScript>"),
     "opens its own connection"),
])
def test_a_channel_that_could_reach_out_another_way_is_switched_off_too(what, edit, says, tmp_path):
    files = good()
    files["Orders.xml"] = edit(files["Orders.xml"])
    assert files["Orders.xml"] != good()["Orders.xml"], what
    result = sf.check(write(tmp_path / "in", files), as_received.STAND_INS)
    assert result.answer == c.NOTES and list(result.stopped) == ["Orders"] and says in result.stopped["Orders"], result.stopped
    assert ET.fromstring(result.channels[client.ORDERS][1]).findtext("exportData/metadata/enabled") == "false"


def test_the_same_files_give_the_same_answer_every_time(tmp_path):
    shape = lambda r: (r.answer, [(i.reason, i.text, i.ask, i.local) for i in r.issues], r.channels, r.addresses)  # noqa: E731
    for case in c.SETTINGS_CASES:
        files = write(tmp_path / case.id, case_files(case.id))
        assert shape(sf.check(files, as_received.STAND_INS)) == shape(sf.check(files, as_received.STAND_INS))


def test_other_files_that_are_not_exports(tmp_path):
    for name, content in (("settings.zip", b"PK\x03\x04" + b"\x00" * 40), ("settings.pdf", b"%PDF-1.7 made up"), ("page.xml", "<html><body>Log in</body></html>"), ("list.xml", "<list></list>")):
        r = sf.check(write(tmp_path / name, {name: content}), {})
        assert (r.answer, r.issues[0].reason, r.side) == (c.NOT_USABLE, "SETTINGS-NOT-AN-EXPORT", sf.FILE), name
    r = sf.check(write(tmp_path / "many", {"all.xml": "<list>" + "".join(good().values()) + "</list>"}), as_received.STAND_INS)
    assert r.answer == c.DONE and len(r.channels) == 3        # several channels in one file are read too
