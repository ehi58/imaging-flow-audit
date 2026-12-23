"""Hold-out for E19, written after the check was frozen: both legs were scanned
and the one-leg code was billed."""
from . import Ctx, truth

NAME = "one_leg_billed_both_scanned"


def plant(ctx: Ctx) -> dict:
    e = ctx.pick_exam(lambda e: e["exam_done"] == "93970" and ctx.billed_medicare(e))
    ln = ctx.exam_line(e["exam_number"])
    ln["code"], ln["allowed_amount"] = "93971", f"{ctx.prices.scan('93971'):.2f}"
    return truth("E19", NAME, f"E19:{e['exam_number']}", "Both legs were scanned. The bill says one leg.", holdout=True)
