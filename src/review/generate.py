"""Make up one clean month of exports for the sample. Seeded: the same seed
gives the same files.

Every record is made up. Patients are numbers. Homes are letters. The clean
month follows every rule, so every check must stay silent on it. It also
holds twelve look-alikes: records that look like a mistake and are not one.
"""
from __future__ import annotations

import random
from datetime import date, timedelta

from .model import MEDICARE
from .prices import Prices, cents
from .settings import Settings

SEED_DEFAULT = 20261222
HOMES = [f"Home {c}" for c in "ABCDEFGH"]
PAYERS = [(MEDICARE, 0.56), ("Medicare Advantage", 0.19), ("Medicaid", 0.11), ("Commercial", 0.14)]
# Made-up contract prices for plans with no public price: a share of Medicare's price.
MADE_UP_FACTOR = {"Medicare Advantage": 1.00, "Medicaid": 0.72, "Commercial": 1.25}
READING_GROUP = "Sample Radiology Group"

XRAY_WEIGHTS = [("71045", 26), ("71046", 22), ("74018", 7), ("73562", 5), ("73560", 6), ("73030", 6), ("73110", 4), ("73130", 4), ("73610", 5), ("73630", 5), ("73502", 12), ("72100", 5), ("72070", 3)]
US_WEIGHTS = [("93970", 9), ("93971", 9), ("93925", 4), ("93926", 5), ("93306", 8), ("76700", 5), ("76770", 5)]
WHY_PORTABLE = ["Bedbound.", "Cannot travel safely.", "Needs two people to move.", "On oxygen and hard to move.", "Too weak to leave the home."]
SYMPTOM = {
    "71045": ["Cough and fever.", "Short of breath.", "Check the feeding tube."],
    "71046": ["Cough for a week.", "Fever and low oxygen.", "Short of breath."],
    "74018": ["Belly pain and swelling.", "No bowel movement for four days."],
    "73562": ["Fall. Knee pain and swelling.", "Knee pain after a fall."],
    "73560": ["Knee pain.", "Swollen knee."],
    "73030": ["Fall. Shoulder pain.", "Cannot lift the arm after a fall."],
    "73110": ["Fall on the hand. Wrist pain.", "Wrist swelling."],
    "73130": ["Hand caught in the bed rail. Swelling.", "Hand pain after a fall."],
    "73610": ["Twisted ankle. Swelling.", "Ankle pain after a fall."],
    "73630": ["Foot pain and bruising.", "Dropped object on the foot."],
    "73502": ["Fall last night. Hip pain.", "Hip pain. Cannot bear weight."],
    "72100": ["Low back pain after a fall.", "Low back pain."],
    "72070": ["Mid back pain after a fall.", "Mid back pain."],
    "93970": ["Both legs swollen.", "Swelling and pain in both legs."],
    "93971": ["One leg swollen and warm.", "Calf pain and swelling in one leg."],
    "93925": ["Cold feet and weak pulses in both legs.", "Leg pain at rest. Both legs."],
    "93926": ["Foot wound that won't heal.", "Weak pulse in one foot."],
    "93306": ["New heart murmur.", "Short of breath. Swollen legs."],
    "76700": ["Belly pain. Abnormal liver tests.", "Belly pain and nausea."],
    "76770": ["Kidney function is worse.", "Blood in the urine."],
    "93005": ["Chest pain.", "Irregular pulse.", "Dizzy spells."],
}


def _weighted(rng: random.Random, pairs):
    return rng.choices([p[0] for p in pairs], weights=[p[1] for p in pairs], k=1)[0]


class _Builder:
    def __init__(self, seed: int, prices: Prices, settings: Settings):
        self.rng = random.Random(seed)
        self.prices = prices
        self.s = settings
        self.patients: list[dict] = []
        self.visits: list[dict] = []  # one per trip: date, home, equipment, exams
        self.busy: set[tuple[str, date]] = set()
        self.lookalikes: list[dict] = []

    # ---- patients -------------------------------------------------------
    def make_patients(self) -> None:
        rng = self.rng
        n = 0
        for home in HOMES:
            for _ in range(13):
                n += 1
                self.patients.append({"patient": f"Patient {n:03d}", "home": home, "payer": _weighted(rng, PAYERS), "stay": None})
        # Some traditional Medicare patients are on a covered skilled stay for part of the month.
        for home in HOMES:
            medicare = [p for p in self.patients if p["home"] == home and p["payer"] == MEDICARE]
            for p in rng.sample(medicare, k=min(2, len(medicare))):
                start = date(2026, 9, 24) + timedelta(days=rng.randint(0, 20))
                p["stay"] = (start, start + timedelta(days=rng.randint(22, 34)))

    def on_stay(self, p: dict, day: date) -> bool:
        return p["stay"] is not None and p["stay"][0] <= day <= p["stay"][1]

    def pick(self, home: str, day: date, want=None, avoid=()) -> dict | None:
        pool = [p for p in self.patients if p["home"] == home and (p["patient"], day) not in self.busy and p["patient"] not in avoid and (want is None or want(p))]
        if not pool:
            return None
        p = self.rng.choice(pool)
        self.busy.add((p["patient"], day))
        return p

    # ---- exams ----------------------------------------------------------
    def xray(self, p: dict, code: str | None = None, images: int | None = None) -> dict:
        rng = self.rng
        code = code or _weighted(rng, XRAY_WEIGHTS)
        low, high = self.prices.views[code]
        if images is None:
            images = rng.randint(low, high) if high is not None else low
        side = rng.choice(["LT", "RT"]) if code in self.prices.sided else ""
        return {"p": p, "kind": "x-ray", "code": code, "side": side, "images": images}

    def ultrasound(self, p: dict, code: str | None = None) -> dict:
        rng = self.rng
        code = code or _weighted(rng, US_WEIGHTS)
        side = "both" if code in ("93970", "93925") else (rng.choice(["LT", "RT"]) if code in ("93971", "93926") else "")
        return {"p": p, "kind": "ultrasound", "code": code, "side": side, "images": rng.randint(18, 40)}

    def ekg(self, p: dict) -> dict:
        return {"p": p, "kind": "EKG", "code": "93005", "side": "", "images": None}

    def day(self) -> date:
        return date(2026, 10, 1) + timedelta(days=self.rng.randint(0, 30))

    def stay_day_and_patient(self, home: str) -> tuple[date, dict] | None:
        """A day in October when a resident of this home is on a covered skilled stay."""
        options = []
        for p in self.patients:
            if p["home"] == home and p["stay"]:
                for d in range(31):
                    day = date(2026, 10, 1) + timedelta(days=d)
                    if self.on_stay(p, day) and (p["patient"], day) not in self.busy:
                        options.append((day, p))
        return self.rng.choice(options) if options else None

    # ---- the month --------------------------------------------------------
    def build(self) -> None:
        rng = self.rng
        self.make_patients()
        not_stay = lambda d: (lambda p: not self.on_stay(p, d))  # noqa: E731

        # Two x-ray trips built on purpose: a resident on a skilled stay, a traditional
        # Medicare patient and a commercial patient share each one.
        for label in ("shared_trip_with_stay_resident", None):
            for home in rng.sample(HOMES, k=len(HOMES)):
                got = self.stay_day_and_patient(home)
                if not got:
                    continue
                day, stay_p = got
                b = self.pick(home, day, lambda p: p["payer"] == MEDICARE and not self.on_stay(p, day), avoid=(stay_p["patient"],))
                c = self.pick(home, day, lambda p: p["payer"] == "Commercial", avoid=(stay_p["patient"],))
                if b and c:
                    self.busy.add((stay_p["patient"], day))
                    v = {"day": day, "home": home, "equipment": ["x-ray"], "exams": [self.xray(stay_p), self.xray(b), self.xray(c)], "mixed_payers": True}
                    self.visits.append(v)
                    if label:
                        v["lookalike"] = label
                    break
            else:
                raise RuntimeError("could not build the shared trip with a skilled-stay resident")

        # A chest x-ray in the morning and a second one the same day, on a second trip.
        # The second has its own order and its own exam number, and its bill line says
        # "repeat" (modifier 76).
        for _ in range(200):
            day, home = self.day(), rng.choice(HOMES)
            p = self.pick(home, day, lambda p, d=day: p["payer"] == MEDICARE and not self.on_stay(p, d))
            if p:
                first, second = self.xray(p, code="71045"), self.xray(p, code="71045")
                second["repeat"] = True
                self.visits.append({"day": day, "home": home, "equipment": ["x-ray"], "exams": [first], "repeat_pair": 1})
                self.visits.append({"day": day, "home": home, "equipment": ["x-ray"], "exams": [second], "repeat_pair": 2})
                break
        else:
            raise RuntimeError("could not build the repeat chest x-ray")

        # X-ray trips: 18 with one patient, 17 with two, 10 with three, 6 with four.
        sizes = [1] * 18 + [2] * 17 + [3] * 10 + [4] * 6
        rng.shuffle(sizes)
        both_medicare = 5  # five of the two-patient trips carry two traditional Medicare patients
        for size in sizes:
            day, home = self.day(), rng.choice(HOMES)
            want = None
            if size == 2 and both_medicare:
                both_medicare -= 1
                want = lambda p, d=day: p["payer"] == MEDICARE and not self.on_stay(p, d)  # noqa: E731
            exams = []
            for _ in range(size):
                p = self.pick(home, day, want)
                if p:
                    exams.append(self.xray(p))
            self.visits.append({"day": day, "home": home, "equipment": ["x-ray"], "exams": exams})
        xray_visits = [v for v in self.visits if "x-ray" in v["equipment"] and not v.get("repeat_pair")]

        # Six patients get a second x-ray on the same trip.
        for v in rng.sample([v for v in xray_visits if not v.get("mixed_payers") and v["exams"]], k=6):
            first = v["exams"][0]
            other = [c for c, _ in XRAY_WEIGHTS if c != first["code"] and c not in ("71045", "71046")]
            v["exams"].append(self.xray(first["p"], code=rng.choice(other)))

        # EKG tracings: 15. Five for a patient who also has an x-ray on the trip,
        # three for another patient on an x-ray trip, seven on trips of their own.
        plain = [v for v in xray_visits if not v.get("mixed_payers") and v["exams"]]
        for i, v in enumerate(rng.sample(plain, k=8)):
            v["equipment"] = ["x-ray", "EKG"]
            if i < 5:
                v["exams"].append(self.ekg(v["exams"][0]["p"]))
                if i == 0:
                    v["lookalike_ekg_with_xray"] = True
            else:
                p = self.pick(v["home"], v["day"])
                if p:
                    v["exams"].append(self.ekg(p))
        for i in range(7):
            day, home = self.day(), rng.choice(HOMES)
            want = (lambda p, d=day: p["payer"] == MEDICARE and not self.on_stay(p, d)) if i < 4 else None
            p = self.pick(home, day, want)
            if p:
                self.visits.append({"day": day, "home": home, "equipment": ["EKG"], "exams": [self.ekg(p)]})

        # Ultrasound trips: 9 with one patient, 9 with two, 6 with three.
        sizes = [1] * 9 + [2] * 9 + [3] * 6
        rng.shuffle(sizes)
        for size in sizes:
            day, home = self.day(), rng.choice(HOMES)
            exams = []
            for _ in range(size):
                p = self.pick(home, day)
                if p:
                    exams.append(self.ultrasound(p))
            self.visits.append({"day": day, "home": home, "equipment": ["ultrasound"], "exams": exams})

        # Three exams that were cancelled before they were done.
        for _ in range(3):
            v = rng.choice(plain)
            p = self.pick(v["home"], v["day"], lambda p, d=v["day"]: p["payer"] == MEDICARE and not self.on_stay(p, d)) or self.pick(v["home"], v["day"])
            if p:
                e = self.xray(p)
                e["cancelled"] = True
                v["exams"].append(e)


def generate(seed: int = SEED_DEFAULT, prices: Prices | None = None, settings: Settings | None = None) -> tuple[dict[str, list[dict]], list[dict]]:
    """Return the clean month as export rows, and the list of look-alikes."""
    prices = prices or Prices()
    settings = settings or Settings()
    b = _Builder(seed, prices, settings)
    b.build()
    rng = b.rng
    rows: dict[str, list[dict]] = {k: [] for k in ("orders", "exams", "trips", "reports", "coverage", "claims", "home_invoices")}
    lookalikes: list[dict] = []

    for p in b.patients:
        rows["coverage"].append({
            "patient_number": p["patient"], "payer": p["payer"], "start": "2026-01-01", "end": "2026-12-31",
            "skilled_stay_start": p["stay"][0].isoformat() if p["stay"] else "", "skilled_stay_end": p["stay"][1].isoformat() if p["stay"] else "",
        })

    visits = sorted([v for v in b.visits if v["exams"]], key=lambda v: (v["day"], v["home"], v["equipment"]))
    exam_n = order_n = claim_n = 0
    two_xray_lookalikes = 0  # the first such patient shows two set-up fees, the second one line of 2 units
    repeat_pair: dict[str, list[str]] = {"exams": [], "trips": []}
    for t_i, v in enumerate(visits, 1):
        trip = f"T-{t_i:03d}"
        day = v["day"]
        rows["trips"].append({"trip_number": trip, "trip_date": day.isoformat(), "home": v["home"], "equipment": "; ".join(v["equipment"])})
        done = [e for e in v["exams"] if not e.get("cancelled")]
        xray_patients = []
        for e in done:
            if e["kind"] == "x-ray" and e["p"]["patient"] not in xray_patients:
                xray_patients.append(e["p"]["patient"])
        n_x = len(xray_patients)
        claims: dict[tuple[str, str], list[dict]] = {}
        for e in v["exams"]:
            exam_n += 1
            order_n += 1
            p = e["p"]
            exam, order = f"X-{exam_n:04d}", f"O-{order_n:04d}"
            e["exam"] = exam
            reason = f"{rng.choice(SYMPTOM[e['code']])} {rng.choice(WHY_PORTABLE)}"
            cancelled = bool(e.get("cancelled"))
            rows["orders"].append({
                "order_number": order, "exam_number": exam, "order_date": (day - timedelta(days=rng.randint(0, 1))).isoformat(), "exam_ordered": e["code"],
                "side": e["side"], "named_practitioner": "yes", "reason": reason, "order_status": "cancelled" if cancelled else "new",
            })
            rows["exams"].append({
                "exam_number": exam, "order_number": order, "trip_number": trip, "patient_number": p["patient"], "home": v["home"], "exam_date": day.isoformat(),
                "exam_done": e["code"], "side": e["side"], "images_taken": "" if e["images"] is None or cancelled else e["images"], "status": "cancelled" if cancelled else "finished",
            })
            if cancelled:
                continue
            rows["reports"].append({"exam_number": exam, "date_signed": (day + timedelta(days=rng.randint(0, 1))).isoformat(), "reading_group": READING_GROUP})
            if b.on_stay(p, day):
                rows["home_invoices"].append({"exam_number": exam, "home": v["home"], "invoice_date": (day + timedelta(days=rng.randint(3, 12))).isoformat()})
                continue
            supplier = settings.idtf_supplier if e["kind"] == "ultrasound" else settings.xray_supplier
            mods = [] if e["kind"] == "EKG" else ["TC"]
            if e["side"] in ("LT", "RT"):
                mods.append(e["side"])
            if e.get("repeat"):
                mods.append("76")
            lines = claims.setdefault((p["patient"], supplier), [])
            lines.append({"exam_number": exam, "code": e["code"], "modifiers": " ".join(mods), "price": prices.scan(e["code"])})
            if e["kind"] == "x-ray":
                lines.append({"exam_number": exam, "code": "Q0092", "modifiers": "", "price": prices.setup})
        if v.get("repeat_pair"):
            repeat_pair["exams"] += [e["exam"] for e in done]
            repeat_pair["trips"].append(trip)
            if v["repeat_pair"] == 2:
                lookalikes.append({"n": 9, "what": "A second chest x-ray on the same day, with its own order, its own exam number and modifier 76.", **repeat_pair})
        # Two x-rays for one traditional Medicare patient on one trip: two look-alikes.
        if two_xray_lookalikes < 2 and not v.get("mixed_payers"):
            for (patient, supplier), lines in claims.items():
                setups = [ln for ln in lines if ln["code"] == "Q0092"]
                payer = next(p["payer"] for p in b.patients if p["patient"] == patient)
                mine = [e for e in done if e["p"]["patient"] == patient]
                if len(setups) == 2 and payer == MEDICARE and len(mine) == 2:
                    two_xray_lookalikes += 1
                    if two_xray_lookalikes == 1:
                        lookalikes.append({"n": 10, "what": "Two x-rays for one patient on one trip, with two set-up fees and one trip fee.", "exams": [e["exam"] for e in mine], "trips": [trip]})
                    else:
                        lines.remove(setups[1])
                        setups[0]["units"], setups[0]["price"] = 2, cents(2 * prices.setup)
                        lookalikes.append({"n": 11, "what": "Two x-rays for one patient, with one set-up line of 2 units.", "exams": [e["exam"] for e in mine], "trips": [trip]})
                    break
        # One trip fee line for each billed patient who was x-rayed.
        for patient in xray_patients:
            key = (patient, settings.xray_supplier)
            if key in claims:
                code, mods = prices.trip_code(n_x)
                claims[key].append({"exam_number": "", "code": code, "modifiers": " ".join(mods), "price": prices.trip_share(n_x)})
        for (patient, supplier), lines in claims.items():
            claim_n += 1
            payer = next(p["payer"] for p in b.patients if p["patient"] == patient)
            for i, ln in enumerate(lines, 1):
                allowed = ln["price"] if payer == MEDICARE else cents(ln["price"] * MADE_UP_FACTOR[payer])
                rows["claims"].append({
                    "claim_number": f"C-{claim_n:04d}", "line": i, "exam_number": ln["exam_number"], "trip_number": trip, "patient_number": patient,
                    "service_date": day.isoformat(), "supplier_number": supplier, "code": ln["code"], "modifiers": ln["modifiers"], "units": ln.get("units", 1), "payer": payer,
                    "status": "paid", "allowed_amount": f"{allowed:.2f}",
                })
        if v.get("lookalike") == "shared_trip_with_stay_resident":
            stay_exam = next(e for e in done if b.on_stay(e["p"], day))
            lookalikes.append({"n": 1, "what": "A resident on a covered skilled stay, with the exam invoiced to the home and no claim.", "exams": [stay_exam["exam"]], "trips": [trip]})
            lookalikes.append({"n": 3, "what": "A shared trip that was split correctly, with a skilled-stay resident in the count.", "exams": [e["exam"] for e in done], "trips": [trip]})
        if v.get("lookalike_ekg_with_xray"):
            lookalikes.append({"n": 8, "what": "An EKG done on an x-ray trip, for a patient who also had an x-ray. The trip fee is for the x-ray.", "exams": [e["exam"] for e in done if e["p"] is done[0]["p"]], "trips": [trip]})

    if two_xray_lookalikes < 2:
        raise RuntimeError("the made-up month has no patient with two x-rays on one trip for a look-alike")
    _more_lookalikes(rows, lookalikes, prices, rng)
    lookalikes.sort(key=lambda x: x["n"])
    return rows, lookalikes


def _more_lookalikes(rows, lookalikes, prices, rng) -> None:
    taken = {x for la in lookalikes for x in la["exams"]}
    taken_trips = {x for la in lookalikes for x in la["trips"]}
    exams = {e["exam_number"]: e for e in rows["exams"]}

    def exam_lines(exam):
        return [c for c in rows["claims"] if c["exam_number"] == exam and c["code"] != "Q0092"]

    def free(pred):
        for e in rows["exams"]:
            if e["exam_number"] not in taken and e["trip_number"] not in taken_trips and e["status"] == "finished" and pred(e):
                taken.add(e["exam_number"])
                taken_trips.add(e["trip_number"])
                return e
        raise RuntimeError("the made-up month has no record for a look-alike")

    # 2. An EKG with no image on file.
    e = free(lambda e: e["exam_done"] == "93005" and exam_lines(e["exam_number"]))
    lookalikes.append({"n": 2, "what": "An EKG with no image on file.", "exams": [e["exam_number"]], "trips": [e["trip_number"]]})

    # 4. An order that the practitioner changed, with a claim that matches the change.
    e = free(lambda e: e["exam_done"] == "71046" and exam_lines(e["exam_number"]))
    i = next(i for i, o in enumerate(rows["orders"]) if o["order_number"] == e["order_number"])
    first = dict(rows["orders"][i])
    first.update({"order_number": first["order_number"] + "-1", "exam_ordered": "71045", "order_status": "replaced", "order_date": first["order_date"]})
    rows["orders"][i]["order_status"] = "changed"
    rows["orders"].insert(i, first)
    lookalikes.append({"n": 4, "what": "An order that the practitioner changed, with a claim that matches the change.", "exams": [e["exam_number"]], "trips": [e["trip_number"]]})

    # 5. A cancelled exam with no bill.
    e = next(e for e in rows["exams"] if e["status"] == "cancelled")
    lookalikes.append({"n": 5, "what": "A cancelled exam with no bill.", "exams": [e["exam_number"]], "trips": []})

    # 6. An extra image on a code that sets a minimum number of views.
    e = free(lambda e: e["exam_done"] in ("73030", "73110", "73130", "73610", "73630") and exam_lines(e["exam_number"]))
    e["images_taken"] = prices.views[e["exam_done"]][0] + 1
    lookalikes.append({"n": 6, "what": "An extra image on a code that sets a minimum number of views.", "exams": [e["exam_number"]], "trips": [e["trip_number"]]})

    # 7. An ultrasound of one leg, billed as one leg, with the side.
    e = free(lambda e: e["exam_done"] in ("93971", "93926") and exam_lines(e["exam_number"]))
    lookalikes.append({"n": 7, "what": "An ultrasound of one leg, billed as one leg, with the side.", "exams": [e["exam_number"]], "trips": [e["trip_number"]]})

    # 12. An order written on the day of the exam.
    e = free(lambda e: prices.kind(e["exam_done"]) == "x-ray" and exam_lines(e["exam_number"]))
    for o in rows["orders"]:
        if o["exam_number"] == e["exam_number"]:
            o["order_date"] = e["exam_date"]
    lookalikes.append({"n": 12, "what": "An order written on the day of the exam.", "exams": [e["exam_number"]], "trips": [e["trip_number"]]})
    assert exams  # every look-alike names a real exam
