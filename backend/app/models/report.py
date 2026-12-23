from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import JSON, DateTime, ForeignKey, String, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, utcnow
from app.models.evidence import EvidenceFile
from app.models.officer import Officer


class CitizenReport(Base):
    """A photo or video sent in by a member of the public. It can lead to a warning to
    the vehicle owner, never to a challan: a phone is not an approved device, and the
    reporter is not an officer."""

    __tablename__ = "citizen_reports"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    #: What the reporter is given to check on the report. Random, not a sequence, so
    #: references cannot be guessed; status also needs the secret key below.
    reference: Mapped[str] = mapped_column(String(16), unique=True)
    key_hash: Mapped[str] = mapped_column(String(64))
    violation: Mapped[str] = mapped_column(String(32))
    jurisdiction_path: Mapped[str] = mapped_column(String(64), index=True)
    observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    place: Mapped[str] = mapped_column(String(160))
    #: submitted → warning_prepared · not_actionable
    status: Mapped[str] = mapped_column(String(24), default="submitted", index=True)
    media_kind: Mapped[str] = mapped_column(String(8))  # photo · video
    #: SHA-256 of what the phone sent. The originals are not kept: only face-blurred
    #: frames are stored, and these hashes tie them to what was received.
    original_sha256: Mapped[list[str]] = mapped_column(JSON, default=list)
    plate: Mapped[str | None] = mapped_column(String(16), nullable=True)
    vehicle: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    owner_encrypted: Mapped[str | None] = mapped_column(Text, nullable=True)
    #: Optional, for status messages only. Encrypted; never shown to officers.
    reporter_contact_encrypted: Mapped[str | None] = mapped_column(Text, nullable=True)
    #: crypto.phone_hash of the reporter's and the owner's mobiles, for the helpline.
    reporter_phone_hash: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    owner_phone_hash: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    #: Forensic AI's verdict on the original photos (services/photo_forensics.py).
    forensics: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    #: Recorded inside the app (services/capture.py): fingerprint, clock check, GPS at the
    #: marked moments. None for a photo or a video picked from the phone's gallery.
    capture: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    reason_code: Mapped[str | None] = mapped_column(String(32), nullable=True)
    decided_by_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("officers.id"), nullable=True)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    purged_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    frames: Mapped[list[ReportFrame]] = relationship(lazy="selectin", order_by="ReportFrame.position")
    decided_by: Mapped[Officer | None] = relationship(lazy="selectin")
    warning: Mapped[Warning | None] = relationship(lazy="selectin", uselist=False, back_populates="report")


class ReportFrame(Base):
    __tablename__ = "citizen_report_frames"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    report_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("citizen_reports.id"), index=True)
    position: Mapped[int] = mapped_column(default=0)
    evidence_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("evidence_files.id"))
    faces_blurred: Mapped[int] = mapped_column(default=0)

    evidence: Mapped[EvidenceFile] = relationship(lazy="selectin")


class Warning(Base):
    __tablename__ = "warnings"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    number: Mapped[str] = mapped_column(String(32), unique=True)
    #: From a citizen report, or from a camera case approved during the warning period.
    report_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("citizen_reports.id"), unique=True, nullable=True)
    case_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("cases.id"), unique=True, nullable=True)
    #: The message with placeholders; names and numbers are filled in only when it is sent.
    text: Mapped[str] = mapped_column(Text)
    #: Phase 0: prepared, not sent. Sending (SMS / WhatsApp via Indicus) comes later.
    delivery: Mapped[str] = mapped_column(String(24), default="not_sent")
    issued_by_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("officers.id"))
    issued_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    report: Mapped[CitizenReport] = relationship(back_populates="warning")
    issued_by: Mapped[Officer] = relationship(lazy="selectin")
