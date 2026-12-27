"""The script for one real test mail. Written before the code. No test here sends a real mail.

Every refusal is tested with no connection opened: a test fails if any socket is made.
The sending itself is tested against the lab's stand-in mailbox on this PC only.
"""
from __future__ import annotations

import json
import re
import socket
import ssl
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))

from lab.services.mailbox import Mailbox  # noqa: E402
from monitor import clock  # noqa: E402
from monitor.alerts import core, mail, real_test  # noqa: E402

T0 = datetime(2026, 12, 26, 15, 0, tzinfo=timezone.utc)
PASSWORD = "madeupapppasswrd"            # made up: 16 letters, as an app password has
FILLED = {"server": "smtp.gmail.com", "port": 465, "login": "sender@lab.test", "to": "owner@lab.test"}


@pytest.fixture
def sim():
    s = clock.SimClock(T0)
    clock.use(s)
    yield s
    clock.use(None)


@pytest.fixture
def no_connection(monkeypatch):
    """Any try to open a connection fails the test."""
    def refuse(*a, **k):
        pytest.fail("a connection was opened")
    monkeypatch.setattr(socket, "create_connection", refuse)
    monkeypatch.setattr(socket.socket, "connect", refuse)
    monkeypatch.setattr("smtplib.SMTP_SSL", refuse)
    monkeypatch.setattr("smtplib.SMTP", refuse)
    return refuse


def settings_file(tmp_path, **change) -> Path:
    p = tmp_path / "real-mail.json"
    p.write_text(json.dumps({**FILLED, **change}), encoding="utf-8")
    return p


def never(*a, **k):
    pytest.fail("the script went on to connect")


# ---------------------------------------------------------------- who may use it

def test_no_other_program_names_the_script():
    """The alert service, the watchdog and the review hold no line that could import it."""
    hits = []
    for folder in ("monitor", "src", "lab", "scripts", "audit", "tools"):
        for p in (ROOT / folder).rglob("*.py") if (ROOT / folder).is_dir() else []:
            if p.name == "real_test.py":
                continue
            # A line of code that names it. The package's own description may say that the script exists.
            code = [l for l in p.read_text(encoding="utf-8", errors="replace").splitlines() if re.search(r"^\s*(from|import)\b.*real_test|import_module\(.*real_test|__import__\(.*real_test|runpy.*real_test|-m.*real_test", l)]
            if code:
                hits.append(str(p.relative_to(ROOT)))
    assert hits == []


@pytest.mark.parametrize("importer", ["monitor.alerts.service", "monitor.alerts.watchdog", "monitor.alerts.core", "monitor.alerts.mail", "monitor.alerts.close", "review.run", "review.intake", "review.answer",
                                      "monitor.listener", "lab.services.mailbox"])
def test_the_script_refuses_to_be_imported_by_our_other_programs(importer, monkeypatch):
    """As in a program of ours that has just started: the script is not loaded yet."""
    import monitor.alerts
    monkeypatch.delitem(sys.modules, "monitor.alerts.real_test", raising=False)
    monkeypatch.delattr(monitor.alerts, "real_test", raising=False)
    with pytest.raises(ImportError, match="only a person starts it"):
        exec("import monitor.alerts.real_test", {"__name__": importer})
    monkeypatch.delitem(sys.modules, "monitor.alerts.real_test", raising=False)
    monkeypatch.delattr(monitor.alerts, "real_test", raising=False)
    with pytest.raises(ImportError, match="only a person starts it"):
        exec("def f():\n    from monitor.alerts import real_test\nf()", {"__name__": importer})


@pytest.mark.parametrize("program", ["monitor.alerts.service", "monitor.alerts.watchdog", "review.run", "monitor.alerts.core", "monitor.alerts.close"])
def test_our_programs_run_without_loading_the_script(program):
    code = f"import sys; sys.path[:0] = [{str(ROOT)!r}, {str(ROOT / 'src')!r}]; import {program}; print('monitor.alerts.real_test' in sys.modules)"
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, cwd=str(ROOT))
    assert out.returncode == 0 and out.stdout.split()[0] == "False", out.stdout + out.stderr


def test_the_two_refusals_of_the_alert_mail_code_stay_as_they_are(no_connection):
    with pytest.raises(mail.MailRefused):
        mail.send("subject", "body", host="smtp.gmail.com")
    with pytest.raises(mail.MailRefused):
        mail.send("subject", "body", to=["someone@gmail.com"])
    assert mail.LAB_SERVERS == ("127.0.0.1", "localhost", "::1")


def test_no_address_and_no_private_path_stand_in_the_script():
    text = (ROOT / "monitor" / "alerts" / "real_test.py").read_text(encoding="utf-8")
    assert "@" not in text and "Documents" not in text and "Users" not in text


# ---------------------------------------------------------------- refusals, with no connection opened

def test_it_refuses_settings_that_still_hold_the_word_address(tmp_path, sim, no_connection):
    for change in ({"login": "ADDRESS"}, {"to": "ADDRESS"}, {"login": "ADDRESS", "to": "ADDRESS"}):
        with pytest.raises(real_test.Refused, match="fill in"):
            real_test.load(settings_file(tmp_path, **change))


@pytest.mark.parametrize("change", [{"port": 25}, {"port": 587}, {"port": "465"}, {"server": ""}, {"to": "no-at-sign"}, {"to": "a@b.test, c@d.test"}, {"to": ["a@b.test"]}, {"login": ""}])
def test_it_refuses_settings_that_are_not_one_server_port_465_and_one_address(tmp_path, change, no_connection):
    with pytest.raises(real_test.Refused):
        real_test.load(settings_file(tmp_path, **change))


def test_it_refuses_a_settings_file_inside_the_repo(no_connection):
    inside = ROOT / "lab" / "outbox" / "real-mail.json"
    with pytest.raises(real_test.Refused, match="outside the repo"):
        real_test.load(inside)


def test_it_refuses_any_other_address(tmp_path, sim, no_connection):
    s = real_test.load(settings_file(tmp_path))
    m = real_test.the_mail(s, sim.real_now())
    for other in ("someone@example.com", "owner@lab.test.example.com", "OWNER@lab.test ", "", "owner@lab.test, someone@example.com"):
        with pytest.raises(real_test.Refused, match="one allowed address"):
            real_test.send_one(s, {**m, "to": other}, PASSWORD, outbox=tmp_path / "outbox", connect=never)
    assert not (tmp_path / "outbox" / real_test.RECORD).exists()


@pytest.mark.parametrize("change", [{"subject": "Files not usable: client 003"}, {"body": "What came in:  7 data files.\n"}, {"subject": "[MADE-UP TEST] x", "body": "no mark"}, {"subject": "x", "body": real_test.MARK}])
def test_it_refuses_a_mail_that_is_not_marked_as_made_up(tmp_path, sim, change, no_connection):
    s = real_test.load(settings_file(tmp_path))
    m = {**real_test.the_mail(s, sim.real_now()), **change}
    with pytest.raises(real_test.Refused, match="made up"):
        real_test.send_one(s, m, PASSWORD, outbox=tmp_path / "outbox", connect=never)
    assert not (tmp_path / "outbox" / real_test.RECORD).exists()


@pytest.mark.parametrize("earlier, hours, refused", [("sent", 1, True), ("sent", 23.9, True), ("sent", 24.1, False), ("not known", 2, True), ("started", 2, True), ("not sent", 0.1, False)])
def test_it_refuses_a_second_mail_within_24_hours(tmp_path, sim, earlier, hours, refused, no_connection):
    outbox = tmp_path / "outbox"
    outbox.mkdir()
    (outbox / real_test.RECORD).write_text(json.dumps({"at": (sim.real_now() - timedelta(hours=hours)).isoformat(), "result": earlier}) + "\n", encoding="utf-8")
    s = real_test.load(settings_file(tmp_path))
    if refused:
        with pytest.raises(real_test.Refused, match="24 hours"):
            real_test.send_one(s, real_test.the_mail(s, sim.real_now()), PASSWORD, outbox=outbox, connect=never)
    else:
        real_test.check_24_hours(outbox, sim.real_now())


def test_it_refuses_an_empty_password(tmp_path, sim, no_connection):
    s = real_test.load(settings_file(tmp_path))
    with pytest.raises(real_test.Refused, match="password"):
        real_test.send_one(s, real_test.the_mail(s, sim.real_now()), "", outbox=tmp_path / "outbox", connect=never)


def test_it_needs_a_real_terminal(tmp_path, sim, no_connection, capsys, monkeypatch):
    """Under a test, a pipe or another program there is no terminal: it shows nothing more and asks for nothing."""
    monkeypatch.setattr("getpass.getpass", lambda *a, **k: pytest.fail("it asked for the password"))
    monkeypatch.setattr("builtins.input", lambda *a, **k: pytest.fail("it asked a question"))
    assert real_test.main(["--settings", str(settings_file(tmp_path)), "--outbox", str(tmp_path / "outbox")]) == 2
    assert "needs a real terminal" in capsys.readouterr().out
    piped = subprocess.run([sys.executable, "-m", "monitor.alerts.real_test", "--settings", str(settings_file(tmp_path)), "--outbox", str(tmp_path / "outbox")],
                           capture_output=True, text=True, cwd=str(ROOT), stdin=subprocess.DEVNULL)
    assert piped.returncode == 2 and "needs a real terminal" in piped.stdout
    assert not (tmp_path / "outbox" / real_test.RECORD).exists()


def as_terminal(monkeypatch):
    monkeypatch.setattr(real_test, "is_terminal", lambda: True)


def test_it_shows_the_whole_mail_first_and_stops_when_the_person_does_not_type_send(tmp_path, sim, no_connection, capsys, monkeypatch):
    as_terminal(monkeypatch)
    monkeypatch.setattr("builtins.input", lambda *a, **k: "no")
    monkeypatch.setattr("getpass.getpass", lambda *a, **k: pytest.fail("it asked for the password before the person said SEND"))
    assert real_test.main(["--settings", str(settings_file(tmp_path)), "--outbox", str(tmp_path / "outbox")]) == 2
    out = capsys.readouterr().out
    s = real_test.load(settings_file(tmp_path))
    m = real_test.the_mail(s, sim.real_now())
    assert m["subject"] in out and m["body"] in out and "smtp.gmail.com" in out and "465" in out and FILLED["to"] in out
    assert "Nothing was sent." in out and not (tmp_path / "outbox" / real_test.RECORD).exists()


def test_the_command_has_no_way_to_name_an_address_a_server_or_a_password(tmp_path, capsys):
    for extra in (["--to", "someone@example.com"], ["--server", "example.com"], ["--password", "x"], ["--port", "25"], ["--force"], ["--yes"]):
        with pytest.raises(SystemExit):
            real_test.main(["--settings", str(settings_file(tmp_path)), *extra])
    capsys.readouterr()


# ---------------------------------------------------------------- the mail itself

def test_the_mail_is_marked_as_made_up_and_holds_nothing_real(tmp_path, sim):
    s = real_test.load(settings_file(tmp_path))
    m = real_test.the_mail(s, sim.real_now())
    assert m["subject"].startswith("[MADE-UP TEST] ") and m["body"].startswith(real_test.MARK) and m["to"] == FILLED["to"] and m["from"] == FILLED["login"]
    assert [l[:15].strip() for l in m["body"].splitlines() if l[:15].strip() in [p[0] for p in core.PARTS]] == [p[0] for p in core.PARTS]
    assert "client 000" in m["subject"] and core.ALL_TIMES in m["body"]


def test_the_default_way_to_connect_uses_tls_and_checks_the_certificate(tmp_path, monkeypatch):
    seen = {}

    def fake(host, port, context=None, timeout=None):
        seen.update(host=host, port=port, context=context, timeout=timeout)
        raise OSError("stopped by the test before any connection")

    monkeypatch.setattr("smtplib.SMTP_SSL", fake)
    with pytest.raises(OSError):
        real_test.tls_connect(real_test.load(settings_file(tmp_path)))
    assert (seen["host"], seen["port"]) == ("smtp.gmail.com", 465) and seen["timeout"]
    assert seen["context"].verify_mode == ssl.CERT_REQUIRED and seen["context"].check_hostname is True
    assert seen["context"].minimum_version >= ssl.TLSVersion.TLSv1_2
    text = (ROOT / "monitor" / "alerts" / "real_test.py").read_text(encoding="utf-8")
    assert "CERT_NONE" not in text and "check_hostname = False" not in text and "_create_unverified_context" not in text and "starttls" not in text.lower()


# ---------------------------------------------------------------- the sending, against the stand-in mailbox only

class StandIn:
    """Connects to the lab's stand-in mailbox on this PC. It takes the login as a real server would and keeps what it was given."""

    def __init__(self, port):
        self.port, self.logins = port, []

    def __call__(self, settings):
        import smtplib
        smtp = smtplib.SMTP("127.0.0.1", self.port, timeout=5)
        smtp.login = lambda user, password: self.logins.append((user, password))
        return smtp


@pytest.fixture
def box(tmp_path):
    b = Mailbox(tmp_path / "mailbox")
    yield b
    b.stop()


def test_it_sends_one_mail_and_writes_the_time_and_the_result_into_the_outbox(tmp_path, sim, box, capsys):
    s = real_test.load(settings_file(tmp_path))
    m = real_test.the_mail(s, sim.real_now())
    stand_in = StandIn(box.port)
    assert real_test.send_one(s, m, PASSWORD, outbox=tmp_path / "outbox", connect=stand_in) == "sent"
    (got,) = box.mails()
    assert (got["subject"], got["to"], got["from"]) == (m["subject"], FILLED["to"], FILLED["login"]) and got["body"].startswith(real_test.MARK)
    assert stand_in.logins == [(FILLED["login"], PASSWORD)]
    lines = [json.loads(l) for l in (tmp_path / "outbox" / real_test.RECORD).read_text(encoding="utf-8").splitlines()]
    assert [l["result"] for l in lines] == ["started", "sent"] and lines[-1]["at"] == sim.real_now().isoformat() and lines[-1]["server"] == "smtp.gmail.com"
    # The password and the address are nowhere on disk and nowhere on the screen.
    everything = "".join(p.read_text(encoding="utf-8", errors="replace") for p in (tmp_path / "outbox").rglob("*") if p.is_file()) + capsys.readouterr().out
    assert PASSWORD not in everything and FILLED["to"] not in everything and FILLED["login"] not in everything
    # A second one is refused, with no connection.
    with pytest.raises(real_test.Refused, match="24 hours"):
        real_test.send_one(s, m, PASSWORD, outbox=tmp_path / "outbox", connect=never)
    assert len(box.mails()) == 1
    sim.advance(24 * 3600 + 60)
    real_test.check_24_hours(tmp_path / "outbox", sim.real_now())


def test_a_login_that_fails_is_written_down_as_not_sent_and_shows_no_password(tmp_path, sim, box, capsys):
    import smtplib

    def connect(settings):
        smtp = smtplib.SMTP("127.0.0.1", box.port, timeout=5)

        def login(user, password):
            raise smtplib.SMTPAuthenticationError(535, f"bad credentials for {user} {password}".encode())
        smtp.login = login
        return smtp

    s = real_test.load(settings_file(tmp_path))
    assert real_test.send_one(s, real_test.the_mail(s, sim.real_now()), PASSWORD, outbox=tmp_path / "outbox", connect=connect) == "not sent"
    assert box.mails() == []
    text = (tmp_path / "outbox" / real_test.RECORD).read_text(encoding="utf-8") + capsys.readouterr().out
    assert '"result": "not sent"' in text and "SMTPAuthenticationError" in text and PASSWORD not in text and FILLED["login"] not in text
    real_test.check_24_hours(tmp_path / "outbox", sim.real_now())      # nothing went out, so the one mail is still to send


def test_the_whole_command_against_the_stand_in_mailbox(tmp_path, sim, box, capsys, monkeypatch):
    as_terminal(monkeypatch)
    asked = []
    monkeypatch.setattr("builtins.input", lambda prompt="": (asked.append(prompt), "SEND")[1])
    monkeypatch.setattr("getpass.getpass", lambda prompt="": (asked.append(prompt), PASSWORD)[1])
    stand_in = StandIn(box.port)
    monkeypatch.setattr(real_test, "tls_connect", stand_in)
    args = ["--settings", str(settings_file(tmp_path)), "--outbox", str(tmp_path / "outbox")]
    assert real_test.main(args) == 0
    out = capsys.readouterr().out
    assert len(box.mails()) == 1 and "The mail was sent." in out and PASSWORD not in out and len(asked) == 2
    assert out.index(real_test.MARK) < out.index("The mail was sent.")
    assert real_test.main(args) == 2
    assert "24 hours" in capsys.readouterr().out and len(box.mails()) == 1 and len(asked) == 2, "it asked again though a second mail is refused"
