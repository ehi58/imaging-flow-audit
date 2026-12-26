"""Start, stop and load the made-up client of the sample settings check. Synthetic lab.

    python -m lab.settings_check.lab up              engine 4.5.2, then the client's channels as they should be
    python -m lab.settings_check.lab up --engine 4.7.0
    python -m lab.settings_check.lab down            stop it, and delete its data (it holds made-up messages only)

It checks free memory first (rule 8: 8 GB), writes generated passwords to
lab/run/settings-check/.env (gitignored, never printed), and makes sure the
engine's default admin login does not work. Every port binds to 127.0.0.1.

After every import it reads each channel back and compares it with what it sent,
as the lab does (lab/engine/configure.py). An import that answers 200 proves nothing.
"""
from __future__ import annotations

import argparse
import ctypes
import json
import secrets
import shutil
import subprocess
import sys
import time
import xml.etree.ElementTree as ET
from pathlib import Path
from xml.sax.saxutils import escape

HERE = Path(__file__).resolve().parent
LAB = HERE.parent
ROOT = LAB.parent
if str(LAB / "engine") not in sys.path:
    sys.path.insert(0, str(LAB / "engine"))

import configure as lab_engine  # noqa: E402  (lab/engine/configure.py; read, never changed)

RUN = LAB / "run" / "settings-check"
ENV_FILE = RUN / ".env"
IO = RUN / "io"
ENGINE_FILE = RUN / "engine"
OPEN_FILE = RUN / "open"        # it exists only while the control of the "no way out" test runs (way_out.py)
DOCKER = shutil.which("docker") or r"C:\Program Files\Docker\Docker\resources\bin\docker.exe"
ENGINES = {"4.5.2": [], "4.7.0": ["compose.oie-4.7.0.yaml"]}
API = lab_engine.API
MIN_FREE_GB = 8


def free_gb() -> float:
    class Status(ctypes.Structure):
        _fields_ = [("length", ctypes.c_ulong), ("load", ctypes.c_ulong), ("total", ctypes.c_ulonglong), ("avail", ctypes.c_ulonglong),
                    ("a", ctypes.c_ulonglong), ("b", ctypes.c_ulonglong), ("c", ctypes.c_ulonglong), ("d", ctypes.c_ulonglong), ("e", ctypes.c_ulonglong)]
    s = Status()
    s.length = ctypes.sizeof(Status)
    ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(s))
    return round(s.avail / 2**30, 1)


def env() -> dict[str, str]:
    out = {}
    for line in ENV_FILE.read_text(encoding="utf-8").splitlines():
        if "=" in line and not line.startswith("#"):
            k, v = line.split("=", 1)
            out[k] = v
    return out


def write_env() -> None:
    RUN.mkdir(parents=True, exist_ok=True)
    IO.mkdir(parents=True, exist_ok=True)
    if ENV_FILE.exists():
        return
    names = ("SC_DB_PASSWORD", "SC_ADMIN_PASSWORD", "SC_KEYSTORE_STOREPASS", "SC_KEYSTORE_KEYPASS")
    lines = ["# Written by lab/settings_check/lab.py. Lab secrets. Gitignored. Never commit or print this file."]
    lines += [f"{n}={secrets.token_urlsafe(24).replace('-', 'x').replace('_', 'y')}" for n in names]
    ENV_FILE.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("wrote lab/run/settings-check/.env with 4 new secrets (not shown)")


def active_engine() -> str:
    return ENGINE_FILE.read_text(encoding="utf-8").strip() if ENGINE_FILE.exists() else "4.5.2"


def compose(*args: str, engine: str | None = None, check: bool = True, timeout: int = 600) -> subprocess.CompletedProcess:
    files = ["-f", str(HERE / "compose.yaml")]
    for extra in ENGINES[engine or active_engine()]:
        files += ["-f", str(HERE / extra)]
    if OPEN_FILE.exists():
        files += ["-f", str(HERE / "compose.open.yaml")]
    return subprocess.run([DOCKER, "compose", *files, "--env-file", str(ENV_FILE), *args], capture_output=True, text=True, encoding="utf-8", errors="replace", check=check, timeout=timeout)


def connect() -> lab_engine.Engine:
    e = lab_engine.Engine()
    e.wait()
    if not e.login("admin", env()["SC_ADMIN_PASSWORD"]):
        raise SystemExit("could not log in to the engine with the generated password; run lab.py down, then up")
    return e


def channel_ids(e: lab_engine.Engine) -> list[str]:
    r = e.s.get(f"{API}/channels", headers={"Accept": "application/xml"}, timeout=30)
    r.raise_for_status()
    return [c.findtext("id") for c in ET.fromstring(r.text).findall("channel")]


def remove_all_channels(e: lab_engine.Engine) -> None:
    """Take every channel off the engine, with its stored messages. The engine holds made-up messages only."""
    ids = channel_ids(e)
    if not ids:
        return
    body = "<set>" + "".join(f"<string>{i}</string>" for i in ids) + "</set>"
    r = e.s.post(f"{API}/channels/_undeploy?returnErrors=true", data=body, headers={"Content-Type": "application/xml"}, timeout=120)
    if r.status_code not in (200, 204):
        raise SystemExit(f"undeploy failed: HTTP {r.status_code} {r.text[:300]}")
    for cid in ids:
        r = e.s.delete(f"{API}/channels/{cid}", timeout=60)
        if r.status_code not in (200, 204):
            raise SystemExit(f"could not remove channel {cid}: HTTP {r.status_code} {r.text[:300]}")
    left = channel_ids(e)
    if left:
        raise SystemExit(f"channels are still on the engine after the removal: {left}")


def set_pruner(e: lab_engine.Engine, on: bool) -> dict[str, str]:
    props = e.pruner_properties()
    props["enabled"] = "true" if on else "false"
    props["archiveEnabled"] = "false"
    props.setdefault("pruningBlockSize", "1000")
    body = "<properties>" + "".join(f'<property name="{escape(k)}">{escape(v)}</property>' for k, v in props.items()) + "</properties>"
    r = e.s.put(f"{API}/extensions/Data%20Pruner/properties", data=body.encode(), headers={"Content-Type": "application/xml"}, timeout=30)
    if r.status_code not in (200, 204):
        raise SystemExit(f"could not set the data pruner: HTTP {r.status_code} {r.text[:300]}")
    return e.pruner_properties()


def is_enabled(xml: str) -> bool:
    return ET.fromstring(xml).findtext("exportData/metadata/enabled") != "false"


def load(e: lab_engine.Engine, chans: dict[str, tuple[str, str]], *, pruner_on: bool) -> None:
    """Replace the engine's channels with this set: remove, import, read back, deploy, and check that each one started."""
    remove_all_channels(e)
    for cid, (name, xml) in chans.items():
        e.put_channel(cid, xml)
        problems = lab_engine.import_problems(xml, e.export(cid))
        if problems:
            raise SystemExit(f"channel {name}: the engine answered the import but did not store the channel as sent. " + "; ".join(problems))
    enabled = {cid: v for cid, v in chans.items() if is_enabled(v[1])}
    e.deploy(list(enabled))
    end = time.monotonic() + 90
    waiting = ["not checked"]
    while time.monotonic() < end:
        waiting = lab_engine.not_started(e.statuses(), enabled)
        if not waiting:
            break
        time.sleep(1)
    if waiting:
        raise SystemExit("after the deploy, not everything is deployed and started: " + "; ".join(waiting))
    set_pruner(e, pruner_on)
    e.clear_statistics()


def up(engine: str, *, settings: dict | None = None, skip_memory_check: bool = False, quiet: bool = False, channels: dict | None = None, open_way_out: bool = False) -> lab_engine.Engine:
    """Start the made-up client and load its channels: as they should be, or with `settings` changed. Returns the logged-in engine.

    `channels` loads that set instead (id -> (name, XML)), such as the one check/files.py made from a client's files.
    `open_way_out` is for the control of way_out.py only: the engine can then reach the stand-in "live system".
    """
    from .client import channels as client

    say = (lambda *a: None) if quiet else print
    free = free_gb()
    say(f"free memory: {free} GB. The lab needs {MIN_FREE_GB} GB free. Close Chrome and Brave before a run.")
    if free < MIN_FREE_GB and not skip_memory_check:
        raise SystemExit(f"less than {MIN_FREE_GB} GB free ({free} GB). Stopped.")
    write_env()
    OPEN_FILE.write_text("the control of way_out.py", encoding="utf-8") if open_way_out else OPEN_FILE.unlink(missing_ok=True)
    (IO / "control.json").write_text(json.dumps({"run": "", "refuse": {}, "down": [], "serial": 0}), encoding="utf-8")
    ENGINE_FILE.write_text(engine, encoding="utf-8")
    say(f"starting the made-up client with engine {engine} (ports on 127.0.0.1 only)...")
    r = compose("up", "-d", "--quiet-pull", "--pull", "never", engine=engine, check=False)
    if r.returncode != 0:
        raise SystemExit("docker compose up failed:\n" + r.stderr[-1500:])
    e = lab_engine.Engine()
    e.wait()
    say(f"the engine's API reports version {e.version()}")
    say("engine admin password:", e.secure_admin(env()["SC_ADMIN_PASSWORD"]))
    load(e, channels if channels is not None else client.build(settings), pruner_on={**client.SETTINGS, **(settings or {})}["pruner_on"])
    for cid, ch in e.statuses().items():
        say(f"channel {ch['name']}: imported and read back, deployed, {ch['state']}")
    say("the made-up client is up. Stop it with: python -m lab.settings_check.lab down")
    return e


def down(*, quiet: bool = False) -> None:
    if not ENV_FILE.exists():
        write_env()
    r = compose("down", "--volumes", "--remove-orphans", check=False)
    if r.returncode != 0:
        raise SystemExit("docker compose down failed:\n" + r.stderr[-1500:])
    ENGINE_FILE.unlink(missing_ok=True)
    OPEN_FILE.unlink(missing_ok=True)
    if not quiet:
        print("the made-up client is stopped, and its data volumes are deleted.")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("what", choices=["up", "down"])
    ap.add_argument("--engine", choices=list(ENGINES), default="4.5.2")
    ap.add_argument("--skip-memory-check", action="store_true")
    a = ap.parse_args()
    up(a.engine, skip_memory_check=a.skip_memory_check) if a.what == "up" else down()
    return None


if __name__ == "__main__":
    main()
