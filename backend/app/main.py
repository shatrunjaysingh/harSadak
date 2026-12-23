"""The traffic enforcement API.

Officers use it through the web app (session cookie). The vision service uses only
POST /api/v1/ingest/detections (bearer token). Nothing here lets the vision service, a
schedule or any other caller approve a case.
"""

from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from app.api.v1 import (
    audit_log,
    auth,
    cameras,
    cases,
    evidence,
    fleet,
    helpline,
    ingest,
    officers,
    owners,
    patrol,
    reference,
    reports,
    results,
)
from app.api.v1 import settings as settings_routes
from app.config import settings
from app.core import crypto
from app.services.cases import CaseError
from app.services.evidence_store import EvidenceErased


@asynccontextmanager
async def lifespan(_: FastAPI):
    crypto.check_key()  # no key outside development: refuse to start
    if settings.environment != "development":
        weak = [name for name, value, default in (
            ("SESSION_SECRET", settings.session_secret, "dev-only-change-me"),
            ("INGEST_TOKEN", settings.ingest_token, "dev-ingest-token"),
        ) if value == default or len(value) < 32]
        if weak or not settings.cookie_secure:
            raise RuntimeError(f"Refusing to start: set strong {', '.join(weak) or 'values'} and COOKIE_SECURE=true.")
    import asyncio

    from app.db import SessionLocal
    from app.services import live, messages

    watch = asyncio.create_task(live.watch_silence(SessionLocal))
    sender = asyncio.create_task(messages.run_forever(SessionLocal))
    from app.services import retention, server_health

    health = asyncio.create_task(server_health.run_forever(SessionLocal))
    keeper = asyncio.create_task(retention.run_forever(SessionLocal))
    yield
    for t in (watch, sender, health, keeper):
        t.cancel()


app = FastAPI(title=settings.product_name, version="0.1.0", lifespan=lifespan,
              docs_url="/api/docs" if settings.environment == "development" else None, redoc_url=None,
              openapi_url="/api/openapi.json" if settings.environment == "development" else None)

for module in (auth, ingest, cases, evidence, reference, results, reports, patrol, officers, settings_routes, audit_log,
               owners, cameras, fleet, helpline):
    app.include_router(module.router, prefix=settings.api_v1_prefix)
app.include_router(reports.public, prefix=settings.api_v1_prefix)
app.include_router(owners.public, prefix=settings.api_v1_prefix)


@app.exception_handler(CaseError)
async def _case_error(_: Request, exc: CaseError) -> JSONResponse:
    return JSONResponse({"detail": str(exc)}, status_code=409)


@app.exception_handler(EvidenceErased)
async def _erased(_: Request, exc: EvidenceErased) -> JSONResponse:
    return JSONResponse({"detail": str(exc)}, status_code=410)


@app.middleware("http")
async def _headers(request: Request, call_next):
    response = await call_next(request)
    # Responses can hold plates, evidence and officer names: never cache them anywhere.
    if request.url.path.startswith("/api/"):
        response.headers.setdefault("Cache-Control", "no-store")
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "no-referrer"
    return response


@app.get("/api/health")
async def health() -> dict[str, object]:
    from app.services.indicus_client import connected

    return {"ok": True, "demo_mode": settings.demo_mode, "indicus_connected": connected()}
