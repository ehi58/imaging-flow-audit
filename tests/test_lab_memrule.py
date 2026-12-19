"""The lab's memory rule, on made-up series. The lab is not needed.

Each gate has its control: a series that must pass beside one that must fail.
The same two cases are run on real containers by lab/driver/memrule_control.py.
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import pytest  # noqa: E402

from lab.driver import dockerapi, memrule  # noqa: E402

ALL = (*memrule.OWN, memrule.ENGINE, memrule.DATABASE, *memrule.STAND_INS)


def run(hours: float = 4.0, *, edit=None) -> list[dict]:
    """A flat lab, sampled every 30 seconds. `edit(name, t, parts)` changes one container's parts."""
    base = {"monitor-listener": 28, "ris": 34, "facility-inbox": 20, "gateway": 24, "tls-sidecar": 3, "oie": 320, "postgres": 14, "hapi": 980, "orthanc": 39}
    limit = {"monitor-listener": 128, "ris": 128, "facility-inbox": 128, "gateway": 64, "tls-sidecar": 64, "oie": 1024, "postgres": 512, "hapi": 1536, "orthanc": 512}
    out = []
    for i in range(int(hours * 120)):
        t = i * 30.0
        cs = {}
        for name in ALL:
            wobble = ((i * 7919) % 13 - 6) / 20          # +/- 0.3 MiB, no trend
            p = {"process": base[name] + wobble, "shared": 0.0, "cache": 5.0, "other": 2.0, "limit": float(limit[name])}
            if edit:
                edit(name, t, p)
            p["usage"] = p["process"] + p["shared"] + p["cache"] + p["other"]
            p["docker"] = p["usage"] - p["cache"] / 2
            cs[name] = p
        out.append({"elapsed_s": t, "containers": cs})
    return out


def test_a_flat_lab_passes():
    v = memrule.verdict(run(), ALL)
    assert v["own_services_flat"] and v["engine_flat"] and v["database_flat"] and v["stand_ins_flat"] and v["ceilings_held"], v


def test_control_a_container_that_keeps_allocating_fails():
    def leak(name, t, p):
        if name == "monitor-listener":
            p["process"] += 2.0 * t / 3600            # 2 MiB an hour: 6 MiB over the 3 fitted hours, over the 3 MiB floor
    v = memrule.verdict(run(edit=leak), ALL)
    assert not v["own_services_flat"] and list(v["growing"]) == ["monitor-listener"]
    assert 1.9 < v["by_container"]["monitor-listener"]["rise_mib_per_hour"] < 2.1
    assert v["engine_flat"] and v["stand_ins_flat"], "growth in one container must not be charged to another"


def test_control_a_container_whose_cache_alone_grows_passes():
    def reads(name, t, p):
        if name == "postgres":
            p["cache"] += 40.0 * t / 3600             # 40 MiB of file cache an hour
            p["shared"] = min(120.0, 50 + 10 * t / 3600)
    v = memrule.verdict(run(edit=reads), ALL)
    assert v["database_flat"] and v["ceilings_held"], v
    assert v["by_container"]["postgres"]["cache_rise_mib_per_hour"] > 39, "the cache's growth is still reported"


def test_the_rule_of_12_december_could_not_tell_those_two_apart():
    """The old rule read Docker's one figure. The leak below hid inside the whole lab's average; the cache below failed it."""
    def leak(name, t, p):
        if name == "monitor-listener":
            p["process"] += 2.0 * t / 3600
    def reads(name, t, p):
        if name == "postgres":
            p["cache"] += 80.0 * t / 3600
    old = lambda samples: memrule.judge([(s["elapsed_s"], sum(c["docker"] for c in s["containers"].values())) for s in samples], floor_mib=0.0)  # noqa: E731
    assert old(run(edit=leak))["flat"], "the old whole-lab figure let a 2 MiB an hour leak through"
    assert not old(run(edit=reads))["flat"], "the old whole-lab figure failed on file cache alone"
    assert not memrule.verdict(run(edit=leak), ALL)["own_services_flat"]
    assert memrule.verdict(run(edit=reads), ALL)["database_flat"]


def test_the_floor_is_three_mib_for_every_container():
    def small(rate):
        def f(name, t, p):
            if name == "tls-sidecar":
                p["process"] += rate * t / 3600
        return f
    assert memrule.verdict(run(edit=small(0.8)), ALL)["own_services_flat"]        # 2.4 MiB over 3 hours
    assert not memrule.verdict(run(edit=small(1.2)), ALL)["own_services_flat"]    # 3.6 MiB over 3 hours


def test_a_large_container_is_held_to_five_percent():
    def grow(rate):
        def f(name, t, p):
            if name == "hapi":
                p["process"] += rate * t / 3600
        return f
    assert memrule.verdict(run(edit=grow(15)), ALL)["stand_ins_flat"]              # 45 MiB against about 50
    v = memrule.verdict(run(edit=grow(18)), ALL)                                    # 54 MiB against about 50
    assert not v["stand_ins_flat"] and v["own_services_flat"] and v["engine_flat"]


def test_a_run_too_short_to_judge_fails():
    v = memrule.verdict(run(hours=0.5), ALL)
    assert not v["own_services_flat"] and "too short" in v["by_container"]["ris"]["why"]


def test_a_container_that_was_not_sampled_fails():
    samples = run()
    for s in samples:
        del s["containers"]["gateway"]
    assert not memrule.verdict(samples, ALL)["own_services_flat"]
    for s in (samples := run())[: len(samples) // 2]:
        del s["containers"]["ris"]
    assert not memrule.verdict(samples, ALL)["own_services_flat"], "a split that starts halfway is not a split from the start"


def test_ceilings():
    def near_limit(name, t, p):
        if name == "ris":
            p["process"] = 120.0                       # of a 128 MiB limit
    v = memrule.verdict(run(edit=near_limit), ALL)
    assert not v["ceilings_held"] and "ris" in v["ceiling_problems"][0]

    def shared(name, t, p):
        if name == "postgres":
            p["shared"] = 170.0
    assert any("shared memory" in c for c in memrule.verdict(run(edit=shared), ALL)["ceiling_problems"])

    def cache_fills_the_limit(name, t, p):
        if name == "postgres":
            p["cache"] = 480.0                          # file cache up to the limit is normal and is given back
    assert memrule.verdict(run(edit=cache_fills_the_limit), ALL)["ceilings_held"]


def test_memory_parts_are_split_as_the_rule_reads_them():
    mib = 1048576
    stats = {"memory_stats": {"usage": 170 * mib, "limit": 512 * mib, "stats": {"anon": 14 * mib, "file": 143 * mib, "shmem": 63 * mib, "inactive_file": 76 * mib}}}
    assert dockerapi.memory_parts(stats) == {"process": 14.0, "shared": 63.0, "cache": 80.0, "other": 13.0, "usage": 170.0, "docker": 94.0, "limit": 512.0}
    try:
        dockerapi.memory_parts({"memory_stats": {"usage": 1, "stats": {"rss": 1}}})
    except ValueError:
        pass
    else:
        raise AssertionError("an engine that reports no split must be an error, not a row of zeros")


def test_gc_lines_are_read_and_other_lines_are_not():
    from lab.driver import sampling
    log = "\n".join([
        "[0.512s][info][gc] Using Serial",
        "[12.034s][info][gc] GC(0) Pause Young (Allocation Failure) 68M->21M(247M) 14.202ms",
        "INFO  2026-12-13 Channel Orders started",
        "[300.9s][info][gc] GC(41) Pause Young (Normal) (G1 Evacuation Pause) 300M->120M(512M) 5.1ms",
        "[301.5s][info][gc] GC(42) Pause Full (Allocation Failure) 310M->98M(512M) 201.7ms",
        "[302.0s][info][gc] GC(43) Concurrent Mark Cycle 12.3ms",
    ])
    pts = sampling.gc_points(log)
    assert [(p["gc"], p["kind"], p["before_mib"], p["after_mib"], p["heap_mib"]) for p in pts] == [
        (0, "Pause Young", 68, 21, 247), (41, "Pause Young", 300, 120, 512), (42, "Pause Full", 310, 98, 512)]
    assert sampling.gc_points("no collector lines here") == []


def test_connection_summary_holds_each_own_role_to_its_pool():
    from lab.driver import sampling
    ok = [{"elapsed_s": t, "rows": [("monitor", "monitor_rw", "idle", "2"), ("ris", "ris_rw", "idle", "1"), ("oie47", "oie", "idle", "6")]} for t in (0, 30, 60)]
    s = sampling.connection_summary(ok)
    assert s["own_roles_within_their_pools"] and s["total_at_start"] == 9 and s["open_at_end"]["monitor_rw"] == 2
    leak = ok + [{"elapsed_s": 90, "rows": [("monitor", "monitor_rw", "idle", "2"), ("monitor", "monitor_rw", "active", "1"), ("ris", "ris_rw", "idle", "1")]}]
    assert not sampling.connection_summary(leak)["own_roles_within_their_pools"], "three open connections is over a pool of two"
    unseen = [{"elapsed_s": 0, "rows": [("oie47", "oie", "idle", "6")]}]
    assert not sampling.connection_summary(unseen)["own_roles_within_their_pools"], "a role never seen connected proves nothing"
    assert not sampling.connection_summary([])["own_roles_within_their_pools"]


def _arm(name, rise, messages=900, void=False):
    return {"arm": name, "void": void, "source_messages": messages, "engine_process_memory": {"rise_mib": rise, "rise_mib_per_hour": rise * 2.7, "hours_fitted": 0.37}}


def test_engine_growth_verdict_has_three_outcomes_and_voids_are_undecided():
    from lab.driver import engine_growth as eg
    arms = lambda w1, wo, w2, **kw: {"with-1": _arm("with-1", w1), "without": _arm("without", wo, **kw), "with-2": _arm("with-2", w2)}  # noqa: E731
    caused = eg.compare_arms(arms(9.0, 1.0, 8.0))
    assert caused["verdict"] == "our parts cause the growth" and caused["blocks_pr4"] and caused["difference_mib"] == 7.5
    not_caused = eg.compare_arms(arms(4.0, 3.5, 5.0))
    assert not_caused["verdict"] == "our parts do not cause the growth" and not not_caused["blocks_pr4"]
    assert eg.compare_arms(arms(12.0, 1.0, 2.0))["verdict"] == "undecided", "a difference inside the noise decides nothing"
    assert eg.compare_arms(arms(1.0, 1.0, 9.0))["verdict"] == "undecided"
    assert eg.compare_arms(arms(9.0, 1.0, 8.0, void=True))["verdict"] == "undecided"
    assert eg.compare_arms(arms(9.0, 1.0, 8.0, messages=500))["verdict"] == "undecided", "arms with different loads are not compared"
    assert eg.compare_arms({"with-1": _arm("with-1", 9.0)})["verdict"] == "undecided"


def test_the_engine_set_up_without_monitor_parts_has_no_monitor_parts():
    import configure
    chans = configure.channels_without_monitor_parts()
    assert set(chans) == {configure.ORDERS, configure.RESULTS}
    for _name, xml in chans.values():
        assert "copy-to-monitor" not in xml and "routeMessageByChannelId" not in xml and configure.MONITOR_HOST not in xml
        assert [d[0] for d in configure.shape(xml)["destinations"]] in (["to-ris"], ["to-facility-inbox"])
    full = configure.channels()
    assert "copy-to-monitor" in full[configure.ORDERS][1] and "routeMessageByChannelId" in full[configure.ORDERS][1], "control: the normal channels do carry them"


def test_the_engine_database_verdict():
    from lab.driver import soak
    pr = lambda sizes, **kw: [{"prune": i + 1, "engine_db_mib_before": s, "engine_rows_after": 6, **kw} for i, s in enumerate(sizes)]  # noqa: E731
    assert soak.engine_db_verdict(pr([20, 31, 32, 33, 33, 34]))["stops_growing"]
    assert not soak.engine_db_verdict(pr([20, 31, 42, 53, 64, 75]))["stops_growing"], "control: a database that grows every hour fails"
    assert not soak.engine_db_verdict(pr([20, 31, 32]))["stops_growing"], "three prunings are too few to judge"
    assert not soak.engine_db_verdict(pr([20, 31, 32, 33], problem="x"))["stops_growing"]


def test_the_native_memory_summary_is_read_by_category():
    """The fixture is one real summary from the lab's engine 4.7.0 (jcmd VM.native_memory summary scale=KB)."""
    import pytest
    from lab.driver import engine_diagnosis as ed
    text = (ROOT / "tests" / "fixtures" / "nmt-summary-oie-4.7.0.txt").read_text(encoding="utf-8")
    got = ed.parse_summary(text)
    assert got["total_committed_mib"] == round(263226 / 1024, 2)
    cats = got["committed_mib"]
    assert cats["Java Heap"] == round(122120 / 1024, 2) and cats["Native Memory Tracking"] == round(6485 / 1024, 2)
    assert len(cats) == sum(line.startswith("- ") for line in text.splitlines()) == 20, "every category line is read, the ones with spaces in the name too"
    assert abs(sum(cats.values()) - got["total_committed_mib"]) < 0.5, "the categories add up to the total"
    for off in ("7:\nNative memory tracking is not enabled\n", "", "7:\ncom.sun.tools.attach.AttachNotSupportedException: Unable to open socket file"):
        with pytest.raises(ValueError):
            ed.parse_summary(off)   # control: tracking off, or jcmd not reaching the engine, is an error and never an empty reading


def test_diagnosis_growth_tells_tracked_from_untracked():
    from lab.driver import engine_diagnosis as ed
    snap = lambda h, heap, arena, process: {"elapsed_s": h * 3600, "total_committed_mib": heap + arena + 100, "committed_mib": {"Java Heap": heap, "Arena Chunk": arena, "Code": 100}, "process_mib": process}  # noqa: E731
    inside = ed.growth([snap(0, 60, 1, 250), snap(1, 120, 1, 300), snap(6, 140, 1, 320), snap(12, 150, 1, 331)], warm_up_s=3600)
    assert inside["readable"] and inside["hours"] == 11.0 and inside["snapshots"] == 3, "the snapshot before the warm-up ends is left out"
    assert inside["process_rise_mib"] == 31 and inside["tracked_rise_mib"] == 30 and inside["untracked_rise_mib"] == 1
    assert inside["categories_rising_more_than_notable"] == {"Java Heap": 30}
    outside = ed.growth([snap(1, 120, 1, 300), snap(12, 121, 1, 331)], warm_up_s=3600)
    assert outside["tracked_rise_mib"] == 1 and outside["untracked_rise_mib"] == 30 and outside["categories_rising_more_than_notable"] == {}, "control: growth the Java machine does not track shows as untracked"
    assert not ed.growth([snap(0, 60, 1, 250), snap(12, 150, 1, 331)], warm_up_s=3600)["readable"], "one snapshot after the warm-up shows no growth"


def test_the_engine_readings_give_the_largest_regions_threads_and_tmp():
    """Made-up text in the shape of /proc/<pid>/status and /proc/<pid>/smaps, as the diagnosis driver prints it."""
    import pytest
    from lab.driver import engine_diagnosis as ed
    region = lambda rng, path, size, rss, anon: f"{rng} rw-p 00000000 00:00 0 {path}\nSize: {size} kB\nKernelPageSize: 4 kB\nRss: {rss} kB\nPss: {rss} kB\nAnonymous: {anon} kB\nVmFlags: rd wr mr mw me ac\n"  # noqa: E731
    smaps = (region("e0000000-100000000", "", 524288, 61440, 61440) + region("7f0000000000-7f0000a00000", "", 10240, 9000, 9000)
             + region("7f0001000000-7f0001400000", "/opt/java/openjdk/lib/server/libjvm.so", 4096, 3000, 0) + region("7f0002000000-7f0002100000", "[heap]", 1024, 700, 700)
             + region("7f0003000000-7f0003010000", "", 64, 64, 64) + region("7f0004000000-7f0004001000", "/tmp/hsperfdata_x/7", 32, 32, 0))
    text = ("@@status\nName:\tjava\nVmRSS:\t  320512 kB\nRssAnon:\t  300032 kB\nRssFile:\t   20480 kB\nRssShmem:\t       0 kB\nThreads:\t97\n"
            "@@tmp_kb\n52\n@@tmp_files\n4\n@@mount\n/dev/sdd /tmp ext4 rw,relatime 0 0\n@@smaps\n" + smaps)
    got = ed.parse_readings(text)
    assert got["rss_mib"] == 313.0 and got["rss_anon_mib"] == 293.0 and got["threads"] == 97 and got["tmp_kb"] == 52 and got["tmp_files"] == 4
    assert got["tmp_mount"].split()[2] == "ext4" and got["regions"] == 6
    top = got["largest_regions"]
    assert [r["rss_kb"] for r in top] == [61440, 9000, 3000, 700, 64], "five regions, largest resident size first; the sixth is left out"
    assert top[0]["path"] == "[anonymous]" and top[0]["range"] == "e0000000-100000000" and top[2]["path"].endswith("libjvm.so") and top[2]["anon_kb"] == 0
    assert got["smaps_rss_mib"] == round((61440 + 9000 + 3000 + 700 + 64 + 32) / 1024, 2)
    with pytest.raises(ValueError):
        ed.parse_readings("@@status\nThreads:\t97\n@@smaps\n")   # control: no region read is an error, never an empty list


def test_tracking_is_read_from_the_java_options():
    """The guard of lab\\soak.ps1 and lab\\test.ps1. The two real compose files are the first cases."""
    import re
    from lab.driver import tracking as tr
    vm = lambda name: re.search(r"VMOPTIONS: (.+)", (ROOT / "lab" / name).read_text(encoding="utf-8")).group(1)  # noqa: E731
    java = "/opt/java/openjdk/bin/java -server -Xmx256m {} -cp x com.mirth.connect.server.launcher.MirthLauncher"
    assert tr.state(java.format(vm("compose.nmt.yaml")), [])["tracking"] == "on", "the diagnosis engine's own options are seen as on"
    assert tr.state(java.format(vm("compose.yaml")), ["VMOPTIONS=" + vm("compose.yaml"), "PATH=/usr/bin"])["tracking"] == "off", "the lab's normal engine is off"
    pre = vm("compose.pretouch.yaml")
    assert tr.state(java.format(pre), [])["tracking"] == "on", "the cause-test engine keeps tracking on, so the soak and the suite refuse it too"
    heap = lambda flag, text: re.findall(rf"-{flag}(\S+)", text)  # noqa: E731
    assert heap("Xms", pre) == heap("Xmx", pre) == heap("Xmx", vm("compose.yaml")), "the cause test starts the heap at the lab engine's own limit"
    assert "-XX:+AlwaysPreTouch" in pre.split() and sorted(set(pre.split()) - set(vm("compose.nmt.yaml").split())) == ["-XX:+AlwaysPreTouch", "-Xms" + heap("Xms", pre)[0]], "nothing else differs from the diagnosis engine"
    assert tr.state(java.format("-XX:NativeMemoryTracking=detail"), [])["tracking"] == "on"
    assert tr.state(java.format(""), ["JAVA_TOOL_OPTIONS=-XX:NativeMemoryTracking=summary"])["tracking"] == "on", "an option Java reads from the environment is not on the command line"
    assert tr.state(java.format("-XX:NativeMemoryTracking=summary -XX:NativeMemoryTracking=off"), [])["tracking"] == "off", "Java takes the last value"
    assert tr.state(java.format(""), ["OTHER=-XX:NativeMemoryTracking=summary"])["tracking"] == "off", "a variable Java does not read is not counted"
    for unread in ((None, []), (java.format(""), None), ("", []), ("sh -c sleep", [])):
        assert tr.state(*unread)["tracking"] == "unknown", "an engine that cannot be read is unknown, never off"
    assert set(tr.REFUSAL) == {"on", "unknown"}


def test_the_soak_refuses_an_engine_with_tracking_on(monkeypatch, tmp_path, capsys):
    """The soak's driver is called and must stop before it touches the lab. Off is the control: it goes on to the reset."""
    import pytest
    from lab.driver import soak, tracking

    class Reached(Exception):
        pass

    def reset(_engine):
        raise Reached
    monkeypatch.setattr(sys, "argv", ["soak.py", "--hours", "0.01"])
    monkeypatch.setattr(soak.lt, "engine_name", lambda: soak.lt.configure.MAIN_ENGINE)
    monkeypatch.setattr(soak.lt, "LAB", tmp_path)       # no start-script note here: only the engine's own answer decides
    monkeypatch.setattr(soak.lt, "LOGS", tmp_path / "logs")
    monkeypatch.setattr(soak.lt.configure, "connect", lambda: object())
    monkeypatch.setattr(soak.lt, "reset", reset)
    for answer in ("on", "unknown"):
        monkeypatch.setattr(tracking, "engine_tracking", lambda answer=answer: {"tracking": answer, "why": "test"})
        assert soak.main() == 2, f"tracking {answer}: the soak does not start"
        assert "not started" in capsys.readouterr().out
    monkeypatch.setattr(tracking, "engine_tracking", lambda: {"tracking": "off", "why": "test"})
    with pytest.raises(Reached):
        soak.main()   # control: with tracking off the same call goes on to the lab
    (tmp_path / "run").mkdir()
    (tmp_path / "run" / "nmt").write_text("on")
    assert soak.main() == 2, "the start script's note alone also stops it"


def test_the_host_free_memory_sampler_writes_from_the_start(tmp_path):
    import threading
    import time
    from lab.driver import engine_diagnosis as ed
    stop, path = threading.Event(), tmp_path / "host-free.tsv"
    th = ed.host_free_sampler(path, time.monotonic(), stop, every_s=0.05)
    time.sleep(0.3)
    stop.set()
    th.join(timeout=5)
    rows = path.read_text(encoding="utf-8").splitlines()
    assert rows[0] == "elapsed_s\ttime\tfree_gb" and len(rows) >= 3 and rows[1].startswith("0\t"), "the first row is written at once, not after the first wait"
    assert not th.is_alive(), "the sampler stops when asked"
    free = ed.host_free_gb()
    assert free is None or 0 < free < 4096   # None off Windows (CI); a real figure on the lab's host


def test_the_engine_rule_judges_the_heap_and_the_rest_apart():
    """Approved 19 December 2026. Each part has a failing control."""
    from lab.driver import memrule as mr
    xs = [float(x) for x in range(0, 6 * 3600 + 1, 30)]
    steady = [(x, 220.0) for x in xs]
    # the heap's resident size rises 20 MiB as the heap fills (not live data); nothing else moves
    heap = [(x, 100.0 + 20.0 * x / xs[-1]) for x in xs]
    process = [(x, 220.0 + h) for (x, _), (_, h) in zip(steady, heap)]
    assert not mr.judge(process)["flat"], "control: the single rule fails this engine on the heap's resident rise alone"
    ok = mr.judge_engine(process, heap, 59.0, 60.0)
    assert ok["engine_flat"] and ok["outside_heap"]["rise_mib"] == 0.0 and ok["outside_heap"]["limit_mib"] == 11.0
    # part a: live data that grows more than the floor fails, whatever the rest does
    leak = mr.judge_engine(process, heap, 59.0, 62.1)
    assert not leak["heap"]["level"] and not leak["engine_flat"] and leak["heap"]["limit_mib"] == 3.0
    assert mr.judge_live_heap(59.0, 62.0)["level"], "exactly the floor is within it"
    # part b: growth outside the heap is judged against 5% of the outside-heap average, not of the whole process
    grow = [(x, y + 15.0 * x / xs[-1]) for x, y in process]
    out = mr.judge_engine(grow, heap, 59.0, 59.0)
    assert not out["outside_heap"]["flat"] and not out["engine_flat"]
    assert mr.judge(grow, floor_mib=mr.FLOOR_MIB)["limit_mib"] > out["outside_heap"]["limit_mib"], "the limit is smaller than the single rule's"
    # missing readings fail: no forced collection, or no heap reading beside the process figure
    assert not mr.judge_engine(process, heap, None, 60.0)["engine_flat"]
    assert not mr.judge_engine(process, heap, 59.0, None)["engine_flat"]
    assert not mr.judge_engine(process, heap[::2], 59.0, 59.0)["engine_flat"], "half the samples have no heap reading"
    assert not mr.judge_engine(process[:130], heap[:130], 59.0, 59.0)["engine_flat"], "too short to fit is a fail"


def test_the_heap_range_and_resident_size_are_read_from_saved_snapshots():
    import pytest
    from lab.driver import engine_rule_check as rc
    info = (" def new generation   total 157248K, used 8485K [0x00000000e0000000, 0x00000000eaaa0000, 0x00000000eaaa0000)\n"
            " tenured generation   total 349568K, used 56091K [0x00000000eaaa0000, 0x0000000100000000, 0x0000000100000000)\n")
    assert rc.heap_range(info) == (0xE0000000, 0x100000000)
    with pytest.raises(ValueError):
        rc.heap_range("no heap here")   # control: an unread heap is an error, never a range of nothing
    smaps = ("e0000000-e2000000 rw-p 00000000 00:00 0 \nSize: 32768 kB\nRss: 2048 kB\n"
             "eaaa0000-eb000000 rw-p 00000000 00:00 0 \nSize: 5504 kB\nRss: 1024 kB\n"
             "7f0000000000-7f0000100000 rw-p 00000000 00:00 0 \nSize: 1024 kB\nRss: 512 kB\n")
    assert rc.heap_resident_mib(smaps, 0xE0000000, 0x100000000) == 3.0, "both heap regions count; the region outside does not"
    assert rc.interpolate([(0.0, 10.0), (100.0, 20.0), (200.0, 20.0)], [-5.0, 0.0, 50.0, 150.0, 200.0, 250.0]) == [(0.0, 10.0), (50.0, 15.0), (150.0, 20.0), (200.0, 20.0)]


VM_INFO = """Heap address: 0x00000000e0000000, size: 512 MB, Compressed Oops mode: 32-bit
CDS archive(s) mapped at: [0x00007e0e5c000000-0x00007e0e5ca62000-0x00007e0e5ca62000), size 10887168, SharedBaseAddress: 0x00007e0e5c000000
Compressed class space mapped at: 0x00007e0e5d000000-0x00007e0e9d000000, reserved size: 1073741824
Card table byte_map: [0x00007e0e9d7d7000,0x00007e0e9d8d8000] _byte_map_base: 0x00007e0e9d0d7000
CodeHeap 'non-profiled nmethods': size=118880Kb used=12581Kb max_used=12581Kb free=106298Kb
 bounds [0x00007e0ea56a9000, 0x00007e0ea62f9000, 0x00007e0eacac1000]
CodeHeap 'profiled nmethods': size=118876Kb used=26341Kb max_used=27568Kb free=92534Kb
 bounds [0x00007e0e9dac1000, 0x00007e0e9f5d1000, 0x00007e0ea4ed8000]
"""
HEAP_INFO = """7:
 def new generation   total 19648K, used 1024K [0x00000000e0000000, 0x00000000e1550000, 0x00000000eaaa0000)
  eden space 17472K,   5% used [0x00000000e0000000, 0x00000000e0100000, 0x00000000e1110000)
 tenured generation   total 98304K, used 59392K [0x00000000eaaa0000, 0x00000000f0aa0000, 0x0000000100000000)
 Metaspace       used 71262K, committed 71872K, reserved 1114112K
"""


def _regions(extra_mib: float = 0.0, new_region_mib: float = 0.0):
    kb = lambda mib: int(mib * 1024)  # noqa: E731
    r = [(0xe0000000, 0xe1550000, kb(19), kb(19), "[anonymous]"), (0xeaaa0000, 0xf0aa0000, kb(96), kb(96), "[anonymous]"),   # the heap, two regions
         (0x7e0e9dac1000, 0x7e0e9f5d1000, kb(27), kb(27), "[anonymous]"), (0x7e0ea56a9000, 0x7e0ea62f9000, kb(12 + extra_mib), kb(12 + extra_mib), "[anonymous]"),
         (0x7e0e5d000000, 0x7e0e5d800000, kb(8), kb(8), "[anonymous]"), (0x7e0e5502d000, 0x7e0e56500000, kb(20), kb(20), "[anonymous]"),
         (0x7e0e40000000, 0x7e0e40080000, kb(0.5), kb(0.5), "[anonymous]"), (0x5560000000, 0x5560400000, kb(4), kb(4), "[heap]"),
         (0x7f0e70000000, 0x7f0e70a00000, kb(10), 0, "/opt/engine/lib/some.jar")]
    if new_region_mib:
        r.append((0x7e0e30000000, 0x7e0e31000000, kb(new_region_mib), kb(new_region_mib), "[anonymous]"))
    return r


def test_the_engine_regions_are_labelled_at_the_baseline_and_every_region_is_counted_once():
    from lab.driver import engine_regions as er
    heap = er.heap_reading(HEAP_INFO)
    assert (heap["lo"], heap["hi"], heap["maximum_mib"]) == (0xe0000000, 0x100000000, 512.0)
    assert heap["used_mib"] == 59.0 and heap["old_used_mib"] == 58.0 and heap["new_used_mib"] == 1.0
    with pytest.raises(ValueError):
        er.heap_reading("garbage-first heap   total 100K, used 5K")   # another collector: no reading, never a guess
    names = [n for n, _, _ in er.vm_ranges(VM_INFO)]
    assert names == ["code cache, non-profiled nmethods", "code cache, profiled nmethods", "class space", "class data archive", "card table"]
    with pytest.raises(ValueError):
        er.vm_ranges("no ranges here")
    labels = er.baseline_labels(heap, VM_INFO, _regions())
    assert "anonymous at 7e0e5502d000" in [n for n, _, _ in labels], "a large unnamed region gets its own label"
    assert not any("7e0e40000000" in n for n, _, _ in labels), "control: a region under 1 MiB does not"
    got = er.by_label(_regions(), labels)
    assert got[er.HEAP] == {"resident_mib": 115.0, "anon_mib": 115.0, "regions": 2}, "all heap regions are added together"
    assert got["code cache, profiled nmethods"]["anon_mib"] == 27.0 and got["class space"]["anon_mib"] == 8.0
    assert got["C library heap"]["anon_mib"] == 4.0 and got[er.FILES] == {"resident_mib": 10.0, "anon_mib": 0.0, "regions": 1} and got[er.OTHER]["anon_mib"] == 0.5
    assert sum(v["regions"] for v in got.values()) == len(_regions()) and round(sum(v["anon_mib"] for v in got.values()), 2) == 186.5
    later = er.by_label(_regions(new_region_mib=6.0), labels)
    assert later[er.OTHER]["anon_mib"] == 6.5, "a region mapped after the baseline is counted under other anonymous"


def test_the_report_names_the_region_that_grew_outside_the_heap(tmp_path):
    from lab.driver import engine_regions as er
    heap = er.heap_reading(HEAP_INFO)
    labels = er.baseline_labels(heap, VM_INFO, _regions())
    xs = [float(x) for x in range(0, 6 * 3600 + 1, 30)]

    def watch_with(regions_at, second=59.5):
        w = er.EngineWatch("soak", tmp_path)
        w.labels = labels
        w.samples = [{"elapsed_s": x, "labels": er.by_label(regions_at(x), labels)} for x in xs]
        w.first = {"used_mib": 59.0, "maximum_mib": heap["maximum_mib"], "done_at_s": 3700.0}
        w.second = {"used_mib": second, "done_at_s": xs[-1]} if second is not None else None
        process = [(s["elapsed_s"], round(sum(v["anon_mib"] for v in s["labels"].values()), 2)) for s in w.samples]
        return w.verdict(process)

    flat = watch_with(lambda x: _regions())
    assert flat["engine_flat"] and flat["outside_heap"]["rise_mib"] == 0.0 and flat["heap_maximum"]["held"] and flat["outside_heap_grew_most"] == []
    assert flat["window_from_s"] == 3700.0 and flat["outside_heap"]["first_mib"] == 71.5, "the window starts when the baseline reading is done"
    grew = watch_with(lambda x: _regions(extra_mib=12.0 * x / xs[-1]))
    assert not grew["outside_heap"]["flat"] and not grew["engine_flat"]
    assert grew["outside_heap_grew_most"][0]["region"] == "code cache, non-profiled nmethods" and grew["outside_heap_grew_most"][0]["rise_mib"] > 9
    assert len(grew["outside_heap_grew_most"]) == 1, "control: regions that did not grow are not named"
    assert abs(grew["outside_heap_region_rises_add_up_to_mib"] - grew["outside_heap"]["rise_mib"]) < 0.2, "the regions' rises add up to part b's rise"
    # the C library moves 10 MiB from a labelled region to a new one: nothing grew, and the report must not say something did
    def moved(x):
        r = [list(t) for t in _regions(new_region_mib=10.0 * x / xs[-1])]
        big = next(t for t in r if t[0] == 0x7e0e5502d000)
        big[2] = big[3] = int((20 - 10.0 * x / xs[-1]) * 1024)
        return [tuple(t) for t in r]
    same = watch_with(moved)
    assert same["engine_flat"] and same["outside_heap_grew_most"] == []
    assert max(d["rise_mib"] for d in same["outside_heap_by_label_detail"]) > 7, "control: the detail does show the move"
    assert not watch_with(lambda x: _regions(), second=62.1)["engine_flat"], "part a still fails by itself"
    assert not watch_with(lambda x: _regions(), second=None)["engine_flat"], "no second forced collection is a fail"
    none = er.EngineWatch("soak", tmp_path)
    assert not none.verdict([(x, 200.0) for x in xs])["engine_flat"], "no baseline reading is a fail"
    wrong = er.EngineWatch("soak", tmp_path)
    wrong.labels, wrong.samples = labels, [{"elapsed_s": x, "labels": er.by_label(_regions(), labels)} for x in xs]
    wrong.first, wrong.second = {"used_mib": 59.0, "maximum_mib": 1024.0, "done_at_s": 3700.0}, {"used_mib": 59.0}
    assert not wrong.verdict([(x, 186.5) for x in xs])["engine_flat"], "a heap maximum other than 512 MiB is a fail"
    header = (tmp_path / "soak-engine-regions.tsv").read_text(encoding="utf-8").splitlines()[0]
    assert header == "elapsed_s\tregion\tresident_mib\tanon_mib\tregions"


def test_the_engine_verdict_replaces_the_single_figure_for_the_engine_only():
    from lab.driver import memrule as mr
    samples = []
    for i in range(0, 6 * 120 + 1):
        x = i * 30.0
        part = lambda p: {"process": p, "shared": 0.0, "cache": 5.0, "other": 2.0, "usage": p + 7, "docker": p + 7, "limit": 1024.0}  # noqa: E731
        samples.append({"elapsed_s": x, "containers": {"oie": part(300.0 + 30.0 * x / 21600), "ris": part(40.0)}})
    single = mr.verdict(samples, ("oie", "ris"))
    assert not single["engine_flat"] and "oie" in single["growing"], "control: the single rule fails this engine"
    passed = mr.with_engine_rule(single, {"engine_flat": True, "outside_heap": {"rise_mib_per_hour": 0.1}})
    assert passed["engine_flat"] and "oie" not in passed["growing"] and passed["own_services_flat"] == single["own_services_flat"]
    assert passed["by_container"]["ris"] == single["by_container"]["ris"] and passed["ceilings_held"] == single["ceilings_held"], "nothing else changes"
    failed = mr.with_engine_rule(single, {"engine_flat": False, "outside_heap": {"rise_mib_per_hour": 2.0}})
    assert not failed["engine_flat"] and failed["growing"]["oie"] == 2.0
    early = mr.judge_engine([(float(x), 200.0) for x in range(0, 7200, 30)], [(float(x), 100.0) for x in range(0, 7200, 30)], 59.0, 59.0, warm_up_s=600)
    assert early["outside_heap"]["samples"] == 120, "the window never starts before the 1-hour warm-up"


def test_the_soak_engine_keeps_its_java_options_and_tracking_stays_off():
    from lab.driver import tracking
    lab = ROOT / "lab"
    jcmd_file = (lab / "compose.jcmd.yaml").read_text(encoding="utf-8")
    body = "\n".join(ln for ln in jcmd_file.splitlines() if not ln.lstrip().startswith("#"))
    assert "environment" not in body and "VMOPTIONS" not in body and "mem_limit" not in body and "oie-nmt-tmp:/tmp" in body
    base = next(ln for ln in (lab / "compose.yaml").read_text(encoding="utf-8").splitlines() if "VMOPTIONS:" in ln)
    assert base.split("VMOPTIONS:")[1].strip() == "-Xmx512m -Xlog:gc", "the engine's Java options are the ones of 13 December"
    assert tracking.state("java " + base.split("VMOPTIONS:")[1], ["VMOPTIONS=" + base.split("VMOPTIONS:")[1].strip()])["tracking"] == "off"
    nmt = next(ln for ln in (lab / "compose.nmt.yaml").read_text(encoding="utf-8").splitlines() if "VMOPTIONS:" in ln)
    assert tracking.state("java " + nmt.split("VMOPTIONS:")[1], [])["tracking"] == "on", "control: the diagnosis file is still seen as on"


def test_the_soak_wrapper_saves_logs_and_asks_the_guard_before_it_stops_the_lab():
    """On 19 December the wrapper stopped the lab first, so the container logs were lost and the guard was not asked again."""
    lab = ROOT / "lab"
    lines = [ln for ln in (lab / "soak-run.ps1").read_text(encoding="utf-8").splitlines() if not ln.lstrip().startswith("#")]
    at = lambda text: [i for i, ln in enumerate(lines) if text in ln]
    soak, logs, guard = at("'soak.ps1'"), at("'save-logs.ps1'"), at("driver\\tracking.py")
    stops = [i for i in at("'down.ps1'") if "-Wipe" not in lines[i]]
    assert len(soak) == 1 and len(logs) == 1 and len(guard) == 1 and len(stops) == 1
    assert soak[0] < logs[0] < stops[0] and soak[0] < guard[0] < stops[0], "logs and guard come after the soak and before the stop"
    indent = lambda i: len(lines[i]) - len(lines[i].lstrip())
    assert indent(logs[0]) == 0 and indent(guard[0]) == 0 and indent(stops[0]) == 0, "none of the three is skipped when the soak fails"
    body = "\n".join(lines)
    assert "VMOPTIONS" not in body and "mem_limit" not in body and "--memory" not in body, "the wrapper changes no option and no limit"
    saver = (lab / "save-logs.ps1").read_text(encoding="utf-8")
    assert "docker logs" in saver and "docker rm" not in saver and "down" not in saver.replace("lab\\down.ps1", ""), "the saver only reads"
