"""Who may send to the monitor, and each client's settings (monitor/config/clients.yaml)."""
from __future__ import annotations

import os
import re
from dataclasses import dataclass
from pathlib import Path

DEFAULT_FILE = Path(__file__).resolve().parent / "config" / "clients.yaml"
_OFFSET = re.compile(r"^[+-]\d{4}$")


@dataclass(frozen=True)
class Client:
    id: str
    cert_common_name: str
    default_utc_offset: str = "+0000"
    missing_priority: str = "stat"     # "stat" or "routine"


def load(path: Path | None = None) -> dict[str, Client]:
    """Clients by certificate common name. A bad file stops the listener: it must not guess."""
    import yaml

    path = Path(path or os.environ.get("CLIENTS_FILE") or DEFAULT_FILE)
    rows = (yaml.safe_load(path.read_text(encoding="utf-8")) or {}).get("clients") or []
    out: dict[str, Client] = {}
    ids: set[str] = set()
    for row in rows:
        c = Client(str(row["id"]), str(row["cert_common_name"]), str(row.get("default_utc_offset", "+0000")), str(row.get("missing_priority", "stat")).lower())
        if not _OFFSET.match(c.default_utc_offset):
            raise ValueError(f"client {c.id}: default_utc_offset must look like +0000 or -0500")
        if c.missing_priority not in ("stat", "routine"):
            raise ValueError(f"client {c.id}: missing_priority must be stat or routine")
        if c.cert_common_name in out or c.id in ids:
            raise ValueError(f"client {c.id}: an ID or a certificate name is listed twice")
        out[c.cert_common_name] = c
        ids.add(c.id)
    if not out:
        raise ValueError(f"{path} lists no client")
    return out


def common_name(peer_cert: dict | None) -> str | None:
    """The common name from `SSLSocket.getpeercert()`."""
    for rdn in (peer_cert or {}).get("subject", ()):
        for key, value in rdn:
            if key == "commonName":
                return value
    return None
