"""Part 2: the alert and the mail. The plan is tests/bad_data/cases.py, written before the code.

Mails go to the lab's stand-in mailbox on this PC. No test sends a real mail: the mail code refuses
every other server and every address that does not end in .test, and the first tests here prove both.
"""
from __future__ import annotations

import errno
import hashlib
import json
import re
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))

from bad_data import cases as c  # noqa: E402
from bad_data import harness as h  # noqa: E402
from lab.services.mailbox import Mailbox  # noqa: E402
from monitor import clock  # noqa: E402
from monitor.alerts import core, mail, watchdog  # noqa: E402
from review import intake, run as review_run  # noqa: E402
from review.prices import PRICE_FILE  # noqa: E402

FIRST = h.SEEDS[0]
T0 = datetime(2026, 12, 1, 14, 12, tzinfo=timezone.utc)   # 9:12 AM in New York
LABELS = [label for label, _ in core.PARTS]
HEAD = {c.QUESTION: "A question first", c.NOT_USABLE: "Files not usable", c.OUR_SIDE: "Our side failed"}


@pytest.fixture
def box(tmp_path):
    b = Mailbox(tmp_path / "mailbox")
    yield b
    b.stop()


@pytest.fixture
def sim():
    s = clock.SimClock(T0)
    clock.use(s)
    yield s
    clock.use(None)


@pytest.fixture
def alerter(tmp_path, box, sim):
    return core.Alerter(tmp_path / "outbox", mail.sender_for(port=box.port), sim)


def pass_time(sim, seconds: float, *tickers) -> None:
    """Let time pass with the programs running: a tick every 30 seconds. A jump with no tick would be a PC that slept."""
    end = sim.real_now() + timedelta(seconds=seconds)
    while sim.real_now() < end:
        sim.advance(min(30, (end - sim.real_now()).total_seconds()))
        for t in tickers:
            t.tick()


def five_parts(body: str) -> dict:
    """The mail's five parts, in order, then the reason line."""
    lines = body.strip().splitlines()
    found = [l[:15].strip() for l in lines if l[:15].strip() in LABELS]
    assert found == LABELS, body
    return {l[:15].strip(): l[15:] for l in lines if l[:15].strip() in LABELS} | {"tail": next(l for l in lines if l.startswith("Reason "))}


# ---------------------------------------------------------------- no real mail (rule 4, and P2)

@pytest.mark.parametrize("host", ["smtp.gmail.com", "192.168.1.20", "10.0.0.5", "mail.lab.test", "0.0.0.0", "example.com"])
def test_the_mail_code_refuses_every_server_but_the_labs_own(host, monkeypatch):
    monkeypatch.setattr("smtplib.SMTP", lambda *a, **k: pytest.fail("a connection was opened"))
    with pytest.raises(mail.MailRefused):
        mail.send("subject", "body", host=host)
    with pytest.raises(mail.MailRefused):
        watchdog.own_sender(host=host)("subject", "body")


@pytest.mark.parametrize("address", ["owner@example.com", "someone@gmail.com", "owner@lab.test.com", "owner@lab.testing", "owner", "owner@lab.test@example.org"])
def test_the_mail_code_refuses_every_address_that_does_not_end_in_test(address, monkeypatch):
    monkeypatch.setattr("smtplib.SMTP", lambda *a, **k: pytest.fail("a connection was opened"))
    with pytest.raises(mail.MailRefused):
        mail.send("subject", "body", to=[address])
    with pytest.raises(mail.MailRefused):
        mail.send("subject", "body", to=[mail.OWNER, address])
    with pytest.raises(mail.MailRefused):
        mail.send("subject", "body", sender=address)
    with pytest.raises(mail.MailRefused):
        watchdog.own_sender(to=[address])("subject", "body")


def test_a_mail_to_the_stand_in_mailbox_goes_through(box):
    mail.send("A test", "Made-up words.", port=box.port)
    (m,) = box.mails()
    assert (m["subject"], m["to"], m["from"]) == ("A test", mail.OWNER, mail.SENDER) and "Made-up words." in m["body"]
    assert "A test" in (box.folder / "index.html").read_text(encoding="utf-8")


def test_only_two_files_can_send_mail_and_the_mailbox_listens_on_this_pc_only(tmp_path):
    """Since round 2 a third file holds mail code: the script for one real test mail, which only a person starts (tests/test_real_test_mail.py)."""
    senders = sorted(str(p.relative_to(ROOT)).replace("\\", "/") for folder in ("monitor", "lab", "src", "scripts") for p in (ROOT / folder).rglob("*.py") if "smtplib" in p.read_text(encoding="utf-8"))
    assert senders == ["monitor/alerts/mail.py", "monitor/alerts/real_test.py", "monitor/alerts/watchdog.py"]
    with pytest.raises(ValueError):
        Mailbox(tmp_path / "m", host="0.0.0.0")


# ---------------------------------------------------------------- every file case: the mail arrived, and it holds nothing that P2 forbids

MAILED = [pytest.param(case, seed, id=f"{case.id}-seed{n}") for case in c.FILE_CASES for n, seed in enumerate(h.SEEDS, 1)]


@pytest.mark.parametrize("case,seed", MAILED)
def test_a_file_case_sends_its_mail_or_none(case, seed, tmp_path, box, alerter):
    o, _ = h.run_case(case, seed, tmp_path, alerter)
    alerter.tick()
    mails = box.mails()
    if not case.mail:
        assert mails == [] and alerter.open_alerts() == []
        return
    assert len(mails) == 1
    m = mails[0]
    assert m["subject"].startswith(f"{HEAD[case.answer]}: client {h.CLIENT}, October 2026") or (case.id in ("F33", "F34") and m["subject"].startswith(f"{HEAD[case.answer]}: client {h.CLIENT}"))
    parts = five_parts(m["body"])
    assert parts["Whose side:"].startswith(case.side)
    assert re.fullmatch(rf"Reason [A-Z -]*\b{case.reason}\b[A-Z -]*\. Run {re.escape(o.run)}\. Alert \d{{6}}\. {re.escape(core.ALL_TIMES)}", parts["tail"])
    assert h.forbidden_in(m["subject"] + "\n" + m["body"], seed) == []
    (entry,) = alerter.open_alerts()
    assert entry["state"] == "delivered" and entry["count"] == 1
    assert h.forbidden_in((alerter.outbox / f"alert-{entry['id']}.json").read_text(encoding="utf-8"), seed) == []


def test_the_alert_is_in_the_outbox_before_the_mail_is_tried(tmp_path, sim):
    seen = []

    def send(subject, body):
        files = sorted(p.name for p in (tmp_path / "outbox").glob("alert-*.json"))
        seen.append([json.loads((tmp_path / "outbox" / f).read_text(encoding="utf-8"))["state"] for f in files])

    a = core.Alerter(tmp_path / "outbox", send, sim)
    case = next(k for k in c.FILE_CASES if k.id == "F22a")
    h.run_case(case, FIRST, tmp_path, a)
    assert json.loads(next((tmp_path / "outbox").glob("alert-*.json")).read_text(encoding="utf-8"))["state"] == "pending" and seen == []
    a.tick()
    assert seen == [["pending"]]


def test_the_cut_off_mail_reads_like_the_one_ehi_was_shown(tmp_path, box, alerter):
    case = next(k for k in c.FILE_CASES if k.id == "F22a")
    o, _ = h.run_case(case, FIRST, tmp_path, alerter)
    alerter.tick()
    (m,) = box.mails()
    assert m["subject"] == "Files not usable: client 003, October 2026"
    assert m["body"] == (
        "What came in:  7 data files and the cover sheet, December 1, 9:12 AM.\n"
        "What is wrong: claims.csv ends at row 179. The cover sheet says 359 rows.\n"
        "Whose side:    the file.\n"
        "What we did:   nothing was reviewed and no report was made. The files are kept as they came.\n"
        "What to do:    ask the client to export claims.csv again. A message you can send is in the run's folder.\n"
        "\n"
        f"Reason FILE-CUT-OFF. Run {o.run}. Alert 000001. Every time in this mail is New York time.\n")
    message = (o.folder / review_run.MESSAGE).read_text(encoding="utf-8")
    assert "Please export claims.csv again." in message and "claims.csv ends at row 179" in message


# ---------------------------------------------------------------- faults on our side

def fault_at(step, error):
    def fault(name):
        if name == step:
            raise error
    return fault


def tree(folder: Path) -> dict:
    return {str(p.relative_to(folder)): hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(folder.rglob("*")) if p.is_file()}


def good(tmp, alerter, **kw):
    return h.run_case(c.FILE_CASES[0], FIRST, tmp, alerter, **kw)[0]


def our_mail(box, case, n=-1):
    m = box.mails()[n]
    parts = five_parts(m["body"])
    assert m["subject"].startswith("Our side failed") and parts["Whose side:"].startswith(c.OURS)
    assert f"Reason {case.reason}." in parts["tail"]
    for word in case.says:
        assert word in m["body"], (word, m["body"])
    assert h.forbidden_in(m["subject"] + m["body"], FIRST) == []
    return m, parts


def fault_case(id_):
    return next(k for k in c.FAULT_CASES if k.id == id_)


def test_F32_a_code_that_is_not_in_our_price_list_goes_on_with_a_note(tmp_path, box, alerter):
    case = fault_case("F32")
    short = tmp_path / "prices.csv"
    short.write_text("\n".join(l for l in PRICE_FILE.read_text(encoding="utf-8").splitlines() if not l.startswith("71046")) + "\n", encoding="utf-8")
    o = good(tmp_path, alerter, price_file=short)
    alerter.tick()
    assert o.answer == c.NOTES and box.mails() == []
    (note,) = o.intake.issues
    assert note.reason == case.reason and note.side == case.side and all(s in note.text for s in case.says) and "71046" in note.text
    priced = {f.key: f for f in o.findings}
    assert len(o.findings) >= 40 and any(f.amount is None and f.amount_note == "No public price" for f in priced.values())
    assert (tmp_path / "report" / review_run.WORKBOOK_NAME).is_file()


@pytest.mark.parametrize("id_,make", [
    ("O01", lambda tmp: {"price_file": tmp / "no-such-prices.csv"}),
    ("O02", lambda tmp: {"fault": fault_at("make the workbook", OSError(errno.ENOSPC, "No space left on device"))}),
    ("O03", lambda tmp: {"fault": fault_at("put the report in place", PermissionError(13, "The process cannot access the file because it is being used by another process"))}),
])
def test_a_fault_on_our_side_makes_no_report_and_leaves_the_last_one_as_it_was(id_, make, tmp_path, box, alerter):
    case = fault_case(id_)
    first = good(tmp_path, alerter)
    assert first.answer == c.DONE
    before = tree(tmp_path / "report")
    o = good(tmp_path, alerter, **make(tmp_path))
    alerter.tick()
    assert (o.answer, o.side, o.reasons) == (case.answer, case.side, [case.reason])
    assert tree(tmp_path / "report") == before, "the last report changed"
    assert not [p for p in tmp_path.iterdir() if p.name.startswith(".report")], "something half-made was left behind"
    m, parts = our_mail(box, case)
    assert "The client has nothing to do." in parts["Whose side:"] and "The last report is unchanged." in parts["What we did:"]
    assert "All 7 data files passed the file check." in parts["What came in:"]
    assert json.loads((o.folder / "run.json").read_text(encoding="utf-8"))["answer"] == c.OUR_SIDE


@pytest.mark.skipif(sys.platform != "win32", reason="only Windows refuses to move a folder while a file in it is open")
def test_O03_the_last_workbook_is_really_open_in_another_program(tmp_path, box, alerter):
    case = fault_case("O03")
    good(tmp_path, alerter)
    before = tree(tmp_path / "report")
    with (tmp_path / "report" / review_run.WORKBOOK_NAME).open("rb"):
        o = good(tmp_path, alerter)
    alerter.tick()
    assert (o.answer, o.reasons) == (case.answer, [case.reason]) and tree(tmp_path / "report") == before
    our_mail(box, case)
    assert good(tmp_path, alerter).answer == c.DONE      # closed again: the next run goes through


def test_O05_one_check_with_a_bug_stops_the_run_and_names_the_check(tmp_path, box, alerter, monkeypatch):
    case = fault_case("O05")
    from review.checks import e17_never_billed
    monkeypatch.setattr(e17_never_billed, "run", lambda *a: 1 / 0)
    o = good(tmp_path, alerter)
    alerter.tick()
    assert (o.answer, o.side, o.reasons) == (case.answer, case.side, [case.reason]) and not (tmp_path / "report").exists()
    m, parts = our_mail(box, case)
    assert "The check E17 stopped with an error." in parts["What is wrong:"]


def test_O11_an_error_nobody_planned_for_is_our_side_and_never_the_clients(tmp_path, box, alerter, monkeypatch):
    case = fault_case("O11")
    monkeypatch.setattr(intake, "check", lambda *a, **k: [][1])
    o = good(tmp_path, alerter)
    alerter.tick()
    assert (o.answer, o.side, o.reasons) == (case.answer, case.side, [case.reason]) and not (tmp_path / "report").exists()
    our_mail(box, case)


KILL = """
import os, sys
sys.path.insert(0, {tests!r})
from pathlib import Path
from bad_data import cases as c, harness as h
def fault(step):
    if step == "make the summary":
        os._exit(9)       # the program dies here, as in a power cut: no clean-up runs
h.run_case(c.FILE_CASES[0], h.SEEDS[0], Path({tmp!r}), fault=fault)
"""


def test_O04_a_run_that_was_killed_halfway_is_found_at_the_next_start(tmp_path, box, alerter):
    case = fault_case("O04")
    good(tmp_path, alerter)
    before = tree(tmp_path / "report")
    done = subprocess.run([sys.executable, "-c", KILL.format(tests=str(ROOT / "tests"), tmp=str(tmp_path))], capture_output=True, text=True)
    assert done.returncode == 9, done.stderr
    half = [p for p in tmp_path.iterdir() if p.name.startswith(".report.tmp-")]
    assert half and (half[0] / review_run.WORKBOOK_NAME).is_file() and not (half[0] / review_run.SUMMARY_NAME).exists()   # the new workbook, and no summary
    assert tree(tmp_path / "report") == before                                                                             # it never stood beside the old summary
    found = review_run.recover(tmp_path / "state", alerter, h.NOW)
    alerter.tick()
    assert [(o.answer, o.side, o.reasons) for o in found] == [(case.answer, case.side, [case.reason])]
    assert not [p for p in tmp_path.iterdir() if p.name.startswith(".report")] and tree(tmp_path / "report") == before
    m, parts = our_mail(box, case)
    assert 'cut off at the step "make the summary"' in parts["What is wrong:"]
    assert review_run.recover(tmp_path / "state", alerter, h.NOW) == []     # reported once


# ---------------------------------------------------------------- how the mail behaves

def test_O07_the_mail_server_is_down_tries_again_after_1_5_and_15_minutes_then_the_watchdog_says_so(tmp_path, box, sim):
    case = fault_case("O07")
    tries = []

    def down(subject, body):
        tries.append(sim.real_now())
        raise ConnectionRefusedError("the mail server is down")

    a = core.Alerter(tmp_path / "outbox", down, sim)
    dog = watchdog.Watchdog(tmp_path / "outbox", watchdog.own_sender(port=box.port), sim)
    h.run_case(next(k for k in c.FILE_CASES if k.id == "F01"), FIRST, tmp_path, a)
    for _ in range(25 * 60):
        a.tick()
        dog.tick()
        sim.advance(1)
    assert [round((t - tries[0]).total_seconds()) for t in tries] == [0, 60, 360, 1260]     # at once, then after 1, 5 and 15 minutes
    (entry,) = a.open_alerts()
    assert entry["state"] == "not delivered" and entry["attempts"] == 4
    mails = box.mails()
    assert len(mails) == 1 and mails[0]["from"] == mail.WATCHDOG_SENDER
    parts = five_parts(mails[0]["body"])
    assert f"Reason {case.reason}." in parts["tail"] and "FILE-MISSING" in parts["What is wrong:"] and parts["Whose side:"].startswith(c.OURS)
    assert h.forbidden_in(mails[0]["body"], FIRST) == []


def test_a_mail_server_that_comes_back_gets_the_mail_on_the_next_try(tmp_path, box, sim):
    state = {"up": False}
    real = mail.sender_for(port=box.port)

    def flaky(subject, body):
        if not state["up"]:
            raise ConnectionRefusedError
        real(subject, body)

    a = core.Alerter(tmp_path / "outbox", flaky, sim)
    a.ours("DISK-FULL", "the disk is full.", "free some space.")
    a.tick()
    sim.advance(30)
    state["up"] = True
    a.tick()
    assert box.mails() == []          # the next try is due after one minute, not before
    sim.advance(31)
    a.tick()
    assert len(box.mails()) == 1 and a.open_alerts()[0]["state"] == "delivered"


def test_the_same_reason_for_the_same_client_within_an_hour_is_one_mail_with_a_count(tmp_path, box, alerter, sim):
    for n in range(1000):
        alerter.raise_(hold=10, answer="message", subject="Messages need a look", client="003", period="", came_in="messages from the client's system.", wrong="a message was refused: it is not an HL7 message.",
                       side="the client's system.", did="we refused it and counted it.", todo="ask the client what their system sent.", reason="MESSAGE-REFUSED", run="", scope="messages")
        if n % 100 == 0:
            alerter.tick()
    assert box.mails() == []           # held for ten seconds, so that a burst is one mail
    pass_time(sim, 11, alerter)
    (m,) = box.mails()
    assert "How often:     1,000 times since December 1, 9:12 AM. This is one mail for all of them." in m["body"]
    pass_time(sim, 1800, alerter)
    alerter.raise_(answer="message", subject="Messages need a look", client="003", period="", came_in="x", wrong="x", side="x", did="x", todo="x", reason="MESSAGE-REFUSED", run="")
    alerter.raise_(answer="message", subject="Messages need a look", client="004", period="", came_in="x", wrong="x", side="x", did="x", todo="x", reason="MESSAGE-REFUSED", run="")
    alerter.tick()
    assert len(box.mails()) == 2 and "client 004" in box.mails()[1]["subject"]     # the same client: counted; another client: its own mail
    assert sorted(e["count"] for e in alerter.open_alerts()) == [1, 1001]
    pass_time(sim, 1801, alerter)       # more than an hour after the first
    alerter.raise_(answer="message", subject="Messages need a look", client="003", period="", came_in="x", wrong="x", side="x", did="x", todo="x", reason="MESSAGE-REFUSED", run="")
    alerter.tick()
    assert len(box.mails()) == 3


def test_when_the_problem_is_gone_one_mail_says_so(tmp_path, box, alerter):
    bad = next(k for k in c.FILE_CASES if k.id == "F22a")
    h.run_case(bad, FIRST, tmp_path / "a", alerter)
    h.run_case(next(k for k in c.FILE_CASES if k.id == "F01"), FIRST, tmp_path / "b", alerter)
    alerter.tick()
    assert len(box.mails()) == 2 and len(alerter.open_alerts()) == 2
    good(tmp_path / "c", alerter)
    alerter.tick()
    mails = box.mails()
    assert len(mails) == 3 and mails[2]["subject"] == "Solved: client 003, October 2026"
    assert "2 alerts are closed" in mails[2]["body"] and "Reason FILE-CUT-OFF FILE-MISSING." in mails[2]["body"]
    assert alerter.open_alerts() == []
    good(tmp_path / "d", alerter)
    alerter.tick()
    assert len(box.mails()) == 3       # said once


def test_once_a_day_one_mail_says_how_the_day_went_also_on_a_quiet_day(tmp_path, box, alerter, sim):
    good(tmp_path / "a", alerter)
    h.run_case(next(k for k in c.FILE_CASES if k.id == "F22a"), FIRST, tmp_path / "b", alerter)
    alerter.count("messages", "stored", 40)
    alerter.count("messages", "not watched", 2)
    alerter.tick()
    assert len(box.mails()) == 1                                   # the alert; the daily mail waits for its time
    pass_time(sim, (datetime(2026, 12, 2, 11, 59, 59, tzinfo=timezone.utc) - sim.real_now()).total_seconds(), alerter)     # to 6:59:59 AM in New York
    assert len(box.mails()) == 1
    pass_time(sim, 2, alerter)
    day = box.mails()[1]
    assert day["subject"].startswith("The day up to 07:00 on December 2")
    assert all(s in day["body"] for s in ("runs: done: 1", "runs: files not usable: 1", "messages: stored: 40", "messages: not watched: 2", "1 alert is open: FILE-CUT-OFF."))
    assert h.forbidden_in(day["body"], FIRST) == []
    pass_time(sim, 3600, alerter)
    assert len(box.mails()) == 2                                   # once a day
    pass_time(sim, 24 * 3600, alerter)
    quiet = box.mails()[2]
    assert quiet["subject"].startswith("The day up to 07:00 on December 3") and "Nothing came in." in quiet["body"] and "1 alert is open" in quiet["body"]


def test_O10_the_main_program_stops_and_the_watchdog_says_so_after_two_missing_signs(tmp_path, box, alerter, sim):
    case = fault_case("O10")
    dog = watchdog.Watchdog(tmp_path / "outbox", watchdog.own_sender(port=box.port), sim)
    for _ in range(300):
        alerter.tick()
        dog.tick()
        sim.advance(1)
    assert box.mails() == []
    stopped = sim.real_now()
    for second in range(1, 200):                 # the main program is gone; only the watchdog ticks
        sim.advance(1)
        dog.tick()
        if box.mails():
            break
    last_sign = datetime.fromisoformat(json.loads((tmp_path / "outbox" / core.SIGN).read_text())["at"])
    assert 120 < (sim.real_now() - last_sign).total_seconds() <= 136, "the mail must come after two missing signs of life"
    (m,) = box.mails()
    parts = five_parts(m["body"])
    assert m["from"] == mail.WATCHDOG_SENDER and f"Reason {case.reason}." in parts["tail"] and parts["Whose side:"].startswith(case.side)
    for _ in range(120):
        sim.advance(1)
        dog.tick()
    assert len(box.mails()) == 1                 # said once
    alerter.tick()                               # the main program is back
    dog.tick()
    alerter.tick()
    subjects = [m["subject"] for m in box.mails()]
    assert any(s.startswith("Solved") for s in subjects)                       # the watchdog says the sign is back
    assert any("NOBODY-WATCHED" in m["body"] for m in box.mails())             # and the main program says from when to when it was away
    assert stopped < sim.real_now()


def test_O08_the_watchdog_stops_and_the_main_program_says_so(tmp_path, box, alerter, sim):
    case = fault_case("O08")
    dog = watchdog.Watchdog(tmp_path / "outbox", watchdog.own_sender(port=box.port), sim)
    for _ in range(200):
        alerter.tick()
        dog.tick()
        sim.advance(1)
    for _ in range(140):                         # the watchdog is gone
        alerter.tick()
        sim.advance(1)
    (m,) = box.mails()
    parts = five_parts(m["body"])
    assert f"Reason {case.reason}." in parts["tail"] and parts["Whose side:"].startswith(case.side) and m["from"] == mail.SENDER
    for _ in range(300):
        alerter.tick()
        sim.advance(1)
    assert len(box.mails()) == 1                 # said once
    dog.tick()
    alerter.tick()
    alerter.tick()
    assert box.mails()[-1]["subject"].startswith("Solved") and "WATCHDOG-STOPPED" in box.mails()[-1]["body"]


def test_O09_the_pc_slept_and_the_next_tick_says_from_when_to_when_nobody_watched(tmp_path, box, sim):
    case = fault_case("O09")
    a = core.Alerter(tmp_path / "outbox", mail.sender_for(port=box.port), sim)
    for _ in range(90):
        a.tick()
        sim.advance(1)
    sim.set(datetime(2026, 12, 2, 13, 30, tzinfo=timezone.utc))          # asleep from 9:13 AM to 8:30 AM the next day
    a = core.Alerter(tmp_path / "outbox", mail.sender_for(port=box.port), sim)   # a fresh start reads the same outbox
    a.tick()
    a.tick()
    mails = box.mails()
    watched = next(m for m in mails if case.reason in m["body"])
    parts = five_parts(watched["body"])
    assert "nobody was watching from December 1, 9:13 AM to December 2, 8:30 AM." in parts["What is wrong:"] and parts["Whose side:"].startswith(case.side)
    # Everything that came due in that time is looked at: the daily mail of 7:00 AM was missed, and it comes now.
    assert any(m["subject"].startswith("The day up to 07:00 on December 2") for m in mails)
    sim.advance(60)
    a.tick()
    assert len(box.mails()) == len(mails)        # said once


def test_raising_an_alert_never_waits_for_the_mail_server(tmp_path, sim):
    hung = Mailbox(tmp_path / "hung", hang=True)
    try:
        a = core.Alerter(tmp_path / "outbox", mail.sender_for(port=hung.port, timeout=0.5), sim)
        import time as real_time
        start = real_time.perf_counter()
        for _ in range(200):
            a.ours("DATABASE-DOWN", "the database is down.", "start the database.", hold=10)
        assert real_time.perf_counter() - start < 2.0
        assert a.open_alerts()[0]["count"] == 200
    finally:
        hung.stop()
