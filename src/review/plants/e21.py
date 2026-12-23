"""Plant E21: the whole exam billed, when the outside group did the reading."""
from . import Ctx, truth


def _plant(ctx: Ctx, variant: str, kind: str) -> dict:
    e = ctx.pick_exam(lambda e: ctx.kind(e["exam_done"]) == kind and ctx.billed_medicare(e))
    ln = ctx.exam_line(e["exam_number"])
    ln["modifiers"] = " ".join(m for m in ln["modifiers"].split() if m != "TC")
    ln["allowed_amount"] = f"{ctx.prices.whole(ln['code']):.2f}"
    return truth("E21", variant, f"E21:{e['exam_number']}", "The scan-only modifier (TC) was taken off the bill line.")


VARIANTS = {
    "xray_whole_exam": lambda ctx: _plant(ctx, "xray_whole_exam", "x-ray"),
    "ultrasound_whole_exam": lambda ctx: _plant(ctx, "ultrasound_whole_exam", "ultrasound"),
}
