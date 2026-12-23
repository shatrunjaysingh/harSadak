import uuid
from datetime import date, datetime
from typing import Any

from sqlalchemy import JSON, BigInteger, Boolean, Date, DateTime, Float, ForeignKey, String, Text, Uuid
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
    #: Rule 167A approval certificates are renewed every year: no challan from a frame
    #: taken after this date.
    device_approval_expires: Mapped[date | None] = mapped_column(Date, nullable=True)
    #: The live stream address, password included, encrypted. Never sent to a browser.
    stream_encrypted: Mapped[str | None] = mapped_column(Text, nullable=True)
    #: The camera manager runs it only when enabled.
    enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    #: stream (live from the network) or depot (files copied when the vehicle or body camera docks).
    ingest: Mapped[str] = mapped_column(String(8), default="stream")
    #: A camera on one of our patrol vehicles, and where on it: front · rear · left · right.
    vehicle_id: Mapped[str | None] = mapped_column(ForeignKey("vehicles.id"), nullable=True)
    mount: Mapped[str | None] = mapped_column(String(16), nullable=True)
    #: Lanes for wrong-side checks, as fractions of the picture's width and height (0–1), so they
    #: hold at any resolution: [{"polygon": [[x, y], …], "direction": [dx, dy]}]. The direction is
    #: the way traffic is allowed to move in that lane, in picture coordinates (y grows downwards).
    lanes: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)
    lanes_by_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    lanes_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    #: Junction markings, as fractions of the picture: stop line and the way traffic
    #: crosses it, the signal lamp's box, no-parking zones and their time limit.
    zones: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    #: The latest still (faces blurred), drawn on to set the lanes: from the camera software or uploaded.
    snapshot_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    snapshot_source: Mapped[str | None] = mapped_column(String(12), nullable=True)  # camera · upload
    #: The latest heartbeat from the camera software: backlog, clock offset, errors.
    health: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Vehicle(Base):
    """A patrol vehicle carrying cameras: the police's, or our own once the state has
    authorised it under Rule 167A ("dashboard camera … fitted on vehicles authorised by
    the State"). All its cameras share its GPS."""

    __tablename__ = "vehicles"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)  # e.g. JSR-PV-01
    registration: Mapped[str] = mapped_column(String(16))
    name: Mapped[str] = mapped_column(String(120))
    #: Its home area: it is planned and seen there.
    jurisdiction_path: Mapped[str] = mapped_column(String(64), index=True)
    #: own (ours, under the state's authorisation) or police.
    operator: Mapped[str] = mapped_column(String(16), default="own")
    #: The state's order authorising this vehicle to carry enforcement cameras, and until when.
    authorisation_ref: Mapped[str | None] = mapped_column(String(160), nullable=True)
    authorisation_expires: Mapped[date | None] = mapped_column(Date, nullable=True)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Shift(Base):
    """One officer's duty: in a vehicle or on foot with a body camera. The phone's clock
    is checked against the server's at the start."""

    __tablename__ = "shifts"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    officer_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("officers.id"))
    vehicle_id: Mapped[str | None] = mapped_column(ForeignKey("vehicles.id"), nullable=True)
    jurisdiction_path: Mapped[str] = mapped_column(String(64), index=True)
    #: The day's random assignment it was started against (area, window), if any.
    assignment: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    phone_clock_offset_ms: Mapped[float | None] = mapped_column(Float, nullable=True)
    bodycam_id: Mapped[str | None] = mapped_column(String(64), nullable=True)


class ShiftMark(Base):
    """"I saw one here": tapped by the officer on duty. The record of what a person saw,
    against which the cameras' findings are measured; never evidence by itself."""

    __tablename__ = "shift_marks"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    shift_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("shifts.id"), index=True)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    violation: Mapped[str] = mapped_column(String(24))
    lat: Mapped[float | None] = mapped_column(Float, nullable=True)
    lon: Mapped[float | None] = mapped_column(Float, nullable=True)
    note: Mapped[str | None] = mapped_column(String(200), nullable=True)


class ClockCheck(Base):
    """A camera's clock measured against standard time. For cameras that record to a
    memory card (body cameras, dashcams copied at the depot), whose clocks drift: the
    camera films the signed time code on the duty phone, and the vision service reads
    it from the video. The offset is applied to that camera's files until the next check."""

    __tablename__ = "clock_checks"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    camera_id: Mapped[str] = mapped_column(ForeignKey("cameras.id"), index=True)
    shift_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("shifts.id"), nullable=True)
    method: Mapped[str] = mapped_column(String(16))  # time_code
    #: camera − standard time, in milliseconds.
    offset_ms: Mapped[float] = mapped_column(Float)
    standard_time: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    camera_time: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    source_file: Mapped[str | None] = mapped_column(String(200), nullable=True)
    checked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class GpsFix(Base):
    """A live GPS reading: from a patrol vehicle (shared by all its cameras) or a single
    mobile camera's own device."""

    __tablename__ = "gps_fixes"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    camera_id: Mapped[str | None] = mapped_column(ForeignKey("cameras.id"), nullable=True)
    vehicle_id: Mapped[str | None] = mapped_column(ForeignKey("vehicles.id"), nullable=True)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    lat: Mapped[float] = mapped_column(Float)
    lon: Mapped[float] = mapped_column(Float)
    accuracy_m: Mapped[float | None] = mapped_column(Float, nullable=True)
    speed_kmh: Mapped[float | None] = mapped_column(Float, nullable=True)
    heading_deg: Mapped[float | None] = mapped_column(Float, nullable=True)
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    sent_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
