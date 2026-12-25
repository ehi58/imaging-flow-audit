"""Plant E11: the views billed don't match the images taken."""
from . import Ctx, truth


def _plant(ctx: Ctx, variant: str, done: str, billed: str) -> dict:
    e = ctx.pick_exam(lambda e: e["exam_done"] == done and ctx.billed_medicare(e))
    ln = ctx.exam_line(e["exam_number"])
    ln["code"], ln["allowed_amount"] = billed, f"{ctx.prices.scan(billed):.2f}"
    return truth("E11", variant, f"E11:{e['exam_number']}", f"The exam was {done}. The bill says {billed}.")


VARIANTS = {
    "two_views_billed_one_image": lambda ctx: _plant(ctx, "two_views_billed_one_image", "71045", "71046"),
    "one_view_billed_two_images": lambda ctx: _plant(ctx, "one_view_billed_two_images", "71046", "71045"),
}
