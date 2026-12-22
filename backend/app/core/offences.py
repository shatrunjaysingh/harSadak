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
}

REJECT_REASONS: dict[str, str] = {
    "not_a_violation": "No violation visible",
    "plate_unreadable": "Number plate cannot be read",
    "wrong_vehicle": "Plate does not match the registered vehicle",
    "duplicate": "Duplicate of another case",
    "exempt": "Exempt vehicle or person (e.g. emergency vehicle)",
    "poor_evidence": "Evidence too poor to support a challan",
    "other": "Other (explain)",
}
