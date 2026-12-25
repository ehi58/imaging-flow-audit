"""Compare what went into the engine with what came out, message by message.

For every message: did it arrive, once, in order, in time, and does every field
say the same? When a field changed, the row names the message, the field, what was
sent and what arrived.

The input is one observation: what a run sent (with what the next system must see,
from the plan), what the receivers wrote down, and what the engine's settings say.
Nothing here knows which settings are right or wrong.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

LIMIT_S = 10.0     # "in time": at the next system within this many seconds
LINK_OF_HOME = {"HOMEB": "homeb", "HOMED": "homed"}
ORDER_FIELDS = ("order", "patient", "home", "name", "born", "sex", "exam", "side", "reason", "priority", "time")
REPORT_FIELDS = ("order", "patient", "home", "name", "born", "sex", "exam", "side", "status", "examined", "time", "text")
WEBSITE_COUNTS = {"routine": 18, "stat_old": 6, "stat_new": 6, "refused": 1, "no_zone": 1, "link_cut": 8}


def field(message: str, segment: str, n: int, component: int = 0) -> str:
    """Field n of the first such segment. With a component, that piece of it. Empty when it is not there."""
    for line in message.replace("\n", "\r").split("\r"):
        parts = line.split("|")
        if parts[0] == segment:
            i = n - 1 if segment == "MSH" else n
            value = parts[i] if len(parts) > i else ""
            if not component:
                return value
            pieces = value.split("^")
            return pieces[component - 1] if len(pieces) >= component else ""
    return ""


def instant(stamp: str) -> str:
    """The instant an HL7 time means, as UTC. A time with no offset means no instant: it comes back marked."""
    digits, sign, off = stamp, "", ""
    for s in "+-":
        if s in stamp:
            digits, off = stamp.split(s, 1)
            sign = s
    if not sign or len(digits) != 14 or len(off) != 4 or not (digits + off).isdigit():
        return f"no instant ({stamp!r})"
    tz = timezone((1 if sign == "+" else -1) * timedelta(hours=int(off[:2]), minutes=int(off[2:])))
    return datetime.strptime(digits, "%Y%m%d%H%M%S").replace(tzinfo=tz).astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def side_of(label: str) -> str:
    first = label.split(" ")[0] if label else ""
    return first if first in ("Left", "Right") else ""


def schedule_priority(code: str) -> str:
    """How the schedule reads the priority: S is STAT. Anything else, or nothing, is routine (HL7 table 0485)."""
    return "STAT" if code == "S" else "Routine"


def arrived_order(raw: str) -> dict:
    """What the schedule sees in an order, read from the fixed places of its layout."""
    return {"order": field(raw, "ORC", 2, 1), "patient": field(raw, "PID", 3, 1), "home": field(raw, "PID", 3, 4), "name": field(raw, "PID", 5), "born": field(raw, "PID", 7), "sex": field(raw, "PID", 8),
            "exam": field(raw, "OBR", 4, 1), "side": side_of(field(raw, "OBR", 4, 2)), "reason": field(raw, "OBR", 31, 2),
            "priority": schedule_priority(field(raw, "ORC", 7, 6)), "time": instant(field(raw, "ORC", 9))}


def arrived_report(raw: str) -> dict:
    """What a home sees in a report, read from the fixed places of its layout."""
    return {"order": field(raw, "OBR", 2, 1), "patient": field(raw, "PID", 3, 1), "home": field(raw, "PID", 3, 4), "name": field(raw, "PID", 5), "born": field(raw, "PID", 7), "sex": field(raw, "PID", 8),
            "exam": field(raw, "OBR", 4, 1), "side": side_of(field(raw, "OBR", 4, 2)), "status": field(raw, "OBR", 25), "examined": instant(field(raw, "OBR", 7)),
            "time": instant(field(raw, "OBR", 22)), "text": field(raw, "OBX", 5)}


def epoch(iso: str) -> float:
    return datetime.strptime(iso, "%Y-%m-%dT%H:%M:%S.%fZ").replace(tzinfo=timezone.utc).timestamp()


def compare(obs: dict) -> dict:
    """Every problem of one run, in lists. An empty list means that check found nothing."""
    limit = float(obs.get("limit_s", LIMIT_S))
    offset = float(obs.get("clock_offset_s", 0.0))          # the receivers' clock minus the sender's
    sent = {s["id"]: s for s in obs["sent"]}
    restored = {(c["link"], c["n"]): c["restored_at"] for c in obs.get("cuts", [])}
    offers: dict[str, list[dict]] = {}
    notices: dict[str, list[dict]] = {}
    out = {f"{k}_{p}": [] for k in ("order", "report") for p in ("lost", "twice", "out_of_order", "late", "field")}
    out.update({"unexpected": [], "left_waiting": [], "listener_unused": [], "kept_for_ever": []})

    for row in obs["received"]:
        if row["link"] == "support":
            about = field(row["raw"], "ZNT", 2)
            notices.setdefault(about, []).append(row)
            if about not in sent or not sent[about]["refuse"]:
                out["unexpected"].append({"id": row["id"], "link": "support", "why": "a notice about a message that was not refused"})
        else:
            offers.setdefault(row["id"], []).append(row)
            if row["id"] not in sent:
                out["unexpected"].append({"id": row["id"], "link": row["link"], "why": "the run did not send this message"})

    delivered: dict[str, list[tuple[int, int]]] = {}        # link -> (arrival number, send number)
    arrived_priority: dict[str, str] = {}
    for s in obs["sent"]:
        kind, fields = s["kind"], (ORDER_FIELDS if s["kind"] == "order" else REPORT_FIELDS)
        link = "schedule" if kind == "order" else LINK_OF_HOME[s["home"]]
        mine = [r for r in offers.get(s["id"], []) if r["link"] == link]
        for r in offers.get(s["id"], []):
            if r["link"] != link:
                out[f"{kind}_field"].append({"id": s["id"], "field": "place", "sent": link, "arrived": r["link"]})
        if len(mine) > 1:
            out[f"{kind}_twice"].append({"id": s["id"], "times": len(mine)})
        reference = restored.get((s["cut"], s["cut_n"]), s["sent_at"]) if s["cut"] else s["sent_at"]
        if s["refuse"]:
            told = notices.get(s["id"], [])
            if not mine:
                out[f"{kind}_lost"].append({"id": s["id"], "why": "it never reached the next system"})
            elif mine[0]["reply"] == "AA":
                out["unexpected"].append({"id": s["id"], "link": link, "why": "the run asked the receiver to refuse this message, and it did not"})
            elif not told:
                out[f"{kind}_lost"].append({"id": s["id"], "why": "the next system refused it, and nobody was told"})
            elif epoch(told[0]["at"]) - offset - reference > limit:
                out[f"{kind}_late"].append({"id": s["id"], "seconds": round(epoch(told[0]["at"]) - offset - reference, 1), "why": "the notice came late"})
            continue
        taken = [r for r in mine if r["reply"] == "AA"]
        if not taken:
            out[f"{kind}_lost"].append({"id": s["id"], "why": "it did not arrive"})
            continue
        first = taken[0]
        delivered.setdefault(link, []).append((first["seq"], s["n"]))
        seconds = epoch(first["at"]) - offset - reference
        if seconds > limit:
            out[f"{kind}_late"].append({"id": s["id"], "seconds": round(seconds, 1)})
        got = arrived_order(first["raw"]) if kind == "order" else arrived_report(first["raw"])
        if kind == "order":
            arrived_priority[s["id"]] = got["priority"]
        for f in fields:
            if got[f] != s["expect"][f]:
                out[f"{kind}_field"].append({"id": s["id"], "field": f, "sent": s["expect"][f], "arrived": got[f]})

    for link, pairs in delivered.items():
        kind = "order" if link == "schedule" else "report"
        order_sent = [n for _, n in sorted(pairs)]
        ids_by_n = {s["n"]: s["id"] for s in obs["sent"]}
        for before, after in zip(order_sent, order_sent[1:]):
            if after < before:
                out[f"{kind}_out_of_order"].append({"id": ids_by_n[after], "link": link, "arrived_after": ids_by_n[before]})

    settings = obs["settings"]
    for ch in settings["channels"]:
        for name, n in ch.get("queued", {}).items():
            if n:
                out["left_waiting"].append({"channel": ch["name"], "destination": name, "waiting": n})
        if ch["enabled"] and ch["state"] == "STARTED" and ch["listens"] and ch["received"] == 0:
            out["listener_unused"].append({"channel": ch["name"], "port": ch["port"]})
        if ch["enabled"] and ch["stores_messages"] and (not settings["pruner_on"] or ch["keep_days"] is None):
            out["kept_for_ever"].append({"channel": ch["name"], "why": "the data pruner is off" if not settings["pruner_on"] else "the channel has no keep period"})

    web = [s for s in obs["sent"] if s.get("website")]
    counts: dict[str, int] = {}
    for s in web:
        key = "routine" if s["website"] == "routine" else s["website"]
        counts[key] = counts.get(key, 0) + 1
    out["website"] = {
        "orders_in": counts,
        "stat_new": {"in": counts.get("stat_new", 0), "as_STAT": sum(1 for s in web if s["website"] == "stat_new" and arrived_priority.get(s["id"]) == "STAT")},
        "stat_old": {"in": counts.get("stat_old", 0), "as_STAT": sum(1 for s in web if s["website"] == "stat_old" and arrived_priority.get(s["id"]) == "STAT")},
    }
    out["counts"] = {"orders_sent": sum(1 for s in obs["sent"] if s["kind"] == "order"), "reports_sent": sum(1 for s in obs["sent"] if s["kind"] == "report"),
                     "orders_at_schedule": len(delivered.get("schedule", [])), "reports_at_homes": len(delivered.get("homeb", [])) + len(delivered.get("homed", []))}
    return out
