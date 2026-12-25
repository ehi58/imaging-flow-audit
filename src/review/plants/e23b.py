"""Plant E23, second part: a trip fee or a set-up fee paid twice."""
from . import Ctx, truth


def two_trip_fees_one_patient(ctx: Ctx) -> dict:
    def want(t):
        exams = ctx.on_trip(t["trip_number"])
        return len(exams) == 1 and ctx.kind(exams[0]["exam_done"]) == "x-ray" and ctx.billed_medicare(exams[0]) and len(ctx.trip_lines(t["trip_number"])) == 1

    t = ctx.pick_trip(want)
    ln = ctx.trip_lines(t["trip_number"])[0]
    ctx.add_line(ln)
    return truth("E23b", "two_trip_fees_one_patient", f"E23b:trip:{t['trip_number']}:{ln['patient_number']}", "One patient, one trip, two paid trip fees.")


def two_setup_fees_one_xray(ctx: Ctx) -> dict:
    e = ctx.pick_exam(lambda e: ctx.kind(e["exam_done"]) == "x-ray" and ctx.billed_medicare(e) and ctx.alone_for_patient(e))
    setup = next(c for c in ctx.lines(e["exam_number"]) if c["code"] == "Q0092")
    ctx.add_line(setup)
    return truth("E23b", "two_setup_fees_one_xray", f"E23b:setup:{e['exam_number']}", "One x-ray exam, two paid set-up fees.")


def second_setup_names_the_xray(ctx: Ctx) -> dict:
    """Tests only. The hold-out of E16 in round 1: a patient had one x-ray and one
    EKG, and two set-up fees were billed. Both name the x-ray exam."""
    def want(e):
        mine = [x for x in ctx.on_trip(e["trip_number"]) if x["patient_number"] == e["patient_number"]]
        return ctx.kind(e["exam_done"]) == "x-ray" and ctx.billed_medicare(e) and sorted(ctx.kind(x["exam_done"]) for x in mine) == ["EKG", "x-ray"]

    e = ctx.pick_exam(want)
    setup = next(c for c in ctx.lines(e["exam_number"]) if c["code"] == "Q0092")
    ctx.add_line(setup)
    return truth("E23b", "second_setup_names_the_xray", f"E23b:setup:{e['exam_number']}", "A second set-up fee, billed for the EKG and filed under the x-ray exam.")


def one_setup_line_of_two_units_one_xray(ctx: Ctx) -> dict:
    """Tests only. One set-up line with 2 units, for a patient with one x-ray."""
    e = ctx.pick_exam(lambda e: ctx.kind(e["exam_done"]) == "x-ray" and ctx.billed_medicare(e) and ctx.alone_for_patient(e))
    setup = next(c for c in ctx.lines(e["exam_number"]) if c["code"] == "Q0092")
    setup["units"], setup["allowed_amount"] = 2, f"{2 * ctx.prices.setup:.2f}"
    return truth("E23b", "one_setup_line_of_two_units_one_xray", f"E23b:setup:{e['exam_number']}", "One x-ray exam, one set-up line with 2 units.")


VARIANTS = {
    "two_trip_fees_one_patient": two_trip_fees_one_patient,
    "two_setup_fees_one_xray": two_setup_fees_one_xray,
    "second_setup_names_the_xray": second_setup_names_the_xray,
    "one_setup_line_of_two_units_one_xray": one_setup_line_of_two_units_one_xray,
}
