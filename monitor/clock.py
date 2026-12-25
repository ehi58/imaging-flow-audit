"""The one clock (time rule T2).

Nothing else in `monitor/` or `lab/` asks the system for the time. Code calls
`clock.get()` and reads `.now()` (business time, UTC) or `.real_now()` (host
time, UTC; for heartbeats and receive stamps).

- `SystemClock`: business time is host time.
- `LabClock`: business time is the lab epoch plus the real time since the run
  started, multiplied by the speed. It follows `clock.json`, which a lab run
  rewrites, so a new run needs no container restart.
- `SimClock`: for unit tests. It moves only when a test moves it.
"""
from __future__ import annotations

import json
import os
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

UTC = timezone.utc


def _host_now() -> datetime:
    return datetime.now(UTC)


class SystemClock:
    speed = 1.0

    def now(self) -> datetime:
        return _host_now()

    def real_now(self) -> datetime:
        return _host_now()

    def sleep(self, business_seconds: float) -> None:
        time.sleep(business_seconds)


class LabClock:
    """Scaled time. `epoch` is the lab time at `start_real`."""

    def __init__(self, epoch: datetime, speed: float, start_real: datetime, path: Path | None = None):
        self._set(epoch, speed, start_real)
        self._path = path
        self._mtime = path.stat().st_mtime_ns if path and path.exists() else None

    def _set(self, epoch: datetime, speed: float, start_real: datetime) -> None:
        if epoch.tzinfo is None or start_real.tzinfo is None:
            raise ValueError("the lab clock needs times with an offset")
        if speed <= 0:
            raise ValueError("the lab speed must be above zero")
        self.epoch, self.speed, self.start_real = epoch.astimezone(UTC), float(speed), start_real.astimezone(UTC)

    @classmethod
    def from_file(cls, path: Path) -> "LabClock":
        d = json.loads(path.read_text(encoding="utf-8"))
        return cls(datetime.fromisoformat(d["epoch"]), d["speed"], datetime.fromisoformat(d["start_real"]), path)

    def _reload(self) -> None:
        if not self._path:
            return
        try:
            m = self._path.stat().st_mtime_ns
            if m != self._mtime:
                d = json.loads(self._path.read_text(encoding="utf-8"))
                self._set(datetime.fromisoformat(d["epoch"]), d["speed"], datetime.fromisoformat(d["start_real"]))
                self._mtime = m
        except (OSError, ValueError, KeyError):
            pass  # a half-written file: keep the clock we have, read again next time

    def at(self, real: datetime) -> datetime:
        self._reload()
        return self.epoch + (real - self.start_real) * self.speed

    def now(self) -> datetime:
        return self.at(_host_now())

    def real_now(self) -> datetime:
        return _host_now()

    def sleep(self, business_seconds: float) -> None:
        time.sleep(business_seconds / self.speed)


class SimClock:
    """A clock for tests. Time stands still until `advance` or `set`."""

    speed = 1.0

    def __init__(self, start: datetime):
        if start.tzinfo is None:
            raise ValueError("the simulated clock needs a start with an offset")
        self._now = start.astimezone(UTC)

    def now(self) -> datetime:
        return self._now

    def real_now(self) -> datetime:
        return self._now

    def advance(self, seconds: float = 0, **kw) -> datetime:
        self._now += timedelta(seconds=seconds, **kw)
        return self._now

    def set(self, when: datetime) -> None:
        if when < self._now:
            raise ValueError("the simulated clock does not go back")
        self._now = when.astimezone(UTC)

    def sleep(self, business_seconds: float) -> None:
        self.advance(business_seconds)


_clock = None
CLOCK_FILE = Path(os.environ.get("LAB_CLOCK_FILE", "/run/lab/clock.json"))


def get():
    """The process clock: the lab clock when a lab run has written one, else the host clock."""
    global _clock
    if _clock is None or (isinstance(_clock, SystemClock) and CLOCK_FILE.exists()):
        _clock = LabClock.from_file(CLOCK_FILE) if CLOCK_FILE.exists() else SystemClock()
    return _clock


def use(clock) -> None:
    """Tests and lab scripts set the clock here."""
    global _clock
    _clock = clock


def write_lab_clock(path: Path, epoch: datetime, speed: float) -> LabClock:
    """Start a lab run: lab time is `epoch` from this moment on."""
    start = _host_now()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps({"epoch": epoch.astimezone(UTC).isoformat(), "speed": speed, "start_real": start.isoformat()}), encoding="utf-8")
    tmp.replace(path)
    return LabClock(epoch, speed, start, path)
