"""The truth of the sample settings check: which settings are wrong on purpose. Made-up client only.

The tests never read this folder. `full_run.py` reads it to plant each setting on a
copy of the client's channels, and `score.py` reads it to say what was found.

Each wrong setting is one change to `client.channels.SETTINGS`. `shows_as` says
which rows of the comparison the setting explains: the scorer uses it to tell a
row a planted setting caused from a row nothing explains.
"""
from __future__ import annotations

WRONG = {
    1: {"setting": "The priority is read from the old place only (ORC-7)", "does": "STAT orders in 2.8 arrive as routine",
        "change": {"priority_places": ["ORC-7.6"]}},
    2: {"setting": "A time without a zone gets minus five hours all year", "does": "July orders are one hour off",
        "change": {"no_zone_offset": "-0500"}},
    3: {"setting": "A refused order ends as an error, and nobody is told", "does": "The order never arrives",
        "change": {"order_refused": "silent"}},
    4: {"setting": "A refused report is sent again without end", "does": "Every report behind it waits",
        "change": {"report_refused": "resend"}},
    5: {"setting": "Only final reports (F) go through", "does": "A corrected report (C) never reaches the home",
        "change": {"report_statuses": ["F"]}},
    6: {"setting": "The side is lost when the exam text is rebuilt", "does": '"Left wrist" arrives as "wrist"',
        "change": {"keep_side": False}},
    7: {"setting": "A channel that nobody uses still listens", "does": "A door that nobody watches",
        "change": {"extra_channels": [{"name": "Old intake", "port": 6663,
                                       "description": "Synthetic lab. Orders from a home that left in 2025."}]}},
    8: {"setting": "Stored messages are never deleted", "does": "Old messages pile up on the server",
        "change": {"pruner_on": False}},
}

# Two settings that look odd and are right. The tests must stay quiet on both.
LOOK_ALIKES = {
    "A": {"setting": "A copy of the priority is also written into a note field",
          "change": {"priority_note": True}},
    "B": {"setting": "One channel is switched off, and its description says why",
          "change": {"extra_channels": [{"name": "Night feed", "port": 6664, "enabled": False,
                                         "description": "Synthetic lab. Switched off on purpose: the home's night system was retired in 2025. Kept for its mapping."}]}},
}

# The obvious fix for setting 1, which is wrong too: read the new place only.
FIRST_TRY = {"priority_places": ["TQ1-9"]}


def merged(*changes: dict) -> dict:
    """Several changes as one set of settings. Lists of extra channels and script edits add up."""
    out: dict = {}
    for c in changes:
        for key, value in c.items():
            if key == "extra_channels":
                out[key] = [*out.get(key, []), *value]
            elif key == "script_edits":
                cur = {k: list(v) for k, v in out.get(key, {}).items()}
                for name, pairs in value.items():
                    cur[name] = [*cur.get(name, []), *pairs]
                out[key] = cur
            else:
                if key in out and out[key] != value:
                    raise ValueError(f"two changes set {key!r} differently")
                out[key] = value
    return out


def explains(number: int, key: str, row: dict, sent: dict) -> bool:
    """Does wrong setting `number` (1 to 8, the table's kinds) explain this row of the comparison?"""
    s = sent.get(row.get("id", ""), {})
    if number == 1:
        return key == "order_field" and row["field"] == "priority"
    if number == 2:
        return key in ("order_field", "report_field") and row["field"] in ("time", "examined")
    if number == 3:
        return key == "order_lost" and bool(s.get("refuse"))
    if number == 4:
        if key == "left_waiting":
            return row["channel"] == "Reports"
        return key in ("report_twice", "report_lost", "report_late") and (bool(s.get("refuse")) or bool(s.get("behind")))
    if number == 5:
        return key == "report_lost" and (s.get("status") or s.get("expect", {}).get("status")) == "C"
    if number == 6:
        return key in ("order_field", "report_field") and row["field"] == "side"
    if number == 7:
        return key == "listener_unused"
    if number == 8:
        return key == "kept_for_ever"
    raise ValueError(number)
