"""Round 5, part 3: a test on exams that the client knows (known.csv). Made-up data only.

The cases K1 to K5 stand in tests/bad_data/round5/cases.md. They were written and committed before the code.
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
from review import intake, known  # noqa: E402
from review.pdf import read_text  # noqa: E402

SAMPLE = h.base_findings(h.SEED_DEFAULT)
HEAD = "exam_number,client_says,reason\n"


def exams_with_and_without_a_finding():
    rows = r5.rows_of()
    found = sorted({k.split(":")[1] for k, _, _ in SAMPLE if k.split(":")[1].startswith("X-")})
    by_subject = set(found)
    clean = [e["exam_number"] for e in rows["exams"] if e["status"] == "finished" and e["exam_number"] not in by_subject]
    return rows, found, clean


def month_folder(tmp_path, rows):
    folder = tmp_path / "month"
    folder.mkdir()
    for stem, raw in r5.as_files(rows).items():
        (folder / f"{stem}.csv").write_bytes(raw)
    return folder


def the_20(tmp_path):
    """10 right with no finding, 9 wrong with a finding, 1 wrong with no finding."""
    rows, _, clean = exams_with_and_without_a_finding()
    o = r5.Client(tmp_path / "probe").run(r5.as_files(rows))
    named = sorted({known.exam_of(f) for f in o.findings if known.exam_of(f)})
    clean = [n for n in clean if n not in named]
    lines = [f"{n},right," for n in clean[:10]] + [f"{n},wrong,we know this one" for n in named[:9]] + [f"{clean[10]},wrong,the home was billed twice"]
    return rows, lines, clean[10], named


def test_k1_four_counts_one_line_where_we_differ_and_the_sentence(tmp_path, capsys):
    rows, lines, differs, _ = the_20(tmp_path)
    about = tmp_path / "about"
    about.mkdir()
    (about / "known.csv").write_text(HEAD + "\n".join(lines) + "\n", encoding="utf-8")
    pdf = tmp_path / "test.pdf"
    assert known.main([str(month_folder(tmp_path, rows)), "--about", str(about), "--pdf", str(pdf), "--today", h.NOW.date().isoformat()]) == 0
    out = capsys.readouterr().out
    assert "Tested first on 20 exams that you know. We agreed on 19." in out
    pages = read_text(pdf.read_bytes())
    assert len(pages) == 1
    text = " ".join(pages[0])
    assert "Tested first on 20 exams that you know. We agreed on 19." in text
    for count, words in (("10", "You say right. We found nothing."), ("9", "You say wrong. We found something."), ("0", "You say right. We found something."), ("1", "You say wrong. We found nothing.")):
        assert any(ln.split() and ln.split()[0] == count and words in ln for ln in pages[0]) or f"{count} {words}" in text, (count, words)
    differ_lines = [ln for ln in pages[0] if differs in ln]
    assert len(differ_lines) == 1 and "You say wrong. We found nothing for this exam." in text and "the home was billed twice" in text


def test_k1_an_exam_the_client_calls_right_and_we_find_something_gets_our_reason(tmp_path):
    rows, lines, _, named = the_20(tmp_path)
    c = known.compare(known_from(tmp_path, [f"{named[0]},right,"]), {e["exam_number"] for e in rows["exams"]}, r5.Client(tmp_path / "x").run(r5.as_files(rows)).findings)
    assert (len(c.right_nothing), len(c.wrong_found), len(c.right_found), len(c.wrong_nothing)) == (0, 0, 1, 0)
    assert c.reasons[named[0]] and c.reasons[named[0]] != known.NOTHING and c.sentence() == "Tested first on 1 exam that you know. We agreed on 0."


def known_from(tmp_path, lines):
    folder = tmp_path / "k"
    folder.mkdir(exist_ok=True)
    (folder / "known.csv").write_text(HEAD + "\n".join(lines) + "\n", encoding="utf-8")
    return known.read(folder)


def test_k1_the_summary_of_the_run_carries_the_sentence(tmp_path):
    rows, lines, _, _ = the_20(tmp_path)
    cl = r5.Client(tmp_path).write("known.csv", HEAD + "\n".join(lines) + "\n")
    o = cl.run(r5.as_files(rows))
    assert o.answer == intake.DONE
    assert "Tested first on 20 exams that you know. We agreed on 19." in cl.summary_text()


def test_k2_without_the_file_the_summary_says_nothing_about_it(tmp_path):
    cl = r5.Client(tmp_path)
    cl.run(r5.as_files(r5.rows_of()))
    assert "Tested first" not in cl.summary_text() and "that you know" not in cl.summary_text()
    assert known.main([str(tmp_path), "--about", str(cl.about), "--pdf", str(tmp_path / "t.pdf")]) == 2 and not (tmp_path / "t.pdf").exists()


def test_k3_an_exam_that_is_not_in_the_files_is_listed_and_not_counted(tmp_path, capsys):
    rows, lines, _, _ = the_20(tmp_path)
    about = tmp_path / "about"
    about.mkdir()
    (about / "known.csv").write_text(HEAD + "\n".join(lines + ["X-9999,wrong,"]) + "\n", encoding="utf-8")
    pdf = tmp_path / "test.pdf"
    assert known.main([str(month_folder(tmp_path, rows)), "--about", str(about), "--pdf", str(pdf), "--today", h.NOW.date().isoformat()]) == 0
    assert "Tested first on 20 exams" in capsys.readouterr().out
    text = " ".join(read_text(pdf.read_bytes())[0])
    assert "1 exam of your list is not in the files of this month. We did not count it: X-9999." in text


@pytest.mark.parametrize("line,says", [("X-0001,maybe,", "the column client_says holds a word that is not ours"), ("X-0001,,", "client_says"), (",right,", "the column exam_number is empty"), ("X-0001,right", "the line has 2 cells")])
def test_k4_a_line_we_cant_read_is_our_side_with_the_line(tmp_path, line, says, capsys):
    cl = r5.Client(tmp_path).write("known.csv", HEAD + "X-0002,right,\n" + line + "\n")
    assert known.main([str(tmp_path), "--about", str(cl.about), "--pdf", str(tmp_path / "t.pdf")]) == 2
    err = capsys.readouterr().err
    assert "Our side failed" in err and "known.csv, line 3" in err and says in err and "maybe" not in err and not (tmp_path / "t.pdf").exists()
    o = cl.run(r5.as_files(r5.rows_of()))
    assert o.answer == "our side failed" and o.reasons == ["KNOWN-EXAMS-NOT-USABLE"] and not cl.report()


def test_k5_the_report_is_the_same_before_and_after_the_test(tmp_path, capsys):
    rows, lines, _, _ = the_20(tmp_path)
    cl = r5.Client(tmp_path)
    o1 = cl.run(r5.as_files(rows))
    before = {n: b for n, b in cl.report().items() if n.endswith(".csv") or n == "run.txt"}
    (cl.about / "known.csv").write_text(HEAD + "\n".join(lines) + "\n", encoding="utf-8")
    assert known.main([str(month_folder(tmp_path, rows)), "--about", str(cl.about), "--pdf", str(tmp_path / "t.pdf"), "--today", h.NOW.date().isoformat()]) == 0
    assert {n: b for n, b in cl.report().items() if n in before} == before
    o2 = cl.run(r5.as_files(rows))
    assert r5.keys(o2.findings) == r5.keys(o1.findings) and tuple(r5.keys(o2.findings)) == SAMPLE
