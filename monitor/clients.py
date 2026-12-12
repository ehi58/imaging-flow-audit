"""Who may send to the monitor, and each client's settings (monitor/config/clients.yaml)."""
from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from zoneinfo import ZoneInfo

DEFAULT_FILE = Path(__file__).resolve().parent / "config" / "clients.yaml"
_FIXED = re.compile(r"^(?:[+-]\d{2}:?\d{2}|Etc/GMT[+-]\d+|GMT[+-]\d+|UTC[+-]\d+|EST|MST|HST|EST5EDT|CST6CDT|MST7MDT|PST8PDT)$")


def check_time_zone(name: str, who: str) -> str:
    """A time zone name like America/New_York. A fixed offset is refused: daylight saving changes it."""
    if _FIXED.match(name):
        raise ValueError(f"{who}: {name!r} is a fixed offset or an old abbreviation; give a time zone name such as America/New_York")
    try:
        ZoneInfo(name)
    except Exception as e:  # an unknown name, or a value that is not a name at all
        raise ValueError(f"{who}: {name!r} is not a known time zone name") from e
    return name


@dataclass(frozen=True)
class Client:
    id: str
    cert_common_name: str
    time_zone: str = "UTC"             # used when a message time has no offset
    missing_priority: str = "stat"     # "stat" or "routine"
    facility_time_zones: dict = field(default_factory=dict, compare=False)   # facility ID -> time zone name, where a facility differs

    def zone_for(self, *facility_ids: str) -> str:
        """The time zone for a message: the first facility ID that has its own, else the client's."""
        for fid in facility_ids:
            if fid and fid in self.facility_time_zones:
                return self.facility_time_zones[fid]
        return self.time_zone


def load(path: Path | None = None) -> dict[str, Client]:
    """Clients by certificate common name. A bad file stops the listener: it must not guess."""
    import yaml

    path = Path(path or os.environ.get("CLIENTS_FILE") or DEFAULT_FILE)
    rows = (yaml.safe_load(path.read_text(encoding="utf-8")) or {}).get("clients") or []
    out: dict[str, Client] = {}
    ids: set[str] = set()
    for row in rows:
        if "default_utc_offset" in row:
            raise ValueError(f"client {row.get('id')}: default_utc_offset is a fixed offset; use time_zone, such as America/New_York")
        if "time_zone" not in row:
            raise ValueError(f"client {row.get('id')}: time_zone is required, such as America/New_York")
        who = f"client {row['id']}"
        zones = {str(k): check_time_zone(str(v), f"{who}, facility {k}") for k, v in (row.get("facility_time_zones") or {}).items()}
        c = Client(str(row["id"]), str(row["cert_common_name"]), check_time_zone(str(row["time_zone"]), who), str(row.get("missing_priority", "stat")).lower(), zones)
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
