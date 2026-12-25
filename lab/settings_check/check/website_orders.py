"""The 40 orders of the website page "Follow one x-ray order". Made-up messages only.

This is a copy of the part of the page's own script that builds the orders
(`follow-an-order-numbers-2026-12-25.py`, kept outside this repo). The copy changes
nothing in the messages. `tests/test_settings_check_offline.py` compares the two
when the page's script is on this PC.

Two HL7 versions carry the priority in different places:
  old (2.5.1, ORM^O01): ORC-7, component 6     new (2.8, OMI^O23): TQ1-9
"""
from __future__ import annotations

from datetime import datetime, timedelta

BASE = datetime(2026, 10, 20, 8, 0)
OFFSET = "-0400"
# The page's counts, in the page's order: routine, STAT in 2.5.1, STAT in 2.8, refused, no time zone, link cut.
COUNTS = {"routine": 18, "stat_old": 6, "stat_new": 6, "refused": 1, "no_zone": 1, "link_cut": 8}


def seg(name, fields):
    n = max(fields)
    return name + "|" + "|".join(fields.get(i, "") for i in range(1, n + 1))


def order(i, version, prio, home, when, offset=OFFSET):
    t = when.strftime("%Y%m%d%H%M%S") + offset
    ident = f"T{i:03d}"
    msh_type = "OMI^O23^OMI_O23" if version == "2.8" else "ORM^O01^ORM_O01"
    msh = "MSH|^~\\&|EHR|%s|SCHEDULE|XRAYCO|%s||%s|%s|P|%s" % (home, t, msh_type, ident, version)
    pid = seg("PID", {1: "1", 3: f"R{i:03d}^^^{home}^MR", 5: "SAMPLE^RESIDENT", 7: "19410312", 8: "F"})
    orc = {1: "NW", 2: f"{ident}^{home}", 9: t}
    if version != "2.8":
        orc[7] = "1^^^^^" + prio
    lines = [msh, pid, seg("ORC", orc)]
    if version == "2.8":
        lines.append(seg("TQ1", {1: "1", 9: {"S": "S^STAT^HL70485", "R": "R^Routine^HL70485"}[prio]}))
    lines.append(seg("OBR", {1: "1", 2: f"{ident}^{home}", 4: "73110^Wrist x-ray 3 views LT^C4", 31: "^Fall, wrist pain"}))
    return "\r".join(lines)


def build() -> list[dict]:
    """The 40 orders, in the order the page sends them. Each has its number `n`, counted from 1."""
    orders: list[dict] = []

    def add(kind, count, version, prio, **k):
        for _ in range(count):
            n = len(orders) + 1
            home = "HOMED" if version == "2.8" else "HOMEB"
            orders.append(dict(n=n, kind=kind, version=version, prio=prio, home=home, offset=k.get("offset", OFFSET),
                               msg=order(n, version, prio, home, BASE + timedelta(minutes=n), **k)))

    add("routine", 9, "2.8", "R")
    add("routine", 9, "2.5.1", "R")
    add("stat_old", 6, "2.5.1", "S")
    add("stat_new", 6, "2.8", "S")
    add("refused", 1, "2.5.1", "R")
    add("no_zone", 1, "2.5.1", "R", offset="")
    add("link_cut", 8, "2.8", "R")
    assert len(orders) == 40
    return orders
