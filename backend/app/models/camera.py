from datetime import datetime
from typing import Any

import uuid

from sqlalchemy import JSON, DateTime, Float, ForeignKey, String, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, utcnow


class Camera(Base):
    __tablename__ = "cameras"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)  # e.g. RNC-KANTATOLI-01
    name: Mapped[str] = mapped_column(String(128))
    place: Mapped[str] = mapped_column(String(256))
    #: The surveyed position (services/location.py): set by an officer at the camera,
    #: never guessed. Mobile devices have none: each frame carries its own GPS.
    lat: Mapped[float | None] = mapped_column(Float, nullable=True)
    lon: Mapped[float | None] = mapped_column(Float, nullable=True)
    road: Mapped[str | None] = mapped_column(String(200), nullable=True)
    #: Which way it looks, degrees from north.
    heading_deg: Mapped[float | None] = mapped_column(Float, nullable=True)
    location_accuracy_m: Mapped[float | None] = mapped_column(Float, nullable=True)
    location_note: Mapped[str | None] = mapped_column(String(300), nullable=True)
    surveyed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    surveyed_by_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("officers.id"), nullable=True)
    #: The zone the camera is in, e.g. "JH/RNC/Z1".
    jurisdiction_path: Mapped[str] = mapped_column(String(64), index=True)
    #: What kind of device: fixed (pole camera) · cctv (city or Smart City feed) · vehicle (dashcam on a
    #: police vehicle or bus) · bodycam · drone · toll (NHAI) · citizen (phone app: warnings only, never a
    #: challan) · demo (footage we filmed ourselves; never a real challan).
    kind: Mapped[str] = mapped_column(String(16), default="demo")
    #: CMVR Rule 167A device approval reference, when the state gives one.
    device_approval_ref: Mapped[str | None] = mapped_column(String(128), nullable=True)
    #: Lanes for wrong-side checks, in image pixels: [{"polygon": [[x, y], …], "direction": [dx, dy]}]
    lanes: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
