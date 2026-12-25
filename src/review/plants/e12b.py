"""Plant E12b: a shared trip billed as one-patient trips."""
from . import Ctx, truth
from ..model import MEDICARE


def _plant(ctx: Ctx, variant: str, patients: int, medicare_patients: int) -> dict:
    def want(t):
        trip = t["trip_number"]
        xp = ctx.xray_patients(trip)
        lines = ctx.trip_lines(trip)
        return len(xp) == patients and ctx.trip_is_plain(trip) and len(lines) == patients and sum(1 for c in lines if c["payer"] == MEDICARE) == medicare_patients

    t = ctx.pick_trip(want)
    for c in ctx.trip_lines(t["trip_number"]):
        c["allowed_amount"] = f"{float(c['allowed_amount']) * patients:.2f}" if c["payer"] != MEDICARE else f"{ctx.prices.trip:.2f}"
        c["code"], c["modifiers"] = "R0070", ""
    return truth("E12b", variant, f"E12b:{t['trip_number']}", f"Each of the {patients} bills got the one-patient trip fee.")


VARIANTS = {
    "two_patients_both_medicare": lambda ctx: _plant(ctx, "two_patients_both_medicare", 2, 2),
    "three_patients_two_medicare": lambda ctx: _plant(ctx, "three_patients_two_medicare", 3, 2),
    "two_patients_one_medicare": lambda ctx: _plant(ctx, "two_patients_one_medicare", 2, 1),
}
