"""Lab facility inbox: takes results over MLLP, writes a DiagnosticReport to the
facility's FHIR server, replies AA.

It copies the report's identifiers, status and times. It does not copy the
report text: the DiagnosticReport carries no conclusion.
"""
from __future__ import annotations

import json
import os
import signal
import threading
import urllib.request
import uuid

from monitor import clock, hl7lite, mllp

PORT = int(os.environ.get("INBOX_PORT", "6701"))
FHIR = os.environ.get("FHIR_BASE", "http://hapi:8080/fhir").rstrip("/")
DEFAULT_OFFSET = os.environ.get("INBOX_DEFAULT_UTC_OFFSET", "-0500")   # for a time that carries no offset
STATUS = {"F": "final", "C": "corrected", "P": "preliminary"}


def diagnostic_report(msg: hl7lite.Message) -> dict:
    first = lambda v: v.split("^")[0]  # noqa: E731
    filler = first(msg.field("OBR", 3))
    iso = lambda v: (s := hl7lite.parse_ts(v, DEFAULT_OFFSET)) and s.utc.isoformat()  # noqa: E731
    code = msg.field("OBR", 4).split("^")
    body = {
        "resourceType": "DiagnosticReport",
        "id": "dr-" + filler,
        "meta": {"tag": [{"system": "urn:lab", "code": "synthetic"}]},
        "identifier": [{"system": "urn:lab:filler-order-number", "value": filler}, {"system": "urn:lab:message-control-id", "value": msg.control_id}],
        "status": STATUS.get(msg.field("OBR", 25), "unknown"),
        "code": {"coding": [{"system": "http://www.ama-assn.org/go/cpt", "code": code[0]}]},
        "subject": {"identifier": {"system": "urn:lab:mrn", "value": first(msg.field("PID", 3))}},
    }
    if iso(msg.field("OBR", 7)):
        body["effectiveDateTime"] = iso(msg.field("OBR", 7))
    if iso(msg.field("OBR", 22)):
        body["issued"] = iso(msg.field("OBR", 22))
    return body


def put(resource: dict) -> None:
    req = urllib.request.Request(f"{FHIR}/{resource['resourceType']}/{resource['id']}", data=json.dumps(resource).encode(), method="PUT", headers={"Content-Type": "application/fhir+json"})
    with urllib.request.urlopen(req, timeout=10) as r:
        if r.status not in (200, 201):
            raise OSError(f"FHIR answered {r.status}")


def handle(raw: str, peer: str) -> str:
    now = clock.get().now()
    msg = hl7lite.Message(raw)
    reply = lambda code, text="": hl7lite.ack(msg, code, control_id="I" + uuid.uuid4().hex, when=now, app="FACINBOX", facility="LAB", text=text)  # noqa: E731
    if msg.kind != "result":
        return reply("AR", "the inbox takes results only")
    if not msg.field("OBR", 3):
        return reply("AR", "the result has no filler order number")
    try:
        put(diagnostic_report(msg))
    except Exception as e:
        print(f"could not file result {msg.control_id}: {type(e).__name__}")
        return reply("AE", "the inbox could not file the result")
    print(f"result {msg.control_id} filed")
    return reply("AA")


def main() -> None:
    server = mllp.serve(PORT, handle)
    print(f"lab facility inbox: MLLP on port {PORT}")
    stop = threading.Event()
    signal.signal(signal.SIGTERM, lambda *_: stop.set())
    stop.wait()
    server.shutdown()


if __name__ == "__main__":
    main()
