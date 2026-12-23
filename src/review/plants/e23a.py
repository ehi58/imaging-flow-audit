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


VARIANTS = {
    "xray_on_a_second_claim": xray_on_a_second_claim,
    "ultrasound_twice_on_one_claim": ultrasound_twice_on_one_claim,
    "whole_claim_sent_twice": whole_claim_sent_twice,
}
