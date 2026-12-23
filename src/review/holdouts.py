"""Score the hold-outs of the new checks, apart from the sample.

Each hold-out is planted alone in a clean month. The score says whether its
check found it, and lists anything else the checks flagged.
"""
from __future__ import annotations

import tempfile
from pathlib import Path

from . import reader_csv
from .checks import run_all
from .generate import SEED_DEFAULT, generate
from .plants import Ctx, plant_holdout
from .prices import Prices
from .settings import Settings

NEW_CHECKS = ["E16", "E17", "E18", "E19", "E20", "E21", "E22"]


def score(seed: int = SEED_DEFAULT) -> list[dict]:
    prices, settings = Prices(), Settings()
    out = []
    for check in NEW_CHECKS:
        rows, lookalikes = generate(seed, prices, settings)
        ctx = Ctx(rows, seed + 7, protected_exams={x for la in lookalikes for x in la["exams"]}, protected_trips={x for la in lookalikes for x in la["trips"]}, prices=prices, settings=settings)
        t = plant_holdout(ctx, check)
        with tempfile.TemporaryDirectory() as tmp:
            reader_csv.write_month(rows, Path(tmp))
            month = reader_csv.read_month(Path(tmp))
        _, findings = run_all(month, prices, settings)
        keys = [f.key for f in findings]
        out.append({
            "check": check, "holdout": t["variant"], "expected_key": t["expected_key"], "note": t["note"],
            "caught": t["expected_key"] in keys,
            "other_findings": [k for k in keys if k != t["expected_key"]],
        })
    return out
