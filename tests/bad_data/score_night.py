"""Round 3, part 5: the night operator's 15 cases (three_people/night-operator.md), each run once as far as this PC allows.

Made-up data only. No real mail: mails go to the lab's stand-in mailbox on this PC. A case that needs a restart,
a sleep, a full disk or a changed system setting is played with the programs' own clock or a stand-in, and the line says so.
N8 (the PC's time zone is changed) and N10 (a truly full disk) are not run. This prints what happened. The verdicts are in docs/lab/bad-data.md.
Run: python tests/bad_data/score_night.py
"""
from __future__ import annotations

import collections
import ctypes
import hashlib
import json
import os
import subprocess
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "src"), str(ROOT / "tests")]

from bad_data import cases as c, harness as h, round3 as r3  # noqa: E402
from lab.services.mailbox import Mailbox  # noqa: E402
from monitor import clock  # noqa: E402
from monitor.alerts import core, mail, watchdog  # noqa: E402
from review import run as review_run  # noqa: E402

SEED = h.SEEDS[0]
T0 = datetime(2026, 12, 1, 14, 12, tzinfo=timezone.utc)      # 9:12 AM in New York
GOOD = c.FILE_CASES[0]


class Killed(BaseException):
    """Stands in for a process that is killed: nothing in the run can catch it."""


def put(folder: Path, d: dict) -> Path:
    folder.mkdir(parents=True)
    for stem, raw in d.items():
        (folder / f"{stem}.csv").write_bytes(raw)
    return folder


def hashes(folder: Path) -> dict:
    return {p.name: hashlib.sha256(p.read_bytes()).hexdigest()[:10] for p in sorted(folder.iterdir())} if folder.is_dir() else {}


def beside(folder: Path) -> list[str]:
    return sorted(p.name for p in folder.parent.iterdir() if p.name.startswith("."))


def first_report(tmp: Path) -> dict:
    o, _ = h.run_case(GOOD, SEED, tmp)
    assert o.answer == c.DONE
    return hashes(tmp / "report")


def said(o, rec) -> str:
    a = rec.alerts[0] if rec.alerts else {}
    return f"{o.answer} | side: {o.side} | reasons: {o.reasons} | step: {o.step} | mails: {len(rec.alerts)} | wrong: {str(a.get('wrong', ''))[:230]} | todo: {str(a.get('todo', ''))[:110]}"


def subjects(box) -> dict:
    return dict(collections.Counter(m["subject"][:58] for m in box.mails()))


def pass_time(sim, seconds: float, *tickers, step: float = 30) -> None:
    end = sim.real_now() + timedelta(seconds=seconds)
    while sim.real_now() < end:
        sim.advance(min(step, (end - sim.real_now()).total_seconds()))
        for t in tickers:
            t.tick()


def service(tmp: Path, box, sim):
    return core.Alerter(tmp / "outbox", mail.sender_for(port=box.port), sim)


def killed_run(tmp: Path, alerter, sim, at_step="make the workbook") -> Path:
    def fault(step):
        if step == at_step:
            raise Killed()
    try:
        h.run_case(GOOD, SEED, tmp, alerter, now=sim.real_now(), fault=fault)
    except Killed:
        pass
    return sorted((tmp / "state" / "runs").iterdir())[-1]


def n1(tmp, box, sim):
    """Played: the run is killed, the service is away for 7 minutes, then it starts fresh."""
    before = first_report(tmp)
    a = service(tmp, box, sim)
    pass_time(sim, 120, a)
    killed_run(tmp, a, sim)
    sim.advance(7 * 60)
    a = service(tmp, box, sim)
    pass_time(sim, 240, a)
    after_4_min = subjects(box)
    pass_time(sim, 17 * 3600, a, step=60)
    return f"report unchanged: {hashes(tmp / 'report') == before} | left beside it: {beside(tmp / 'report')} | 4 minutes after the start: {after_4_min} | by the next morning: {subjects(box)}"


def n2(tmp, box, sim):
    """Real: the same command twice, as two processes started together."""
    h.write_case(GOOD, SEED, tmp / "in")
    env = {**os.environ, "PYTHONPATH": os.pathsep.join([str(ROOT / "src"), str(ROOT)]), "PYTHONUTF8": "1"}
    cmd = [sys.executable, "-m", "review.run", str(tmp / "in"), "--client", "003", "--out", str(tmp / "report"), "--state", str(tmp / "state")]
    ps = [subprocess.Popen(cmd, env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, cwd=str(ROOT)) for _ in range(2)]
    outs = [p.communicate(timeout=600) for p in ps]
    lines = [(p.returncode, (o.strip().splitlines() or [""])[0][:90], (e.strip().splitlines() or [""])[-1][:140]) for p, (o, e) in zip(ps, outs)]
    from openpyxl import load_workbook
    try:
        load_workbook(tmp / "report" / "billing-review.xlsx")
        opens = (tmp / "report" / "billing-review-summary.pdf").read_bytes().startswith(b"%PDF")
    except Exception as e:  # noqa: BLE001
        opens = f"no: {type(e).__name__}"
    runs = sorted(p.name for p in (tmp / "state" / "runs").iterdir()) if (tmp / "state" / "runs").is_dir() else []
    return f"the two processes: {lines} | report: {sorted(hashes(tmp / 'report'))} opens: {opens} | left beside it: {beside(tmp / 'report')} | run folders: {runs}"


def n3(tmp, box, sim):
    """Real: the workbook is held open with no sharing, as Excel holds it."""
    before = first_report(tmp)
    k = ctypes.windll.kernel32
    k.CreateFileW.restype = ctypes.c_void_p
    handle = k.CreateFileW(str(tmp / "report" / "billing-review.xlsx"), 0x80000000, 0, None, 3, 0x80, None)
    try:
        rec = h.Recorder()
        o = review_run.run(tmp / "in", h.CLIENT, tmp / "report", tmp / "state", now=h.NOW, alerter=rec)
    finally:
        k.CloseHandle(ctypes.c_void_p(handle))
    return f"{said(o, rec)} | both old files unchanged: {hashes(tmp / 'report') == before} | left beside it: {beside(tmp / 'report')}"


def n4(tmp, box, sim):
    """Played with the programs' clock: the mail server is down from 11:00 PM to 5:00 AM, for both senders."""
    sim.set(datetime(2027, 1, 13, 4, 30, tzinfo=timezone.utc))            # 11:30 PM in New York on January 12
    back = datetime(2027, 1, 13, 10, 0, tzinfo=timezone.utc)
    tries, real, dog_real = [], mail.sender_for(port=box.port), watchdog.own_sender(port=box.port)

    def send(subject, body):
        tries.append(sim.real_now())
        if sim.real_now() < back:
            raise ConnectionRefusedError("the mail server is down")
        return real(subject, body)

    def dog_send(subject, body):
        if sim.real_now() < back:
            raise ConnectionRefusedError("the mail server is down")
        return dog_real(subject, body)

    a = core.Alerter(tmp / "outbox", send, sim)
    dog = watchdog.Watchdog(tmp / "outbox", dog_send, sim)
    o, _ = h.run_case(next(k for k in c.FILE_CASES if k.id == "F01"), SEED, tmp, a)
    pass_time(sim, 30 * 60, a, dog, step=1)
    first = [round((t - tries[0]).total_seconds() / 60) for t in tries]
    state = [(e["state"], e["attempts"]) for e in a.open_alerts()]
    pass_time(sim, 7.2 * 3600, a, dog, step=30)
    daily = next((m["body"] for m in box.mails() if m["subject"].startswith("The day up to")), "")
    return (f"the run: {o.answer}, {o.side} | tries after (minutes): {first} | then: {state} | mails by 7:10 AM: {subjects(box)}"
            f" | the daily mail speaks of 'not delivered': {'not delivered' in daily} | of FILE-MISSING: {'FILE-MISSING' in daily}")


def n5(tmp, box, sim):
    """Real files, the programs' clock: 500 alert files in 50 seconds."""
    rec = h.Recorder()
    h.run_case(next(k for k in c.FILE_CASES if k.id == "F01"), SEED, tmp, rec)
    base = rec.alerts[0]
    a = service(tmp, box, sim)
    a.tick()
    spool = core.Spool(tmp / "outbox", sim)
    kinds = [("003", base["reason"])] * 480 + [("007", base["reason"])] * 15 + [("003", f"OTHER-REASON-{n}") for n in range(1, 6)]
    kinds = kinds[::7] + kinds[1::7] + kinds[2::7] + kinds[3::7] + kinds[4::7] + kinds[5::7] + kinds[6::7]      # mixed
    for n, (client, reason) in enumerate(kinds):
        spool.raise_(**{**base, "client": client, "reason": reason})
        if n % 10 == 9:
            spool.flush()
            sim.advance(1)
            a.tick()
    spool.flush()
    pass_time(sim, 3600, a, step=5)
    hour = box.mails()
    counts = sorted({l.strip()[:80] for m in hour for l in m["body"].splitlines() if "times" in l and any(ch.isdigit() for ch in l)})[:4]
    left = [p.name for p in (tmp / "outbox").iterdir() if p.suffix == ".json" and p.name.startswith("alert")][:3]
    return f"mails in the hour: {len(hour)} | lines with a count: {counts} | alert files still in the outbox: {left}"


def n6(tmp, box, sim):
    """Real: the cover sheet in client 003's folder names client 007."""
    d = dict(h.base(SEED))
    d[c.COVER] = d[c.COVER].rstrip(b"\r\n") + b"\r\nclient,007\r\n"
    rec = h.Recorder()
    o = review_run.run(put(tmp / "in", d), "003", tmp / "report", tmp / "state", now=h.NOW, alerter=rec)
    return f"{said(o, rec)} | report made: {bool(hashes(tmp / 'report'))} | notes: {[i.text[:120] for i in o.intake.issues][:3] if o.intake else []}"


def n7(tmp, box, sim):
    """Real: the month is one that our register has no list for. The case says January 2027. Since round 4 we hold 2027, so the month is January 2028."""
    o, rec, files, _ = r3.run(r3.shift(dict(h.base(SEED)), **r3.JANUARY_2028), now=r3.NOW_2028)
    return f"{said(o, rec)} | report made: {bool(files)}"


def n9(tmp, box, sim):
    """Played with the programs' clock: a run is at work in a live process, and the clock jumps 4 minutes forward."""
    a = service(tmp, box, sim)
    folder = killed_run(tmp, a, sim)
    sign = lambda: (folder / review_run.ALIVE).write_text(json.dumps({"pid": os.getppid(), "at": sim.real_now().isoformat(), "step": "make the workbook"}), encoding="utf-8")  # noqa: E731
    for _ in range(4):
        sign()
        pass_time(sim, 20, a, step=1)
    sim.advance(240)
    a.tick()                                   # the service's tick comes before the run's next sign
    sign()
    for _ in range(6):
        pass_time(sim, 20, a, step=1)
        sign()
    info = json.loads((folder / "run.json").read_text(encoding="utf-8"))
    return f"mails: {subjects(box)} | the live run is now marked: {info['state']} {info.get('reasons', '')} | its half-made report still there: {bool(beside(tmp / 'report'))}"


def n11(tmp, box, sim):
    """Real leftovers: a run is killed while it makes the workbook. Nothing is cleaned up. Then the same command again."""
    before = first_report(tmp)
    a = service(tmp, box, sim)
    a.tick()
    killed_run(tmp, a, sim)
    left = beside(tmp / "report")
    pass_time(sim, 240, a)
    one = subjects(box)
    o, _ = h.run_case(GOOD, SEED, tmp / "x", None) if False else (review_run.run(tmp / "in", h.CLIENT, tmp / "report", tmp / "state", now=sim.real_now(), alerter=a), None)
    pass_time(sim, 2 * 3600, a, step=30)
    return (f"left by the killed run: {left} | mails 4 minutes after the kill: {one} | the second run: {o.answer} | report whole: {sorted(hashes(tmp / 'report'))}, same content as a clean run: "
            f"{ {k: v for k, v in hashes(tmp / 'report').items() if k != 'run.txt'} == {k: v for k, v in before.items() if k != 'run.txt'} } | left beside it now: {beside(tmp / 'report')} | mails two hours later: {subjects(box)}")


def n12(tmp, box, sim):
    """Played with the programs' clock: the alert service is gone for six hours. Only the watchdog ticks."""
    sim.set(datetime(2027, 1, 13, 4, 0, tzinfo=timezone.utc))
    a = service(tmp, box, sim)
    dog = watchdog.Watchdog(tmp / "outbox", watchdog.own_sender(port=box.port), sim)
    pass_time(sim, 300, a, dog, step=1)
    gone = sim.real_now()
    first = None
    for _ in range(6 * 3600):
        sim.advance(1)
        dog.tick()
        if first is None and box.mails():
            first = round((sim.real_now() - gone).total_seconds())
    night = len(box.mails())
    a = service(tmp, box, sim)
    pass_time(sim, 3900, a, dog, step=5)
    return f"first watchdog mail after {first} seconds | watchdog mails in six hours: {night} | by 7:10 AM: {subjects(box)}"


def n13(tmp, box, sim):
    """Real: the folder is on a drive letter that this PC does not have."""
    before = first_report(tmp)
    letter = next(l for l in "ZYXWVQ" if not Path(f"{l}:\\").exists())
    rec = h.Recorder()
    o = review_run.run(Path(f"{letter}:\\in\\003\\2026-12"), "003", tmp / "report", tmp / "state", now=h.NOW, alerter=rec)
    return f"{said(o, rec)} | report unchanged: {hashes(tmp / 'report') == before}"


def n14(tmp, box, sim):
    """Real: the biggest file is cut at 60% of its bytes, in the middle of a row."""
    d = dict(h.base(SEED))
    big = max((n for n in d if n != c.COVER), key=lambda n: len(d[n]))
    cut = d[big][:int(len(d[big]) * 0.6)]
    d[big] = cut[:-3] if cut.endswith(b"\n") else cut
    o, rec, files, _ = r3.run(d)
    return f"cut: {big}.csv | {said(o, rec)} | report made: {bool(files)} | forbidden in mail: {h.forbidden_in(r3.mail_text(rec), SEED)}"


def n15(tmp, box, sim):
    """Played with the programs' clock: a run is at work in a live process, and the PC sleeps for 40 minutes."""
    a = service(tmp, box, sim)
    dog = watchdog.Watchdog(tmp / "outbox", watchdog.own_sender(port=box.port), sim)
    folder = killed_run(tmp, a, sim)
    sign = lambda: (folder / review_run.ALIVE).write_text(json.dumps({"pid": os.getppid(), "at": sim.real_now().isoformat(), "step": "make the workbook"}), encoding="utf-8")  # noqa: E731
    for _ in range(4):
        sign()
        pass_time(sim, 20, a, dog, step=1)
    sim.advance(40 * 60)
    a.tick()
    dog.tick()
    sign()
    for _ in range(9):
        pass_time(sim, 20, a, dog, step=1)
        sign()
    info = json.loads((folder / "run.json").read_text(encoding="utf-8"))
    return f"mails: {subjects(box)} | the live run is now marked: {info['state']} {info.get('reasons', '')} | its half-made report still there: {bool(beside(tmp / 'report'))}"


CASES = [n1, n2, n3, n4, n5, n6, n7, n9, n11, n12, n13, n14, n15]


def main() -> None:
    only = sys.argv[1:]
    for fn in CASES:
        name = fn.__name__.upper()
        if only and name not in only:
            continue
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            tmp = Path(tmp)
            box = Mailbox(tmp / "mailbox")
            sim = clock.SimClock(T0)
            clock.use(sim)
            try:
                print(f"{name} | {fn(tmp, box, sim)}")
            except BaseException as e:  # noqa: BLE001
                import traceback
                print(f"{name} | CRASH: {type(e).__name__}: {str(e)[:200]} | {traceback.format_exc().strip().splitlines()[-3].strip()[:160]}")
            finally:
                clock.use(None)
                box.stop()
    print("N8 | not run: it needs the PC's time zone changed, which is a system setting.")
    print("N10 | not run with a truly full disk. Sealed case O4 of round 2 plays it with a write that fails for lack of space.")


if __name__ == "__main__":
    main()
