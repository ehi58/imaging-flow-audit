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
