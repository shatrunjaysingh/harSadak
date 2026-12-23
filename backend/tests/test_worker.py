"""The background jobs run in exactly one place."""

from __future__ import annotations

import pytest

from app import worker
from app.config import settings


async def test_worker_refuses_to_run_when_the_api_also_runs_the_jobs(monkeypatch):
    monkeypatch.setattr(worker.crypto, "check_key", lambda: None)
    monkeypatch.setattr(settings, "environment", "production")
    monkeypatch.setattr(settings, "run_background_jobs", True)
    with pytest.raises(SystemExit, match="RUN_BACKGROUND_JOBS"):
        await worker.main()


def test_the_worker_has_the_four_jobs():
    jobs = worker.jobs()
    try:
        assert [j.__qualname__ for j in jobs] == ["watch_silence", "run_forever", "run_forever", "run_forever"]
    finally:
        for j in jobs:
            j.close()
