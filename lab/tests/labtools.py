"""Helpers for the lab's connection tests. They talk to the running lab on 127.0.0.1."""
from __future__ import annotations

import json
import os
import shutil
import ssl
import statistics
import subprocess
import sys
import threading
import time
from pathlib import Path

LAB = Path(__file__).resolve().parents[1]
ROOT = LAB.parent
for p in (str(ROOT), str(LAB / "engine")):
    if p not in sys.path:
        sys.path.insert(0, p)

import configure  # noqa: E402  (lab/engine/configure.py)

CERTS = LAB / "certs"
CLOCK_FILE = LAB / "run" / "clock.json"
INBOX_REJECT_FILE = LAB / "run" / "inbox-reject.json"
LOGS = LAB / "logs"
GATEWAY = "https://127.0.0.1:8088"
DOCKER = shutil.which("docker") or r"C:\Program Files\Docker\Docker\resources\bin\docker.exe"
COPY_CHANNELS = (configure.ORDERS, configure.RESULTS, configure.OUTCOMES)   # the channels that carry message copies; Stats is counted apart
CLIENT_TABLES = "messages, duplicates, notes, engine_stats"


def env() -> dict[str, str]:
    return configure.env()


def engine_name() -> str:
    return configure.active_engine()


def compose_cmd() -> list[str]:
    files = ["-f", str(LAB / "compose.yaml")]
    for extra in configure.ENGINES[engine_name()]["compose"]:
        files += ["-f", str(LAB / extra)]
    return [DOCKER, "compose", *files, "--env-file", str(LAB / ".env")]


def compose(*args: str, extra_env: dict[str, str] | None = None, check: bool = True, timeout: int = 180) -> subprocess.CompletedProcess:
    return subprocess.run(compose_cmd() + list(args), capture_output=True, text=True, encoding="utf-8", errors="replace", check=check, timeout=timeout, env={**os.environ, **(extra_env or {})})


def admin_sql(db: str, sql: str) -> str:
    """Run SQL as the lab's database admin, inside the Postgres container. For set-up and counting only."""
    return compose("exec", "-T", "postgres", "psql", "-U", "labadmin", "-d", db, "-At", "-v", "ON_ERROR_STOP=1", "-c", sql).stdout.strip()


def role_sql(role: str, password: str, sql: str, *, client: str | None = None) -> subprocess.CompletedProcess:
    """Run SQL as a lab role, over the network with its password, from the listener's container.

    The password travels in this process's environment, never on a command line.
    With `client`, the statement runs in a transaction that names that client first, as the listener does.
    """
    code = ("import os,psycopg,sys\n"
            "with psycopg.connect(autocommit=True, connect_timeout=5) as c:\n"
            "    with c.transaction():\n"
            "        if sys.argv[2]:\n"
            "            c.execute(\"SELECT set_config('monitor.client_id', %s, true)\", (sys.argv[2],))\n"
            "        cur = c.execute(sys.argv[1])\n"
            "        print(cur.fetchall() if cur.description else cur.rowcount)\n")
    return compose("exec", "-T", "-e", "PGHOST=postgres", "-e", "PGDATABASE=monitor", "-e", f"PGUSER={role}", "-e", "PGPASSWORD", "monitor-listener", "python", "-c", code, sql, client or "",
                   extra_env={"PGPASSWORD": password}, check=False)


def client_tls(client: str | None = "a") -> ssl.SSLContext:
    """A TLS client that trusts the lab CA. `client` is "a", "b" or None for no client certificate."""
    ctx = ssl.create_default_context(cafile=str(CERTS / "ca.crt"))
    ctx.minimum_version = ssl.TLSVersion.TLSv1_2
    if client:
        ctx.load_cert_chain(str(CERTS / f"client-{client}.crt"), str(CERTS / f"client-{client}.key"))
    return ctx


def monitor_copy_sent(statuses: dict) -> int:
    """How many message copies and forwarded replies the engine says it delivered to the monitor."""
    return sum(statuses[c]["connectors"].get("copy-to-monitor", {}).get("SENT", 0) for c in COPY_CHANNELS if c in statuses)


def queued_now(statuses: dict) -> int:
    return sum(c["QUEUED_NOW"] for ch in statuses.values() for c in ch["connectors"].values())


def wait_drained(engine, *, expect_sent: int | None = None, timeout: float = 90.0) -> dict:
    """Wait until the engine's queues are empty (and, if given, the monitor copies reach a count)."""
    end = time.monotonic() + timeout
    st = engine.statuses()
    while time.monotonic() < end:
        st = engine.statuses()
        if queued_now(st) == 0 and (expect_sent is None or monitor_copy_sent(st) >= expect_sent):
            time.sleep(1.5)  # let a reply that is still on its way through Outcomes land
            st2 = engine.statuses()
            if queued_now(st2) == 0 and monitor_copy_sent(st2) == monitor_copy_sent(st):
                return st2
        time.sleep(0.5)
    return st


def orthanc(method: str, path: str, **kw):
    import requests

    return requests.request(method, "http://127.0.0.1:8042" + path, auth=("lab", env()["ORTHANC_PASSWORD"]), timeout=60, **kw)


def inbox_rejects(control_ids: list[str] | None, code: str = "AE") -> None:
    """The lab's fault switch for the facility inbox. A list of result control IDs to reject, or None to reject nothing."""
    if control_ids:
        INBOX_REJECT_FILE.write_text(json.dumps({"control_ids": list(control_ids), "code": code}), encoding="utf-8")
    else:
        INBOX_REJECT_FILE.unlink(missing_ok=True)


def reject_mode() -> str:
    """The lab mode the engine was loaded with last: "move-on" (the default) or "block"."""
    return configure.REJECT_FILE.read_text(encoding="utf-8").strip() if configure.REJECT_FILE.exists() else configure.DEFAULT_ON_REJECT


def reset(engine) -> None:
    """Empty the monitor's tables, the RIS orders, the worklist and the PACS, and zero the engine's counts. Lab data only.

    The engine's stored messages stay. The engine's data pruner removes them
    after its keep period. The lab never calls "remove all messages".
    """
    inbox_rejects(None)
    if reject_mode() != configure.DEFAULT_ON_REJECT:
        raise RuntimeError("the engine is in the block mode; a test left it there. Run lab\\up.ps1 again")
    if configure.PARTS_FILE.exists() and configure.PARTS_FILE.read_text(encoding="utf-8").strip() == "without":
        raise RuntimeError("the engine was loaded without the monitor parts, for the engine growth test. Run lab\\down.ps1 -Wipe, then lab\\up.ps1")
    if queued_now(engine.statuses()) != 0:
        raise RuntimeError("the engine still has queued messages from an earlier run")
    engine.clear_statistics()
    admin_sql("monitor", f"TRUNCATE {CLIENT_TABLES} RESTART IDENTITY")
    admin_sql("ris", "TRUNCATE orders")
    compose("exec", "-T", "ris", "sh", "-c", "rm -f /worklists/*.wl")
    for study in orthanc("GET", "/studies").json():
        orthanc("DELETE", f"/studies/{study}")
    end = time.monotonic() + 60
    while time.monotonic() < end:
        st = engine.statuses()
        if len(st) == 4 and all(c["state"] == "STARTED" for c in st.values()) and monitor_copy_sent(st) == 0 and queued_now(st) == 0:
            return
        time.sleep(1)
    raise RuntimeError("the engine did not come back clean after a reset")


def kill_engine_process() -> str:
    """Kill the engine's Java process inside its container, as a crash would. The container is not stopped by Docker."""
    # By process name, not command line: the shell that runs this has the word in its own command line.
    script = 'n=0; for p in /proc/[0-9]*; do if [ "$(cat $p/comm 2>/dev/null)" = java ]; then kill -9 ${p#/proc/} && n=$((n+1)); fi; done; echo killed $n'
    return compose("exec", "-T", "oie", "sh", "-c", script, check=False).stdout.strip()


def container_state(service: str) -> dict:
    r = subprocess.run([DOCKER, "inspect", "-f", "{{.State.Status}}|{{.RestartCount}}|{{.State.StartedAt}}|{{if .State.Health}}{{.State.Health.Status}}{{end}}", f"imaging-lab-{service}-1"],
                       capture_output=True, text=True, timeout=30)
    status, restarts, started, health = (r.stdout.strip().split("|") + ["", "", "", ""])[:4]
    return {"status": status, "restarts": int(restarts or 0), "started": started, "health": health}


def db_size(db: str) -> int:
    return int(admin_sql("postgres", f"SELECT pg_database_size('{db}')"))


def engine_db() -> str:
    return {"oie-4.7.0": "oie47", "oie-4.5.2": "oie452", "mirth-3.12.0": "mirth312"}[engine_name()]


def summary(seconds: list[float]) -> dict:
    """Median and 95th percentile, in milliseconds."""
    s = sorted(seconds)
    if not s:
        return {"n": 0}
    p95 = s[min(len(s) - 1, max(0, round(0.95 * len(s) + 0.5) - 1))]
    return {"n": len(s), "median_ms": round(statistics.median(s) * 1000, 1), "p95_ms": round(p95 * 1000, 1), "max_ms": round(s[-1] * 1000, 1)}


class MemorySampler:
    """Samples `docker stats` while a test runs. Peak of the summed container memory, in MiB."""

    def __init__(self, label: str, every: float = 5.0):
        self.label, self.every, self.peak, self.rows, self.peak_by = label, every, 0.0, [], {}
        self._stop = threading.Event()
        self._t = threading.Thread(target=self._run, daemon=True)

    @staticmethod
    def _mib(text: str) -> float:
        v = text.split("/")[0].strip()
        for unit, k in (("GiB", 1024), ("MiB", 1), ("KiB", 1 / 1024), ("B", 1 / 1048576)):
            if v.endswith(unit):
                return float(v[: -len(unit)]) * k
        return 0.0

    def sample(self) -> float:
        r = subprocess.run([DOCKER, "stats", "--no-stream", "--format", "{{.Name}}\t{{.MemUsage}}"], capture_output=True, text=True, timeout=30)
        per = {n: self._mib(m) for n, m in (line.split("\t") for line in r.stdout.splitlines() if "\t" in line) if n.startswith("imaging-lab-")}
        total = sum(per.values())
        self.rows.append((time.strftime("%H:%M:%S"), round(total, 1), per))
        self.peak = max(self.peak, total)
        for name, mib in per.items():
            short = name.replace("imaging-lab-", "").removesuffix("-1")
            self.peak_by[short] = max(self.peak_by.get(short, 0.0), mib)
        return total

    def _run(self) -> None:
        while not self._stop.is_set():
            try:
                self.sample()
            except Exception:
                pass
            self._stop.wait(self.every)

    def __enter__(self):
        self._t.start()
        return self

    def __exit__(self, *exc):
        self._stop.set()
        self._t.join(timeout=40)
        LOGS.mkdir(exist_ok=True)
        with (LOGS / f"memory-{self.label}.tsv").open("w", encoding="utf-8") as f:
            f.write("time\ttotal_mib\tper_container\n")
            for t, total, per in self.rows:
                f.write(f"{t}\t{total}\t" + ", ".join(f"{k.replace('imaging-lab-', '').removesuffix('-1')}={v:.0f}" for k, v in sorted(per.items())) + "\n")
