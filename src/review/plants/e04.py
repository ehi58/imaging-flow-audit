"""Plant E04: a billed exam with no order on file."""
from . import Ctx, truth


def _target(ctx: Ctx) -> dict:
    return ctx.pick_exam(lambda e: ctx.kind(e["exam_done"]) == "x-ray" and ctx.billed_medicare(e) and ctx.alone_for_patient(e), hold_trip=False)


def order_missing(ctx: Ctx) -> dict:
    e = _target(ctx)
    ctx.remove("orders", lambda o: o["exam_number"] == e["exam_number"])
    return truth("E04", "order_missing", f"E04:{e['exam_number']}", "The order row was taken out of the orders file.")


def order_number_blank(ctx: Ctx) -> dict:
    e = _target(ctx)
    ctx.remove("orders", lambda o: o["exam_number"] == e["exam_number"])
    e["order_number"] = ""
    return truth("E04", "order_number_blank", f"E04:{e['exam_number']}", "No order row, and the exam record names no order.")


VARIANTS = {"order_missing": order_missing, "order_number_blank": order_number_blank}
