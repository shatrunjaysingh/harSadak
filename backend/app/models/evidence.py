import uuid
from datetime import datetime

from sqlalchemy import DateTime, Integer, String, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, utcnow


class EvidenceFile(Base):
    """A stored file, identified by its SHA-256 (see services/evidence_store.py)."""

    __tablename__ = "evidence_files"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    sha256: Mapped[str] = mapped_column(String(64), unique=True)
    kind: Mapped[str] = mapped_column(String(16))  # frame · clip · plate_crop · challan_pdf
    mime: Mapped[str] = mapped_column(String(64))
    size: Mapped[int] = mapped_column(Integer)
    path: Mapped[str] = mapped_column(String(512))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    #: The file was deleted under the retention rules; the row and its hash stay, so the
    #: audit log still says what existed.
    erased_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
