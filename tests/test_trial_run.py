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


# ---- Step 2: E11 reads a range -----------------------------------------------------

def test_e11_allows_extra_images_on_a_minimum_code_and_not_on_an_exact_code(run, tmp_path):
    out, flags, _ = run
    wh = tmp_path / "warehouse"
    shutil.copytree(out / "warehouse", wh)
    procs = {p.cpt: p for p in load_vocab().procedures}
    assert procs["73030"].max_views is None and procs["71046"].max_views == 2
    lines = {l["accession"]: l for l in _rows(wh / "claim_lines.csv") if l["accession"] and l["hcpcs"] != "Q0092"}
    instances = _rows(wh / "dicom_instances.csv")
    by_folder = {}
    for i in instances:
        by_folder.setdefault(i["study_folder"], []).append(i)
    quiet = set().union(*flags.values())

    def pick(cpt):
        for acc, l in sorted(lines.items()):
            rows = by_folder.get(acc, [])
            if l["hcpcs"] == cpt and l["claim_line_id"] not in quiet and len(rows) == procs[cpt].views and all(r["accession"] == acc for r in rows):
                return acc, l["claim_line_id"]
        raise AssertionError(f"no clean {cpt} exam to test on")

    minimum_acc, minimum_line = pick("73030")
    exact_acc, exact_line = pick("71046")
    for acc in (minimum_acc, exact_acc):
        extra = dict(by_folder[acc][0])
        extra["sop_uid"] += ".9"
        instances.append(extra)
    with open(wh / "dicom_instances.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(instances[0].keys()), lineterminator="\n")
        w.writeheader()
        w.writerows(instances)
    audit.run(wh, tmp_path / "audit.duckdb")
    after = corrections.read_flags(tmp_path / "audit.duckdb")["E11"]
    assert exact_line in after        # positive control: the rule sees the extra image
    assert minimum_line not in after  # and does not call it an error on a "minimum of" code
    assert after - flags["E11"] == {exact_line}


def test_the_generator_takes_a_count_inside_every_range():
    for p in load_vocab().procedures:
        assert p.min_views <= p.views and (p.max_views is None or p.views <= p.max_views), p


# ---- Step 3: the views match the side ----------------------------------------------

def test_view_positions_name_the_side_that_was_x_rayed(run):
    assert modality.view_sequence("R", 3) == ["AP", "RL", "RLO"]
    assert modality.view_sequence("L", 3) == ["AP", "LL", "LLO"]
    assert modality.view_sequence(None, 2) == ["AP", "LL"]
    out = run[0]
    side = {o["accession"]: o["laterality"] for o in _rows(out / "orders" / "orders.csv")}
    seen = {"R": set(), "L": set(), "": set()}
    for i in _rows(out / "warehouse" / "dicom_instances.csv"):
        if i["study_folder"] in side:
            seen[side[i["study_folder"]]].add(i["view_position"])
    assert seen["R"] and seen["L"] and seen[""]
    assert seen["R"] <= {"AP", "RL", "RLO"} and "RL" in seen["R"]
    assert seen["L"] <= {"AP", "LL", "LLO"} and "LL" in seen["L"]
    assert seen[""] <= {"AP", "LL", "RLO"}


