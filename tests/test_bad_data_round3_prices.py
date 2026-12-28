"""Round 3, part 2: the right state and the right year. Made-up data and made-up price lists only.

Before round 3 the program had one price list, Florida 2026. A month of January 2027, a company in
another state, and amounts at 80% or 200% of our list all ended as "done", with no word.

The plan, committed before the code:

| Case | The answer it must get |
|---|---|
| The month is January 2027, the list is for 2026 | Our side: we have no prices for Florida in January 2027 |
| The month is October 2025 | Our side: we have no prices for Florida in October 2025 |
| The client's settings say Texas, and we hold no list for Texas | Our side: we have no prices for Texas in October 2026 |
| A month before the day a fee came into use | Our side: no prices for that month. Never the later fee |
| A price changes inside the month | Our side, and it says so. Never one of the two prices in silence |
| The client's settings name no state | Our side: the state is not known. Never a guess |
| A price list of ours is cut off or does not add up | Our side: our price list is cut off. It names the list (sealed case O5) |
| The trip fee is another state's | A question: the trip fee does not fit, the exam prices do |
| Every amount is 3% higher | A question: about 103% of our list |
| The amounts are 80% of our list | A question: perhaps the amounts paid, not the amounts allowed |
| The amounts are twice our list | A question: perhaps the charges |
| The good month | Done, the same 47 findings, no question |

Round 4 (27 December 2026) brought Medicare's lists for Florida, Texas, Oklahoma and New York, 2026 and 2027, by price
area. So three lines of this plan name another month or state now, and one has a new answer:

- "January 2027" is January 2028 here: we hold 2027 now.
- "Texas" is Georgia here: we hold Texas now.
- "A month before the day a fee came into use" is tested on the made-up state only: we hold Florida's earlier trip fee now.
- "A price changes inside the month": `price_lists.pick`, which gives one list for a run of days, still refuses. The
  review itself now gives each line the price of its own day (tests/test_prices_by_area.py).
"""
from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
for p in (str(ROOT), str(ROOT / "src"), str(ROOT / "tests")):
    if p not in sys.path:
        sys.path.insert(0, p)

from bad_data import cases as c  # noqa: E402
from bad_data import harness as h  # noqa: E402
from bad_data import round3 as r3  # noqa: E402
from review import price_lists  # noqa: E402
from review.prices import PRICE_FILE  # noqa: E402

GOOD = lambda: dict(h.base(h.SEED_DEFAULT))  # noqa: E731

# A made-up state with made-up prices. Its trip fee changes on 18 May 2026, and its second list is for 2027.
HEAD = "code,plain_words,kind,whole_exam,scan_only,reading_only,fee,note,good_from,good_through\n"
NORTHLAND_2026 = HEAD + (
    "71045,Chest x-ray (1 view),x-ray,30.00,20.00,10.00,,,2026-01-01,2026-12-31\n"
    "Q0092,Set-up of the portable x-ray machine,fee,,,,25.00,,2026-01-01,2026-12-31\n"
    "R0070,Trip for one patient,fee,,,,100.00,,2026-01-01,2026-05-17\n"
    "R0070,Trip for one patient,fee,,,,150.00,,2026-05-18,2026-12-31\n"
    "R0075,Trip shared by several patients,fee,,,,,,2026-01-01,2026-12-31\n")
NORTHLAND_2027 = HEAD + (
    "71045,Chest x-ray (1 view),x-ray,33.00,22.00,11.00,,,2027-01-01,2027-12-31\n"
    "Q0092,Set-up of the portable x-ray machine,fee,,,,26.00,,2027-01-01,2027-12-31\n"
    "R0070,Trip for one patient,fee,,,,160.00,,2027-01-01,2027-12-31\n"
    "R0075,Trip shared by several patients,fee,,,,,,2027-01-01,2027-12-31\n")


def register(tmp_path: Path, lists: dict[str, tuple[str, str]], spoil=None) -> Path:
    """A made-up register in a folder of its own: {file name: (state, text of the list)}."""
    lines = ["file,state,source,rows,total"]
    for name, (state, text) in lists.items():
        (tmp_path / name).write_text(text, encoding="utf-8", newline="")
        rows, total = price_lists.count(tmp_path / name)
        lines.append(f"{name},{state},Made up for a test,{rows},{total:.2f}")
    reg = tmp_path / "price-lists.csv"
    reg.write_text("\n".join(lines) + "\n", encoding="utf-8")
    if spoil:
        spoil(tmp_path)
    return reg


@pytest.fixture
def northland(tmp_path):
    return register(tmp_path, {"northland-2026.csv": ("Northland", NORTHLAND_2026), "northland-2027.csv": ("Northland", NORTHLAND_2027)})


# ---------------------------------------------------------------- the list is picked by the state and by the day

def test_the_day_picks_the_price(northland):
    assert price_lists.pick("Northland", [date(2026, 3, 5)], register=northland).trip == 100.00
    assert price_lists.pick("Northland", [date(2026, 5, 18), date(2026, 10, 31)], register=northland).trip == 150.00
    p = price_lists.pick("Northland", [date(2027, 1, 4)], register=northland)
    assert (p.trip, p.setup, p.whole("71045")) == (160.00, 26.00, 33.00)


def test_a_price_that_changes_inside_the_month_is_never_used_in_silence(northland):
    with pytest.raises(price_lists.TwoPrices) as e:
        price_lists.pick("Northland", [date(2026, 5, 4), date(2026, 5, 29)], register=northland)
    assert "R0070" in str(e.value) and "18 May 2026" in str(e.value)


@pytest.mark.parametrize("state, days, said", [("Texas", [date(2027, 1, 4)], "Texas in January 2027"), ("Northland", [date(2025, 10, 1)], "Northland in October 2025"),
                                               ("Northland", [date(2028, 2, 1), date(2028, 2, 20)], "Northland in February 2028"), ("northland ", [date(2026, 3, 5)], None)])
def test_no_list_for_that_state_or_that_day_is_never_another_list(northland, state, days, said):
    if said is None:
        assert price_lists.pick(state, days, register=northland).trip == 100.00      # capitals and spaces in the state's name do not matter
        return
    with pytest.raises(price_lists.NoPrices, match=f"we have no prices for {said}"):
        price_lists.pick(state, days, register=northland)


def test_the_repos_own_register_adds_up_and_holds_the_sample_list_once():
    lists = price_lists.read_register()
    assert len(lists) == 17 and sum(x.rows for x in lists) == 880 and PRICE_FILE.name not in [x.file.name for x in lists]
    assert all(x.source.startswith("CMS carrier-specific files") for x in lists)
    p = price_lists.pick("Florida", [date(2026, 10, 1), date(2026, 10, 31)], area="99")
    assert (p.trip, p.setup) == (266.22, 24.77)
    with pytest.raises(price_lists.NoPrices, match="Florida in March 2028"):
        price_lists.pick("Florida", [date(2028, 3, 2)], area="99")


# ---------------------------------------------------------------- a list that is cut off or does not add up is never used

def cut_in_a_row(folder):
    p = folder / "northland-2026.csv"
    p.write_bytes(p.read_bytes()[:-30])


def a_row_less(folder):
    p = folder / "northland-2026.csv"
    p.write_text("".join(p.read_text(encoding="utf-8").splitlines(keepends=True)[:-1]), encoding="utf-8", newline="")


def a_price_changed(folder):
    p = folder / "northland-2026.csv"
    p.write_text(p.read_text(encoding="utf-8").replace("25.00", "52.00"), encoding="utf-8", newline="")


@pytest.mark.parametrize("spoil, said", [(cut_in_a_row, "cut off"), (a_row_less, "5 rows"), (a_price_changed, "add up")])
def test_a_price_list_that_is_cut_off_or_does_not_add_up_is_never_used(tmp_path, spoil, said):
    reg = register(tmp_path, {"northland-2026.csv": ("Northland", NORTHLAND_2026), "northland-2027.csv": ("Northland", NORTHLAND_2027)}, spoil)
    with pytest.raises(price_lists.CutOff) as e:
        price_lists.pick("Northland", [date(2026, 10, 5)], register=reg)
    assert "northland-2026.csv" in str(e.value) and said in str(e.value)
    with pytest.raises(price_lists.CutOff):                        # also when the month needs another list of ours: no list is trusted beside a broken one
        price_lists.pick("Northland", [date(2027, 1, 5)], register=reg)


def test_sealed_case_O5_our_own_cut_off_price_list_is_named_in_the_mail(tmp_path):
    raw = PRICE_FILE.read_bytes()
    short = tmp_path / "prices.csv"
    short.write_bytes(raw[:len(raw) // 2 - 3])
    o, rec, files, _ = r3.run(GOOD(), price_file=short)
    assert (o.answer, o.side, o.reasons, files) == (c.OUR_SIDE, c.OURS, ["PRICES-CUT-OFF"], {})
    (a,) = rec.alerts
    assert "price list" in a["wrong"] and "cut off" in a["wrong"] and "prices.csv" in a["wrong"] and a["side"].startswith(c.OURS)


# ---------------------------------------------------------------- whole runs

@pytest.mark.parametrize("move, now, said", [(r3.JANUARY_2028, r3.NOW_2028, "Florida in January 2028"), (r3.OCTOBER_2025, r3.NOW_2025, "Florida in October 2025")])
def test_a_month_that_our_list_is_not_good_for_is_our_side_and_nothing_is_reviewed(move, now, said):
    o, rec, files, _ = r3.run(r3.shift(GOOD(), **move), now=now)
    assert (o.answer, o.side, o.reasons, files) == (c.OUR_SIDE, c.OURS, ["NO-PRICES"], {})
    (a,) = rec.alerts
    assert f"we have no prices for {said}" in a["wrong"] and "Nothing was reviewed" in a["wrong"] + a["did"]


def test_the_clients_state_comes_from_the_clients_settings():
    o, rec, files, _ = r3.run(GOOD(), client="017", client_settings={"state": "Georgia"})
    assert (o.answer, o.side, o.reasons, files) == (c.OUR_SIDE, c.OURS, ["NO-PRICES"], {})
    assert "we have no prices for Georgia in October 2026" in rec.alerts[0]["wrong"]
    o, rec, files, same = r3.run(GOOD(), client="017", client_settings={"state": "Florida"})
    assert (o.answer, same) == (c.DONE, True)


@pytest.mark.parametrize("client_settings", [None, {}, {"state": ""}, {"company": "Sample Mobile Imaging"}])
def test_a_client_with_no_state_in_its_settings_is_never_guessed(client_settings):
    o, rec, files, _ = r3.run(GOOD(), client="017", client_settings=client_settings)
    assert (o.answer, o.side, o.reasons, files) == (c.OUR_SIDE, c.OURS, ["CLIENT-STATE-MISSING"], {})
    assert "state" in rec.alerts[0]["wrong"] and "Florida" not in r3.mail_text(rec)


def test_the_sample_client_has_its_state_in_the_repo():
    o, rec, files, same = r3.run(GOOD())                      # client 003, the made-up sample company
    assert (o.answer, o.reasons, same, rec.alerts) == (c.DONE, [], True, [])


# ---------------------------------------------------------------- the file's own amounts against our list

AMOUNTS = [
    ("the trip fee of another state", lambda d: r3.recount(r3.edit(d, "claims", lambda i, r: {**r, "allowed_amount": f"{float(r['allowed_amount']) * 342.37 / 266.22:.2f}" if r["code"] in ("R0070", "R0075") and r["allowed_amount"] else r["allowed_amount"]})),
     ["trip fee", "exam prices do"]),
    ("3% higher", r3.money(lambda x: x * 1.03), ["about 103% of our list"]),
    ("80%: the amounts paid", r3.money(lambda x: x * 0.8), ["about 80% of our list", "perhaps the amounts paid, not the amounts allowed"]),
    ("twice: the charges", r3.money(lambda x: x * 2), ["about twice our list", "perhaps the charges"]),
]


@pytest.mark.parametrize("what, change, said", AMOUNTS, ids=[a[0] for a in AMOUNTS])
def test_amounts_that_do_not_fit_our_list_are_a_question_that_says_what_it_looks_like(what, change, said):
    o, rec, files, _ = r3.run(change(GOOD()))
    assert (o.answer, o.reasons, files) == (c.QUESTION, ["AMOUNTS-DONT-FIT-PRICES"], {})
    q = r3.top(o, "AMOUNTS-DONT-FIT-PRICES")
    assert (q.file, q.column) == ("claims.csv", "allowed_amount") and "Florida" in q.text
    for words in said:
        assert words in q.text, q.text
    assert len(rec.alerts) == 1 and h.forbidden_in(r3.mail_text(rec), h.SEED_DEFAULT) == []
    assert "$" not in rec.alerts[0]["wrong"]                   # no value from a cell, and no amount


def test_the_answer_go_on_lets_the_month_through_with_a_note():
    change = r3.money(lambda x: x * 1.03)
    o, rec, files, _ = r3.run(change(GOOD()), client_settings={"state": "Florida"}, answers=[("AMOUNTS-DONT-FIT-PRICES", "go-on")])
    assert o.answer == c.NOTES and "AMOUNTS-DONT-FIT-PRICES" in o.reasons and files


@pytest.mark.parametrize("seed", h.SEEDS)
def test_the_good_month_gets_no_question_about_amounts(seed):
    o, rec, files, same = r3.run(dict(h.base(seed)), seed=seed)
    assert (o.answer, o.reasons, same, rec.alerts) == (c.DONE, [], True, [])


def test_the_limit_for_amounts_stands_beside_what_64_good_months_showed():
    from review import together
    low, high = together.AMOUNTS_MEASURED
    # The plan had a share of 95% here. That let 10 wrong amounts pass, so the limit became a count: stricter, not looser.
    assert (low, high) == (1.0, 1.0) and (together.AMOUNTS_MOST_MEASURED, together.AMOUNTS_MAY_DIFFER) == (0, 2)
