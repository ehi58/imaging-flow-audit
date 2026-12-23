"""Hold-out for E18, written after the check was frozen: two patients shared a
trip, and one of them has no trip fee on the bill."""
from . import Ctx, truth
from ..model import MEDICARE

NAME = "one_patient_of_two_has_no_trip_fee"


def plant(ctx: Ctx) -> dict:
    def want(t):
        trip = t["trip_number"]
        lines = ctx.trip_lines(trip)
        return len(ctx.xray_patients(trip)) == 2 and ctx.trip_is_plain(trip) and len(lines) == 2 and all(c["payer"] == MEDICARE for c in lines)

    t = ctx.pick_trip(want)
    gone = ctx.trip_lines(t["trip_number"])[1]
    ctx.remove("claims", lambda c: c is gone)
    ctx.renumber()
    return truth("E18", NAME, f"E18:trip:{t['trip_number']}", "One of the two patients has no trip fee line.", holdout=True)
