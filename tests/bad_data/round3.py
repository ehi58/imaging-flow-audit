"""Round 3: helpers for the cases that a real company or a real system could send. Made-up data only.

The cases came from a trial of 87 things on the code of round 2 (commit d0fa36f): 26 of them broke.
Each test file of round 3 names its cases and the answer each must get. They were committed before the code.
"""
from __future__ import annotations

import csv
import io
import tempfile
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from bad_data import cases as c
from bad_data import harness as h
from review import reader_csv
from review import run as review_run

L = reader_csv.LAYOUT
DATES = {"orders": ["order_date"], "exams": ["exam_date"], "trips": ["trip_date"], "reports": ["date_signed"], "coverage": ["start", "end", "skilled_stay_start", "skilled_stay_end"],
         "claims": ["service_date"], "home_invoices": ["invoice_date"]}


def rows(raw: bytes) -> list[dict]:
    return list(csv.DictReader(io.StringIO(raw.decode("utf-8"))))


def dump(rs: list[dict], cols: list[str]) -> bytes:
    s = io.StringIO()
    w = csv.DictWriter(s, fieldnames=cols, lineterminator="\n")
    w.writeheader()
    w.writerows(rs)
    return s.getvalue().encode()


def edit(d: dict, name: str, fn) -> dict:
    d[name] = dump([x for x in (fn(i, dict(r)) for i, r in enumerate(rows(d[name]))) if x], L[name])
    return d


def col(name: str, k: str, fn):
    return lambda d: edit(d, name, lambda i, r: {**r, k: fn(i, r[k])})


def recount(d: dict) -> dict:
    d[c.COVER] = h.recount(d)
    return d


def cover(d: dict, **kw) -> dict:
    out = []
    for line in d[c.COVER].decode().splitlines():
        k = line.split(",")[0]
        out.append(f"{k},{kw[k]}" if k in kw else line)
    d[c.COVER] = ("\n".join(out) + "\n").encode()
    return d


def shift(d: dict, days: int, **cov) -> dict:
    """The same month, moved by a number of days. Every date of every file moves."""
    move = lambda v: (date.fromisoformat(v) + timedelta(days=days)).isoformat()  # noqa: E731
    for name, cols in DATES.items():
        edit(d, name, lambda i, r: {**r, **{k: move(r[k]) if r[k] else r[k] for k in cols}})
    return cover(d, **cov)


def money(fn):
    """Change every allowed amount, and let the cover sheet's total agree."""
    return lambda d: recount(col("claims", "allowed_amount", lambda i, v: f"{fn(float(v)):.2f}" if v else v)(d))


COUNTY = {"Florida": "Alachua", "Texas": "Bexar", "New York": "Albany", "Oklahoma": "Tulsa"}     # a county of each state that no price area names


def homes_csv(homes: dict[str, tuple[str, str]]) -> str:
    import io
    s = io.StringIO()
    w = csv.writer(s, lineterminator="\n")
    w.writerow(["home", "state", "county"])
    for h_, (state, county) in homes.items():
        w.writerow([h_, state, county])
    return s.getvalue()


def sample_homes(renamed: dict[str, str] | None = None) -> dict[str, tuple[str, str]]:
    """The sample company's eight homes, as its homes.csv would have them. `renamed`: a home under another name."""
    renamed = renamed or {}
    return {renamed.get(f"Home {x}", f"Home {x}"): ("Florida", "Alachua") for x in "ABCDEFGH"}


def run(d: dict, *, now: datetime = h.NOW, client: str = h.CLIENT, client_settings: dict | None = None, answers: list[tuple[str, str]] = (), seed: int = h.SEED_DEFAULT,
        homes: dict[str, tuple[str, str]] | None = None, **kw):
    """One whole run with its report. Returns (outcome, recorder, what the report folder holds)."""
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        (tmp / "in").mkdir()
        for stem, raw in d.items():
            (tmp / "in" / f"{stem}.csv").write_bytes(raw)
        about = None
        if client_settings is not None or answers or homes is not None:
            about = tmp / "about"
            about.mkdir()
            if client_settings is not None:
                (about / "settings.csv").write_text("what,value\n" + "".join(f"{k},{v}\n" for k, v in client_settings.items()), encoding="utf-8")
                state = client_settings.get("state", "")
                if homes is None and state:
                    # Since round 4 a client with a folder of its own has a homes.csv: the county of each home finds Medicare's price area.
                    homes = {x: (state, COUNTY.get(state, "Any")) for x in sorted({r["home"] for r in rows(d["exams"])})}
            if homes is not None:
                (about / "homes.csv").write_text(homes_csv(homes), encoding="utf-8")
        rec = h.Recorder()
        o = review_run.run(tmp / "in", client, tmp / "report", tmp / "state", about=about, now=now, alerter=rec, **kw)
        for qid, answer in answers:
            from review import intake
            period = next((i for i in o.intake.issues if i.qid == qid), None)
            assert period is not None, (qid, [i.qid for i in o.intake.issues])
            intake.About(about).add_answer(o.intake.cover["period_start"].isoformat(), qid, answer, "Ehi", "2026-12-01")
        if answers:
            rec = h.Recorder()
            o = review_run.run(tmp / "in", client, tmp / "report", tmp / "state", about=about, now=now, alerter=rec, **kw)
        files = {p.name: p.read_bytes() for p in (tmp / "report").iterdir()} if (tmp / "report").is_dir() else {}
        same = (tuple(sorted((f.key, f.amount, f.total) for f in o.findings)) == h.base_findings(seed)) if o.report else None
        return o, rec, files, same


def top(o, reason: str):
    return next(i for i in o.intake.issues if i.reason == reason)


def mail_text(rec) -> str:
    return "\n".join(h.alert_text(a) for a in rec.alerts)


JANUARY_2027 = dict(days=92, period_start="2027-01-01", period_end="2027-01-31", bills_through="2027-02-28")
# Round 4 brought the prices of 2027. A month that we hold no list for is now January 2028.
JANUARY_2028 = dict(days=457, period_start="2028-01-01", period_end="2028-01-31", bills_through="2028-02-29")
MAY_2026 = dict(days=-153, period_start="2026-05-01", period_end="2026-05-31", bills_through="2026-06-30")
OCTOBER_2025 = dict(days=-365, period_start="2025-10-01", period_end="2025-10-31", bills_through="2025-11-30")
MARCH_2026 = dict(days=-214, period_start="2026-03-01", period_end="2026-03-31", bills_through="2026-04-30")
NOW_2027 = datetime(2027, 3, 2, 14, 12, tzinfo=timezone.utc)
NOW_2028 = datetime(2028, 3, 2, 14, 12, tzinfo=timezone.utc)
NOW_2026_JULY = datetime(2026, 7, 1, 14, 12, tzinfo=timezone.utc)
NOW_2025 = datetime(2025, 12, 2, 14, 12, tzinfo=timezone.utc)
NOW_2026_MAY = datetime(2026, 5, 2, 14, 12, tzinfo=timezone.utc)
