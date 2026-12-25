"""Run the twelve sealed cases (tests/bad_data/sealed-cases.md) and print what the programs did. Made-up data only.

    .venv/Scripts/python tests/bad_data/score_sealed.py

It builds each case as its text says, runs it, and prints one JSON object. It judges nothing. The
score is written by hand from this output into tests/test_bad_data_sealed.py, where a miss stays.
"""
from __future__ import annotations

import ctypes
import json
import subprocess
import sys
import tempfile
import time as real_time
from ctypes import wintypes
from datetime import timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
for p in (str(ROOT), str(ROOT / "src"), str(ROOT / "tests")):
    if p not in sys.path:
        sys.path.insert(0, p)

from bad_data import cases as c  # noqa: E402
from bad_data import harness as h  # noqa: E402
from lab.services.mailbox import Mailbox  # noqa: E402
from monitor import clock, hl7lite, listener, mllp  # noqa: E402
from monitor.alerts import core, mail  # noqa: E402
from review import run as review_run  # noqa: E402

O = (ROOT / "data" / "samples" / "omi_o23_v2.8.hl7").read_bytes().decode("utf-8")


# ---------------------------------------------------------------- the six file cases

def f1(d):
    rs = c.rows(d["orders"])
    rs[4]["reason"] = "pain after fall,\r\nleft wrist"
    d["orders"] = c.dump(rs)
    return d


def f2(d):
    rs = c.rows(d["orders"])
    for r in rs:
        if r["order_status"] == "cancelled":
            r["order_status"] = "canceled"
    d["orders"] = c.dump(rs)
    return d


def f3(d):
    rs = c.rows(d["exams"])
    for i, r in enumerate(rs, 1):
        r["comment"] = {12: "born 1942-03-05", 13: "born 1938-11-20", 14: "DOB 07/14/1951"}.get(i, "")
    d["exams"] = c.dump(rs)
    return d


def f4(d):
    d["trips"] = d["trips"] + b",,,\n,,,\n,,,\n"
    return d


def f5(d):
    rs = c.rows(d["coverage"])
    for r in rs:
        word, number = r["patient_number"].rsplit(" ", 1)
        r["patient_number"] = f"{word} {int(number)}"
    d["coverage"] = c.dump(rs)
    return d


def f6(d):
    head, rest = d["claims"].split(b"\n", 1)
    assert head.count(b"payer") == 1
    d["claims"] = head.replace(b"payer", b"status") + b"\n" + rest
    return d


FILE_CASES = {"F1": f1, "F2": f2, "F3": f3, "F4": f4, "F5": f5, "F6": f6}


def issue(i) -> dict:
    return {"level": i.level, "reason": i.reason, "side": i.side, "file": i.file, "column": i.column, "rows": i.rows[:6], "text": i.text}


def run_files(name: str, seed: int) -> dict:
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        d = FILE_CASES[name](dict(h.base(seed)))
        (tmp / "in").mkdir()
        for stem, raw in d.items():
            (tmp / "in" / f"{stem}.csv").write_bytes(raw)
        rec = h.Recorder()
        o = review_run.run(tmp / "in", h.CLIENT, tmp / "report", tmp / "state", now=h.NOW, alerter=rec)
        same = tuple(sorted((f.key, f.amount, f.total) for f in o.findings)) == h.base_findings(seed) if o.report else None
        mails = [h.alert_text(a) for a in rec.alerts]
        return {"seed": seed, "answer": o.answer, "side": o.side, "reasons": o.reasons, "issues": [issue(i) for i in (o.intake.issues if o.intake else [])],
                "report_made": bool(o.report), "same_findings_as_the_good_month": same, "alerts": len(rec.alerts),
                "forbidden_in_the_alert": sorted({w for m in mails for w in h.forbidden_in(m, seed)} | {w for m in mails for w in ("1942-03-05", "1938-11-20", "07/14/1951", "canceled") if w in m})}


# ---------------------------------------------------------------- the three message cases

class Store:
    def __init__(self):
        self.rows = {}

    def save(self, row):
        if row["control_id"] in self.rows:
            return False
        self.rows[row["control_id"]] = row
        return True


def run_message(name: str) -> dict:
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        sim = clock.SimClock(h.NOW.replace(year=2025, month=3, day=4, hour=13, minute=17))
        clock.use(sim)
        box = Mailbox(tmp / "mailbox")
        try:
            store, logs = Store(), []
            spool = core.Spool(tmp / "outbox", sim)
            alerter = core.Alerter(tmp / "outbox", mail.sender_for(port=box.port), sim)
            handle = listener.make_handler(store, log=logs.append, alerts=spool)
            reader = mllp.Reader()
            two = O.replace("|ORD0000001|", "|ORD0000002|")
            if name == "M1":
                chunks = [mllp.SB + O.encode().replace(b"ASHFORD^AVERY", b"MU\xd1OZ^AVERY") + mllp.EB + mllp.CR]
            elif name == "M2":
                chunks = [mllp.SB, O.encode(), mllp.EB, ("wait", 2), mllp.CR + mllp.SB + two.encode() + mllp.EB + mllp.CR]
            else:
                chunks = [mllp.SB + mllp.EB + mllp.CR, mllp.SB + O.encode() + mllp.EB + mllp.CR]
            codes, crashed = [], ""
            try:
                for chunk in chunks:
                    if isinstance(chunk, tuple):
                        sim.advance(chunk[1])
                        continue
                    for item in reader.take(chunk):
                        reply = handle.problem(item, "test") if isinstance(item, mllp.Problem) else handle(item, "test")
                        if reply:
                            codes.append(hl7lite.Message(reply).field("MSA", 1))
            except Exception as e:  # noqa: BLE001
                crashed = f"{type(e).__name__}: {e}"
            spool.flush()
            end = sim.real_now() + timedelta(seconds=listener.MESSAGE_HOLD_S + 1)
            while sim.real_now() < end:
                alerter.tick()
                sim.advance(10)
            alerter.tick()
            mails = box.mails()
            return {"replies": codes, "kept": sorted(store.rows), "notes": {k: v["notes"] for k, v in store.rows.items()}, "raw_holds_the_name": any("MU" in v["raw"] and "OZ^AVERY" in v["raw"] for v in store.rows.values()),
                    "counts": alerter.state["counts"], "mails": [{"subject": m["subject"], "body": m["body"]} for m in mails], "crashed": crashed, "bytes_still_held": len(reader._buf)}
        finally:
            box.stop()
            clock.use(None)


# ---------------------------------------------------------------- the three faults on our side

k32 = ctypes.WinDLL("kernel32", use_last_error=True) if sys.platform == "win32" else None


def hold_open(path: Path, share: int):
    """Open a file as another program would. share 0: nobody else may read, write or delete. share 3: read and write, no delete (as Excel does)."""
    k32.CreateFileW.restype = wintypes.HANDLE
    k32.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID, wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
    handle = k32.CreateFileW(str(path), 0x80000000, share, None, 3, 0x80, None)
    assert handle not in (None, wintypes.HANDLE(-1).value), ctypes.get_last_error()
    return handle


def let_go(handle) -> None:
    k32.CloseHandle.argtypes = [wintypes.HANDLE]
    k32.CloseHandle(handle)


def folder_bytes(folder: Path) -> dict:
    return {p.name: p.read_bytes() for p in sorted(folder.iterdir())} if folder.exists() else {}


def good_folder(tmp: Path, seed: int) -> Path:
    (tmp / "in").mkdir()
    for stem, raw in h.base(seed).items():
        (tmp / "in" / f"{stem}.csv").write_bytes(raw)
    return tmp / "in"


def outcome(o, rec, tmp: Path, before: dict) -> dict:
    a = rec.alerts[-1] if rec.alerts else {}
    left = sorted(p.name for p in tmp.iterdir() if p.name.startswith("."))
    return {"answer": o.answer, "side": o.side, "reasons": o.reasons, "step": o.step, "alerts": len(rec.alerts), "alert_wrong": a.get("wrong", ""), "alert_side": a.get("side", ""), "alert_todo": a.get("todo", ""),
            "the_last_report_is_byte_for_byte_the_same": folder_bytes(tmp / "report") == before, "files_in_the_last_report": sorted(before), "half_made_folders_left": left}


def run_o1(seed: int) -> dict:
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        folder = good_folder(tmp, seed)
        handle = hold_open(folder / "claims.csv", 0)
        try:
            rec = h.Recorder()
            o = review_run.run(folder, h.CLIENT, tmp / "report", tmp / "state", now=h.NOW, alerter=rec)
        finally:
            let_go(handle)
        return outcome(o, rec, tmp, {})


def run_o3(seed: int) -> dict:
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        folder = good_folder(tmp, seed)
        first = review_run.run(folder, h.CLIENT, tmp / "report", tmp / "state", now=h.NOW, alerter=h.Recorder())
        assert first.report, first.answer
        before = folder_bytes(tmp / "report")
        book = next((tmp / "report").glob("*.xlsx"))
        handle = hold_open(book, 3)
        try:
            rec = h.Recorder()
            o = review_run.run(folder, h.CLIENT, tmp / "report", tmp / "state", now=h.NOW + timedelta(hours=1), alerter=rec)
        finally:
            let_go(handle)
        return outcome(o, rec, tmp, before)


def run_o2(seed: int, tries: int = 12) -> dict:
    """Kill the review's own process when the workbook is there and the summary is not. Then start the next run."""
    for attempt in range(1, tries + 1):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            folder = good_folder(tmp, seed)
            first = review_run.run(folder, h.CLIENT, tmp / "report", tmp / "state", now=h.NOW, alerter=h.Recorder())
            assert first.report, first.answer
            before = folder_bytes(tmp / "report")
            child = subprocess.Popen([sys.executable, "-m", "review.run", str(folder), "--client", h.CLIENT, "--out", str(tmp / "report"), "--state", str(tmp / "state")],
                                     cwd=str(ROOT / "src"), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            killed_at = ""
            while child.poll() is None:
                work = [p for p in tmp.glob(".report.tmp-*")]
                if work and list(work[0].glob("*.xlsx")) and not list(work[0].glob("*.pdf")):
                    child.kill()              # TerminateProcess, which is what taskkill /F does. Starting taskkill took longer than the step.
                    killed_at = "the workbook was there and the summary was not"
                    break
            code = child.wait()
            real_time.sleep(0.3)
            if not killed_at or code == 0 or not list(tmp.glob(".report.tmp-*")):
                continue                      # the run ended before the kill landed: try again
            after_kill = {"the_last_report_is_byte_for_byte_the_same": folder_bytes(tmp / "report") == before,
                          "half_made_folders_left_until_the_next_start": sorted(p.name for p in tmp.iterdir() if p.name.startswith("."))}
            states = [json.loads(p.read_text(encoding="utf-8")) for p in sorted((tmp / "state" / "runs").glob("*/run.json"))]
            rec = h.Recorder()
            found = review_run.recover(tmp / "state", rec, h.NOW + timedelta(hours=2))
            out = outcome(found[0], rec, tmp, before) if found else {"answer": "nothing noticed"}
            return {"attempt": attempt, "killed_when": killed_at, "step_on_record_at_the_kill": [s.get("step") for s in states if s.get("state") == "running"],
                    "after_the_kill": after_kill, "who_noticed": "the next start of the review (review.run.recover). Nothing noticed before that.", "at_the_next_start": out}
    return {"answer": "could not kill at the right moment", "tries": tries}


def main() -> None:
    out = {}
    if sys.argv[1:] == ["O2"]:
        print(json.dumps({"O2": [run_o2(seed) for seed in h.SEEDS]}, indent=1, default=str))
        return
    for name in FILE_CASES:
        out[name] = [run_files(name, seed) for seed in h.SEEDS]
    for name in ("M1", "M2", "M3"):
        out[name] = run_message(name)
    out["O1"] = [run_o1(seed) for seed in h.SEEDS]
    out["O2"] = [run_o2(seed) for seed in h.SEEDS]
    out["O3"] = [run_o3(seed) for seed in h.SEEDS]
    print(json.dumps(out, indent=1, default=str))


if __name__ == "__main__":
    main()
