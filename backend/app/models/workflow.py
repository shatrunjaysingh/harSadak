from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Any

from sqlalchemy import JSON, Date, DateTime, ForeignKey, Integer, String, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, utcnow
from app.models.officer import Officer


class OutboxMessage(Base):
    """Everything that leaves the system: a challan pushed to NIC e-Challan, an SMS or a
    WhatsApp message. Written in the same transaction as the decision that caused it,
    then delivered by the dispatcher, so nothing is lost if a gateway is down.
    `held` means the connection is not live yet; it goes out once it is."""

    __tablename__ = "outbox"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    kind: Mapped[str] = mapped_column(String(16))  # echallan · sms · whatsapp
    target_type: Mapped[str] = mapped_column(String(16))  # challan · warning · report · alert
    target_id: Mapped[str] = mapped_column(String(64), index=True)
    language: Mapped[str] = mapped_column(String(8), default="hi+en")
    #: With {owner} / {plate} placeholders. Filled only at the moment of sending.
    body: Mapped[str | None] = mapped_column(Text, nullable=True)
    #: The facts a WhatsApp template is filled with (number, offence, place, when, fine).
    #: Nothing personal: the owner and the plate are added only when it is sent.
    facts: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    status: Mapped[str] = mapped_column(String(12), default="queued", index=True)  # queued · held · sent · failed
    #: Which channel took it (whatsapp · sms), and what the delivery receipts say since.
    channel: Mapped[str | None] = mapped_column(String(12), nullable=True)
    delivery: Mapped[str | None] = mapped_column(String(12), nullable=True)  # sent · delivered · read · failed
    next_try_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    status_note: Mapped[str | None] = mapped_column(String(300), nullable=True)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    #: e-Challan in file mode: the hand-over file this challan went in.
    nic_batch_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("nic_batches.id"), nullable=True, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class Appeal(Base):
    """An owner contesting a challan. Decided by an officer other than the one who
    approved it."""

    __tablename__ = "appeals"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    challan_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("challans.id"), unique=True)
    reason_code: Mapped[str] = mapped_column(String(32))
    #: The owner's own words, encrypted: they often contain names and numbers.
    statement_encrypted: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String(12), default="open", index=True)  # open · upheld · cancelled
    decided_by_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("officers.id"), nullable=True)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    decision_note: Mapped[str | None] = mapped_column(String(300), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    decided_by: Mapped[Officer | None] = relationship(lazy="selectin")


class Policy(Base):
    """State-wide rules set by the state administrator, e.g. the warning period."""

    __tablename__ = "policies"

    key: Mapped[str] = mapped_column(String(32), primary_key=True)
    value: Mapped[dict[str, Any]] = mapped_column(JSON)
    updated_by_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("officers.id"), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class CrashStat(Base):
    """Monthly crash figures per area, loaded from IRAD exports, to measure results
    against control areas."""

    __tablename__ = "crash_stats"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    jurisdiction_path: Mapped[str] = mapped_column(String(64), index=True)
    month: Mapped[date] = mapped_column(Date, index=True)  # first day of the month
    crashes: Mapped[int] = mapped_column(Integer, default=0)
    deaths: Mapped[int] = mapped_column(Integer, default=0)
    two_wheeler_deaths: Mapped[int] = mapped_column(Integer, default=0)


class NicBatch(Base):
    """A hand-over file for NIC e-Challan (file mode): made, downloaded and uploaded to the
    NIC portal by an officer, then NIC's challan numbers are recorded against ours."""

    __tablename__ = "nic_batches"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    number: Mapped[str] = mapped_column(String(32), unique=True)
    rows: Mapped[int] = mapped_column(Integer)
    sha256: Mapped[str] = mapped_column(String(64))
    file_evidence_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("evidence_files.id"))
    status: Mapped[str] = mapped_column(String(12), default="ready")  # ready · uploaded · numbered
    made_by_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("officers.id"))
    made_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    uploaded_by_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("officers.id"), nullable=True)
    uploaded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    numbered: Mapped[int] = mapped_column(Integer, default=0)
