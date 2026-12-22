from __future__ import annotations

import uuid

from sqlalchemy import Float, String, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class PatrolSite(Base):
    """A place a mobile camera (police vehicle, body camera, tripod) can be posted.
    The daily plan picks among these at random, weighted by risk, so riders cannot
    learn where enforcement will be."""

    __tablename__ = "patrol_sites"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(120))
    jurisdiction_path: Mapped[str] = mapped_column(String(64), index=True)
    lat: Mapped[float | None] = mapped_column(Float, nullable=True)
    lon: Mapped[float | None] = mapped_column(Float, nullable=True)
    #: Relative risk: crash deaths (IRAD) and complaints. 1 = ordinary, 3 = black spot.
    weight: Mapped[float] = mapped_column(Float, default=1.0)
    note: Mapped[str] = mapped_column(String(200), default="")
