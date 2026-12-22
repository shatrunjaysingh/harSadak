from datetime import datetime

from sqlalchemy import DateTime, String
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, utcnow


class Jurisdiction(Base):
    """State → district → zone. `path` is the id: "JH", "JH/RNC", "JH/RNC/Z1"."""

    __tablename__ = "jurisdictions"

    path: Mapped[str] = mapped_column(String(64), primary_key=True)
    name: Mapped[str] = mapped_column(String(128))
    level: Mapped[str] = mapped_column(String(16))  # state · district · zone
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
