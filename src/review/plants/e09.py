"""Plant E09: a billed exam with no signed report."""
from . import Ctx, truth
from ..model import MEDICARE


def _plant(ctx: Ctx, variant: str, kind: str, medicare: bool) -> dict:
    def want(e):
        ln = ctx.exam_line(e["exam_number"])
        return ctx.kind(e["exam_done"]) == kind and ln is not None and (ln["payer"] == MEDICARE) == medicare and ctx.alone_for_patient(e)

    e = ctx.pick_exam(want, hold_trip=False)
    ctx.remove("reports", lambda r: r["exam_number"] == e["exam_number"])
    return truth("E09", variant, f"E09:{e['exam_number']}", "The report row was taken out of the reports file.")


VARIANTS = {
    "no_report_xray": lambda ctx: _plant(ctx, "no_report_xray", "x-ray", True),
    "no_report_ultrasound": lambda ctx: _plant(ctx, "no_report_ultrasound", "ultrasound", True),
    "no_report_other_payer": lambda ctx: _plant(ctx, "no_report_other_payer", "x-ray", False),
}
