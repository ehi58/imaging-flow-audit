"""Read an engine's settings without sending anything.

It asks the engine's own API for its version, its channels, its data pruner and
its message counts. It answers three questions:

1. Which channels listen and get no messages?
2. Are old messages ever deleted?
3. Which version is it, and which known security problems does
   docs/lab/engine-versions.md list for that version?

It reads. It changes nothing on the engine.
"""
from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
VERSIONS_DOC = ROOT / "docs" / "lab" / "engine-versions.md"
LISTENERS = {"TCP Listener", "HTTP Listener", "DICOM Listener", "Web Service Listener"}


def read_channel(xml: str) -> dict:
    """What one channel's export says: is it on, does it listen, where does it send, and how long does it keep messages."""
    c = ET.fromstring(xml) if isinstance(xml, str) else xml
    src = c.find("sourceConnector")
    transport = src.findtext("transportName") if src is not None else ""
    port = src.findtext("properties/listenerConnectorProperties/port") if src is not None else None
    pruning = c.find("exportData/metadata/pruningSettings")
    days = lambda tag: (int(pruning.findtext(tag)) if pruning is not None and (pruning.findtext(tag) or "").strip().isdigit() else None)  # noqa: E731
    return {
        "id": c.findtext("id"), "name": c.findtext("name"), "description": (c.findtext("description") or "").strip(),
        "enabled": c.findtext("exportData/metadata/enabled") != "false",
        "source": transport, "listens": transport in LISTENERS, "port": int(port) if port and port.isdigit() else None,
        "stores_messages": (c.findtext("properties/messageStorageMode") or "") not in ("DISABLED", "METADATA"),
        "keep_days": days("pruneMetaDataDays"), "keep_content_days": days("pruneContentDays"),
        "destinations": [{"name": d.findtext("name"), "transport": d.findtext("transportName"), "enabled": d.findtext("enabled") != "false",
                          "host": d.findtext("properties/remoteAddress"), "port": d.findtext("properties/remotePort")}
                         for d in c.findall("destinationConnectors/connector")],
    }


def known_flaws(version: str, doc: Path = VERSIONS_DOC) -> dict:
    """The rows of the "Known flaws in each version" table for this version. The doc is the source; nothing is tested here."""
    lines = doc.read_text(encoding="utf-8").splitlines()
    start = next(i for i, line in enumerate(lines) if line.startswith("| Flaw |"))
    header = [h.strip() for h in lines[start].strip("|").split("|")]
    if version not in header:
        return {"version": version, "in_doc": False, "flaws": []}
    col = header.index(version)
    flaws = []
    for line in lines[start + 2:]:
        if not line.startswith("|"):
            break
        cells = [x.strip() for x in line.strip("|").split("|")]
        if cells[col].startswith("affected"):
            flaws.append({"flaw": cells[0], "what": cells[1], "severity": cells[2]})
    return {"version": version, "in_doc": True, "flaws": flaws}


def read(engine) -> dict:
    """Everything the settings say, from the running engine's API. `engine` is a logged-in lab_engine.Engine."""
    api = "https://127.0.0.1:8443/api"
    r = engine.s.get(f"{api}/channels", headers={"Accept": "application/xml"}, timeout=30)
    r.raise_for_status()
    channels = [read_channel(c) for c in ET.fromstring(r.text).findall("channel")]
    statuses = engine.statuses()
    for ch in channels:
        st = statuses.get(ch["id"])
        ch["deployed"] = st is not None
        ch["state"] = st["state"] if st else "not deployed"
        ch["received"] = st["stats"].get("RECEIVED", 0) if st else 0
        ch["queued"] = {name: c["QUEUED_NOW"] for name, c in st["connectors"].items()} if st else {}
    version = engine.version()
    m = re.match(r"\d+\.\d+\.\d+", version)
    pruner = engine.pruner_properties()
    return {"version": version, "flaws": known_flaws(m.group(0) if m else version), "pruner_on": pruner.get("enabled") == "true", "channels": channels}
