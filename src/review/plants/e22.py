"""Plant E22: an ultrasound billed under the x-ray supplier number."""
from . import Ctx, truth


def ultrasound_under_xray_number_denied(ctx: Ctx) -> dict:
    e = ctx.pick_exam(lambda e: ctx.kind(e["exam_done"]) == "ultrasound" and ctx.billed_medicare(e))
    ln = ctx.exam_line(e["exam_number"])
    ln["supplier_number"], ln["status"], ln["allowed_amount"] = ctx.s.xray_supplier, "denied", "0.00"
    return truth("E22", "ultrasound_under_xray_number_denied", f"E22:{e['exam_number']}", "The ultrasound went out under the x-ray supplier number and was denied.")


VARIANTS = {"ultrasound_under_xray_number_denied": ultrasound_under_xray_number_denied}
