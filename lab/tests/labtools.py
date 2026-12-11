"""Helpers for the lab's connection tests. They talk to the running lab on 127.0.0.1."""
from __future__ import annotations

import os
import shutil
import ssl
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
LOGS = LAB / "logs"
GATEWAY = "https://127.0.0.1:8088"
DOCKER = shutil.which("docker") or r"C:\Program Files\Docker\Docker\resources\bin\docker.exe"
COMPOSE = [DOCKER, "compose", "-f", str(LAB / "compose.yaml"), "--env-file", str(LAB / ".env")]


def env() -> dict[str, str]:
    return configure.env()


def compose(*args: str, extra_env: dict[str, str] | None = None, check: bool = True, timeout: int = 120) -> subprocess.CompletedProcess:
    return subprocess.run(COMPOSE + list(args), capture_output=True, text=True, encoding="utf-8", errors="replace", check=check, timeout=timeout, env={**os.environ, **(extra_env or {})})


def admin_sql(db: str, sql: str) -> str:
    """Run SQL as the lab's database admin, inside the Postgres container. For set-up and counting only."""
    return compose("exec", "-T", "postgres", "psql", "-U", "labadmin", "-d", db, "-At", "-v", "ON_ERROR_STOP=1", "-c", sql).stdout.strip()


def role_sql(role: str, password: str, sql: str) -> subprocess.CompletedProcess:
    """Run SQL as a lab role, over the network with its password, from the listener's container.

    The password travels in this process's environment, never on a command line.
    """
    code = "import os,psycopg,sys\nwith psycopg.connect(autocommit=True, connect_timeout=5) as c:\n    cur = c.execute(sys.argv[1])\n    print(cur.fetchall() if cur.description else cur.rowcount)\n"
    return compose("exec", "-T", "-e", "PGHOST=postgres", "-e", "PGDATABASE=monitor", "-e", f"PGUSER={role}", "-e", "PGPASSWORD", "monitor-listener", "python", "-c", code, sql,
                   extra_env={"PGPASSWORD": password}, check=False)


def client_tls(with_client_cert: bool = True) -> ssl.SSLContext:
    ctx = ssl.create_default_context(cafile=str(CERTS / "ca.crt"))
    ctx.minimum_version = ssl.TLSVersion.TLSv1_2
    if with_client_cert:
        ctx.load_cert_chain(str(CERTS / "client.crt"), str(CERTS / "client.key"))
    return ctx


def monitor_copy_sent(statuses: dict) -> int:
    """How many messages the engine says it delivered to the monitor, over all channels."""
    return sum(ch["connectors"].get("copy-to-monitor", {}).get("SENT", 0) for ch in statuses.values())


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


def reset(engine) -> None:
    """Empty the monitor's tables and the RIS orders, and zero the engine's counts. Lab data only.

    The engine's stored messages stay. Its "remove all messages" call hung the
    engine's API in version 4.5.2 during this work, so the lab does not use it.
    """
    if queued_now(engine.statuses()) != 0:
        raise RuntimeError("the engine still has queued messages from an earlier run")
    engine.clear_statistics()
    admin_sql("monitor", "TRUNCATE messages, duplicates RESTART IDENTITY")
    admin_sql("ris", "TRUNCATE orders")
    end = time.monotonic() + 60
    while time.monotonic() < end:
        st = engine.statuses()
        if len(st) == 3 and all(c["state"] == "STARTED" for c in st.values()) and monitor_copy_sent(st) == 0 and queued_now(st) == 0:
            return
        time.sleep(1)
    raise RuntimeError("the engine did not come back clean after a reset")


class MemorySampler:
    """Samples `docker stats` while a test runs. Peak of the summed container memory, in MiB."""

    def __init__(self, label: str, every: float = 5.0):
        self.label, self.every, self.peak, self.rows = label, every, 0.0, []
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
                f.write(f"{t}\t{total}\t" + ", ".join(f"{k.replace('imaging-lab-', '').rstrip('-1')}={v:.0f}" for k, v in sorted(per.items())) + "\n")
