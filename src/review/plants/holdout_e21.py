"""Hold-out for E21, written after the check was frozen: the line carries the
reading-only modifier (26) in place of the scan-only modifier (TC)."""
from . import Ctx, truth

NAME = "reading_only_modifier"


def plant(ctx: Ctx) -> dict:
    e = ctx.pick_exam(lambda e: ctx.kind(e["exam_done"]) == "x-ray" and ctx.billed_medicare(e))
    ln = ctx.exam_line(e["exam_number"])
    ln["modifiers"] = " ".join("26" if m == "TC" else m for m in ln["modifiers"].split())
    ln["allowed_amount"] = f"{ctx.prices.by_code[ln['code']].reading_only:.2f}"
    return truth("E21", NAME, f"E21:{e['exam_number']}", "The reading was billed in place of the scan.", holdout=True)
