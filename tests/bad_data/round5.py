"""Round 5: a client's own folder, kept for several runs. Made-up data in every test."""
from __future__ import annotations

import csv
import io
from pathlib import Path

from openpyxl import load_workbook

from review import intake
from review import run as review_run

from . import cases as c
from . import harness as h


def rows_of(seed: int = h.SEED_DEFAULT) -> dict[str, list[dict]]:
    d = h.base(seed)
    return {n: c.rows(d[n]) for n in c.FILES}


def as_files(rows: dict[str, list[dict]], columns: dict[str, list[str]] | None = None) -> dict[str, bytes]:
    """Rows into the bytes of the seven files, with a cover sheet that fits them."""
    from review import reader_csv
    d = {}
    for n in c.FILES:
        s = io.StringIO()
        cols = (columns or {}).get(n) or reader_csv.LAYOUT[n]
        w = csv.DictWriter(s, fieldnames=cols, lineterminator="\n")
        w.writeheader()
        for r in rows[n]:
            w.writerow({k: r.get(k, "") for k in cols})
        d[n] = s.getvalue().encode("utf-8")
    d[c.COVER] = c.make_cover(d)
    return d


def keys(findings) -> list[tuple]:
    return sorted((f.key, f.amount, f.total) for f in findings)


class Client:
    """One client: the folder with what the client told us, the state folder and the report folder. They stay between runs."""

    def __init__(self, tmp: Path, client: str = h.CLIENT):
        self.tmp, self.client = Path(tmp), client
        self.about = self.tmp / "about"
        self.about.mkdir(parents=True, exist_ok=True)
        self.runs = 0
        self.rec = None

    def write(self, name: str, text: str) -> "Client":
        (self.about / name).write_text(text, encoding="utf-8", newline="\n")
        return self

    def rules(self, *lines: str) -> "Client":
        """Each line: rule,what,value,why. The name and the day are added."""
        return self.write("rules.csv", "rule,what,value,why,who,when\n" + "".join(f"{ln},A. Owner,2026-12-20\n" for ln in lines))

    def answer(self, o, qid: str, answer: str = "go-on") -> None:
        assert any(i.qid == qid for i in o.intake.issues), (qid, [i.qid for i in o.intake.issues])
        intake.About(self.about).add_answer(o.intake.cover["period_start"].isoformat(), qid, answer, "Ehi", "2026-12-01")

    def run(self, d: dict[str, bytes], **kw):
        self.runs += 1
        folder = self.tmp / f"in-{self.runs}"
        folder.mkdir()
        for stem, raw in d.items():
            (folder / f"{stem}.csv").write_bytes(raw)
        self.rec = h.Recorder()
        return review_run.run(folder, self.client, self.tmp / "report", self.tmp / "state", about=self.about, now=h.NOW, alerter=self.rec, **kw)

    def report(self) -> dict[str, bytes]:
        folder = self.tmp / "report"
        return {p.name: p.read_bytes() for p in folder.iterdir()} if folder.is_dir() else {}

    def workbook(self):
        return load_workbook(self.tmp / "report" / review_run.WORKBOOK_NAME)

    def summary_text(self) -> str:
        """The summary's words. The small PDF writer keeps each line of text as a plain string."""
        from review import pdf
        return " ".join(line for page in pdf.read_text(self.report()[review_run.SUMMARY_NAME]) for line in page)


def tab_text(wb, name: str) -> str:
    return "\n".join(str(v) for row in wb[name].iter_rows(values_only=True) for v in row if v is not None)
