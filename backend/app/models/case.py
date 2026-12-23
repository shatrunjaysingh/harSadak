from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import JSON, Boolean, DateTime, Float, ForeignKey, Integer, Sequence, String, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, utcnow
from app.models.camera import Camera
from app.models.evidence import EvidenceFile
from app.models.officer import Officer

# Relationships load eagerly ("selectin"): the app is async, and a lazy load outside
# an awaited query would fail. Cases are small, so loading their parts is cheap.


#: Case numbers come from a sequence, not a count: no lock across cameras. A detection
#: that fails after taking a number leaves a gap; case numbers are internal. Challan
#: numbers stay gapless (counted under a lock: officers issue them one at a time).
CASE_NUMBERS = Sequence("case_number_seq", metadata=Base.metadata)


class Case(Base):
    __tablename__ = "cases"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    number: Mapped[str] = mapped_column(String(32), unique=True)
    violation: Mapped[str] = mapped_column(String(32))  # no_helmet · triple_riding · wrong_side
    camera_id: Mapped[str] = mapped_column(ForeignKey("cameras.id"))
    #: Copied from the camera when the case is created, so moving a camera later does
    #: not change who can see old cases.
    jurisdiction_path: Mapped[str] = mapped_column(String(64), index=True)
    observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    #: For a body camera or a patrol vehicle's camera: the duty shift it was recorded on,
    #: so the officer who wore it (or crewed the vehicle) is known and can be a witness.
    shift_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("shifts.id"), nullable=True, index=True)
    #: A case made from a citizen's in-app recording (services/citizen_challans.py).
    report_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("citizen_reports.id"), nullable=True,
                                                        unique=True, index=True)
    #: needs_plate → ready_for_review → approved / rejected / more_evidence → challan_issued
    status: Mapped[str] = mapped_column(String(24), default="needs_plate", index=True)
    #: Personal parts removed under the retention rules: counts stay, the person does not.
    purged_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    confidence: Mapped[float] = mapped_column(Float)
    confidence_band: Mapped[str] = mapped_column(String(8))  # high · medium · low
    plate: Mapped[str | None] = mapped_column(String(16), nullable=True)
    plate_source: Mapped[str | None] = mapped_column(String(16), nullable=True)  # vision · officer · ai
    #: The camera's own read {text, confidence, reads, raw, model, crop_evidence_id, blind,
    #: officer, match}; measured against the officer's plate (services/plate_reading.py).
    plate_read: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    #: The AI second look (services/image_check.py): advice for the officer, never a decision.
    ai_check: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)

    camera: Mapped[Camera] = relationship(lazy="selectin")
    detections: Mapped[list[Detection]] = relationship(
        back_populates="case", lazy="selectin", order_by="Detection.observed_at")
    lookups: Mapped[list[VehicleLookup]] = relationship(
        back_populates="case", lazy="selectin", order_by="VehicleLookup.looked_up_at")
    decisions: Mapped[list[OfficerDecision]] = relationship(
        back_populates="case", lazy="selectin", order_by="OfficerDecision.decided_at")
    challan: Mapped[Challan | None] = relationship(back_populates="case", lazy="selectin", uselist=False)


class Detection(Base):
    __tablename__ = "detections"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    case_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("cases.id"), index=True)
    camera_id: Mapped[str] = mapped_column(ForeignKey("cameras.id"))
    observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    violation: Mapped[str] = mapped_column(String(32))
    confidence: Mapped[float] = mapped_column(Float)
    track_id: Mapped[str] = mapped_column(String(64))
    #: Boxes on the evidence frame, in its pixels: [{"label": "motorcycle", "box": [x1, y1, x2, y2], "score": 0.9}]
    boxes: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)
    #: The model files that produced this, e.g. {"detector": "yolox_s@sha256:…"}
    model_versions: Mapped[dict[str, str]] = mapped_column(JSON, default=dict)
    frame_evidence_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("evidence_files.id"))
    source_video: Mapped[str | None] = mapped_column(String(256), nullable=True)
    frame_index: Mapped[int | None] = mapped_column(Integer, nullable=True)
    extra: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    #: Where this frame was taken, frozen on arrival (services/location.py).
    location: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    #: Where the frame's time came from and how far that clock was from standard time.
    clock: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    case: Mapped[Case] = relationship(back_populates="detections")
    frame: Mapped[EvidenceFile] = relationship(lazy="selectin")


class VehicleLookup(Base):
    __tablename__ = "vehicle_lookups"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    case_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("cases.id"), index=True)
    plate: Mapped[str] = mapped_column(String(16))
    found: Mapped[bool] = mapped_column(Boolean)
    #: The vehicle part of the record (class, maker, model, colour, RTO): not personal.
    vehicle: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    #: The owner part (name, address, phone), encrypted (core/crypto.py). Decrypted only
    #: to print a challan; never returned by the API, logged or sent to Indicus.
    owner_encrypted: Mapped[str | None] = mapped_column(Text, nullable=True)
    #: crypto.phone_hash of the owner's mobile: the helpline finds notices by it.
    owner_phone_hash: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    source: Mapped[str] = mapped_column(String(16))  # sample · vahan
    looked_up_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    case: Mapped[Case] = relationship(back_populates="lookups")


class OfficerDecision(Base):
    __tablename__ = "officer_decisions"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    case_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("cases.id"), index=True)
    officer_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("officers.id"))
    decision: Mapped[str] = mapped_column(String(16))  # approve · reject · more_evidence
    reason_code: Mapped[str | None] = mapped_column(String(32), nullable=True)
    reason_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    #: SHA-256 of every evidence file the officer was shown when deciding.
    evidence_hashes: Mapped[list[str]] = mapped_column(JSON, default=list)
    plate_confirmed: Mapped[str | None] = mapped_column(String(16), nullable=True)
    vehicle_match_confirmed: Mapped[bool] = mapped_column(Boolean, default=False)
    decided_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    case: Mapped[Case] = relationship(back_populates="decisions")
    officer: Mapped[Officer] = relationship(lazy="selectin")


class Challan(Base):
    __tablename__ = "challans"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    case_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("cases.id"), unique=True)
    number: Mapped[str] = mapped_column(String(32), unique=True)
    offence: Mapped[str] = mapped_column(String(128))
    mv_act_section: Mapped[str] = mapped_column(String(64))
    fine_inr: Mapped[int] = mapped_column(Integer)
    pdf_evidence_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("evidence_files.id"))
    issued_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("officers.id"))
    issued_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    #: Phase 0: always a demonstration document, never sent to NIC or a citizen.
    demo: Mapped[bool] = mapped_column(Boolean, default=True)
    #: The challan number NIC e-Challan gave it, once handed over.
    nic_number: Mapped[str | None] = mapped_column(String(40), nullable=True, index=True)
    #: issued → cancelled (on a successful appeal). Payment is recorded by NIC e-Challan.
    status: Mapped[str] = mapped_column(String(12), default="issued")
    #: Paid, as NIC e-Challan reports it (collection happens there, never here).
    paid_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    paid_inr: Mapped[int | None] = mapped_column(Integer, nullable=True)

    case: Mapped[Case] = relationship(back_populates="challan")
    pdf: Mapped[EvidenceFile] = relationship(lazy="selectin")
    officer: Mapped[Officer] = relationship(lazy="selectin")
