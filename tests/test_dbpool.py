"""The fixed pool of database connections: the count stays fixed, and a bad connection is replaced."""
from __future__ import annotations

import sys
import threading
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from monitor import dbpool, listener  # noqa: E402


class FakeConn:
    def __init__(self):
        self.closed, self.broken = False, False

    def close(self):
        self.closed = True


def test_many_threads_share_a_fixed_number_of_connections():
    made, in_use, peak, lock = [], [0], [0], threading.Lock()

    def connect():
        made.append(FakeConn())
        return made[-1]

    pool = dbpool.Pool(connect, 2)

    def work():
        for _ in range(50):
            with pool.connection():
                with lock:
                    in_use[0] += 1
                    peak[0] = max(peak[0], in_use[0])
                with lock:
                    in_use[0] -= 1

    threads = [threading.Thread(target=work) for _ in range(40)]   # 40 threads, as the engine's 40 connections would start
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert len(made) == 2 and pool.opened == 2, "2,000 uses from 40 threads must open exactly two connections"
    assert peak[0] <= 2


def test_control_one_connection_per_thread_opens_one_for_every_thread():
    """The old design, for contrast: it must show the churn the pool removes."""
    made, local = [], threading.local()

    def work():
        if getattr(local, "conn", None) is None:
            local.conn = FakeConn()
            made.append(local.conn)

    threads = [threading.Thread(target=work) for _ in range(40)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert len(made) == 40


def test_a_connection_is_replaced_after_an_error_and_after_it_breaks():
    made = []

    def connect():
        made.append(FakeConn())
        return made[-1]

    pool = dbpool.Pool(connect, 1)
    with pytest.raises(RuntimeError):
        with pool.connection():
            raise RuntimeError("the statement failed")
    assert made[0].closed, "a connection that saw an error is closed, not reused"
    with pool.connection() as c:
        assert c is made[1]
    made[1].broken = True
    with pool.connection() as c:
        assert c is made[2]
    assert pool.opened == 3


def test_a_failed_connect_gives_the_slot_back():
    calls = [0]

    def connect():
        calls[0] += 1
        if calls[0] == 1:
            raise OSError("the database is down")
        return FakeConn()

    pool = dbpool.Pool(connect, 1, wait_s=0.2)
    with pytest.raises(OSError):
        with pool.connection():
            pass
    with pool.connection() as c:     # would time out if the slot had been lost
        assert c is not None


def test_no_free_connection_is_an_error_not_a_hang():
    pool = dbpool.Pool(FakeConn, 1, wait_s=0.1)
    with pool.connection():
        with pytest.raises(TimeoutError):
            with pool.connection():
                pass


def test_the_listener_store_uses_the_pool():
    class Cur:
        rowcount = 1

        def __enter__(self): return self
        def __exit__(self, *a): return False
        def execute(self, *a): pass

    class Tx:
        def __enter__(self): return self
        def __exit__(self, *a): return False

    class Conn(FakeConn):
        def transaction(self): return Tx()
        def cursor(self): return Cur()

    made = []
    store = listener.Store(dbpool.Pool(lambda: made.append(Conn()) or made[-1], 2))
    row = {"client_id": "CL-A", "control_id": "X1", "received_real_utc": None, "notes": ()}
    threads = [threading.Thread(target=store.save, args=(row,)) for _ in range(30)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert 1 <= len(made) <= 2
