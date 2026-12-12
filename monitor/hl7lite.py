"""Just enough HL7 v2 reading for the monitor: fields by position, and times.

The monitor watches delivery, never clinical values (rule 9). Nothing here reads
OBX-5 or any other result content.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

_TS = re.compile(r"^(\d{4})(\d{2})(\d{2})(?:(\d{2})(\d{2})(\d{2})?)?(?:\.\d+)?([+-]\d{4})?$")


@dataclass(frozen=True)
class Stamp:
    utc: datetime
    offset: str      # the source's UTC offset, like -0500
    assumed: bool    # True when the message gave no offset


def parse_ts(value: str, default_offset: str = "+0000") -> Stamp | None:
    """An HL7 time (YYYYMMDD[HHMM[SS]][+/-ZZZZ]) as UTC, keeping the source's offset."""
    m = _TS.match((value or "").split("^")[0].strip())
    if not m:
        return None
    y, mo, d, h, mi, s, off = m.groups()
    assumed = off is None
    off = off or default_offset
    sign = -1 if off[0] == "-" else 1
    tz = timezone(sign * timedelta(hours=int(off[1:3]), minutes=int(off[3:5])))
    try:
        local = datetime(int(y), int(mo), int(d), int(h or 0), int(mi or 0), int(s or 0), tzinfo=tz)
    except ValueError:
        return None
    return Stamp(local.astimezone(timezone.utc), off, assumed)


def fmt_ts(when: datetime) -> str:
    """A UTC time as an HL7 time with its offset."""
    return when.astimezone(timezone.utc).strftime("%Y%m%d%H%M%S") + "+0000"


class Message:
    def __init__(self, raw: str):
        self.raw = raw
        self.segments = [s.split("|") for s in re.split(r"[\r\n]+", raw.strip()) if s]
        if not self.segments or self.segments[0][0] != "MSH":
            raise ValueError("not an HL7 message: no MSH segment")

    def seg(self, name: str) -> list[str] | None:
        return next((s for s in self.segments if s[0] == name), None)

    def field(self, name: str, n: int) -> str:
        """Field n of the first segment called name. MSH counts its field separator as MSH-1."""
        s = self.seg(name)
        if s is None:
            return ""
        i = n - 1 if name == "MSH" else n
        return s[i] if 0 < i < len(s) else ""

    @property
    def control_id(self) -> str:
        return self.field("MSH", 10)

    @property
    def message_type(self) -> str:
        return "^".join(self.field("MSH", 9).split("^")[:2])

    @property
    def kind(self) -> str:
        code = self.message_type.split("^")[0]
        return {"OMI": "order", "ORM": "order", "ORU": "result", "ACK": "ack", "ZST": "stats"}.get(code, "other")

    @property
    def version(self) -> str:
        return self.field("MSH", 12).split("^")[0]

    def all(self, name: str) -> list[list[str]]:
        return [s for s in self.segments if s[0] == name]


def event_field(msg: Message) -> str:
    """Where each kind of message says when its event happened."""
    if msg.kind == "order":
        return msg.field("ORC", 9)      # when the order was placed
    if msg.kind == "result":
        return msg.field("OBR", 22)     # when the report's status last changed
    return msg.field("MSH", 7)          # an ACK is its own event


# Where an order says STAT or routine, by HL7 version. Checked against the standard's own tables:
#   v2.3, v2.3.1, v2.4   ORC-7 (quantity/timing, type TQ), component 6, "priority". OBR-27 has the same type.
#                        ORM^O01 has no TQ1 segment in these versions.
#   v2.5, v2.5.1, v2.6   TQ1-9 (priority, table 0485) where the message has a TQ1 segment. ORM^O01 has
#                        none, and still uses ORC-7.6, which these versions keep for backward compatibility.
#   v2.7 and later       TQ1-9 only. ORC-7 and OBR-27 are withdrawn.
# Table 0485 and the TQ priority component share their codes: S is stat, R is routine.
PRIORITY_CODES = {"S": "STAT", "R": "ROUTINE"}


def _version_key(version: str) -> tuple[int, ...]:
    try:
        return tuple(int(p) for p in version.split("."))
    except ValueError:
        return (0,)


def priority_fields(version: str) -> list[tuple[str, int, int]]:
    """(segment, field, component) to look at, in order, for this HL7 version."""
    tq1 = ("TQ1", 9, 1)
    old = [("ORC", 7, 6), ("OBR", 27, 6)]
    v = _version_key(version)
    if v >= (2, 7):
        return [tq1]
    if v >= (2, 5):
        return [tq1] + old
    return old


def priority(msg: Message) -> tuple[str | None, str, str]:
    """An order's priority: (STAT or ROUTINE or None, the field it came from, the code found).

    None means the order carried no priority, or a code that is neither S nor R.
    The caller decides what a missing priority counts as. This reads the priority
    field only. It never reads a result's content (rule 9).
    """
    for segment, number, component in priority_fields(msg.version):
        for repeat in msg.field(segment, number).split("~"):
            parts = repeat.split("^")
            code = parts[component - 1].strip().upper() if len(parts) >= component else ""
            if code:
                return PRIORITY_CODES.get(code), f"{segment}-{number}" + (f".{component}" if component > 1 else ""), code
    return None, "missing", ""


def ack(original: Message, code: str, *, control_id: str, when: datetime, app: str, facility: str, text: str = "") -> str:
    """An acknowledgment for `original`. code is AA, AE or AR."""
    trigger = original.field("MSH", 9).split("^")[1:2]
    mtype = "ACK^" + trigger[0] if trigger else "ACK"
    msh = ["MSH", "^~\\&", app, facility, original.field("MSH", 3), original.field("MSH", 4), fmt_ts(when), "", mtype, control_id, original.field("MSH", 11) or "P", original.field("MSH", 12) or "2.8"]
    msa = ["MSA", code, original.control_id] + ([text] if text else [])
    return "|".join(msh) + "\r" + "|".join(msa) + "\r"
