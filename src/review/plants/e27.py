"""Plant E27: the order names another side, or another body part, than the exam record. Tests only: the sample month has neither."""
from . import Ctx, truth

OTHER_SIDE = {"LT": "RT", "RT": "LT"}
# Another body part of the same limb. Each pair is two exams that our price list holds.
OTHER_PART = {"73110": "73130", "73130": "73110", "73562": "73590", "73590": "73562", "73502": "73552", "73552": "73502", "73610": "73630", "73630": "73610", "73030": "73060", "73060": "73030"}


def _order(ctx: Ctx, e: dict) -> dict:
    (o,) = [o for o in ctx.rows["orders"] if o["exam_number"] == e["exam_number"]]
    return o


def _one_order(ctx: Ctx, e: dict) -> bool:
    return sum(1 for o in ctx.rows["orders"] if o["exam_number"] == e["exam_number"]) == 1


def order_names_other_side(ctx: Ctx) -> dict:
    e = ctx.pick_exam(lambda e: e["side"] in OTHER_SIDE and ctx.billed_medicare(e) and _one_order(ctx, e), hold_trip=False)
    _order(ctx, e)["side"] = OTHER_SIDE[e["side"]]
    return truth("E27", "order_names_other_side", f"E27:{e['exam_number']}", "The order names the other side. The exam record and the bill agree with each other.")


def order_names_another_body_part(ctx: Ctx) -> dict:
    e = ctx.pick_exam(lambda e: e["exam_done"] in OTHER_PART and ctx.billed_medicare(e) and _one_order(ctx, e), hold_trip=False)
    _order(ctx, e)["exam_ordered"] = OTHER_PART[e["exam_done"]]
    return truth("E27", "order_names_another_body_part", f"E27:{e['exam_number']}", "The order names another body part. The exam record and the bill agree with each other.")


def order_for_both_sides(ctx: Ctx) -> dict:
    """Round 4: no finding. Round 5: a finding, when no other finished exam covers the second side."""
    e = ctx.pick_exam(lambda e: e["side"] in OTHER_SIDE and ctx.billed_medicare(e) and _one_order(ctx, e), hold_trip=False)
    _order(ctx, e)["side"] = "both"
    return truth("E27", "order_for_both_sides", f"E27:{e['exam_number']}", "The order is for both sides. The records show one side only.")


def order_for_both_sides_and_an_exam_for_each_side(ctx: Ctx) -> dict:
    """No finding. The order is for both sides, and a second finished exam under the same order names the other side."""
    e = ctx.pick_exam(lambda e: e["side"] in OTHER_SIDE and ctx.billed_medicare(e) and _one_order(ctx, e), hold_trip=False)
    _order(ctx, e)["side"] = "both"
    twin = dict(e, exam_number=e["exam_number"] + "-2", side=OTHER_SIDE[e["side"]])
    ctx.rows["exams"].append(twin)
    ctx.used_exams.add(twin["exam_number"])
    return truth("E27", "order_for_both_sides_and_an_exam_for_each_side", "", "The order is for both sides. One exam for each side. No finding.")


VARIANTS = {
    "order_names_other_side": order_names_other_side,
    "order_names_another_body_part": order_names_another_body_part,
    "order_for_both_sides": order_for_both_sides,
    "order_for_both_sides_and_an_exam_for_each_side": order_for_both_sides_and_an_exam_for_each_side,
}
