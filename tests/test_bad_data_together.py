"""Round 2: the files must fit together, and good months must stay quiet. Made-up data only.

The limits of src/review/together.py are set from 64 good months. These tests measure the months again,
so a limit can't drift away from what it was set from, and they show that no good month gets a question.
"""
from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
for p in (str(ROOT), str(ROOT / "tests"), str(ROOT / "scripts")):
    if p not in sys.path:
        sys.path.insert(0, p)

import measure_good_months as mg  # noqa: E402
from bad_data import cases as c  # noqa: E402
from bad_data import harness as h  # noqa: E402
from review import intake, run as review_run, together  # noqa: E402
from review.checks import FindingTwice, run_all  # noqa: E402
from review.prices import Prices  # noqa: E402
from review.settings import Settings  # noqa: E402

TODAY = date(2026, 12, 1)
MONTHS = 32


@pytest.fixture(scope="module")
def measured() -> dict:
    return mg.measure(MONTHS)


def both(d: dict) -> tuple[float, float]:
    return round(min(d["clean"]["low"], d["planted"]["low"]), 3), round(max(d["clean"]["high"], d["planted"]["high"]), 3)


def test_at_least_thirty_good_months_of_each_kind_were_measured(measured):
    assert len(measured["months"]["clean"]) == MONTHS >= 30 and len(measured["months"]["planted"]) == MONTHS


def test_the_range_written_beside_each_limit_is_what_the_good_months_show(measured):
    assert {k: both(v) for k, v in measured["facts"].items()} == together.MEASURED
    assert {k: both(v) for k, v in measured["empty"].items()} == together.EMPTY_MEASURED
    assert {k: round(max(v["clean"]["high_share"], v["planted"]["high_share"]), 3) for k, v in measured["checks"].items()} == together.MANY_MEASURED
    assert set(together.MEASURED) == set(together.FACTS)


def test_every_limit_lies_outside_its_measured_range_by_the_margin():
    for name, (low, high) in together.MEASURED.items():
        assert together.limit(name) <= low - together.MARGIN + 1e-9, name
    for name, (low, high) in together.EMPTY_MEASURED.items():
        assert together.empty_limit(name) >= high + together.MARGIN - 1e-9, name
    for name, high in together.MANY_MEASURED.items():
        assert together.many_limit(name) == round(high + together.MANY_MARGIN, 3)


@pytest.mark.parametrize("kind", ["clean", "planted"])
def test_no_good_month_gets_a_question(kind):
    """64 good months in all. A clean month holds the look-alikes. A planted month holds the sample's 47 planted mistakes."""
    prices, settings = Prices(), Settings()
    months = mg.good_months(kind, MONTHS)
    assert len(months) == MONTHS
    for seed, rows in months:
        assert together.questions(rows) == [], (kind, seed)
        result = intake.Intake()
        month = review_run.reader_csv.month_from_rows(rows)
        results, findings = run_all(month, prices, settings)
        assert review_run.too_many(result, results, len(month.finished()), None) == [], (kind, seed)
        assert len(findings) == (0 if kind == "clean" else 47), (kind, seed, len(findings))


def folder_with(tmp: Path, change) -> Path:
    d = change(dict(h.base(h.SEEDS[0])))
    d[c.COVER] = h.recount(d)
    tmp.mkdir(parents=True, exist_ok=True)
    for stem, raw in d.items():
        (tmp / f"{stem}.csv").write_bytes(raw)
    return tmp


def edit(name: str, fn):
    def change(d):
        d[name] = c.dump([fn(i, dict(r)) or r for i, r in enumerate(c.rows(d[name]))])
        return d
    return change


def setv(r: dict, **kw) -> dict:
    r.update(kw)
    return r


# ---------------------------------------------------------------- shared numbers

def test_zeros_lost_in_one_file_is_a_question_that_says_so(tmp_path):
    """Sealed case F5 of round 1: every file passed by itself."""
    f = folder_with(tmp_path, edit("coverage", lambda i, r: setv(r, patient_number=f"Patient {int(r['patient_number'].split()[-1])}")))
    j = review_run.judge(f, today=TODAY)
    assert j.answer == intake.QUESTION and j.side == intake.UNKNOWN
    q = next(i for i in j.top if i.reason == "FILES-DONT-FIT" and "coverage.csv" in i.text and "exams.csv" in i.text)
    assert "zeros at the front" in q.text and q.column == "patient_number" and " of " in q.text
    assert not any(v in q.text for v in ("Patient 3", "Patient 003"))


def test_a_column_that_moved_down_one_row_is_a_question_not_a_hundred_findings(tmp_path):
    rows = c.rows(h.base(h.SEEDS[0])["claims"])
    codes = [r["code"] for r in rows]
    f = folder_with(tmp_path, edit("claims", lambda i, r: setv(r, code=codes[i - 1])))
    j = review_run.judge(f, today=TODAY)
    assert j.answer == intake.QUESTION and j.findings == []
    assert any(i.reason == "FILES-DISAGREE" and i.file == "claims.csv" and i.column == "code" for i in j.top)


def test_a_column_that_is_empty_is_a_question_with_the_count(tmp_path):
    f = folder_with(tmp_path, edit("claims", lambda i, r: setv(r, patient_number="")))
    j = review_run.judge(f, today=TODAY)
    q = next(i for i in j.top if i.reason == "COLUMN-EMPTY")
    assert j.answer == intake.QUESTION and q.file == "claims.csv" and q.column == "patient_number" and "359 of 359 rows are empty" in q.text


def test_an_answered_question_lets_the_month_go_on_and_counts_for_that_month_only(tmp_path):
    f = folder_with(tmp_path / "in", edit("orders", lambda i, r: setv(r, reason="") if i % 3 == 0 else r))
    j = review_run.judge(f, today=TODAY)
    assert j.answer == intake.QUESTION
    about = intake.About(tmp_path / "about")
    for i in j.top:
        about.add_answer("2026-10-01", i.qid, "go-on", "Ehi", "2026-12-01")
    again = review_run.judge(f, tmp_path / "about", today=TODAY)
    while again.answer == intake.QUESTION:          # the checks then ask about too many findings of one kind
        assert all(i.reason == "TOO-MANY-OF-ONE-KIND" for i in again.top)
        for i in again.top:
            about.add_answer("2026-10-01", i.qid, "go-on", "Ehi", "2026-12-01")
        again = review_run.judge(f, tmp_path / "about", today=TODAY)
    assert again.answer == intake.NOTES and again.findings
    assert any(i.answer == "go-on" and i.answered_by == "Ehi, 2026-12-01" for i in again.issues)
    other = intake.About(tmp_path / "other")        # the same answers, stored for another month
    for (period, qid), row in about.answers.items():
        other.add_answer("2026-09-01", qid, "go-on", "Ehi", "2026-12-01")
    assert review_run.judge(f, tmp_path / "other", today=TODAY).answer == intake.QUESTION


# ---------------------------------------------------------------- too many of one kind

def test_too_many_findings_of_one_kind_is_a_question_first(tmp_path):
    """No signed report for most exams. The files fit in every other way once the empty column is answered."""
    f = folder_with(tmp_path / "in", lambda d: {**d, "reports": c.dump(c.rows(d["reports"])[:30])})
    about = intake.About(tmp_path / "about")
    j = review_run.judge(f, today=TODAY)
    for i in j.top:
        assert i.reason in ("FILES-DONT-FIT", "FILES-DISAGREE", "COLUMN-EMPTY")
        about.add_answer("2026-10-01", i.qid, "go-on", "Ehi", "2026-12-01")
    j = review_run.judge(f, tmp_path / "about", today=TODAY)
    q = next(i for i in j.top if i.reason == "TOO-MANY-OF-ONE-KIND")
    assert j.answer == intake.QUESTION and j.side == intake.UNKNOWN and j.findings == []
    assert "for 180 finished exams" in q.text and "reports.csv" in q.text and "really so" in q.text and q.column == "E09"


def test_the_whole_run_asks_too_and_makes_no_report(tmp_path):
    f = folder_with(tmp_path / "in", lambda d: {**d, "reports": c.dump(c.rows(d["reports"])[:30])})
    about = intake.About(tmp_path / "about")
    for i in review_run.judge(f, today=TODAY).top:
        about.add_answer("2026-10-01", i.qid, "go-on", "Ehi", "2026-12-01")
    rec = h.Recorder()
    o = review_run.run(f, h.CLIENT, tmp_path / "report", tmp_path / "state", about=tmp_path / "about", now=h.NOW, alerter=rec)
    assert o.answer == intake.QUESTION and "TOO-MANY-OF-ONE-KIND" in o.reasons and not (tmp_path / "report").exists()
    (alert,) = rec.alerts
    assert "not known yet" in alert["side"] and h.forbidden_in(h.alert_text(alert), h.SEEDS[0]) == []


# ---------------------------------------------------------------- no program error from a bad file

def test_a_finding_listed_twice_is_about_the_files_and_not_our_side(tmp_path, monkeypatch):
    # Until round 4 this month ended as "files not usable", FINDING-TWICE: every bill carried the x-ray supplier number,
    # and check E22 listed an ultrasound that was billed twice two times. Round 4 made E22 give one finding for one exam,
    # because a true month with a copied bill ended the same way. Now this month ends one step later, as a question:
    # too many findings of one kind. It still gets no report, and it is still not our side.
    first = c.rows(h.base(h.SEEDS[0])["claims"])[0]["supplier_number"]
    f = folder_with(tmp_path / "in", edit("claims", lambda i, r: setv(r, supplier_number=first)))
    j = review_run.judge(f, today=TODAY)
    assert j.answer == intake.QUESTION and j.side == intake.UNKNOWN and [i.reason for i in j.top] == ["TOO-MANY-OF-ONE-KIND"]
    assert "check E22" in j.top[0].text
    rec = h.Recorder()
    o = review_run.run(f, h.CLIENT, tmp_path / "report", tmp_path / "state", now=h.NOW, alerter=rec)
    assert o.answer == intake.QUESTION and o.side == intake.UNKNOWN and not (tmp_path / "report").exists()
    # FINDING-TWICE stays for a check that lists one thing twice for any other reason. Here a check is made to do so.
    from review.checks import all_checks
    mod = next(m for m in all_checks() if m.KEY == "E02")
    real = mod.run
    monkeypatch.setattr(mod, "run", lambda month, prices, settings: (lambda out, read: (out + out[:1], read))(*real(month, prices, settings)))
    good = folder_with(tmp_path / "good", lambda d: d)
    j = review_run.judge(good, today=TODAY)
    assert j.answer == intake.NOT_USABLE and j.side == intake.UNKNOWN and [i.reason for i in j.top] == ["FINDING-TWICE"]
    assert "claims.csv" in j.top[0].text
    o = review_run.run(good, h.CLIENT, tmp_path / "report2", tmp_path / "state2", now=h.NOW, alerter=h.Recorder())
    assert o.answer == intake.NOT_USABLE and o.side == intake.UNKNOWN and not (tmp_path / "report2").exists()
    with pytest.raises(FindingTwice):
        raise FindingTwice(["E22"])
    assert issubclass(FindingTwice, AssertionError)


# ---------------------------------------------------------------- writing

def test_hard_spaces_double_spaces_and_long_dashes_are_read_as_normal_ones(tmp_path):
    def change(d):
        d["exams"] = d["exams"].replace(b"Patient ", "Patient\u00a0".encode()).replace(b"Home ", b"Home  ")
        d["claims"] = d["claims"].replace(b"C-0", "C\u20130".encode())
        return d
    f = folder_with(tmp_path, change)
    j = review_run.judge(f, today=TODAY)
    assert j.answer == intake.NOTES and sorted((f.key, f.amount, f.total) for f in j.findings) == list(h.base_findings(h.SEEDS[0]))
    notes = [i for i in j.issues if i.reason == "NOTE-WRITING"]
    assert {i.file for i in notes} == {"exams.csv", "claims.csv"} and all("\u00a0" not in i.text for i in notes)


def test_equipment_words_in_other_capitals_are_read_and_an_unknown_one_is_a_question(tmp_path):
    f = folder_with(tmp_path / "a", edit("trips", lambda i, r: setv(r, equipment=r["equipment"].upper())))
    j = review_run.judge(f, today=TODAY)
    assert j.answer == intake.NOTES and sorted((x.key, x.amount, x.total) for x in j.findings) == list(h.base_findings(h.SEEDS[0]))
    f = folder_with(tmp_path / "b", edit("trips", lambda i, r: setv(r, equipment="fluoroscope") if i == 4 else r))
    j = review_run.judge(f, today=TODAY)
    assert j.answer == intake.QUESTION and j.top[0].reason == "WORD-UNKNOWN" and "fluoroscope" not in j.top[0].text


# ---------------------------------------------------------------- patient details inside a column

DETAILS = [
    ("an extra column, born with a date", "exams", "comment", {11: "born 1942-03-05", 12: "born 1938-11-20", 13: "DOB 07/14/1951"}, "3 rows", "a date of birth"),
    ("an extra column, an old date alone", "coverage", "note", {3: "1931-02-03"}, "1 row", "a date more than 10 years back"),
    ("an extra column, a phone number", "orders", "callback", {7: "(918) 555-0100", 9: "918-555-0101"}, "2 rows", "a phone number"),
    ("an extra column, an email address", "trips", "contact", {2: "someone@example.com"}, "1 row", "an email address"),
    ("our reason column, born with a date", "orders", "reason", {20: "Fall. DOB 3/5/1942."}, "1 row", "a date of birth"),
    ("our reason column, a phone number", "orders", "reason", {20: "Call daughter 918.555.0100 first."}, "1 row", "a phone number"),
]


@pytest.mark.parametrize("what, name, column, cells, count, kind", DETAILS, ids=[d[0] for d in DETAILS])
def test_patient_details_inside_a_column_make_the_files_not_usable(tmp_path, what, name, column, cells, count, kind):
    """Sealed case F3 of round 1, and more of its kind. The answer names the column and a count, never a value."""
    f = folder_with(tmp_path, edit(name, lambda i, r: setv(r, **{column: cells.get(i, r.get(column, ""))})))
    j = review_run.judge(f, today=TODAY)
    assert j.answer == intake.NOT_USABLE and j.side == intake.FILE
    (i,) = j.top
    assert (i.reason, i.file, i.column) == ("PATIENT-DETAILS", f"{name}.csv", column)
    assert count in i.text and kind in i.text and "copied the file nowhere" in i.text
    whole = i.text + i.ask
    assert not any(v in whole for v in cells.values()) and not any(part in whole for v in cells.values() for part in v.replace(".", " ").split() if len(part) > 4 and part not in ("first", "daughter"))


def test_a_harmless_extra_column_and_a_date_of_this_year_in_a_reason_stay_harmless(tmp_path):
    def change(d):
        d = edit("exams", lambda i, r: setv(r, internal_ref=f"R{i}", room="Room 12-3"))(d)
        return edit("orders", lambda i, r: setv(r, reason=r["reason"] + " Seen 2026-10-02, repeat of 9/30/2026.") if i == 5 and r["reason"] else r)(d)
    j = review_run.judge(folder_with(tmp_path, change), today=TODAY)
    assert j.answer == intake.NOTES and {i.reason for i in j.issues} == {"NOTE-EXTRA-COLUMN"}
    assert sorted((f.key, f.amount, f.total) for f in j.findings) == list(h.base_findings(h.SEEDS[0]))


def test_the_page_of_limits_says_what_the_code_says():
    import write_limits_doc
    assert write_limits_doc.DOC.read_text(encoding="utf-8") == write_limits_doc.text(), "run: python scripts/write_limits_doc.py"
