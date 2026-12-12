"""Lab RIS: takes orders over MLLP, keeps them in Postgres as ris_rw, replies AA.

For each order it also writes a modality worklist entry, which the PACS serves
to the x-ray unit. A stand-in for a real RIS. It reads the order's identifiers,
its times and its priority, and nothing else.

It takes orders in HL7 v2.3, v2.5.1 (ORM^O01) and v2.8 (OMI^O23).
"""
from __future__ import annotations

import os
import signal
import threading
import uuid
from pathlib import Path

import psycopg

from monitor import clock, hl7lite, mllp

PORT = int(os.environ.get("RIS_PORT", "6700"))
WORKLIST_DIR = Path(os.environ.get("WORKLIST_DIR", "/worklists"))
TIME_ZONE = os.environ.get("RIS_TIME_ZONE", "America/New_York")   # for a time that carries no offset: a zone name, never a fixed offset
UNIT_AET = "LABXR1"
_local = threading.local()

UPSERT = """
INSERT INTO orders (accession, placer_order_number, filler_order_number, mrn, facility_id, procedure_code, order_control, priority, ordered_at, control_id)
VALUES (%(accession)s, %(placer)s, %(filler)s, %(mrn)s, %(facility)s, %(procedure)s, %(control)s, %(priority)s, %(ordered_at)s, %(control_id)s)
ON CONFLICT (accession) DO UPDATE SET order_control = EXCLUDED.order_control, procedure_code = EXCLUDED.procedure_code
"""


def conn():
    c = getattr(_local, "conn", None)
    if c is None or c.closed or c.broken:
        c = _local.conn = psycopg.connect(autocommit=True, connect_timeout=3)
    return c


def order_facts(msg: hl7lite.Message) -> dict:
    """What the RIS keeps from an order. The accession is in IPC-1 (OMI^O23) or OBR-18 (ORM^O01)."""
    first = lambda v: v.split("^")[0]  # noqa: E731
    ordered = hl7lite.parse_ts(msg.field("ORC", 9), TIME_ZONE)
    scheduled = msg.field("TQ1", 7) or (msg.field("ORC", 7).split("^") + [""] * 4)[3]
    name = (msg.field("PID", 5).split("^") + [""])[:2]
    return {
        "accession": first(msg.field("IPC", 1)) or first(msg.field("OBR", 18)) or first(msg.field("ORC", 3)),
        "placer": first(msg.field("ORC", 2)), "filler": first(msg.field("ORC", 3)), "mrn": first(msg.field("PID", 3)),
        "facility": first(msg.field("PV1", 3)), "procedure": first(msg.field("OBR", 4)), "control": msg.field("ORC", 1),
        "priority": hl7lite.priority(msg)[2], "ordered_at": ordered.utc if ordered else None, "control_id": msg.control_id,
        "study_uid": first(msg.field("IPC", 3)), "scheduled": scheduled, "patient_name": "^".join(name),
        "birth_date": msg.field("PID", 7)[:8], "sex": msg.field("PID", 8), "description": (msg.field("OBR", 4).split("^") + [""])[1],
    }


def write_worklist(o: dict) -> str:
    """One DICOM worklist file per order. Returns the Study Instance UID the x-ray unit must use."""
    from pydicom.dataset import Dataset, FileMetaDataset
    from pydicom.uid import ExplicitVRLittleEndian, generate_uid

    # An ORM^O01 order carries no Study Instance UID. The RIS then makes one, the same one every time for an accession.
    study_uid = o["study_uid"] or generate_uid(entropy_srcs=["imaging-lab", o["accession"]])
    meta = FileMetaDataset()
    meta.MediaStorageSOPClassUID = "1.2.840.10008.5.1.4.31"   # Modality Worklist Information Model - FIND
    meta.MediaStorageSOPInstanceUID = generate_uid(entropy_srcs=["imaging-lab-wl", o["accession"]])
    meta.TransferSyntaxUID = ExplicitVRLittleEndian
    ds = Dataset()
    ds.file_meta = meta
    ds.SpecificCharacterSet = "ISO_IR 192"
    ds.AccessionNumber = o["accession"]
    ds.PatientName = o["patient_name"]
    ds.PatientID = o["mrn"]
    ds.PatientBirthDate = o["birth_date"]
    ds.PatientSex = o["sex"]
    ds.StudyInstanceUID = study_uid
    ds.RequestedProcedureID = o["filler"] or o["accession"]
    ds.RequestedProcedureDescription = o["description"][:64]
    step = Dataset()
    step.Modality = "DX"
    step.ScheduledStationAETitle = UNIT_AET
    step.ScheduledProcedureStepStartDate = o["scheduled"][:8]
    step.ScheduledProcedureStepStartTime = o["scheduled"][8:14]
    step.ScheduledProcedureStepDescription = o["description"][:64]
    step.ScheduledProcedureStepID = (o["filler"] or o["accession"]) + "-SPS1"
    ds.ScheduledProcedureStepSequence = [step]
    WORKLIST_DIR.mkdir(parents=True, exist_ok=True)
    tmp = WORKLIST_DIR / f".{o['accession']}.tmp"
    ds.save_as(tmp, enforce_file_format=True)
    tmp.replace(WORKLIST_DIR / f"{o['accession']}.wl")
    return study_uid


def handle(raw: str, peer: str) -> str:
    now = clock.get().now()
    msg = hl7lite.Message(raw)
    reply = lambda code, text="": hl7lite.ack(msg, code, control_id="R" + uuid.uuid4().hex, when=now, app="LABRIS", facility="LAB", text=text)  # noqa: E731
    if msg.kind != "order":
        return reply("AR", "the RIS takes orders only")
    o = order_facts(msg)
    if not o["accession"]:
        return reply("AR", "the order has no accession")
    try:
        with conn().cursor() as cur:
            cur.execute(UPSERT, o)
        write_worklist(o)
    except Exception as e:
        _local.conn = None
        print(f"could not store order {msg.control_id}: {type(e).__name__}")
        return reply("AE", "the RIS could not store the order")
    print(f"order {o['accession']} stored")
    return reply("AA")


def main() -> None:
    server = mllp.serve(PORT, handle)
    print(f"lab RIS: MLLP on port {PORT}; worklist files in {WORKLIST_DIR}")
    stop = threading.Event()
    signal.signal(signal.SIGTERM, lambda *_: stop.set())
    stop.wait()
    server.shutdown()


if __name__ == "__main__":
    main()
