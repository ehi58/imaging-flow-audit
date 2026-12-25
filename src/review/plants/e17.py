"""Plant E17: a finished exam with a signed report that was never billed."""
from . import Ctx, truth


def _unbill(ctx: Ctx, e: dict) -> None:
    trip_lines = ctx.trip_lines(e["trip_number"], e["patient_number"])
    ctx.remove("claims", lambda c: c["exam_number"] == e["exam_number"] or c in trip_lines)
    ctx.renumber()


def xray_solo_trip(ctx: Ctx) -> dict:
    e = ctx.pick_exam(lambda e: ctx.kind(e["exam_done"]) == "x-ray" and ctx.billed_medicare(e) and len(ctx.on_trip(e["trip_number"])) == 1)
    _unbill(ctx, e)
    return truth("E17", "xray_solo_trip", f"E17:{e['exam_number']}", "An x-ray, alone on its trip. The exam, the set-up and the trip were never billed.")


def xray_shared_trip(ctx: Ctx) -> dict:
    def want(e):
        trip = e["trip_number"]
        return ctx.kind(e["exam_done"]) == "x-ray" and ctx.billed_medicare(e) and ctx.alone_for_patient(e) and len(ctx.xray_patients(trip)) >= 2 and ctx.trip_is_plain(trip)

    e = ctx.pick_exam(want)
    _unbill(ctx, e)
    return truth("E17", "xray_shared_trip", f"E17:{e['exam_number']}", "An x-ray on a shared trip. The exam, the set-up and this patient's share of the trip were never billed.")


def ultrasound_both_legs(ctx: Ctx) -> dict:
    e = ctx.pick_exam(lambda e: e["exam_done"] in ("93970", "93925") and ctx.billed_medicare(e))
    _unbill(ctx, e)
    return truth("E17", "ultrasound_both_legs", f"E17:{e['exam_number']}", "An ultrasound of both legs, never billed.")


def ekg(ctx: Ctx) -> dict:
    e = ctx.pick_exam(lambda e: e["exam_done"] == "93005" and ctx.billed_medicare(e) and len(ctx.on_trip(e["trip_number"])) == 1)
    _unbill(ctx, e)
    return truth("E17", "ekg", f"E17:{e['exam_number']}", "An EKG tracing, never billed.")


def only_the_fees_were_billed(ctx: Ctx) -> dict:
    """The hold-out of round 1. The check missed it then and was changed for it."""
    e = ctx.pick_exam(lambda e: ctx.kind(e["exam_done"]) == "x-ray" and ctx.billed_medicare(e) and ctx.alone_for_patient(e))
    ctx.remove("claims", lambda c: c["exam_number"] == e["exam_number"] and c["code"] != "Q0092")
    ctx.renumber()
    return truth("E17", "only_the_fees_were_billed", f"E17:{e['exam_number']}", "The exam itself was never billed. Its set-up fee and its trip fee were.")


VARIANTS = {"only_the_fees_were_billed": only_the_fees_were_billed, "xray_solo_trip": xray_solo_trip, "xray_shared_trip": xray_shared_trip, "ultrasound_both_legs": ultrasound_both_legs, "ekg": ekg}
