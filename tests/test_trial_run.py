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


# ---- Step 5: E13 to E15 ------------------------------------------------------------

def test_the_new_rules_catch_their_core_plants_and_nothing_unexplained(run):
    _, _, report = run
    for rule in audit.NEW_RULES:
        row = report["types"][rule]
        assert row["planted"] > 0 and row["caught"] == row["planted"], (rule, row)
        assert row["flags_unexplained"] == 0, (rule, row)
    for rule in audit.RULES:
        assert report["types"][rule]["flags_unexplained"] == 0, rule


def test_the_new_rules_stay_silent_on_their_negative_controls(run):
    out, flags, report = run
    controls = _rows(out / "truth" / "negative_controls.csv")
    assert {c["rule"] for c in controls} == {"E13", "E15"}
    for c in controls:
        assert c["record_key"] not in flags[c["rule"]], c
    assert all(v["built"] > 0 and v["flagged"] == 0 for v in report["negative_controls"].values())
    # The controls are the real thing: a declined order on file, and a billed code that differs from the first order.
    acks = {a["placer_order_number"]: a["ack_code"] for a in _rows(out / "warehouse" / "order_acks.csv")}
    orders = {o["accession"]: o for o in _rows(out / "warehouse" / "orders.csv")}
    lines = {l["claim_line_id"]: l for l in _rows(out / "warehouse" / "claim_lines.csv")}
    for c in controls:
        if c["rule"] == "E13":
            assert acks[orders[c["record_key"]]["placer_order_number"]] == "UA"
        else:
            l = lines[c["record_key"]]
            assert l["hcpcs"] != orders[l["accession"]]["cpt"]


def test_new_plants_stay_out_of_the_core_count_and_off_the_core_plants(run):
    out, _, report = run
    truth = _rows(out / "truth" / "planted_errors.csv")
    manifest = json.loads((out / "MANIFEST.json").read_text(encoding="utf-8"))
    core = [t for t in truth if t["hop"] != "cascade" and t["error_id"] in audit.RULES]
    new = [t for t in truth if t["hop"] != "cascade" and t["error_id"] in audit.NEW_RULES]
    assert manifest["counts"]["planted"] == len(core) and manifest["counts"]["planted_new_types"] == len(new) > 0
    assert sum(report["types"][r]["planted"] + report["types"][r]["holdout_planted"] for r in audit.RULES) == len(core)
    assert not {t["record_key"] for t in new} & {t["record_key"] for t in truth if t["error_id"] in audit.RULES}


def test_every_performed_order_is_answered_and_a_declined_one_was_never_an_exam(run):
    out = run[0]
    orders = _rows(out / "warehouse" / "orders.csv")
    acks = {a["placer_order_number"]: a for a in _rows(out / "warehouse" / "order_acks.csv")}
    dispatched = {d["accession"] for d in _rows(out / "warehouse" / "dispatch.csv")}
    assert {a["ack_code"] for a in acks.values()} == {"OK", "UA"}
    for o in orders:
        if o["accession"] in dispatched:
            assert acks[o["placer_order_number"]]["ack_code"] == "OK"
    declined = [o for o in orders if acks.get(o["placer_order_number"], {}).get("ack_code") == "UA"]
    assert declined and not {o["accession"] for o in declined} & dispatched
    assert all(a["msa_code"] == "AA" and a["acknowledged_control_id"] for a in acks.values())


# ---- Step 4: the corrections stage -------------------------------------------------

@pytest.fixture(scope="module")
def fixed(run, tmp_path_factory):
    out, flags, _ = run
    reports = tmp_path_factory.mktemp("reports")
    before = {p: hashlib.sha256((out / p).read_bytes()).hexdigest() for p in ("claims/claim_lines.csv",)}
    summary = corrections.run(out, reports)
    return out, flags, summary, reports, before


def test_fixes_create_no_new_flags_and_leave_the_generated_files_alone(fixed):
    out, _, summary, _, before = fixed
    assert summary["new_flags"] == []
    assert hashlib.sha256((out / "claims" / "claim_lines.csv").read_bytes()).hexdigest() == before["claims/claim_lines.csv"]
    manifest = json.loads((out / "MANIFEST.json").read_text(encoding="utf-8"))["sha256"]
    log = _rows(out / "corrected-approved" / "corrections-log.csv")
    assert log
    for entry in log:
        if entry["kind"] == "dicom":
            for p in sorted((out / "dicom" / entry["target"]).glob("*.dcm")):
                rel = p.relative_to(out).as_posix()
                assert hashlib.sha256(p.read_bytes()).hexdigest() == manifest[rel], rel


def test_only_e03_is_applied_without_a_person_and_never_a_claim(fixed):
    out, flags, summary, _, _ = fixed
    causes = _rows(out / "corrections.csv")
    assert {c["rule"] for c in causes if c["mode"] == "auto"} == {"E03"}
    auto_log = _rows(out / "corrected-auto" / "corrections-log.csv")
    assert auto_log and {e["kind"] for e in auto_log} == {"dicom"} and {e["rule"] for e in auto_log} == {"E03"}
    assert (out / "corrected-auto" / "claims" / "claim_lines.csv").read_bytes() == (out / "claims" / "claim_lines.csv").read_bytes()
    for rule, v in summary["by_rule"].items():
        if rule != "E03":
            assert v["corrected-auto"]["cleared"] == 0, rule
    assert summary["by_rule"]["E03"]["corrected-auto"]["cleared"] == summary["by_mode"]["auto"]["flags"] > 0
    # The header really changed in the copy.
    entry = auto_log[0]
    ds = pydicom.dcmread(next((out / "corrected-auto" / "dicom" / entry["target"]).glob("*.dcm")), stop_before_pixels=True)
    assert ds.BodyPartExamined == json.loads(entry["changes"])["BodyPartExamined"]


def test_every_flag_has_one_root_cause_row_and_approved_drafts_clear(fixed):
    out, flags, summary, reports, _ = fixed
    causes = _rows(out / "corrections.csv")
    assert set(causes[0]) == set(corrections.COLUMNS)
    assert sum(int(c["line_count"]) for c in causes) == sum(len(v) for v in flags.values()) == summary["flags_before"]
    assert len(causes) < summary["flags_before"]
    assert {c["mode"] for c in causes} == set(corrections.MODES)
    assert all(c["who"] and c["what_is_wrong"] and c["suggested_fix"] for c in causes)
    assert all(c["clears_with"] for c in causes if c["mode"] == "cascade")
    draft = summary["by_mode"]["draft"]
    assert draft["corrected-auto"] == 0 and draft["corrected-approved"] == draft["flags"] > 0
    assert summary["by_mode"]["person"]["corrected-approved"] == 0
    for rule in ("E01", "E07", "E08", "E11"):
        assert summary["by_rule"][rule]["corrected-approved"]["left"] == 0, rule
    text = (reports / "trial-run.md").read_text(encoding="utf-8")
    assert "SYNTHETIC" in text and "## By rule" in text and "## By mode" in text
    sample = _rows(reports / "corrections-sample.csv")
    assert sample and {r["rule"] for r in sample} == {c["rule"] for c in causes}


def test_the_committed_sample_masks_every_npi(fixed):
    out, _, _, reports, _ = fixed
    full = _rows(out / "corrections.csv")
    shown = _rows(reports / "corrections-sample.csv")
    # Positive control: the full table does carry NPIs, so an empty search below means masked, not absent.
    assert any(corrections._NPI_SHAPE.search(v) for r in full for v in r.values())
    assert not any(corrections._NPI_SHAPE.search(v) for r in shown for v in r.values())
    assert any("******" in r["after"] for r in shown if r["rule"] == "E08")

