"""Plant E26: the bill's code is for a different exam than the record shows."""
from . import Ctx, truth


def _plant(ctx: Ctx, variant: str, done: str, billed: str, note: str) -> dict:
    e = ctx.pick_exam(lambda e: e["exam_done"] == done and ctx.billed_medicare(e) and ctx.alone_for_patient(e))
    ln = ctx.exam_line(e["exam_number"])
    ln["code"], ln["allowed_amount"] = billed, f"{ctx.prices.scan(billed):.2f}"
    return truth("E26", variant, f"E26:{e['exam_number']}", note)


VARIANTS = {
    "ankle_billed_as_foot": lambda ctx: _plant(ctx, "ankle_billed_as_foot", "73610", "73630", "An ankle x-ray was billed with the code for a foot x-ray."),
    # Tests only.
    "chest_billed_as_hip": lambda ctx: _plant(ctx, "chest_billed_as_hip", "71045", "73502", "A chest x-ray was billed with the code for a hip x-ray."),
}
