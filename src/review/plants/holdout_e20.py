"""Hold-out for E20, written after the check was frozen: the exam was invoiced to
the home and also billed to Medicare."""
from . import Ctx, truth
from .e20 import _bill_medicare

NAME = "billed_to_medicare_and_invoiced"


def plant(ctx: Ctx) -> dict:
    e = ctx.pick_exam(lambda e: ctx.kind(e["exam_done"]) == "x-ray" and ctx.on_stay(e) and ctx.invoiced(e["exam_number"]) and ctx.alone_for_patient(e))
    _bill_medicare(ctx, e)
    return truth("E20", NAME, f"E20:{e['exam_number']}", "The home was invoiced and Medicare was billed too.", holdout=True)
