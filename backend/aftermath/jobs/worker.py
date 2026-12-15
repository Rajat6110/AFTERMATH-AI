"""arq worker process: ``python -m aftermath.jobs.worker``."""

from __future__ import annotations

import asyncio
import logging
from typing import Any

from arq import run_worker
from arq.connections import RedisSettings

from aftermath.config import get_settings
from aftermath.impact.engine import run_analysis
from aftermath.ingest.scanner import run_scan


async def scan_repository(ctx: dict[str, Any], run_id: int) -> None:
    # The scan is blocking (git + DB); keep the event loop free for other jobs.
    await asyncio.to_thread(run_scan, run_id)


async def analyze_change(ctx: dict[str, Any], analysis_id: int) -> None:
    await asyncio.to_thread(run_analysis, analysis_id)


class WorkerSettings:
    functions = [scan_repository, analyze_change]
    redis_settings = RedisSettings.from_dsn(get_settings().redis_url)
    max_jobs = 4
    job_timeout = 60 * 30


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    run_worker(WorkerSettings)  # type: ignore[arg-type]


if __name__ == "__main__":
    main()
