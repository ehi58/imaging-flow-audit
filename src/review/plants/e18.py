"""Plant E18: a billed x-ray with no set-up fee, or an x-ray trip with no trip fee."""
from . import Ctx, truth
from ..model import MEDICARE


def no_setup_fee(ctx: Ctx) -> dict:
    e = ctx.pick_exam(lambda e: ctx.kind(e["exam_done"]) == "x-ray" and ctx.billed_medicare(e) and ctx.alone_for_patient(e))
    ctx.remove("claims", lambda c: c["exam_number"] == e["exam_number"] and c["code"] == "Q0092")
    ctx.renumber()
    return truth("E18", "no_setup_fee", f"E18:setup:{e['exam_number']}", "The set-up fee line was taken off the bill.")


def no_trip_fee(ctx: Ctx) -> dict:
    def want(t):
        exams = ctx.on_trip(t["trip_number"])
        return len(exams) == 1 and ctx.kind(exams[0]["exam_done"]) == "x-ray" and ctx.billed_medicare(exams[0]) and ctx.trip_lines(t["trip_number"])

    t = ctx.pick_trip(want)
    lines = ctx.trip_lines(t["trip_number"])
    ctx.remove("claims", lambda c: c in lines)
    ctx.renumber()
    return truth("E18", "no_trip_fee", f"E18:trip:{t['trip_number']}", "The trip fee line was taken off the bill.")


def one_patient_of_two_has_no_trip_fee(ctx: Ctx) -> dict:
    """The hold-out of round 1. The check missed it then and was changed for it."""
    def want(t):
        trip = t["trip_number"]
        lines = ctx.trip_lines(trip)
        return len(ctx.xray_patients(trip)) == 2 and ctx.trip_is_plain(trip) and len(lines) == 2 and any(c["payer"] == MEDICARE for c in lines)

    t = ctx.pick_trip(want)
    gone = [c for c in ctx.trip_lines(t["trip_number"]) if c["payer"] == MEDICARE][-1]
    ctx.remove("claims", lambda c: c is gone)
    ctx.renumber()
    return truth("E18", "one_patient_of_two_has_no_trip_fee", f"E18:trip:{t['trip_number']}", "Two patients shared the trip. One of them has no trip fee line.")


VARIANTS = {"no_setup_fee": no_setup_fee, "no_trip_fee": no_trip_fee, "one_patient_of_two_has_no_trip_fee": one_patient_of_two_has_no_trip_fee}
