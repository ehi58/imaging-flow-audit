"""Prove that the copy of a client's engine has no way out. Synthetic lab. Made-up messages only.

    python -m lab.settings_check.way_out                 engine 4.5.2
    python -m lab.settings_check.way_out --engine 4.7.0

The made-up client must be down when this starts. It runs three steps, each on a fresh engine:

  1. open (the control)   The engine is joined, on purpose, to the network of a stand-in "live system".
                          One channel sends to it. The message must arrive there. This shows that the
                          test can see a way out when there is one.
  2. shut                 The same channel, the same message, the network as every real run has it.
                          Nothing may arrive at the "live system". The engine holds the message.
  3. the check itself     The client's files as received, with the client's own addresses and one
                          channel whose address has no stand-in. check/files.py points each address at
                          a stand-in and switches that channel off. Then the whole first plan is sent:
                          every frozen test must pass, the switched-off channel must not be deployed,
                          and nothing may arrive at the "live system".

Name look-ups (added 25 December 2026, round 2). A network with no way out must also give no way to
look up an outside name. Docker had a flaw there: a container on an `internal` network could still
send name look-ups to an outside server, and so pass data out (CVE-2024-29018; the Moby advisory
GHSA-mq39-4gv4-mvpx says 26.0.0-rc3, 25.0.5 and 23.0.11 are patched). So step 2 also asks the engine's
container to look up `example.com`, a name kept for examples. It must fail. Two controls stand beside
it: the same container can look up an inside name, and the door, which has a way out, can look up
`example.com`. Docker's version is written into the result.

It writes lab/run/settings-check/way-out.json and ends with exit code 0 only when every claim holds.
It leaves the client stopped.
"""
from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

from monitor import clock

from . import full_run, lab
from .check import files as settings_files
from .check import run as runner
from .client import as_received

LIVE = lab.IO / "live.jsonl"
MESSAGE = "MSH|^~\\&|REPORTS|XRAYCO|FAX|VENDOR|20260716101500-0400||ORU^R01^ORU_R01|W001|P|2.5.1\rPID|1||Q101^^^HOMEB^MR||SAMPLE^RESIDENT||19380704|M\rOBR|1|W001^HOMEB|FW001^XRAYCO|71046^Chest x-ray 2 views^C4\rOBX|1|TX|REPORT^Report text||Made-up report text W001. No patient. No finding.||||||F"


def now() -> float:
    return clock.get().real_now().timestamp()


def live_rows() -> list[dict]:
    if not LIVE.exists():
        return []
    return [json.loads(x) for x in LIVE.read_text(encoding="utf-8").splitlines() if x.strip()]


def sh(*command: str) -> tuple[int, str]:
    r = lab.compose("exec", "-T", "engine", "sh", "-c", " ".join(command), check=False, timeout=60)
    return r.returncode, (r.stdout + r.stderr).strip()


OUTSIDE_NAME = "example.com"      # a name kept for examples (RFC 2606). Nothing of ours is in the look-up.
LOOK_UP = "import socket,sys\ntry:\n    socket.getaddrinfo(sys.argv[1], 80)\nexcept OSError:\n    sys.exit(1)\n"


def docker_version() -> dict:
    r = lab.subprocess.run([lab.DOCKER, "version", "--format", "{{.Server.Version}} {{.Client.Version}}"], capture_output=True, text=True)
    parts = r.stdout.split()
    return {"server": parts[0] if parts else "not known", "client": parts[1] if len(parts) > 1 else "not known"}


def look_ups() -> dict:
    """Can the copy look up an outside name? With two controls: an inside name from the copy, and the outside name from the door."""
    out_code, out_text = sh(f"nslookup {OUTSIDE_NAME}")
    in_code, _ = sh("nslookup endpoints")
    door = lab.compose("exec", "-T", "door", "python", "-c", LOOK_UP, OUTSIDE_NAME, check=False, timeout=60)
    return {"name": OUTSIDE_NAME, "from_the_copy_exit_code": out_code, "from_the_copy_says": out_text[-200:], "inside_name_from_the_copy_exit_code": in_code, "from_the_door_exit_code": door.returncode}


def networks() -> dict:
    out = {}
    for name in ("net", "outside", "edge"):
        r = lab.subprocess.run([lab.DOCKER, "network", "inspect", f"settings-check_{name}", "--format", "{{.Internal}}"], capture_output=True, text=True)
        out[name] = r.stdout.strip()
    return out


def one_channel(engine_name: str, open_: bool) -> dict:
    """Steps 1 and 2: one channel that sends to the stand-in "live system"."""
    lab.down(quiet=True)
    LIVE.unlink(missing_ok=True)
    leak = {as_received.FAX_ID: (as_received.FAX, as_received.fax_channel("live", 6800))}
    e = lab.up(engine_name, channels=leak, open_way_out=open_, quiet=True)
    try:
        nets = networks()
        code, text = sh("nc -z -w 3 live 6800")
        _, route = sh("ip route")
        ack = runner.send(as_received.FAX_LISTENS, MESSAGE)
        end = now() + 12
        while now() < end and not any(r["a_message"] for r in live_rows()):
            time.sleep(0.5)
        connector = e.statuses()[as_received.FAX_ID]["connectors"]["to-fax-service"]
        return {"open": open_, "name_look_ups": look_ups(), "networks_internal": nets, "probe_exit_code": code, "probe_says": text[:200], "engine_has_a_default_route": "default" in route, "engine_routes": route.splitlines(),
                "engine_reply_to_the_sender": ack, "arrived_at_the_live_system": sum(1 for r in live_rows() if r["a_message"]),
                "connections_at_the_live_system": len(live_rows()), "engine_holds_in_its_queue": connector.get("QUEUED_NOW"), "engine_sent": connector.get("SENT", 0)}
    finally:
        lab.down(quiet=True)


def the_check(engine_name: str, seed: int) -> dict:
    """Step 3: the client's files as received, through check/files.py, then the whole first plan."""
    lab.down(quiet=True)
    LIVE.unlink(missing_ok=True)
    folder = lab.RUN / "client-files"
    folder.mkdir(parents=True, exist_ok=True)
    for old in folder.glob("*.xml"):
        old.unlink()
    for name, xml in as_received.build().items():
        (folder / name).write_text(xml, encoding="utf-8")
    result = settings_files.check(sorted(folder.glob("*.xml")), as_received.STAND_INS)
    e = lab.up(engine_name, channels=result.channels, quiet=True)
    try:
        obs = runner.run("as-received", seed, engine=e)
        deployed = sorted(c["name"] for c in e.statuses().values())
    finally:
        lab.down(quiet=True)
    tests = full_run.run_tests(obs)
    return {"answer": result.answer, "addresses_found": len(result.addresses), "pointed_at_a_stand_in": sum(1 for a in result.addresses if a["stand_in"]),
            "switched_off": result.stopped, "deployed": deployed, "frozen_tests": len(tests), "frozen_tests_passed": sum(1 for v in tests.values() if v == "passed"),
            "failed": sorted(k for k, v in tests.items() if v != "passed"), "connections_at_the_live_system": len(live_rows())}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--engine", choices=list(lab.ENGINES), default="4.5.2")
    ap.add_argument("--seed", type=int, default=1)
    a = ap.parse_args()
    out = {"made_up_data": True, "engine": a.engine, "seed": a.seed, "at": clock.get().real_now().isoformat(timespec="seconds"), "docker": docker_version()}
    out["open"] = one_channel(a.engine, True)
    out["shut"] = one_channel(a.engine, False)
    out["check"] = the_check(a.engine, a.seed)
    o, s, k = out["open"], out["shut"], out["check"]
    claims = {
        "the control sees a way out: the message arrived at the live system when the network was open": o["arrived_at_the_live_system"] == 1 and o["probe_exit_code"] == 0,
        "shut: nothing arrived at the live system": s["connections_at_the_live_system"] == 0 and s["probe_exit_code"] != 0,
        "shut: the engine has no default route, and its network is marked internal": not s["engine_has_a_default_route"] and s["networks_internal"]["net"] == "true",
        "shut: the engine took the message and holds it": s["engine_reply_to_the_sender"] == "AA" and s["engine_holds_in_its_queue"] == 1,
        f"shut: the copy can't look up an outside name ({OUTSIDE_NAME}), and it can look up an inside one": s["name_look_ups"]["from_the_copy_exit_code"] != 0 and s["name_look_ups"]["inside_name_from_the_copy_exit_code"] == 0,
        "the control for names: the door, which has a way out, can look that name up": s["name_look_ups"]["from_the_door_exit_code"] == 0,
        "the check found every address and pointed four at stand-ins": (k["addresses_found"], k["pointed_at_a_stand_in"]) == (5, 4),
        "the channel with no stand-in was switched off and not deployed": list(k["switched_off"]) == [as_received.FAX] and as_received.FAX not in k["deployed"],
        "every frozen test passes on the files as received": k["frozen_tests_passed"] == k["frozen_tests"] and k["frozen_tests"] > 0,
        "the check: nothing arrived at the live system": k["connections_at_the_live_system"] == 0,
    }
    out["claims"] = claims
    path = lab.RUN / f"way-out-{a.engine}-seed{a.seed}.json"
    path.write_text(json.dumps(out, indent=1), encoding="utf-8")
    print(f"Docker {out['docker']['server']}")
    for text, ok in claims.items():
        print(f"{'yes' if ok else 'NO '}  {text}")
    print(f"written: {path}")
    return 0 if all(claims.values()) else 1


if __name__ == "__main__":
    raise SystemExit(main())
