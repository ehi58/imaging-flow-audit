"""Round 3: the password of the test mail. Made-up data only. No real server: the stand-in mailbox on this PC.

Google shows an app password in four groups with spaces. Copied from a web page, the spaces can be hard
spaces. Before round 3 that ended in a UnicodeEncodeError, left "started" in the record, and every new
try was refused for 24 hours.
"""
from __future__ import annotations

import json
import smtplib
import sys
from datetime import datetime, timezone
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from lab.services.mailbox import Mailbox  # noqa: E402
from monitor import clock  # noqa: E402
from monitor.alerts import real_test  # noqa: E402

T0 = datetime(2026, 12, 27, 15, 0, tzinfo=timezone.utc)
LETTERS = "abcdefghijklmnop"                     # made up: 16 letters
FILLED = {"server": "smtp.gmail.com", "port": 465, "login": "sender@lab.test", "to": "owner@lab.test"}
SPACES = {"normal spaces": " ", "hard spaces": "\u00a0", "narrow hard spaces": "\u202f", "thin spaces": "\u2009", "tabs": "\t",
          "zero-width spaces": "\u200b", "wide spaces": "\u3000", "line ends": "\r\n"}


@pytest.fixture
def sim():
    s = clock.SimClock(T0)
    clock.use(s)
    yield s
    clock.use(None)


@pytest.fixture
def box(tmp_path):
    b = Mailbox(tmp_path / "mailbox")
    yield b
    b.stop()


class StandIn:
    def __init__(self, port, login=None):
        self.port, self.logins, self._login = port, [], login

    def __call__(self, settings):
        smtp = smtplib.SMTP("127.0.0.1", self.port, timeout=5)
        smtp.login = self._login or (lambda user, password: self.logins.append((user, password)))
        return smtp


def never(*a, **k):
    pytest.fail("the script went on to connect")


def record(outbox: Path) -> list[str]:
    p = outbox / real_test.RECORD
    return [json.loads(l)["result"] for l in p.read_text(encoding="utf-8").splitlines()] if p.exists() else []


def settings(tmp_path) -> dict:
    p = tmp_path / "real-mail.json"
    p.write_text(json.dumps(FILLED), encoding="utf-8")
    return real_test.load(p)


@pytest.mark.parametrize("kind", sorted(SPACES))
def test_every_kind_of_space_is_taken_out_of_the_password(kind, tmp_path, sim, box):
    s = settings(tmp_path)
    sp = SPACES[kind]
    pasted = sp + sp.join((LETTERS[0:4], LETTERS[4:8], LETTERS[8:12], LETTERS[12:16])) + sp
    stand_in = StandIn(box.port)
    assert real_test.send_one(s, real_test.the_mail(s, sim.real_now()), pasted, outbox=tmp_path / "outbox", connect=stand_in) == "sent"
    assert stand_in.logins == [(FILLED["login"], LETTERS)]
    assert record(tmp_path / "outbox") == ["started", "sent"]


@pytest.mark.parametrize("password, said", [("abcd efgh ijkl mno", "15"), ("abcd efgh ijkl mnop q", "17"), ("abcd\u00a0efgh", "8"), ("abcd efgh ijkl mn0p", "16 letters"),
                                            ("abcd-efgh-ijkl-mnop", "16 letters"), ("abcd efgh ijkl mn\u00f6p", "16 letters"), ("   \u00a0 ", "no password")])
def test_a_password_that_is_not_16_letters_is_refused_and_nothing_is_sent_or_written(password, said, tmp_path, sim, capsys):
    s = settings(tmp_path)
    with pytest.raises(real_test.Refused, match=said) as e:
        real_test.send_one(s, real_test.the_mail(s, sim.real_now()), password, outbox=tmp_path / "outbox", connect=never)
    assert record(tmp_path / "outbox") == []                 # no "started": a second try is allowed at once
    real_test.check_24_hours(tmp_path / "outbox", sim.real_now())
    shown = str(e.value) + "".join(capsys.readouterr())
    for part in password.split():
        assert len(part) < 4 or part not in shown            # the password is never printed


@pytest.mark.parametrize("error", [UnicodeEncodeError("ascii", "x\u00a0y", 1, 2, "ordinal not in range(128)"), ValueError("made up"), RuntimeError("made up"), TypeError("made up"), OSError("made up")])
def test_any_error_before_the_mail_is_handed_over_counts_as_not_sent(error, tmp_path, sim, box):
    s = settings(tmp_path)

    def login(user, password):
        raise error

    assert real_test.send_one(s, real_test.the_mail(s, sim.real_now()), LETTERS, outbox=tmp_path / "outbox", connect=StandIn(box.port, login)) == "not sent"
    assert record(tmp_path / "outbox") == ["started", "not sent"]
    real_test.check_24_hours(tmp_path / "outbox", sim.real_now())        # a second try is allowed
    assert box.mails() == []
    text = (tmp_path / "outbox" / real_test.RECORD).read_text(encoding="utf-8")
    assert type(error).__name__ in text and "made up" not in text and LETTERS not in text     # the kind of the error only


def test_an_error_while_connecting_counts_as_not_sent(tmp_path, sim):
    s = settings(tmp_path)

    def connect(settings):
        raise RuntimeError("made up")

    assert real_test.send_one(s, real_test.the_mail(s, sim.real_now()), LETTERS, outbox=tmp_path / "outbox", connect=connect) == "not sent"
    real_test.check_24_hours(tmp_path / "outbox", sim.real_now())


def test_an_error_after_the_mail_was_handed_over_is_not_known_and_blocks_a_second_try(tmp_path, sim, box):
    s = settings(tmp_path)

    def connect(settings):
        smtp = StandIn(box.port)(settings)
        smtp.send_message = lambda msg: (_ for _ in ()).throw(RuntimeError("made up"))
        return smtp

    assert real_test.send_one(s, real_test.the_mail(s, sim.real_now()), LETTERS, outbox=tmp_path / "outbox", connect=connect) == "not known"
    with pytest.raises(real_test.Refused):
        real_test.check_24_hours(tmp_path / "outbox", sim.real_now())


def test_the_command_shows_no_traceback_and_no_password_when_something_breaks(tmp_path, sim, monkeypatch, capsys):
    p = tmp_path / "real-mail.json"
    p.write_text(json.dumps(FILLED), encoding="utf-8")
    monkeypatch.setattr(real_test, "is_terminal", lambda: True)
    monkeypatch.setattr("builtins.input", lambda *a: "SEND")
    monkeypatch.setattr("getpass.getpass", lambda *a, **k: LETTERS)

    def broken(settings):
        raise RuntimeError(f"made up, with {LETTERS} in its text")

    monkeypatch.setattr(real_test, "tls_connect", broken)
    assert real_test.main(["--settings", str(p), "--outbox", str(tmp_path / "outbox")]) == 1
    out = "".join(capsys.readouterr())
    assert "Traceback" not in out and LETTERS not in out and "not sent" in out
    assert record(tmp_path / "outbox") == ["started", "not sent"]


def test_the_command_says_how_many_letters_it_got_and_can_be_run_again_at_once(tmp_path, sim, monkeypatch, capsys):
    p = tmp_path / "real-mail.json"
    p.write_text(json.dumps(FILLED), encoding="utf-8")
    monkeypatch.setattr(real_test, "is_terminal", lambda: True)
    monkeypatch.setattr("builtins.input", lambda *a: "SEND")
    monkeypatch.setattr("getpass.getpass", lambda *a, **k: "abcd\u00a0efgh\u00a0ijkl")
    monkeypatch.setattr(real_test, "tls_connect", never)
    assert real_test.main(["--settings", str(p), "--outbox", str(tmp_path / "outbox")]) == 2
    out = "".join(capsys.readouterr())
    assert "12" in out and "16 letters" in out and "Nothing was sent." in out and "abcd" not in out
    assert record(tmp_path / "outbox") == []
