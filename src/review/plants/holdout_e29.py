"""Hold-out for E29, written after the check was frozen (commit cb867d3): a rule names the exam as never billed,
and the only bill for it was denied. A denied bill is a bill."""
from . import Ctx, truth

NAME = "the_only_bill_for_the_named_exam_was_denied"


def plant(ctx: Ctx) -> dict:
    e = ctx.pick_exam(lambda e: ctx.billed_medicare(e) and ctx.kind(e["exam_done"]) != "x-ray" and len(ctx.lines(e["exam_number"])) == 1, hold_trip=False)
    (line,) = ctx.lines(e["exam_number"])
    line.update(status="denied", allowed_amount="")
    ctx.__dict__.setdefault("client_rules", []).append(f"never-billed,exam,{e['exam_number']},the home pays for this exam,A. Owner,2026-12-20")
    return truth("E29", NAME, f"E29:{e['exam_number']}", "A rule names the exam as never billed. Its only bill was denied.", holdout=True)
