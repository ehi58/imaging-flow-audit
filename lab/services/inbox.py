"""Lab facility inbox: takes results over MLLP, writes a DiagnosticReport to the
facility's FHIR server, replies AA.

It copies the report's identifiers, status and times. It does not copy the
report text: the DiagnosticReport carries no conclusion.

The lab's fault switch: a run can name results for the inbox to reject, in
lab/run/inbox-reject.json: {"control_ids": ["RPT..."], "code": "AE"}. The inbox
reads the file for every message, so a test can start and stop a rejection while
the lab runs. A named result is not filed. With no file, nothing is rejected.
"""
from __future__ import annotations

import json
import os
import signal
import threading
import urllib.request
import uuid
from pathlib import Path

from monitor import clock, hl7lite, mllp

PORT = int(os.environ.get("INBOX_PORT", "6701"))
FHIR = os.environ.get("FHIR_BASE", "http://hapi:8080/fhir").rstrip("/")
TIME_ZONE = os.environ.get("INBOX_TIME_ZONE", "America/New_York")   # for a time that carries no offset: a zone name, never a fixed offset
STATUS = {"F": "final", "C": "corrected", "P": "preliminary"}
REJECT_FILE = Path(os.environ.get("INBOX_REJECT_FILE", "/run/lab/inbox-reject.json"))


def rejection(control_id: str) -> str | None:
    """AE or AR when the lab's fault switch names this result, else None."""
    try:
        plan = json.loads(REJECT_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    code = plan.get("code", "AE") if isinstance(plan, dict) else None
    return code if code in ("AE", "AR") and control_id in (plan.get("control_ids") or []) else None


def diagnostic_report(msg: hl7lite.Message) -> dict:
    first = lambda v: v.split("^")[0]  # noqa: E731
    filler = first(msg.field("OBR", 3))
    iso = lambda v: (s := hl7lite.parse_ts(v, TIME_ZONE)) and s.utc.isoformat()  # noqa: E731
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
    refused = rejection(msg.control_id)
    if refused:
        print(f"result {msg.control_id} rejected with {refused} (lab fault switch)")
        return reply(refused, "rejected by the lab fault switch")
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
