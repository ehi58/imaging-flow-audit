"""The sample settings check report: the three files agree with each other. No engine needed; these run in CI.

numbers.json comes from the runs on the lab PC. The CSV and the PDF are written from it alone.
"""
from __future__ import annotations

import csv
import importlib.util
import io
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for p in (str(ROOT), str(ROOT / "src")):
    if p not in sys.path:
        sys.path.insert(0, p)

from review.pdf import read_text  # noqa: E402

OUT = ROOT / "reports" / "sample-settings-check"
spec = importlib.util.spec_from_file_location("build_sample_settings_check", ROOT / "scripts" / "build_sample_settings_check.py")
builder = importlib.util.module_from_spec(spec)
spec.loader.exec_module(builder)
NUMBERS = json.loads((OUT / "numbers.json").read_text(encoding="utf-8"))


def test_the_committed_csv_and_pdf_are_what_the_numbers_give():
    assert (OUT / "findings.csv").read_text(encoding="utf-8") == builder.findings_csv(NUMBERS)
    assert (OUT / "summary.pdf").read_bytes() == builder.summary_pdf(NUMBERS, builder.DEFAULT_FOOTER)


def test_every_file_says_it_is_made_up():
    assert NUMBERS["made_up_data"] is True and "made up" in NUMBERS["label"]
    assert (OUT / "findings.csv").read_text(encoding="utf-8").startswith('"Made-up client and made-up messages.')
    pages = read_text((OUT / "summary.pdf").read_bytes())
    assert len(pages) == 2
    for page in pages:
        assert page[0] == builder.DEFAULT_FOOTER and page[0].startswith("Made-up client and made-up messages.")
    assert any(builder.MADE_UP in line for line in pages[0])


def test_the_numbers_add_up():
    n = NUMBERS
    assert n["planted"] == len(n["findings"]) == 8 and n["found"] == sum(f["found"] for f in n["findings"])
    assert n["sent_in_one_run"] == {"orders": 69, "reports": 20, "orders_of_the_website_page": 40}
    runs = n["runs"]
    assert runs["runs_in_all"] == runs["runs_on_4_5_2"] + runs["runs_on_4_7_0"] and runs["runs_on_4_5_2"] == runs["channel_sets"] * len(n["seeds"])
    assert runs["orders_sent_in_all"] == runs["runs_in_all"] * 69 and runs["reports_sent_in_all"] == runs["runs_in_all"] * 20
    sealed = n["sealed"]
    assert sealed["cases"] == len(sealed["each"]) == sealed["found"] + len(sealed["missed"])
    assert sealed["missed"] == [c["number"] for c in sealed["each"] if not (c["found_seed_1"] and c["found_seed_2"])]
    assert sum(n["website_page"]["orders_in"].values()) == 40
    assert sum(n["first_try"]["by_version"].values()) == n["first_try"]["stat_orders_it_broke"]


def test_a_control_never_fails_and_a_change_creates_nothing():
    n = NUMBERS
    assert all(v == 0 for seed in n["controls"].values() for v in seed.values())
    assert all(v["tests_failing"] == 0 for v in n["all_eight_corrected"].values())
    assert all(not r["tests_failed"] for seed in n["engine_4_7_0"].values() for r in seed.values())
    for f in n["findings"]:
        for a in f["after_the_change"].values():
            assert a["rows_created"] == 0 and a["its_own_rows_left"] == 0
            assert a["problem_rows_after"] == a["problem_rows_before"] - a["rows_gone"] + a["rows_uncovered"]
            assert a["tests_failing_after"] <= a["tests_failing_before"]


def test_a_miss_stays_in_the_report():
    missed = NUMBERS["sealed"]["missed"]
    text = " ".join(line for page in read_text((OUT / "summary.pdf").read_bytes()) for line in page)
    assert f"{NUMBERS['sealed']['found']} found, {len(missed)} missed" in text
    for number in missed:
        assert f"Case {number}:" in text


def test_the_pdf_says_the_page_numbers_the_real_engine_gave():
    web = NUMBERS["website_page"]["stat_orders_out_as_stat"]
    text = " ".join(line for page in read_text((OUT / "summary.pdf").read_bytes()) for line in page)
    for new, old in (web["today"], web["first_try"], web["second_try"]):
        assert f"{new} of 6 in the newer version, {old} of 6 in the older one." in text
    assert NUMBERS["website_page"]["the_real_engine_agrees_with_the_page"] is True


def test_the_csv_has_one_row_for_each_finding():
    rows = list(csv.reader(io.StringIO((OUT / "findings.csv").read_text(encoding="utf-8"))))
    assert rows[1] == ["Finding", "The setting", "What it did", "The change", "The test that shows it works", "With the change, on the copy", "Who makes the change"]
    assert [r[0] for r in rows[2:]] == [str(i) for i in range(1, 9)] and all(all(cell.strip() for cell in r) for r in rows[2:])


def test_the_summary_has_no_code_and_field_names_only_in_brackets():
    import re
    text = " ".join(line for page in read_text((OUT / "summary.pdf").read_bytes()) for line in page)
    without_brackets = re.sub(r"\[[^\]]*\]", "", text)
    for name in ("ORC", "TQ1", "OBR", "MSH", "HL7", "pruner", "var ", "function", "{"):
        assert name not in without_brackets, name


def test_a_footer_line_keeps_the_made_up_label_and_fits_the_page(tmp_path):
    from review.pdf import text_width
    from review.summary import WIDTH
    builder.build(tmp_path, "A contact line of an ordinary length, with a name and a way to reach them, for a test.")
    pages = read_text((tmp_path / "summary.pdf").read_bytes())
    assert len(pages) == 2
    for page in pages:
        assert page[0].startswith("Made-up data. ") and text_width(page[0], "regular", 10) <= WIDTH
