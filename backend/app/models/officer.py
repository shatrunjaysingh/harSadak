import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, String, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, utcnow


class Officer(Base):
    """A person who logs in to this application. Officers never log in to Indicus."""

    __tablename__ = "officers"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    username: Mapped[str] = mapped_column(String(64), unique=True)
    full_name: Mapped[str] = mapped_column(String(128))
    designation: Mapped[str] = mapped_column(String(128))
    badge_no: Mapped[str] = mapped_column(String(32))
    #: reviewer: decides cases · supervisor: also checks the audit chain · admin: manages accounts
    role: Mapped[str] = mapped_column(String(16), default="reviewer")
    #: The area this officer may see: a state ("JH"), a district ("JH/RNC") or a zone
    #: ("JH/RNC/Z1"). Every query is filtered by it (core/scope.py).
    jurisdiction_path: Mapped[str] = mapped_column(String(64))
    password_hash: Mapped[str] = mapped_column(String(256))
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
