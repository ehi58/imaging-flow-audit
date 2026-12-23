"""Plant E16: a trip fee or a set-up fee billed for an ultrasound or an EKG."""
from . import Ctx, truth


def _key(row: dict) -> str:
    return f"E16:{row['claim_number']}:{row['line']}"


def trip_fee_ekg_only_paid(ctx: Ctx) -> dict:
    def want(e):
        return e["exam_done"] == "93005" and ctx.billed_medicare(e) and len(ctx.on_trip(e["trip_number"])) == 1

    e = ctx.pick_exam(want)
    row = ctx.add_line(ctx.exam_line(e["exam_number"]), exam_number="", code="R0070", modifiers="", status="paid", allowed_amount=ctx.prices.trip)
    return truth("E16", "trip_fee_ekg_only_paid", _key(row), "A paid trip fee on a visit where the only exam was an EKG.")


def setup_with_ultrasound_denied(ctx: Ctx) -> dict:
    e = ctx.pick_exam(lambda e: ctx.kind(e["exam_done"]) == "ultrasound" and ctx.billed_medicare(e))
    row = ctx.add_line(ctx.exam_line(e["exam_number"]), code="Q0092", modifiers="", status="denied", allowed_amount=0.0)
    return truth("E16", "setup_with_ultrasound_denied", _key(row), "A set-up fee billed with an ultrasound. Denied.")


def trip_fee_ultrasound_denied(ctx: Ctx) -> dict:
    e = ctx.pick_exam(lambda e: ctx.kind(e["exam_done"]) == "ultrasound" and ctx.billed_medicare(e) and ctx.alone_for_patient(e))
    row = ctx.add_line(ctx.exam_line(e["exam_number"]), exam_number="", code="R0070", modifiers="", status="denied", allowed_amount=0.0)
    return truth("E16", "trip_fee_ultrasound_denied", _key(row), "A trip fee billed for an ultrasound visit. Denied.")


VARIANTS = {
    "trip_fee_ekg_only_paid": trip_fee_ekg_only_paid,
    "setup_with_ultrasound_denied": setup_with_ultrasound_denied,
    "trip_fee_ultrasound_denied": trip_fee_ultrasound_denied,
}
