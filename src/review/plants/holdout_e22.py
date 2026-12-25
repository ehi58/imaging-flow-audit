"""Hold-out for E22, written after the check was frozen: the ultrasound went out
under the x-ray supplier number and was paid."""
from . import Ctx, truth

NAME = "under_xray_number_and_paid"


def plant(ctx: Ctx) -> dict:
    e = ctx.pick_exam(lambda e: ctx.kind(e["exam_done"]) == "ultrasound" and ctx.billed_medicare(e))
    ctx.exam_line(e["exam_number"])["supplier_number"] = ctx.s.xray_supplier
    return truth("E22", NAME, f"E22:{e['exam_number']}", "The ultrasound was billed under the x-ray supplier number. It was paid.", holdout=True)
