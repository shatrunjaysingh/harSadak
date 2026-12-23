from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Integer, String, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, utcnow


class Reward(Base):
    """A reward for a citizen report that became a challan which stood (services/rewards.py).

    One per report. The reporter is known only by their phone's hash, and their UPI ID is
    asked for only once a reward is earned, kept encrypted, and wiped when it is paid."""

    __tablename__ = "rewards"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    report_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("citizen_reports.id"), unique=True)
    challan_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("challans.id"), unique=True)
    reporter_phone_hash: Mapped[str] = mapped_column(String(64), index=True)
    amount_inr: Mapped[int] = mapped_column(Integer)
    #: earned · claimed · in_batch · paid · void (challan cancelled) · lapsed (never claimed)
    status: Mapped[str] = mapped_column(String(10), default="earned", index=True)
    earned_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    upi_encrypted: Mapped[str | None] = mapped_column(Text, nullable=True)
    claimed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    batch: Mapped[str | None] = mapped_column(String(24), nullable=True, index=True)
    paid_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    paid_ref: Mapped[str | None] = mapped_column(String(64), nullable=True)
    void_reason: Mapped[str | None] = mapped_column(String(64), nullable=True)
