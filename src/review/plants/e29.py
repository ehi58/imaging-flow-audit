"""Plant E29: a rule of the client says an exam is never billed, and a bill names it. Tests only.

A plant leaves the rows as they are, or takes a bill out. It adds the client's rule to `ctx.client_rules`,
as lines of rules.csv. The test reads the rules from there."""
from . import Ctx, truth

WHO = "A. Owner,2026-12-20"


def _rule(ctx: Ctx, line: str) -> None:
    ctx.__dict__.setdefault("client_rules", []).append(f"{line},{WHO}")


def bill_for_an_exam_named_by_number(ctx: Ctx) -> dict:
    e = ctx.pick_exam(lambda e: ctx.billed_medicare(e), hold_trip=False)
    _rule(ctx, f"never-billed,exam,{e['exam_number']},the home pays for this exam")
    return truth("E29", "bill_for_an_exam_named_by_number", f"E29:{e['exam_number']}", "A rule names the exam as never billed. A paid bill names it.")


def bill_for_an_exam_of_a_code_that_is_never_billed(ctx: Ctx) -> dict:
    """The rule names a code. Every exam with that code loses its bill, but one."""
    code = "76770"
    mine = [e for e in ctx.finished() if e["exam_done"] == code and e["exam_number"] not in ctx.used_exams and ctx.lines(e["exam_number"])]
    e = ctx.pick_exam(lambda x: x in mine, hold_trip=False)
    for x in mine:
        if x is not e:
            ctx.used_exams.add(x["exam_number"])
            ctx.remove("claims", lambda c, n=x["exam_number"]: c["exam_number"] == n)
    _rule(ctx, f"never-billed,code,{code},we never bill this exam")
    return truth("E29", "bill_for_an_exam_of_a_code_that_is_never_billed", f"E29:{e['exam_number']}", "A rule names a code as never billed. One exam with that code has a bill.")


def no_bill_for_an_exam_that_is_never_billed(ctx: Ctx) -> dict:
    """No finding. The rule names the exam, and no bill names it."""
    e = ctx.pick_exam(lambda e: ctx.billed_medicare(e) and ctx.kind(e["exam_done"]) != "x-ray", hold_trip=False)
    ctx.remove("claims", lambda c: c["exam_number"] == e["exam_number"])
    _rule(ctx, f"never-billed,exam,{e['exam_number']},the home pays for this exam")
    return truth("E29", "no_bill_for_an_exam_that_is_never_billed", "", "A rule names the exam as never billed, and it has no bill. No finding, and no finding \"never billed\".")


VARIANTS = {
    "bill_for_an_exam_named_by_number": bill_for_an_exam_named_by_number,
    "bill_for_an_exam_of_a_code_that_is_never_billed": bill_for_an_exam_of_a_code_that_is_never_billed,
    "no_bill_for_an_exam_that_is_never_billed": no_bill_for_an_exam_that_is_never_billed,
}
