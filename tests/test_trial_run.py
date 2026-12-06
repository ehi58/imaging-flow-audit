"""The trial run: the older HL7 form gives the same audit, E11 reads a range,
E13 to E15 catch their plants and stay silent on their negative controls, and
the corrections stage clears what it says it clears without breaking anything.

One two-month injected run feeds every test here.
"""
import csv
import hashlib
import json
import shutil
from datetime import date

import pydicom
import pytest

from flow import audit, corrections, extract, field_notes, hl7_spec, modality, pipeline
from flow import hl7_messages as hm
from flow.vocab import load as load_vocab

WINDOW = (date(2025, 1, 1), date(2025, 2, 28))


def _rows(path):
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


@pytest.fixture(scope="module")
def run(tmp_path_factory):
    out = tmp_path_factory.mktemp("trial")
    pipeline.generate(seed=91, window=WINDOW, out_dir=out, inject=True, validate=False)
    wh = pipeline.extract(out, "2.8")
    audit.run(wh, out / "audit.duckdb")
    flags = corrections.read_flags(out / "audit.duckdb")
    report = audit.score(out / "audit.duckdb", out / "truth" / "planted_errors.csv", wh, out / "recall.md")
    return out, flags, report


# ---- Step 1: the v2.5.1 path -------------------------------------------------------

def test_the_v251_extract_gives_the_same_flags_record_for_record(run, tmp_path):
    out, flags_28, _ = run
    # Positive control: the comparison is between two non-empty sets for every rule.
    assert all(flags_28[r] for r in audit.RULES + audit.NEW_RULES), {r: len(v) for r, v in flags_28.items()}
    wh28 = tmp_path / "wh28"
    shutil.copytree(out / "warehouse", wh28)
    try:
        wh = pipeline.extract(out, "2.5.1")
        audit.run(wh, tmp_path / "audit251.duckdb")
        flags_251 = corrections.read_flags(tmp_path / "audit251.duckdb")
        orders_251 = _rows(wh / "orders.csv")
        tables = {t: (_rows(wh28 / f"{t}.csv"), _rows(wh / f"{t}.csv")) for t in ("patients", "coverage", "reports", "order_acks", "order_changes")}
    finally:
        pipeline.extract(out, "2.8")  # leave the shared run as the other tests expect it
    assert flags_251 == flags_28
    # The tables agree too, apart from the one field the older order does not carry.
    for name, (a, b) in tables.items():
        assert a == b, name
    orders_28 = _rows(wh28 / "orders.csv")
    assert len(orders_28) == len(orders_251)
    same = [c for c in extract.ORDER_COLUMNS if c not in ("study_uid", "reason")]
    assert [{c: o[c] for c in same} for o in orders_28] == [{c: o[c] for c in same} for o in orders_251]
    assert all(o["study_uid"] == "" for o in orders_251) and all(o["study_uid"] for o in orders_28)
    # A reason of spaces only is the last field of the last segment in ORM^O01, and the parser drops trailing blanks.
    assert all(a["reason"].strip() == b["reason"].strip() for a, b in zip(orders_28, orders_251))


def test_the_extract_refuses_a_version_it_has_no_path_for(run):
    with pytest.raises(ValueError):
        extract.run(run[0], hl7_version="2.4")


def test_a_v23_order_reads_through_the_v251_path():
    v = load_vocab()
    text = hm.order_v23(field_notes.PATIENT, field_notes.ORDER, v, control_id="ORD0000001", now=field_notes.NOW)
    msh = text.split("\r")[0].split("|")
    assert msh[11] == "2.3" and msh[8] == "ORM^O01"
    old = extract.order_row(extract.parse(text), "2.3")
    new = extract.order_row(extract.parse(hm.order_v251(field_notes.PATIENT, field_notes.ORDER, v, control_id="ORD0000001", now=field_notes.NOW)), "2.5.1")
    assert old == new
    assert old["accession"] == "ACC00000001" and old["ordering_npi"] == "1234567893" and old["scheduled_datetime"] == "2025-03-04 10:00:00" and old["modality"] == "DX"
    # The differences are in the standard's tables, not in the positions.
    diffs = dict((f"{seg}-{n}", (a, b)) for seg, n, a, b in field_notes.v23_differences())
    assert diffs["OBR-32"] == ("CM_NDL", "NDL") and diffs["MSH-9"] == ("CM_MSG", "MSG")
    assert hl7_spec.field_info("2.3", "OBR", 18).datatype == hl7_spec.field_info("2.5.1", "OBR", 18).datatype == "ST"


