"""What one test run sends, and what the next system must see for each message.

Made-up messages only. The plan has three parts:

1. The 40 orders of the website page, as the page's script builds them.
2. More orders, in HL7 2.3, 2.5.1 and 2.8: routine and STAT, left and right, with
   and without a time zone, in January and in July, one that the schedule refuses,
   and some sent while the link to the schedule is cut.
3. Reports back to both homes, in the same three versions, with a corrected report,
   one that a home refuses, and some sent while the link to a home is cut.

What the next system must see (`expect`) comes from the plan's own values. It is
never read back from a message, and it never looks at the engine's settings.
"""
from __future__ import annotations

import random
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from . import website_orders

HOME_ZONE = "America/New_York"     # both made-up homes are in this zone
HOMES = {"2.3": "HOMEB", "2.5.1": "HOMEB", "2.8": "HOMED"}
LINK_OF_HOME = {"HOMEB": "homeb", "HOMED": "homed"}
# Short labels in our own words. The code is the exam; the text is only a label.
EXAMS = {
    "73110": ("Wrist x-ray 3 views", True),
    "73030": ("Shoulder x-ray 2 views", True),
    "73562": ("Knee x-ray 3 views", True),
    "73630": ("Foot x-ray 3 views", True),
    "71046": ("Chest x-ray 2 views", False),
    "72100": ("Lower spine x-ray 2 views", False),
}
SIDE_WORD = {"LT": "Left", "RT": "Right", "": ""}
REASONS = ["Pain after a fall", "Cough for two weeks", "Swelling, cannot bear weight", "Follow-up, made-up reason"]


@dataclass
class Item:
    id: str                 # the message control ID
    kind: str               # "order" or "report"
    group: str              # "website" or "more"
    version: str
    home: str
    message: str
    expect: dict
    refuse: bool = False    # the receiving system refuses this one
    refuse_code: str = "AE" # with this code: AE (error) or AR (reject)
    cut: str = ""           # sent while this link is cut ("" means the link is up)
    website: str = ""       # the website page's kind, for the 40 orders
    behind: str = ""        # the ID of the refused report this one is sent after, to the same home


@dataclass
class Plan:
    seed: int
    steps: list = field(default_factory=list)   # ("send", Item) | ("cut", link) | ("restore", link)

    @property
    def items(self) -> list[Item]:
        return [s[1] for s in self.steps if s[0] == "send"]

    def as_rows(self) -> list[dict]:
        return [{k: v for k, v in asdict(i).items() if k != "message"} for i in self.items]


def utc(local: datetime, offset: str) -> str:
    """The instant of a local time. With no offset, the home's zone by name decides."""
    if offset:
        sign = 1 if offset[0] == "+" else -1
        tz = timezone(sign * timedelta(hours=int(offset[1:3]), minutes=int(offset[3:5])))
    else:
        tz = ZoneInfo(HOME_ZONE)
    return local.replace(tzinfo=tz).astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def right_offset(local: datetime) -> str:
    """The offset the home's zone really has at this local time: -0500 in January, -0400 in July."""
    return local.replace(tzinfo=ZoneInfo(HOME_ZONE)).strftime("%z")


def seg(name: str, fields: dict[int, str]) -> str:
    return name + "|" + "|".join(fields.get(i, "") for i in range(1, max(fields) + 1))


def order_message(ident: str, version: str, prio: str, home: str, patient: str, code: str, side: str, reason: str, stamp: str) -> str:
    label = EXAMS[code][0] + (" " + side if side else "")
    kind = "OMI^O23^OMI_O23" if version == "2.8" else "ORM^O01" if version == "2.3" else "ORM^O01^ORM_O01"
    app = "EHR-OLD" if version == "2.3" else "EHR"
    lines = [f"MSH|^~\\&|{app}|{home}|SCHEDULE|XRAYCO|{stamp}||{kind}|{ident}|P|{version}",
             seg("PID", {1: "1", 3: f"{patient}^^^{home}^MR", 5: "SAMPLE^RESIDENT", 7: "19380704", 8: "M"})]
    orc = {1: "NW", 2: f"{ident}^{home}", 9: stamp}
    if version != "2.8":
        orc[7] = "1^^^^^" + prio
    lines.append(seg("ORC", orc))
    if version == "2.8":
        lines.append(seg("TQ1", {1: "1", 9: {"S": "S^STAT^HL70485", "R": "R^Routine^HL70485"}[prio]}))
    lines.append(seg("OBR", {1: "1", 2: f"{ident}^{home}", 4: f"{code}^{label}^C4", 31: "^" + reason}))
    return "\r".join(lines)


def report_message(ident: str, version: str, home: str, patient: str, code: str, side: str, status: str, exam_stamp: str, report_stamp: str, text: str, order_id: str) -> str:
    label = EXAMS[code][0] + (" " + side if side else "")
    kind = "ORU^R01" if version == "2.3" else "ORU^R01^ORU_R01"
    return "\r".join([
        f"MSH|^~\\&|REPORTS|XRAYCO|EHR|{home}|{report_stamp}||{kind}|{ident}|P|{version}",
        seg("PID", {1: "1", 3: f"{patient}^^^{home}^MR", 5: "SAMPLE^RESIDENT", 7: "19380704", 8: "M"}),
        seg("OBR", {1: "1", 2: f"{order_id}^{home}", 3: f"F{order_id}^XRAYCO", 4: f"{code}^{label}^C4", 7: exam_stamp, 22: report_stamp, 25: status}),
        seg("OBX", {1: "1", 2: "TX", 3: "REPORT^Report text", 5: text, 11: status}),
    ])


def website_items() -> list[Item]:
    out = []
    for o in website_orders.build():
        local = website_orders.BASE + timedelta(minutes=o["n"])
        expect = {"order": f"T{o['n']:03d}", "patient": f"R{o['n']:03d}", "home": o["home"], "name": "SAMPLE^RESIDENT", "born": "19410312", "sex": "F",
                  "exam": "73110", "side": "Left", "reason": "Fall, wrist pain",
                  "priority": "STAT" if o["prio"] == "S" else "Routine", "time": utc(local, o["offset"])}
        out.append(Item(id=f"T{o['n']:03d}", kind="order", group="website", version=o["version"], home=o["home"], message=o["msg"], expect=expect,
                        refuse=o["kind"] == "refused", cut="schedule" if o["kind"] == "link_cut" else "", website=o["kind"]))
    return out


def _stamp(local: datetime, zoned: bool) -> tuple[str, str]:
    """The time as the message writes it, and the instant it means."""
    digits = local.strftime("%Y%m%d%H%M%S")
    if zoned:
        off = right_offset(local)
        return digits + off, utc(local, off)
    return digits, utc(local, "")


def more_orders(rng: random.Random) -> list[Item]:
    """24 orders that cross version, priority, time zone and month, then one refused order and four behind a cut link."""
    combos = [(v, p, z, m) for v in ("2.3", "2.5.1", "2.8") for p in ("S", "R") for z in (True, False) for m in (1, 7)]
    rng.shuffle(combos)
    sides = ["LT", "RT", "LT", "RT", ""]
    sided = [c for c, (_, s) in EXAMS.items() if s]
    unsided = [c for c, (_, s) in EXAMS.items() if not s]
    items: list[Item] = []

    def make(n: int, version: str, prio: str, zoned: bool, month: int, **flags) -> Item:
        side = sides[n % len(sides)]
        code = rng.choice(sided) if side else rng.choice(unsided)
        local = datetime(2026, month, 16, 8, 30) + timedelta(minutes=rng.randrange(0, 480), seconds=rng.randrange(0, 60))
        stamp, instant = _stamp(local, zoned)
        home = HOMES[version]
        ident, patient, reason = f"A{n:03d}", f"Q{rng.randrange(100, 999)}", rng.choice(REASONS)
        expect = {"order": ident, "patient": patient, "home": home, "name": "SAMPLE^RESIDENT", "born": "19380704", "sex": "M", "exam": code, "side": SIDE_WORD[side],
                  "reason": reason, "priority": "STAT" if prio == "S" else "Routine", "time": instant}
        return Item(id=ident, kind="order", group="more", version=version, home=home, expect=expect,
                    message=order_message(ident, version, prio, home, patient, code, side, reason, stamp), **flags)

    for n, (v, p, z, m) in enumerate(combos, start=1):
        items.append(make(n, v, p, z, m))
    items.append(make(25, rng.choice(["2.3", "2.5.1", "2.8"]), "R", True, 7, refuse=True, refuse_code="AR"))
    for n in range(26, 30):
        items.append(make(n, rng.choice(["2.5.1", "2.8"]), rng.choice(["S", "R"]), True, 1, cut="schedule"))
    return items


def reports(rng: random.Random) -> list[list[Item]]:
    """Four blocks: twelve final reports; a refused report with three behind it; a corrected report; three behind a cut link."""
    n = [0]
    codes = list(EXAMS)

    def make(version: str, home: str, status: str, zoned: bool, month: int, *, same_as: Item | None = None, **flags) -> Item:
        n[0] += 1
        ident = f"P{n[0]:03d}"
        if same_as:
            patient, code, side_word = same_as.expect["patient"], same_as.expect["exam"], same_as.expect["side"]
            side = {v: k for k, v in SIDE_WORD.items()}[side_word]
            order_id = same_as.expect["order"]
        else:
            code = rng.choice(codes)
            side = rng.choice(["LT", "RT"]) if EXAMS[code][1] else ""
            patient, order_id = f"Q{rng.randrange(100, 999)}", f"B{n[0]:03d}"
        exam_local = datetime(2026, month, 14, 9, 0) + timedelta(minutes=rng.randrange(0, 400))
        report_local = exam_local + timedelta(hours=rng.randrange(2, 20), seconds=rng.randrange(0, 60)) + (timedelta(days=1) if same_as else timedelta())
        exam_stamp, examined = _stamp(exam_local, zoned)
        report_stamp, instant = _stamp(report_local, zoned)
        text = f"Made-up report text {ident}. No patient. No finding."
        expect = {"patient": patient, "home": home, "name": "SAMPLE^RESIDENT", "born": "19380704", "sex": "M", "exam": code, "side": SIDE_WORD[side],
                  "status": status, "examined": examined, "time": instant, "text": text, "order": order_id}
        return Item(id=ident, kind="report", group="more", version=version, home=home, expect=expect,
                    message=report_message(ident, version, home, patient, code, side, status, exam_stamp, report_stamp, text, order_id), **flags)

    combos = [(v, z, m) for v in ("2.3", "2.5.1", "2.8") for z in (True, False) for m in (1, 7)]
    rng.shuffle(combos)
    finals = [make(v, ("HOMEB", "HOMED")[i % 2], "F", z, m) for i, (v, z, m) in enumerate(combos)]
    refusing = rng.choice(["HOMEB", "HOMED"])
    other = "HOMED" if refusing == "HOMEB" else "HOMEB"
    refused = make("2.5.1", refusing, "F", True, 7, refuse=True)
    behind = [make(rng.choice(["2.3", "2.5.1", "2.8"]), refusing, "F", True, 7, behind=refused.id) for _ in range(3)]
    first_for_other = next(f for f in finals if f.home == other)
    corrected = make(first_for_other.version, other, "C", True, 7, same_as=first_for_other)
    cut = [make(rng.choice(["2.3", "2.5.1", "2.8"]), other, "F", True, 1, cut=LINK_OF_HOME[other]) for _ in range(3)]
    return [finals, [refused, *behind], [corrected], cut]


def build(seed: int) -> Plan:
    rng = random.Random(seed)
    plan = Plan(seed=seed)

    def send(items):
        link = ""
        for it in items:
            if it.cut != link:
                if link:
                    plan.steps.append(("restore", link))
                if it.cut:
                    plan.steps.append(("cut", it.cut))
                link = it.cut
            plan.steps.append(("send", it))
        if link:
            plan.steps.append(("restore", link))

    send(website_items())
    send(more_orders(rng))
    for block in reports(rng):
        send(block)
    ids = [i.id for i in plan.items]
    assert len(ids) == len(set(ids))
    return plan
