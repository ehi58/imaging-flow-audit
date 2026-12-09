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
    assert {"auto", "draft", "person", "cascade"} <= {c["mode"] for c in causes} <= set(corrections.MODES)
    assert all(c["who"] and c["what_is_wrong"] and c["suggested_fix"] for c in causes)
    assert all(c["clears_with"] for c in causes if c["mode"] == "cascade")
    draft = summary["by_mode"]["draft"]
    assert draft["corrected-auto"] == 0 and draft["corrected-approved"] == draft["flags"] > 0
    assert summary["by_mode"]["person"]["corrected-approved"] == 0
    for rule in ("E01", "E07", "E08", "E11"):
        held = sum(int(c["line_count"]) for c in causes if c["rule"] == rule and c["mode"] == "held")
        assert summary["by_rule"][rule]["corrected-approved"]["left"] == held, rule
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



# ---- New flags after the fixes: uncovered or created -------------------------------

def test_a_new_flag_is_uncovered_only_when_the_rule_did_not_check_the_record_before():
    before = {"E11": {"LN1"}, "E02": set()}
    after = {"E11": {"LN1", "LN2"}, "E02": set()}
    assert corrections.label_new_flag("E11", "LN2", before, after) == "uncovered"
    assert corrections.label_new_flag("E11", "LN1", before, after) == "created"  # the rule checked it before and passed it
    assert corrections.label_new_flag("E11", "LN3", before, after) == "created"  # the rule does not check it after either
    assert corrections.label_new_flag("E05", "LN2", before, after) == "created"  # E05 reads every line, so nothing hides from it
    flags = [{"rule": "E11", "record_key": "LN2", "label": "uncovered", "copy": c} for c in corrections.COPIES] + [{"rule": "E05", "record_key": "LN2", "label": "created", "copy": "corrected-approved"}]
    assert corrections.new_flag_counts(flags) == {"created": 1, "uncovered": 1}  # one flag seen in both copies is one flag


def test_the_checked_sets_hold_every_flag_and_leave_out_an_exam_with_no_study(run):
    out, flags, _ = run
    checked = corrections.read_checked(out / "audit.duckdb")
    assert set(checked) == set(corrections.CHECKED_SQL) == {"E02", "E11"}
    for rule, keys in checked.items():
        assert flags[rule] and flags[rule] <= keys, rule  # a rule flags only records it read
    # The other side: an exam whose study sits under another accession is not read by E11.
    linked = {i["accession"] for i in _rows(out / "warehouse" / "dicom_instances.csv")}
    lines = [l for l in _rows(out / "warehouse" / "claim_lines.csv") if l["accession"] and l["hcpcs"] != "Q0092"]
    unlinked = {l["claim_line_id"] for l in lines if l["accession"] not in linked}
    assert unlinked and not unlinked & checked["E11"]
    assert {l["claim_line_id"] for l in lines} - unlinked == checked["E11"]


def test_the_scorer_keeps_an_uncovered_flag_only_when_a_planted_error_matches(tmp_path):
    truth = tmp_path / "planted_errors.csv"
    cols = ["record_key", "record_type", "error_id", "variant", "holdout", "hop", "field", "before", "after"]
    rows = [
        ["LN2", "claim_line_id", "E11", "single_view_billed_two_images", "0", "claim", "hcpcs", "71046", "71045"],
        ["ACC1", "accession", "E02", "side_swapped", "0", "image", "ImageLaterality", "L", "R"],
        ["LN7", "claim_line_id", "E12", "solo_fee_at_shared_stop", "0", "claim", "hcpcs", "R0075", "R0070"],
    ]
    with open(truth, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(cols)
        w.writerows(rows)
    wh = tmp_path / "warehouse"
    wh.mkdir()
    (wh / "dicom_instances.csv").write_text("study_uid,study_folder\n1.2.3,ACC1\n", encoding="utf-8")
    new = [
        {"copy": "corrected-approved", "rule": "E11", "record_key": "LN2", "label": "uncovered"},   # its own plant: stays
        {"copy": "corrected-approved", "rule": "E02", "record_key": "1.2.3", "label": "uncovered"},  # a study, matched through its exam: stays
        {"copy": "corrected-approved", "rule": "E11", "record_key": "LN9", "label": "uncovered"},   # no plant: created
        {"copy": "corrected-approved", "rule": "E11", "record_key": "LN7", "label": "uncovered"},   # another rule's plant: created
        {"copy": "corrected-approved", "rule": "E12", "record_key": "LN7", "label": "created"},     # the scorer cannot clear a created flag
    ]
    scored = audit.score_new_flags(new, truth, wh)
    assert [n["label"] for n in scored] == ["uncovered", "uncovered", "created", "created", "created"]
    assert all(n["why"] for n in scored) and "single_view_billed_two_images" in scored[0]["why"]
    assert corrections.new_flag_counts(scored) == {"created": 3, "uncovered": 2}
    assert [n["label"] for n in new] == ["uncovered"] * 4 + ["created"]  # the input is not edited


def _write_truth(path, rows):
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["record_key", "record_type", "error_id", "variant", "holdout", "hop", "field", "before", "after"])
        w.writerows(rows)
    return path


@pytest.fixture(scope="module")
def overlap(run, tmp_path_factory):
    """A copy of the run with errors stacked on purpose, then the whole corrections stage on it.

    An E11 error is put behind an E01 error: the exam's study sits under another
    accession, and its claim line gets a code the image count does not fit.

    An E07 error is put beside an E05 error: a resident's primary member ID is
    bad (E05 flags it on one claim), and another claim of the same resident is
    billed to the secondary payer. The E07 fix would write the bad member ID.
    """
    out, flags, _ = run
    src = tmp_path_factory.mktemp("overlap") / "run"
    corrections._copy_tree(out, src)
    world = corrections.World.load(out / "warehouse", flags, 24)
    causes = corrections.root_causes(world)
    quiet = set().union(*flags.values())
    picked = {}
    for c in causes:
        if c.rule != "E01" or c.mode != "draft":
            continue
        tc = [l for l in world.lines_by_accession.get(c.after, []) if l["hcpcs"] != "Q0092"]
        n = world.studies[c.record_key]["instances"]
        if len(tc) == 1 and tc[0]["claim_line_id"] not in quiet and n in (1, 2):
            picked["masked_line"] = tc[0]["claim_line_id"]
            picked["masked_code"] = "71046" if n == 1 else "71045"  # exactly two views on one image, or one view on two
            break
    assert picked, "no E01 draft with a quiet claim line to test on"
    for c in causes:
        if c.rule != "E05" or c.mode != "person" or " " in c.mrn:
            continue
        claims = sorted({world.lines[k]["claim_id"] for k in c.lines})
        if len(claims) < 2:
            continue
        lines = world.lines_by_claim[claims[-1]]
        ids_ = {l["claim_line_id"] for l in lines}
        dos = lines[0]["date_of_service"]
        primary = world.expected_primary(c.mrn, dos)
        second = [cv for cv in world.coverage_in_force(c.mrn, dos, priority="2") if world.member_id_ok(cv["member_id"], cv["payer_id"])]
        if primary and second and {l["payer_id"] for l in lines} == {primary["payer_id"]} and ids_ <= flags["E05"] \
                and not ids_ & (flags["E06"] | flags["E07"]) and picked["masked_line"] not in ids_:
            picked.update(held_claim=claims[-1], held_lines=sorted(ids_), secondary=(second[0]["payer_id"], second[0]["member_id"]),
                          questioned=(primary["payer_id"], primary["member_id"]), waits_for=f"E05 {c.record_key}")
            break
    assert "held_claim" in picked, "no resident with a bad primary member ID on two claims to test on"
    rows = _rows(src / "claims" / "claim_lines.csv")
    for r in rows:
        if r["claim_line_id"] == picked["masked_line"]:
            r["hcpcs"] = picked["masked_code"]
        if r["claim_id"] == picked["held_claim"]:
            r["payer_id"], r["member_id"] = picked["secondary"]
    with open(src / "claims" / "edited.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()), lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
    data = (src / "claims" / "edited.csv").read_bytes()
    (src / "claims" / "edited.csv").unlink()
    corrections._replace(src / "claims" / "claim_lines.csv", data)  # never through the hard link to the shared run
    manifest = json.loads((out / "MANIFEST.json").read_text(encoding="utf-8"))
    manifest["sha256"]["claims/claim_lines.csv"] = hashlib.sha256(data).hexdigest()
    (src / "MANIFEST.json").write_text(json.dumps(manifest), encoding="utf-8")
    wh = pipeline.extract(src, "2.8")
    audit.run(wh, src / "audit.duckdb")
    before = corrections.read_flags(src / "audit.duckdb")
    checked = corrections.read_checked(src / "audit.duckdb")
    summary = corrections.run(src, None)
    return src, before, checked, summary, picked


def test_an_error_hidden_behind_another_is_uncovered_by_the_fix_and_not_created(overlap, run, tmp_path):
    src, before, checked, summary, picked = overlap
    line = picked["masked_line"]
    # The shared run was not edited.
    assert {l["claim_line_id"]: l for l in _rows(run[0] / "claims" / "claim_lines.csv")}[line]["hcpcs"] != picked["masked_code"]
    # Before the fix E11 does not read the line, so it cannot flag it.
    assert line not in checked["E11"] and line not in before["E11"]
    new = {(n["copy"], n["rule"], n["record_key"]): n["label"] for n in summary["new_flags"]}
    assert new[("corrected-approved", "E11", line)] == "uncovered"
    assert ("corrected-auto", "E11", line) not in new  # E01 is a draft, so the auto copy leaves the study where it was
    assert line in corrections.read_checked(src / "corrected-approved" / "audit.duckdb")["E11"]
    assert [n for n in summary["new_flags"] if n["label"] == "created"] == []
    # The scorer: uncovered stands when a planted error matches the flag, and becomes created when none does.
    plant = [line, "claim_line_id", "E11", "single_view_billed_two_images", "0", "claim", "hcpcs", "", picked["masked_code"]]
    kept = audit.score_new_flags(summary["new_flags"], _write_truth(tmp_path / "with.csv", [plant]), src / "warehouse")
    assert corrections.new_flag_counts(kept) == {"created": 0, "uncovered": 1}
    dropped = audit.score_new_flags(summary["new_flags"], _write_truth(tmp_path / "without.csv", []), src / "warehouse")
    assert corrections.new_flag_counts(dropped) == {"created": 1, "uncovered": 0}


# ---- A draft may not write a value that another open flag questions ----------------

def test_a_draft_that_would_write_a_questioned_member_id_is_held_and_nothing_new_is_flagged(overlap):
    src, before, _, summary, picked = overlap
    lines = set(picked["held_lines"])
    payer, member = picked["questioned"]
    # The overlap is real. The claim went to the wrong payer, and its own member ID is fine there.
    assert lines <= before["E07"] and not lines & before["E05"]
    # Positive control: E05 flags the value the E07 fix would write, today, on another claim of the resident.
    wh_lines = _rows(src / "warehouse" / "claim_lines.csv")
    assert any(l["claim_line_id"] in before["E05"] and (l["payer_id"], l["member_id"]) == (payer, member) and l["claim_line_id"] not in lines for l in wh_lines)
    row = [c for c in _rows(src / "corrections.csv") if c["rule"] == "E07" and c["record_key"] == picked["held_claim"]]
    assert len(row) == 1
    row = row[0]
    assert row["mode"] == "held" and row["waits_for"] == picked["waits_for"] and row["line_count"] == str(len(lines))
    assert member in row["suggested_fix"] and "E05" in row["suggested_fix"] and "Clear that flag first" in row["suggested_fix"]
    # Held means not applied, in either copy.
    for name in corrections.COPIES:
        log = _rows(src / name / "corrections-log.csv")
        assert log and not any(e["target"] in lines or e["record_key"] == picked["held_claim"] for e in log)
        copy_lines = {l["claim_line_id"]: l for l in _rows(src / name / "claims" / "claim_lines.csv")}
        assert all((copy_lines[k]["payer_id"], copy_lines[k]["member_id"]) == picked["secondary"] for k in lines)
    # The re-audit: the E07 flags wait, and no rule flags anything it had passed.
    after = corrections.read_flags(src / "corrected-approved" / "audit.duckdb")
    assert lines <= after["E07"] and not lines & after["E05"]
    assert [n for n in summary["new_flags"] if n["label"] == "created"] == []
    held = [c for c in _rows(src / "corrections.csv") if c["mode"] == "held"]
    assert summary["held"] == {"root_causes": len(held), "lines": sum(int(c["line_count"]) for c in held)}
    assert summary["by_mode"]["held"]["corrected-approved"] == 0  # a held draft clears nothing
    # Other drafts were still applied.
    assert summary["by_mode"]["draft"]["corrected-approved"] == summary["by_mode"]["draft"]["flags"] > 0


def _world(**kw):
    empty = dict(orders={}, lines={}, lines_by_claim={}, lines_by_accession={}, coverage=[], providers=[], studies={}, studies_by_accession={},
                 stops={}, dispatch=set(), procedures={}, body_part_terms=set(), reports={}, payers={}, sla_hours=24, flags={}, answers={})
    return corrections.World(**{**empty, **kw})


def _cause(rule, key, mode, flags, actions=()):
    return corrections.Cause(rule, key, "MRN1", sorted(flags), "wrong", "fix it", mode, "someone", flags=set(flags), actions=list(actions))


def test_the_hold_covers_a_member_id_a_coverage_an_npi_and_an_accession():
    A = corrections.Action
    line = lambda i, payer, member: {"claim_line_id": i, "mrn": "MRN1", "payer_id": payer, "member_id": member, "date_of_service": "2025-01-05"}  # noqa: E731
    w = _world(
        lines={"L1": line("L1", "MAA", "MAA1"), "L2": line("L2", "CPA", "CPA1"), "L3": line("L3", "MCD", "MCD1"), "L4": line("L4", "MCR", "MCR1")},
        orders={"ACC1": {"ordering_npi": "1234567893"}, "ACC2": {"ordering_npi": ""}},
        studies={"S1": {"accession": "ACC9"}},
    )
    causes = [
        _cause("E05", "MAA:MAA1", "person", {"L1"}),   # questions member ID MAA1 with MAA
        _cause("E06", "MRN1:MCD", "person", {"L3"}),   # questions MCD coverage for MRN1 on the date
        _cause("E08", "ACC1", "person", {"ACC1"}),     # questions NPI 1234567893
        _cause("E01", "S1", "person", {"S1"}),         # questions accession ACC9
        _cause("E07", "CLM-member", "draft", {"L2"}, [A("claim", "L2", {"payer_id": "MAA", "member_id": "MAA1"})]),
        _cause("E07", "CLM-coverage", "draft", {"L4"}, [A("claim", "L4", {"payer_id": "MCD", "member_id": "MCD7"})]),
        _cause("E08", "ACC2", "draft", {"ACC2"}, [A("hl7_orderer", "ACC2", {"npi": "1234567893"})]),
        _cause("E01", "S2", "draft", {"S2"}, [A("dicom", "ACC2", {"AccessionNumber": "ACC9"})]),
        _cause("E11", "L4", "draft", {"L4"}, [A("claim", "L4", {"hcpcs": "71045", "charge": "70.0"})]),  # writes nothing that is questioned
    ]
    w.studies["S2"] = {"accession": "ACC8"}
    out = {c.record_key: c for c in corrections.hold_questioned(w, causes)}
    assert {k: (c.mode, c.waits_for) for k, c in out.items() if c.mode in ("draft", "held")} == {
        "CLM-member": ("held", "E05 MAA:MAA1"), "CLM-coverage": ("held", "E06 MRN1:MCD"),
        "ACC2": ("held", "E08 ACC1"), "S2": ("held", "E01 S1"), "L4": ("draft", ""),
    }
    assert all(c.waits_for.split()[0] in c.suggested_fix and "Clear that flag first" in c.suggested_fix for c in out.values() if c.mode == "held")
    assert {c.mode for c in causes[:4]} == {"person"}  # the flags that question are not changed


def test_a_root_cause_does_not_hold_its_own_draft_and_a_cascade_questions_nothing():
    A = corrections.Action
    line = lambda i, payer, member: {"claim_line_id": i, "mrn": "MRN1", "payer_id": payer, "member_id": member, "date_of_service": "2025-01-05"}  # noqa: E731
    w = _world(lines={"L1": line("L1", "MAA", "MAA1"), "L2": line("L2", "CPA", "MAA1"), "L3": line("L3", "MCR", "MCR1")})
    own = _cause("E05", "MAA:MAA1", "draft", {"L1"}, [A("claim", "L1", {"member_id": "MAA1"})])       # questions and writes the same value
    shadow = _cause("E05", "CLM1", "cascade", {"L2"})                                                 # a shadow of E07: CPA with MAA1
    other = _cause("E07", "CLM2", "draft", {"L3"}, [A("claim", "L3", {"payer_id": "CPA", "member_id": "MAA1"})])
    corrections.hold_questioned(w, [own, shadow, other])
    assert own.mode == "draft" and other.mode == "draft" and shadow.mode == "cascade"
    # Control: the same value does hold the draft when a flag with a fix of its own questions it.
    shadow.mode = "person"
    corrections.hold_questioned(w, [own, shadow, other])
    assert other.mode == "held" and other.waits_for == "E05 CLM1"


def test_the_report_gives_the_three_numbers_created_uncovered_and_held(overlap, tmp_path):
    src, _, _, summary, picked = overlap
    plant = [picked["masked_line"], "claim_line_id", "E11", "single_view_billed_two_images", "0", "claim", "hcpcs", "", picked["masked_code"]]
    scored = dict(summary, new_flags=audit.score_new_flags(summary["new_flags"], _write_truth(tmp_path / "truth.csv", [plant]), src / "warehouse"), new_flags_scored=True)
    corrections.write_reports(src, scored, tmp_path, "A test run.")
    text = (tmp_path / "trial-run.md").read_text(encoding="utf-8")
    held = summary["held"]
    assert held["root_causes"] >= 1
    assert "- Created: **0**" in text and "- Uncovered: **1**" in text
    assert f"- Held: **{held['root_causes']}** ({held['lines']} lines)" in text
    assert f"| corrected-approved | E11 | {picked['masked_line']} | uncovered | Planted E11 `single_view_billed_two_images`" in text
    assert f"| E07 | {picked['held_claim']} | {len(picked['held_lines'])} | {picked['waits_for']} |" in text
    assert "root causes (auto / draft / held / person / cascade)" in text and "The scorer checked each uncovered flag" in text
    # With no matching plant the same flag is counted as created, and the report says so.
    unscored = dict(summary, new_flags=audit.score_new_flags(summary["new_flags"], _write_truth(tmp_path / "none.csv", []), src / "warehouse"), new_flags_scored=True)
    assert "- Created: **1**" in corrections.render(unscored, _rows(src / "corrections.csv"))
    sample = _rows(tmp_path / "corrections-sample.csv")
    assert any(r["mode"] == "held" and r["waits_for"] for r in sample)
