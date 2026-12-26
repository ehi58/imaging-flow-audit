"""Round 2 of the settings check's own run: wait for empty queues, and a second try for a failing test.

No Docker here. The engine and the run of a set are stand-ins. Made-up data only.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

pytest.importorskip("requests")

from lab.settings_check import full_run  # noqa: E402
from lab.settings_check.check import run as runner  # noqa: E402


class Engine:
    """Stands in for the engine: its queues empty after `after` looks."""

    def __init__(self, after: int):
        self.after, self.looks = after, 0

    def statuses(self):
        self.looks += 1
        n = 0 if self.looks > self.after else 2
        return {"c1": {"name": "Reports", "connectors": {"to-home-d": {"QUEUED_NOW": n}, "to-home-b": {"QUEUED_NOW": 0}}}}


@pytest.fixture
def fast(monkeypatch):
    t = [0.0]
    monkeypatch.setattr(runner, "now", lambda: t[0])
    monkeypatch.setattr(runner.time, "sleep", lambda s: t.__setitem__(0, t[0] + s))
    return t


def test_the_check_waits_until_the_queues_are_empty(fast):
    got = runner.wait_for_queues(Engine(after=6))
    assert got == {"finished": True, "waited_s": 3.0, "limit_s": runner.QUEUES_S, "left_waiting": {}}


def test_queues_that_are_empty_cost_no_time(fast):
    assert runner.wait_for_queues(Engine(after=0))["waited_s"] == 0.0


def test_at_the_time_limit_it_says_not_finished_and_what_waits_where(fast):
    got = runner.wait_for_queues(Engine(after=10_000))
    assert got["finished"] is False and got["waited_s"] == runner.QUEUES_S and got["left_waiting"] == {"Reports / to-home-d": 2}


def result(failed=(), added_failed=(), finished=True, engine="4.5.2"):
    tests = {"test_a": "passed", "test_b": "passed"} | {n: f"AssertionError: {n}" for n in failed}
    added = {"test_x": "passed"} | {n: f"AssertionError: {n}" for n in added_failed}
    return {"set": "s", "seed": 1, "engine": engine, "tests": tests, "failed": sorted(failed), "added_tests": added, "added_failed": sorted(added_failed),
            "finished": finished, "queues": {}, "added_finished": True, "added_queues": {}, "seconds": 1.0}


def tries(monkeypatch, tmp_path, *results):
    calls = []
    it = iter(results)

    def one(label, settings, seed, engine_name, *, results=None, tag="", only=None):
        calls.append({"tag": tag, "only": only})
        (tmp_path / "4.5.2" / f"seed{seed}").mkdir(parents=True, exist_ok=True)
        return next(it)

    monkeypatch.setattr(full_run, "one", one)
    out = full_run.with_second_try("s", {}, 1, "4.5.2", results=tmp_path)
    return out, calls


def test_a_set_with_no_failing_test_is_run_once(monkeypatch, tmp_path):
    out, calls = tries(monkeypatch, tmp_path, result())
    assert out["tries"] == 1 and len(calls) == 1 and out["failed"] == []


def test_a_failing_test_is_run_a_second_time_by_itself(monkeypatch, tmp_path):
    out, calls = tries(monkeypatch, tmp_path, result(failed=["test_c"], added_failed=["test_y"]), result(failed=["test_c"]))
    assert len(calls) == 2 and calls[1] == {"tag": "-second-try", "only": (["test_c"], ["test_y"])}
    assert out["tries"] == 2 and out["failed"] == ["test_c"], "it failed twice: a fault"
    assert out["added_failed"] == [] and out["failed_once"] == ["test_y"], "it failed once: written down, not a fault"


def test_both_results_stay_in_the_log(monkeypatch, tmp_path):
    out, _ = tries(monkeypatch, tmp_path, result(failed=["test_c"]), result())
    kept = json.loads((tmp_path / "4.5.2" / "seed1" / "s.json").read_text(encoding="utf-8"))
    assert kept["first_try"]["failed"] == ["test_c"] and kept["first_try"]["why"] == {"test_c": "AssertionError: test_c"}
    assert kept["second_try"]["failed"] == [] and kept["failed"] == [] and kept["failed_once"] == ["test_c"] and kept["tries"] == 2


def test_a_run_that_was_not_finished_gets_a_second_try_too(monkeypatch, tmp_path):
    out, calls = tries(monkeypatch, tmp_path, result(finished=False), result())
    assert len(calls) == 2 and out["finished"] is True and out["first_try"]["finished"] is False
    out, calls = tries(monkeypatch, tmp_path, result(finished=False), result(finished=False))
    assert out["finished"] is False, "not finished twice: the line says NOT FINISHED"


# ---------------------------------------------------------------- the run of one set itself, with a stand-in lab

@pytest.fixture
def stand_in_lab(monkeypatch, tmp_path):
    """`one` with no Docker: the lab, the runner and the tests are stand-ins. It records which tests were asked for."""
    asked = []

    class E:
        def version(self):
            return "4.5.2"

    def run(label, seed, engine=None, plan=None, **kw):
        p = tmp_path / f"{label}.json"
        p.write_text(json.dumps({"finished": True, "queues": {}, "sent": []}), encoding="utf-8")
        return p

    def run_tests(obs, folder="tests", only=None):
        asked.append((folder, only))
        return {n: "passed" for n in (only or ["t1", "t2"])}

    monkeypatch.setattr(full_run.lab, "down", lambda quiet=True: None)
    monkeypatch.setattr(full_run.lab, "up", lambda name, settings=None, quiet=True: E())
    monkeypatch.setattr(full_run.lab, "free_gb", lambda: 99.0)
    monkeypatch.setattr(full_run.runner, "run", run)
    monkeypatch.setattr(full_run.plan2, "build", lambda seed: [])
    monkeypatch.setattr(full_run.compare, "compare", lambda obs: [])
    monkeypatch.setattr(full_run, "run_tests", run_tests)
    return asked


def test_a_first_run_of_a_set_runs_every_test(stand_in_lab, tmp_path):
    # This line crashed in the lab on 25 December 2026: the first run has no list of tests to repeat.
    r = full_run.one("s", {}, 1, "4.5.2", results=tmp_path)
    assert stand_in_lab == [("tests", None), ("tests_added", None)]
    assert r["failed"] == [] and r["finished"] is True and sorted(r["tests"]) == ["t1", "t2"]


def test_a_second_try_runs_only_the_tests_that_failed(stand_in_lab, tmp_path):
    r = full_run.one("s", {}, 1, "4.5.2", results=tmp_path, tag="-second-try", only=(["t2"], []))
    assert stand_in_lab == [("tests", ["t2"])]
    assert r["tests"] == {"t2": "passed"} and r["added_tests"] == {}
