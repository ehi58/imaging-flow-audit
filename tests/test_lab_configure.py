"""The lab's engine setup script: the checks it makes after an import. No lab needed; these run in CI.

Why they exist: Mirth Connect 3.12.0 answered HTTP 200 to channel exports saved by engine 4.7.0,
stored empty, invalid channels, and deployed nothing. An import's answer is never trusted again.
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "lab" / "engine")]

import configure  # noqa: E402

SAVED = configure.saved_channels()


def test_the_saved_exports_are_whole_channels():
    assert len(SAVED) == 4
    for cid, (name, xml) in SAVED.items():
        s = configure.shape(xml)
        assert s["tag"] == "channel" and s["id"] == cid and s["source"] and s["destinations"], name
        assert configure.import_problems(xml, xml) == []     # the control: a channel stored as sent has no problem


@pytest.mark.parametrize("stored, why", [
    ("", "not XML"),
    ("<html><body>200 OK</body></html>", "kind of object"),
    ("<channel><id>{id}</id><name>Orders</name></channel>", "source"),                       # stored, but empty: the Mirth 3.12.0 case
    ("<invalidChannel><id>{id}</id><name>Orders</name></invalidChannel>", "kind of object"),
    ("<channel><id>other</id><name>Orders</name></channel>", "ID"),
])
def test_an_import_the_engine_answered_but_did_not_store_is_refused(stored, why):
    sent = SAVED[configure.ORDERS][1]
    problems = configure.import_problems(sent, stored.replace("{id}", configure.ORDERS))
    assert problems and any(why in p for p in problems), problems


def test_a_channel_that_lost_a_destination_is_refused():
    sent = SAVED[configure.RESULTS][1]
    start = sent.index("<connector", sent.index("<destinationConnectors>"))
    end = sent.index("</connector>", start) + len("</connector>")
    problems = configure.import_problems(sent, sent[:start] + sent[end:])
    assert len(problems) == 1 and "destinations" in problems[0] and "to-facility-inbox" in problems[0]


class FakeEngine:
    """Answers every call with success, like the engine that stored nothing."""

    def __init__(self, stored: dict, statuses: dict):
        self.stored, self._statuses, self.deployed = stored, statuses, False

    def put_channel(self, cid, xml):
        return None                      # "HTTP 200"

    def export(self, cid):
        return self.stored[cid]

    def deploy(self, ids):
        self.deployed = True

    def statuses(self):
        return self._statuses


def _started(chans, **overrides):
    st = {}
    for cid, (name, xml) in chans.items():
        st[cid] = {"name": name, "state": "STARTED", "connectors": {d: {"STATE": "STARTED"} for d, _t, _e in configure.shape(xml)["destinations"]}}
    for path, value in overrides.items():
        cid, _, dest = path.partition("/")
        if dest:
            st[cid]["connectors"][dest]["STATE"] = value
        elif value is None:
            del st[cid]
        else:
            st[cid]["state"] = value
    return st


def test_load_passes_when_every_channel_is_stored_deployed_and_started():
    e = FakeEngine({cid: xml for cid, (_n, xml) in SAVED.items()}, _started(SAVED))
    configure.load(e, SAVED)
    assert e.deployed


def test_load_stops_before_the_deploy_when_the_engine_stored_an_empty_channel():
    stored = {cid: xml for cid, (_n, xml) in SAVED.items()}
    stored[configure.STATS] = f"<channel><id>{configure.STATS}</id><name>Stats</name></channel>"
    e = FakeEngine(stored, _started(SAVED))
    with pytest.raises(SystemExit, match="did not store the channel as sent"):
        configure.load(e, SAVED)
    assert not e.deployed


@pytest.mark.parametrize("override, why", [
    ({configure.OUTCOMES: None}, "channel Outcomes: not deployed"),
    ({configure.ORDERS: "STOPPED"}, "channel Orders: STOPPED"),
    ({configure.RESULTS + "/copy-to-monitor": "STOPPED"}, "channel Results, destination copy-to-monitor: STOPPED"),
])
def test_not_started_names_each_channel_and_destination_that_is_not_running(override, why):
    assert configure.not_started(_started(SAVED), SAVED) == []      # the control
    assert configure.not_started(_started(SAVED, **override), SAVED) == [why]


def test_the_block_mode_edits_one_reply_step_in_each_of_two_channels_and_nothing_else():
    assert configure.with_reject_mode(SAVED, "move-on") == SAVED     # move-on is the exports as saved
    assert configure.DEFAULT_ON_REJECT == "move-on"
    moved = configure.with_reject_mode(SAVED, "block")
    changed = [cid for cid in SAVED if moved[cid] != SAVED[cid]]
    assert sorted(changed) == sorted(configure.REJECT_CHANNELS)
    for cid in changed:
        before, after = SAVED[cid][1], moved[cid][1]
        assert after.count("responseStatus = QUEUED;") == 1 and "responseStatus" not in before
        assert configure.shape(after) == configure.shape(before)   # still the same channel
        assert len(after) - len(before) == len(configure.escape(configure.BLOCK))
    with pytest.raises(SystemExit):
        configure.with_reject_mode(moved, "move-on")                # an edited export is never taken for the saved one
    with pytest.raises(SystemExit):
        configure.with_reject_mode(SAVED, "skip")
