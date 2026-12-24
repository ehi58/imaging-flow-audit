"""Plant E25: an order dated after its exam."""
from datetime import date, timedelta

from . import Ctx, truth


def _day(e: dict, add: int) -> str:
    return (date.fromisoformat(e["exam_date"]) + timedelta(days=add)).isoformat()


def _xray(ctx: Ctx) -> dict:
    return ctx.pick_exam(lambda e: ctx.kind(e["exam_done"]) == "x-ray" and ctx.billed_medicare(e) and ctx.alone_for_patient(e), hold_trip=False)


def order_dated_after_xray(ctx: Ctx) -> dict:
    e = _xray(ctx)
    for o in ctx.rows["orders"]:
        if o["exam_number"] == e["exam_number"]:
            o["order_date"] = _day(e, 2)
    return truth("E25", "order_dated_after_xray", f"E25:{e['exam_number']}", "The order is dated two days after the x-ray.")


def _two_orders(ctx: Ctx, e: dict, **first_values) -> None:
    """Give the exam two orders: a replaced one dated the day before the exam,
    and the order in force, dated two days after it."""
    i = next(i for i, o in enumerate(ctx.rows["orders"]) if o["exam_number"] == e["exam_number"])
    first = dict(ctx.rows["orders"][i], order_number=ctx.rows["orders"][i]["order_number"] + "-1", order_status="replaced", order_date=_day(e, -1))
    first.update(first_values)
    ctx.rows["orders"][i].update(order_status="changed", order_date=_day(e, 2))
    ctx.rows["orders"].insert(i, first)


def early_order_for_another_exam(ctx: Ctx) -> dict:
    """Tests only. The order dated before the exam was for another exam. The
    order for the exam that was done is dated two days after it."""
    e = _xray(ctx)
    _two_orders(ctx, e, exam_ordered="74018" if e["exam_done"] != "74018" else "71045", side="")
    return truth("E25", "early_order_for_another_exam", f"E25:{e['exam_number']}", "The early order names another exam. The order that fits is dated after the x-ray.")


def early_order_replaced_after_exam(ctx: Ctx) -> dict:
    """Tests only, and no finding. The order dated before the exam names the
    same exam and side and has a reason. It was replaced two days after the exam."""
    e = _xray(ctx)
    _two_orders(ctx, e)
    return truth("E25", "early_order_replaced_after_exam", "", "An order on time covers the exam. A later order replaced it. No finding.")


VARIANTS = {
    "order_dated_after_xray": order_dated_after_xray,
    "early_order_for_another_exam": early_order_for_another_exam,
    "early_order_replaced_after_exam": early_order_replaced_after_exam,
}
