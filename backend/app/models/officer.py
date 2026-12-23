import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import JSON, BigInteger, Boolean, DateTime, ForeignKey, Integer, String, Text, Uuid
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
    #: One of core/rbac.py Role. Permissions come from the role, limited to the area.
    role: Mapped[str] = mapped_column(String(16), default="reviewer")
    #: The area this officer may see: a state ("JH"), a district ("JH/RNC") or a zone
    #: ("JH/RNC/Z1"). Every query is filtered by it (core/scope.py).
    jurisdiction_path: Mapped[str] = mapped_column(String(64))
    password_hash: Mapped[str] = mapped_column(String(256))
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    #: Set when an administrator creates the account or resets the password: the
    #: officer must choose their own before doing anything else.
    must_change_password: Mapped[bool] = mapped_column(Boolean, default=False)
    #: Raised on password change, reset, role or area change and deactivation. Every
    #: session carries it, so all older sessions stop working at once.
    session_version: Mapped[int] = mapped_column(Integer, default=1)
    #: Two-step sign-in (authenticator app). Secrets are encrypted; recovery codes are hashed.
    totp_secret_encrypted: Mapped[str | None] = mapped_column(Text, nullable=True)
    totp_pending_encrypted: Mapped[str | None] = mapped_column(Text, nullable=True)
    totp_enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    #: The last code's time step: a code is accepted once only.
    totp_last_step: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    recovery_codes: Mapped[list[Any] | None] = mapped_column(JSON, nullable=True)
    #: Mobile for camera alerts, encrypted; only the last 4 digits are ever shown.
    phone_encrypted: Mapped[str | None] = mapped_column(Text, nullable=True)
    phone_hint: Mapped[str | None] = mapped_column(String(16), nullable=True)
    #: Gets a WhatsApp/SMS when a camera in their area stops sending video.
    camera_alerts: Mapped[bool] = mapped_column(Boolean, default=False)
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_by_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("officers.id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
