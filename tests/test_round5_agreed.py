"""Round 5, part 4: one page of what we agreed, and the client's yes. Made-up data only.

The cases A1 to A6 stand in tests/bad_data/round5/cases.md. They were written and committed before the code.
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
from review import agreed, intake  # noqa: E402
from review.pdf import read_text  # noqa: E402

SAMPLE = h.base_findings(h.SEED_DEFAULT)
SETTINGS = "what,value\ncompany,Sample Mobile Imaging\nstate,Florida\ntime_zone,America/New_York\nmonth,October 2026\nkinds,x-ray; ultrasound; EKG\n"
HOMES = "home,state,county\n" + "".join(f"Home {c},Florida,Orange\n" for c in "ABCDEFGH")
WORDS = "kind,theirs,ours,who,when\n" + "".join(f"{k},{t},{o},A. Owner,2026-12-20\n" for k, t, o in (
    ("status:exams", "Completed", "finished"), ("status:exams", "Void", "cancelled"), ("payer:claims", "MCR B", "Medicare"), ("column:exams", "Accession", "exam_number")))
CODES = "theirs,code,side,who,when\nXR WRIST 3V LT,73110,LT,A. Owner,2026-12-20\nCHEST 1V,71045,,A. Owner,2026-12-20\nEKG TRACE,93005,,A. Owner,2026-12-20\n"
RULES = "rule,what,value,why,who,when\nleave-out,home,Home G,We bill Home G by a contract,A. Owner,2026-12-20\nnever-billed,code,93005,Our EKGs are part of the visit,A. Owner,2026-12-20\n"
WISHES = "wish,who,when\nA list for each biller,A. Owner,2026-12-21\n"


def folder(tmp_path, **over):
    d = tmp_path / "about"
    d.mkdir(parents=True, exist_ok=True)
    files = {"settings.csv": SETTINGS, "homes.csv": HOMES, "words.csv": WORDS, "codes.csv": CODES, "rules.csv": RULES, "wishes.csv": WISHES, **over}
    for name, text in files.items():
        if text is not None:
            (d / name).write_text(text, encoding="utf-8", newline="\n")
    return d


def page_text(pdf: Path):
    pages = read_text(pdf.read_bytes())
    return pages, [" ".join(p) for p in pages]


def test_a1_one_pdf_with_the_six_parts_and_a_second_page_with_every_word(tmp_path, capsys):
    d = folder(tmp_path)
    pdf = tmp_path / "agreed.pdf"
    assert agreed.main([str(d), "--pdf", str(pdf)]) == 0
    pages, text = page_text(pdf)
    assert len(pages) == 2
    for part in ("1. The month, the homes and the kinds of exam", "2. What we leave out, and why", "3. How we read your words", "4. How the list is sorted", "5. What we can't do yet", "6. Your yes"):
        assert part in text[0], part
    assert "The first month: October 2026. The state: Florida. The kinds of exam: x-ray; ultrasound; EKG." in text[0]
    assert "8 nursing homes: Home A, Home B" in text[0]
    assert "We leave out the exams at Home G. You said:" in text[0] and "We bill Home G by a contract" in text[0] and "(A. Owner, 2026-12-20)" in text[0]
    assert "We don't list as never billed the exams with code 93005." in text[0]
    assert "These are 5 of 7. The next page lists every one." in text[0]
    assert "sorted as before" in text[0]
    assert "A list for each biller (A. Owner, 2026-12-21)." in text[0]
    assert "Yes, this is what we agreed." in text[0] and "Name:" in text[0]
    assert "How we read your words: every one" in text[1]
    for words in ("your word \"Completed\" means finished", "your column \"Accession\" is our column exam_number", "Your exam name \"XR WRIST 3V LT\" is the billing code 73110, side LT.", "Your exam name \"EKG TRACE\" is the billing code 93005."):
        assert words in text[1].replace("  ", " "), words


def test_a1_five_words_or_fewer_is_one_page_and_an_empty_folder_says_not_said_yet(tmp_path):
    d = folder(tmp_path, **{"codes.csv": None})
    pdf = tmp_path / "a.pdf"
    assert agreed.main([str(d), "--pdf", str(pdf)]) == 0
    pages, text = page_text(pdf)
    assert len(pages) == 1 and "The next page" not in text[0]
    empty = tmp_path / "empty"
    empty.mkdir()
    assert agreed.main([str(empty), "--pdf", str(pdf)]) == 0
    pages, text = page_text(pdf)
    assert len(pages) == 1 and "The first month: not said yet." in text[0] and "The nursing homes: not said yet." in text[0]
    assert "Nothing. Every finished exam is compared." in text[0] and "We have no word list for you." in text[0] and "Nothing is open." in text[0]


def _client(tmp_path, first=None):
    cl = r5.Client(tmp_path)
    cl.write("settings.csv", "what,value\nstate,Florida\ntime_zone,America/New_York\n" + (f"first,{first}\n" if first is not None else ""))
    cl.write("homes.csv", (ROOT / "data" / "billing-review" / "sample-homes.csv").read_text(encoding="utf-8"))
    return cl


def _list(cl):
    ws = cl.workbook()["Findings"]
    rows = [r for r in ws.iter_rows(min_row=1, values_only=True) if isinstance(r[0], int)]
    head = next(r for r in ws.iter_rows(min_row=1, values_only=True) if r[0] == "Number" or (isinstance(r[0], str) and r[0].startswith("No")))
    return head, rows


@pytest.mark.parametrize("first", ["amount", "home", "kind", "date"])
def test_a2_the_setting_first_sorts_only_the_list_of_the_workbook(tmp_path, first):
    plain = _client(tmp_path / "plain")
    o0 = plain.run(r5.as_files(r5.rows_of()))
    assert o0.answer in (intake.DONE, intake.NOTES), o0.reasons
    head, rows0 = _list(plain)
    cl = _client(tmp_path / "sorted", first)
    o = cl.run(r5.as_files(r5.rows_of()))
    assert r5.keys(o.findings) == r5.keys(o0.findings) and tuple(r5.keys(o.findings)) == SAMPLE      # the same findings and amounts
    _, rows = _list(cl)
    assert sorted(rows, key=lambda r: r[0]) == rows0 and [r[0] for r in rows0] == sorted(r[0] for r in rows0)
    col = {"amount": 14, "home": 5, "kind": 6, "date": 4}[first]
    values = [r[col] for r in rows]
    if first == "amount":
        money = [v for v in values if isinstance(v, (int, float))]
        assert money == sorted(money, reverse=True) and len(money) > 10 and values[:len(money)] == money     # the largest first, findings with no amount last
        assert [r[0] for r in rows] != [r[0] for r in rows0]
    else:
        assert values == sorted(values)
    assert plain.report()[next(n for n in plain.report() if n.endswith(".pdf"))][:4] == b"%PDF"
    # the three totals on the first tab are the same
    assert r5.tab_text(cl.workbook(), "Start here") == r5.tab_text(plain.workbook(), "Start here")


def test_a3_another_word_in_first_is_our_side_and_the_text_names_the_setting(tmp_path, capsys):
    cl = _client(tmp_path, "biggest")
    o = cl.run(r5.as_files(r5.rows_of()))
    assert o.answer == "our side failed" and o.reasons == ["SETTING-NOT-OURS"] and not cl.report()
    text = " ".join(str(v) for v in cl.rec.alerts[0].values())
    assert "the setting first holds a word that is not ours" in text and "biggest" not in text
    assert agreed.main([str(cl.about), "--pdf", str(tmp_path / "a.pdf")]) == 2
    assert "the setting first" in capsys.readouterr().err and not (tmp_path / "a.pdf").exists()


def test_a4_a_wish_stands_on_the_page_and_no_wish_is_dropped(tmp_path):
    many = "wish,who,when\n" + "".join(f"Wish number {i} is a made-up wish with enough words to fill a whole line of the page,A. Owner,2026-12-21\n" for i in range(1, 61))
    d = folder(tmp_path, **{"wishes.csv": many})
    pdf = tmp_path / "a.pdf"
    assert agreed.main([str(d), "--pdf", str(pdf)]) == 0
    _, text = page_text(pdf)
    whole = " ".join(text)
    assert all(f"Wish number {i} is" in whole for i in range(1, 61)) and "6. Your yes" in whole
    d2 = folder(tmp_path / "bad", **{"wishes.csv": "wish,who,when\nA wish,,2026-12-21\n"})
    assert agreed.main([str(d2), "--pdf", str(pdf)]) == 2


def test_a5_a_change_after_the_yes_makes_the_next_run_ask_first_and_a_new_yes_lets_it_go_on(tmp_path, capsys):
    cl = _client(tmp_path)
    cl.rules("never-billed,exam,X-0002,This exam was a free repeat")
    assert agreed.main([str(cl.about), "--yes", "A. Owner", "--when", "2026-12-22"]) == 0
    assert (cl.about / "agreed.csv").read_text(encoding="utf-8").splitlines()[1].startswith("A. Owner,2026-12-22,")
    o = cl.run(r5.as_files(r5.rows_of()))
    assert o.answer == intake.NOTES and o.findings and "No yes of the client" not in r5.tab_text(cl.workbook(), "This run")
    pdf = tmp_path / "a.pdf"
    agreed.main([str(cl.about), "--pdf", str(pdf)])
    assert "Yes on file: A. Owner, 2026-12-22." in page_text(pdf)[1][0]
    before = cl.report()
    # the client's rules change
    cl.rules("never-billed,exam,X-0002,This exam was a free repeat", "never-billed,exam,X-0001,This exam was a free repeat too")
    o = cl.run(r5.as_files(r5.rows_of()))
    assert o.answer == intake.QUESTION and o.reasons == ["RULES-CHANGED-SINCE-YES"] and cl.report() == before       # the earlier report stays
    text = " ".join(str(v) for v in cl.rec.alerts[0].values())
    assert "the rules changed since the client said yes." in text and 'python -m review.agreed <the client folder> --yes "<name>"' in text and "review.answer" not in text
    agreed.main([str(cl.about), "--pdf", str(pdf)])
    assert "The rules changed since the client said yes. The last yes was from A. Owner, 2026-12-22." in page_text(pdf)[1][0]
    assert agreed.main([str(cl.about), "--yes", "A. Owner", "--when", "2026-12-28"]) == 0
    o = cl.run(r5.as_files(r5.rows_of()))
    assert o.answer == intake.NOTES and o.findings, o.reasons


@pytest.mark.parametrize("name", ["settings.csv", "words.csv", "codes.csv", "homes.csv"])
def test_a5_each_of_the_five_files_counts(tmp_path, name):
    d = folder(tmp_path)
    agreed.say_yes(d, "A. Owner", "2026-12-22")
    assert agreed.state(d) == "yes"
    (d / "wishes.csv").write_text(WISHES + "One more wish,A. Owner,2026-12-23\n", encoding="utf-8")
    assert agreed.state(d) == "yes", "a wish is not one of the five files"
    (d / name).write_text((d / name).read_text(encoding="utf-8") + "\n", encoding="utf-8")
    assert agreed.state(d) == "changed"
    (d / name).unlink()
    assert agreed.state(d) == "changed"


def test_a6_without_a_yes_the_run_works_as_before_and_says_so_in_its_notes(tmp_path):
    cl = _client(tmp_path)
    o = cl.run(r5.as_files(r5.rows_of()))
    assert o.answer == intake.DONE and tuple(r5.keys(o.findings)) == SAMPLE
    assert agreed.NO_YES in r5.tab_text(cl.workbook(), "This run")
    assert agreed.state(cl.about) == ""
