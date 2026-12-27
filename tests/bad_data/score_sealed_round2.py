"""Run the twelve sealed cases of round 2 once and print what the program did. Made-up data only.

    python tests/bad_data/score_sealed_round2.py > lab/logs/sealed-round2.json

The cases are in tests/bad_data/sealed-cases-round2.md, as a separate agent wrote them. This file only
builds each case from its text and runs it. It judges nothing: the score is written by hand beside the
output, in tests/test_bad_data_sealed_round2.py and docs/lab/bad-data.md.

Two cases can't be built to the letter on this PC, and the output says so:
- O4 asks for a virtual disk of 64 MB that is full. Making a disk changes the PC's settings, which the
  lab rules forbid without the owner's word. The write of the workbook gets "no space left" instead.
- M5 asks to stop our database. The listener gets a stand-in store that is down for the first send.
"""
from __future__ import annotations

import errno
import json
import sys
import tempfile
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
for p in (str(ROOT), str(ROOT / "src"), str(ROOT / "tests")):
    if p not in sys.path:
        sys.path.insert(0, p)

from bad_data import cases as c  # noqa: E402
from bad_data import harness as h  # noqa: E402
from bad_data import score_sealed as first  # noqa: E402
from lab.services.mailbox import Mailbox  # noqa: E402
from monitor import clock, hl7lite, listener, mllp  # noqa: E402
from monitor.alerts import core, mail  # noqa: E402
from review import run as review_run  # noqa: E402
from review.prices import PRICE_FILE  # noqa: E402

O = first.O
MBI_SHAPED = "3KT4WN5YR62"
SECRETS = ("1939", "03/14/1939", "Patient 017 date", MBI_SHAPED, "BIL", "2026-09-28")


def edit(name, fn):
    def change(d):
        rs = c.rows(d[name])
        for i, r in enumerate(rs, 1):
            fn(i, r)
        d[name] = c.dump(rs)
        return d
    return change


def f7(d):
    return edit("reports", lambda i, r: r.update(date_signed="/".join(reversed(r["date_signed"].split("-")))))(d)


def f8(d):
    return edit("orders", lambda i, r: r.update(order_number=r["order_number"].replace("-", "\u2013")))(d)


def f9(d):
    return edit("claims", lambda i, r: r.update(service_date=(date.fromisoformat(r["service_date"]) + timedelta(days=1)).isoformat()) if r["exam_number"] else None)(d)


def f10(d):
    raw = d["home_invoices"].rstrip(b"\r\n")
    d["home_invoices"] = raw[:-5]
    assert d["home_invoices"].endswith(b"2026-")
    return d


def f11(d):
    d[c.COVER] = d[c.COVER].rstrip(b"\n") + b"\nnote,Patient 017 date of birth 03/14/1939 per the home\n"
    return d


def f12(d):
    return edit("orders", lambda i, r: r.update(reason="Fell on 2026-09-28. Hip pain. Too weak to leave the home.") if i == 25 else None)(d)


def f13(d):
    return edit("coverage", lambda i, r: r.update(patient_number=MBI_SHAPED) if i == 12 else None)(d)


def f14(d):
    return edit("exams", lambda i, r: r.update(side="BIL") if i == 60 else None)(d)


FILE_CASES = {"F7": f7, "F8": f8, "F9": f9, "F10": f10, "F11": f11, "F12": f12, "F13": f13, "F14": f14}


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
        return {"seed": seed, "answer": o.answer, "side": o.side, "reasons": o.reasons, "step": o.step, "issues": [first.issue(i) for i in (o.intake.issues if o.intake else [])][:12],
                "report_made": bool(o.report), "same_findings_as_the_good_month": same, "findings": len(o.findings) if o.report else None, "alerts": len(rec.alerts),
                "alert_wrong": rec.alerts[0].get("wrong", "") if rec.alerts else "",
                "forbidden_in_the_alert": sorted({w for m in mails for w in h.forbidden_in(m, seed)} | {w for m in mails for w in SECRETS if w in m})}


class Store:
    """Stands in for the database. While `down`, every write fails, as with a database that does not answer."""

    def __init__(self):
        self.rows, self.down = {}, False

    def save(self, row):
        if self.down:
            raise ConnectionError("the database does not answer")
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
            if name == "M4":
                message = O.replace("|ORD0000001|", "|ORD0000777|").replace("|", "#")
                steps = [message]
            else:
                message = O.replace("|ORD0000001|", "|ORD0000778|")
                steps = ["down", message, "up", message]
            codes, crashed = [], ""
            try:
                for step in steps:
                    if step in ("down", "up"):
                        store.down = step == "down"
                        sim.advance(60)
                        continue
                    for item in reader.take(mllp.SB + step.encode() + mllp.EB + mllp.CR):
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
            return {"replies": codes, "kept": sorted(store.rows), "notes": {k: v["notes"] for k, v in store.rows.items()}, "usable": {k: v.get("usable") for k, v in store.rows.items()},
                    "counts": alerter.state["counts"], "mails": [{"subject": m["subject"], "wrong": next((l for l in m["body"].splitlines() if l.startswith("What is wrong:")), "")} for m in mails],
                    "crashed": crashed, "log": logs[-4:]}
        finally:
            box.stop()
            clock.use(None)


def run_o4(seed: int) -> dict:
    """The disk is full when the report is written. Not to the letter: see the top of this file."""
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        folder = first.good_folder(tmp, seed)
        done = review_run.run(folder, h.CLIENT, tmp / "report", tmp / "state", now=h.NOW, alerter=h.Recorder())
        assert done.report, done.answer
        before = first.folder_bytes(tmp / "report")

        def fault(step):
            if step == "make the workbook":
                raise OSError(errno.ENOSPC, "No space left on device", str(tmp / "report"))

        rec = h.Recorder()
        o = review_run.run(folder, h.CLIENT, tmp / "report", tmp / "state", now=h.NOW, alerter=rec, fault=fault)
        a = rec.alerts[0] if rec.alerts else {}
        return {"built_to_the_letter": False, "answer": o.answer, "side": o.side, "reasons": o.reasons, "step": o.step, "alerts": len(rec.alerts), "alert_wrong": a.get("wrong", ""), "alert_did": a.get("did", ""),
                "alert_todo": a.get("todo", ""), "the_last_report_is_byte_for_byte_the_same": first.folder_bytes(tmp / "report") == before,
                "left_beside_the_report": sorted(p.name for p in tmp.iterdir() if p.name.startswith(".")), "left_in_the_report_folder": sorted(set(p.name for p in (tmp / "report").iterdir()) - set(before))}


def run_o5(seed: int) -> dict:
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        folder = first.good_folder(tmp, seed)
        done = review_run.run(folder, h.CLIENT, tmp / "report", tmp / "state", now=h.NOW, alerter=h.Recorder())
        assert done.report, done.answer
        before = first.folder_bytes(tmp / "report")
        raw = PRICE_FILE.read_bytes()
        cut = raw[:len(raw) // 2]
        while cut.endswith((b"\n", b"\r")) or cut.splitlines()[-1].count(b",") >= raw.splitlines()[0].count(b","):
            cut = cut[:-1]                    # until the file ends in the middle of a row, with no line end
        short = tmp / "prices.csv"
        short.write_bytes(cut)
        rec = h.Recorder()
        o = review_run.run(folder, h.CLIENT, tmp / "report", tmp / "state", now=h.NOW, alerter=rec, price_file=short)
        a = rec.alerts[0] if rec.alerts else {}
        return {"price_rows_kept": len(cut.splitlines()) - 1, "price_rows_in_all": len(raw.splitlines()) - 1, "last_row_fields": cut.splitlines()[-1].count(b",") + 1, "fields_in_a_whole_row": raw.splitlines()[0].count(b",") + 1,
                "answer": o.answer, "side": o.side, "reasons": o.reasons, "step": o.step, "report_made": bool(o.report), "findings": len(o.findings) if o.report else None,
                "same_findings_as_the_good_month": (tuple(sorted((f.key, f.amount, f.total) for f in o.findings)) == h.base_findings(seed)) if o.report else None,
                "notes": [i.reason for i in (o.intake.issues if o.intake else [])],
                "alerts": len(rec.alerts), "alert_wrong": a.get("wrong", ""), "alert_side": a.get("side", ""), "the_last_report_is_byte_for_byte_the_same": first.folder_bytes(tmp / "report") == before}


def main() -> None:
    out = {}
    for name in FILE_CASES:
        out[name] = [run_files(name, seed) for seed in h.SEEDS]
    for name in ("M4", "M5"):
        out[name] = run_message(name)
    out["O4"] = [run_o4(seed) for seed in h.SEEDS]
    out["O5"] = [run_o5(seed) for seed in h.SEEDS]
    print(json.dumps(out, indent=1, default=str))


if __name__ == "__main__":
    main()
