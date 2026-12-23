"""Plant E19: both legs billed, one leg scanned."""
from . import Ctx, truth


def _plant(ctx: Ctx, variant: str, one: str, both: str) -> dict:
    e = ctx.pick_exam(lambda e: e["exam_done"] == one and e["side"] in ("LT", "RT") and ctx.billed_medicare(e))
    ln = ctx.exam_line(e["exam_number"])
    ln["code"], ln["modifiers"], ln["allowed_amount"] = both, "TC", f"{ctx.prices.scan(both):.2f}"
    return truth("E19", variant, f"E19:{e['exam_number']}", f"One leg was scanned ({one}). The bill says both legs ({both}).")


def one_leg_billed_both_scanned(ctx: Ctx) -> dict:
    """The hold-out of round 1. The check missed it then and was changed for it."""
    e = ctx.pick_exam(lambda e: e["exam_done"] == "93970" and ctx.billed_medicare(e))
    ln = ctx.exam_line(e["exam_number"])
    ln["code"], ln["allowed_amount"] = "93971", f"{ctx.prices.scan('93971'):.2f}"
    return truth("E19", "one_leg_billed_both_scanned", f"E19:{e['exam_number']}", "Both legs were scanned. The bill says one leg.")


VARIANTS = {
    "one_leg_billed_both_scanned": one_leg_billed_both_scanned,
    "vein_both_billed_one_scanned": lambda ctx: _plant(ctx, "vein_both_billed_one_scanned", "93971", "93970"),
    "artery_both_billed_one_scanned": lambda ctx: _plant(ctx, "artery_both_billed_one_scanned", "93926", "93925"),
}
