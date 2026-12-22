import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String, Uuid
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
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_by_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("officers.id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
