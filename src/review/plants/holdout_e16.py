"""Hold-out for E16, written after the check was frozen: two set-up fees for one
x-ray, for a patient who also had an EKG. Both lines name the x-ray exam."""
from . import Ctx, truth

NAME = "second_setup_names_the_xray"


def plant(ctx: Ctx) -> dict:
    def want(e):
        mine = [x for x in ctx.on_trip(e["trip_number"]) if x["patient_number"] == e["patient_number"]]
        return ctx.kind(e["exam_done"]) == "x-ray" and ctx.billed_medicare(e) and sorted(ctx.kind(x["exam_done"]) for x in mine) == ["EKG", "x-ray"]

    e = ctx.pick_exam(want)
    setup = next(c for c in ctx.lines(e["exam_number"]) if c["code"] == "Q0092")
    row = ctx.add_line(setup)
    return truth("E16", NAME, f"E16:{row['claim_number']}:{row['line']}", "A second set-up fee, billed for the EKG and filed under the x-ray exam.", holdout=True)
