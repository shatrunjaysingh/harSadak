"""Offences handled, with the Motor Vehicles Act sections they are booked under.

FINE AMOUNTS ARE PLACEHOLDERS. Compounding amounts are set by each state's notification;
these follow the central amounts in the MV (Amendment) Act 2019 and must be checked
against Jharkhand's current notification before any real challan.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Offence:
    code: str
    label: str
    label_hi: str
    section: str
    fine_inr: int
    note: str


OFFENCES: dict[str, Offence] = {
    "no_helmet": Offence(
        "no_helmet", "Riding without protective headgear (rider or pillion)", "बिना हेलमेट दोपहिया चलाना / पीछे बैठना",
        "Section 129 read with Section 194D, MV Act 1988", 1000,
        "Also liable to licence disqualification for three months (Section 194D)."),
    "triple_riding": Offence(
        "triple_riding", "More than one pillion rider on a two-wheeler", "दोपहिया पर दो से अधिक सवारी",
        "Section 128 read with Section 194C, MV Act 1988", 1000,
        "Also liable to licence disqualification for three months (Section 194C)."),
    "wrong_side": Offence(
        "wrong_side", "Driving against the direction of traffic (wrong side)", "गलत दिशा में वाहन चलाना",
        "Section 184, MV Act 1988 (dangerous driving)", 1000,
        "Section 184 allows Rs 1,000-5,000 for a first offence; the state notification sets the amount."),
    "red_light": Offence(
        "red_light", "Jumping a red traffic signal", "लाल बत्ती पार करना",
        "Section 119 read with Section 184, MV Act 1988", 1000,
        "Section 184 names jumping a red light as dangerous driving. Evidence: one frame before the stop line with the signal red, "
        "one past it."),
    "stop_line": Offence(
        "stop_line", "Stopping beyond the stop line at a red signal", "लाल बत्ती पर स्टॉप लाइन के आगे रुकना",
        "Section 177A, MV Act 1988 (Driving Regulations 2017)", 500,
        "The Motor Vehicles (Driving) Regulations 2017 require stopping behind the stop line; the exact regulation "
        "must be confirmed by the state. Section 177A allows Rs 500-1,500; "
        "the state notification sets the amount."),
    "no_seatbelt": Offence(
        "no_seatbelt", "Driving without a seatbelt", "बिना सीट बेल्ट वाहन चलाना",
        "Section 194B(1), MV Act 1988, read with Rule 138(3) CMVR 1989", 1000,
        "Judged on the driver only, from the windscreen; an officer confirms every case."),
    "phone_use": Offence(
        "phone_use", "Using a hand-held phone while driving", "वाहन चलाते समय मोबाइल फोन का उपयोग",
        "Section 184, MV Act 1988 (hand-held device)", 5000,
        "Section 184 names using a hand-held communication device while driving. Rs 1,000-5,000 for a first "
        "offence; the state notification sets the amount."),
    "no_parking": Offence(
        "no_parking", "Parking in a no-parking zone", "नो-पार्किंग क्षेत्र में वाहन खड़ा करना",
        "Section 122 read with Section 177A, MV Act 1988", 500,
        "Section 177A allows Rs 500-1,500. Evidence shows the vehicle standing in the marked zone for the "
        "camera's limit."),
}

#: What the camera software finds by itself, and what only the AI second look can judge.
FOUND_BY_CAMERA = ("no_helmet", "triple_riding", "wrong_side", "red_light", "stop_line", "no_parking")
FOUND_BY_SECOND_LOOK = ("no_seatbelt", "phone_use")

REJECT_REASONS: dict[str, str] = {
    "not_a_violation": "No violation visible",
    "plate_unreadable": "Number plate cannot be read",
    "wrong_vehicle": "Plate does not match the registered vehicle",
    "duplicate": "Duplicate of another case",
    "exempt": "Exempt vehicle or person (e.g. emergency vehicle)",
    "poor_evidence": "Evidence too poor to support a challan",
    "other": "Other (explain)",
}
