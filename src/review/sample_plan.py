"""The made-up month of the sample: the clean month, then the planted mistakes.

The plan below is the whole list. Each entry is planted once, on a record no
other plant and no look-alike holds, so each shows once in the findings.
"""
from __future__ import annotations

from .generate import SEED_DEFAULT, generate
from .plants import Ctx, plant
from .prices import Prices
from .settings import Settings

# (check, variant). Records with a narrow shape are planted first.
PLAN: list[tuple[str, str]] = [
    ("E24", "cancelled_exam_billed"),
    ("E26", "ankle_billed_as_foot"),
    ("E12c", "counted_only_part_b"),
    ("E20", "xray_billed_to_medicare"),
    ("E20", "xray_billed_to_medicare"),
    ("E20", "ultrasound_billed_to_medicare"),
    ("E16", "trip_fee_ekg_only_paid"),
    ("E17", "ekg"),
    ("E17", "xray_solo_trip"),
    ("E12a", "trip_record_missing"),
    ("E18", "no_trip_fee"),
    ("E23b", "two_trip_fees_one_patient"),
    ("E12c", "billed_for_too_many"),
    ("E12b", "two_patients_both_medicare"),
    ("E18", "one_patient_of_two_has_no_trip_fee"),
    # Paperwork mistakes sit on one exam and leave its trip free for the others.
    ("E25", "order_dated_after_xray"),
    ("E04", "order_missing"),
    ("E04", "order_number_blank"),
    ("E09", "no_report_xray"),
    ("E09", "no_report_ultrasound"),
    ("E09", "no_report_other_payer"),
    ("E14", "reason_empty"),
    ("E14", "reason_empty"),
    ("E14", "reason_spaces"),
    ("E14", "reason_empty_other_payer"),
    ("E12b", "three_patients_two_medicare"),
    ("E12b", "two_patients_one_medicare"),
    ("E17", "xray_shared_trip"),
    ("E17", "xray_shared_trip"),
    ("E17", "ultrasound_both_legs"),
    ("E19", "one_leg_billed_both_scanned"),
    ("E23a", "ultrasound_twice_on_one_claim"),
    ("E19", "vein_both_billed_one_scanned"),
    ("E19", "artery_both_billed_one_scanned"),
    ("E11", "two_views_billed_one_image"),
    ("E11", "one_view_billed_two_images"),
    ("E02", "side_swapped"),
    ("E22", "ultrasound_under_xray_number_denied"),
    ("E21", "xray_whole_exam"),
    ("E21", "ultrasound_whole_exam"),
    ("E16", "setup_with_ultrasound_denied"),
    ("E16", "trip_fee_ultrasound_denied"),
    ("E18", "no_setup_fee"),
    ("E18", "no_setup_fee"),
    ("E17", "only_the_fees_were_billed"),
    ("E23a", "xray_on_a_second_claim"),
    ("E23b", "two_setup_fees_one_xray"),
]
PLANTED = len(PLAN)


def clean_month(seed: int = SEED_DEFAULT):
    return generate(seed, Prices(), Settings())


def planted_month(seed: int = SEED_DEFAULT):
    """Return (rows, look-alikes, truth)."""
    prices, settings = Prices(), Settings()
    rows, lookalikes = generate(seed, prices, settings)
    ctx = Ctx(rows, seed + 1, protected_exams={x for la in lookalikes for x in la["exams"]}, protected_trips={x for la in lookalikes for x in la["trips"]}, prices=prices, settings=settings)
    truth = [plant(ctx, check, variant) for check, variant in PLAN]
    return rows, lookalikes, truth
