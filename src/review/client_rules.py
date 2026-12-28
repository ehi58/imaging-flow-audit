"""The client's own rules: `rules.csv` in the client's folder.

    rule,what,value,why,who,when

    never-billed   exams that the client doesn't bill on purpose. `what` is exam, home or code.
                   The checks E17 and E18 stay silent for them. A bill for such an exam is a finding (check E29).
    leave-out      a home, a payer or a code that this review doesn't look at. `what` is home, payer or code.

What holds for every rule (docs/error-catalog.md, "The client's own rules"):

- Nothing is left out silently. Each rule is named in the summary and in the workbook, with its number of exams.
- A rule takes findings out. It takes no record out: the checks read every record as before.
- A rule never hides a finding that was shown before. Such a finding stays, with the client's reason, name and day.
- A word that is not ours stops the run, as our side, and the text names the line. Nothing is guessed.
"""
from __future__ import annotations

import csv
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

NAME = "rules.csv"
COLUMNS = ["rule", "what", "value", "why", "who", "when"]
NEVER, LEAVE = "never-billed", "leave-out"
WHAT = {NEVER: ("exam", "home", "code"), LEAVE: ("home", "payer", "code")}
SILENT_FOR_NEVER = ("E17", "E18")       # the checks that list what was never billed
MANY = 0.10                             # rules that take out more than this share of the finished exams are a question
SHOWN = "shown"                         # the folder, under the state folder, with the findings of each report


class RulesTrouble(ValueError):
    """A line of the client's file that we can't read. `text` names the file and the line, and holds no value from a cell."""

    def __init__(self, text: str, todo: str = ""):
        super().__init__(text)
        self.text, self.todo = text, todo or f"correct that line of {NAME} in the client's folder. Then run it again with the same command."


def home_key(name: str) -> str:
    return " ".join(str(name or "").split()).casefold()


@dataclass(frozen=True)
class Rule:
    line: int
    rule: str
    what: str
    value: str
    why: str
    who: str
    when: str

    @property
    def where(self) -> str:
        """The exams of the rule, in words: "at Home G", "with code 93005", "paid by Medicaid", or "X-0002"."""
        return {"exam": self.value, "home": f"at {self.value}", "code": f"with code {self.value}", "payer": f"paid by {self.value}"}[self.what]

    @property
    def said(self) -> str:
        return f"You said: \"{self.why}\" ({self.who}, {self.when})." if self.why else f"You gave no reason ({self.who}, {self.when})."

    def takes(self, month, exam) -> bool:
        if self.what == "exam":
            return exam.exam_number == self.value
        if self.what == "code":
            return exam.exam_done == self.value
        if self.what == "home":
            trip = month.trip(exam.trip_number)
            return home_key(self.value) in (home_key(exam.home), home_key(trip.home if trip else ""))
        return payer_of(month, exam) == self.value


def payer_of(month, exam) -> str:
    """Who the exam was billed to, or who covers the patient on that day when there is no bill."""
    lines = month.lines_for_exam(exam)
    if lines:
        return lines[0].payer
    cov = month.coverage_on(exam.patient_number, exam.exam_date) if exam.exam_date else None
    return cov.payer if cov else ""


def read(about, words=None) -> list[Rule]:
    """The rules of the client's folder. No folder, no file, or a file with headings only: no rules.

    `words(kind, theirs)` is the client's word list, so that a payer may be written in the client's own word."""
    from .intake import WORDS, parse_day

    if about is None:
        return []
    folder = getattr(about, "folder", about)
    if folder is None or not (Path(folder) / NAME).exists():
        return []
    if words is None:
        from .intake import About
        words = (about if hasattr(about, "word") else About(folder)).word
    payers = {p.lower(): p for p in WORDS[("claims", "payer")]}
    out: list[Rule] = []
    with (Path(folder) / NAME).open(newline="", encoding="utf-8-sig") as f:
        reader = csv.reader(f)
        head = [c.strip().lower() for c in next(reader, [])]
        if head != COLUMNS:
            raise RulesTrouble(f"{NAME}, line 1: the headings are not ours. They are: {','.join(COLUMNS)}.")
        for row in reader:
            n = reader.line_num
            if not any(c.strip() for c in row):
                continue
            if len(row) != len(COLUMNS):
                raise RulesTrouble(f"{NAME}, line {n}: the line has {len(row)} fields. It needs {len(COLUMNS)}. A comma inside a text needs quotes around the text.")
            rule, what, value, why, who, when = (c.strip() for c in row)
            rule, what = rule.lower(), what.lower()
            if rule not in WHAT:
                raise RulesTrouble(f"{NAME}, line {n}: the word in the column rule is not one of ours. Our words are: {', '.join(WHAT)}.")
            if what not in WHAT[rule]:
                raise RulesTrouble(f"{NAME}, line {n}: the word in the column what does not go with the rule {rule}. It takes: {', '.join(WHAT[rule])}.")
            if not value:
                raise RulesTrouble(f"{NAME}, line {n}: the column value is empty.")
            if not who or not when:
                raise RulesTrouble(f"{NAME}, line {n}: a rule needs the name of who said it and the day, in the columns who and when.")
            day, how = parse_day(when)
            if day is None or how != "iso":
                raise RulesTrouble(f"{NAME}, line {n}: the day in the column when is not written as 2026-12-28.")
            if what == "code":
                value = value.upper()
            if what == "payer":
                ours = payers.get(value.lower())
                if ours is None and words is not None:
                    w = words("payer:claims", value) or words("payer:coverage", value)
                    ours = w["ours"] if w and w["ours"] in payers.values() else None
                if ours is None:
                    raise RulesTrouble(f"{NAME}, line {n}: the payer in the column value is not one of ours, and it is not in the client's word list. Ours are: {', '.join(payers.values())}.")
                value = ours
            out.append(Rule(n, rule, what, value, why, who, when))
    return out


def taken(month, rules: list[Rule]) -> dict[int, list[str]]:
    """The line of each rule -> the finished exams it names, in the order of the file."""
    return {r.line: [e.exam_number for e in month.finished() if r.takes(month, e)] for r in rules}


@dataclass
class Applied:
    """What the rules did in one month."""
    rules: list[Rule] = field(default_factory=list)
    exams: dict[int, list[str]] = field(default_factory=dict)      # the line of a rule -> its finished exams
    out: dict[int, int] = field(default_factory=dict)              # the line of a rule -> findings it took out
    kept: list[tuple] = field(default_factory=list)                # (finding, rule): shown before, so it stays
    finished: int = 0

    @property
    def left_out(self) -> set[str]:
        """The finished exams that a rule `leave-out` names. The review does not count them as compared."""
        return {x for r in self.rules if r.rule == LEAVE for x in self.exams.get(r.line, [])}

    @property
    def all_taken(self) -> set[str]:
        return {x for r in self.rules for x in self.exams.get(r.line, [])}

    @property
    def too_many(self) -> bool:
        return bool(self.finished) and len(self.all_taken) > MANY * self.finished

    def sentence(self, r: Rule) -> str:
        n = len(self.exams.get(r.line, []))
        if not n:
            return f"Your rule fits no exam of this month: {r.rule}, {r.what} {r.value}. {r.said}"
        exams = f"exam {r.value}" if r.what == "exam" else f"{n} exam{'s' if n != 1 else ''} {r.where}"
        lead = "Left out by your rule" if r.rule == LEAVE else "Not listed as never billed, by your rule"
        return f"{lead}: {exams}. {r.said}"

    def sentences(self) -> list[str]:
        out = [self.sentence(r) for r in self.rules]
        if self.kept:
            n = len(self.kept)
            out.append(f"{n} finding{'s stay' if n != 1 else ' stays'} in the list against a rule of yours, because {'they were' if n != 1 else 'it was'} in an earlier report. Each one says so.")
        return out


def _exam_of(month, finding):
    return month.exam(finding.subject[5:]) if finding.subject.startswith("Exam ") else None


def _hides(rule: Rule, month, finding) -> bool:
    exam = _exam_of(month, finding)
    if rule.rule == NEVER:
        return finding.check in SILENT_FOR_NEVER and exam is not None and rule.takes(month, exam)
    if exam is not None:
        return rule.takes(month, exam)
    # A finding about a trip, or about a bill with no exam on file: by what the finding itself says.
    if rule.what == "home":
        return bool(finding.home) and home_key(finding.home) == home_key(rule.value)
    if rule.what == "payer":
        return bool(finding.payer) and {p.strip() for p in finding.payer.split(",")} == {rule.value}
    if rule.what == "code" and finding.subject.startswith("Trip "):
        on = month.finished_on_trip(finding.subject[5:])
        return bool(on) and all(e.exam_done == rule.value for e in on)
    return False


def apply(month, results: list, findings: list, rules: list[Rule], shown: set[str] | None = None) -> tuple[list, Applied]:
    """Take out the findings that a rule names, and say what each rule did. A finding of `shown` stays, with the client's words.

    `results` is changed in place, so that the tab "What we checked" counts what the list holds. Returns the findings, numbered again."""
    done = Applied(list(rules), taken(month, rules) if rules else {}, {r.line: 0 for r in rules}, [], len(month.finished()))
    if not rules:
        return findings, done
    shown = shown or set()
    gone: set[int] = set()
    for f in findings:
        rule = next((r for r in rules if _hides(r, month, f)), None)
        if rule is None:
            continue
        if f.key in shown:
            f.what += (f" A rule of yours would take this finding out. {rule.said} It was in an earlier report, so it stays in this list.")
            done.kept.append((f, rule))
            continue
        gone.add(id(f))
        done.out[rule.line] += 1
    kept = [f for f in findings if id(f) not in gone]
    for r in results:
        r.findings = [f for f in r.findings if id(f) not in gone]
    for i, f in enumerate(kept, 1):
        f.number = i
    return kept, done


# ---- the findings of each report: a rule never hides one of them

def shown_file(state: Path, client: str, period: str) -> Path:
    return Path(state) / SHOWN / f"{client}-{period or 'no-period'}.csv"


def read_shown(state: Path, client: str, period: str) -> set[str]:
    p = shown_file(state, client, period)
    if not p.exists():
        return set()
    with p.open(newline="", encoding="utf-8") as f:
        return {r["finding"] for r in csv.DictReader(f)}


def add_shown(state: Path, client: str, period: str, findings: list, run_id: str, today: date) -> None:
    """Write down the findings of a report, once each: the finding's key, the run and the day."""
    p = shown_file(state, client, period)
    have = read_shown(state, client, period)
    new = [f for f in findings if f.key not in have]
    if not new:
        return
    p.parent.mkdir(parents=True, exist_ok=True)
    first = not p.exists()
    with p.open("a", newline="", encoding="utf-8") as f:
        w = csv.writer(f, lineterminator="\n")
        if first:
            w.writerow(["finding", "run", "day"])
        for x in new:
            w.writerow([x.key, run_id, today.isoformat()])
