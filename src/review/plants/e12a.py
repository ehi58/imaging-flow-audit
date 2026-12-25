"""Plant E12a: a trip fee on a bill, and no trip on record."""
from . import Ctx, truth


def trip_record_missing(ctx: Ctx) -> dict:
    def want(t):
        exams = ctx.on_trip(t["trip_number"])
        return len(exams) == 1 and ctx.kind(exams[0]["exam_done"]) == "x-ray" and ctx.billed_medicare(exams[0]) and ctx.trip_lines(t["trip_number"])

    t = ctx.pick_trip(want)
    ctx.remove("trips", lambda r: r["trip_number"] == t["trip_number"])
    return truth("E12a", "trip_record_missing", f"E12a:{t['trip_number']}", "The trip row was taken out of the trips file.")


VARIANTS = {"trip_record_missing": trip_record_missing}
