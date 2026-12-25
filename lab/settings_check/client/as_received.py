"""The made-up client's settings as a client would send them: with the client's own addresses. Synthetic lab.

`client.channels.build()` writes the channels with our stand-ins' address already in them. A real export
names the client's own systems. This module writes that version, so the check has something to re-point:

    Orders    -> the company's schedule               schedule.xrayco.example:6700
    Reports   -> home B's inbox                       10.20.0.11:6711
              -> home D's inbox                       ehr.homed.example:6712
    Notices   -> the support desk                     support.xrayco.example:6720
    Fax copy  -> a fax service nobody told us about   fax.vendor.example:2575   (no stand-in)

Every name ends in `.example`, which the internet never resolves (RFC 2606), and 10.20.0.11 is a private
address. `STAND_INS` is the table a person fills in: the client's address -> our stand-in.
"""
from __future__ import annotations

import uuid

from . import channels as client

THEIRS = {"schedule": "schedule.xrayco.example", "homeb": "10.20.0.11", "homed": "ehr.homed.example", "support": "support.xrayco.example"}
STAND_INS = {f"{host}:{client.PORTS[link]}": f"{client.ENDPOINTS}:{client.PORTS[link]}" for link, host in THEIRS.items()}
FAX, FAX_ADDRESS, FAX_LISTENS = "Fax copy", ("fax.vendor.example", 2575), 6665
FAX_ID = str(uuid.uuid5(uuid.NAMESPACE_URL, "settings-check/fax-copy"))


def _sender_to(xml: str, old_port: int, host: str, port: int | None = None) -> str:
    old = f"<remoteAddress>{client.ENDPOINTS}</remoteAddress><remotePort>{old_port}</remotePort>"
    if xml.count(old) != 1:
        raise ValueError(f"expected one sender to port {old_port}")
    return xml.replace(old, f"<remoteAddress>{host}</remoteAddress><remotePort>{port or old_port}</remotePort>")


def fax_channel(host: str = FAX_ADDRESS[0], port: int = FAX_ADDRESS[1]) -> str:
    """A channel that sends a copy of what it gets to one more system. `host` and `port` say where."""
    xml = client.channel(FAX_ID, FAX, "Synthetic lab. A copy of each report goes to a fax service.", client.listener(FAX_LISTENS),
                         [client.sender(1, "to-fax-service", client.PORTS["schedule"], template="${message.encodedData}")], keep_days=30)
    return _sender_to(xml, client.PORTS["schedule"], host, port)


def build(settings: dict | None = None, *, fax: bool = True) -> dict[str, str]:
    """File name -> the channel export as the client sends it."""
    built = {name: xml for name, xml in client.build(settings).values()}
    out = {
        "Orders.xml": _sender_to(built["Orders"], client.PORTS["schedule"], THEIRS["schedule"]),
        "Reports.xml": _sender_to(_sender_to(built["Reports"], client.PORTS["homeb"], THEIRS["homeb"]), client.PORTS["homed"], THEIRS["homed"]),
        "Notices.xml": _sender_to(built["Notices"], client.PORTS["support"], THEIRS["support"]),
    }
    for name, xml in built.items():
        if name not in ("Orders", "Reports", "Notices"):
            out[f"{name}.xml"] = xml
    if fax:
        out["Fax copy.xml"] = fax_channel()
    return out
