"""For every message of a run: when it came in and when it left. Synthetic lab. It reads and changes nothing.

Two records, from two sides:

- the engine's own: for each message, when the engine got it, and for each place it goes to: the
  status, the number of tries, when it was sent and when the reply came;
- the receivers' own (endpoints.py): when a message came in, when it was written down, and when the
  reply left. This record lies on the receivers' own disk.

The check writes both into the observation. They are for a person who asks why a run differed.
"""
from __future__ import annotations

import json
import xml.etree.ElementTree as ET
from datetime import datetime, timezone

from .. import lab
from .compare import field

API = "https://127.0.0.1:8443/api"


def _when(node) -> str:
    ms = node.findtext("time") if node is not None else None
    return datetime.fromtimestamp(int(ms) / 1000, timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z" if ms and ms.isdigit() else ""


def engine_messages(engine, channels: list[dict]) -> list[dict]:
    """One row for each message and each place it went to, from the engine's API."""
    out = []
    for ch in channels:
        r = engine.s.get(f"{API}/channels/{ch['id']}/messages", params={"includeContent": "true", "limit": 2000, "offset": 0}, headers={"Accept": "application/xml"}, timeout=60)
        if r.status_code != 200:
            out.append({"channel": ch["name"], "error": f"the engine answered {r.status_code}"})
            continue
        for m in ET.fromstring(r.text).findall("message"):
            source_id = ""
            rows = []
            for entry in m.findall("connectorMessages/entry"):
                c = entry.find("connectorMessage")
                if c is None:
                    continue
                raw = c.findtext("raw/content") or ""
                meta = c.findtext("metaDataId")
                if meta == "0":
                    source_id = field(raw, "MSH", 10)
                rows.append({"channel": ch["name"], "message": m.findtext("messageId"), "place": c.findtext("connectorName"), "meta": meta, "status": c.findtext("status"),
                             "tries": int(c.findtext("sendAttempts") or 0), "came_in": _when(c.find("receivedDate")), "sent": _when(c.find("sendDate")), "reply": _when(c.find("responseDate")),
                             "error": (c.findtext("processingError") or c.findtext("responseError") or "")[:200]})
            for row in rows:
                row["id"] = source_id
            out += rows
    return sorted(out, key=lambda r: (r.get("came_in", ""), r.get("channel", ""), r.get("meta", "")))


def receiver_trace(run: str) -> list[dict]:
    """The receivers' own record for one run, read from their own disk."""
    r = lab.compose("exec", "-T", "endpoints", "cat", "/tmp/endpoints-trace.jsonl", check=False, timeout=60)
    if r.returncode != 0:
        return [{"error": "the receivers' record could not be read"}]
    rows = []
    for line in r.stdout.splitlines():
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if row.get("run") == run:
            rows.append(row)
    return rows
