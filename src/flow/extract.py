"""Read the written artifacts back into the warehouse tables the audit queries.

This is the review's own extract step, and it reads FILES, never the
generator's memory: the HL7 messages (parsed with python-hl7, which is
version-agnostic and positional), the DICOM headers (pydicom), the FHIR JSON,
the operator's dispatch log and the claim lines. A header the injector changed
is therefore seen exactly as a reviewer would see it.

Two message forms can feed it, chosen with `hl7_version`:

- **2.8** (the default): ADT^A04, OMI^O23 with IPC and PRT, ORU^R01 with PRT,
  ORI^O24 for the order response.
- **2.5.1**: ADT^A04, ORM^O01, ORU^R01 and ORR^O02, the form most nursing-home
  EHRs and RIS still send. The accession is in OBR-18, the ordering provider in
  ORC-12 (OBR-16 as the fallback), the reader in OBR-32, the scheduled time in
  ORC-7.4 and the modality in OBR-24 (IHE RAD TF-2, 4.4 Procedure Scheduled).
  The same path reads a v2.3 message: the fields sit in the same positions.

Both forms give the same warehouse rows, with one exception: the v2.5.1 order
has no Study Instance UID (IHE carries it in a ZDS segment, which this flow
does not write), so `orders.study_uid` is empty on that path. No rule reads it.
`tests/test_hl7_parity.py` holds the two audits equal, record for record.

Output: <out>/warehouse/*.csv, one file per table in docs/data-dictionary.md.
"""
from __future__ import annotations

import json
import shutil
from pathlib import Path

import hl7

from flow import modality, writers

VERSIONS = ("2.8", "2.5.1")

ORDER_COLUMNS = [
    "accession", "placer_order_number", "filler_order_number", "mrn", "control", "order_status", "order_datetime", "scheduled_datetime",
    "cpt", "description", "laterality", "ordering_npi", "reason", "study_uid", "modality", "ordering_family", "ordering_given",
]
REPORT_COLUMNS = ["placer_order_number", "filler_order_number", "mrn", "cpt", "exam_datetime", "report_datetime", "status", "reader_npi", "text"]
ACK_COLUMNS = ["placer_order_number", "filler_order_number", "ack_code", "ack_datetime", "msa_code", "acknowledged_control_id"]
CHANGE_COLUMNS = ["placer_order_number", "accession", "control", "cpt", "change_datetime"]


def _dtm(s: str) -> str:
    s = (s or "").strip()
    if len(s) >= 14:
        return f"{s[0:4]}-{s[4:6]}-{s[6:8]} {s[8:10]}:{s[10:12]}:{s[12:14]}"
    if len(s) >= 8:
        return f"{s[0:4]}-{s[4:6]}-{s[6:8]}"
    return s


def parse(text: str):
    return hl7.parse(text)


def _parse(path: Path):
    return parse(path.read_bytes().decode("utf-8"))


def _field(seg, n: int) -> str:
    try:
        return str(seg[n])
    except IndexError:
        return ""


def _comp(seg, n: int, c: int, rep: int = 0) -> str:
    """Component c (1-based) of repetition rep of field n."""
    try:
        f = seg[n]
        r = f[rep]
        try:
            return str(r[c - 1])
        except IndexError:
            return ""
    except (IndexError, TypeError):
        return ""


def _segments(msg, name: str) -> list:
    try:
        return msg.segments(name)
    except KeyError:
        return []


def _laterality_from_service_text(text: str) -> tuple[str, str]:
    for suffix, side in ((" LT", "L"), (" RT", "R")):
        if text.endswith(suffix):
            return text[: -len(suffix)], side
    return text, ""


def _prt(msg, participation: str):
    for prt in _segments(msg, "PRT"):
        if _comp(prt, 4, 1) == participation:
            return prt
    return None


def _unescape(text: str) -> str:
    return text.replace("\\F\\", "|").replace("\\S\\", "^").replace("\\R\\", "~").replace("\\T\\", "&").replace("\\E\\", "\\")


def patient_rows(m) -> tuple[dict, list[dict]]:
    """ADT^A04, either form: the fields sit in the same positions."""
    pid, pv1 = m.segment("PID"), m.segment("PV1")
    mrn = _comp(pid, 3, 1)
    patient = {"mrn": mrn, "family": _comp(pid, 5, 1), "given": _comp(pid, 5, 2), "birth_date": _dtm(_field(pid, 7)), "sex": _field(pid, 8), "facility_id": _comp(pv1, 3, 1), "admitted": _dtm(_field(pv1, 44))}
    coverage = [
        {"mrn": mrn, "set_id": _field(in1, 1), "payer_id": _comp(in1, 2, 1), "payer_name": _comp(in1, 2, 2), "plan_type": _field(in1, 15), "priority": _field(in1, 22), "member_id": _field(in1, 36), "start_date": _dtm(_field(in1, 12)), "end_date": _dtm(_field(in1, 13))}
        for in1 in _segments(m, "IN1")
    ]
    return patient, coverage


def order_row(m, version: str) -> dict:
    """One order. `version` 2.8 reads OMI^O23; anything older reads ORM^O01."""
    pid, orc, obr = m.segment("PID"), m.segment("ORC"), m.segment("OBR")
    desc, side = _laterality_from_service_text(_comp(obr, 4, 2))
    row = {
        "placer_order_number": _comp(orc, 2, 1), "filler_order_number": _comp(orc, 3, 1), "mrn": _comp(pid, 3, 1),
        "control": _field(orc, 1), "order_status": _field(orc, 5), "order_datetime": _dtm(_field(orc, 9)),
        "cpt": _comp(obr, 4, 1), "description": desc, "laterality": side, "reason": _unescape(_comp(obr, 31, 2)),
    }
    if version == "2.8":
        ipc = m.segment("IPC")
        tq1 = _segments(m, "TQ1")
        op = _prt(m, "OP")
        row.update({
            "accession": _comp(ipc, 1, 1), "scheduled_datetime": _dtm(_field(tq1[0], 7)) if tq1 else "",
            "ordering_npi": _comp(op, 5, 1) if op is not None else "", "ordering_family": _comp(op, 5, 2) if op is not None else "",
            "ordering_given": _comp(op, 5, 3) if op is not None else "", "study_uid": _comp(ipc, 3, 1), "modality": _comp(ipc, 5, 1),
        })
    else:
        who = 12 if _field(orc, 12) else None
        src = (orc, 12) if who else (obr, 16)
        row.update({
            "accession": _field(obr, 18), "scheduled_datetime": _dtm(_comp(orc, 7, 4)),
            "ordering_npi": _comp(src[0], src[1], 1), "ordering_family": _comp(src[0], src[1], 2), "ordering_given": _comp(src[0], src[1], 3),
            "study_uid": "", "modality": _field(obr, 24),
        })
    return row


def report_row(m, version: str) -> dict:
    pid, orc, obr = m.segment("PID"), m.segment("ORC"), m.segment("OBR")
    obx = _segments(m, "OBX")
    if version == "2.8":
        pp = _prt(m, "PP")
        reader = _comp(pp, 5, 1) if pp is not None else ""
    else:
        reader = _comp(obr, 32, 1).split("&")[0]  # NDL: the name is a CNN, ID first
    return {
        "placer_order_number": _comp(orc, 2, 1), "filler_order_number": _comp(orc, 3, 1), "mrn": _comp(pid, 3, 1), "cpt": _comp(obr, 4, 1),
        "exam_datetime": _dtm(_field(obr, 7)), "report_datetime": _dtm(_field(obr, 22)), "status": _field(obr, 25), "reader_npi": reader,
        "text": _field(obx[0], 5) if obx else "",
    }


def ack_row(m) -> dict:
    """ORI^O24 (v2.8) or ORR^O02 (v2.5.1): the answer to an order. Same positions in both."""
    msh, msa, orc = m.segment("MSH"), m.segment("MSA"), m.segment("ORC")
    return {
        "placer_order_number": _comp(orc, 2, 1), "filler_order_number": _comp(orc, 3, 1), "ack_code": _field(orc, 1),
        "ack_datetime": _dtm(_field(msh, 7)), "msa_code": _field(msa, 1), "acknowledged_control_id": _field(msa, 2),
    }


def run(out: Path, *, hl7_version: str = "2.8") -> Path:
    if hl7_version not in VERSIONS:
        raise ValueError(f"hl7_version must be one of {VERSIONS}, not {hl7_version!r}")
    out = Path(out)
    ver = f"v{hl7_version}"
    wh = out / "warehouse"
    if wh.exists():
        shutil.rmtree(wh)
    wh.mkdir()

    # Reference tables and operator files are copied as they are.
    shutil.copy(out / "registry" / "providers.csv", wh / "providers.csv")
    shutil.copy(out / "dispatch" / "dispatch_log.csv", wh / "dispatch.csv")
    shutil.copy(out / "dispatch" / "trips.csv", wh / "trips.csv")
    shutil.copy(out / "claims" / "claim_lines.csv", wh / "claim_lines.csv")

    # Registration and coverage from the ADT^A04 messages.
    patients, coverage = [], []
    for f in sorted((out / "hl7" / "adt" / ver).glob("*.hl7")):
        p, cov = patient_rows(_parse(f))
        patients.append(p)
        coverage += cov
    writers.write_csv(wh / "patients.csv", patients, ["mrn", "family", "given", "birth_date", "sex", "facility_id", "admitted"])
    writers.write_csv(wh / "coverage.csv", coverage, ["mrn", "set_id", "payer_id", "payer_name", "plan_type", "priority", "member_id", "start_date", "end_date"])

    # Orders from OMI^O23 (v2.8) or ORM^O01 (v2.5.1).
    orders = [order_row(_parse(f), hl7_version) for f in sorted((out / "hl7" / "orders" / ver).glob("*.hl7"))]
    writers.write_csv(wh / "orders.csv", orders, ORDER_COLUMNS)

    # The supplier's answer to each order, and any changed order.
    acks = [ack_row(_parse(f)) for f in sorted((out / "hl7" / "acks" / ver).glob("*.hl7"))]
    writers.write_csv(wh / "order_acks.csv", acks, ACK_COLUMNS)
    changes = []
    for f in sorted((out / "hl7" / "order_changes" / ver).glob("*.hl7")):
        m = _parse(f)
        o = order_row(m, hl7_version)
        changes.append({"placer_order_number": o["placer_order_number"], "accession": o["accession"], "control": o["control"], "cpt": o["cpt"], "change_datetime": _dtm(_field(m.segment("MSH"), 7))})
    writers.write_csv(wh / "order_changes.csv", changes, CHANGE_COLUMNS)

    # Reports from the ORU^R01 messages.
    reports = [report_row(_parse(f), hl7_version) for f in sorted((out / "hl7" / "reports" / ver).glob("*.hl7"))]
    writers.write_csv(wh / "reports.csv", reports, REPORT_COLUMNS)

    # DICOM headers.
    paths = sorted((out / "dicom").rglob("*.dcm"))
    rows = modality.read_headers(paths)
    for r in rows:
        r["study_folder"] = Path(r["path"]).parent.name
        r["study_datetime"] = _dtm(r["study_datetime"])
    writers.write_csv(wh / "dicom_instances.csv", rows, ["study_folder", "accession", "patient_id", "patient_name", "birth_date", "sex", "study_uid", "series_uid", "sop_uid", "study_datetime", "body_part_examined", "body_part_tag_present", "laterality", "image_laterality", "view_position", "modality", "referring_physician"])

    # FHIR.
    studies, drs = [], []
    for f in sorted((out / "fhir").glob("*.json")) if (out / "fhir").exists() else []:
        b = json.loads(f.read_text(encoding="utf-8"))
        st, dr = b["ImagingStudy"], b["DiagnosticReport"]
        acsn = next((i["value"] for i in st.get("identifier", []) if i.get("type", {}).get("coding", [{}])[0].get("code") == "ACSN"), "")
        series = st["series"][0]
        studies.append({"accession": acsn, "study_uid": st["identifier"][0]["value"].replace("urn:oid:", ""), "based_on": st["basedOn"][0]["reference"], "number_of_instances": st["numberOfInstances"], "body_site": series["bodySite"]["code"], "laterality_code": series.get("laterality", {}).get("code", ""), "started": st["started"]})
        drs.append({"accession": dr["identifier"][0]["value"], "status": dr["status"], "effective": dr["effectiveDateTime"], "issued": dr["issued"], "conclusion": dr["conclusion"], "imaging_study": dr["imagingStudy"][0]["reference"]})
    writers.write_csv(wh / "fhir_imagingstudy.csv", studies, ["accession", "study_uid", "based_on", "number_of_instances", "body_site", "laterality_code", "started"])
    writers.write_csv(wh / "fhir_diagnosticreport.csv", drs, ["accession", "status", "effective", "issued", "conclusion", "imaging_study"])
    return wh
