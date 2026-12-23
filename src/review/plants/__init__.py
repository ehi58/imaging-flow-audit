"""The injectors of the billing review. Each module plants one kind of mistake
in the export rows of a clean month, and says which finding it expects.

The truth they return is read by the tests and the build script. No check
reads it.
"""
from __future__ import annotations

import importlib
import random
from datetime import date

from ..model import MEDICARE
from ..prices import Prices
from ..settings import Settings


class NoTarget(RuntimeError):
    pass


class Ctx:
    """The rows of one month, and the records the plants and look-alikes already hold."""

    def __init__(self, rows: dict[str, list[dict]], seed: int, protected_exams=(), protected_trips=(), prices: Prices | None = None, settings: Settings | None = None):
        self.rows = rows
        self.rng = random.Random(seed)
        self.prices = prices or Prices()
        self.s = settings or Settings()
        self.used_exams = set(protected_exams)
        self.used_trips = set(protected_trips)

    # ---- reading the rows ------------------------------------------------
    def kind(self, code: str) -> str:
        return self.prices.kind(code)

    def finished(self) -> list[dict]:
        return [e for e in self.rows["exams"] if e["status"] == "finished"]

    def on_trip(self, trip: str) -> list[dict]:
        return [e for e in self.finished() if e["trip_number"] == trip]

    def xray_patients(self, trip: str) -> list[str]:
        out: list[str] = []
        for e in self.on_trip(trip):
            if self.kind(e["exam_done"]) == "x-ray" and e["patient_number"] not in out:
                out.append(e["patient_number"])
        return out

    def lines(self, exam: str) -> list[dict]:
        return [c for c in self.rows["claims"] if c["exam_number"] == exam]

    def exam_line(self, exam: str) -> dict | None:
        return next((c for c in self.lines(exam) if c["code"] != "Q0092"), None)

    def trip_lines(self, trip: str, patient: str | None = None) -> list[dict]:
        return [c for c in self.rows["claims"] if c["code"] in ("R0070", "R0075") and c["trip_number"] == trip and (patient is None or c["patient_number"] == patient)]

    def payer(self, patient: str) -> str:
        return next(c["payer"] for c in self.rows["coverage"] if c["patient_number"] == patient)

    def on_stay(self, e: dict) -> bool:
        c = next(c for c in self.rows["coverage"] if c["patient_number"] == e["patient_number"])
        return bool(c["skilled_stay_start"]) and c["skilled_stay_start"] <= e["exam_date"] <= c["skilled_stay_end"]

    def invoiced(self, exam: str) -> bool:
        return any(i["exam_number"] == exam for i in self.rows["home_invoices"])

    def alone_for_patient(self, e: dict) -> bool:
        """The patient's only finished exam on the trip."""
        return sum(1 for x in self.on_trip(e["trip_number"]) if x["patient_number"] == e["patient_number"]) == 1

    def billed_medicare(self, e: dict) -> bool:
        ln = self.exam_line(e["exam_number"])
        return ln is not None and ln["payer"] == MEDICARE and ln["status"] == "paid"

    def trip_is_plain(self, trip: str) -> bool:
        """Every x-ray patient on the trip has a bill: no skilled-stay resident among them."""
        return all(not self.on_stay(e) for e in self.on_trip(trip))

    # ---- choosing a record no other plant holds ---------------------------
    def pick_exam(self, want, hold_trip: bool = True) -> dict:
        pool = [e for e in self.finished() if e["exam_number"] not in self.used_exams and e["trip_number"] not in self.used_trips and want(e)]
        if not pool:
            raise NoTarget("no record left for this plant")
        e = self.rng.choice(pool)
        self.used_exams.add(e["exam_number"])
        if hold_trip:
            self.used_trips.add(e["trip_number"])
        return e

    def pick_trip(self, want) -> dict:
        pool = [t for t in self.rows["trips"] if t["trip_number"] not in self.used_trips and not any(e["exam_number"] in self.used_exams for e in self.on_trip(t["trip_number"])) and want(t)]
        if not pool:
            raise NoTarget("no trip left for this plant")
        t = self.rng.choice(pool)
        self.used_trips.add(t["trip_number"])
        self.used_exams.update(e["exam_number"] for e in self.on_trip(t["trip_number"]))
        return t

    # ---- changing the rows -------------------------------------------------
    def remove(self, table: str, pred) -> int:
        before = len(self.rows[table])
        self.rows[table][:] = [r for r in self.rows[table] if not pred(r)]
        return before - len(self.rows[table])

    def renumber(self) -> None:
        """After a line is taken off a claim, the lines left count from 1 again."""
        seen: dict[str, int] = {}
        for c in self.rows["claims"]:
            seen[c["claim_number"]] = seen.get(c["claim_number"], 0) + 1
            c["line"] = seen[c["claim_number"]]

    def add_line(self, like: dict | None, **values) -> dict:
        """Add a bill line. With `like`, it joins that line's claim."""
        claims = self.rows["claims"]
        if like is not None:
            claim = like["claim_number"]
            row = dict(like)
            row["line"] = max(int(c["line"]) for c in claims if c["claim_number"] == claim) + 1
            at = max(i for i, c in enumerate(claims) if c["claim_number"] == claim) + 1
        else:
            claim = f"C-{max(int(c['claim_number'][2:]) for c in claims) + 1:04d}"
            row = {"claim_number": claim, "line": 1}
            at = len(claims)
        row.update(values)
        row.setdefault("units", 1)
        if isinstance(row.get("allowed_amount"), float):
            row["allowed_amount"] = f"{row['allowed_amount']:.2f}"
        claims.insert(at, row)
        return row

    def trip_fee(self, patients: int) -> dict:
        code, mods = self.prices.trip_code(patients)
        return {"code": code, "modifiers": " ".join(mods), "allowed_amount": f"{self.prices.trip_share(patients):.2f}"}


def truth(check: str, variant: str, key: str, note: str, holdout: bool = False) -> dict:
    return {"check": check, "variant": variant, "expected_key": key, "holdout": "1" if holdout else "0", "note": note}


def plant(ctx: Ctx, check: str, variant: str) -> dict:
    """Plant one mistake. `check` is the check's key, such as E17."""
    mod = importlib.import_module(f"{__name__}.{check.lower()}")
    return mod.VARIANTS[variant](ctx)


def plant_holdout(ctx: Ctx, check: str) -> dict:
    mod = importlib.import_module(f"{__name__}.holdout_{check.lower()}")
    return mod.plant(ctx)
