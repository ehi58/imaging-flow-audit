"""The two-page summary an owner reads first."""
from __future__ import annotations

from . import content
from .findings import AT_RISK, COLLECT, GO_BACK, TOTALS, Finding, money, totals
from .pdf import LETTER, Page, text_width, wrap, write_pdf
from .settings import Settings

MARGIN = 50.0
WIDTH = LETTER[0] - 2 * MARGIN
BODY = 11.0  # the smallest body size
LEAD = 13.6  # line height at that size
FOOT_Y = 30.0


class TooLong(RuntimeError):
    pass


class Flow:
    """Writes down a page from the top. Refuses to run off the bottom."""

    def __init__(self, page: Page, footer: str, body: float = BODY):
        self.p = page
        self.body = body
        self.y = LETTER[1] - MARGIN
        size = 10
        page.line(MARGIN, FOOT_Y + 14, MARGIN + WIDTH, FOOT_Y + 14, 0.5)
        page.text(MARGIN, FOOT_Y, footer, "regular", size)

    def need(self, height: float) -> None:
        if self.y - height < FOOT_Y + 22:
            raise TooLong("the summary does not fit on its page")

    def space(self, h: float) -> None:
        self.y -= h

    def para(self, text: str, font: str = "regular", size: float | None = None, indent: float = 0, lead: float | None = None, bullet: str = "") -> None:
        size = size or self.body
        lead = lead or size * LEAD / BODY
        lines = wrap(text, font, size, WIDTH - indent)
        self.need(lead * len(lines))
        for i, ln in enumerate(lines):
            self.y -= lead
            if bullet and i == 0:
                self.p.text(MARGIN + indent - text_width(bullet + " ", font, size), self.y, bullet, font, size)
            self.p.text(MARGIN + indent, self.y, ln, font, size)

    def labelled(self, label: str, text: str) -> None:
        """A bold label, then the text after it on the same line."""
        size = self.body
        lead = size * LEAD / BODY
        lw = text_width(label + " ", "bold", size)
        words = text.split()
        first, rest = "", words
        while rest and text_width((first + " " + rest[0]).strip(), "regular", size) <= WIDTH - lw:
            first = (first + " " + rest[0]).strip()
            rest = rest[1:]
        more = wrap(" ".join(rest), "regular", size, WIDTH - 12) if rest else []
        self.need(lead * (1 + len(more)))
        self.y -= lead
        self.p.text(MARGIN, self.y, label, "bold", size)
        self.p.text(MARGIN + lw, self.y, first, "regular", size)
        for ln in more:
            self.y -= lead
            self.p.text(MARGIN + 12, self.y, ln, "regular", size)

    def heading(self, text: str, size: float = 13) -> None:
        self.need(size + 10)
        self.y -= size + 7
        self.p.text(MARGIN, self.y, text, "bold", size)
        self.y -= 2


def _example(flow: Flow, title: str, f: Finding) -> None:
    flow.space(5)
    flow.para(f"{title}: finding {f.number}, {f.subject}, {f.home}", "bold")
    flow.labelled("What happened?", f.what)
    flow.labelled("Which records support it?", f.supports)
    flow.labelled("What is missing?", f.missing)
    flow.labelled("Which rule applies?", f"{f.rule} ({f.source})")
    sure = f.sure + "."
    if f.amount is not None:
        sure += f" Amount: {money(f.amount)}. Total: {f.total}."
        if f.covers:
            sure += " " + f.covers.split(". The other plan")[0] + "."  # page 1 already says that other plans have no public price
    flow.labelled("How sure are we?", sure)


def build_summary(findings: list[Finding], finished_exams: int, settings: Settings, footer: str, body: tuple[float, float] = (12.0, 11.3)) -> bytes:
    t = totals(findings)
    # ---- page 1 ----------------------------------------------------------
    p1 = Page()
    f1 = Flow(p1, footer, body=body[0])
    f1.y -= 20
    p1.text(MARGIN, f1.y, "Sample billing review", "bold", 22)
    f1.space(6)
    f1.para(f"{settings.company}, {settings.state}. Exams of {settings.month}. Claims through {settings.claims_through}.")
    f1.space(8)
    box_h = 24
    f1.need(box_h)
    f1.y -= box_h
    p1.box(MARGIN, f1.y, WIDTH, box_h, grey=0.9, border=1.2)
    p1.text(MARGIN + 8, f1.y + 8, content.MADE_UP_LONG, "bold", 11.5)
    f1.space(8)
    f1.para(content.result_sentence(finished_exams, len(findings)), "bold", 14)
    f1.space(2)
    f1.para("Each finding is one thing to look at. It is not proof of a mistake. The workbook lists every finding with its records, its rule and its next step.")
    f1.space(4)

    f1.heading("The three totals")
    for label in TOTALS:
        f1.space(5)
        head, other = content.total_parts(label, t[label])
        f1.para(head, "bold", 12)
        f1.para(f"{other} {content.TOTAL_MEANS[label]}".strip(), indent=12)
    f1.space(5)
    f1.para(content.NEVER_ADD)
    f1.para(content.PRICE_NOTE)
    f1.para(content.OTHER_PAYERS)

    f1.heading("The four groups of findings")
    cols = [("Group", 0), ("Findings", 178), ("Could still collect", 232), ("May have to go back", 336), ("At risk", 452)]
    row_h = 19
    rows = content.group_table(findings)
    f1.need(row_h * (len(rows) + 1) + 4)
    f1.y -= row_h + 2
    p1.box(MARGIN, f1.y - 4, WIDTH, row_h, grey=0.88, border=None)
    for name, x in cols:
        p1.text(MARGIN + 4 + x, f1.y, name, "bold", BODY)
    for r in rows:
        f1.y -= row_h
        vals = [r["group"], str(r["findings"]), money(r[COLLECT]), money(r[GO_BACK]), money(r[AT_RISK])]
        for (name, x), v in zip(cols, vals):
            p1.text(MARGIN + 4 + x, f1.y, v, "regular", BODY)
        p1.line(MARGIN, f1.y - 4, MARGIN + WIDTH, f1.y - 4, 0.4)
    f1.space(6)
    no_total = sum(1 for f in findings if f.total not in TOTALS)
    if no_total:
        f1.para(f"{no_total} findings have no amount and are in no total: two denied fees and one bill with the wrong side.")

    f1.heading("The first three things to do")
    for i, step in enumerate(content.first_three(findings), 1):
        f1.para(step, indent=16, bullet=f"{i}.")

    f1.heading("The workbook")
    f1.para("The workbook has six tabs: Start here, Findings, Records on file, Trips, What we checked and Prices used. In Findings, write your answer beside each row: Fixed, Explained, Not a mistake or Still open.")

    # ---- page 2 ----------------------------------------------------------
    p2 = Page()
    f2 = Flow(p2, footer, body=body[1])
    f2.y -= 4
    f2.para(f"{content.MADE_UP}. {settings.company}, {settings.month}.", "bold")
    f2.heading("Three findings, step by step")
    f2.para("Every finding answers the same five questions.")
    paper = next(f for f in findings if f.check == "E14" and f.amount is not None)
    trip = next(f for f in findings if f.check == "E12b" and f.amount is not None)
    never = max((f for f in findings if f.check == "E17"), key=lambda f: f.amount or 0)
    _example(f2, "A missing paper", paper)
    _example(f2, "A shared trip", trip)
    _example(f2, "An exam that was never billed", never)

    f2.heading("What we couldn't check")
    for name, why in content.COULD_NOT_CHECK[:5]:
        f2.para(f"{name}. {why}", indent=12, bullet="-")
    f2.para("The workbook lists the rest.", indent=12, bullet="-")

    f2.heading("What a real review needs")
    f2.para(content.REAL_REVIEW_NEEDS)
    f2.space(5)
    f2.para(content.LEGAL)
    f2.space(3)
    f2.para(content.PLANTED, "bold")
    return write_pdf([p1, p2], "Sample billing review (made-up data)")
