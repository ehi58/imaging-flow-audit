"""The lab's x-ray unit. It talks DICOM to the PACS, as a real unit does.

For one exam it:
1. asks the PACS for the worklist entry (C-FIND, Modality Worklist), by accession number;
2. makes the study's synthetic images with the repo's generator, under the Study Instance UID the worklist gave;
3. sends each image to the PACS (C-STORE).

The images are synthetic. Each says so in its ImageComments tag and in its pixels.
"""
from __future__ import annotations

import random
import zlib
import sys
import tempfile
from dataclasses import replace
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

import pydicom  # noqa: E402
from pydicom.dataset import Dataset  # noqa: E402
from pydicom.uid import ExplicitVRLittleEndian  # noqa: E402
from pynetdicom import AE  # noqa: E402
from pynetdicom.sop_class import DigitalXRayImageStorageForPresentation, ModalityWorklistInformationFind  # noqa: E402

from flow import modality  # noqa: E402

UNIT_AET, PACS_AET = "LABXR1", "LABPACS"
PENDING = (0xFF00, 0xFF01)


def _associate(host: str, port: int):
    ae = AE(ae_title=UNIT_AET)
    ae.acse_timeout = ae.dimse_timeout = ae.network_timeout = 30
    ae.add_requested_context(ModalityWorklistInformationFind)
    ae.add_requested_context(DigitalXRayImageStorageForPresentation, ExplicitVRLittleEndian)
    assoc = ae.associate(host, port, ae_title=PACS_AET)
    if not assoc.is_established:
        raise ConnectionError("the PACS refused the x-ray unit's DICOM association")
    return assoc


def worklist(assoc, accession: str) -> list[Dataset]:
    """The worklist entries the PACS holds for this accession number."""
    q = Dataset()
    q.AccessionNumber = accession
    q.PatientID = ""
    q.PatientName = ""
    q.StudyInstanceUID = ""
    q.RequestedProcedureID = ""
    step = Dataset()
    step.Modality = ""
    step.ScheduledStationAETitle = ""
    step.ScheduledProcedureStepStartDate = ""
    step.ScheduledProcedureStepID = ""
    q.ScheduledProcedureStepSequence = [step]
    found = []
    for status, identifier in assoc.send_c_find(q, ModalityWorklistInformationFind):
        if status is None or "Status" not in status:
            # pynetdicom gives an empty status when the peer drops the request or the link. Orthanc does
            # that to a sender whose AE title is not registered.
            raise ConnectionError("the PACS did not answer the worklist query")
        if status.Status in PENDING and identifier is not None:
            found.append(identifier)
        elif status.Status not in PENDING and status.Status != 0x0000:
            raise ConnectionError(f"the PACS answered the worklist query with status 0x{status.Status:04X}")
    return found


def perform(day, accession: str, *, host: str = "127.0.0.1", port: int = 4242) -> dict:
    """Do one exam: worklist query, then images. Returns what happened, with IDs only."""
    exam = next(e for e in day.exams if e.accession == accession)
    out = {"accession": accession, "worklist_entries": 0, "images_sent": 0, "images_stored": 0, "note": ""}
    assoc = _associate(host, port)
    try:
        entries = worklist(assoc, accession)
        out["worklist_entries"] = len(entries)
        if len(entries) != 1:
            out["note"] = "no worklist entry: the order has not reached the RIS" if not entries else "more than one worklist entry"
            return out
        entry = entries[0]
        if str(entry.PatientID) != exam.mrn:
            out["note"] = "the worklist entry is for another patient ID"
            return out
        exam = replace(exam, study_instance_uid=str(entry.StudyInstanceUID))
        with tempfile.TemporaryDirectory() as tmp:
            paths = modality.write_study(day.patients[exam.mrn], exam, Path(tmp), referring=f"{exam.ordering_family}^{exam.ordering_given}",
                                         rng=random.Random(zlib.crc32(accession.encode())))
            for path in paths:
                out["images_sent"] += 1
                status = assoc.send_c_store(pydicom.dcmread(path))
                if status is not None and "Status" in status and status.Status == 0x0000:
                    out["images_stored"] += 1
        out["study_instance_uid"] = exam.study_instance_uid
        return out
    finally:
        assoc.release()
