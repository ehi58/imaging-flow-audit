"""Plant E12c: a shared trip billed with the wrong patient count."""
from . import Ctx, truth
from ..model import MEDICARE


def counted_only_part_b(ctx: Ctx) -> dict:
    """Three x-ray patients: one on a skilled stay, one on Medicare Part B, one with a
    commercial plan. The company counted only its Medicare Part B patient."""
    def want(t):
        exams = [e for e in ctx.on_trip(t["trip_number"]) if ctx.kind(e["exam_done"]) == "x-ray"]
        if len(exams) != 3 or len(ctx.on_trip(t["trip_number"])) != 3:
            return False
        stay = [e for e in exams if ctx.on_stay(e)]
        rest = sorted(ctx.payer(e["patient_number"]) for e in exams if not ctx.on_stay(e))
        return len(stay) == 1 and rest == ["Commercial", MEDICARE]

    t = ctx.pick_trip(want)
    trip = t["trip_number"]
    for c in ctx.trip_lines(trip):
        if c["payer"] == MEDICARE:
            c["code"], c["modifiers"], c["allowed_amount"] = "R0070", "", f"{ctx.prices.trip:.2f}"
    ctx.remove("claims", lambda c: c in ctx.trip_lines(trip) and c["payer"] != MEDICARE)
    ctx.renumber()
    return truth("E12c", "counted_only_part_b", f"E12c:{trip}", "Three x-ray patients. Only the Medicare Part B patient was counted.")


def billed_for_too_many(ctx: Ctx) -> dict:
    def want(t):
        trip = t["trip_number"]
        lines = ctx.trip_lines(trip)
        return len(ctx.xray_patients(trip)) == 2 and ctx.trip_is_plain(trip) and len(lines) == 2 and all(c["payer"] == MEDICARE for c in lines)

    t = ctx.pick_trip(want)
    for c in ctx.trip_lines(t["trip_number"]):
        c.update(ctx.trip_fee(3))
    return truth("E12c", "billed_for_too_many", f"E12c:{t['trip_number']}", "Two x-ray patients, billed as a trip shared by three.")


VARIANTS = {"counted_only_part_b": counted_only_part_b, "billed_for_too_many": billed_for_too_many}
