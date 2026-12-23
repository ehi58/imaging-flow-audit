"""The plain-language text the summary and the workbook share."""
from __future__ import annotations

from datetime import date

from .findings import AT_RISK, COLLECT, GO_BACK, Finding, money, totals

MADE_UP = "Made-up data"
MADE_UP_LONG = "MADE-UP DATA. Every record here is made up. No real company, patient or claim is in it."

TOTAL_MEANS = {
    COLLECT: "Exams and fees that were never billed, or were billed too low.",
    GO_BACK: "Medicare paid more than the records support.",
    AT_RISK: "The exam was billed and a paper is missing.",
}
PRICE_NOTE = "These are full Medicare prices. Medicare pays 80%. The patient or a second plan owes the rest."
NEVER_ADD = "The three totals are never added together. Each finding is in one total, or in none."
OTHER_PAYERS = "An amount is given for traditional Medicare only. Other plans have no public price."

FIVE_QUESTIONS = ["What happened?", "Which records support it?", "What is missing?", "Which rule applies?", "How sure are we?"]

COULD_NOT_CHECK = [
    ("Whether an exam was needed", "We read records. We don't judge care."),
    ("The images themselves", "We count the images on file. We don't look at them."),
    ("Prices of plans other than traditional Medicare", "Those plans have no public price. The finding is listed with no amount."),
    ("Bills sent after the claims file ends", "A late bill would look like an exam that was never billed."),
    ("The reading group's own bills", "They are not in the company's files."),
    ("Four patterns our own tests miss", "A second set-up fee filed under an x-ray. An exam with only its set-up fee billed. A shared trip where one patient has no trip fee. Both legs scanned and one leg billed."),
    ("Files that don't share one exam number", "In this sample every file names the exam by the same number. Matching files without a shared number is the next part of our work."),
]

REAL_REVIEW_NEEDS = "A real review needs seven exports for one month: orders, exams, trips, reports, coverage, claims and home invoices. It also needs a signed agreement before any file moves."
LEGAL = "Our findings may show that a payer was overpaid. If so, you may have a legal duty to report and return the money by set deadlines. We don't give legal advice. Talk to your lawyer about any finding."
PLANTED = "We planted these mistakes on purpose. A real month will look different."


def long_date(d: date) -> str:
    return f"{d.day} {d:%B %Y}"


def total_line(label: str, t: dict) -> str:
    """One total in one sentence. The summary, the workbook and the adding-up script all use this form."""
    line = f"{label}: {money(t['amount'])} in {t['findings']} findings"
    if t["without_amount"]:
        line += f" ({t['without_amount']} with no public price)"
    return line


def result_sentence(finished_exams: int, findings: int) -> str:
    return f"We compared {finished_exams} finished exams with the bills. {findings} things need a look."


def first_three(findings: list[Finding]) -> list[str]:
    never = [f for f in findings if f.check == "E17"]
    never_amount = sum(f.amount or 0 for f in never)
    first_day = min((f.last_day for f in never if f.last_day), default=None)
    fees = [f for f in findings if f.group == 2]
    papers = [f for f in findings if f.group == 1]
    out = []
    if never:
        s = f"Bill the {len(never)} finished exams that were never billed ({money(never_amount)} at Medicare prices)."
        if first_day:
            s += f" The first of them can be billed to Medicare until {long_date(first_day)}."
        out.append(s)
    if fees:
        out.append(f"Correct how trips are billed. {len(fees)} findings are about trip and set-up fees. Bill them from the trip record. Count every patient who was x-rayed, whoever pays.")
    if papers:
        out.append(f"Find the missing paper for {len(papers)} billed exams and trips: an order, a reason, a signed report or a trip record. Do it before anyone asks.")
    return out


def group_table(findings: list[Finding]) -> list[dict]:
    from .findings import GROUPS

    rows = []
    for g, name in GROUPS.items():
        mine = [f for f in findings if f.group == g]
        t = totals(mine)
        rows.append({"group": f"{g}. {name}", "findings": len(mine), **{k: v["amount"] for k, v in t.items()}})
    return rows
