"""Round 4, part 3: the biller's four asks. Each case of cases.md, built as its text says. Made-up data only.

Every builder takes a seed and gives (the files, what the case is about).
Run them all once and print what the review did: python tests/bad_data/round4/build.py
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(ROOT), str(ROOT / "src"), str(ROOT / "tests")]

from bad_data import cases as c, harness as h, round3 as r3  # noqa: E402

L = r3.L


def load(seed):
    d = dict(h.base(seed))
    return d, {n: r3.rows(d[n]) for n in d if n != c.COVER}


def save(d, t):
    for n, rs in t.items():
        d[n] = r3.dump(rs, L[n])
    d[c.COVER] = h.recount(d)
    return d


def anchor(t, one_coverage=False, no_stay=False):
    """The first row of claims.csv with payer Medicare, status paid, modifiers TC and an exam number."""
    for i, r in enumerate(t["claims"]):
        if r["payer"] == "Medicare" and r["status"] == "paid" and r["modifiers"] == "TC" and r["exam_number"]:
            cov = [x for x in t["coverage"] if x["patient_number"] == r["patient_number"]]
            if one_coverage and (len(cov) != 1 or cov[0]["payer"] != "Medicare"):
                continue
            if no_stay and (cov[0]["skilled_stay_start"] or cov[0]["skilled_stay_end"]):
                continue
            return i, r
    raise LookupError


def minus(r):
    return {**r, "allowed_amount": f"-{r['allowed_amount']}"}


# ---------------------------------------------------------------- (a) a paid line and its take-back

def a1(seed):
    d, t = load(seed)
    i, a = anchor(t)
    t["claims"][i + 1:i + 1] = [minus(a), {**a, "claim_number": "C-9001", "line": "1"}]
    return save(d, t), a


def a2(seed):
    d, t = load(seed)
    i, a = anchor(t)
    t["claims"].insert(i + 1, minus(a))
    return save(d, t), a


def a3(seed):
    d, t = load(seed)
    i, a = anchor(t)
    t["claims"].insert(i + 1, {**minus(a), "claim_number": "C-9003", "line": "1"})
    return save(d, t), a


def a4(seed):
    d, t = load(seed)
    i, a = anchor(t)
    t["claims"].insert(i + 1, {**a, "claim_number": "C-9004", "line": "1", "allowed_amount": "-1.23"})
    return save(d, t), a


def a5(seed):
    d, t = load(seed)
    i, a = anchor(t)
    t["claims"][i + 1:i + 1] = [{**minus(a), "claim_number": "C-9005", "line": "1"}, {**minus(a), "claim_number": "C-9006", "line": "1"}]
    return save(d, t), a


def a6(seed):
    d, t = load(seed)
    i, a = anchor(t)
    other = "71046" if a["code"] != "71046" else "71045"
    t["claims"].insert(i + 1, {**minus(a), "claim_number": "C-9007", "line": "1", "code": other})
    return save(d, t), a


# ---------------------------------------------------------------- (b) late bills of the month before

def late_lines(t, n, first=8990):
    q = next(x for x in t["claims"] if x["code"] == "Q0092" and x["payer"] == "Medicare" and x["status"] == "paid")
    r = next(x for x in t["claims"] if x["code"] == "R0070" and x["payer"] == "Medicare" and x["status"] == "paid")
    out = []
    for k in range(n):
        base = {"claim_number": f"C-9{100 + k}", "trip_number": f"T-8{900 + k}", "patient_number": "Patient 003", "service_date": "2026-09-28", "supplier_number": "PXR-0001", "units": "1",
                "payer": "Medicare", "status": "paid"}
        x = f"X-{first + k}"
        out += [{**base, "line": "1", "exam_number": x, "code": "71045", "modifiers": "TC", "allowed_amount": "16.47"},
                {**base, "line": "2", "exam_number": x if q["exam_number"] else "", "code": "Q0092", "modifiers": q["modifiers"], "allowed_amount": q["allowed_amount"]},
                {**base, "line": "3", "exam_number": "", "code": r["code"], "modifiers": r["modifiers"], "allowed_amount": r["allowed_amount"]}]
    return out


def l1(seed):
    d, t = load(seed)
    t["claims"] += late_lines(t, 1)
    return save(d, t), None


def l2(seed):
    d, t = load(seed)
    i, a = anchor(t)
    a["service_date"] = "2026-09-28"
    return save(d, t), a


def l3(seed):
    d, t = load(seed)
    t["claims"] += late_lines(t, 15)        # 45 lines
    return save(d, t), None


def l4(seed):
    d, t = load(seed)
    x = late_lines(t, 1)[0]
    t["claims"].append({**x, "service_date": "2026-11-03"})
    return save(d, t), None


def l5(seed):
    d, t = load(seed)
    x = late_lines(t, 1)[2]
    t["claims"].append({**x, "line": "1", "trip_number": t["trips"][0]["trip_number"]})
    return save(d, t), None


# ---------------------------------------------------------------- (c) Medicare and Medicaid for one patient on one day

def second_payer(seed, payer="Medicaid", start=None, bill=True):
    d, t = load(seed)
    i, a = anchor(t, one_coverage=True)
    cov = next(x for x in t["coverage"] if x["patient_number"] == a["patient_number"])
    t["coverage"].append({"patient_number": a["patient_number"], "payer": payer, "start": start or cov["start"], "end": cov["end"], "skilled_stay_start": "", "skilled_stay_end": ""})
    if bill:
        t["claims"].insert(i + 1, {**a, "claim_number": "C-9004", "line": "1", "payer": payer, "allowed_amount": f"{float(a['allowed_amount']) * 0.2:.2f}"})
    return d, t, a


def p1(seed):
    d, t, a = second_payer(seed)
    return save(d, t), a


def p2(seed):
    d, t, a = second_payer(seed, start="2026-03-01")
    return save(d, t), a


def p3(seed):
    d, t, a = second_payer(seed, payer="Commercial", bill=False)
    return save(d, t), a


def p4(seed):
    d, t, a = second_payer(seed, start="2026-03-01", bill=False)
    for x in t["coverage"]:
        if x["patient_number"] == a["patient_number"] and x["payer"] == "Medicare":
            x["payer"] = "Medicare Advantage"
    for x in t["claims"]:
        if x["patient_number"] == a["patient_number"] and x["payer"] == "Medicare":
            x["payer"] = "Medicare Advantage"
    return save(d, t), a


def p5(seed):
    d, t = load(seed)
    i, a = anchor(t, one_coverage=True)
    cov = next(x for x in t["coverage"] if x["patient_number"] == a["patient_number"])
    cov["end"] = "2026-10-31"
    t["coverage"].append({"patient_number": a["patient_number"], "payer": "Medicaid", "start": "2026-11-01", "end": "2026-12-31", "skilled_stay_start": "", "skilled_stay_end": ""})
    return save(d, t), a


# ---------------------------------------------------------------- (d) a skilled stay with no last day

def stay(seed, start="", end=""):
    d, t = load(seed)
    i, a = anchor(t, one_coverage=True, no_stay=True)
    cov = next(x for x in t["coverage"] if x["patient_number"] == a["patient_number"])
    cov["skilled_stay_start"], cov["skilled_stay_end"] = start, end
    mine = sorted({x["exam_number"] for x in t["claims"] if x["patient_number"] == a["patient_number"] and x["payer"] == "Medicare" and x["modifiers"] == "TC" and x["exam_number"]})
    return save(d, t), mine


def s1(seed):
    return stay(seed, "2026-09-20")


def s2(seed):
    return stay(seed, "2026-11-05")


def s3(seed):
    return stay(seed, "", "2026-10-15")


def s4(seed):
    return stay(seed)


def s5(seed):
    d, t = load(seed)
    for x in t["coverage"]:
        x["skilled_stay_end"] = ""
    return save(d, t), sum(1 for x in t["coverage"] if x["skilled_stay_start"])


CASES = [a1, a2, a3, a4, a5, a6, l1, l2, l3, l4, l5, p1, p2, p3, p4, p5, s1, s2, s3, s4, s5]


def main() -> None:
    for seed in h.SEEDS:
        good = set(k for k, _, _ in h.base_findings(seed))
        for fn in CASES:
            d, about = fn(seed)
            o, rec, files, same = r3.run(d, seed=seed)
            got = set(f.key for f in o.findings) if o.report else set()
            print(f"{seed} {fn.__name__.upper()} | {o.answer} | {o.reasons} | report: {bool(files)} | same report: {same} | new: {sorted(got - good) if o.report else '-'} | gone: {sorted(good - got) if o.report else '-'}"
                  f" | mails: {len(rec.alerts)} | forbidden in mail: {h.forbidden_in(r3.mail_text(rec), seed)}")
            for i in o.intake.issues[:3]:
                print(f"      {i.reason}: {i.text[:210]}")


if __name__ == "__main__":
    main()
