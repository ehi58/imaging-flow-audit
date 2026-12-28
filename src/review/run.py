"""One run of the billing review on a client's files. Every run ends with one clear answer.

    python -m review.run <folder with the files> --client 003 --out <report folder> --state <state folder>
                         [--about <the client's folder>] [--mail]

    done                 everything was used; the report is in the report folder
    done, with notes     the same, and the first tab of the workbook lists each note
    a question first     no report; the question and a message for the client are in the run's folder
    files not usable     no report; the reason and a message for the client are in the run's folder
    our side failed      no report; the last report is unchanged; the step that failed is named

Rules it keeps:
- It only reads the client's files. It never changes, moves or copies them.
- No half results. The report is written into a temporary folder and put in place in one move at the end.
  An old report is never mixed with a new one.
- Each run has a folder under <state>/runs/. It says how the run ended. A run that was cut off (the power
  went out, the program was killed) is found at the next start and reported as "our side failed".
- An alert holds file names, column names, row numbers and counts. It holds no value from a cell
  (docs/lab/rules.md, P2). The list with values stays in the run's folder.
"""
from __future__ import annotations

import csv
import errno
import json
import os
import shutil
import threading
from dataclasses import dataclass, field, replace
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from . import agreed, charges, client_codes, client_rules, intake, known as known_exams, places, readiness, reader_csv, together
from .checks import CheckFailed, FindingTwice, run_all
from .findings import totals
from .intake import DONE, NOT_USABLE, NOTES, OURS, QUESTION, UNKNOWN
from . import price_lists
from .prices import PRICE_FILE, PriceBook, Prices
from .settings import SettingNotOurs, Settings, StateNotKnown, for_client
from .summary import TooLong, build_summary
from .workbook import build_workbook

OUR_SIDE = "our side failed"
WORKBOOK_NAME, SUMMARY_NAME = "billing-review.xlsx", "billing-review-summary.pdf"
STEPS = ["check the files", "read the prices", "run the checks", "make the workbook", "make the summary", "put the report in place"]
SUBJECT = {QUESTION: "A question first", NOT_USABLE: "Files not usable", OUR_SIDE: "Our side failed"}
DETAILS, MESSAGE = "details.csv", "message-for-the-client.txt"
MADE_UP = "Made-up data."


class OurSide(RuntimeError):
    def __init__(self, reason: str, text: str, todo: str):
        super().__init__(text)
        self.reason, self.text, self.todo = reason, text, todo


@dataclass
class Outcome:
    answer: str
    run: str
    side: str = ""
    reasons: list[str] = field(default_factory=list)
    step: str = ""
    intake: intake.Intake | None = None
    findings: list = field(default_factory=list)
    totals: dict = field(default_factory=dict)
    alert: dict | None = None
    folder: Path | None = None     # the run's folder
    report: Path | None = None     # the report folder, when a report was made
    charges: list = field(default_factory=list)    # "Your price list": codes with a charge below Medicare's price. In no total
    rules: client_rules.Applied | None = None       # what the client's own rules did in this month


# Which files each billing check reads. The question about too many findings of one kind names them.
READS = {
    "E02": ["exams", "claims"], "E04": ["exams", "orders"], "E09": ["exams", "reports"], "E11": ["exams", "claims"], "E12a": ["claims", "trips", "exams"],
    "E12b": ["claims", "trips", "exams"], "E12c": ["claims", "trips", "coverage", "exams"], "E14": ["exams", "orders"], "E16": ["claims", "exams", "trips"],
    "E17": ["exams", "claims", "trips", "reports", "coverage", "home_invoices"], "E18": ["exams", "claims", "trips", "coverage"], "E19": ["exams", "claims"],
    "E20": ["exams", "coverage", "home_invoices"], "E21": ["exams", "claims", "reports"], "E22": ["exams", "claims"], "E23a": ["exams", "claims", "trips"],
    "E23b": ["claims", "trips", "exams"], "E24": ["claims", "exams", "trips", "home_invoices"], "E25": ["exams", "orders"], "E26": ["exams", "claims"],
    "E27": ["exams", "orders"], "E28": ["exams", "reports"], "E29": ["exams", "claims"],
}


NEVER_BILLED = ("E17", "E18")     # the checks that list what was never billed: an exam, or its fees


def too_many(result: intake.Intake, results, finished: int, about: Path | intake.About | None) -> list[intake.Issue]:
    """Ask first when one check flags far more exams than it does in any good month. An answer counts for that month only.

    The limits are in review/together.py, each beside what 64 good months showed. The questions are added to `result`.
    """
    about = about if isinstance(about, intake.About) else intake.About(about)
    start = result.cover.get("period_start")
    period = start.isoformat() if start else ""
    out = []
    # What was already said is not asked again: a file that has no rows, as the cover sheet says, and an answer
    # "go-on" to a question that said "the review will list every exam that was never billed".
    stated_empty = {i.file.removesuffix(".csv") for i in result.issues if i.reason == "NOTE-NO-ROWS-AS-STATED"}
    never_billed_answered = any(i.reason in ("FEW-EXAMS-BILLED", "HOME-FEW-BILLED") and i.answer == "go-on" for i in result.issues)
    for r in results:
        n = len(r.findings)
        if not finished or n / finished <= together.many_limit(r.check):
            continue
        if stated_empty & set(READS.get(r.check, [])) or (never_billed_answered and r.check in NEVER_BILLED):
            continue
        usual = together.MANY_MEASURED.get(r.check, 0.0)
        files = " and ".join(f"{f}.csv" for f in READS.get(r.check, ["exams"]))
        issue = intake.Issue(intake.QUESTION_LEVEL, "TOO-MANY-OF-ONE-KIND", UNKNOWN, "", r.check, [],
                             f"{n:,} findings of one kind for {finished:,} finished exams: \"{r.title}\" (check {r.check}). In a good month it is at most {max(1, round(usual * finished))}. "
                             f"Either a file is short or a column is wrong, or this is really so. The check reads {files}.",
                             "Look at these files with the client. If they are right, answer go-on. The answer counts for this month only.", qid=f"TOO-MANY-OF-ONE-KIND:{r.check}")
        got = about.answer(period, issue.qid)
        if got:
            issue.level, issue.answer, issue.answered_by = intake.NOTE_LEVEL, got["answer"], f"{got['who']}, {got['when']}"
        result.issues.append(issue)
        out.append(issue)
    return out


def amounts_fit(result: intake.Intake, month, prices: Prices, about: intake.About | Path | None = None, state: str = "", register: Path | None = None) -> intake.Issue | None:
    """Ask first when the file's own allowed amounts do not fit our price list, and say what it looks like.

    Only paid lines of traditional Medicare have a public price. A good month fits in full (`together.AMOUNTS_MEASURED`).
    The question holds counts and a share of our list, never an amount from the file."""
    about = about if isinstance(about, intake.About) else intake.About(about)
    lines = [(l, prices.line_price(l)) for l in month.claims if l.status == "paid" and l.payer == "Medicare" and l.allowed_amount is not None]
    lines = [(l, p) for l, p in lines if p]
    if len(lines) < together.AMOUNTS_LEAST:
        return None
    off = [(l, p) for l, p in lines if abs(l.allowed_amount - p) >= 0.005]
    if len(off) <= together.AMOUNTS_MAY_DIFFER:
        return None
    trips, exams = [x for x in lines if x[0].is_trip_fee], [x for x in lines if not x[0].is_trip_fee]
    trips_off, exams_off = [x for x in off if x[0].is_trip_fee], [x for x in off if not x[0].is_trip_fee]
    ratios = sorted(l.allowed_amount / p for l, p in off)
    middle = ratios[len(ratios) // 2]
    alike = sum(1 for r in ratios if abs(r - middle) <= 0.02 * middle) >= 0.8 * len(ratios)
    def fits_another(line, test) -> bool:
        """The amount is our list's price for another line than this one: the same code with other modifiers, or another code."""
        for p in prices.at(line).rows:
            for mods in ((), ("TC",), ("26",)):
                other = replace(line, code=p.code, modifiers=mods)
                if test(p.code, mods) and not other.is_trip_fee and (prices.line_price(other) or 0) and abs(line.allowed_amount - prices.line_price(other)) < 0.005:
                    return True
        return False

    same_code = sum(1 for l, _ in exams_off if fits_another(l, lambda code, mods, l=l: code == l.code and set(mods) != set(l.modifiers) & {"TC", "26"}))
    other_code = sum(1 for l, _ in exams_off if fits_another(l, lambda code, mods, l=l: code != l.code))
    if same_code >= 0.8 * len(off):
        looks = "They carry our price for the same code with another modifier, such as the price of the scan alone on a line with no TC: perhaps the file lost modifiers."
    elif other_code >= 0.8 * len(off):
        looks = "They carry our price for another code: perhaps the column code or the column allowed_amount was moved or mixed."
    elif trips_off and len(trips_off) >= 0.8 * len(trips) and len(exams_off) <= 0.05 * max(1, len(exams)):
        looks = "The trip fee does not fit, the exam prices do: perhaps the trip fee of another state or of another time."
        other = _state_whose_trip_fee_fits(trips_off, month, prices, state, register)
        if other:
            looks += f" It fits our list for {other}."
    elif _area_whose_prices_fit(off, month, state, register):
        looks = f"They carry Medicare's prices for another place: {_area_whose_prices_fit(off, month, state, register)}. Perhaps a home's county is wrong in homes.csv, or the bills were priced for the company's office."
    elif trips_off and len(exams_off) <= 0.05 * max(1, len(exams)):
        looks = f"The trip fee does not fit on {len(trips_off):,} of {len(trips):,} trip fee lines, the exam prices do: perhaps a trip fee that changed on another day than our list says."
    elif not alike:
        looks = "They differ from our list in no single way."
    elif 0.78 <= middle <= 0.82:
        looks = "They are about 80% of our list: perhaps the amounts paid, not the amounts allowed."
    elif 1.8 <= middle <= 2.2:
        looks = "They are about twice our list: perhaps the charges, not the amounts allowed."
    elif middle > 2.2:
        looks = f"They are about {middle:.0f} times our list: perhaps the charges, not the amounts allowed."
    else:
        looks = f"They are about {middle * 100:.0f}% of our list: perhaps the prices of another state or of another year."
    where = f" for {state}" if state else ""
    issue = intake.Issue(intake.QUESTION_LEVEL, "AMOUNTS-DONT-FIT-PRICES", UNKNOWN, "claims.csv", "allowed_amount", [],
                         f"claims.csv, column allowed_amount: {len(off):,} of {len(lines):,} paid Medicare lines do not carry the price of our list{where}. {looks} "
                         f"In a good month every line carries it. We ask from {together.AMOUNTS_MAY_DIFFER + 1} lines on.",
                         "Ask the client what this column holds, and in which state and year the bills were paid. If the amounts are right as they are, answer go-on. The answer counts for this month only.",
                         qid="AMOUNTS-DONT-FIT-PRICES")
    start = result.cover.get("period_start")
    got = about.answer(start.isoformat() if start else "", issue.qid)
    if got:
        issue.level, issue.answer, issue.answered_by = intake.NOTE_LEVEL, got["answer"], f"{got['who']}, {got['when']}"
    result.issues.append(issue)
    return issue


def _state_whose_trip_fee_fits(trips_off, month, prices: Prices, state: str, register: Path | None) -> str:
    """Another state of our register whose trip fee these lines carry. Empty when there is none, or when a list can't be read."""
    days = sorted({l.service_date for l in month.claims})
    try:
        states = sorted({x.state for x in price_lists.read_register(register or price_lists.REGISTER)} - {state})
    except (price_lists.PriceTrouble, OSError, KeyError, ValueError):
        return ""
    for other in states:
        for area in sorted({x.area for x in price_lists.read_register(register or price_lists.REGISTER) if x.state == other}):
            try:
                theirs = price_lists.pick(other, days, register or price_lists.REGISTER, area=area)
            except price_lists.PriceTrouble:
                continue
            if sum(1 for l, _ in trips_off if (theirs.line_price(l) or 0) and abs(l.allowed_amount - theirs.line_price(l)) < 0.005) >= 0.8 * len(trips_off):
                return other
    return ""


def _area_whose_prices_fit(off, month, state: str, register: Path | None) -> str:
    """Another price area of our register whose prices these lines carry. Empty when there is none."""
    days = sorted({l.service_date for l in month.claims})
    try:
        lists = price_lists.read_register(register or price_lists.REGISTER)
    except (price_lists.PriceTrouble, OSError, KeyError, ValueError):
        return ""
    for x in lists:
        if not x.area:
            continue
        try:
            theirs = price_lists.pick(x.state, days, register or price_lists.REGISTER, area=x.area)
        except (price_lists.PriceTrouble, ValueError):
            continue
        if sum(1 for l, _ in off if (theirs.line_price(l) or 0) and abs(l.allowed_amount - theirs.line_price(l)) < 0.005) >= 0.8 * len(off):
            return f"{x.area_name}, {x.state}" if x.area_name.casefold() != x.state.casefold() else x.state
    return ""


def read_codes(about) -> dict:
    """The client's own exam names. A line that we can't read is our side: the run stops and names the line."""
    folder = about.folder if isinstance(about, intake.About) else about
    try:
        return client_codes.read(folder)
    except client_codes.CodesTrouble as e:
        raise OurSide("CLIENT-CODES-NOT-USABLE", f"{e.text} Nothing was reviewed.", e.todo) from None


def read_known(about) -> list:
    """The exams that the client knows (known.csv). A line that we can't read is our side."""
    folder = about.folder if isinstance(about, intake.About) else about
    try:
        return known_exams.read(folder)
    except known_exams.KnownTrouble as e:
        raise OurSide("KNOWN-EXAMS-NOT-USABLE", f"{e.text} Nothing was reviewed.", e.todo) from None


def yes_on_file(result: intake.Intake, about) -> str:
    """The client's yes to the page "What we agreed". When one of the five files changed since the yes, the run asks
    first. A new yes lets it go on. Returns the line for the run's notes when the client's folder has no yes."""
    folder = about.folder if isinstance(about, intake.About) else about
    if not folder or not Path(folder).is_dir():
        return ""
    try:
        state = agreed.state(Path(folder))
    except agreed.AgreedTrouble as e:
        raise OurSide("AGREED-NOT-USABLE", f"{e.text} Nothing was reviewed.", e.todo) from None
    if state == "changed":
        result.issues.append(intake.Issue(intake.QUESTION_LEVEL, "RULES-CHANGED-SINCE-YES", OURS, agreed.NAME, "", [],
                                          f"{agreed.CHANGED} One of these files in the client's folder is not as it was on the day of the yes: {', '.join(agreed.FILES)}.",
                                          "Make the page again with python -m review.agreed and send it to the client. When the client says yes, store it with --yes. Then run it again with the same command.",
                                          qid="RULES-CHANGED-SINCE-YES"))
    return agreed.NO_YES if state == "" else ""


def read_rules(about) -> list:
    """The client's own rules. A line that we can't read is our side: the run stops and names the line."""
    try:
        return client_rules.read(about if isinstance(about, intake.About) else intake.About(about))
    except client_rules.RulesTrouble as e:
        raise OurSide("CLIENT-RULES-NOT-USABLE", f"{e.text} Nothing was reviewed.", e.todo) from None


def use_rules(result: intake.Intake, month, results, findings, rules, about: Path | intake.About | None, shown: set[str] | None = None):
    """Take out what the client's rules name, and say so: a note for each rule, and a question when they take out many exams.

    Nothing is left out silently. The notes hold lines and counts. The client's own words stand in the summary and the workbook."""
    findings, done = client_rules.apply(month, results, findings, rules, shown)
    name = client_rules.NAME
    for r in rules:
        n, out = len(done.exams[r.line]), done.out[r.line]
        if n:
            text = (f"{name}, line {r.line}: the client's rule \"{r.rule}\" names {n:,} finished exam{'s' if n != 1 else ''} of this month. "
                    f"{out:,} finding{'s were' if out != 1 else ' was'} taken out. The summary and the workbook name the rule.")
            result.issues.append(intake.Issue(intake.NOTE_LEVEL, "NOTE-CLIENT-RULE", intake.FILE, name, "rule", [r.line], text, local=f"{r.rule}, {r.what}, {r.value}"))
        else:
            result.issues.append(intake.Issue(intake.NOTE_LEVEL, "NOTE-RULE-FITS-NOTHING", intake.FILE, name, "value", [r.line],
                                              f"{name}, line {r.line}: this rule fits no exam of this month. Nothing was taken out by it.", local=f"{r.rule}, {r.what}, {r.value}"))
    if done.kept:
        n = len(done.kept)
        result.issues.append(intake.Issue(intake.NOTE_LEVEL, "NOTE-RULE-KEPT-FINDING", intake.FILE, name, "rule", sorted({r.line for _, r in done.kept}),
                                          f"{n:,} finding{'s stay' if n != 1 else ' stays'} in the list against a rule of the client, because {'they were' if n != 1 else 'it was'} in an earlier report. "
                                          f"A rule never hides a finding that was shown before."))
    if done.too_many:
        about = about if isinstance(about, intake.About) else intake.About(about)
        issue = intake.Issue(intake.QUESTION_LEVEL, "RULES-TAKE-OUT-MANY", UNKNOWN, name, "rule", [],
                             f"The client's rules name {len(done.all_taken):,} of {done.finished:,} finished exams. That is more than one in ten.",
                             "Look at the rules with the client. If they are meant so, answer go-on. The answer counts for this month only.", qid="RULES-TAKE-OUT-MANY")
        start = result.cover.get("period_start")
        got = about.answer(start.isoformat() if start else "", issue.qid)
        if got:
            issue.level, issue.answer, issue.answered_by = intake.NOTE_LEVEL, got["answer"], f"{got['who']}, {got['when']}"
        result.issues.append(issue)
    return findings, done


def twice_issue(result: intake.Intake, e: FindingTwice) -> intake.Issue:
    """The checks gave one finding twice. That is a sign of files that don't fit together, so the files are not used."""
    files = list(dict.fromkeys(f for k in e.checks for f in READS.get(k, ["exams"])))
    named = " and ".join(f"{f}.csv" for f in files)
    issue = intake.Issue(intake.STOP_LEVEL, "FINDING-TWICE", UNKNOWN, f"{files[0]}.csv", "", [],
                         f"The billing checks can't use these files: check {' and '.join(e.checks)} gave the same finding twice. "
                         f"That happens when a column holds one value in every row, or was sorted by itself. The check reads {named}.",
                         f"Ask the client to look at {named} and to export them again.")
    result.issues.append(issue)
    return issue


@dataclass
class Judged:
    """The review up to its answer, with nothing written."""
    answer: str
    side: str
    issues: list
    top: list
    findings: list
    intake: intake.Intake
    rules: client_rules.Applied | None = None      # what the client's own rules did


def judge(folder: Path, about: Path | None = None, *, today, prices: Prices | None = None, settings: Settings | None = None) -> Judged:
    """The file check, the billing checks and the question about too many findings of one kind. No report, no run folder, no mail."""
    try:
        codes = read_codes(about)
        rules = read_rules(about)
    except OurSide as e:
        issue = intake.Issue(intake.STOP_LEVEL, e.reason, OURS, client_codes.NAME if "CODES" in e.reason else client_rules.NAME, "", [], e.text, e.todo)
        return Judged(OUR_SIDE, OURS, [issue], [issue], [], intake.Intake(issues=[issue]))
    result = intake.check(folder, about, settings, today=today, rules=rules, codes=codes)
    try:
        yes_on_file(result, about)
    except OurSide as e:
        issue = intake.Issue(intake.STOP_LEVEL, e.reason, OURS, agreed.NAME, "", [], e.text, e.todo)
        return Judged(OUR_SIDE, OURS, [issue], [issue], [], intake.Intake(issues=[issue]))
    if result.answer in (QUESTION, NOT_USABLE):
        return Judged(result.answer, result.side, result.issues, result.top, [], result)
    prices = prices or Prices()
    intake.price_notes(result, prices)
    month = reader_csv.month_from_rows(result.rows)
    month.client_rules = rules
    asked = amounts_fit(result, month, prices, about, (settings or Settings()).state)
    if asked is not None and not asked.answer:
        return Judged(result.answer, result.side, result.issues, result.top, [], result)
    try:
        results, findings = run_all(month, prices, settings or Settings())
    except FindingTwice as e:
        twice_issue(result, e)
        return Judged(result.answer, result.side, result.issues, result.top, [], result)
    findings, done = use_rules(result, month, results, findings, rules, about)
    too_many(result, results, len(month.finished()), about)
    return Judged(result.answer, result.side, result.issues, result.top, findings if result.answer in (DONE, NOTES) else [], result, done)


ZONE = ZoneInfo("America/New_York")   # every time that a person reads is in this zone
ALIVE = "alive.json"                  # the run's sign of life, in its folder: its process number, a time and its step
ALIVE_EVERY_S = 20.0
SILENT_S = 120                        # a run with no sign of life for this long is taken as cut off


def process_runs(pid) -> bool:
    """Is a process with this number running on this PC? It only asks. It never sends a signal."""
    if not isinstance(pid, int) or pid <= 0:
        return False
    if os.name == "nt":
        import ctypes
        from ctypes import wintypes
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.OpenProcess.restype = wintypes.HANDLE
        k32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        handle = k32.OpenProcess(0x1000, False, pid)        # PROCESS_QUERY_LIMITED_INFORMATION
        if not handle:
            return False
        try:
            code = wintypes.DWORD()
            k32.GetExitCodeProcess.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
            return bool(k32.GetExitCodeProcess(handle, ctypes.byref(code))) and code.value == 259     # STILL_ACTIVE
        finally:
            k32.CloseHandle.argtypes = [wintypes.HANDLE]
            k32.CloseHandle(handle)
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def new_york(now: datetime) -> datetime:
    if now.tzinfo is None:
        raise ValueError("the run needs a time with a time zone, so that it can be said in New York time")
    return now.astimezone(ZONE)


def when_text(now: datetime) -> str:
    now = new_york(now)
    hour = now.hour % 12 or 12
    return f"{now:%B} {now.day}, {hour}:{now:%M} {'AM' if now.hour < 12 else 'PM'}"


def month_text(d) -> str:
    return f"{d:%B %Y}" if isinstance(d, date) else "period not known"


def recover(state: Path, alerter=None, now: datetime | None = None) -> list[Outcome]:
    """Find runs that were cut off, clear what they left, and report each one as "our side failed"."""
    out = []
    for marker in sorted(Path(state, "runs").glob("*/run.json")):
        try:
            info = json.loads(marker.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            info = {"state": "running", "run": marker.parent.name, "client": "", "period": "", "step": "", "tmp": ""}
        if info.get("state") != "running":
            continue
        try:
            sign = json.loads((marker.parent / ALIVE).read_text(encoding="utf-8"))
            fresh = now is not None and (now - datetime.fromisoformat(sign["at"])).total_seconds() < SILENT_S
            if fresh and sign.get("pid") != os.getpid() and process_runs(sign.get("pid")):
                continue        # another process is at work on it and says so: it is not cut off
        except (OSError, ValueError, KeyError, TypeError):
            pass
        if info.get("tmp") and Path(info["tmp"]).exists():
            shutil.rmtree(info["tmp"], ignore_errors=True)
        step = info.get("step") or "the start"
        alert = {"answer": OUR_SIDE, "subject": SUBJECT[OUR_SIDE], "client": info.get("client", ""), "period": info.get("period", ""),
                 "came_in": info.get("came_in") or f"{info.get('files', 'the')} files, {info.get('started_text', 'time not known')}.",
                 "wrong": f"the run was cut off at the step \"{step}\". The program was stopped or the PC went off.",
                 "side": f"{OURS}. The client has nothing to do.",
                 "did": "no report was made. The last report is unchanged. What the run left half-made was cleared away. The files are kept as they came.",
                 "todo": "run it again with the same command.", "reason": "RUN-CUT-OFF", "run": info.get("run", marker.parent.name)}
        info.update(state="ended", answer=OUR_SIDE, reasons=["RUN-CUT-OFF"], found_cut_off=True)
        marker.write_text(json.dumps(info, indent=1), encoding="utf-8")
        if alerter is not None:
            alerter.raise_(**alert)
        out.append(Outcome(OUR_SIDE, alert["run"], OURS, ["RUN-CUT-OFF"], step, alert=alert, folder=marker.parent))
    return out


def run(folder: Path, client: str, out: Path, state: Path, *, about: Path | None = None, now: datetime, alerter=None, price_file: Path | None = None,
        price_register: Path | None = None, settings: Settings | None = None, fault=None, footer: str | None = None, alive=None, alive_every: float = ALIVE_EVERY_S) -> Outcome:
    """Review the files in `folder`. `fault(step)` is for tests: it is called as each step starts and may raise.

    `alive()` gives the time for the sign of life. With it, the sign is renewed every `alive_every` seconds while the run works."""
    folder, out, state = Path(folder), Path(out), Path(state)
    now = new_york(now)
    recover(state, alerter, now)
    runs = state / "runs"
    runs.mkdir(parents=True, exist_ok=True)
    if hasattr(alerter, "watch"):
        alerter.watch(runs)         # at once: a killed run can't say it later
    stem = f"{now:%Y-%m-%d}-{client}-"
    count = 1 + max([int(p.name[len(stem):]) for p in runs.glob(stem + "*") if p.name[len(stem):].isdigit()] or [0])
    while True:                     # two runs that start in the same moment must not take the same number
        run_id = stem + str(count)
        mine = runs / run_id
        try:
            mine.mkdir()
            break
        except FileExistsError:
            count += 1
    tmp = out.parent / f".{out.name}.tmp-{run_id}"
    files = sorted(p.name for p in folder.glob("*.csv")) if folder.is_dir() else []
    came_in = f"{files_text(files)}, {when_text(now)}."
    info = {"run": run_id, "client": client, "state": "running", "step": "", "started": now.isoformat(), "started_text": when_text(now), "files": len(files), "came_in": came_in, "period": "", "tmp": str(tmp),
            "folder": str(folder), "pid": os.getpid()}
    marker = mine / "run.json"
    lock = threading.Lock()

    def sign() -> None:
        """The sign of life. It is written to a second file first, so that a reader never sees half of it."""
        with lock:
            at = alive() if alive is not None else now
            part = mine / (ALIVE + ".part")
            try:
                part.write_text(json.dumps({"pid": os.getpid(), "at": at.isoformat(), "step": info["step"]}), encoding="utf-8")
                os.replace(part, mine / ALIVE)
            except OSError:
                pass                # a reader holds the file for a moment: the next sign comes soon

    def mark(**kw) -> None:
        info.update(kw)
        marker.write_text(json.dumps(info, indent=1), encoding="utf-8")

    def step(name: str) -> None:
        mark(step=name)
        sign()
        if fault is not None:
            fault(name)

    stop = threading.Event()

    def keep_alive() -> None:
        while not stop.wait(alive_every):
            sign()

    if alive is not None:
        threading.Thread(target=keep_alive, daemon=True).start()
    result = None
    period = ""

    def end(answer: str, side: str, reasons: list[str], alert: dict | None, **kw) -> Outcome:
        mark(state="ended", answer=answer, side=side, reasons=reasons)
        if alerter is not None:
            alerter.count("runs", answer)
            if alert:
                alerter.raise_(**alert)
            elif answer in (DONE, NOTES):
                alerter.solved(client, period)
        return Outcome(answer, run_id, side, reasons, info["step"], result, alert=alert, folder=mine, **kw)

    try:
        step(STEPS[0])
        try:
            known = settings or for_client(client, about)
        except StateNotKnown:
            known = None            # the file check goes on. The missing state is reported at the next step
        except SettingNotOurs as e:
            raise OurSide("SETTING-NOT-OURS", f"{e} Nothing was reviewed.", "correct the line \"first,...\" of settings.csv in the client's folder, or take it out. Then run it again with the same command.") from None
        if not Path(folder).is_dir():
            # A folder we can't reach is our side. It is not a client who sent nothing.
            raise OurSide("FOLDER-NOT-FOUND", "The folder with the client's files can't be reached from this PC. It is not there, or its drive is not connected.",
                          "check the path and the drive, then run it again with the same command. A task that runs under another account does not see your drive letters: use the full network path.")
        codes = read_codes(about)
        rules = read_rules(about)
        tested = read_known(about)
        result = intake.check(folder, about, known, today=now.date(), client=client, price_group=_price_group(client, about, known.state if known else "", price_register), rules=rules, codes=codes)
        no_yes = yes_on_file(result, about)
        cover = result.cover
        period = month_text(cover.get("period_start"))
        mark(period=period)
        if result.answer in (QUESTION, NOT_USABLE):
            _write_run_folder(mine, result, period, footer)
            alert = _file_alert(result, client, period, came_in, run_id, about)
            return end(result.answer, result.side, sorted({i.reason for i in result.top}), alert)
        came_in = came_in[:-1] + f". All {len(reader_csv.LAYOUT)} data files passed the file check."
        step(STEPS[1])
        base = known
        if base is None:
            raise OurSide("CLIENT-STATE-MISSING", "The client's settings do not say in which state the company bills. We never guess it. Nothing was reviewed.",
                          "write the state into settings.csv in the client's folder, as a line \"state,<name of the state>\". Then run it again with the same command.")
        month = reader_csv.month_from_rows(result.rows)
        month.client_rules = rules
        prices = _prices(price_file) if price_file else _pick_prices(base.state, month, price_register, client, about, result)
        if prices is None:          # a home that we can't place: a question, and no price is guessed
            _write_run_folder(mine, result, period, footer)
            alert = _file_alert(result, client, period, came_in, run_id, about)
            return end(result.answer, result.side, sorted({i.reason for i in result.top}), alert)
        intake.price_notes(result, prices)
        through = cover.get("bills_through")
        settings = replace(base, month=period if cover.get("period_start") else base.month, claims_through=f"{through.day} {through:%B %Y}" if through else base.claims_through)
        step(STEPS[2])
        results, findings, done = [], [], client_rules.Applied()
        start = cover.get("period_start")
        period_key = start.isoformat() if start else ""
        asked = amounts_fit(result, month, prices, about, settings.state, price_register)
        if asked is None or asked.answer:
            try:
                results, findings = run_all(month, prices, settings)
                findings, done = use_rules(result, month, results, findings, rules, about, client_rules.read_shown(state, client, period_key))
                too_many(result, results, len(month.finished()), about)
            except FindingTwice as e:
                twice_issue(result, e)
        if isinstance(prices, PriceBook) and prices.no_place:
            n = len(prices.no_place)
            result.issues.append(intake.Issue(intake.NOTE_LEVEL, "NOTE-LINE-NO-PLACE", intake.FILE, "claims.csv", "exam_number", [],
                                              f"claims.csv: {n:,} bill line{'s name' if n != 1 else ' names'} no exam, no trip and no patient that the other files have. This month has more than one price area, "
                                              f"so we can't tell {'their' if n != 1 else 'its'} price. {'They carry' if n != 1 else 'It carries'} no amount."))
        if result.answer in (QUESTION, NOT_USABLE):
            _write_run_folder(mine, result, period, footer)
            alert = _file_alert(result, client, period, came_in, run_id, about)
            return end(result.answer, result.side, sorted({i.reason for i in result.top}), alert)
        if tmp.exists():
            shutil.rmtree(tmp)
        tmp.mkdir(parents=True)
        step(STEPS[3])
        notes = _run_notes(result)
        notes["agreed"] = no_yes
        build_workbook(tmp / WORKBOOK_NAME, month, prices, settings, results, findings, footer, run_notes=notes, client_rules=done)
        step(STEPS[4])
        charge_rows = charges.below_price(month, prices)[0] if month.has_charges else []
        compared = len(month.finished()) - len(done.left_out)
        (tmp / SUMMARY_NAME).write_bytes(_summary(findings, compared, settings, f"{MADE_UP} {footer}" if footer else f"{MADE_UP} Billing review.", charge_rows, done.sentences(),
                                                  known_exams.compare(tested, {e.exam_number for e in month.exams}, findings).sentence()))
        (tmp / "run.txt").write_text(f"Run {run_id}. {result.answer}. {len(findings)} findings from {compared} finished exams.\n", encoding="utf-8")
        step(STEPS[5])
        client_rules.add_shown(state, client, period_key, findings, run_id, now.date())     # before the report is in place: a rule never hides what a report showed
        _put_in_place(tmp, out, run_id)
        _write_run_folder(mine, result, period, footer)
        answer = result.answer
        return end(answer, result.side if answer == NOTES else "", sorted({i.reason for i in result.issues}), None, findings=findings, totals=totals(findings), report=out, charges=charge_rows, rules=done)
    except Exception as e:
        shutil.rmtree(tmp, ignore_errors=True)
        failed = info["step"] or STEPS[0]
        reason, text, todo = _our_reason(e, failed, folder)
        alert = {"answer": OUR_SIDE, "subject": SUBJECT[OUR_SIDE], "client": client, "period": period, "came_in": came_in,
                 "wrong": f"the program stopped at the step \"{failed}\". {text}", "side": f"{OURS}. The client has nothing to do.",
                 "did": "no report was made. The last report is unchanged. The files are kept as they came.", "todo": todo, "reason": reason, "run": run_id}
        (mine / "error.txt").write_text(f"{type(e).__name__} at the step \"{failed}\"\n", encoding="utf-8")
        return end(OUR_SIDE, OURS, [reason], alert)
    finally:
        stop.set()


ANSWER_COMMAND = 'python -m review.answer <the client folder> "<question>" "<answer>" --who <you>'


def files_text(names: list[str]) -> str:
    """What came in, counted as a person would: the data files, and the cover sheet by its name."""
    cover = f"{intake.COVER}.csv" in names
    n = len(names) - cover
    return f"{n} data file{'s' if n != 1 else ''} and {'the' if cover else 'no'} cover sheet"


def _summary(findings, finished: int, settings: Settings, footer: str, charge_rows: list | None = None, rule_lines: list[str] | None = None, tested_line: str = "") -> bytes:
    """The two-page summary. The sample's letter sizes fit the sample; another month may need smaller letters to stay on two pages."""
    for body in ((12.0, 11.3), (11.2, 10.5), (10.4, 9.8), (9.6, 9.0), (8.8, 8.2), (8.0, 7.5)):
        try:
            return build_summary(findings, finished, settings, footer, body, charge_rows, rule_lines, tested_line)
        except TooLong:
            continue
    raise OurSide("SUMMARY-TOO-LONG", "The summary does not fit on its two pages.", "the summary's layout has to be changed for this month. The workbook was not put in place either.")


CUT_OFF_TODO = "put a whole copy of the price list back, and see that the register agrees with it. Then run it again with the same command."


def _price_group(client: str, about: Path | None, state: str, register: Path | None):
    """(home, day) -> the home's price area and the run of days with one price. None when it can't be told yet: the price step says why."""
    try:
        known, _ = places.told(client, about)
        lists = price_lists.read_register(register or price_lists.REGISTER)
        area, changes = {}, {}
        for home, (s, county) in known.items():
            try:
                x = price_lists.area_of(s or state, county or "-", lists)
            except price_lists.CountyUnsure:
                x = None
            area[home] = x.key if x else f"?{home}"
            if x and x.key not in changes:
                changes[x.key] = sorted({row["good_from"].strip() for row in price_lists.whole_rows(x.file)})
    except (price_lists.PriceTrouble, OSError, KeyError, ValueError, AttributeError):
        return None

    def group(home: str, day: str):
        key = area.get(places.home_key(home), f"?{home}")
        return key, sum(1 for d in changes.get(key, []) if d <= day)

    return group


def homes_question(result: intake.Intake, placed: places.Places, homes: int, no_home: int = 0) -> intake.Issue:
    """Ask where the homes are. The text names how many homes, and no home by its name."""
    parts = []
    if placed.no_line:
        parts.append(f"{len(placed.no_line)} {'has' if len(placed.no_line) == 1 else 'have'} no line in {places.NAME}")
    if placed.no_county:
        parts.append(f"{len(placed.no_county)} {'has' if len(placed.no_county) == 1 else 'have'} a line with no state or no county")
    if placed.unsure:
        parts.append(f"{len(placed.unsure)} {'has' if len(placed.unsure) == 1 else 'have'} a county that is close to one of Medicare's price areas and is not its name")
    if placed.no_list:
        parts.append(f"{len(placed.no_list)} {'has' if len(placed.no_list) == 1 else 'have'} a county that is in no price list of its state")
    text = f"We can't tell Medicare's price area for {placed.open} of {homes} nursing home{'s' if homes != 1 else ''} in these files: {', and '.join(parts)}. " if parts else ""
    if not placed.file_there:
        text = f"The client's folder has no {places.NAME}. " + text
    if no_home:
        text += f"{no_home:,} exam{'s name' if no_home != 1 else ' names'} no home, and this month has more than one price area. "
    text += "Medicare's price goes by the place where the exam was done. We do not guess it."
    named = [f"no line: {h}" for h in placed.no_line] + [f"no state or no county: {h}" for h in placed.no_county] + [f"county not sure: {h}" for h in placed.unsure] + [f"county in no list: {h}" for h in placed.no_list]
    issue = intake.Issue(intake.QUESTION_LEVEL, "HOMES-NOT-PLACED", UNKNOWN, places.NAME, "county", [], text,
                         f"Ask the client for the state and the county of each of these homes. Write them into {places.NAME} in the client's folder, one line for each home: home,state,county. Then run it again with the same command.",
                         local="; ".join(named), qid="HOMES-NOT-PLACED")
    result.issues.append(issue)
    return issue


def _pick_prices(state: str, month, register: Path | None, client: str = "", about: Path | None = None, result: intake.Intake | None = None) -> Prices | None:
    """The prices of each home's own area that are good on the day of each exam and each bill. Never another list.

    None when a home can't be placed: the question is then in `result`."""
    try:
        homes = list(dict.fromkeys([e.home for e in month.exams if e.home] + [t.home for t in month.trips if t.home]))
        placed = places.place(homes, client, about, state, register)
        result = result if result is not None else intake.Intake()
        if placed.open:
            homes_question(result, placed, len(homes))
            return None
        book = price_lists.book(placed.homes, month, register or price_lists.REGISTER)
        no_home = sum(1 for e in month.exams if not e.home and not (month.trip(e.trip_number) and month.trip(e.trip_number).home)) if book.areas > 1 else 0
        if no_home:
            homes_question(result, placed, len(homes), no_home)
            return None
        return book
    except FileNotFoundError:
        raise OurSide("PRICES-MISSING", "The register of our price lists is missing.", "put the register back, then run it again with the same command.") from None
    except price_lists.CutOff as e:
        raise OurSide("PRICES-CUT-OFF", f"{e} Nothing was reviewed.", CUT_OFF_TODO) from None
    except price_lists.NoPrices as e:
        raise OurSide("NO-PRICES", f"Our price lists do not cover this month: {e}. Nothing was reviewed.",
                      "get the price list for that state and that time, with its source, and add it to the register. Then run it again with the same command.") from None
    except (KeyError, ValueError, UnicodeDecodeError):
        raise OurSide("PRICES-NOT-USABLE", "The register of our price lists can't be read.", "repair the register, then run it again with the same command.") from None


def _prices(price_file: Path) -> Prices:
    """One price list that was named by hand. It is checked for a cut, and then used as it is."""
    try:
        price_lists.whole_rows(Path(price_file))
        prices = Prices(Path(price_file))
    except FileNotFoundError:
        raise OurSide("PRICES-MISSING", "Our price list is missing.", "put the price list back, then run it again with the same command.") from None
    except price_lists.CutOff as e:
        raise OurSide("PRICES-CUT-OFF", f"{e} Nothing was reviewed.", CUT_OFF_TODO) from None
    except (KeyError, ValueError, UnicodeDecodeError):
        raise OurSide("PRICES-NOT-USABLE", "Our price list can't be read.", "repair the price list, then run it again with the same command.") from None
    if any(prices.by_code.get(c) is None or prices.by_code[c].fee is None for c in ("Q0092", "R0070")):
        raise OurSide("PRICES-NOT-USABLE", "Our price list has no price for the set-up fee or the trip fee.", "repair the price list, then run it again with the same command.")
    return prices


def _our_reason(e: Exception, step: str, folder: Path | None = None) -> tuple[str, str, str]:
    again = "then run it again with the same command."
    theirs = ""
    if isinstance(e, OSError) and e.filename and folder is not None:
        try:
            theirs = Path(e.filename).name if Path(e.filename).resolve().parent == Path(folder).resolve() else ""
        except OSError:
            theirs = ""
    if theirs and isinstance(e, PermissionError):
        return "CLIENT-FILE-LOCKED", f"{theirs} could not be read. It is open in another program on our PC, or it is locked.", f"close {theirs} in the other program, {again}"
    if theirs and not (e.errno == errno.ENOSPC or getattr(e, "winerror", None) in (39, 112)):
        return "FILE-SYSTEM-ERROR", f"{theirs} could not be read. Our PC gave an error for it.", f"look at the error in the run's folder, {again}"
    if isinstance(e, OurSide):
        return e.reason, e.text, e.todo
    if isinstance(e, CheckFailed):
        return "CHECK-FAILED", f"The check {e.key} stopped with an error. That is a fault in our program.", "the check has to be repaired before this month can be reviewed. The error is in the run's folder."
    if isinstance(e, OSError) and (e.errno == errno.ENOSPC or getattr(e, "winerror", None) in (39, 112)):
        return "DISK-FULL", "The disk is full.", f"free some space, {again}"
    if isinstance(e, PermissionError) and step == STEPS[5]:
        return "REPORT-IN-USE", "The last report is open in another program, so it could not be replaced.", f"close the workbook and the summary, {again}"
    if isinstance(e, OSError):
        return "FILE-SYSTEM-ERROR", "A file or folder on our PC could not be read or written.", f"look at the error in the run's folder, {again}"
    return "PROGRAM-ERROR", "That is a fault in our program.", "the program has to be repaired. The error is in the run's folder."


def _put_in_place(tmp: Path, out: Path, run_id: str) -> None:
    """Swap the whole folder. If the old report can't be moved (a file is open), nothing changes."""
    old = out.parent / f".{out.name}.old-{run_id}"
    if out.exists():
        out.rename(old)
    try:
        tmp.rename(out)
    except Exception:
        if old.exists() and not out.exists():
            old.rename(out)
        raise
    shutil.rmtree(old, ignore_errors=True)


def _run_notes(result: intake.Intake) -> dict:
    rows = []
    for i in result.issues:
        kind = "A question, answered" if i.answer else "From the word list" if i.reason == "NOTE-WORD-LIST" else "A note"
        # The workbook goes to the client, so the note about bills with no side also lists the exams. A mail never does.
        text = f"{i.text} {i.local}" if i.reason == "NOTE-BILL-NO-SIDE" and i.local else i.text
        rows.append({"kind": kind, "file": i.file, "column": i.column, "text": text, "answer": f"{i.answer} ({i.answered_by})" if i.answer else ""})
    n = len(rows)
    line = "Everything was used as it came." if not n else f"We put {n} small thing{'s' if n != 1 else ''} right, or left something out. Each one is listed here. The numbers of the review are not changed by them."
    return {"answer": result.answer, "line": line, "notes": rows}


def _file_alert(result: intake.Intake, client: str, period: str, came_in: str, run_id: str, about: Path | None) -> dict:
    top = result.top
    answer = result.answer
    shown = top[:4]
    wrong = " ".join(i.text for i in shown) + (f" And {len(top) - len(shown)} more. The full list is in the run's folder." if len(top) > len(shown) else "")
    details = any(i.reason == "PATIENT-DETAILS" for i in top)
    if answer == NOT_USABLE:
        did = "nothing was reviewed and no report was made. " + ("The file with patient details was copied nowhere." if details else "The files are kept as they came.")
    else:
        did = "no report was made yet. The files are kept as they came."
    command = ""
    if answer == QUESTION:
        # Two short sentences. What to ask is in the message for the client. The command stands alone at the mail's end.
        todo = "send the client the message from the run's folder. Store each answer with the command below, with the question's name from that folder."
        command = ANSWER_COMMAND
        if {i.reason for i in top} == {"RULES-CHANGED-SINCE-YES"}:
            # This question is not answered with the answer command. The client reads the page again and says yes.
            todo = "make the page again and send it to the client: python -m review.agreed <the client folder> --pdf <file>. Store the client's new yes with the command below."
            command = 'python -m review.agreed <the client folder> --yes "<name>"'
    else:
        todo = " ".join(dict.fromkeys(i.ask for i in shown if i.ask))
        todo = (todo[0].lower() + todo[1:] if todo else "look at the list in the run's folder.") + " A message you can send is in the run's folder."
    return {"command": command, "answer": answer, "subject": SUBJECT[answer], "client": client, "period": period, "came_in": came_in, "wrong": wrong[0].lower() + wrong[1:] if wrong[:1].isupper() and not wrong.split(" ")[0].endswith(".csv") else wrong,
            "side": f"{result.side}.", "did": did, "todo": todo, "reason": " ".join(sorted({i.reason for i in top})), "run": run_id}


def client_message(result: intake.Intake, period: str) -> str:
    """A short message that a person can send to the client. The program never sends it."""
    top = result.top
    lines = ["Hello,", "", f"We looked at the files you sent for {period}." if period != "period not known" else "We looked at the files you sent."]
    lines.append("We can't use them yet." if result.answer == NOT_USABLE else "Before we can review them, we have a question." if len(top) == 1 else "Before we can review them, we have a few questions.")
    lines.append("")
    for n, i in enumerate(top, 1):
        lines.append(f"{n}. {i.text}")
        lines.append(f"   {readiness.for_client(i)}")
    lines += ["", "Nothing was reviewed yet. We will start as soon as we have this.", "", "Thank you."]
    return "\n".join(lines) + "\n"


def _write_run_folder(mine: Path, result: intake.Intake, period: str, footer: str | None) -> None:
    with (mine / DETAILS).open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["level", "reason", "whose side", "file", "column", "rows", "in plain words", "what to do", "on this PC only", "question", "answer"])
        for i in result.issues:
            w.writerow([i.level, i.reason, i.side, i.file, i.column, " ".join(str(r) for r in i.rows), i.text, i.ask, i.local, i.qid, f"{i.answer} ({i.answered_by})" if i.answer else ""])
    if result.answer in (QUESTION, NOT_USABLE):
        (mine / MESSAGE).write_text(client_message(result, period), encoding="utf-8")
    (mine / readiness.NAME).write_bytes(readiness.one_page(result, f"{MADE_UP} {footer}" if footer else readiness.DEFAULT_FOOTER, "" if period == "period not known" else period))


def main(argv: list[str] | None = None) -> int:
    import argparse
    import sys

    root = Path(__file__).resolve().parents[2]
    if str(root) not in sys.path:
        sys.path.insert(0, str(root))
    from monitor import clock

    ap = argparse.ArgumentParser(description="One run of the billing review. It ends with one clear answer.")
    ap.add_argument("folder", type=Path)
    ap.add_argument("--client", required=True, help="the client's number, such as 003")
    ap.add_argument("--out", type=Path, required=True, help="the report folder")
    ap.add_argument("--state", type=Path, required=True, help="where the runs' own folders are kept")
    ap.add_argument("--about", type=Path, default=None, help="the client's folder with words.csv and answers.csv")
    ap.add_argument("--mail", action="store_true", help="put alerts into the outbox, for the alert service to mail to the lab's stand-in mailbox")
    a = ap.parse_args(argv)
    alerter = None
    if a.mail:
        from monitor.alerts import core
        alerter = core.Spool()      # the alert goes into the outbox; the alert service sends the mail
    o = run(a.folder, a.client, a.out, a.state, about=a.about, now=clock.get().real_now().astimezone(), alerter=alerter, alive=clock.get().real_now)
    if alerter is not None:
        alerter.flush()
    print(f"Run {o.run}: {o.answer}." + (f" Whose side: {o.side}." if o.side else "") + (f" Reason {' '.join(o.reasons)}." if o.answer not in (DONE, NOTES) else ""))
    print(f"The run's folder: {o.folder}" + (f"\nThe report: {o.report}" if o.report else ""))
    return 0 if o.answer in (DONE, NOTES) else 2


if __name__ == "__main__":
    raise SystemExit(main())
