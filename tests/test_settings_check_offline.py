"""The sample settings check: what can be checked with no engine. These run in CI. Made-up messages only.

The real tests run against the real engine in Docker (lab/settings_check/tests). They
judge an observation of a run. Here the comparison itself is tested: a perfect
observation gives no problem, and each kind of damage gives exactly its own problem.
A check that finds nothing needs a control that shows it can find something.
"""
from __future__ import annotations

import contextlib
import copy
import hashlib
import io
import os
import runpy
import sys
from datetime import datetime, timezone
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from lab.settings_check.check import compare, plan as plans, settings, website_orders  # noqa: E402
from lab.settings_check.client import channels as client  # noqa: E402

PAGE_SCRIPT = Path(os.environ.get("SC_PAGE_SCRIPT", ""))   # the website page's own script, kept outside this repo
LISTS = [f"{k}_{p}" for k in ("order", "report") for p in ("lost", "twice", "out_of_order", "late", "field")] + ["unexpected", "left_waiting", "listener_unused", "kept_for_ever"]


# ---- the 40 orders of the website

def test_the_40_orders_have_the_pages_counts():
    orders = website_orders.build()
    counts: dict[str, int] = {}
    for o in orders:
        counts[o["kind"]] = counts.get(o["kind"], 0) + 1
    assert counts == website_orders.COUNTS == compare.WEBSITE_COUNTS
    assert sum(counts.values()) == 40


def test_the_40_orders_do_not_change():
    """The messages are pinned. If the page's script changes, this copy must be changed on purpose, with the page."""
    text = "\n".join(o["msg"] for o in website_orders.build())
    assert hashlib.sha256(text.encode()).hexdigest() == "0e1280a1e54706f963a4bf3667bc030a9e3e18501225b6a41bc34992bd6354e1"


def test_the_40_orders_are_the_pages_own_orders(tmp_path):
    if not PAGE_SCRIPT.is_file():
        pytest.skip("the page's script is not on this machine")
    here = os.getcwd()
    os.chdir(tmp_path)   # the page's script writes a small file where it runs
    try:
        with contextlib.redirect_stdout(io.StringIO()):
            page = runpy.run_path(str(PAGE_SCRIPT))
    finally:
        os.chdir(here)
    ours = website_orders.build()
    assert [o["msg"] for o in page["orders"]] == [o["msg"] for o in ours]
    assert [o["kind"] for o in page["orders"]] == [o["kind"] for o in ours]


# ---- the plan

@pytest.mark.parametrize("seed", [1, 2])
def test_the_plan_covers_what_the_check_promises(seed):
    items = plans.build(seed).items
    orders = [i for i in items if i.kind == "order"]
    reports = [i for i in items if i.kind == "report"]
    more = [i for i in orders if i.group == "more"]
    assert len(orders) == 69 and len(reports) == 20
    assert {i.version for i in more} == {"2.3", "2.5.1", "2.8"} == {i.version for i in reports}
    assert {i.expect["priority"] for i in more} == {"STAT", "Routine"}
    assert {i.expect["side"] for i in more} == {"Left", "Right", ""}
    zoned = lambda i: ("+" in i.message.split("|")[6] or "-" in i.message.split("|")[6])  # noqa: E731
    for group in (more, reports):
        assert {(zoned(i), i.expect["time"][5:7]) for i in group} >= {(True, "01"), (False, "01"), (True, "07"), (False, "07")}
    assert sum(i.refuse for i in orders) == 2 and sum(i.refuse for i in reports) == 1
    assert sum(1 for i in reports if i.behind) == 3 and sum(1 for i in reports if i.expect["status"] == "C") == 1
    assert sum(bool(i.cut) for i in orders) == 12 and sum(bool(i.cut) for i in reports) == 3


def test_the_plan_is_the_same_for_a_seed_and_differs_between_seeds():
    assert plans.build(1).as_rows() == plans.build(1).as_rows()
    assert plans.build(1).as_rows() != plans.build(2).as_rows()
    assert [i.message for i in plans.build(1).items[:40]] == [i.message for i in plans.build(2).items[:40]]   # the page's 40 never change


def test_a_time_with_no_zone_means_the_homes_zone():
    assert plans.utc(datetime(2026, 7, 16, 8, 30), "") == "2026-07-16T12:30:00Z"     # July: four hours behind UTC
    assert plans.utc(datetime(2026, 1, 16, 8, 30), "") == "2026-01-16T13:30:00Z"     # January: five hours
    assert plans.utc(datetime(2026, 7, 16, 8, 30), "-0500") == "2026-07-16T13:30:00Z"


# ---- a perfect observation, built from the plan alone

def stamp(iso: str) -> str:
    return iso.replace("-", "").replace(":", "").replace("T", "").replace("Z", "") + "+0000"


def perfect_order(i) -> str:
    e = i.expect
    label = (e["side"] + " " if e["side"] else "") + "exam label"
    return "\r".join([f"MSH|^~\\&|ENGINE|XRAYCO|SCHEDULE|XRAYCO|20261225000000+0000||ORM^O01|{i.id}|P|2.5.1",
                      f"PID|1||{e['patient']}^^^{e['home']}^MR||{e['name']}||{e['born']}|{e['sex']}",
                      f"ORC|NW|{e['order']}^{e['home']}|||||^^^^^{'S' if e['priority'] == 'STAT' else 'R'}||{stamp(e['time'])}",
                      f"OBR|1|{e['order']}^{e['home']}||{e['exam']}^{label}^C4" + "|" * 27 + "^" + e["reason"]])


def perfect_report(i) -> str:
    e = i.expect
    label = (e["side"] + " " if e["side"] else "") + "exam label"
    return "\r".join([f"MSH|^~\\&|ENGINE|XRAYCO|EHR|{e['home']}|20261225000000+0000||ORU^R01|{i.id}|P|2.5.1",
                      f"PID|1||{e['patient']}^^^{e['home']}^MR||{e['name']}||{e['born']}|{e['sex']}",
                      f"OBR|1|{e['order']}^{e['home']}|F{e['order']}^XRAYCO|{e['exam']}^{label}^C4|||{stamp(e['examined'])}" + "|" * 15 + stamp(e["time"]) + "|||" + e["status"],
                      f"OBX|1|TX|REPORT^Report text||{e['text']}||||||{e['status']}"])


def at(t: float) -> str:
    return datetime.fromtimestamp(t, timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"


def perfect(seed: int = 1) -> dict:
    """What a run would write down if the engine did everything right."""
    plan = plans.build(seed)
    sent, received, cuts, waiting = [], [], [], []
    t, n, cut_n = 1_800_000_000.0, 0, 0

    def deliver(i, when):
        link = "schedule" if i.kind == "order" else compare.LINK_OF_HOME[i.home]
        raw = perfect_order(i) if i.kind == "order" else perfect_report(i)
        received.append({"seq": len(received) + 1, "link": link, "at": at(when), "id": i.id, "reply": i.refuse_code if i.refuse else "AA", "raw": raw})
        if i.refuse:
            received.append({"seq": len(received) + 1, "link": "support", "at": at(when + 0.05), "id": "N" + i.id, "reply": "AA",
                             "raw": f"MSH|^~\\&|ENGINE|XRAYCO|SUPPORT|XRAYCO|x||ZNT^Z01|N{i.id}|P|2.5.1\rZNT|1|{i.id}|refused|{i.refuse_code}"})

    for step in plan.steps:
        t += 0.2
        if step[0] == "cut":
            cut_n += 1
            cuts.append({"link": step[1], "n": cut_n, "cut_at": t})
        elif step[0] == "restore":
            t += 4
            cuts[-1]["restored_at"] = t
            for i in waiting:
                t += 0.02
                deliver(i, t + 1)
            waiting.clear()
            t += 1.5
        else:
            i = step[1]
            n += 1
            sent.append({"id": i.id, "kind": i.kind, "group": i.group, "version": i.version, "home": i.home, "expect": i.expect, "refuse": i.refuse, "refuse_code": i.refuse_code,
                         "cut": i.cut, "website": i.website, "behind": i.behind, "n": n, "sent_at": t, "ack": "AA", "ack_seconds": 0.05, "cut_n": cut_n if i.cut else 0})
            waiting.append(i) if i.cut else deliver(i, t + 0.1)
    chans = []
    for _cid, (name, xml) in client.build().items():
        ch = settings.read_channel(xml)
        ch.update({"deployed": True, "state": "STARTED", "received": 5, "queued": {d["name"]: 0 for d in ch["destinations"]}})
        chans.append(ch)
    return {"label": "perfect", "seed": seed, "limit_s": compare.LIMIT_S, "clock_offset_s": 0.0, "sent": sent, "cuts": cuts, "received": received,
            "settings": {"version": "4.5.2", "flaws": settings.known_flaws("4.5.2"), "pruner_on": True, "channels": chans}}


def problems(obs: dict) -> dict:
    found = compare.compare(obs)
    return {k: found[k] for k in LISTS if found[k]}


def row(obs, mid, link=None):
    return next(r for r in obs["received"] if r["id"] == mid and (link is None or r["link"] == link))


def first(obs, **want):
    return next(s for s in obs["sent"] if all((s[k] == v if k in s else s["expect"][k] == v) for k, v in want.items()))


@pytest.mark.parametrize("seed", [1, 2])
def test_a_perfect_run_has_no_problem(seed):
    obs = perfect(seed)
    assert problems(obs) == {}
    web = compare.compare(obs)["website"]
    assert web["orders_in"] == compare.WEBSITE_COUNTS and web["stat_new"] == {"in": 6, "as_STAT": 6} and web["stat_old"] == {"in": 6, "as_STAT": 6}


def swap(obs, mid, old, new, link=None):
    r = row(obs, mid, link)
    assert old in r["raw"], (mid, old)
    r["raw"] = r["raw"].replace(old, new, 1)


def damage_lost(obs):
    obs["received"].remove(row(obs, "T005"))
    return {"order_lost": ["T005"]}


def damage_twice(obs):
    r = copy.deepcopy(row(obs, "T007"))
    r["seq"] = 10_000
    obs["received"].append(r)
    return {"order_twice": ["T007"]}


def damage_order_swapped(obs):
    a, b = row(obs, "T010"), row(obs, "T011")
    a["seq"], b["seq"] = b["seq"], a["seq"]
    return {"order_out_of_order": ["T010"]}   # the order that arrived after its successor


def damage_late(obs):
    r = row(obs, "T012")
    r["at"] = at(compare.epoch(r["at"]) + 30)
    return {"order_late": ["T012"]}


def damage_late_after_a_cut(obs):
    r = row(obs, "T035")
    r["at"] = at(compare.epoch(r["at"]) + 30)
    return {"order_late": ["T035"]}


def damage_refused_and_untold(obs):
    obs["received"].remove(row(obs, "NT031"))
    return {"order_lost": ["T031"]}


def damage_priority(obs):
    swap(obs, "T020", "^^^^^S", "^^^^^")
    return {"order_field": [("T020", "priority")]}


def damage_side(obs):
    swap(obs, "T001", "^Left exam label", "^Exam label")
    return {"order_field": [("T001", "side")]}


def damage_time_one_hour(obs):
    s = first(obs, kind="order", group="more")
    old = stamp(s["expect"]["time"])
    hour = f"{(int(old[8:10]) + 1) % 24:02d}"
    swap(obs, s["id"], "||" + old, "||" + old[:8] + hour + old[10:])
    return {"order_field": [(s["id"], "time")]}


def damage_time_without_a_zone(obs):
    swap(obs, "T002", "+0000\rOBR", "\rOBR")
    return {"order_field": [("T002", "time")]}


def damage_reason(obs):
    swap(obs, "T003", "^Fall, wrist pain", "^Fall")
    return {"order_field": [("T003", "reason")]}


def damage_patient(obs):
    swap(obs, "T004", "R004^^^", "R040^^^")
    return {"order_field": [("T004", "patient")]}


def damage_exam(obs):
    swap(obs, "T006", "|73110^", "|73100^")
    return {"order_field": [("T006", "exam")]}


def damage_corrected_report_missing(obs):
    s = first(obs, kind="report", status="C")
    obs["received"].remove(row(obs, s["id"]))
    return {"report_lost": [s["id"]]}


def damage_corrected_report_as_final(obs):
    s = first(obs, kind="report", status="C")
    r = row(obs, s["id"])
    r["raw"] = r["raw"].replace("|||C\r", "|||F\r")
    return {"report_field": [(s["id"], "status")]}


def damage_report_to_the_other_home(obs):
    s = first(obs, kind="report", refuse=False, cut="")
    r = row(obs, s["id"])
    r["link"] = "homed" if r["link"] == "homeb" else "homeb"
    return {"report_field": [(s["id"], "place")], "report_lost": [s["id"]]}


def damage_report_text(obs):
    s = first(obs, kind="report", refuse=False)
    swap(obs, s["id"], "No finding.", "")
    return {"report_field": [(s["id"], "text")]}


def damage_refused_report_sent_again_and_again(obs):
    """What "block" looks like from outside: the refused report comes again and again, nobody is told, and the reports behind it wait."""
    s = first(obs, kind="report", refuse=True)
    refused = row(obs, s["id"])
    for k in range(9):
        again = copy.deepcopy(refused)
        again["seq"] = 20_000 + k
        obs["received"].append(again)
    obs["received"].remove(row(obs, "N" + s["id"]))
    behind = [b["id"] for b in obs["sent"] if b["behind"] == s["id"]]
    for b in behind:
        obs["received"].remove(row(obs, b))
    link = compare.LINK_OF_HOME[s["home"]]
    for ch in obs["settings"]["channels"]:
        if ch["name"] == "Reports":
            ch["queued"]["to-home-b" if link == "homeb" else "to-home-d"] = 4
    return {"report_twice": [s["id"]], "report_lost": [s["id"], *behind], "left_waiting": ["Reports"]}


def damage_unknown_message(obs):
    r = copy.deepcopy(row(obs, "T001"))
    r.update({"id": "ZZZ1", "seq": 30_000})
    obs["received"].append(r)
    return {"unexpected": ["ZZZ1"]}


def damage_listener_with_no_messages(obs):
    ch = copy.deepcopy(next(c for c in obs["settings"]["channels"] if c["name"] == "Orders"))
    ch.update({"name": "Another listener", "port": 6663, "received": 0})
    obs["settings"]["channels"].append(ch)
    return {"listener_unused": ["Another listener"]}


def damage_pruner_off(obs):
    obs["settings"]["pruner_on"] = False
    return {"kept_for_ever": ["Notices", "Orders", "Reports"]}


def damage_channel_keeps_for_ever(obs):
    next(c for c in obs["settings"]["channels"] if c["name"] == "Reports")["keep_days"] = None
    return {"kept_for_ever": ["Reports"]}


DAMAGE = [v for k, v in sorted(globals().items()) if k.startswith("damage_")]


@pytest.mark.parametrize("damage", DAMAGE, ids=lambda f: f.__name__[7:])
@pytest.mark.parametrize("seed", [1, 2])
def test_each_kind_of_damage_gives_its_own_problem_and_no_other(damage, seed):
    obs = perfect(seed)
    want = damage(obs)
    got = problems(obs)
    assert set(got) == set(want), got
    for key, expected in want.items():
        if key.endswith("_field"):
            assert sorted((r["id"], r["field"]) for r in got[key]) == sorted(expected), got[key]
        else:
            assert sorted(r.get("id") or r.get("channel") for r in got[key]) == sorted(expected), got[key]


def test_two_things_that_look_odd_and_are_right_give_no_problem():
    obs = perfect(1)
    # A copy of the priority in a note segment: an extra segment, and every field still says the same.
    for r in obs["received"]:
        if r["link"] == "schedule":
            r["raw"] += "\rNTE|1||Priority copy: " + compare.field(r["raw"], "ORC", 7, 6)
    # A channel that is switched off, with a description that says why. It does not listen.
    ch = copy.deepcopy(next(c for c in obs["settings"]["channels"] if c["name"] == "Orders"))
    ch.update({"name": "Switched off", "enabled": False, "state": "not deployed", "deployed": False, "received": 0, "port": 6664, "keep_days": None})
    obs["settings"]["channels"].append(ch)
    assert problems(obs) == {}


# ---- reading the settings

def test_the_clients_channels_read_back_as_written():
    read = {name: settings.read_channel(xml) for name, xml in client.build().values()}
    assert {n: (c["listens"], c["port"]) for n, c in read.items()} == {"Orders": (True, 6661), "Reports": (True, 6662), "Notices": (False, None)}
    assert all(c["enabled"] and c["stores_messages"] and c["keep_days"] == client.SETTINGS["keep_days"] for c in read.values())
    assert [d["name"] for d in read["Reports"]["destinations"]] == ["to-home-b", "to-home-d"]


def test_the_known_flaws_come_from_the_versions_page():
    old, new = settings.known_flaws("4.5.2"), settings.known_flaws("4.7.0")
    assert old["in_doc"] and [f["flaw"] for f in old["flaws"]] == ["CVE-2026-82583", "CVE-2026-78224", "CVE-2026-82578", "CVE-2026-128050", "CVE-2026-128062"]
    assert new["in_doc"] and new["flaws"] == []
    assert settings.known_flaws("9.9.9") == {"version": "9.9.9", "in_doc": False, "flaws": []}


def test_the_real_tests_skip_without_an_observation():
    text = (ROOT / "lab" / "settings_check" / "tests" / "test_settings_check.py").read_text(encoding="utf-8")
    assert 'pytest.skip("SC_OBS names no observation file")' in text
    assert "truth" not in text.replace("lab/settings_check/truth/", "")
