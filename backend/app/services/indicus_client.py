"""Client for Indicus, the agent platform used for language work.

This application calls Indicus with its own service key; officers never log in to
Indicus. Indicus runs each agent on whichever model its workspace is set to use.

Endpoints (Indicus backend, app/api/v1/runs.py):
  POST {prefix}/agents/{agent_id}/runs   {"input": str, "payload": {...}} → RunOut (202)
  GET  {prefix}/runs/{run_id}                                            → RunOut
  POST {prefix}/doc-engine/extract  (multipart file, doc_type, ref)      → the read
  POST {prefix}/doc-engine/types    {key, label, fields, instructions}   → the type
The Document Extraction Engine is what the Indicus invoice bot reads with: it shows
the model the image itself and returns each field with a confidence.
Headers: Authorization: Bearer <api key>, X-Workspace-Id: <workspace uuid>.

Nothing an agent returns is final: drafts are shown to an officer, and challans are
approved only in this application.
"""

from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass
from typing import Any

import httpx

from app.config import Settings, settings

DONE = {"completed", "failed", "cancelled", "error"}


class IndicusNotConfigured(RuntimeError):
    pass


@dataclass
class RunResult:
    run_id: str
    status: str
    output_text: str
    error: dict[str, Any] | None


def connected(s: Settings = settings) -> bool:
    return bool(s.indicus_base_url and s.indicus_api_key and s.indicus_workspace_id)


class IndicusClient:
    def __init__(self, s: Settings = settings, http: httpx.AsyncClient | None = None) -> None:
        if not connected(s):
            raise IndicusNotConfigured("Indicus is not connected (set INDICUS_* settings).")
        self.http = http or httpx.AsyncClient(
            base_url=s.indicus_base_url.rstrip("/") + s.indicus_api_prefix,
            headers={"Authorization": f"Bearer {s.indicus_api_key}", "X-Workspace-Id": s.indicus_workspace_id},
            timeout=30,
        )

    async def extract(self, doc_type: str, filename: str, data: bytes, content_type: str, ref: str = "") -> dict:
        r = await self.http.post("/doc-engine/extract", data={"doc_type": doc_type, "ref": ref},
                                 files={"file": (filename, data, content_type)}, timeout=90)
        r.raise_for_status()
        return r.json()

    async def forensic_check(self, filename: str, data: bytes, content_type: str) -> dict:
        """Indicus Forensic AI: detectors only, no model is called."""
        r = await self.http.post("/forensics/check", files={"file": (filename, data, content_type)}, timeout=60)
        r.raise_for_status()
        return r.json()

    async def doc_type_exists(self, key: str) -> bool:
        r = await self.http.get("/doc-engine/types")
        r.raise_for_status()
        return any(t.get("key") == key for t in r.json().get("types", []))

    async def save_doc_type(self, body: dict[str, Any]) -> None:
        r = await self.http.put(f"/doc-engine/types/{body['key']}", json=body)
        if r.status_code == 404:  # not there yet
            r = await self.http.post("/doc-engine/types", json=body)
        r.raise_for_status()

    async def run_agent(self, agent_id: str, text: str, payload: dict[str, Any] | None = None, *,
                        wait_s: float = 120) -> RunResult:
        r = await self.http.post(f"/agents/{agent_id}/runs", json={"input": text, "payload": payload or {}})
        r.raise_for_status()
        run = r.json()
        deadline, delay = time.monotonic() + wait_s, 1.0
        while run.get("status") not in DONE:
            if time.monotonic() > deadline:
                raise TimeoutError(f"Indicus run {run['id']} did not finish in {wait_s:.0f}s")
            await asyncio.sleep(delay)
            delay = min(delay * 1.5, 5.0)
            r = await self.http.get(f"/runs/{run['id']}")
            r.raise_for_status()
            run = r.json()
        return RunResult(run["id"], run["status"], run.get("output_text") or "", run.get("error"))
