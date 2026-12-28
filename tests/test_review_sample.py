"""The billing review sample: the clean month is silent, the planted month gives
its 47 findings and nothing else, the look-alikes give nothing, and the files
an owner sees add up.

Every record is made up. The checks never read the truth: only these tests do.
"""
import csv
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
from openpyxl import load_workbook

from review import build as b
from review import content, reader_csv, sample_plan
from review.checks import all_checks, run_all
from review.findings import AT_RISK, COLLECT, GO_BACK, TOTALS, totals
from review.pdf import read_text
from review.prices import Prices
from review.settings import Settings
from test_publish_scan import PATTERNS

ROOT = Path(__file__).resolve().parents[1]
COMMITTED = ROOT / "reports" / "sample-billing-review"
PRICE_FILE = ROOT / "data" / "billing-review" / "sample-review-fees-florida-2026.csv"
DATA_FILES = ["orders", "exams", "trips", "reports", "coverage", "claims", "home_invoices"]


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    """The sample, built twice from a clean start."""
    first, second = tmp_path_factory.mktemp("build1"), tmp_path_factory.mktemp("build2")
    return first, b.build(first), second, b.build(second)


@pytest.fixture(scope="module")
def clean(tmp_path_factory):
    out = tmp_path_factory.mktemp("clean")
    rows, lookalikes = sample_plan.clean_month()
    reader_csv.write_month(rows, out)
    month = reader_csv.read_month(out)
    results, findings = run_all(month, Prices(), Settings())
    return month, lookalikes, results, findings


def _rows(folder: Path, name: str) -> list[dict]:
    with (folder / "month" / f"{name}.csv").open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


# ---- 1. the clean month ----------------------------------------------------

def test_the_clean_month_gives_zero_findings(clean):
    month, _, results, findings = clean
    assert findings == []
    assert len(month.finished()) == 180
    # A check that read nothing would be silent too. Every check must have read records.
    # E28 reads the optional column side of the reports file. The sample has no such column, so E28 reads nothing,
    # and the workbook says so under "What we couldn't check" (round 4).
    # E29 reads the exams that a rule of the client names as never billed. The sample has no such rule, so E29 reads nothing,
    # and the workbook says so in the same place (round 5).
    assert all(r.records_read > 0 for r in results if r.check not in ("E28", "E29")), [(r.check, r.records_read) for r in results]
    assert [r.records_read for r in results if r.check in ("E28", "E29")] == [0, 0]
    assert len(results) == 23


def test_the_made_up_month_has_the_shape_the_sample_promises(clean):
    month, _, _, _ = clean
    prices = Prices()
    kinds = [prices.kind(e.exam_done) for e in month.finished()]
    assert (kinds.count("x-ray"), kinds.count("ultrasound"), kinds.count("EKG")) == (120, 45, 15)
    assert sorted({e.home for e in month.exams}) == [f"Home {c}" for c in "ABCDEFGH"]
    medicare = sum(1 for e in month.finished() if month.coverage_on(e.patient_number, e.exam_date).payer == "Medicare")
    assert 0.55 <= medicare / 180 <= 0.65
    assert all(re.fullmatch(r"Patient \d{3}", c.patient_number) for c in month.coverage)
    assert {c.supplier_number for c in month.claims} == {"PXR-0001", "IDTF-0001"}


# ---- 2. the planted month ----------------------------------------------------

def test_the_planted_month_gives_each_planted_finding_once_and_nothing_else(built):
    _, r, _, _ = built
    expected = [t["expected_key"] for t in r["truth"]]
    got = [f.key for f in r["findings"]]
    assert len(expected) == sample_plan.PLANTED == 47
    assert len(set(expected)) == 47, "two plants expect the same finding"
    assert sorted(got) == sorted(expected)
    assert [f.number for f in r["findings"]] == list(range(1, 48))
    assert [f.group for f in r["findings"]] == sorted(f.group for f in r["findings"]), "group 1 first, then 2, 3 and 4"


def test_the_planted_counts_match_the_plan_for_each_check(built):
    _, r, _, _ = built
    want = {"E04": 2, "E14": 4, "E09": 3, "E12a": 1, "E25": 1, "E12b": 3, "E12c": 2, "E16": 3, "E23b": 2, "E17": 6, "E18": 4, "E19": 3, "E11": 2, "E20": 3, "E21": 2, "E22": 1,
            "E02": 1, "E23a": 2, "E24": 1, "E26": 1,
            "E27": 0, "E28": 0,      # round 4: two new checks. The sample month plants nothing for them and keeps its 47 findings
            "E29": 0}                # round 5: the check of the client's own rules. The sample has no rule
    assert {res.check: len(res.findings) for res in r["results"]} == want
    assert sum(want.values()) == 47
    # The four groups: 11 paperwork, 10 trips, 10 never billed, 16 where the bill doesn't match the exam.
    assert [sum(1 for f in r["findings"] if f.group == g) for g in (1, 2, 3, 4)] == [11, 10, 10, 16]


def test_the_details_of_the_plan(built):
    first, r, _, _ = built
    f = {x.key: x for x in r["findings"]}
    by = lambda check: [x for x in r["findings"] if x.check == check]  # noqa: E731
    exams = {e["exam_number"]: e for e in _rows(first, "exams")}
    prices = Prices()
    # Never billed: three x-rays, one ultrasound of both legs, one EKG tracing. And one
    # x-ray with only its fees billed: its amount is the scan alone, and it lists the fee lines.
    codes = [exams[x.subject.split()[1]]["exam_done"] for x in by("E17")]
    assert sorted(prices.kind(c) for c in codes) == ["EKG", "ultrasound", "x-ray", "x-ray", "x-ray", "x-ray"]
    fees_only = [x for x in by("E17") if x.claim_lines]
    assert len(fees_only) == 1 and fees_only[0].amount == prices.scan(exams[fees_only[0].subject.split()[1]]["exam_done"]) and fees_only[0].total == COLLECT
    assert [c for c in codes if prices.kind(c) == "ultrasound"][0] in ("93970", "93925")
    assert all(x.last_day and x.last_day.year == 2027 for x in by("E17"))
    # Skilled stay: two x-rays and one ultrasound.
    assert sorted(prices.kind(exams[x.subject.split()[1]]["exam_done"]) for x in by("E20")) == ["ultrasound", "x-ray", "x-ray"]
    # Views: one billed too high, one too low.
    assert sorted(x.total for x in by("E11")) == sorted([GO_BACK, COLLECT])
    # Trip and set-up fees: one paid, two denied with no amount and no total.
    paid = [x for x in by("E16") if x.amount is not None]
    assert len(paid) == 1 and paid[0].amount == 266.22 and paid[0].total == GO_BACK
    assert all(x.total == "None" and x.amount_note == "Denied. Nothing was paid." for x in by("E16") if x.amount is None)
    # The ultrasound under the wrong number was denied and can still be collected.
    assert by("E22")[0].total == COLLECT and by("E22")[0].amount is not None
    # Wrong count: one trip of three counted as one, one trip billed for too many.
    a, c = sorted(by("E12c"), key=lambda x: x.total)
    assert (a.total, a.amount) == (GO_BACK, round(266.22 - 88.74, 2)) and "shows 3 x-ray patients" in a.what
    assert (c.total, c.amount) == (COLLECT, round(2 * (133.11 - 88.74), 2))
    # Set-up and trip fees that were not billed.
    assert sorted(k.split(":")[1] for k in f if k.startswith("E18")) == ["setup", "setup", "trip", "trip"]
    one_of_two = [x for x in by("E18") if "of them has no trip fee" in x.what]
    assert len(one_of_two) == 1 and one_of_two[0].amount == 133.11 and one_of_two[0].total == COLLECT and one_of_two[0].payer == "Medicare"
    # One leg billed and both scanned: could still collect, and a person should check.
    low = [x for x in by("E19") if x.total == COLLECT]
    assert len(low) == 1 and low[0].sure == "A person should check" and "full scan" in low[0].next_step
    assert len([x for x in by("E19") if x.total == GO_BACK]) == 2
    # Billed twice: one x-ray and one ultrasound, one trip fee, one set-up fee.
    assert sorted(prices.kind(exams[x.subject.split()[1]]["exam_done"]) for x in by("E23a")) == ["ultrasound", "x-ray"]
    assert all(x.total == GO_BACK and x.sure == "Clear from the records" and len(x.claim_lines) == 2 for x in by("E23a") + by("E23b"))
    assert sorted(x.amount for x in by("E23b")) == [24.77, 266.22]
    assert sorted(k.split(":")[1] for k in f if k.startswith("E23b")) == ["setup", "trip"]
    # A cancelled exam that was billed: clear from the records, every paid line.
    e24 = by("E24")[0]
    assert exams[e24.subject.split()[1]]["status"] == "cancelled" and e24.sure == "Clear from the records" and e24.total == GO_BACK and len(e24.claim_lines) == 2
    # The order dated after its x-ray: at risk, and a person should check.
    e25 = by("E25")[0]
    assert e25.total == AT_RISK and e25.sure == "A person should check" and e25.group == 1 and "2 days earlier" in e25.what
    # The ankle billed as a foot.
    e26 = by("E26")[0]
    assert exams[e26.subject.split()[1]]["exam_done"] == "73610" and "73630" in e26.what and e26.total == COLLECT and e26.amount == round(27.64 - 25.09, 2)
    # Paperwork findings are at risk. A shared trip names more than one bill line.
    assert all(x.total == AT_RISK for x in r["findings"] if x.group == 1)
    assert all(len(x.claim_lines) >= 2 for x in by("E12b"))


def test_a_finding_belongs_to_one_total_or_to_none(built):
    _, r, _, _ = built
    for x in r["findings"]:
        assert x.total in TOTALS + ("None",)
        assert (x.amount is None) == bool(x.amount_note), x.key
        if x.total == "None":
            assert x.amount is None
        if x.payer != "Medicare" and "Medicare" not in x.payer.split(", "):
            assert x.amount is None and x.amount_note == "No public price", x.key
    t = totals(r["findings"])
    assert sum(v["findings"] for v in t.values()) + sum(1 for x in r["findings"] if x.total == "None") == 47


# ---- 3. the look-alikes ---------------------------------------------------------

def test_the_twelve_lookalikes_are_there_and_nothing_flags_them(built, clean):
    first, r, _, _ = built
    month, lookalikes, _, clean_findings = clean
    assert [la["n"] for la in lookalikes] == list(range(1, 13))
    assert r["lookalikes"] == lookalikes
    prices = Prices()
    one = {la["n"]: la for la in lookalikes}
    ex = lambda n, i=0: month.exam(one[n]["exams"][i])  # noqa: E731
    # Each look-alike really has the shape that looks like a mistake.
    assert month.on_skilled_stay(ex(1).patient_number, ex(1).exam_date) and month.invoice_for(ex(1)) and not month.lines_for_exam(ex(1))
    assert ex(2).exam_done == "93005" and ex(2).images_taken is None and month.lines_for_exam(ex(2))
    trip3 = one[3]["trips"][0]
    lines3 = month.trip_fee_lines(trip3)
    assert len(one[3]["exams"]) == 3 and len(lines3) == 2 and all(c.patients_billed == 3 for c in lines3)
    orders4 = [o for o in month.orders if o.exam_number == ex(4).exam_number]
    assert [o.status for o in orders4] == ["replaced", "changed"] and orders4[0].exam_ordered != orders4[1].exam_ordered
    assert month.exam_lines(ex(4))[0].code == orders4[1].exam_ordered
    assert ex(5).status == "cancelled" and not month.lines_for_exam(ex(5))
    low, high = prices.views[ex(6).exam_done]
    assert high is None and ex(6).images_taken == low + 1
    line7 = month.exam_lines(ex(7))[0]
    assert line7.code in ("93971", "93926") and ex(7).side in line7.modifiers
    kinds8 = sorted(prices.kind(month.exam(x).exam_done) for x in one[8]["exams"])
    assert set(kinds8) == {"EKG", "x-ray"} and kinds8.count("EKG") == 1 and len(month.trip_fee_lines(one[8]["trips"][0], ex(8).patient_number)) == 1
    # 9. A second chest x-ray the same day: two exam numbers, two orders, two trips, and "76" on the second bill line.
    a, b2 = ex(9, 0), ex(9, 1)
    assert a.patient_number == b2.patient_number and a.exam_date == b2.exam_date and a.exam_done == b2.exam_done == "71045" and a.order_number != b2.order_number and a.trip_number != b2.trip_number
    assert "76" not in month.exam_lines(a)[0].modifiers and "76" in month.exam_lines(b2)[0].modifiers
    # 10. Two x-rays, one patient, one trip: two set-up fees and one trip fee.
    a, b2 = ex(10, 0), ex(10, 1)
    assert a.patient_number == b2.patient_number and a.trip_number == b2.trip_number
    assert len(month.setup_lines(a)) == len(month.setup_lines(b2)) == 1 and len(month.trip_fee_lines(a.trip_number, a.patient_number)) == 1
    # 11. Two x-rays, one patient: one set-up line with 2 units.
    a, b2 = ex(11, 0), ex(11, 1)
    setups = month.setup_lines(a) + month.setup_lines(b2)
    assert a.patient_number == b2.patient_number and len(setups) == 1 and setups[0].units == 2 and setups[0].allowed_amount == round(2 * prices.setup, 2)
    assert sum(c.units for c in month.claims) == len(month.claims) + 1, "every other line has 1 unit"
    # 12. An order written on the day of the exam.
    assert month.order_for(ex(12)).order_date == ex(12).exam_date
    # No finding, in the clean month or the planted one, is about a look-alike.
    protected = {f"Exam {x}" for la in lookalikes for x in la["exams"]} | {f"Trip {x}" for la in lookalikes for x in la["trips"]}
    assert not [f.key for f in clean_findings + r["findings"] if f.subject in protected]


# ---- 5. the workbook adds up, checked by a script that shares no code -----------------

def test_a_separate_script_adds_up_the_workbook_and_agrees(built, tmp_path):
    first, r, _, _ = built
    script = ROOT / "scripts" / "check_sample_workbook.py"
    assert "review" not in re.findall(r"^(?:from|import) (\w+)", script.read_text(encoding="utf-8"), flags=re.M)
    done = subprocess.run([sys.executable, str(script), str(first)], capture_output=True, text=True)
    assert done.returncode == 0, done.stdout + done.stderr
    t = r["totals"]
    for label in TOTALS:
        assert f"{label}: ${t[label]['amount']:,.2f} in {t[label]['findings']} findings" in done.stdout
    # Control: change one amount in a copy. The script must notice.
    for name in (b.WORKBOOK_NAME, b.SUMMARY_NAME):
        shutil.copy(first / name, tmp_path / name)
    wb = load_workbook(tmp_path / b.WORKBOOK_NAME)
    ws = wb["Findings"]
    cell = next(ws.cell(row, 15) for row in range(4, ws.max_row + 1) if isinstance(ws.cell(row, 15).value, float))
    cell.value += 1
    wb.save(tmp_path / b.WORKBOOK_NAME)
    bad = subprocess.run([sys.executable, str(script), str(tmp_path)], capture_output=True, text=True)
    assert bad.returncode == 1 and "DIFFERENCES" in bad.stdout


# ---- 6. every price comes from the price file ---------------------------------------

def _price_file() -> dict:
    with PRICE_FILE.open(newline="", encoding="utf-8") as f:
        return {r["code"]: r for r in csv.DictReader(f)}


def _line_price(pf: dict, line: dict) -> float:
    """Medicare's price for a bill line, read straight from the price file."""
    code, mods = line["code"], line["modifiers"].split()
    if code == "Q0092":
        return round(float(pf["Q0092"]["fee"]) * int(line.get("units") or 1), 2)
    if code == "R0070":
        return float(pf["R0070"]["fee"])
    if code == "R0075":
        n = {"UN": 2, "UP": 3, "UQ": 4, "UR": 5, "US": 6}[mods[0]]
        return round(float(pf["R0070"]["fee"]) / n, 2)
    row = pf[code]
    return float(row["scan_only"] if "TC" in mods or row["kind"] == "EKG" else row["whole_exam"])


def test_every_amount_in_the_findings_matches_the_price_file(built):
    first, r, _, _ = built
    pf = _price_file()
    claims = {f"{c['claim_number']} line {c['line']}": c for c in _rows(first, "claims")}
    exams = {e["exam_number"]: e for e in _rows(first, "exams")}
    trip_fee, setup = float(pf["R0070"]["fee"]), float(pf["Q0092"]["fee"])
    scan = lambda code: float(pf[code]["scan_only"])  # noqa: E731

    def xray_patients(trip):
        return len({e["patient_number"] for e in exams.values() if e["trip_number"] == trip and e["status"] == "finished" and pf[e["exam_done"]]["kind"] == "x-ray"})

    checked = 0
    for f in r["findings"]:
        if f.amount is None:
            continue
        lines = [claims[ref] for ref in f.claim_lines]
        billed = sum(_line_price(pf, c) for c in lines if c["status"] == "paid")
        if f.check in ("E04", "E14", "E09", "E12a", "E20"):
            want = billed
        elif f.check in ("E12b", "E12c"):
            n = xray_patients(f.subject.split()[1])
            want = abs(sum(_line_price(pf, c) - round(trip_fee / n, 2) for c in lines if c["payer"] == "Medicare"))
        elif f.check == "E16":
            want = billed
        elif f.check == "E17":
            e = exams[f.subject.split()[1]]
            want = scan(e["exam_done"])
            if pf[e["exam_done"]]["kind"] == "x-ray" and not lines:  # with fee lines on the bill, only the scan is left to bill
                want += setup + round(trip_fee / xray_patients(e["trip_number"]), 2)
        elif f.check == "E18":
            want = setup if f.key.startswith("E18:setup") else round(trip_fee / xray_patients(f.subject.split()[1]), 2)
        elif f.check == "E19":
            pairs = {"93970": "93971", "93925": "93926"}
            code = lines[0]["code"]
            other = pairs.get(code) or {v: k for k, v in pairs.items()}[code]
            want = abs(scan(code) - scan(other))
        elif f.check == "E23a":
            want = _line_price(pf, lines[-1])
        elif f.check == "E23b":
            want = setup if ":setup:" in f.key else trip_fee
        elif f.check in ("E24", "E25"):
            want = billed
        elif f.check == "E26":
            want = abs(scan(lines[0]["code"]) - scan(exams[f.subject.split()[1]]["exam_done"]))
        elif f.check == "E11":
            want = abs(scan("71046") - scan("71045"))
        elif f.check == "E21":
            want = float(pf[lines[0]["code"]]["whole_exam"]) - scan(lines[0]["code"])
        elif f.check == "E22":
            want = scan(lines[0]["code"])
        else:
            raise AssertionError(f"no price rule in this test for {f.check}")
        assert f.amount == pytest.approx(round(want, 2), abs=0.005), (f.key, f.amount, want)
        checked += 1
    assert checked == sum(1 for f in r["findings"] if f.amount is not None) >= 30
    # Every dollar figure written in a sentence is a price from the file, or a share of the trip price.
    allowed = {round(float(v), 2) for row in pf.values() for k in ("whole_exam", "scan_only", "reading_only", "fee") if (v := row[k])}
    allowed |= {round(trip_fee / n, 2) for n in range(1, 7)}
    for f in r["findings"]:
        for figure in re.findall(r"\$([\d,]+\.\d\d)", f.what + " " + f.next_step):
            assert float(figure.replace(",", "")) in allowed, (f.key, figure)
    # Medicare paid lines in the made-up claims carry the public price too.
    for c in claims.values():
        if c["payer"] == "Medicare" and c["status"] == "paid":
            assert float(c["allowed_amount"]) == pytest.approx(_line_price(pf, c), abs=0.005), c


# ---- 7. the same seed gives the same files ----------------------------------------------

def _values(path: Path) -> dict:
    wb = load_workbook(path)
    return {ws.title: [[c.value for c in row] for row in ws.iter_rows()] for ws in wb.worksheets}


def test_the_same_seed_gives_the_same_files(built):
    first, _, second, _ = built
    for name in DATA_FILES:
        assert (first / "month" / f"{name}.csv").read_bytes() == (second / "month" / f"{name}.csv").read_bytes(), name
    assert _values(first / b.WORKBOOK_NAME) == _values(second / b.WORKBOOK_NAME)
    assert (first / b.SUMMARY_NAME).read_bytes() == (second / b.SUMMARY_NAME).read_bytes()


def test_another_seed_gives_another_month():
    a, _ = sample_plan.clean_month(1)
    c, _ = sample_plan.clean_month(2)
    assert a["exams"] != c["exams"]


def test_the_committed_sample_is_the_one_the_code_builds(built):
    first, _, _, _ = built
    for name in DATA_FILES:
        assert (COMMITTED / "month" / f"{name}.csv").read_bytes() == (first / "month" / f"{name}.csv").read_bytes(), name
        header = (COMMITTED / "blank-exports" / f"{name}.csv").read_text(encoding="utf-8")
        assert header == ",".join(reader_csv.LAYOUT[name]) + "\n"
    assert _values(COMMITTED / b.WORKBOOK_NAME) == _values(first / b.WORKBOOK_NAME)
    assert (COMMITTED / b.SUMMARY_NAME).read_bytes() == (first / b.SUMMARY_NAME).read_bytes()
    assert (COMMITTED / "planted-mistakes.csv").read_bytes() == (first / "planted-mistakes.csv").read_bytes()


# ---- 8. it builds with the network off ------------------------------------------------------

def test_it_builds_with_the_network_off(tmp_path):
    script = ROOT / "scripts" / "build_sample_billing_review.py"
    code = (
        "import socket, runpy, sys\n"
        "def refuse(*a, **k): raise RuntimeError('network use during the build')\n"
        "socket.socket = refuse; socket.create_connection = refuse; socket.getaddrinfo = refuse\n"
        f"sys.argv = [r'{script}', '--out', r'{tmp_path}']\n"
        f"runpy.run_path(r'{script}', run_name='__main__')\n"
    )
    done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
    assert done.returncode == 0, done.stderr
    assert "47 findings" in done.stdout and (tmp_path / b.SUMMARY_NAME).exists()
    # Control: the block is real. A script that opens a socket fails under it.
    probe = code.split("sys.argv")[0] + "socket.socket()\n"
    assert subprocess.run([sys.executable, "-c", probe], capture_output=True).returncode != 0


# ---- the reader stays apart from the checks -----------------------------------------------------

def test_the_checks_know_nothing_about_the_export_layout():
    for mod in all_checks():
        src = Path(mod.__file__).read_text(encoding="utf-8")
        assert "reader_csv" not in src and "import csv" not in src and ".csv" not in src, mod.__name__


def test_empty_units_mean_one(tmp_path, clean):
    month, _, _, _ = clean
    rows, _ = sample_plan.clean_month()
    for c in rows["claims"]:
        if str(c["units"]) == "1":
            c["units"] = ""
    reader_csv.write_month(rows, tmp_path)
    again = reader_csv.read_month(tmp_path)
    assert [c.units for c in again.claims] == [c.units for c in month.claims]
    assert run_all(again, Prices(), Settings())[1] == []


def test_a_wrong_layout_is_refused_and_blank_exports_read_as_an_empty_month(tmp_path):
    reader_csv.write_blank(tmp_path)
    month = reader_csv.read_month(tmp_path)
    assert month.exams == [] and run_all(month, Prices(), Settings())[1] == []
    (tmp_path / "trips.csv").write_text("trip,date\n", encoding="utf-8")
    with pytest.raises(reader_csv.LayoutError):
        reader_csv.read_month(tmp_path)


def test_the_blank_files_for_the_optional_columns_and_the_homes(built, tmp_path):
    """Round 4: a client may add charged_amount to claims.csv and side to reports.csv, and it lists its homes in homes.csv."""
    first, _, _, _ = built
    want = {"claims.csv": ",".join(reader_csv.LAYOUT["claims"]) + ",charged_amount\n", "reports.csv": ",".join(reader_csv.LAYOUT["reports"]) + ",side\n", "homes.csv": "home,state,county\n"}
    for folder in (COMMITTED / "blank-optional", first / "blank-optional"):
        assert {p.name: p.read_text(encoding="utf-8") for p in folder.iterdir()} == want
    # The seven blank files with the two wider ones in their place still read as an empty month, with no finding.
    reader_csv.write_blank(tmp_path)
    for name in ("claims.csv", "reports.csv"):
        (tmp_path / name).write_text(want[name], encoding="utf-8")
    month = reader_csv.read_month(tmp_path)
    assert month.claims == [] and run_all(month, Prices(), Settings())[1] == []
    # The plain blank files stay as they were: a file without the optional columns is a good file.
    assert (COMMITTED / "blank-exports" / "claims.csv").read_text(encoding="utf-8") == ",".join(reader_csv.LAYOUT["claims"]) + "\n"


def test_the_new_checks_are_kept_out_of_the_dbt_audit():
    for p in list((ROOT / "dbt").rglob("*.sql")) + list((ROOT / "dbt").rglob("*.yml")):
        assert not re.search(r"\bE(1[6-9]|2[0-2])\b", p.read_text(encoding="utf-8")), p
    for p in [ROOT / "run_all.py"] + list((ROOT / "src" / "flow").glob("*.py")):
        assert not re.search(r"^\s*(from|import)\s+review\b", p.read_text(encoding="utf-8"), flags=re.M), p


# ---- the summary -------------------------------------------------------------------------------------

BANNED = re.compile(r"\b(errors?|fraud\w*|illegal\w*|violations?|savings?|recover\w*|guarantee\w*)\b", re.I)


def test_the_summary_is_two_letter_pages_with_the_fixed_text(built):
    first, r, _, _ = built
    pdf = (first / b.SUMMARY_NAME).read_bytes()
    assert pdf.count(b"/Type /Page ") == 2 and pdf.count(b"/MediaBox [0 0 612 792]") == 2
    pages = read_text(pdf)
    assert len(pages) == 2
    text = [" ".join(p) for p in pages]
    assert "MADE-UP DATA" in text[0] and "Made-up data" in text[1]
    assert content.result_sentence(180, 47) in text[0]
    for label in TOTALS:
        assert content.total_line(label, r["totals"][label]) in text[0]
    assert "At risk if Medicare asks for the records: $1,318.03 in 9 of 11 findings. The other 2 have no public price." in text[0]
    assert "You could still collect: $1,533.44 in 15 findings" in pages[0] and "May have to go back: $2,360.58 in 18 findings" in pages[0]
    assert "with no public price)" not in text[0]
    # The worked example of a shared trip names its payers and says what its amount covers.
    assert "2 of them went to Medicare and 1 to another plan." in text[1]
    assert "Amount: $354.96. Total: May have to go back. The amount covers the 2 Medicare bills: $266.22 minus $88.74, twice." in text[1]
    assert content.PRICE_NOTE in text[0]
    assert "Our findings may show that an insurer paid you too much. If so, you may have a legal duty to report it and return the money by a set deadline. We don't give legal advice. Talk to your billing manager and your lawyer about any finding." in text[1]
    assert "These are full Medicare prices. After the yearly deductible, Medicare pays 80%. The patient or a second plan owes the rest. So money that goes back may go to more than one payer." in text[0]
    assert "claims with what each insurer decided and allowed for every line. The billing system or the insurer's payment file has that last part." in text[1]
    assert "We planted these mistakes on purpose. A real month will look different." in text[1]
    for q in ("What happened?", "Which records support it?", "What is missing?", "Which rule applies?", "How sure are we?"):
        assert pages[1].count(q) == 3, q
    assert not BANNED.search(" ".join(text)), BANNED.search(" ".join(text))
    # Body text is 11 points or more. Only the footer line is smaller.
    sizes = [float(s) for s in re.findall(rb"/F[12] ([\d.]+) Tf", pdf)]
    assert sorted(set(s for s in sizes if s < 11)) == [10.0] and sizes.count(10.0) == 2
    # Black and white: no colour operator is used.
    assert not re.search(rb"\d (rg|RG|k|K)\b", pdf)


def test_the_footer_line_is_printed_only_when_one_is_given(tmp_path, built):
    first, _, _, _ = built
    b.build(tmp_path, footer_line="Example Review Co, 555-0100", write_data=False)
    pages = read_text((tmp_path / b.SUMMARY_NAME).read_bytes())
    assert all("Made-up data. Example Review Co, 555-0100" in p for p in pages)
    assert "Example Review Co, 555-0100" in [row[0] for row in _values(tmp_path / b.WORKBOOK_NAME)["Start here"]]
    assert not (tmp_path / "month").exists()
    assert not any("Example Review Co" in ln for p in read_text((first / b.SUMMARY_NAME).read_bytes()) for ln in p)


# ---- the workbook ----------------------------------------------------------------------------------------

def test_the_workbook_has_six_tabs_an_owner_can_filter_and_print(built):
    first, r, _, _ = built
    wb = load_workbook(first / b.WORKBOOK_NAME)
    assert wb.sheetnames == ["Start here", "Findings", "Records on file", "Trips", "What we checked", "Prices used"]
    for ws in wb.worksheets:
        assert str(ws["A1"].value).startswith("Made-up data"), ws.title
        assert ws.page_setup.orientation == "landscape" and ws.page_setup.paperSize == 1, ws.title
        assert ws.page_setup.fitToWidth == (2 if ws.title == "Findings" else 1), ws.title
        if ws.title != "Start here":
            assert ws.freeze_panes is not None and ws.auto_filter.ref, ws.title
    ws = wb["Findings"]
    header = [c.value for c in ws[3]]
    assert header == ["No.", "What happened", "Exam or trip", "Claim lines", "Date", "Home", "Exam type", "Payer", "Records that support it", "What is missing",
                      "The rule in plain words", "Source", "How sure we are", "Which total", "Amount", "Who acts", "Next step", "Last day to bill Medicare", "Your answer",
                      "Rule number"]       # round 4: the check's rule in the rulebook, as the last column
    rows = [[c.value for c in row] for row in ws.iter_rows(min_row=4)]
    assert len(rows) == 47 and [row[0] for row in rows] == list(range(1, 48))
    assert {row[12] for row in rows} == {"Clear from the records", "A person should check"}
    assert all(row[17] is None or row[13] == COLLECT for row in rows), "a last day is shown for money that can still be billed"
    assert sum(1 for row in rows if row[17] is not None) >= 5
    dv = ws.data_validations.dataValidation
    assert len(dv) == 1 and dv[0].formula1 == '"Fixed,Explained,Not a mistake,Still open"' and str(dv[0].sqref) == "S4:S50"
    assert wb["Records on file"].max_row == 3 + 180
    values = {c.value for row in wb["Records on file"].iter_rows(min_row=4, min_col=6, max_col=10) for c in row}
    assert values == {"Yes", "No", "Not needed"}
    assert wb["What we checked"].max_row >= 3 + 20 + 2 + len(content.COULD_NOT_CHECK)
    assert wb["Prices used"].max_row == 4 + len(Prices().rows)


def test_no_cell_text_is_wider_than_its_column_allows(built):
    """Nobody can look at a tab in CI, so compare each text with its cell: the
    row must be tall enough for the text at the column's width."""
    first, _, _, _ = built
    wb = load_workbook(first / b.WORKBOOK_NAME)
    looked = 0
    for ws in wb.worksheets:
        merged = {str(m).split(":")[0] for m in ws.merged_cells.ranges}
        for row in ws.iter_rows(min_row=3):
            for c in row:
                if not isinstance(c.value, str) or not c.value or c.coordinate in merged:
                    continue
                width = ws.column_dimensions[c.column_letter].width
                height = ws.row_dimensions[c.row].height or 15
                lines_needed = sum(max(1, -(-len(part) // max(int(width * 1.2), 1))) for part in c.value.split("\n"))
                assert c.alignment.wrap_text or len(c.value) <= width * 1.2, (ws.title, c.coordinate, c.value)
                assert lines_needed * 12.5 <= height + 4, (ws.title, c.coordinate, c.value, width, height)
                looked += 1
    assert looked > 2000


def test_the_words_an_owner_reads_stay_plain(built):
    first, r, _, _ = built
    words = " ".join(str(v) for sheet in _values(first / b.WORKBOOK_NAME).values() for row in sheet for v in row if isinstance(v, str))
    assert not BANNED.search(words), BANNED.search(words)
    for f in r["findings"]:
        assert f.what and f.supports and f.missing and f.rule and f.source and f.next_step and f.who, f.key


def test_the_files_an_owner_gets_do_not_name_the_business(built):
    """The publish scan reads text files only. The workbook and the summary are
    not text files, so they are read here with the scan's own pattern."""
    first, _, _, _ = built
    trace = PATTERNS["business trace"]
    # Control: the pattern can see what it looks for. The name is put together here
    # so that this line is not itself a hit for the publish scan.
    assert trace.search("made for " + " ".join(["stat", "imaging"]))
    for folder in (first, COMMITTED):
        words = " ".join(str(v) for sheet in _values(folder / b.WORKBOOK_NAME).values() for row in sheet for v in row if v is not None)
        words += " ".join(ln for p in read_text((folder / b.SUMMARY_NAME).read_bytes()) for ln in p)
        assert "Sample Mobile Imaging" in words
        assert not trace.search(words)
        assert not trace.search((folder / b.SUMMARY_NAME).read_bytes().decode("latin-1"))
