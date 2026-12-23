"""Plant E02: the side billed doesn't match the exam."""
from . import Ctx, truth


def side_swapped(ctx: Ctx) -> dict:
    e = ctx.pick_exam(lambda e: ctx.kind(e["exam_done"]) == "x-ray" and e["side"] in ("LT", "RT") and ctx.billed_medicare(e))
    ln = ctx.exam_line(e["exam_number"])
    other = "RT" if e["side"] == "LT" else "LT"
    ln["modifiers"] = ln["modifiers"].replace(e["side"], other)
    return truth("E02", "side_swapped", f"E02:{e['exam_number']}", "The side on the bill was swapped.")


VARIANTS = {"side_swapped": side_swapped}
