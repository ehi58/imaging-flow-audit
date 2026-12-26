"""The whole settings check on the made-up client, one channel set after another. Synthetic lab.

    python -m lab.settings_check.full_run --seed 1            every set, on engine 4.5.2
    python -m lab.settings_check.full_run --seed 1 --only clean,wrong-1
    python -m lab.settings_check.full_run --seed 1 --engine 4.7.0 --only clean,corrected

The made-up client must be down when this starts. Every set gets a fresh engine with
an empty database: start, load the set's channels, send the plan (check/run.py), run
the frozen tests on the observation, stop and delete the data. One result file per
set: lab/run/settings-check/results/<engine>/seed<n>/<set>.json. It leaves the
client stopped.

(Why a fresh engine each time: on 25 December 2026, removing a channel that held
stored messages from the running 4.5.2 engine hung. Its DROP TABLE waited on one of
the engine's own idle database sessions. A copy that starts empty needs no removal.)

The sets:
    clean            the client's channels as they should be: the control
    wrong-1 .. 8     one wrong setting each
    look-alike-A, B  two settings that look odd and are right
    all              the eight wrong settings and the two look-alikes together
    all-but-1 .. 8   "all" with one setting corrected
    first-try        the obvious fix for setting 1, alone: read the new place only
    all-first-try    "all" with that first try
    corrected        all eight corrected; the two look-alikes stay
    sealed-1 .. 8    one different version of each wrong setting, written by a separate AI agent that had not seen the tests

It plants and runs. It does not judge: truth/score.py does that.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
import time
import xml.etree.ElementTree as ET
from pathlib import Path

from monitor import clock

from . import lab
from .check import compare, plan2, run as runner
from .client import channels as client
from .truth import planted

HERE = Path(__file__).resolve().parent
RESULTS = lab.RUN / "results"


def now() -> float:
    """The PC's time, in seconds, from the lab's one clock (time rule T2)."""
    return clock.get().real_now().timestamp()


def all_sets() -> dict[str, dict]:
    w, look = planted.WRONG, planted.merged(*(x["change"] for x in planted.LOOK_ALIKES.values()))
    out: dict[str, dict] = {"clean": {}}
    for k in w:
        out[f"wrong-{k}"] = w[k]["change"]
    for name, x in planted.LOOK_ALIKES.items():
        out[f"look-alike-{name}"] = x["change"]
    out["all"] = planted.merged(*(w[k]["change"] for k in w), look)
    for k in w:
        out[f"all-but-{k}"] = planted.merged(*(w[j]["change"] for j in w if j != k), look)
    out["first-try"] = planted.FIRST_TRY
    out["all-first-try"] = planted.merged(*(w[j]["change"] for j in w if j != 1), planted.FIRST_TRY, look)
    out["corrected"] = look
    try:
        from .truth import sealed
    except ImportError:
        return out
    for k, x in sealed.SEALED.items():
        out[f"sealed-{k}"] = x["change"]
    return out


def run_tests(obs: Path, folder: str = "tests", only: list[str] | None = None) -> dict[str, str]:
    """Run the frozen tests on one observation. Test name -> "passed", or the first line of why it failed.

    `folder` "tests_added" runs the tests added on 25 December 2026 on the observation of the added plan.
    """
    with tempfile.TemporaryDirectory() as tmp:
        report = Path(tmp) / "junit.xml"
        pick = ["-k", " or ".join(only)] if only else []
        subprocess.run([sys.executable, "-m", "pytest", str(HERE / folder), "-q", "-p", "no:cacheprovider", "--junitxml", str(report), *pick],
                       capture_output=True, text=True, env={**os.environ, "SC_OBS": str(obs)}, cwd=str(lab.ROOT), timeout=300)
        out = {}
        for case in ET.parse(report).getroot().iter("testcase"):
            bad = case.find("failure") if case.find("failure") is not None else case.find("error")
            skipped = case.find("skipped") is not None
            out[case.get("name")] = "skipped" if skipped else "passed" if bad is None else (bad.get("message") or "failed").splitlines()[0][:600]
    if not out or any(v == "skipped" for v in out.values()):
        raise SystemExit(f"the tests did not run on {obs}")
    return out


def with_second_try(label: str, settings: dict, seed: int, engine_name: str, *, results: Path | None = None, tag: str = "") -> dict:
    """One set. A test that fails is run a second time by itself, on a fresh engine. A fault is reported only when it fails twice.

    Both results stay in the result file: `first_try` and `second_try`. `failed` holds what failed both times.
    `failed_once` holds what failed the first time and passed the second: it is written down and not reported as a fault.
    A run whose queues were not empty at the time limit says "not finished". Its tests get a second try as well.
    """
    first = one(label, settings, seed, engine_name, results=results, tag=tag)
    if not first["failed"] and not first["added_failed"] and first["finished"] and first["added_finished"]:
        return {**first, "tries": 1}
    second = one(label, settings, seed, engine_name, results=results, tag=f"{tag}-second-try",
                 only=(first["failed"], first["added_failed"]) if first["failed"] or first["added_failed"] else None)   # not finished, nothing failed: every test again
    keep = ("failed", "added_failed", "finished", "added_finished", "queues", "added_queues", "seconds")
    out = {**first, "tries": 2, "first_try": {k: first[k] for k in keep} | {"why": {n: first["tests"][n] for n in first["failed"]} | {n: first["added_tests"][n] for n in first["added_failed"]}},
           "second_try": {k: second[k] for k in keep} | {"why": {n: second["tests"][n] for n in second["failed"]} | {n: second["added_tests"][n] for n in second["added_failed"]}}}
    out["failed"] = sorted(set(first["failed"]) & set(second["failed"]))
    out["added_failed"] = sorted(set(first["added_failed"]) & set(second["added_failed"]))
    out["failed_once"] = sorted((set(first["failed"]) - set(second["failed"])) | (set(first["added_failed"]) - set(second["added_failed"])))
    out["finished"] = first["finished"] or second["finished"]
    out["added_finished"] = first["added_finished"] or second["added_finished"]
    folder = (results or RESULTS) / first["engine"] / f"seed{seed}"
    (folder / f"{label}{tag}.json").write_text(json.dumps(out, indent=1), encoding="utf-8")
    return out


def one(label: str, settings: dict, seed: int, engine_name: str, *, results: Path | None = None, tag: str = "", only: tuple[list[str], list[str]] | None = None) -> dict:
    """One set on a fresh engine. `results` and `tag` keep a repeated run apart from the run of record."""
    t0 = now()
    lab.down(quiet=True)
    # Rule 8 holds for every start: 8 GB free, or no run. Windows takes a moment to get memory back from the
    # engine that just stopped, so wait up to a minute for it. lab.up still refuses under 8 GB.
    waited = now()
    while lab.free_gb() < lab.MIN_FREE_GB + 0.3 and now() - waited < 60:
        time.sleep(5)
    try:
        engine = lab.up(engine_name, settings=settings, quiet=True)
        version = engine.version()
        obs_path = runner.run(f"{label}{tag}", seed, engine=engine)
        # The added plan goes through the same engine afterwards. The first observation is already written.
        added_path = runner.run(f"{label}{tag}-added", seed, engine=engine, plan=plan2.build(seed))
    finally:
        lab.down(quiet=True)
    # `only`: a second try runs just the tests that failed the first time, each by itself.
    tests = run_tests(obs_path, only=only[0] if only else None) if only is None or only[0] else {}
    added = run_tests(added_path, "tests_added", only=only[1] if only else None) if only is None or only[1] else {}
    obs = json.loads(obs_path.read_text(encoding="utf-8"))
    added_obs = json.loads(added_path.read_text(encoding="utf-8"))
    found = compare.compare(obs)
    result = {"set": label, "seed": seed, "engine": version, "made_up_data": True, "settings_changed": settings,
              "tests": tests, "failed": sorted(n for n, v in tests.items() if v != "passed"), "problems": found,
              "added_tests": added, "added_failed": sorted(n for n, v in added.items() if v != "passed"),
              "finished": obs["finished"], "queues": obs["queues"], "added_finished": added_obs["finished"], "added_queues": added_obs["queues"],
              "sent": {r["id"]: {k: r[k] for k in ("kind", "refuse", "behind", "cut", "website", "version", "home")} | {"status": r["expect"].get("status", "")} for r in obs["sent"]},
              "seconds": round(now() - t0, 1)}
    folder = (results or RESULTS) / version / f"seed{seed}"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{label}{tag}.json").write_text(json.dumps(result, indent=1), encoding="utf-8")
    return result


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--seed", type=int, required=True)
    ap.add_argument("--only", default="", help="set names, separated by commas")
    ap.add_argument("--engine", choices=list(lab.ENGINES), default="4.5.2")
    a = ap.parse_args()
    sets = all_sets()
    names = [n.strip() for n in a.only.split(",") if n.strip()] or list(sets)
    print(f"engine {a.engine}, seed {a.seed}, {len(names)} channel sets, a fresh engine for each", flush=True)
    for name in names:
        r = with_second_try(name, sets[name], a.seed, a.engine)
        state = "" if r["finished"] and r["added_finished"] else "NOT FINISHED: something still waited in the engine at the time limit.  "
        once = f"  failed once, passed the second time (no fault): {'; '.join(r['failed_once'])}" if r.get("failed_once") else ""
        print(f"{name:16} {len(r['tests']) - len(r['failed']):2} of {len(r['tests'])} frozen tests pass, {len(r['added_tests']) - len(r['added_failed'])} of {len(r['added_tests'])} added   "
              f"{r['tries']} {'try' if r['tries'] == 1 else 'tries'}   {r['seconds']:5.1f} s   {state}{'; '.join(r['failed'])[:160]} | {'; '.join(r['added_failed'])[:200]}{once}", flush=True)


if __name__ == "__main__":
    main()
