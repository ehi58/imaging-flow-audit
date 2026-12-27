"""Round 3, part 5: what the 45 cases of the three people showed as serious, and its fix. Made-up data only.

The cases are in tests/bad_data/three_people/. They were committed before any was run. The scorers are
tests/bad_data/score_biller.py, score_interface.py and score_night.py. These tests pin the fixes:

- I8: a test message on the live link (MSH-11 is T or D) was kept as a live STAT order, with no word.
- N2: a second run that started in the same moment crashed, with no answer.
- N6: a cover sheet that names another client was reviewed, and a report was made.
- N9 and N15: after the PC slept, a run that was alive was reported as cut off, and its half-made report was cleared away.
- N13: a folder on a drive that is not there was blamed on the client ("orders.csv is missing").
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
for p in (str(ROOT), str(ROOT / "src"), str(ROOT / "tests")):
    if p not in sys.path:
        sys.path.insert(0, p)

from bad_data import cases as c  # noqa: E402
from bad_data import harness as h  # noqa: E402
from bad_data import score_interface as si  # noqa: E402
from bad_data import score_night as sn  # noqa: E402
from lab.services.mailbox import Mailbox  # noqa: E402
from monitor import clock  # noqa: E402
from monitor.alerts import watchdog  # noqa: E402
from review import run as review_run  # noqa: E402

SEED = h.SEEDS[0]


@pytest.fixture
def rig():
    r = si.Rig()
    yield r
    clock.use(None)


@pytest.fixture
def sim():
    s = clock.SimClock(sn.T0)
    clock.use(s)
    yield s
    clock.use(None)


@pytest.fixture
def box(tmp_path):
    b = Mailbox(tmp_path / "mailbox")
    yield b
    b.stop()


# ---------------------------------------------------------------- I8, I9

@pytest.mark.parametrize("processing", ["T", "D", "t", "T^A"])
def test_a_test_message_on_the_live_link_is_kept_marked_and_told(rig, processing):
    m = si.order("0008001", si.T - si.minutes(1), si.T, tq1=si.STAT)
    rig.send(si.seg(m, "MSH", lambda l: si.fld(l, 11, processing)))
    (row,) = rig.store.rows.values()
    assert rig.codes == ["AA"] and row["kind"] == "test" and rig.told.reasons == ["MESSAGE-NOT-USABLE"]
    assert any("a test message on the live link" in n for n in row["notes"])


@pytest.mark.parametrize("processing", ["P", "", "P^A"])
def test_a_production_message_is_an_order_as_before(rig, processing):
    m = si.order("0008001", si.T - si.minutes(1), si.T, tq1=si.STAT)
    rig.send(si.seg(m, "MSH", lambda l: si.fld(l, 11, processing)))
    (row,) = rig.store.rows.values()
    assert row["kind"] == "order" and rig.told.reasons == [] and row["notes"] == []


def test_a_changed_order_says_so_in_a_note(rig):
    si.i9(rig)
    first, second = rig.store.rows.values()
    assert second["priority"] == "STAT" and any("ORC-1 is XO" in n for n in second["notes"]) and not any("XO" in n for n in first["notes"])


# ---------------------------------------------------------------- N2

def test_two_runs_that_start_in_the_same_moment_both_end_with_an_answer(tmp_path):
    h.write_case(sn.GOOD, SEED, tmp_path / "in")
    env = {**os.environ, "PYTHONPATH": os.pathsep.join([str(ROOT / "src"), str(ROOT)]), "PYTHONUTF8": "1"}
    cmd = [sys.executable, "-m", "review.run", str(tmp_path / "in"), "--client", "003", "--out", str(tmp_path / "report"), "--state", str(tmp_path / "state")]
    ps = [subprocess.Popen(cmd, env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, cwd=str(ROOT)) for _ in range(3)]
    outs = [p.communicate(timeout=600) for p in ps]
    assert all("Traceback" not in e for _, e in outs), [e[-300:] for _, e in outs]
    assert all(o.startswith("Run ") for o, _ in outs)
    runs = sorted(p.name for p in (tmp_path / "state" / "runs").iterdir())
    assert len(runs) == 3 == len(set(runs))
    assert sorted(p.name for p in (tmp_path / "report").iterdir()) == ["billing-review-summary.pdf", "billing-review.xlsx", "run.txt"]
    assert sum(1 for o, _ in outs if ": done." in o) >= 1


# ---------------------------------------------------------------- N6

def with_client_row(value: str) -> dict:
    d = dict(h.base(SEED))
    d[c.COVER] = d[c.COVER].rstrip(b"\r\n") + f"\r\nclient,{value}\r\n".encode()
    return d


@pytest.mark.parametrize("named", ["007", "7", "Client 012", "ABC"])
def test_a_cover_sheet_that_names_another_client_stops_the_run(tmp_path, named):
    rec = h.Recorder()
    o = review_run.run(sn.put(tmp_path / "in", with_client_row(named)), "003", tmp_path / "report", tmp_path / "state", now=h.NOW, alerter=rec)
    assert (o.answer, o.reasons, o.side) == (c.NOT_USABLE, ["COVER-OTHER-CLIENT"], c.UNKNOWN) and not (tmp_path / "report").exists()
    (alert,) = rec.alerts
    text = " ".join(str(v) for k, v in alert.items() if k != "client")
    assert "names another client" in text
    if len(named) >= 3:                                                    # one digit can't be searched for: "7 files" holds it too
        assert named not in text                                           # no value from a cell, also not the other client's number


@pytest.mark.parametrize("named", ["003", "3", "Client 003", ""])
def test_a_cover_sheet_that_names_this_client_goes_on(tmp_path, named):
    o = review_run.run(sn.put(tmp_path / "in", with_client_row(named)), "003", tmp_path / "report", tmp_path / "state", now=h.NOW, alerter=h.Recorder())
    assert (o.answer, o.reasons) == (c.DONE, []) and len(o.findings) == 47


# ---------------------------------------------------------------- N13

def test_a_folder_that_cant_be_reached_is_our_side_and_not_a_client_who_sent_nothing(tmp_path):
    before = sn.first_report(tmp_path)
    rec = h.Recorder()
    o = review_run.run(tmp_path / "no-such-drive" / "003", "003", tmp_path / "report", tmp_path / "state", now=h.NOW, alerter=rec)
    assert (o.answer, o.reasons, o.side) == (c.OUR_SIDE, ["FOLDER-NOT-FOUND"], c.OURS) and sn.hashes(tmp_path / "report") == before
    (alert,) = rec.alerts
    assert "can't be reached from this PC" in alert["wrong"] and "ask the client" not in alert["todo"].lower()


def test_an_empty_folder_that_is_there_is_still_the_clients_missing_files(tmp_path):
    (tmp_path / "empty").mkdir()
    o = review_run.run(tmp_path / "empty", "003", tmp_path / "report", tmp_path / "state", now=h.NOW, alerter=h.Recorder())
    assert o.answer in (c.NOT_USABLE, c.QUESTION) and "FOLDER-NOT-FOUND" not in o.reasons


# ---------------------------------------------------------------- N9, N15, and N1 beside them

def live_run(tmp_path, a, sim) -> tuple[Path, object]:
    folder = sn.killed_run(tmp_path, a, sim)

    def sign():
        (folder / review_run.ALIVE).write_text(json.dumps({"pid": os.getppid(), "at": sim.real_now().isoformat(), "step": "make the workbook"}), encoding="utf-8")
    return folder, sign


@pytest.mark.parametrize("away_s", [240, 40 * 60, 9 * 3600])
def test_a_run_that_is_alive_is_not_reported_after_the_pc_slept(tmp_path, box, sim, away_s):
    a = sn.service(tmp_path, box, sim)
    dog = watchdog.Watchdog(tmp_path / "outbox", watchdog.own_sender(port=box.port), sim)
    folder, sign = live_run(tmp_path, a, sim)
    for _ in range(4):
        sign()
        sn.pass_time(sim, 20, a, dog, step=1)
    sim.advance(away_s)
    dog.tick()                     # both wake before the run writes its next sign
    a.tick()
    sign()
    for _ in range(12):
        sn.pass_time(sim, 20, a, dog, step=1)
        sign()
    info = json.loads((folder / "run.json").read_text(encoding="utf-8"))
    assert info["state"] == "running" and sn.beside(tmp_path / "report"), "a live run was reported as cut off, or its half-made report was cleared away"
    bodies = [m["body"] for m in box.mails()]
    assert not any("RUN-CUT-OFF" in b or "NO-SIGN-OF-LIFE" in b or "WATCHDOG-STOPPED" in b for b in bodies)
    assert sum("NOBODY-WATCHED" in b for b in bodies) == 1          # the time nobody watched is told once


def test_a_run_that_died_while_the_pc_was_off_is_reported_within_four_minutes_of_the_start(tmp_path, box, sim):
    a = sn.service(tmp_path, box, sim)
    sn.pass_time(sim, 120, a)
    sn.killed_run(tmp_path, a, sim)
    sim.advance(7 * 60)
    a = sn.service(tmp_path, box, sim)
    sn.pass_time(sim, 110, a, step=1)
    assert not any("RUN-CUT-OFF" in m["body"] for m in box.mails())
    sn.pass_time(sim, 130, a, step=1)
    assert sum("RUN-CUT-OFF" in m["body"] for m in box.mails()) == 1
    sn.pass_time(sim, 3600, a)
    assert sum("RUN-CUT-OFF" in m["body"] for m in box.mails()) == 1
