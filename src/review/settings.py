"""What the client tells us before a review. The sample uses made-up values."""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    company: str = "Sample Mobile Imaging"
    state: str = "Florida"
    month: str = "October 2026"
    claims_through: str = "30 November 2026"
    xray_supplier: str = "PXR-0001"  # the portable x-ray supplier number: x-rays and EKG tracings
    idtf_supplier: str = "IDTF-0001"  # the testing facility number: ultrasounds
    time_zone: str = ""  # the client's time zone by name, such as America/New_York. Empty: not known, and never guessed
    first: str = ""  # how the workbook's list of findings is sorted: amount, home, kind or date. Empty: the order of before


FIRST_WORDS = ("", "amount", "home", "kind", "date")


class SettingNotOurs(ValueError):
    """A setting holds a word that is not ours. The text names the setting and holds no value."""


SAMPLE_CLIENTS = __import__("pathlib").Path(__file__).resolve().parents[2] / "data" / "billing-review" / "sample-clients.csv"


class StateNotKnown(LookupError):
    """The client's settings name no state. It is never guessed."""


def for_client(client: str, about=None) -> Settings:
    """What this client told us. The state comes from `settings.csv` in the client's folder (what,value), or, for the
    made-up sample company, from the repo's own list of sample clients. From nowhere else."""
    import csv
    from pathlib import Path

    told: dict[str, str] = {}
    p = Path(about) / "settings.csv" if about else None
    if p is not None and p.exists():
        with p.open(newline="", encoding="utf-8") as f:
            told = {(r.get("what") or "").strip(): (r.get("value") or "").strip() for r in csv.DictReader(f)}
    else:
        with SAMPLE_CLIENTS.open(newline="", encoding="utf-8") as f:
            told = next(({k: (v or "").strip() for k, v in r.items()} for r in csv.DictReader(f) if r["client"].strip() == str(client)), {})
    if not told.get("state"):
        raise StateNotKnown(str(client))
    first = (told.get("first") or "").strip().lower()
    if first not in FIRST_WORDS:
        raise SettingNotOurs("settings.csv: the setting first holds a word that is not ours. Our words are amount, home, kind and date.")
    base = Settings()
    return Settings(told.get("company") or base.company, told["state"], base.month, base.claims_through, told.get("xray_supplier") or base.xray_supplier, told.get("idtf_supplier") or base.idtf_supplier, told.get("time_zone", ""), first)
