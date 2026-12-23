"""Plant E25: an order dated after its exam."""
from datetime import date, timedelta

from . import Ctx, truth


def order_dated_after_xray(ctx: Ctx) -> dict:
    e = ctx.pick_exam(lambda e: ctx.kind(e["exam_done"]) == "x-ray" and ctx.billed_medicare(e) and ctx.alone_for_patient(e), hold_trip=False)
    late = (date.fromisoformat(e["exam_date"]) + timedelta(days=2)).isoformat()
    for o in ctx.rows["orders"]:
        if o["exam_number"] == e["exam_number"]:
            o["order_date"] = late
    return truth("E25", "order_dated_after_xray", f"E25:{e['exam_number']}", "The order is dated two days after the x-ray.")


VARIANTS = {"order_dated_after_xray": order_dated_after_xray}
