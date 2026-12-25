"""Plant E14: an x-ray order with no reason on it."""
from . import Ctx, truth
from ..model import MEDICARE


def _plant(ctx: Ctx, variant: str, text: str, medicare: bool) -> dict:
    def want(e):
        ln = ctx.exam_line(e["exam_number"])
        return ctx.kind(e["exam_done"]) == "x-ray" and ln is not None and (ln["payer"] == MEDICARE) == medicare and ctx.alone_for_patient(e)

    e = ctx.pick_exam(want, hold_trip=False)
    for o in ctx.rows["orders"]:
        if o["exam_number"] == e["exam_number"]:
            o["reason"] = text
    return truth("E14", variant, f"E14:{e['exam_number']}", "The reason on the order was emptied.")


VARIANTS = {
    "reason_empty": lambda ctx: _plant(ctx, "reason_empty", "", True),
    "reason_spaces": lambda ctx: _plant(ctx, "reason_spaces", "   ", True),
    "reason_empty_other_payer": lambda ctx: _plant(ctx, "reason_empty_other_payer", "", False),
}
