"""The added plan: more messages, sent after the first plan on the same engine. Made-up messages only.

Added on 25 December 2026, after the sealed cases were scored. Two of the eight sealed cases were missed,
because the first plan (plan.py) never sent what would have shown them:

- It sent times in January and July only. A rule that is wrong near a clock change, and right in
  January and July, passed. This plan sends times on both sides of both clock changes of 2026.
- It had one home refuse a report, picked by the seed. A fault at the other home passed. This plan
  has every home refuse a report, with reports behind it.

The first plan is not changed, and neither are the frozen tests. The score of the sealed cases stays as
it was written. The tests for this plan are in lab/settings_check/tests_added and are listed as added
afterwards. They were written by someone who had seen the two misses, so they prove less than a sealed
case does: they close two known gaps.

No time here falls in the hour that happens twice (1:00 to 2:00 on 1 November) or in the hour that
never happens (2:00 to 3:00 on 8 March). Such a time with no zone has no one right answer.
"""
from __future__ import annotations

import random
from datetime import datetime, timedelta

from . import plan as p

# Local times in America/New_York. The clocks go forward on 8 March 2026 at 2:00 and back on 1 November 2026 at 2:00.
AROUND = [
    (datetime(2026, 3, 7, 23, 30), "the evening before the clocks go forward"),
    (datetime(2026, 3, 8, 3, 30), "the night the clocks go forward, after the change"),
    (datetime(2026, 3, 20, 10, 5), "twelve days after the clocks go forward"),
    (datetime(2026, 10, 31, 22, 10), "the evening before the clocks go back"),
    (datetime(2026, 11, 1, 0, 30), "the night the clocks go back, before the change"),
    (datetime(2026, 11, 1, 3, 30), "the night the clocks go back, after the change"),
    (datetime(2026, 11, 10, 9, 45), "nine days after the clocks go back"),
]
HOMES = ("HOMEB", "HOMED")


def build(seed: int) -> p.Plan:
    rng = random.Random(seed * 7919 + 2026)
    plan = p.Plan(seed=seed)
    sided = [c for c, (_, s) in p.EXAMS.items() if s]
    n = 0

    def order(local: datetime, version: str, zoned: bool) -> p.Item:
        nonlocal n
        n += 1
        ident, patient, code, side, reason = f"C{n:03d}", f"Q{rng.randrange(100, 999)}", rng.choice(sided), rng.choice(["LT", "RT"]), rng.choice(p.REASONS)
        prio = rng.choice(["S", "R"])
        stamp, instant = p._stamp(local + timedelta(seconds=rng.randrange(0, 60)), zoned)
        home = p.HOMES[version]
        expect = {"order": ident, "patient": patient, "home": home, "name": "SAMPLE^RESIDENT", "born": "19380704", "sex": "M", "exam": code, "side": p.SIDE_WORD[side],
                  "reason": reason, "priority": "STAT" if prio == "S" else "Routine", "time": instant}
        return p.Item(id=ident, kind="order", group="added", version=version, home=home, expect=expect,
                      message=p.order_message(ident, version, prio, home, patient, code, side, reason, stamp))

    versions = ["2.3", "2.5.1", "2.8"]
    start = rng.randrange(3)
    for i, (local, _) in enumerate(AROUND):                       # seven orders with no zone, one for each time
        plan.steps.append(("send", order(local, versions[(start + i) % 3], zoned=False)))
    for i, (local, _) in enumerate(AROUND[1:6:2]):                # three with a zone: the control, right under any zone rule
        plan.steps.append(("send", order(local, versions[(start + i) % 3], zoned=True)))

    m = 0

    def report(local: datetime, version: str, home: str, zoned: bool, **flags) -> p.Item:
        nonlocal m
        m += 1
        ident, order_id = f"D{m:03d}", f"E{m:03d}"
        code = rng.choice(list(p.EXAMS))
        side = rng.choice(["LT", "RT"]) if p.EXAMS[code][1] else ""
        patient = f"Q{rng.randrange(100, 999)}"
        exam_stamp, examined = p._stamp(local, zoned)
        report_stamp, instant = p._stamp(local + timedelta(hours=3, seconds=rng.randrange(0, 60)), zoned)
        text = f"Made-up report text {ident}. No patient. No finding."
        expect = {"patient": patient, "home": home, "name": "SAMPLE^RESIDENT", "born": "19380704", "sex": "M", "exam": code, "side": p.SIDE_WORD[side],
                  "status": "F", "examined": examined, "time": instant, "text": text, "order": order_id}
        return p.Item(id=ident, kind="report", group="added", version=version, home=home, expect=expect,
                      message=p.report_message(ident, version, home, patient, code, side, "F", exam_stamp, report_stamp, text, order_id), **flags)

    for i, (local, _) in enumerate([AROUND[1], AROUND[2], AROUND[4], AROUND[6]]):     # four reports with no zone, two for each home
        plan.steps.append(("send", report(local, versions[(start + i) % 3], HOMES[i % 2], zoned=False)))
    for home in HOMES:                                                               # every home refuses one report, with two behind it
        refused = report(datetime(2026, 7, 14, 9, 0) + timedelta(minutes=rng.randrange(0, 300)), "2.5.1", home, True, refuse=True)
        plan.steps.append(("send", refused))
        for _ in range(2):
            plan.steps.append(("send", report(datetime(2026, 7, 14, 15, 0) + timedelta(minutes=rng.randrange(0, 200)), rng.choice(versions), home, True, behind=refused.id)))
    ids = [i.id for i in plan.items]
    assert len(ids) == len(set(ids)) == 20
    return plan
