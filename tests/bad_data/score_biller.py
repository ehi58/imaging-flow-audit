"""Round 3, part 5: the biller's 15 cases (three_people/biller.md), each built as the text says and run once.

Made-up data only. This prints what the review did with each case. The verdicts are in docs/lab/bad-data.md.
Run: python tests/bad_data/score_biller.py
"""
from __future__ import annotations

import collections
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "src"), str(ROOT / "tests")]

from bad_data import cases as c, harness as h, round3 as r3  # noqa: E402

SEED = h.SEEDS[0]
L = r3.L


def load():
    d = dict(h.base(SEED))
    return d, {n: r3.rows(d[n]) for n in d if n != c.COVER}


def save(d, t, cols=None, cover=None):
    for n, rs in t.items():
        d[n] = r3.dump(rs, (cols or {}).get(n, L[n]))
    d[c.COVER] = h.recount(d)
    if cover:
        d = r3.cover(d, **cover)
    return d


def anchor(t, one_coverage=False, no_stay=False, payer=None):
    for i, r in enumerate(t["claims"]):
        if r["payer"] == "Medicare" and r["status"] == "paid" and r["modifiers"] == "TC" and r["exam_number"]:
            cov = [x for x in t["coverage"] if x["patient_number"] == r["patient_number"]]
            if one_coverage and len(cov) != 1:
                continue
            if no_stay and (cov[0]["skilled_stay_start"] or cov[0]["skilled_stay_end"]):
                continue
            if payer and cov[0]["payer"] != payer:
                continue
            return i, r
    raise LookupError


def b1(d, t):
    i, a = anchor(t)
    t["claims"][i + 1:i + 1] = [{**a, "allowed_amount": f"-{a['allowed_amount']}"}, {**a, "claim_number": "C-9001", "line": "1"}]
    return save(d, t), [a["exam_number"]]


def b2(d, t):
    i, a = anchor(t)
    t["claims"].insert(i, {**a, "claim_number": "C-9002", "line": "1", "status": "denied", "allowed_amount": "0.00"})
    return save(d, t), [a["exam_number"]]


def b3(d, t):
    n = collections.Counter(x["home"] for x in t["trips"])
    home = min(n, key=lambda k: (n[k], k))
    trips = {x["trip_number"] for x in t["trips"] if x["home"] == home}
    k = 0
    for r in t["claims"]:
        if r["trip_number"] in trips and r["supplier_number"] == "PXR-0001":
            r["supplier_number"], k = "PXR-0002", k + 1
    return save(d, t), [f"{k} lines of {home}"]


def b4(d, t):
    i, a = anchor(t, one_coverage=True)
    t["coverage"].append({"patient_number": a["patient_number"], "payer": "Medicaid", "start": "2026-01-01", "end": "2026-12-31", "skilled_stay_start": "", "skilled_stay_end": ""})
    t["claims"].insert(i + 1, {**a, "claim_number": "C-9004", "line": "1", "payer": "Medicaid", "allowed_amount": f"{float(a['allowed_amount']) * 0.2:.2f}"})
    return save(d, t), [a["exam_number"]]


def b5(d, t):
    for r in t["claims"]:
        r["patient_owes"] = f"{float(r['allowed_amount']) * 0.2:.2f}" if r["status"] == "paid" and r["allowed_amount"] else "0.00"
    cover = d[c.COVER]
    d = save(d, t, cols={"claims": L["claims"] + ["patient_owes"]})
    d[c.COVER] = cover
    return d, []


def b6(d, t):
    invoiced = {x["exam_number"] for x in t["home_invoices"]}
    by_trip = collections.defaultdict(list)
    for e in t["exams"]:
        by_trip[e["trip_number"]].append(e)
    for trip in sorted(by_trip):
        es = by_trip[trip]
        if len(es) == 1 and es[0]["status"] == "finished" and es[0]["exam_number"] not in invoiced and any(
                x["patient_number"] == es[0]["patient_number"] and x["status"] == "finished" and x["exam_date"] < es[0]["exam_date"] for x in t["exams"]):
            e = es[0]
            new = min(x["home"] for x in t["trips"] if x["home"] != e["home"])
            e["home"] = new
            next(x for x in t["trips"] if x["trip_number"] == trip)["home"] = new
            return save(d, t), [e["exam_number"], trip]
    raise LookupError


def b7(d, t):
    n = collections.Counter(e["trip_number"] for e in t["exams"])
    two = next((x["modifiers"] for x in t["claims"] if len(x["modifiers"]) > 2), "")
    join = two[2] if two else " "
    for e in t["exams"]:
        line = next((x for x in t["claims"] if x["exam_number"] == e["exam_number"] and x["code"] == "71045" and x["payer"] == "Medicare" and x["status"] == "paid"), None)
        if e["exam_done"] == "71045" and e["status"] == "finished" and n[e["trip_number"]] == 1 and line:
            t["trips"].append({**next(x for x in t["trips"] if x["trip_number"] == e["trip_number"]), "trip_number": "T-9007"})
            t["orders"].append({**next(x for x in t["orders"] if x["order_number"] == e["order_number"]), "order_number": "O-9007", "exam_number": "X-9007", "order_date": e["exam_date"],
                                "reason": "Check the tube after it was moved. Too weak to leave the home."})
            t["exams"].append({**e, "exam_number": "X-9007", "order_number": "O-9007", "trip_number": "T-9007"})
            t["reports"].append({**next(x for x in t["reports"] if x["exam_number"] == e["exam_number"]), "exam_number": "X-9007"})
            for x in [x for x in t["claims"] if x["claim_number"] == line["claim_number"]]:
                t["claims"].append({**x, "claim_number": "C-9007", "trip_number": "T-9007", "exam_number": "X-9007" if x["exam_number"] == e["exam_number"] else x["exam_number"],
                                    "modifiers": f"TC{join}76" if x["code"] == "71045" else x["modifiers"]})
            return save(d, t), [e["exam_number"], "X-9007", "T-9007", f"joined with {join!r}"]
    raise LookupError


def b8(d, t):
    side = next((x["side"] for x in t["exams"] if x["exam_done"] == "71046"), "")
    t["trips"].append(dict(zip(L["trips"], ["T-9008", "2026-10-15", "Home A", "x-ray"])))
    t["orders"].append(dict(zip(L["orders"], ["O-9008", "X-9008", "2026-10-14", "71046", side, "yes", "Cough and fever. Too weak to leave the home.", "new"])))
    t["exams"].append(dict(zip(L["exams"], ["X-9008", "O-9008", "T-9008", "Patient 003", "Home A", "2026-10-15", "71046", side, "0", "cancelled"])))
    return save(d, t), ["X-9008", "T-9008"]


def b9(d, t):
    q = next(x for x in t["claims"] if x["code"] == "Q0092" and x["payer"] == "Medicare" and x["status"] == "paid")
    r = next(x for x in t["claims"] if x["code"] == "R0070" and x["payer"] == "Medicare" and x["status"] == "paid")
    base = {"claim_number": "C-9009", "trip_number": "T-890", "patient_number": "Patient 003", "service_date": "2026-09-28", "supplier_number": "PXR-0001", "units": "1", "payer": "Medicare", "status": "paid"}
    t["claims"] += [{**base, "line": "1", "exam_number": "X-8990", "code": "71045", "modifiers": "TC", "allowed_amount": "16.47"},
                    {**base, "line": "2", "exam_number": "X-8990" if q["exam_number"] else "", "code": "Q0092", "modifiers": q["modifiers"], "allowed_amount": q["allowed_amount"]},
                    {**base, "line": "3", "exam_number": "", "code": r["code"], "modifiers": r["modifiers"], "allowed_amount": r["allowed_amount"]}]
    return save(d, t), ["X-8990", "T-890", "C-9009"]


def b10(d, t):
    t["claims"] = [x for x in t["claims"] if x["service_date"] <= "2026-10-20"]
    return save(d, t, cover={"bills_through": "2026-10-20"}), [f"{sum(1 for e in t['exams'] if e['status'] == 'finished' and e['exam_date'] > '2026-10-20')} finished exams after 20 October"]


def b11(d, t):
    i, a = anchor(t, one_coverage=True, no_stay=True)
    next(x for x in t["coverage"] if x["patient_number"] == a["patient_number"])["skilled_stay_start"] = "2026-09-20"
    mine = [x["exam_number"] for x in t["claims"] if x["patient_number"] == a["patient_number"] and x["payer"] == "Medicare" and x["modifiers"] == "TC" and x["exam_number"]]
    return save(d, t), mine


def b12(d, t):
    invoiced = {x["exam_number"] for x in t["home_invoices"]}
    by_trip = collections.defaultdict(list)
    for e in t["exams"]:
        if e["status"] == "finished":
            by_trip[e["trip_number"]].append(e)
    paid = lambda e, medicare: any(x["exam_number"] == e["exam_number"] and x["status"] == "paid" and (x["payer"] == "Medicare") == medicare for x in t["claims"])  # noqa: E731
    for rule in ("home", "other payer"):
        for trip in sorted(by_trip):
            es = by_trip[trip]
            if len(es) != 2 or es[0]["patient_number"] == es[1]["patient_number"]:
                continue
            for a, b in (es, es[::-1]):
                if paid(a, True) and ((b["exam_number"] in invoiced) if rule == "home" else (paid(b, False) and not paid(b, True))):
                    fee = next((x for x in t["claims"] if x["trip_number"] == trip and x["patient_number"] == a["patient_number"] and x["code"] in ("R0070", "R0075")), None)
                    if fee is None:
                        continue
                    was = fee["code"]
                    fee["code"], fee["modifiers"] = "R0070", ""
                    return save(d, t), [trip, a["exam_number"], f"rule: {rule}", f"was {was}"]
    raise LookupError


def b13(d, t):
    assert t["exams"][0]["exam_number"] == "X-0001" and t["exams"][0]["images_taken"] == "3"
    t["exams"][0]["images_taken"] = "4"
    return save(d, t), ["X-0001"]


def b14(d, t):
    i, a = anchor(t, one_coverage=True, payer="Medicare")
    next(x for x in t["coverage"] if x["patient_number"] == a["patient_number"])["end"] = "2026-10-31"
    t["coverage"].append({"patient_number": a["patient_number"], "payer": "Medicare Advantage", "start": "2026-11-01", "end": "2026-12-31", "skilled_stay_start": "", "skilled_stay_end": ""})
    return save(d, t), [a["exam_number"]]


def b15(d, t):
    for r in t["claims"]:
        r["patient_number"] = r["patient_number"].replace("Patient ", "ACCT-")
    return save(d, t), []


CASES = [b1, b2, b3, b4, b5, b6, b7, b8, b9, b10, b11, b12, b13, b14, b15]


def main() -> None:
    good = set(k for k, _, _ in h.base_findings(SEED))
    for fn in CASES:
        name = fn.__name__.upper()
        try:
            d, about = fn(*load())
            o, rec, files, same = r3.run(d)
        except Exception as e:  # noqa: BLE001
            print(f"{name} | CRASH or could not be built: {type(e).__name__}: {str(e)[:150]}")
            continue
        got = set(f.key for f in o.findings) if o.report else set()
        text = r3.mail_text(rec)
        print(f"{name} | {o.answer} | side: {o.side} | reasons: {o.reasons} | report: {bool(files)} | findings: {len(got) if o.report else '-'}"
              f" | new: {sorted(got - good) if o.report else '-'} | gone: {sorted(good - got) if o.report else '-'} | mails: {len(rec.alerts)}"
              f" | forbidden in mail: {h.forbidden_in(text, SEED)} | about: {about}")
        for i in o.intake.issues[:3]:
            print(f"      {i.reason}: {i.text[:230]}")


if __name__ == "__main__":
    main()
