"""Hold-out for E27, written after the check was frozen (commit ec9b865): the order was changed on the day of
the exam, and the changed order names the other side. The replaced row and the row in force carry the same date."""
from . import Ctx, truth

NAME = "order_changed_on_the_exam_day_to_the_other_side"
OTHER_SIDE = {"LT": "RT", "RT": "LT"}


def plant(ctx: Ctx) -> dict:
    e = ctx.pick_exam(lambda e: e["side"] in OTHER_SIDE and ctx.billed_medicare(e) and sum(1 for o in ctx.rows["orders"] if o["exam_number"] == e["exam_number"]) == 1, hold_trip=False)
    i = next(i for i, o in enumerate(ctx.rows["orders"]) if o["exam_number"] == e["exam_number"])
    o = ctx.rows["orders"][i]
    first = dict(o, order_number=o["order_number"] + "-1", order_status="replaced", order_date=e["exam_date"])
    o.update(order_status="changed", order_date=e["exam_date"], side=OTHER_SIDE[e["side"]])
    ctx.rows["orders"].insert(i, first)
    return truth("E27", NAME, f"E27:{e['exam_number']}", "The order was changed on the day of the exam. The order in force names the other side.", holdout=True)
