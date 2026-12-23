"""Settings, read from the environment or backend/.env (same convention as Indicus)."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # --- Core ---
    #: The product's name, shown in the UI and on documents. Kept in one place
    #: because the name is provisional.
    product_name: str = "HarSadak"
    #: For the privacy notice (/privacy): the department that decides why and how this
    #: data is used (the Data Fiduciary under the DPDP Act), and its grievance officer.
    privacy_fiduciary: str = ""
    privacy_grievance_officer: str = ""
    privacy_grievance_email: str = ""
    privacy_grievance_phone: str = ""
    privacy_notice_updated: str = "2026-12-23"
    environment: str = "development"
    api_v1_prefix: str = "/api/v1"
    #: Where the public pages are (owner portal, citizen reports): put in messages.
    public_web_url: str = "http://localhost:5174"
    #: This API's own address as Indicus reaches it (for the helpline bot). https outside development.
    public_api_url: str = "http://localhost:8010"

    # --- Datastores ---
    database_url: str = "postgresql+asyncpg://localhost:5432/traffic"
    #: Connections to the database. The load test (scripts/load_test.py) ran out at 5 + 10.
    db_pool_size: int = 10
    db_max_overflow: int = 20
    #: Camera detections handled at once. More wait up to INGEST_WAIT_S, then get 503 and
    #: the camera sends again later: officers' screens always keep connections.
    ingest_concurrency: int = 8
    #: The background jobs (app/worker.py) inside the API process. On a server they run as
    #: their own service (traffic-worker) and the API sets this false.
    run_background_jobs: bool = True
    ingest_wait_s: float = 2.0
    #: Evidence files, named by their SHA-256. Write-once.
    evidence_dir: Path = Path("var/evidence")
    #: The latest still of each camera (faces blurred), for drawing lanes. Replaced, not kept.
    snapshot_dir: Path = Path("var/snapshots")
    #: Where deploy/backup.sh writes; it leaves last-ok.json there when a backup finishes.
    #: Unset in development: the backup check is then skipped.
    backup_dir: Path | None = None
    #: Alert when the evidence disk has less than this free (or under 10%).
    disk_min_free_gb: int = 20

    # --- Personal data ---
    #: Encrypts owner names, addresses and phone numbers at rest. Required outside
    #: development: the app refuses to start without it (see core/crypto.py).
    pii_encryption_key: str = ""

    # --- Officer sessions ---
    #: Signs session cookies. Must be a long random value outside development.
    session_secret: str = "dev-only-change-me"
    session_hours: int = 10
    session_cookie: str = "session"
    #: Signed out after this many minutes without any request (and the screen warns first).
    idle_minutes: int = 15
    #: Raw live GPS from patrol vehicles; each case keeps its own copy of the position it used.
    gps_keep_days: int = 30
    #: Between the password and the two-step code: a short-lived cookie, nothing else.
    two_step_cookie: str = "two_step"
    two_step_minutes: int = 5
    #: Secure flag on the cookie: on behind HTTPS, off for local http.
    cookie_secure: bool = False

    # --- Vision service ---
    #: The vision service sends detections with this bearer token.
    ingest_token: str = "dev-ingest-token"
    #: YuNet face model, used to blur faces in citizen uploads before they are stored.
    face_model_path: Path = Path(__file__).resolve().parents[2] / "vision" / "models" / "face_detection_yunet_2023mar.onnx"
    #: Citizen uploads per address per hour.
    report_limit_per_hour: int = 5

    # --- Indicus (language work: notices, appeals, certificates, helpline) ---
    #: Empty base URL means Indicus is not connected; fixed templates are used.
    indicus_base_url: str = ""
    indicus_api_key: str = ""
    indicus_workspace_id: str = ""
    indicus_api_prefix: str = "/api/v1"
    indicus_notice_agent_id: str = ""

    #: Phase 0 makes demonstration documents only; every challan PDF says so.
    demo_mode: bool = True
    #: Print the Santali (Ol Chiki) owner's notice. Only once services/notice.SANTALI has
    #: been written and checked by a Santali speaker.
    notice_santali: bool = False


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
