"""The background jobs, as their own service: python -m app.worker

    silent cameras   live.watch_silence       a camera that stops sending is alerted
    messages         messages.run_forever     the outbox to Indicus (SMS / WhatsApp)
    server health    server_health            disk, backup, restore drill, sending, audit chain ...
    retention        retention.run_forever    daily: rewards first, then the retention rules

In development they run inside the API (RUN_BACKGROUND_JOBS, default true). On a server
the traffic-worker service runs them and the API sets RUN_BACKGROUND_JOBS=false, so a
slow job never takes CPU from officers' screens or camera uploads, and the API can be
restarted without stopping message delivery. Exactly one worker may run: the jobs
assume they are alone (two would send the same alert twice).
"""

from __future__ import annotations

import asyncio
import logging
import signal

from app.config import settings
from app.core import crypto


def jobs() -> list:
    from app.db import SessionLocal
    from app.services import live, messages, retention, server_health

    return [live.watch_silence(SessionLocal), messages.run_forever(SessionLocal),
            server_health.run_forever(SessionLocal), retention.run_forever(SessionLocal)]


async def main() -> None:
    crypto.check_key()
    if settings.run_background_jobs and settings.environment != "development":
        raise SystemExit("RUN_BACKGROUND_JOBS is true: the API is already running the jobs. Set it false in "
                         "/etc/traffic/api.env for the API, or do not start the worker.")
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGTERM, signal.SIGINT):
        loop.add_signal_handler(sig, stop.set)
    tasks = [asyncio.create_task(j) for j in jobs()]
    logging.getLogger(__name__).warning("worker running %d jobs", len(tasks))
    await stop.wait()
    for t in tasks:
        t.cancel()
    await asyncio.gather(*tasks, return_exceptions=True)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    asyncio.run(main())
