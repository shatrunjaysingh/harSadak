from datetime import datetime

from datetime import date

from sqlalchemy import Date, DateTime, String
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, utcnow


class Jurisdiction(Base):
    """State → district → zone. `path` is the id: "JH", "JH/RNC", "JH/RNC/Z1"."""

    __tablename__ = "jurisdictions"

    path: Mapped[str] = mapped_column(String(64), primary_key=True)
    name: Mapped[str] = mapped_column(String(128))
    level: Mapped[str] = mapped_column(String(16))  # state · district · zone
    #: For measuring results honestly: "pilot" areas get enforcement from
    #: `programme_start`; "control" areas are similar places that do not, for comparison.
    programme: Mapped[str] = mapped_column(String(8), default="none")  # pilot · control · none
    programme_start: Mapped[date | None] = mapped_column(Date, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
