"""Tests run against a real Postgres database, `traffic_test` (created once with
`createdb traffic_test`), rebuilt at the start of every run."""

from __future__ import annotations

import io
import os
import tempfile
import uuid

os.environ["DATABASE_URL"] = os.environ.get("TEST_DATABASE_URL", "postgresql+asyncpg://localhost:5432/traffic_test")
os.environ["EVIDENCE_DIR"] = tempfile.mkdtemp(prefix="evidence-test-")
os.environ["INGEST_TOKEN"] = "test-ingest-token"
os.environ["ENVIRONMENT"] = "development"
os.environ["SESSION_SECRET"] = "test-session-secret-that-is-long-enough-0123"

import pytest  # noqa: E402
import pytest_asyncio  # noqa: E402
from httpx import ASGITransport, AsyncClient  # noqa: E402
from PIL import Image  # noqa: E402
from sqlalchemy import text  # noqa: E402

from app.api.v1 import auth as auth_routes  # noqa: E402
from app.core.security import hash_password  # noqa: E402
from app.db import SessionLocal, engine  # noqa: E402
from app.main import app  # noqa: E402
from app.models import Base, Camera, Jurisdiction, Officer  # noqa: E402

PASSWORD = "test-password-1"
INGEST = {"Authorization": "Bearer test-ingest-token"}


@pytest_asyncio.fixture(scope="session", autouse=True)
async def schema():
    async with engine.begin() as conn:
        await conn.execute(text("DROP SCHEMA public CASCADE"))
        await conn.execute(text("CREATE SCHEMA public"))
        await conn.run_sync(Base.metadata.create_all)
        await conn.execute(text(
            "CREATE FUNCTION audit_append_only() RETURNS trigger AS $$ BEGIN "
            "RAISE EXCEPTION 'audit_entries is append-only'; END; $$ LANGUAGE plpgsql"))
        await conn.execute(text(
            "CREATE TRIGGER audit_entries_append_only BEFORE UPDATE OR DELETE OR TRUNCATE ON audit_entries "
            "FOR EACH STATEMENT EXECUTE FUNCTION audit_append_only()"))
    yield
    await engine.dispose()


@pytest.fixture(autouse=True)
def _reset_login_limits():
    auth_routes.reset_for_tests()


@pytest_asyncio.fixture
async def client():
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        yield c


@pytest_asyncio.fixture
async def world():
    """A fresh state with two zones in one district, a camera in each, and officers."""
    s = uuid.uuid4().hex[:6].upper()
    st, dist = f"S{s}", f"S{s}/D1"
    z1, z2 = f"{dist}/Z1", f"{dist}/Z2"
    async with SessionLocal() as db:
        for path, level in ((st, "state"), (dist, "district"), (z1, "zone"), (z2, "zone")):
            db.add(Jurisdiction(path=path, name=path, level=level))
        lanes = [{"polygon": [[0, 0], [640, 0], [640, 480], [0, 480]], "direction": [0, 1]}]
        db.add(Camera(id=f"CAM-{s}-1", name="cam 1", place="Zone 1 place", jurisdiction_path=z1, lanes=lanes))
        db.add(Camera(id=f"CAM-{s}-2", name="cam 2", place="Zone 2 place", jurisdiction_path=z2, lanes=lanes))
        people = {}
        for key, role, path in (("z1", "reviewer", z1), ("z2", "reviewer", z2), ("sup", "supervisor", dist),
                                ("admin", "state_admin", st), ("dadmin", "admin", dist), ("z1b", "reviewer", z1),
                                ("auditor", "auditor", dist)):
            o = Officer(username=f"{key}.{s.lower()}", full_name=f"Officer {key}", designation="SI",
                        badge_no=f"B-{key}", role=role, jurisdiction_path=path,
                        password_hash=hash_password(PASSWORD))
            db.add(o)
            people[key] = o
        await db.commit()
    return {"s": s, "z1": z1, "z2": z2, "dist": dist, "cam1": f"CAM-{s}-1", "cam2": f"CAM-{s}-2",
            "users": {k: v.username for k, v in people.items()}}


def jpeg(seed: int = 0) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (640, 480), ((seed * 37) % 255, 90, 120)).save(buf, "JPEG")
    return buf.getvalue()


async def ingest(client: AsyncClient, camera: str, *, track: str = "t1", video: str = "v1.mp4", seed: int = 0,
                 violation: str = "triple_riding", conf: float = 0.91, extra: dict | None = None) -> dict:
    import json

    meta = {"camera_id": camera, "observed_at": "2026-12-22T10:00:00+05:30", "violation": violation,
            "confidence": conf, "track_id": track, "source_video": video, "frame_index": 10,
            "boxes": [{"label": "motorcycle", "box": [100, 100, 300, 400], "score": 0.9}],
            "model_versions": {"detector": "test"}, "extra": extra or {}}
    r = await client.post("/api/v1/ingest/detections", data={"meta": json.dumps(meta)},
                          files={"frame": ("f.jpg", jpeg(seed), "image/jpeg")}, headers=INGEST)
    assert r.status_code == 201, r.text
    return r.json()


async def login(client: AsyncClient, username: str) -> None:
    client.cookies.clear()
    r = await client.post("/api/v1/auth/login", json={"username": username, "password": PASSWORD})
    assert r.status_code == 200, r.text
