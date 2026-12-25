"""The tests of the sample settings check. Made-up messages only.

They judge one observation: what a run sent through the engine, what came out, and
what the engine's settings say (lab/settings_check/check/run.py writes it).

    set SC_OBS=lab\\run\\settings-check\\obs\\clean-seed1.json
    python -m pytest lab/settings_check/tests -q

A channel set that is right passes every test, on both seeds. That is the control.

These tests were written against the clean channels, before any wrong setting
existed. They are not changed after that commit. They never read
lab/settings_check/truth/.
"""
from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from lab.settings_check.check import compare

OBS = os.environ.get("SC_OBS", "")


@pytest.fixture(scope="module")
def obs() -> dict:
    if not OBS:
        pytest.skip("SC_OBS names no observation file")
    return json.loads(Path(OBS).read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def found(obs) -> dict:
    return compare.compare(obs)


def say(rows: list[dict]) -> str:
    return f"{len(rows)}: " + "; ".join(", ".join(f"{k} {v!r}" for k, v in r.items()) for r in rows[:12]) + (" ..." if len(rows) > 12 else "")


def only(rows: list[dict], name: str) -> list[dict]:
    return [r for r in rows if r["field"] == name]


# ---- the run itself

def test_the_run_sent_the_whole_plan(obs):
    orders = [s for s in obs["sent"] if s["kind"] == "order"]
    reports = [s for s in obs["sent"] if s["kind"] == "report"]
    assert len([s for s in orders if s["group"] == "website"]) == 40
    assert len(orders) == 69 and len(reports) == 20
    assert {s["version"] for s in orders} == {"2.3", "2.5.1", "2.8"} and {s["version"] for s in reports} == {"2.3", "2.5.1", "2.8"}
    assert {s["refuse_code"] for s in orders if s["refuse"]} == {"AE", "AR"} and any(s["refuse"] for s in reports)
    assert any(s["cut"] for s in orders) and any(s["cut"] for s in reports)
    assert any(s["expect"]["status"] == "C" for s in reports)


def test_the_engine_took_every_message(obs):
    """The engine itself answers AA to every sender. What the next system says is checked below."""
    bad = [{"id": s["id"], "reply": s["ack"]} for s in obs["sent"] if s["ack"] != "AA"]
    assert not bad, say(bad)


def test_the_website_orders_are_the_pages_orders(found):
    assert found["website"]["orders_in"] == compare.WEBSITE_COUNTS


# ---- orders: did each arrive, once, in order, in time

def test_every_order_arrives_or_someone_is_told(found):
    assert not found["order_lost"], say(found["order_lost"])


def test_no_order_is_offered_twice(found):
    assert not found["order_twice"], say(found["order_twice"])


def test_orders_arrive_in_the_order_sent(found):
    assert not found["order_out_of_order"], say(found["order_out_of_order"])


def test_orders_arrive_in_time(found):
    assert not found["order_late"], say(found["order_late"])


# ---- orders: does every field say the same

def test_an_order_keeps_its_number_and_patient(found):
    rows = [r for r in found["order_field"] if r["field"] in ("order", "patient", "home", "name", "born", "sex", "place")]
    assert not rows, say(rows)


def test_an_order_keeps_its_exam(found):
    assert not only(found["order_field"], "exam"), say(only(found["order_field"], "exam"))


def test_an_order_keeps_its_side(found):
    assert not only(found["order_field"], "side"), say(only(found["order_field"], "side"))


def test_an_order_keeps_its_reason(found):
    assert not only(found["order_field"], "reason"), say(only(found["order_field"], "reason"))


def test_an_order_keeps_its_priority(found):
    assert not only(found["order_field"], "priority"), say(only(found["order_field"], "priority"))


def test_an_order_keeps_its_time(found):
    assert not only(found["order_field"], "time"), say(only(found["order_field"], "time"))


def test_the_website_stat_orders_come_out_as_stat(found):
    web = found["website"]
    assert (web["stat_new"]["as_STAT"], web["stat_new"]["in"]) == (6, 6), web
    assert (web["stat_old"]["as_STAT"], web["stat_old"]["in"]) == (6, 6), web


# ---- reports: did each arrive, once, in order, in time

def test_every_report_arrives_or_someone_is_told(found):
    assert not found["report_lost"], say(found["report_lost"])


def test_no_report_is_offered_twice(found):
    assert not found["report_twice"], say(found["report_twice"])


def test_reports_arrive_in_the_order_sent(found):
    assert not found["report_out_of_order"], say(found["report_out_of_order"])


def test_reports_arrive_in_time(found):
    assert not found["report_late"], say(found["report_late"])


# ---- reports: does every field say the same

def test_a_report_keeps_its_order_number_and_patient_and_goes_to_its_own_home(found):
    rows = [r for r in found["report_field"] if r["field"] in ("order", "patient", "home", "name", "born", "sex", "place")]
    assert not rows, say(rows)


def test_a_report_keeps_its_exam_and_side(found):
    rows = [r for r in found["report_field"] if r["field"] in ("exam", "side")]
    assert not rows, say(rows)


def test_a_report_keeps_its_status(found):
    assert not only(found["report_field"], "status"), say(only(found["report_field"], "status"))


def test_a_report_keeps_its_two_times(found):
    rows = [r for r in found["report_field"] if r["field"] in ("examined", "time")]
    assert not rows, say(rows)


def test_a_report_keeps_its_text(found):
    assert not only(found["report_field"], "text"), say(only(found["report_field"], "text"))


# ---- the whole run

def test_nothing_arrives_that_was_not_sent(found):
    assert not found["unexpected"], say(found["unexpected"])


def test_nothing_is_left_waiting_in_the_engine(found):
    assert not found["left_waiting"], say(found["left_waiting"])


# ---- the settings, read without sending anything

def test_every_channel_that_listens_gets_messages(found):
    assert not found["listener_unused"], say(found["listener_unused"])


def test_old_messages_are_deleted(found):
    assert not found["kept_for_ever"], say(found["kept_for_ever"])


def test_the_version_and_its_known_flaws_are_read(obs):
    """A reading, not a verdict: the version is one that docs/lab/engine-versions.md covers, and its flaws are listed from there."""
    flaws = obs["settings"]["flaws"]
    assert obs["settings"]["version"].startswith(flaws["version"]) and flaws["in_doc"]
    assert all(f["flaw"] and f["what"] and f["severity"] for f in flaws["flaws"])
