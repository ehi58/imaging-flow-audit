"""Tests added on 25 December 2026, after the sealed cases were scored. Made-up messages only.

They judge the observation of the added plan (lab/settings_check/check/plan2.py): times on both sides of
both clock changes, and a refused report at every home.

    set SC_OBS=lab\\run\\settings-check\\obs\\clean-added-seed1.json
    python -m pytest lab/settings_check/tests_added -q

The frozen tests in lab/settings_check/tests are not changed, and their score stays as it was written.
These tests were written by someone who had seen which two sealed cases the frozen tests missed. They
close those two gaps. They are not a new score. They never read lab/settings_check/truth/.
A channel set that is right passes every one of them, on both seeds. That is the control.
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


def test_the_added_run_sent_the_added_plan(obs):
    orders = [s for s in obs["sent"] if s["kind"] == "order"]
    reports = [s for s in obs["sent"] if s["kind"] == "report"]
    assert len(orders) == 10 and len(reports) == 10 and all(s["group"] == "added" for s in obs["sent"])
    months = {s["expect"]["time"][5:7] for s in orders}
    assert {"03", "11"} <= months                                              # both clock changes
    assert {s["home"] for s in reports if s["refuse"]} == {"HOMEB", "HOMED"}   # every home refuses one report
    assert all(sum(1 for s in reports if s["behind"] == r["id"]) == 2 for r in reports if r["refuse"])


def test_the_engine_took_every_added_message(obs):
    bad = [{"id": s["id"], "reply": s["ack"]} for s in obs["sent"] if s["ack"] != "AA"]
    assert not bad, say(bad)


def test_an_order_keeps_its_time_on_both_sides_of_both_clock_changes(found):
    rows = [r for r in found["order_field"] if r["field"] == "time"]
    assert not rows, say(rows)


def test_a_report_keeps_its_two_times_on_both_sides_of_both_clock_changes(found):
    rows = [r for r in found["report_field"] if r["field"] in ("examined", "time")]
    assert not rows, say(rows)


def test_nothing_else_changes_in_an_added_message(found):
    rows = [r for r in found["order_field"] + found["report_field"] if r["field"] not in ("time", "examined")]
    assert not rows, say(rows)


def test_every_added_message_arrives_or_someone_is_told(found):
    rows = found["order_lost"] + found["report_lost"]
    assert not rows, say(rows)


def test_a_report_that_any_home_refuses_is_not_offered_again(found):
    assert not found["report_twice"], say(found["report_twice"])


def test_reports_behind_a_refused_one_arrive_in_time_at_every_home(found):
    rows = found["report_late"] + found["report_out_of_order"]
    assert not rows, say(rows)


def test_nothing_is_left_waiting_after_the_added_run(found):
    assert not found["left_waiting"], say(found["left_waiting"])
