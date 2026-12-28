"""Round 5, part 2: the client's own exam names and local codes (codes.csv). Made-up data only.

The cases C1 to C7 stand in tests/bad_data/round5/cases.md. They were written and committed before the code.
Two of them are the cases of Claude's script of 27 December 2026 that a word list could not solve: exam names in
place of codes, and a side that stands only in the name.
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
for p in (str(ROOT), str(ROOT / "src"), str(ROOT / "tests")):
    if p not in sys.path:
        sys.path.insert(0, p)

from bad_data import harness as h  # noqa: E402
from bad_data import round5 as r5  # noqa: E402
from review import answer, client_codes, intake  # noqa: E402
from review.prices import Prices  # noqa: E402

P = Prices()
SAMPLE = h.base_findings(h.SEED_DEFAULT)        # the 47 findings of the sample month, with their amounts
WORD = {"LT": "LEFT", "RT": "RIGHT", "both": "BILAT", "": ""}


def name_of(code: str, side: str = "") -> str:
    """A made-up name such as "EXAM 110 STANDARD" or, with the side in it, "EXAM 110 LEFT"."""
    return f"EXAM {code[-3:]} {WORD[side] or 'STANDARD'}"


def with_names(rows, side_in_name=False, claims=True):
    """The month with exam names in place of codes. Returns the lines of codes.csv that fit."""
    listed = {}
    def put(r, col, side):
        code = r[col]
        s = side if side_in_name else ""
        listed[name_of(code, s)] = (code, s)
        r[col] = name_of(code, s)
    for r in rows["exams"]:
        put(r, "exam_done", r["side"])
    for r in rows["orders"]:
        put(r, "exam_ordered", r["side"])
    if side_in_name:
        for n in ("exams", "orders"):
            for r in rows[n]:
                r["side"] = ""
    if claims:
        exam_codes = {c for c, s in P.side_of.items()}
        for r in rows["claims"]:
            if r["code"] in exam_codes:
                put(r, "code", "")
    return [f"{t},{c},{s}" for t, (c, s) in listed.items()]


def codes_file(cl, lines):
    return cl.write("codes.csv", "theirs,code,side,who,when\n" + "".join(f"{ln},A. Owner,2026-12-20\n" for ln in lines))


def test_c1_names_in_place_of_codes_with_the_list_give_the_sample_months_findings(tmp_path):
    rows = r5.rows_of()
    lines = with_names(rows)
    cl = codes_file(r5.Client(tmp_path), lines)
    o = cl.run(r5.as_files(rows))
    assert o.answer == intake.NOTES and o.reasons == ["NOTE-CODE-LIST"]
    assert tuple(r5.keys(o.findings)) == SAMPLE and len(o.findings) == 47
    notes = [i for i in o.intake.issues if i.reason == "NOTE-CODE-LIST"]
    assert {i.file for i in notes} == {"orders.csv", "exams.csv", "claims.csv"}
    assert all("held one of the client's exam names" in i.text and "EXAM " not in i.text for i in notes)
    assert "held one of the client's exam names" in r5.tab_text(cl.workbook(), "This run")


def test_c2_without_the_list_it_is_a_question_that_says_how_many_rows_and_guesses_nothing(tmp_path):
    rows = r5.rows_of()
    lines = with_names(rows)
    cl = r5.Client(tmp_path)
    o = cl.run(r5.as_files(rows))
    assert o.answer == intake.QUESTION and not o.findings and not cl.report()
    asked = [i for i in o.intake.issues if i.reason == "CODE-NAME-UNKNOWN"]
    assert len(asked) == len(lines)
    one = next(i for i in asked if i.local == f"the name: {name_of('71045')}")
    n = sum(r["exam_done"] == name_of("71045") for r in rows["exams"]) + sum(r["exam_ordered"] == name_of("71045") for r in rows["orders"]) + sum(r["code"] == name_of("71045") for r in rows["claims"])
    assert one.text.startswith(f"{n} rows hold an exam name that is not in the client's list of codes") and "EXAM" not in one.text
    assert "in orders.csv" in one.text and "in exams.csv" in one.text and "in claims.csv" in one.text


def test_c3_a_name_that_differs_by_one_letter_is_a_question_and_is_not_read_as_the_listed_one(tmp_path):
    rows = r5.rows_of()
    lines = with_names(rows)
    e = next(r for r in rows["exams"] if r["exam_done"] == name_of("71045"))
    e["exam_done"] = name_of("71045").replace("STANDARD", "STANDARDS")
    cl = codes_file(r5.Client(tmp_path), lines)
    o = cl.run(r5.as_files(rows))
    asked = [i for i in o.intake.issues if i.level == intake.QUESTION_LEVEL]
    assert o.answer == intake.QUESTION and [i.reason for i in asked] == ["CODE-NAME-UNKNOWN"]
    assert asked[0].text.startswith("1 row holds an exam name") and asked[0].rows and "not even when one letter differs" in asked[0].text


def test_c4_the_side_stands_only_in_the_name_and_the_list_gives_code_and_side(tmp_path):
    rows = r5.rows_of()
    lines = with_names(rows, side_in_name=True, claims=False)
    assert any(ln.endswith(",LT") for ln in lines) and all(r["side"] == "" for r in rows["exams"])
    cl = codes_file(r5.Client(tmp_path), lines)
    o = cl.run(r5.as_files(rows))
    assert o.answer == intake.NOTES, o.reasons
    assert tuple(r5.keys(o.findings)) == SAMPLE
    assert any("the side came from the name" in i.text for i in o.intake.issues if i.reason == "NOTE-CODE-LIST")


def test_c4_the_control_without_the_list_the_same_files_are_a_question(tmp_path):
    rows = r5.rows_of()
    with_names(rows, side_in_name=True, claims=False)
    o = r5.Client(tmp_path).run(r5.as_files(rows))
    assert o.answer == intake.QUESTION and not o.findings


def test_c5_a_name_whose_side_differs_from_the_side_column_is_a_question_with_the_count(tmp_path):
    rows = r5.rows_of()
    left = [r for r in rows["exams"] if r["side"] == "LT"][:3]
    for r in left:
        r["exam_done"] = name_of(r["exam_done"], "RT")
    lines = sorted({f"{r['exam_done']},73110,RT" for r in left})
    # the name says right for these rows, and the column says left
    for r in left:
        r["exam_done"] = lines[0].split(",")[0]
    cl = codes_file(r5.Client(tmp_path), lines[:1])
    o = cl.run(r5.as_files(rows))
    asked = [i for i in o.intake.issues if i.level == intake.QUESTION_LEVEL]
    assert o.answer == intake.QUESTION and [i.reason for i in asked] == ["CODE-NAME-SIDE-DIFFERS"]
    assert asked[0].text.startswith("exams.csv: 3 rows hold an exam name whose side in the client's list of codes is not the side in the column side.")


def test_c6_the_answer_tool_stores_a_name_with_who_and_when_and_the_next_run_reads_it(tmp_path, capsys):
    rows = r5.rows_of()
    lines = with_names(rows)
    missing = next(ln for ln in lines if ln.startswith(name_of("71045")))
    cl = codes_file(r5.Client(tmp_path), [ln for ln in lines if ln != missing])
    o = cl.run(r5.as_files(rows))
    (q,) = [i for i in o.intake.issues if i.level == intake.QUESTION_LEVEL]
    assert q.qid == f"CODE-NAME-UNKNOWN:{name_of('71045')}"
    assert answer.main([str(cl.about), q.qid, "7104", "--who", "Ehi"]) == 2                 # not a code
    assert answer.main([str(cl.about), q.qid, "71045:left", "--who", "Ehi"]) == 2            # not our word for a side
    assert answer.main([str(cl.about), q.qid, "71045", "--who", "Ehi", "--when", "2026-12-28"]) == 0
    assert "Stored in the list of codes" in capsys.readouterr().out
    last = (cl.about / "codes.csv").read_text(encoding="utf-8").splitlines()[-1]
    assert last == f"{name_of('71045')},71045,,Ehi,2026-12-28"
    assert answer.main([str(cl.about), q.qid, "71046", "--who", "Ehi"]) == 2                 # a name has one code only
    o = cl.run(r5.as_files(rows))
    assert o.answer == intake.NOTES and tuple(r5.keys(o.findings)) == SAMPLE


@pytest.mark.parametrize("line,says", [
    ("EXAM A,,,A. Owner,2026-12-20", "the column code is empty, or it does not hold a billing code"),
    ("EXAM A,7311,,A. Owner,2026-12-20", "does not hold a billing code"),
    ("EXAM A,73110,left,A. Owner,2026-12-20", "the column side holds a word that is not ours"),
    (",73110,,A. Owner,2026-12-20", "the column theirs is empty"),
    ("EXAM A,73110,,,2026-12-20", "who gave the code, or the day, is missing"),
    ("EXAM A,73110", "the line has 2 cells"),
])
def test_c7_a_line_we_cant_read_is_our_side_and_the_text_names_the_line(tmp_path, line, says):
    cl = r5.Client(tmp_path).write("codes.csv", "theirs,code,side,who,when\nEXAM B,71045,,A. Owner,2026-12-20\n" + line + "\n")
    o = cl.run(r5.as_files(r5.rows_of()))
    assert o.answer == "our side failed" and o.reasons == ["CLIENT-CODES-NOT-USABLE"] and not cl.report()
    (alert,) = cl.rec.alerts
    text = " ".join(str(v) for v in alert.values())
    assert "codes.csv, line 3" in text and says in text and "EXAM A" not in text and "Nothing was reviewed" in text


def test_c7_the_same_name_twice_and_other_headings_are_our_side():
    import tempfile
    for body, says in (("theirs,code,side,who,when\nEXAM A,73110,,A,2026-12-20\nexam a,73130,,A,2026-12-20\n", "line 3: the same name stands on line 2 too"),
                       ("name,code,side,who,when\nEXAM A,73110,,A,2026-12-20\n", "line 1: the headings are not ours")):
        with tempfile.TemporaryDirectory() as t:
            (Path(t) / "codes.csv").write_text(body, encoding="utf-8")
            with pytest.raises(client_codes.CodesTrouble) as e:
                client_codes.read(Path(t))
            assert says in e.value.text


def test_no_list_and_codes_in_the_files_is_as_before(tmp_path):
    o = r5.Client(tmp_path).run(r5.as_files(r5.rows_of()))
    assert o.answer == intake.DONE and tuple(r5.keys(o.findings)) == SAMPLE
    assert client_codes.is_code("71045") and client_codes.is_code("r0070") and client_codes.is_code("71045.0") and not client_codes.is_code("7104") and not client_codes.is_code("XR 1")
