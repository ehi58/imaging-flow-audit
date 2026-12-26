"""Round 2 of the alerts. Written before the code. Made-up data only.

1. A killed run is reported by the alert service after two minutes without a sign of life.
2. A locked client file is named in the mail.
3. An alert can be closed by hand, with a name and a reason.
4. Clearer words in the mails.
5. Every time in a mail is New York time.

Mails go to the lab's stand-in mailbox on this PC only.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time as time_mod
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))

from bad_data import cases as c  # noqa: E402
from bad_data import harness as h  # noqa: E402
from lab.services.mailbox import Mailbox  # noqa: E402
from monitor import clock  # noqa: E402
from monitor.alerts import close, core, mail, watchdog  # noqa: E402
from review import intake, run as review_run  # noqa: E402

FIRST = h.SEEDS[0]
T0 = datetime(2026, 12, 1, 14, 12, tzinfo=timezone.utc)   # 9:12 AM in New York
GOOD = c.FILE_CASES[0]


class Killed(BaseException):
    """Stands in for a process that is killed: nothing in the run can catch it."""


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
    end = sim.real_now() + timedelta(seconds=seconds)
    while sim.real_now() < end:
        sim.advance(min(30, (end - sim.real_now()).total_seconds()))
        for t in tickers:
            t.tick()


def killed_run(tmp_path, alerter, sim, at_step="make the workbook"):
    def fault(step):
        if step == at_step:
            raise Killed()
    with pytest.raises(Killed):
        h.run_case(GOOD, FIRST, tmp_path, alerter, now=sim.real_now(), fault=fault)
    (folder,) = (tmp_path / "state" / "runs").iterdir()
    return folder


# ---------------------------------------------------------------- 1. a killed run

def test_a_run_writes_its_process_number_and_a_sign_of_life_into_its_folder(tmp_path, alerter, sim):
    folder = killed_run(tmp_path, alerter, sim)
    sign = json.loads((folder / review_run.ALIVE).read_text(encoding="utf-8"))
    assert sign["pid"] == os.getpid() and sign["step"] == "make the workbook" and datetime.fromisoformat(sign["at"]) == sim.real_now()
    assert json.loads((folder / "run.json").read_text(encoding="utf-8"))["state"] == "running"


def test_the_sign_of_life_is_renewed_while_a_step_takes_long(tmp_path):
    seen = []

    def fault(step):
        if step == "run the checks":
            mine = next((tmp_path / "state" / "runs").iterdir())
            first = json.loads((mine / review_run.ALIVE).read_text(encoding="utf-8"))["at"]
            end = time_mod.monotonic() + 5
            while time_mod.monotonic() < end:
                try:
                    now = json.loads((mine / review_run.ALIVE).read_text(encoding="utf-8"))["at"]
                except (OSError, ValueError):
                    continue
                if now != first:
                    seen.append((first, now))
                    return
                time_mod.sleep(0.02)

    ticks = iter(range(10_000))
    o, _ = h.run_case(GOOD, FIRST, tmp_path, fault=fault, alive=lambda: T0 + timedelta(seconds=next(ticks)), alive_every=0.05)
    assert o.answer == c.DONE and seen, "the sign of life stood still during a long step"


def test_the_run_tells_the_alert_service_at_once_where_its_runs_are(tmp_path, alerter, sim):
    killed_run(tmp_path, alerter, sim)
    assert [Path(p) for p in json.loads((tmp_path / "outbox" / core.RUNS_FOLDERS).read_text(encoding="utf-8"))] == [tmp_path / "state" / "runs"]
    spool = core.Spool(tmp_path / "outbox2", sim)           # the review's own command uses the spool
    spool.watch(tmp_path / "state" / "runs")
    assert (tmp_path / "outbox2" / core.RUNS_FOLDERS).is_file()


def test_a_killed_run_is_mailed_after_two_minutes_without_a_sign_of_life(tmp_path, box, alerter, sim):
    """Sealed case O2 of round 1: the killed run was found only at the next start."""
    folder = killed_run(tmp_path, alerter, sim)
    since = core.stamp(sim.real_now())
    assert [p.name for p in tmp_path.iterdir() if p.name.startswith(".report")], "the killed run left nothing half-made: the test is wrong"
    alerter.tick()
    pass_time(sim, 115, alerter)
    assert box.mails() == [], "a mail before two minutes had passed"
    pass_time(sim, 70, alerter)                 # past two minutes, and past the next look, which comes once a minute
    (m,) = box.mails()
    assert m["subject"] == "Our side failed: client 003, October 2026"
    assert f'the run gave no sign of life since {since}. It was at the step "make the workbook".' in m["body"]
    assert "our side. The client has nothing to do." in m["body"] and "Reason RUN-CUT-OFF." in m["body"] and f"Run {folder.name}." in m["body"]
    assert "no report was made" in m["body"] and "run it again with the same command" in m["body"]
    assert h.forbidden_in(m["subject"] + m["body"], FIRST) == []
    info = json.loads((folder / "run.json").read_text(encoding="utf-8"))
    assert (info["state"], info["answer"], info["reasons"]) == ("ended", c.OUR_SIDE, ["RUN-CUT-OFF"])
    assert not [p for p in tmp_path.iterdir() if p.name.startswith(".report")], "something half-made was left behind"
    # It is said once: not at the next looks, and not at the next start either.
    pass_time(sim, 600, alerter)
    assert review_run.recover(tmp_path / "state", alerter, sim.real_now()) == []
    alerter.tick()
    assert len(box.mails()) == 1


def test_the_runs_folder_is_looked_at_once_a_minute(tmp_path, alerter, sim, monkeypatch):
    killed_run(tmp_path, alerter, sim)
    looks = []
    real = core.Alerter._runs_look
    monkeypatch.setattr(core.Alerter, "_runs_look", lambda self, now: (looks.append(now), real(self, now))[1])
    for _ in range(300):                         # five minutes, a tick every second
        sim.advance(1)
        alerter.tick()
    assert 5 <= len(looks) <= 6


def test_a_run_that_gives_signs_of_life_and_a_run_that_ended_get_no_mail(tmp_path, box, alerter, sim):
    folder = killed_run(tmp_path / "a", alerter, sim)
    done, _ = h.run_case(GOOD, FIRST, tmp_path / "b", alerter, now=sim.real_now())
    assert done.answer == c.DONE
    for _ in range(20):                          # ten minutes; the first run is alive and says so
        sim.advance(30)
        (folder / review_run.ALIVE).write_text(json.dumps({"pid": 1, "at": sim.real_now().isoformat(), "step": "make the workbook"}), encoding="utf-8")
        alerter.tick()
    assert box.mails() == []


def test_the_next_start_leaves_a_run_alone_that_is_alive_in_another_process(tmp_path, alerter, sim):
    folder = killed_run(tmp_path, alerter, sim)
    other = os.getppid()                            # a process that runs and is not this one
    assert review_run.process_runs(other) and review_run.process_runs(os.getpid()) and not review_run.process_runs(0)
    (folder / review_run.ALIVE).write_text(json.dumps({"pid": other, "at": sim.real_now().isoformat(), "step": "make the workbook"}), encoding="utf-8")
    assert review_run.recover(tmp_path / "state", alerter, sim.real_now() + timedelta(seconds=60)) == []
    (cut,) = review_run.recover(tmp_path / "state", alerter, sim.real_now() + timedelta(seconds=121))
    assert cut.reasons == ["RUN-CUT-OFF"]


def test_the_next_start_finds_a_run_at_once_whose_process_is_gone(tmp_path, alerter, sim):
    folder = killed_run(tmp_path, alerter, sim)
    gone = subprocess.Popen([sys.executable, "-c", "pass"])
    gone.wait()
    (folder / review_run.ALIVE).write_text(json.dumps({"pid": gone.pid, "at": sim.real_now().isoformat(), "step": "make the workbook"}), encoding="utf-8")
    (cut,) = review_run.recover(tmp_path / "state", alerter, sim.real_now() + timedelta(seconds=1))
    assert cut.reasons == ["RUN-CUT-OFF"]


# ---------------------------------------------------------------- 2. a locked client file

def test_a_locked_client_file_is_named_in_the_mail(tmp_path, box, alerter, sim, monkeypatch):
    """Sealed case O1 of round 1: the mail said "a file or folder on our PC" and named none."""
    real = Path.read_bytes

    def read_bytes(self):
        if self.name == "claims.csv":
            raise PermissionError(13, "Permission denied", str(self))
        return real(self)

    monkeypatch.setattr(Path, "read_bytes", read_bytes)
    o, _ = h.run_case(GOOD, FIRST, tmp_path, alerter, now=sim.real_now())
    alerter.tick()
    assert (o.answer, o.side, o.reasons, o.step) == (c.OUR_SIDE, c.OURS, ["CLIENT-FILE-LOCKED"], "check the files")
    (m,) = box.mails()
    assert m["subject"].startswith("Our side failed: client 003")
    assert "claims.csv could not be read. It is open in another program on our PC, or it is locked." in m["body"]
    assert "close claims.csv in the other program, then run it again with the same command." in m["body"]
    assert str(tmp_path) not in m["body"] and h.forbidden_in(m["body"], FIRST) == []


def test_a_client_file_that_our_pc_cant_read_for_another_reason_is_named_too(tmp_path, alerter, sim, monkeypatch):
    real = Path.read_bytes

    def read_bytes(self):
        if self.name == "trips.csv":
            raise OSError(5, "Input/output error", str(self))
        return real(self)

    monkeypatch.setattr(Path, "read_bytes", read_bytes)
    o, _ = h.run_case(GOOD, FIRST, tmp_path, alerter, now=sim.real_now())
    assert (o.answer, o.reasons) == (c.OUR_SIDE, ["FILE-SYSTEM-ERROR"]) and "trips.csv could not be read" in o.alert["wrong"]


# ---------------------------------------------------------------- 3. closing an alert by hand

def cut_off_alert(tmp_path, alerter):
    case = next(k for k in c.FILE_CASES if k.id == "F22a")
    o, _ = h.run_case(case, FIRST, tmp_path, alerter)
    alerter.tick()
    return o


def test_the_mail_says_the_alerts_number(tmp_path, box, alerter):
    o = cut_off_alert(tmp_path, alerter)
    (m,) = box.mails()
    assert m["body"].rstrip().endswith(f"Reason FILE-CUT-OFF. Run {o.run}. Alert 000001. Every time in this mail is New York time.")


def test_an_alert_is_closed_by_hand_with_one_command_a_name_and_a_reason(tmp_path, box, alerter, sim, capsys):
    cut_off_alert(tmp_path, alerter)
    outbox = str(tmp_path / "outbox")
    assert close.main(["list", "--outbox", outbox]) == 0
    assert "000001  FILE-CUT-OFF  client 003" in capsys.readouterr().out
    why = "The client phoned. They will send new files next week."
    assert close.main(["000001", "--who", "Ehi", "--why", why, "--outbox", outbox]) == 0
    sim.advance(1)
    alerter.tick()
    assert alerter.open_alerts() == []
    e = json.loads((tmp_path / "outbox" / "alert-000001.json").read_text(encoding="utf-8"))
    assert e["closed"] and (e["closed_by"], e["closed_why"]) == ("Ehi", why)
    first, second = box.mails()
    assert second["subject"] == "Closed by hand: client 003, October 2026"
    assert "alert 000001 was closed by hand by Ehi" in second["body"] and "Reason FILE-CUT-OFF." in second["body"]
    assert why not in second["body"] and "phoned" not in second["body"], "the reason is free text: it stays on the PC"
    assert close.main(["list", "--outbox", outbox]) == 0
    assert "No alert is open." in capsys.readouterr().out
    # A later run that ends well has nothing left to close.
    h.run_case(GOOD, FIRST, tmp_path / "later", alerter)
    alerter.tick()
    assert len(box.mails()) == 2


@pytest.mark.parametrize("args", [["000001", "--who", "Ehi"], ["000001", "--why", "a reason"], ["000001", "--who", " ", "--why", "a reason"], ["000001", "--who", "Ehi", "--why", ""]])
def test_closing_by_hand_needs_a_name_and_a_reason(tmp_path, alerter, args):
    cut_off_alert(tmp_path, alerter)
    with pytest.raises(SystemExit):
        close.main(args + ["--outbox", str(tmp_path / "outbox")])
    alerter.tick()
    assert len(alerter.open_alerts()) == 1


def test_closing_by_hand_refuses_a_number_that_is_not_open(tmp_path, alerter, capsys):
    cut_off_alert(tmp_path, alerter)
    assert close.main(["000009", "--who", "Ehi", "--why", "a reason", "--outbox", str(tmp_path / "outbox")]) == 2
    assert "No open alert has the number 000009." in capsys.readouterr().out
    alerter.tick()
    assert len(alerter.open_alerts()) == 1


# ---------------------------------------------------------------- 4. clearer words

def test_what_came_in_counts_the_data_files_and_names_the_cover_sheet(tmp_path, box, alerter):
    cut_off_alert(tmp_path, alerter)
    (m,) = box.mails()
    assert "What came in:  7 data files and the cover sheet, December 1, 9:12 AM.\n" in m["body"]
    assert "8 files" not in m["body"]


def test_after_the_file_check_it_says_all_7_data_files_passed(tmp_path, box, alerter):
    def fault(step):
        if step == "make the workbook":
            raise RuntimeError("planted")
    o, _ = h.run_case(GOOD, FIRST, tmp_path, alerter, fault=fault)
    assert o.alert["came_in"] == "7 data files and the cover sheet, December 1, 9:12 AM. All 7 data files passed the file check."


def test_a_folder_with_no_cover_sheet_says_so(tmp_path, alerter):
    case = next(k for k in c.FILE_CASES if k.reason == "COVER-SHEET-MISSING")
    o, _ = h.run_case(case, FIRST, tmp_path, alerter)
    assert o.alert["came_in"].startswith("7 data files and no cover sheet, ")


QUESTIONS = [k.id for k in c.FILE_CASES if k.answer == c.QUESTION]


@pytest.mark.parametrize("case_id", QUESTIONS)
def test_in_a_question_mail_what_to_do_is_two_short_sentences_and_the_command_stands_alone_at_the_end(tmp_path, box, alerter, case_id):
    case = next(k for k in c.FILE_CASES if k.id == case_id)
    h.run_case(case, FIRST, tmp_path, alerter)
    alerter.tick()
    (m,) = box.mails()
    lines = m["body"].rstrip().splitlines()
    todo = next(l for l in lines if l.startswith("What to do:"))[15:]
    sentences = [s for s in todo.replace("?", ".").split(". ") if s.strip()]
    assert len(sentences) <= 2 and all(len(s.split()) <= 16 for s in sentences), todo
    assert "python" not in todo
    assert lines[-1] == 'python -m review.answer <the client folder> "<question>" "<answer>" --who <you>' and lines[-2] == ""
    assert sum("python -m" in l for l in lines) == 1


def test_a_mail_that_is_no_question_has_no_command(tmp_path, box, alerter):
    cut_off_alert(tmp_path, alerter)
    assert "python" not in box.mails()[0]["body"]


def test_the_watchdogs_subject_says_since_when_the_main_program_is_silent(tmp_path, box, alerter, sim):
    dog = watchdog.Watchdog(tmp_path / "outbox", watchdog.own_sender(port=box.port), sim)
    alerter.tick()
    dog.tick()
    since = core.stamp(sim.real_now())
    pass_time(sim, 200, dog)                    # the main program is gone
    (m,) = box.mails()
    assert m["subject"] == f"Silent since {since}: our own programs" == "Silent since December 1, 9:12 AM: our own programs"
    assert f"the main program gave no sign of life since {since}" in m["body"]


# ---------------------------------------------------------------- 5. one time zone

@pytest.mark.parametrize("zone", ["UTC", "Asia/Tokyo", "America/Los_Angeles", "America/New_York"])
def test_what_came_in_is_in_new_york_time_whatever_zone_the_program_was_given(tmp_path, alerter, zone):
    case = next(k for k in c.FILE_CASES if k.id == "F22a")
    o, _ = h.run_case(case, FIRST, tmp_path, alerter, now=T0.astimezone(ZoneInfo(zone)))
    assert ", December 1, 9:12 AM." in o.alert["came_in"]
    assert json.loads((o.folder / "run.json").read_text(encoding="utf-8"))["started_text"] == "December 1, 9:12 AM"


def test_a_run_is_not_started_with_a_time_that_has_no_zone(tmp_path, alerter):
    with pytest.raises(ValueError, match="time zone"):
        h.run_case(GOOD, FIRST, tmp_path, alerter, now=datetime(2026, 12, 1, 9, 12))


def test_every_mail_says_which_time_zone_its_times_are_in(tmp_path, box, alerter, sim):
    cut_off_alert(tmp_path, alerter)
    dog = watchdog.Watchdog(tmp_path / "outbox", watchdog.own_sender(port=box.port), sim)
    dog.tick()
    pass_time(sim, 200, dog)
    pass_time(sim, 24 * 3600, alerter, dog)     # the daily mail, and the mail about the gap
    mails = box.mails()
    assert len(mails) >= 3
    for m in mails:
        assert m["body"].rstrip().splitlines()[-1].endswith("Every time in this mail is New York time."), m["subject"]
