"""Plant E20: a resident on a covered skilled stay, billed to Medicare instead of the home."""
from . import Ctx, truth
from ..model import MEDICARE


def _bill_medicare(ctx: Ctx, e: dict) -> None:
    kind = ctx.kind(e["exam_done"])
    supplier = ctx.s.idtf_supplier if kind == "ultrasound" else ctx.s.xray_supplier
    mods = "TC" + (f" {e['side']}" if e["side"] in ("LT", "RT") else "")
    base = {"exam_number": e["exam_number"], "trip_number": e["trip_number"], "patient_number": e["patient_number"], "service_date": e["exam_date"], "supplier_number": supplier, "payer": MEDICARE, "status": "paid"}
    first = ctx.add_line(None, **base, code=e["exam_done"], modifiers=mods, allowed_amount=ctx.prices.scan(e["exam_done"]))
    if kind == "x-ray":
        ctx.add_line(first, code="Q0092", modifiers="", allowed_amount=ctx.prices.setup)
        ctx.add_line(first, exam_number="", **ctx.trip_fee(len(ctx.xray_patients(e["trip_number"]))))


def _plant(ctx: Ctx, variant: str, kind: str) -> dict:
    e = ctx.pick_exam(lambda e: ctx.kind(e["exam_done"]) == kind and ctx.on_stay(e) and ctx.invoiced(e["exam_number"]) and ctx.alone_for_patient(e))
    ctx.remove("home_invoices", lambda i: i["exam_number"] == e["exam_number"])
    _bill_medicare(ctx, e)
    return truth("E20", variant, f"E20:{e['exam_number']}", "The resident was on a covered skilled stay. Medicare was billed and the home was not.")


VARIANTS = {
    "xray_billed_to_medicare": lambda ctx: _plant(ctx, "xray_billed_to_medicare", "x-ray"),
    "ultrasound_billed_to_medicare": lambda ctx: _plant(ctx, "ultrasound_billed_to_medicare", "ultrasound"),
}
