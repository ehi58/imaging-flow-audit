"""Run the cases of `cases.py` through the real code. Shared by the tests of each part."""
from __future__ import annotations

import csv
import io
import re
import sys
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
for p in (str(ROOT), str(ROOT / "src")):
    if p not in sys.path:
        sys.path.insert(0, p)

from review import intake, reader_csv, run as review_run, sample_plan  # noqa: E402
from review.checks import run_all  # noqa: E402
from review.generate import SEED_DEFAULT  # noqa: E402
from review.prices import Prices  # noqa: E402
from review.settings import Settings  # noqa: E402

from . import cases as c  # noqa: E402

SEEDS = [SEED_DEFAULT, 5]   # the sample's own seed, and a second one that the sample plan can plant
NOW = datetime(2026, 12, 1, 14, 12, tzinfo=timezone.utc)   # the files came in on c.TODAY, at 9:12 AM in New York
CLIENT = "003"


class Recorder:
    """Stands in for the alerter: it keeps what it was told."""

    def __init__(self):
        self.alerts, self.counts, self.solved_calls = [], [], []

    def raise_(self, **alert):
        self.alerts.append(alert)

    def count(self, what, kind=""):
        self.counts.append((what, kind))

    def solved(self, client, period):
        self.solved_calls.append((client, period))


@lru_cache(maxsize=None)
def base(seed: int) -> dict[str, bytes]:
    """The made-up month of one seed, as the bytes of its seven files and its cover sheet."""
    rows, _, _ = sample_plan.planted_month(seed)
    out = {}
    for name, columns in reader_csv.LAYOUT.items():
        s = io.StringIO()
        w = csv.DictWriter(s, fieldnames=columns, lineterminator="\n")
        w.writeheader()
        for row in rows.get(name, []):
            w.writerow({col: row.get(col, "") for col in columns})
        out[name] = s.getvalue().encode("utf-8")
    out[c.COVER] = c.make_cover(out)
    return out


@lru_cache(maxsize=None)
def base_findings(seed: int) -> tuple:
    d = base(seed)
    rows = {n: c.rows(d[n]) for n in c.FILES}
    _, found = run_all(reader_csv.month_from_rows(rows), Prices(), Settings())
    return tuple(sorted((f.key, f.amount, f.total) for f in found))


def recount(d: dict[str, bytes]) -> bytes:
    """The cover sheet as the client would fill it in from the changed files. It reads amounts as a person would."""
    lines = [l for l in d[c.COVER].decode().splitlines() if not l.startswith(("rows_", "total_"))]
    for name in c.FILES:
        lines.append(f"rows_{name},{len(c.rows(d[name]))}")
    total = sum(float(re.sub(r"[$,]", "", r["allowed_amount"])) for r in c.rows(d["claims"]) if r["allowed_amount"])
    return ("\n".join(lines) + f"\ntotal_allowed_amount,{total:.2f}\n").encode()


def write_case(case: c.Case, seed: int, folder: Path) -> Path | None:
    """Write the case's files into `folder`. Returns the client's folder when the case has a word list."""
    d = case.change(dict(base(seed))) if case.change else dict(base(seed))
    if case.recount:
        d[c.COVER] = recount(d)
    folder.mkdir(parents=True, exist_ok=True)
    for name, raw in d.items():
        (folder / f"{name}.csv").write_bytes(raw)
    if not case.words:
        return None
    about = intake.About(folder.parent / "about")
    for kind, theirs, ours in case.words:
        about.add_word(kind, theirs, ours, "Ehi", "2026-11-20")
    return about.folder


def run_case(case: c.Case, seed: int, tmp: Path, alerter=None, **kw):
    about = write_case(case, seed, tmp / "in")
    alerter = alerter if alerter is not None else Recorder()
    o = review_run.run(tmp / "in", CLIENT, tmp / "report", tmp / "state", about=about, now=kw.pop("now", NOW), alerter=alerter, **kw)
    return o, alerter


def identifiers(seed: int) -> set[str]:
    """Every patient, exam, order, trip and claim number of the month, and every home. None may be in a mail."""
    d = base(seed)
    out = set()
    for name in c.FILES:
        for r in c.rows(d[name]):
            for col in ("patient_number", "exam_number", "order_number", "trip_number", "claim_number", "home"):
                if r.get(col):
                    out.add(r[col])
    return out


FORBIDDEN_ALWAYS = [c.PLANTED_NAME, c.MADE_UP_SSN, c.CMS_EXAMPLE_MBI, c.CMS_EXAMPLE_MBI.replace("-", ""), "1931-02-03", "555-0100", "Completed", "MEDICARE PART B", "9PXR-0001", "9IDTF-0001", "Other home"]


def forbidden_in(text: str, seed: int) -> list[str]:
    """What rule P2 forbids and this text holds. Empty when the text is clean."""
    hits = [v for v in FORBIDDEN_ALWAYS if v in text]
    hits += [v for v in identifiers(seed) if re.search(rf"(?<![\w-]){re.escape(v)}(?![\w-])", text)]
    return sorted(set(hits))


def alert_text(alert: dict) -> str:
    return "\n".join(str(v) for v in alert.values())
