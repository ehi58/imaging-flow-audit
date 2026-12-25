"""Plant E24: a bill for an exam that was cancelled, or that is not in the exams file."""
from . import Ctx, NoTarget, truth
from ..model import MEDICARE


def cancelled_exam_billed(ctx: Ctx) -> dict:
    """A cancelled x-ray, billed with its set-up fee and paid."""
    pool = [e for e in ctx.rows["exams"] if e["status"] == "cancelled" and e["exam_number"] not in ctx.used_exams and ctx.kind(e["exam_done"]) == "x-ray"
            and ctx.payer(e["patient_number"]) == MEDICARE and not ctx.on_stay(e) and not ctx.lines(e["exam_number"])]
    if not pool:
        raise NoTarget("no cancelled exam left for this plant")
    e = ctx.rng.choice(pool)
    ctx.used_exams.add(e["exam_number"])
    mods = "TC" + (f" {e['side']}" if e["side"] in ("LT", "RT") else "")
    base = {"exam_number": e["exam_number"], "trip_number": e["trip_number"], "patient_number": e["patient_number"], "service_date": e["exam_date"], "supplier_number": ctx.s.xray_supplier, "payer": MEDICARE, "status": "paid"}
    first = ctx.add_line(None, **base, code=e["exam_done"], modifiers=mods, allowed_amount=ctx.prices.scan(e["exam_done"]))
    ctx.add_line(first, code="Q0092", modifiers="", allowed_amount=ctx.prices.setup)
    return truth("E24", "cancelled_exam_billed", f"E24:{e['exam_number']}", "A cancelled x-ray was billed with its set-up fee, and paid.")


def exam_not_in_file(ctx: Ctx) -> dict:
    """Tests only. A paid line names an exam number that the exams file doesn't have."""
    e = ctx.pick_exam(lambda e: ctx.kind(e["exam_done"]) == "ultrasound" and ctx.billed_medicare(e))
    ln = ctx.exam_line(e["exam_number"])
    again = {k: v for k, v in ln.items() if k not in ("claim_number", "line")}
    again["exam_number"] = "X-9999"
    ctx.add_line(None, **again)
    return truth("E24", "exam_not_in_file", "E24:X-9999", "A paid line names an exam that is not in the exams file.")


def exam_number_mistyped(ctx: Ctx) -> dict:
    """Tests only. The bill for a finished x-ray carries a number that the exams
    file doesn't have: the exam line and its set-up line. The trip fee is as it was."""
    e = ctx.pick_exam(lambda e: ctx.kind(e["exam_done"]) == "x-ray" and ctx.billed_medicare(e) and ctx.alone_for_patient(e))
    for c in ctx.lines(e["exam_number"]):
        c["exam_number"] = "X-9999"
    return truth("E24", "exam_number_mistyped", "E24:X-9999", f"The bill for exam {e['exam_number']} names exam X-9999.")


VARIANTS = {"cancelled_exam_billed": cancelled_exam_billed, "exam_not_in_file": exam_not_in_file, "exam_number_mistyped": exam_number_mistyped}
