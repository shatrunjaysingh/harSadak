"""Vehicle registration lookup.

Phase 0 uses invented sample records (backend/seed/vehicle_registry_sample.json). The
real VAHAN connection comes through the state and NIC once access is granted, and will
implement the same `lookup`.

The record is split in two at the source: the **vehicle** part (class, maker, model,
colour, RTO), which a reviewing officer needs to match the vehicle, and the **owner**
part (name, address, phone), which is personal data and is encrypted before it is
stored (core/crypto.py).
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

SAMPLE = Path(__file__).resolve().parents[2] / "seed" / "vehicle_registry_sample.json"
VEHICLE_FIELDS = ("class", "maker", "model", "colour", "fuel", "registered", "rto",
                  "insurance_valid_upto", "puc_valid_upto")
OWNER_FIELDS = ("owner", "address", "mobile")

# State code, district, series, number (JH01AB1234), or the BH series (22BH1234AA).
_PLATE = re.compile(r"^([A-Z]{2}\d{1,2}[A-Z]{0,3}\d{1,4}|\d{2}BH\d{4}[A-Z]{1,2})$")


def normalise(plate: str) -> str:
    return re.sub(r"[^A-Z0-9]", "", plate.upper())


def looks_valid(plate: str) -> bool:
    return bool(_PLATE.match(normalise(plate)))


@dataclass
class Registration:
    found: bool
    vehicle: dict[str, Any] | None
    owner: dict[str, Any] | None
    source: str


@lru_cache
def _records() -> dict[str, dict[str, Any]]:
    return {normalise(r["plate"]): r for r in json.loads(SAMPLE.read_text())}


class RegistryUnavailable(RuntimeError):
    pass


async def lookup(plate: str, mode: str = "sample") -> Registration:
    """mode comes from the VAHAN connection in Settings. Live VAHAN is not built yet:
    it needs NIC's access agreement and their API specification."""
    if mode != "sample":
        raise RegistryUnavailable("Live VAHAN lookups are not available yet. Switch VAHAN to sample in Settings.")
    rec = _records().get(normalise(plate))
    if rec is None:
        return Registration(False, None, None, "sample")
    return Registration(True, {k: rec[k] for k in VEHICLE_FIELDS if k in rec},
                        {k: rec[k] for k in OWNER_FIELDS if k in rec}, "sample")
