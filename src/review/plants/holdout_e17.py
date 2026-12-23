"""Hold-out for E17, written after the check was frozen: the exam line was never
billed, and its set-up fee was."""
from . import Ctx, truth

NAME = "only_the_setup_fee_was_billed"


def plant(ctx: Ctx) -> dict:
    e = ctx.pick_exam(lambda e: ctx.kind(e["exam_done"]) == "x-ray" and ctx.billed_medicare(e) and ctx.alone_for_patient(e))
    ctx.remove("claims", lambda c: c["exam_number"] == e["exam_number"] and c["code"] != "Q0092")
    ctx.renumber()
    return truth("E17", NAME, f"E17:{e['exam_number']}", "The exam itself was never billed. Only its set-up fee and trip fee were.", holdout=True)
