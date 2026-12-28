"""Round 4, part 1: Medicare's real price lists, by price area and by day. Made-up months only.

Medicare has more than one price inside a state. The price goes by the place where the exam was done
(Medicare Claims Processing Manual, chapter 1, section 10.1.1; chapter 13, section 90.3 for the portable x-ray fees).

The plan, written before the code:

| Case | The answer it must get |
|---|---|
| The pinned prices of CMS and the contractors | The lists give them, to the cent |
| The register | 17 lists, each with its area, its counties, its rows and its total. The sample's own list is not in it twice |
| A county finds its area. "All other counties" is what is left | Miami-Dade is Miami. Alachua is the rest of Florida |
| A name close to a named county, or the area's own name, where the county should stand | Not placed: a question, never the rest of the state |
| A home with no line in homes.csv | A question that names how many homes. No home is named in the mail |
| A client's folder with no homes.csv | The same question |
| Homes in two areas | Each exam gets the price of its own home. The tab "Prices used" shows both areas |
| Homes in two states | The same, with each state's trip fee |
| The files carry one area's prices for every home | A question: the amounts do not fit |
| May 2026 in Florida: the trip fee changes on 18 May | Each line gets the price of its own day. Done |
| May 2026 with the later fee on every line | A question: the trip fee does not fit |
| New York in January 2027 | Our side: we have no trip fee for New York in January 2027 |
| A state we hold no list for | Our side: we have no prices for that state |
| The sample month | 47 findings, $1,533.44, $2,360.58 and $1,318.03, as before |
"""
from __future__ import annotations

import io
import sys
from datetime import date
from pathlib import Path

import pytest
from openpyxl import load_workbook

ROOT = Path(__file__).resolve().parents[1]
for p in (str(ROOT), str(ROOT / "src"), str(ROOT / "tests")):
    if p not in sys.path:
        sys.path.insert(0, p)

from bad_data import cases as c  # noqa: E402
from bad_data import harness as h  # noqa: E402
from bad_data import round3 as r3  # noqa: E402
from review import places, price_lists, reader_csv  # noqa: E402
from review.findings import AT_RISK, COLLECT, GO_BACK  # noqa: E402
from review.prices import PRICE_FILE, Prices  # noqa: E402

GOOD = lambda: dict(h.base(h.SEED_DEFAULT))  # noqa: E731
HOMES = [f"Home {x}" for x in "ABCDEFGH"]
REST = {x: ("Florida", "Alachua") for x in HOMES}


def area(state: str, number: str, day: date) -> Prices:
    return price_lists.pick(state, [day], area=number)


def reprice(d: dict, homes: dict[str, tuple[str, str]]) -> dict:
    """Give every paid Medicare line the price of its own home and its own day, as Medicare would have allowed it."""
    month = reader_csv.month_from_rows({n: r3.rows(d[n]) for n in c.FILES})
    book = price_lists.book(homes, month)
    new = [book.line_price(line) if line.payer == "Medicare" and line.status == "paid" and line.allowed_amount is not None else None for line in month.claims]
    r3.edit(d, "claims", lambda i, r: {**r, "allowed_amount": f"{new[i]:.2f}"} if new[i] is not None else r)
    return r3.recount(d)


def tab(files: dict, name: str) -> list[list]:
    ws = load_workbook(io.BytesIO(files["billing-review.xlsx"]))[name]
    return [[v for v in row] for row in ws.iter_rows(values_only=True)]


# ---------------------------------------------------------------- the pinned prices

PINNED = [
    ("Florida", "04", date(2026, 6, 1), "scan", "71046", 24.49), ("Florida", "04", date(2027, 6, 1), "scan", "71046", 24.84),
    ("Texas", "18", date(2027, 6, 1), "scan", "71046", 22.77), ("Oklahoma", "00", date(2026, 6, 1), "scan", "71046", 20.54),
    ("New York", "01", date(2026, 6, 1), "scan", "93970", 177.02), ("Texas", "99", date(2027, 6, 1), "setup", "Q0092", 23.50),
    ("Florida", "99", date(2026, 4, 1), "trip", "R0070", 154.64), ("Florida", "03", date(2026, 5, 17), "trip", "R0070", 154.64),
    ("Florida", "04", date(2026, 5, 18), "trip", "R0070", 266.22), ("Florida", "99", date(2027, 1, 1), "trip", "R0070", 272.88),
    ("Texas", "11", date(2026, 7, 1), "trip", "R0070", 342.37), ("Texas", "31", date(2027, 7, 1), "trip", "R0070", 350.93),
]


@pytest.mark.parametrize("state, number, day, what, code, price", PINNED, ids=[f"{p[0]} {p[1]} {p[2]} {p[4]}" for p in PINNED])
def test_the_pinned_prices(state, number, day, what, code, price):
    p = area(state, number, day)
    assert {"scan": lambda: p.scan(code), "setup": lambda: p.setup, "trip": lambda: p.trip}[what]() == price


def test_the_register_holds_17_lists_and_each_adds_up():
    lists = price_lists.read_register()
    by_state = {}
    for x in lists:
        by_state.setdefault(x.state, []).append(x)
    assert {s: len(v) for s, v in by_state.items()} == {"Florida": 3, "Texas": 8, "Oklahoma": 1, "New York": 5}
    assert sum(x.rows for x in lists) == 880 and all(x.area and x.area_name and x.counties for x in lists)
    assert all(len([x for x in v if x.rest]) == 1 for v in by_state.values()), "each state has one list for what is left"
    for x in lists:
        assert price_lists.count(x.file) == (x.rows, x.total)


def test_the_samples_own_list_has_the_prices_of_the_rest_of_florida_and_is_in_the_register_once():
    assert PRICE_FILE.name not in [x.file.name for x in price_lists.read_register()]
    old, new = Prices(), area("Florida", "99", date(2026, 10, 15))
    assert len(old.rows) == len(new.rows) == 26
    for p in old.rows:
        q = new.by_code[p.code]
        assert (p.whole_exam, p.scan_only, p.reading_only, p.fee, p.kind, p.plain_words) == (q.whole_exam, q.scan_only, q.reading_only, q.fee, q.kind, q.plain_words)


def test_scan_and_reading_make_the_whole_exam_in_every_list():
    for x in price_lists.read_register():
        for row in price_lists.whole_rows(x.file):
            if row["whole_exam"] and row["scan_only"] and row["reading_only"]:
                assert abs(float(row["whole_exam"]) - float(row["scan_only"]) - float(row["reading_only"])) < 0.015, (x.file.name, row["code"])


# ---------------------------------------------------------------- the county finds the area

PLACED = [("Florida", "Miami-Dade", "04"), ("florida", "monroe county", "04"), ("Florida", "Broward", "03"), ("Florida", "Saint Lucie County", "03"), ("Florida", "St. Lucie", "03"),
          ("Florida", "Alachua", "99"), ("Florida", "Marion", "99"), ("Texas", "Harris", "18"), ("Texas", "Bexar", "99"), ("Texas", "TRAVIS", "31"),
          ("New York", "New York", "01"), ("New York", "Kings", "02"), ("New York", "Queens", "04"), ("New York", "Dutchess", "03"), ("New York", "Albany", "99"), ("Oklahoma", "Tulsa", "00")]


@pytest.mark.parametrize("state, county, number", PLACED)
def test_a_county_finds_its_area_and_what_is_left_is_the_rest(state, county, number):
    assert price_lists.area_of(state, county, price_lists.read_register()).area == number


@pytest.mark.parametrize("state, county", [("Florida", "Dade"), ("Florida", "Miami"), ("New York", "Manhattan"), ("New York", "Brooklyn"), ("New York", "Staten Island"), ("Texas", "Houston"),
                                           ("Florida", "Palm"), ("Texas", "Fort Worth")])
def test_a_name_that_is_close_to_a_named_county_is_never_the_rest_of_the_state(state, county):
    with pytest.raises(price_lists.CountyUnsure):
        price_lists.area_of(state, county, price_lists.read_register())


def test_a_state_with_no_list_has_no_area():
    assert price_lists.area_of("Georgia", "Fulton", price_lists.read_register()) is None


# ---------------------------------------------------------------- homes.csv

def test_the_sample_company_has_its_homes_in_the_repo_and_they_are_in_the_rest_of_florida():
    known, there = places.told("003", None)
    assert there and sorted(known) == sorted(x.lower() for x in HOMES)
    placed = places.place(HOMES, "003", None, "Florida")
    assert placed.open == 0 and {price_lists.area_of(s, k, price_lists.read_register()).area for s, k in placed.homes.values()} == {"99"}


@pytest.mark.parametrize("homes, said, n", [
    ({x: REST[x] for x in HOMES[:5]}, "have no line in homes.csv", 3),
    ({**REST, "Home B": ("Florida", "")}, "has a line with no state or no county", 1),
    ({**REST, "Home B": ("Florida", "Dade"), "Home C": ("Florida", "Miami")}, "close to one of Medicare's price areas", 2),
], ids=["no line", "no county", "county not sure"])
def test_a_home_that_we_cant_place_is_a_question_that_names_how_many(homes, said, n):
    o, rec, files, _ = r3.run(GOOD(), client="017", client_settings={"state": "Florida"}, homes=homes)
    assert (o.answer, o.side, o.reasons, files) == (c.QUESTION, c.UNKNOWN, ["HOMES-NOT-PLACED"], {})
    q = r3.top(o, "HOMES-NOT-PLACED")
    assert f"{n} of 8 nursing homes" in q.text and said in q.text and "We do not guess it" in q.text
    assert q.local and "Home" in q.local                      # the names stay on the PC
    assert len(rec.alerts) == 1 and h.forbidden_in(r3.mail_text(rec), h.SEED_DEFAULT) == []


def test_a_clients_folder_with_no_homes_csv_is_the_same_question(tmp_path):
    for stem, raw in GOOD().items():
        (tmp_path / "in").mkdir(exist_ok=True)
        (tmp_path / "in" / f"{stem}.csv").write_bytes(raw)
    (tmp_path / "about").mkdir()
    (tmp_path / "about" / "settings.csv").write_text("what,value\nstate,Florida\n", encoding="utf-8")
    rec = h.Recorder()
    from review import run as review_run
    o = review_run.run(tmp_path / "in", "017", tmp_path / "report", tmp_path / "state", about=tmp_path / "about", now=h.NOW, alerter=rec)
    assert (o.answer, o.reasons) == (c.QUESTION, ["HOMES-NOT-PLACED"]) and not (tmp_path / "report").exists()
    q = r3.top(o, "HOMES-NOT-PLACED")
    assert "has no homes.csv" in q.text and "8 of 8 nursing homes" in q.text
    assert "homes.csv" in (o.folder / "message-for-the-client.txt").read_text(encoding="utf-8")


def test_the_question_cant_be_answered_away():
    homes = {x: REST[x] for x in HOMES[:5]}
    o, rec, files, _ = r3.run(GOOD(), client="017", client_settings={"state": "Florida"}, homes=homes, answers=[("HOMES-NOT-PLACED", "go-on")])
    assert (o.answer, o.reasons, files) == (c.QUESTION, ["HOMES-NOT-PLACED"], {})


# ---------------------------------------------------------------- each exam gets the price of its own home

TWO_AREAS = {**REST, "Home A": ("Florida", "Miami-Dade"), "Home B": ("Florida", "Broward")}
TWO_STATES = {**REST, "Home A": ("Texas", "Harris"), "Home B": ("Oklahoma", "Tulsa")}


@pytest.mark.parametrize("homes, where", [(TWO_AREAS, ["Florida, Fort Lauderdale", "Florida, Miami", "Florida, Rest of Florida"]),
                                          (TWO_STATES, ["Florida, Rest of Florida", "Oklahoma", "Texas, Houston"])], ids=["two areas", "two states"])
def test_homes_in_two_areas_each_exam_gets_the_price_of_its_own_home(homes, where):
    d = reprice(GOOD(), homes)
    o, rec, files, same = r3.run(d, client="017", client_settings={"state": "Florida"}, homes=homes)
    assert (o.answer, o.reasons, rec.alerts) == (c.DONE, [], []), [i.text for i in o.intake.issues]
    base = {k: (a, t) for k, a, t in h.base_findings(h.SEED_DEFAULT)}
    assert sorted(f.key for f in o.findings) == sorted(base) and len(o.findings) == 47
    month = reader_csv.month_from_rows({n: r3.rows(d[n]) for n in c.FILES})
    there = {"E18:setup:" + e.exam_number: e for e in month.exams}
    moved = same_place = 0
    for f in o.findings:
        if f.key not in there or f.amount is None:
            continue
        e = there[f.key]
        state, county = homes[e.home]
        x = price_lists.area_of(state, county, price_lists.read_register())
        assert f.amount == area(x.state, x.area, e.exam_date).setup, f.key        # the set-up fee of the exam's own home
        moved += e.home in ("Home A", "Home B")
        same_place += e.home not in ("Home A", "Home B")
        assert (f.amount == base[f.key][0]) == (e.home not in ("Home A", "Home B"))
    assert same_place, "the plan plants set-up fees that were not billed"
    assert not same                                                                # the totals moved with the prices
    rows = tab(files, "Prices used")
    assert sorted({r[0] for r in rows[4:] if r[0]}) == where
    assert "goes by the place where the exam was done" in rows[1][0]


def test_one_areas_prices_for_every_home_is_a_question():
    """The files carry the prices of the rest of Florida. Two homes are in Miami-Dade and Broward. That is said, and nothing is reviewed."""
    o, rec, files, _ = r3.run(GOOD(), client="017", client_settings={"state": "Florida"}, homes=TWO_AREAS)
    assert (o.answer, o.reasons, files) == (c.QUESTION, ["AMOUNTS-DONT-FIT-PRICES"], {})
    assert "Rest of Florida" in r3.top(o, "AMOUNTS-DONT-FIT-PRICES").text


# ---------------------------------------------------------------- each line gets the price of its own day

def test_may_2026_in_florida_each_line_gets_the_price_of_its_own_day():
    d = reprice(r3.shift(GOOD(), **r3.MAY_2026), REST)
    trips = [r for r in r3.rows(d["claims"]) if r["code"] == "R0070" and r["payer"] == "Medicare" and r["status"] == "paid"]
    early = {r["allowed_amount"] for r in trips if r["service_date"] < "2026-05-18"}
    late = {r["allowed_amount"] for r in trips if r["service_date"] >= "2026-05-18"}
    assert (early, late) == ({"154.64"}, {"266.22"}), "the made-up month has one-patient trips before and after the change"
    o, rec, files, _ = r3.run(d, now=r3.NOW_2026_JULY)
    assert (o.answer, o.reasons, rec.alerts) == (c.DONE, [], []), [i.text for i in o.intake.issues]
    assert len(o.findings) == 47
    rows = tab(files, "Prices used")
    fees = sorted((r[1], r[8]) for r in rows[4:] if r[2] == "R0070")
    assert [f for _, f in fees] == [154.64, 266.22] and fees[0][0] < "2026-05-18" <= fees[1][0][:10]
    # A trip fee that was not billed is priced by the day of its trip.
    month = reader_csv.month_from_rows({n: r3.rows(d[n]) for n in c.FILES})
    for f in o.findings:
        if f.key.startswith("E18:trip:") and f.amount is not None:
            t = month.trip(f.key.split(":")[2])
            one = 154.64 if t.trip_date < date(2026, 5, 18) else 266.22
            assert any(abs(f.amount - k * round(one / n + 1e-9, 2)) < 0.005 for n in range(1, 7) for k in range(1, 7)), (f.key, f.amount, t.trip_date)


def test_may_2026_with_the_later_fee_on_every_line_is_a_question():
    o, rec, files, _ = r3.run(r3.shift(GOOD(), **r3.MAY_2026), now=r3.NOW_2026_JULY)
    assert (o.answer, o.reasons, files) == (c.QUESTION, ["AMOUNTS-DONT-FIT-PRICES"], {})
    assert "trip fee does not fit" in r3.top(o, "AMOUNTS-DONT-FIT-PRICES").text


# ---------------------------------------------------------------- what we do not hold

def test_new_york_in_january_2027_has_no_trip_fee_and_that_is_our_side():
    homes = {x: ("New York", "Albany") for x in HOMES}
    o, rec, files, _ = r3.run(r3.shift(GOOD(), **r3.JANUARY_2027), client="017", client_settings={"state": "New York"}, homes=homes, now=r3.NOW_2027)
    assert (o.answer, o.side, o.reasons, files) == (c.OUR_SIDE, c.OURS, ["NO-PRICES"], {})
    assert "we have no trip fee for New York in January 2027" in rec.alerts[0]["wrong"] and "Nothing was reviewed" in rec.alerts[0]["wrong"]


def test_new_york_in_2026_has_its_trip_fee():
    assert area("New York", "99", date(2026, 10, 5)).trip == 302.00
    with pytest.raises(price_lists.NoPrices):
        area("New York", "99", date(2027, 1, 5))


def test_a_home_in_a_state_we_hold_no_list_for_is_our_side():
    homes = {**REST, "Home C": ("Georgia", "Fulton")}
    o, rec, files, _ = r3.run(GOOD(), client="017", client_settings={"state": "Florida"}, homes=homes)
    assert (o.answer, o.side, o.reasons, files) == (c.OUR_SIDE, c.OURS, ["NO-PRICES"], {})
    assert "we have no prices for Georgia in October 2026" in rec.alerts[0]["wrong"]


# ---------------------------------------------------------------- the sample month

def test_the_sample_month_keeps_its_47_findings_and_its_three_totals():
    o, rec, files, same = r3.run(GOOD())
    assert (o.answer, o.reasons, same, len(o.findings)) == (c.DONE, [], True, 47)
    assert (o.totals[COLLECT]["amount"], o.totals[GO_BACK]["amount"], o.totals[AT_RISK]["amount"]) == (1533.44, 2360.58, 1318.03)
    rows = tab(files, "Prices used")
    assert {r[0] for r in rows[4:] if r[0]} == {"Florida, Rest of Florida"}
