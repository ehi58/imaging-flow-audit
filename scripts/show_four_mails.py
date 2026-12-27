"""Show four alert mails as they arrive in the lab's stand-in mailbox. Made-up data only. No mail leaves this PC.

    .venv/Scripts/python scripts/show_four_mails.py --out <folder>

It plays four things with the real programs and a pretend clock:

    1. files not usable     the claims file was cut off halfway (case F22a of the plan)
    2. a question first     a column has another name (case F10a)
    3. our side failed      our own price list is missing (case O01)
    4. no sign of life      the main alert program stops, and the watchdog says so (case O10)

The mails go over SMTP to lab/services/mailbox.py on 127.0.0.1. The folder gets the four mails as text
files, the mailbox's own page (index.html), the message for the client, and the one-page answer.
"""
from __future__ import annotations

import argparse
import shutil
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
for p in (str(ROOT), str(ROOT / "src"), str(ROOT / "tests")):
    if p not in sys.path:
        sys.path.insert(0, p)

from bad_data import cases as c  # noqa: E402
from bad_data import harness as h  # noqa: E402
from lab.services.mailbox import Mailbox  # noqa: E402
from monitor import clock  # noqa: E402
from monitor.alerts import core, mail, watchdog  # noqa: E402
from review import intake, readiness, run as review_run  # noqa: E402

T0 = datetime(2026, 12, 1, 14, 12, tzinfo=timezone.utc)   # 9:12 AM in New York
NAMES = ["1-files-not-usable.txt", "2-a-question-first.txt", "3-our-side-failed.txt", "4-no-sign-of-life.txt"]


def case(ident: str) -> c.Case:
    return next(k for k in c.FILE_CASES if k.id == ident)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, required=True)
    out = ap.parse_args().out
    out.mkdir(parents=True, exist_ok=True)
    sim = clock.SimClock(T0)
    clock.use(sim)
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        box = Mailbox(tmp / "mailbox")
        try:
            alerter = core.Alerter(tmp / "outbox", mail.sender_for(port=box.port), sim)
            dog = watchdog.Watchdog(tmp / "outbox", watchdog.own_sender(port=box.port), sim)

            def step(seconds: int = 60, main_runs: bool = True) -> None:
                for _ in range(seconds):
                    sim.advance(1)
                    if main_runs:
                        alerter.tick()
                    dog.tick()

            local = lambda: sim.real_now().astimezone(ZoneInfo(core.ZONE))  # noqa: E731  the run's time as the owner reads it
            alerter.tick()
            # Three clients, so that no mail is folded into another one.
            o1, _ = h.run_case(case("F22a"), h.SEEDS[0], tmp / "one", alerter, now=local())
            step()
            o2 = review_run.run(h.write_case(case("F10a"), h.SEEDS[0], tmp / "two" / "in") or tmp / "two" / "in", "004", tmp / "two" / "report", tmp / "two" / "state", now=local(), alerter=alerter)
            step()
            (tmp / "three" / "in").mkdir(parents=True)
            for stem, raw in h.base(h.SEEDS[0]).items():      # the good month, as it is
                (tmp / "three" / "in" / f"{stem}.csv").write_bytes(raw)
            o3 = review_run.run(tmp / "three" / "in", "005", tmp / "three" / "report", tmp / "three" / "state", now=local(), alerter=alerter, price_file=tmp / "no-such-prices.csv")
            step()
            assert len(box.mails()) == 3, [m["subject"] for m in box.mails()]
            step(200, main_runs=False)          # the main program is gone; only the watchdog runs
            mails = box.mails()
            assert len(mails) == 4, [m["subject"] for m in mails]
            for name, m in zip(NAMES, mails):
                (out / name).write_text(f"From: {m['from']}\nTo: {m['to']}\nSubject: {m['subject']}\nKept by the stand-in mailbox at: {m['kept']}\n\n{m['body']}", encoding="utf-8", newline="\n")
                print(f"--- {name}\nSubject: {m['subject']}\n\n{m['body']}")
            shutil.copy(box.page(), out / "mailbox.html")
            shutil.copy(o1.folder / review_run.MESSAGE, out / "message-for-the-client.txt")
            pdf = next(o1.folder.glob("*.pdf"), None)
            if pdf is None:
                result = intake.check(tmp / "one" / "in", today=c.TODAY)
                (out / "can-we-use-these-files.pdf").write_bytes(readiness.one_page(result))
            else:
                shutil.copy(pdf, out / "can-we-use-these-files.pdf")
            print("answers:", o1.answer, "|", o2.answer, "|", o3.answer)
            print("in the run's folder of the first:", sorted(p.name for p in o1.folder.iterdir()))
        finally:
            box.stop()
            clock.use(None)


if __name__ == "__main__":
    main()
