"""Read-only calls to the local Docker engine, with the standard library only.

`docker stats` on the command line gives one memory figure per container. The
engine's own API gives the parts: process memory, shared memory, file cache.
On Windows the engine listens on a named pipe; elsewhere on a Unix socket.
Only GET requests are sent from here.
"""
from __future__ import annotations

import json
import os
import socket
import time

PIPE = r"\\.\pipe\docker_engine"
SOCKET = "/var/run/docker.sock"


def _dechunk(body: bytes) -> bytes:
    out, at = b"", 0
    while True:
        end = body.index(b"\r\n", at)
        size = int(body[at:end].split(b";")[0], 16)
        if size == 0:
            return out
        out += body[end + 2:end + 2 + size]
        at = end + 2 + size + 2


def _exchange(request: bytes) -> bytes:
    if os.name == "nt":
        last = None
        for _ in range(20):   # the pipe serves one client per instance; "busy" means try again
            try:
                with open(PIPE, "r+b", buffering=0) as f:
                    f.write(request)
                    data = b""
                    while True:
                        try:
                            part = f.read(65536)
                        except OSError:   # the engine closed its end
                            break
                        if not part:
                            break
                        data += part
                    return data
            except OSError as e:
                last = e
                time.sleep(0.1)
        raise ConnectionError(f"the Docker engine's pipe did not answer: {last}")
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
        s.settimeout(30)
        s.connect(SOCKET)
        s.sendall(request)
        data = b""
        while part := s.recv(65536):
            data += part
        return data


def get(path: str):
    """GET a path of the Docker engine API and return the parsed JSON."""
    raw = _exchange(f"GET {path} HTTP/1.1\r\nHost: docker\r\nAccept: application/json\r\nConnection: close\r\n\r\n".encode())
    head, _, body = raw.partition(b"\r\n\r\n")
    status = head.split(b"\r\n", 1)[0].decode(errors="replace")
    if b"transfer-encoding: chunked" in head.lower():
        body = _dechunk(body)
    if " 200 " not in status + " ":
        raise RuntimeError(f"Docker API {path}: {status}: {body[:200].decode(errors='replace')}")
    return json.loads(body)


MIB = 1048576


def memory_parts(stats: dict) -> dict:
    """One container's memory, in MiB, split into the parts the memory rule tells apart.

    process: memory the processes hold themselves (anonymous memory). A leak shows here.
    shared:  shared memory, such as Postgres's shared buffers. It has a ceiling set in the software.
    cache:   file cache. The kernel gives it back when memory is short.
    other:   kernel memory for the container (stacks, sockets, slab).
    docker:  the single figure `docker stats` prints (usage less inactive file cache).
    """
    m = stats.get("memory_stats") or {}
    s = m.get("stats") or {}
    if "anon" not in s or "file" not in s or "usage" not in m:
        raise ValueError("this Docker engine did not report the memory parts (anon, file); the split cannot be read")
    usage, anon, file, shmem = m["usage"], s["anon"], s["file"], s.get("shmem", 0)
    return {"process": round(anon / MIB, 2), "shared": round(shmem / MIB, 2), "cache": round(max(file - shmem, 0) / MIB, 2),
            "other": round(max(usage - anon - file, 0) / MIB, 2), "usage": round(usage / MIB, 2),
            "docker": round(max(usage - s.get("inactive_file", 0), 0) / MIB, 2), "limit": round(m.get("limit", 0) / MIB, 1)}


def container_memory(name: str) -> dict:
    return memory_parts(get(f"/containers/{name}/stats?stream=false&one-shot=true"))
