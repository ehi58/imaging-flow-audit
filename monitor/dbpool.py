"""A small, fixed set of database connections, shared by every worker thread.

The listener starts a thread for each connection the engine opens. With one
database connection per thread, that became a new database session for nearly
every message (9,102 sessions for 3,840 rows in the soak of 12 December 2026).
A pool keeps the number of open connections fixed, whatever the threads do.
"""
from __future__ import annotations

import queue
from contextlib import contextmanager
from typing import Callable

DEFAULT_SIZE = 2


class Pool:
    """At most `size` connections. A thread waits for a free one. A broken one is replaced on its next use."""

    def __init__(self, connect: Callable[[], object], size: int = DEFAULT_SIZE, *, wait_s: float = 10.0) -> None:
        if size < 1:
            raise ValueError("a pool needs at least one connection")
        self._connect, self.size, self._wait_s = connect, size, wait_s
        self._slots: queue.Queue = queue.Queue()
        for _ in range(size):
            self._slots.put(None)   # opened on first use, so the service starts while the database is still down
        self.opened = 0             # how many connections this pool has opened since it started

    @staticmethod
    def _dead(c) -> bool:
        return c is None or getattr(c, "closed", False) or getattr(c, "broken", False)

    @contextmanager
    def connection(self):
        try:
            c = self._slots.get(timeout=self._wait_s)
        except queue.Empty:
            raise TimeoutError(f"no database connection came free in {self._wait_s:g} s") from None
        try:
            if self._dead(c):
                c = None
                c = self._connect()
                self.opened += 1
            yield c
        except BaseException:
            # Whatever went wrong, this connection is not trusted again.
            if c is not None:
                try:
                    c.close()
                except Exception:
                    pass
            c = None
            raise
        finally:
            self._slots.put(c)

    def close(self) -> None:
        for _ in range(self.size):
            try:
                c = self._slots.get_nowait()
            except queue.Empty:
                break
            if c is not None:
                try:
                    c.close()
                except Exception:
                    pass
            self._slots.put(None)
