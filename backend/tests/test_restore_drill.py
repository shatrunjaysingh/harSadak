"""The restore check passes on a whole copy and fails on a damaged one; health reads the drill."""

from __future__ import annotations

import json
import os
from datetime import UTC, datetime, timedelta
from pathlib import Path

from app.config import settings
from app.db import SessionLocal
from app.services import server_health
from scripts.verify_restore import verify

DB = os.environ["DATABASE_URL"]


async def test_verify_passes_on_the_whole_copy_and_names_missing_or_changed_files(client, world, tmp_path):
    from tests.conftest import ingest

    await ingest(client, world["cam1"], track="dr1", seed=601)
    whole = await verify(DB, settings.evidence_dir, DB)
    assert whole["audit"]["ok"] and whole["matches_live"] and whole["evidence"]["checked"] >= 1
    assert whole["ok"], whole["problems"]

    empty = await verify(DB, tmp_path / "nothing", DB)
    assert not empty["ok"] and empty["evidence"]["missing"] == whole["evidence"]["checked"]

    # One evidence file changed in the copy.
    copy = tmp_path / "copy"
    for f in Path(settings.evidence_dir).rglob("*"):
        if f.is_file():
            t = copy / f.relative_to(settings.evidence_dir)
            t.parent.mkdir(parents=True, exist_ok=True)
            t.write_bytes(f.read_bytes())
    victim = next(f for f in copy.rglob("*") if f.is_file())
    victim.chmod(0o644)
    victim.write_bytes(b"not the evidence")
    bad = await verify(DB, copy, DB)
    assert not bad["ok"] and bad["evidence"]["changed"] == 1


async def test_health_wants_a_passed_drill_within_35_days(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "backup_dir", tmp_path)
    now = datetime.now(UTC)
    async with SessionLocal() as db:
        assert (await server_health.checks(db, now, {}))["restore"][0] is False  # never practised
        f = tmp_path / "last-drill.json"
        f.write_text(json.dumps({"at": (now - timedelta(days=3)).isoformat(), "ok": True, "folder": "x", "detail": {}}))
        assert (await server_health.checks(db, now, {}))["restore"][0] is True
        f.write_text(json.dumps({"at": (now - timedelta(days=40)).isoformat(), "ok": True, "folder": "x", "detail": {}}))
        assert (await server_health.checks(db, now, {}))["restore"][0] is False
        f.write_text(json.dumps({"at": now.isoformat(), "ok": False, "folder": "x", "detail": "restore failed"}))
        ok, why = (await server_health.checks(db, now, {}))["restore"]
        assert ok is False and "failed" in why
