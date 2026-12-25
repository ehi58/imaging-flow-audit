"""Plant E23, first part: the same exam on two paid bill lines."""
from . import Ctx, truth


def xray_on_a_second_claim(ctx: Ctx) -> dict:
    """The x-ray went out again on a claim of its own, and was paid again."""
    e = ctx.pick_exam(lambda e: ctx.kind(e["exam_done"]) == "x-ray" and ctx.billed_medicare(e) and ctx.alone_for_patient(e))
    ln = ctx.exam_line(e["exam_number"])
    again = {k: v for k, v in ln.items() if k not in ("claim_number", "line")}
    ctx.add_line(None, **again)
    return truth("E23a", "xray_on_a_second_claim", f"E23a:{e['exam_number']}", "The x-ray was paid on two claims.")


def ultrasound_twice_on_one_claim(ctx: Ctx) -> dict:
    e = ctx.pick_exam(lambda e: ctx.kind(e["exam_done"]) == "ultrasound" and ctx.billed_medicare(e) and ctx.alone_for_patient(e))
    ctx.add_line(ctx.exam_line(e["exam_number"]))
    return truth("E23a", "ultrasound_twice_on_one_claim", f"E23a:{e['exam_number']}", "The ultrasound is on two paid lines of one claim.")


def whole_claim_sent_twice(ctx: Ctx) -> dict:
    """Tests only. The exam and its set-up fee were both paid twice: one finding."""
    e = ctx.pick_exam(lambda e: ctx.kind(e["exam_done"]) == "x-ray" and ctx.billed_medicare(e) and ctx.alone_for_patient(e) and len(ctx.xray_patients(e["trip_number"])) >= 2)
    first = None
    for ln in list(ctx.lines(e["exam_number"])):
        again = {k: v for k, v in ln.items() if k not in ("claim_number", "line")}
        first = ctx.add_line(first, **again) if first else ctx.add_line(None, **again)
    return truth("E23a", "whole_claim_sent_twice", f"E23a:{e['exam_number']}", "The exam line and the set-up line were both paid twice.")


def whole_claim_with_trip_fee_sent_twice(ctx: Ctx) -> dict:
    """Tests only. The whole claim went out twice and was paid twice: the exam
    line, the set-up line and the patient's trip fee. One finding."""
    def want(e):
        return ctx.kind(e["exam_done"]) == "x-ray" and ctx.billed_medicare(e) and ctx.alone_for_patient(e) and len(ctx.trip_lines(e["trip_number"], e["patient_number"])) == 1

    e = ctx.pick_exam(want)
    first = None
    for ln in list(ctx.lines(e["exam_number"])) + ctx.trip_lines(e["trip_number"], e["patient_number"]):
        again = {k: v for k, v in ln.items() if k not in ("claim_number", "line")}
        first = ctx.add_line(first, **again) if first else ctx.add_line(None, **again)
    return truth("E23a", "whole_claim_with_trip_fee_sent_twice", f"E23a:{e['exam_number']}", "The exam line, the set-up line and the trip fee were all paid twice.")


def paid_by_medicare_and_a_plan(ctx: Ctx) -> dict:
    """Tests only. The x-ray was billed to Medicare and also to a Medicare
    Advantage plan, on two claims. Both paid."""
    e = ctx.pick_exam(lambda e: ctx.kind(e["exam_done"]) == "x-ray" and ctx.billed_medicare(e) and ctx.alone_for_patient(e))
    again = {k: v for k, v in ctx.exam_line(e["exam_number"]).items() if k not in ("claim_number", "line")}
    ctx.add_line(None, **dict(again, payer="Medicare Advantage"))
    return truth("E23a", "paid_by_medicare_and_a_plan", f"E23a:{e['exam_number']}", "Medicare and a Medicare Advantage plan both paid for the x-ray.")


VARIANTS = {
    "xray_on_a_second_claim": xray_on_a_second_claim,
    "ultrasound_twice_on_one_claim": ultrasound_twice_on_one_claim,
    "whole_claim_sent_twice": whole_claim_sent_twice,
    "paid_by_medicare_and_a_plan": paid_by_medicare_and_a_plan,
    "whole_claim_with_trip_fee_sent_twice": whole_claim_with_trip_fee_sent_twice,
}
