"""Round 4, part 2: a charge below Medicare's price. Made-up data only.

Medicare pays the lower of the company's charge and its own price (Medicare Claims Processing Manual, chapter 13,
section 10.1). A company that never raised its trip charge loses the difference on every trip.

The plan, written before the code:

| Case | The answer it must get |
|---|---|
| claims.csv has no column charged_amount | A good file. "What we couldn't check" says so. The sample keeps its 47 findings and its three totals |
| The column is there, and every charge is at or above the price | A good file. The tab "Your price list" says that no charge was below the price |
| The trip charge was never raised: $200.00 on every one-patient trip | One row for code R0070, not one for each line: the lines, the lowest and the highest charge, Medicare's price, the difference for the month |
| A chest x-ray scan charged below its price on three lines | One row for that code |
| Homes in two price areas | One row for each code and area |
| The amount | In none of the three totals. The findings and the three totals are the same with and without the column |
| The report | Its own place, "Your price list", with the sentence that a past bill is not said to be changeable |
| Look-alikes: a denied line, a line with two units, a charge equal to the price, another payer, a shared trip whose charge fits its share | Silent |
| A charge that is no amount | Files not usable: it names the column and the row |

The month is a second made-up month: the clean month of another seed (12), with a charge on every line.
"""
from __future__ import annotations

import io
import sys
import tempfile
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
from review import charges, price_lists, reader_csv, sample_plan  # noqa: E402
from review import run as review_run  # noqa: E402
from review.findings import AT_RISK, COLLECT, GO_BACK  # noqa: E402
from review.pdf import read_text  # noqa: E402
from review.prices import Prices  # noqa: E402

SEED = 12
P = Prices()
CLAIM_COLUMNS = reader_csv.LAYOUT["claims"] + ["charged_amount"]


def second_month(charge=None, column: bool = True) -> dict[str, bytes]:
    """The clean month of seed 12. `charge(row, price)` gives the charge of a line; without it, the company charges twice Medicare's price."""
    rows, _ = sample_plan.clean_month(SEED)
    month = reader_csv.month_from_rows({n: [{k: str(v) if v is not None else "" for k, v in r.items()} for r in rows.get(n, [])] for n in reader_csv.LAYOUT})
    d = {}
    for name, cols in reader_csv.LAYOUT.items():
        out = [{k: r.get(k, "") for k in cols} for r in rows.get(name, [])]
        if name == "claims" and column:
            for r, line in zip(out, month.claims):
                price = P.line_price(line)
                base = f"{2 * price:.2f}" if price is not None else "500.00"
                r["charged_amount"] = base if charge is None else charge(r, line, price, base)
            cols = CLAIM_COLUMNS
        d[name] = r3.dump(out, cols)
    d[c.COVER] = c.make_cover(d)
    return d


def run(d: dict, **kw):
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        (tmp / "in").mkdir()
        for stem, raw in d.items():
            (tmp / "in" / f"{stem}.csv").write_bytes(raw)
        about = None
        if "homes" in kw:
            about = tmp / "about"
            about.mkdir()
            (about / "homes.csv").write_text(r3.homes_csv(kw.pop("homes")), encoding="utf-8")
        rec = h.Recorder()
        o = review_run.run(tmp / "in", "003", tmp / "report", tmp / "state", about=about, now=h.NOW, alerter=rec)
        files = {p.name: p.read_bytes() for p in (tmp / "report").iterdir()} if (tmp / "report").is_dir() else {}
        return o, rec, files


def sheet(files: dict, name: str):
    wb = load_workbook(io.BytesIO(files["billing-review.xlsx"]))
    return [list(r) for r in wb[name].iter_rows(values_only=True)] if name in wb.sheetnames else None


def never_raised(r, line, price, base):
    """The trip charge was set years ago and never raised."""
    return "200.00" if r["code"] == "R0070" else base


# ---------------------------------------------------------------- without the column

def test_without_the_column_the_file_is_good_and_the_report_says_what_we_couldnt_check():
    o, rec, files = run(second_month(column=False))
    assert (o.answer, o.reasons, o.charges, rec.alerts) == (c.DONE, [], [], [])
    assert sheet(files, charges.TITLE) is None
    could_not = [r[1] for r in sheet(files, "What we checked") if r[1]]
    assert charges.NO_COLUMN[0] in could_not
    assert charges.TITLE not in " ".join(ln for p in read_text(files[review_run.SUMMARY_NAME]) for ln in p)


def test_the_sample_month_keeps_its_47_findings_and_its_three_totals_and_gets_the_line():
    o, rec, files, same = r3.run(dict(h.base(h.SEED_DEFAULT)))
    assert (o.answer, o.reasons, same, len(o.findings)) == (c.DONE, [], True, 47)
    assert (o.totals[COLLECT]["amount"], o.totals[GO_BACK]["amount"], o.totals[AT_RISK]["amount"]) == (1533.44, 2360.58, 1318.03)
    wb = load_workbook(io.BytesIO(files["billing-review.xlsx"]))
    assert charges.TITLE not in wb.sheetnames
    assert charges.NO_COLUMN[0] in [r[1] for r in wb["What we checked"].iter_rows(values_only=True)]


# ---------------------------------------------------------------- with the column

def test_every_charge_at_or_above_the_price_is_a_good_file_with_an_empty_list():
    o, rec, files = run(second_month())
    assert (o.answer, o.reasons, o.charges, rec.alerts) == (c.DONE, [], [], [])
    rows = sheet(files, charges.TITLE)
    assert rows is not None and charges.NONE_BELOW in rows[1][0] and len([r for r in rows[4:] if r[0]]) == 0
    assert charges.NO_COLUMN[0] not in [r[1] for r in sheet(files, "What we checked") if r[1]]


def test_a_trip_charge_that_was_never_raised_is_one_row_for_the_code_and_in_no_total():
    plain, _, _ = run(second_month())
    d = second_month(never_raised)
    o, rec, files = run(d)
    assert (o.answer, o.reasons, rec.alerts) == (c.DONE, [], [])
    paid = [r for r in r3.rows(d["claims"]) if r["code"] == "R0070" and r["payer"] == "Medicare" and r["status"] == "paid"]
    assert len(paid) >= 5, "the made-up month has one-patient trips paid by Medicare"
    (x,) = o.charges
    assert (x.code, x.where, x.lines, x.lowest, x.highest, x.price_low, x.price_high) == ("R0070", "", len(paid), 200.00, 200.00, 266.22, 266.22)
    assert x.difference == round(len(paid) * 66.22, 2)
    # In none of the three totals: the findings and the totals are the ones of the month without the low charge.
    assert [(f.key, f.amount, f.total) for f in o.findings] == [(f.key, f.amount, f.total) for f in plain.findings] and o.totals == plain.totals
    rows = sheet(files, charges.TITLE)
    assert charges.MEANS in rows[1][0] and "none of the three totals" in rows[1][0] and "chapter 13, section 10.1" in rows[1][0]
    (row,) = [r for r in rows[4:] if r[0]]
    assert row[:8] == ["R0070", "Trip for one patient", None, len(paid), 200, 200, 266.22, x.difference]
    text = " ".join(ln for p in read_text(files[review_run.SUMMARY_NAME]) for ln in p)
    assert charges.TITLE in text and "It doesn't say that a past bill can be changed." in " ".join(text.split())
    assert len(read_text(files[review_run.SUMMARY_NAME])) == 2          # still two pages


def test_a_scan_charged_below_its_price_on_three_lines_is_one_row():
    seen = []

    def low(r, line, price, base):
        if r["code"] == "71045" and r["payer"] == "Medicare" and r["status"] == "paid" and len(seen) < 3:
            seen.append(r["claim_number"])
            return ["12.00", "15.50", "16.46"][len(seen) - 1]
        return base

    o, rec, files = run(second_month(low))
    (x,) = o.charges
    assert (x.code, x.lines, x.lowest, x.highest, x.price_low) == ("71045", 3, 12.00, 16.46, 16.47)
    assert x.difference == round(3 * 16.47 - 12.00 - 15.50 - 16.46, 2) and len(x.refs) == 3


def test_homes_in_two_price_areas_give_one_row_for_each_code_and_area():
    homes = {**r3.sample_homes(), **{f"Home {x}": ("Florida", "Miami-Dade") for x in "ABCD"}}
    # The company charges $250.00 for a one-patient trip everywhere: below the fee in both areas (the fee is the same in Florida),
    # and $24.00 for a 2-view chest scan: below Miami's price ($24.49) and above the rest of Florida's ($22.22).
    rows, _ = sample_plan.clean_month(SEED)
    month = reader_csv.month_from_rows({n: [{k: str(v) if v is not None else "" for k, v in r.items()} for r in rows.get(n, [])] for n in reader_csv.LAYOUT})
    book = price_lists.book(homes, month)
    d = {}
    for name, cols in reader_csv.LAYOUT.items():
        out = [{k: r.get(k, "") for k in cols} for r in rows.get(name, [])]
        if name == "claims":
            for r, line in zip(out, month.claims):
                price = book.line_price(line)
                if line.payer == "Medicare" and line.status == "paid" and price is not None:
                    r["allowed_amount"] = f"{price:.2f}"
                r["charged_amount"] = "250.00" if r["code"] == "R0070" else "24.00" if (r["code"], r["modifiers"]) == ("71046", "TC") else f"{2 * (price or 250):.2f}"
            cols = CLAIM_COLUMNS
        d[name] = r3.dump(out, cols)
    d[c.COVER] = c.make_cover(d)
    o, rec, files = run(d, homes=homes)
    assert (o.answer, o.reasons) == (c.DONE, []), [i.text for i in o.intake.issues]
    got = sorted((x.code, x.where) for x in o.charges)
    assert ("71046", "Florida, Miami") in got and ("71046", "Florida, Rest of Florida") not in got
    assert ("R0070", "Florida, Rest of Florida") in got and ("R0070", "Florida, Miami") in got
    assert len(got) == len(set(got)), "one row for each code and area"
    miami = next(x for x in o.charges if x.code == "71046")
    assert (miami.lowest, miami.price_low) == (24.00, 24.49)


# ---------------------------------------------------------------- look-alikes that must stay silent

def lookalike(kind: str):
    """One line of the kind gets a charge that a careless check would call too low."""
    hit = []

    def charge(r, line, price, base):
        if hit:
            return base
        if kind == "denied" and r["status"] == "denied" and r["payer"] == "Medicare":
            hit.append(r)
            return "1.00"
        if kind == "two units" and r["code"] == "Q0092" and str(r["units"]) == "2" and r["payer"] == "Medicare" and r["status"] == "paid":
            hit.append(r)
            return f"{2 * P.setup:.2f}"          # equal to the price of two units; one unit would be less
        if kind == "equal" and r["code"] == "R0070" and r["payer"] == "Medicare" and r["status"] == "paid":
            hit.append(r)
            return "266.22"
        if kind == "another payer" and r["payer"] == "Commercial" and r["status"] == "paid" and r["code"] == "R0070":
            hit.append(r)
            return "1.00"
        if kind == "shared trip" and r["code"] == "R0075" and r["payer"] == "Medicare" and r["status"] == "paid":
            hit.append(r)
            return f"{price:.2f}"                # its share of the trip: far below the whole trip fee
        return base

    return charge, hit


@pytest.mark.parametrize("kind", ["denied", "two units", "equal", "another payer", "shared trip"])
def test_a_lookalike_stays_silent(kind):
    charge, hit = lookalike(kind)
    d = second_month(charge)
    if kind == "denied" and not hit:
        # The clean month of this seed has no denied Medicare line: deny one, with nothing allowed.
        target = []

        def deny(i, r):
            if not target and r["payer"] == "Medicare" and r["code"] == "R0070":
                target.append(i)
                return {**r, "status": "denied", "allowed_amount": "0.00", "charged_amount": "1.00"}
            return r
        d["claims"] = r3.dump([deny(i, r) for i, r in enumerate(r3.rows(d["claims"]))], CLAIM_COLUMNS)
        d[c.COVER] = c.make_cover(d)
        hit.append(1)
    assert hit, f"the made-up month has a line of the kind: {kind}"
    month = reader_csv.month_from_rows({n: r3.rows(d[n]) for n in c.FILES})
    assert month.has_charges and charges.below_price(month, P)[0] == []


def test_the_check_reads_only_paid_medicare_lines_with_a_price():
    d = second_month(never_raised)
    month = reader_csv.month_from_rows({n: r3.rows(d[n]) for n in c.FILES})
    rows, read = charges.below_price(month, P)
    assert read == sum(1 for x in month.claims if x.payer == "Medicare" and x.status == "paid" and P.line_price(x) is not None)
    assert [x.code for x in rows] == ["R0070"]


# ---------------------------------------------------------------- the file check knows the column

def test_a_charge_that_is_no_amount_makes_the_file_not_usable_and_names_the_column():
    n = []

    def bad(r, line, price, base):
        n.append(1)
        return "see contract" if len(n) == 4 else base

    o, rec, files = run(second_month(bad))
    assert (o.answer, o.reasons, files) == (c.NOT_USABLE, ["AMOUNT-UNREADABLE"], {})
    q = r3.top(o, "AMOUNT-UNREADABLE")
    assert (q.file, q.column, q.rows) == ("claims.csv", "charged_amount", [5])
    assert "see contract" not in r3.mail_text(rec)


def test_charges_with_dollar_signs_and_empty_charges_are_read():
    def odd(r, line, price, base):
        return "$200.00" if r["code"] == "R0070" else "" if r["code"] == "Q0092" else base

    o, rec, files = run(second_month(odd))
    assert o.answer in (c.DONE, c.NOTES) and [x.code for x in o.charges] == ["R0070"] and o.charges[0].lowest == 200.00


def test_the_column_is_not_reported_as_an_extra_column():
    o, rec, files = run(second_month())
    assert not [i for i in o.intake.issues if i.reason == "NOTE-EXTRA-COLUMN"]


# ---------------------------------------------------------------- found on the way: a month with no finding

def test_a_month_with_no_finding_gets_its_report_and_the_summary_says_so():
    """Before round 4 the two-page summary needed three findings of three kinds. A clean month ended as "our side failed"."""
    o, rec, files = run(second_month(column=False))
    assert (o.answer, o.findings, rec.alerts) == (c.DONE, [], [])
    pages = read_text(files[review_run.SUMMARY_NAME])
    text = " ".join(" ".join(ln for p in pages for ln in p).split())
    assert len(pages) == 2 and "0 things need a look" in text and "found nothing to look at in this month" in text
