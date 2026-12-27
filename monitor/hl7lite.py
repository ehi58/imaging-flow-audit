"""Just enough HL7 v2 reading for the monitor: fields by position, and times.

The monitor watches delivery, never clinical values (rule 9). Nothing here reads
OBX-5 or any other result content.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

_TS = re.compile(r"^(\d{4})(\d{2})(\d{2})(?:(\d{2})(\d{2})(\d{2})?)?(?:\.\d+)?([+-]\d{4})?$")
_OFFSET = re.compile(r"^[+-]\d{4}$")


@dataclass(frozen=True)
class Stamp:
    utc: datetime
    offset: str      # the UTC offset the time was read with, like -0500
    assumed: bool    # True when the message gave no offset
    zone: str = ""   # the time zone name that supplied the offset, when it was assumed from one
    doubt: str = ""  # "twice" or "never": a local time with no offset that falls in a clock change


def _fixed(offset: str) -> timezone:
    sign = -1 if offset[0] == "-" else 1
    return timezone(sign * timedelta(hours=int(offset[1:3]), minutes=int(offset[3:5])))


def _fmt_offset(delta: timedelta) -> str:
    minutes = round(delta.total_seconds() / 60)
    return f"{'-' if minutes < 0 else '+'}{abs(minutes) // 60:02d}{abs(minutes) % 60:02d}"


def parse_ts(value: str, default: str = "UTC") -> Stamp | None:
    """An HL7 time (YYYYMMDD[HHMM[SS]][+/-ZZZZ]) as UTC, keeping the offset it was read with.

    `default` is used only when the time carries no offset. Give it a time zone name, such as
    America/New_York: the offset then follows that zone's rules on the time's own date, so a July
    time and a January time get different offsets. A fixed offset like -0500 is taken too, for one
    case only: a message that states its offset in one field and leaves it off another.

    A local time in a clock change is kept, with `doubt` set. In the autumn hour that happens
    twice, the earlier time is used. In the spring hour that never happens, the time is read as
    if the clocks had not moved yet.
    """
    m = _TS.match((value or "").split("^")[0].strip())
    if not m:
        return None
    y, mo, d, h, mi, s, off = m.groups()
    try:
        naive = datetime(int(y), int(mo), int(d), int(h or 0), int(mi or 0), int(s or 0))
    except ValueError:
        return None
    if off is not None:
        return Stamp(naive.replace(tzinfo=_fixed(off)).astimezone(timezone.utc), off, False)
    if _OFFSET.match(default):
        return Stamp(naive.replace(tzinfo=_fixed(default)).astimezone(timezone.utc), default, True)
    zone = ZoneInfo(default)
    local = naive.replace(tzinfo=zone)   # fold 0: the earlier of two, and the pre-change offset in a gap
    doubt = ""
    if local.replace(fold=1).utcoffset() != local.utcoffset():
        back = local.astimezone(timezone.utc).astimezone(zone).replace(tzinfo=None)
        doubt = "twice" if back == naive else "never"
    return Stamp(local.astimezone(timezone.utc), _fmt_offset(local.utcoffset()), True, default, doubt)


def fmt_ts(when: datetime) -> str:
    """A UTC time as an HL7 time with its offset."""
    return when.astimezone(timezone.utc).strftime("%Y%m%d%H%M%S") + "+0000"


STANDARD = "^~\\&"       # the usual MSH-2: the signs between components and repeats, the escape sign and the sign between subcomponents


class Message:
    """One message, read with the separators that its own first line names.

    MSH-1 is the sign between fields: the fourth letter of the message. MSH-2 holds the other four.
    Most systems send | and ^~\\&, but the standard lets a sender name others (HL7 v2, chapter 2, the MSH segment).
    Inside, the fields are held with the usual signs, so every caller reads them one way. `raw` stays as it came.
    """

    def __init__(self, raw: str):
        self.raw = raw
        lines = [s for s in re.split(r"[\r\n]+", raw.strip()) if s]
        first = lines[0] if lines else ""
        if not first.startswith("MSH"):
            raise ValueError("not an HL7 message: no MSH segment")
        sep = first[3:4] or "|"
        if sep.isalnum() or sep.isspace():
            raise ValueError("not an HL7 message: no field separator after MSH")
        named = first[4:].split(sep)[0][:4]
        self.other_separators = sep != "|" or (bool(named) and named != STANDARD[:len(named)])
        self.segments = [s.split(sep) for s in lines]
        if self.other_separators and named != STANDARD[:len(named)]:
            table = str.maketrans(named, STANDARD[:len(named)])
            self.segments = [[f.translate(table) for f in s] for s in self.segments]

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


CANCELLED = {"CA", "OC"}   # ORC-1, HL7 table 0119: CA is a request to cancel an order, OC says the order was cancelled


def order_groups(msg: Message) -> list[list[list[str]]]:
    """The segments of each order in the message: a group starts at each ORC."""
    groups: list[list[list[str]]] = []
    for s in msg.segments:
        if s[0] == "ORC":
            groups.append([s])
        elif groups:
            groups[-1].append(s)
    return groups


def group_priority(segments: list[list[str]], version: str) -> tuple[str | None, str, str]:
    """The priority of one order of a message with several: read from that order's own segments."""
    def field(name: str, n: int) -> str:
        s = next((x for x in segments if x[0] == name), None)
        return s[n] if s is not None and 0 < n < len(s) else ""

    for segment, number, component in priority_fields(version):
        for repeat in field(segment, number).split("~"):
            parts = repeat.split("^")
            code = parts[component - 1].strip().upper() if len(parts) >= component else ""
            if code:
                return PRIORITY_CODES.get(code), f"{segment}-{number}" + (f".{component}" if component > 1 else ""), code
    return None, "missing", ""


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
