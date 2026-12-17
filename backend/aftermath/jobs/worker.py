"""arq worker process: ``python -m aftermath.jobs.worker``."""

from __future__ import annotations

import asyncio
from typing import Any

from arq import run_worker
from arq.connections import RedisSettings

from aftermath.agents.pipeline import run_investigation
from aftermath.config import get_settings
from aftermath.impact.engine import run_analysis
from aftermath.ingest.scanner import run_scan
from aftermath.jobs.owner import run_as_owner
from aftermath.sandbox.runner import run_test


async def scan_repository(ctx: dict[str, Any], run_id: int) -> None:
    # The scan is blocking (git + DB); keep the event loop free for other jobs.
    await asyncio.to_thread(run_as_owner, "scan", run_scan, run_id)


async def analyze_change(ctx: dict[str, Any], analysis_id: int) -> None:
    await asyncio.to_thread(run_as_owner, "analysis", run_analysis, analysis_id)


async def investigate_change(ctx: dict[str, Any], investigation_id: int) -> None:
    await asyncio.to_thread(run_as_owner, "investigation", run_investigation, investigation_id)


async def run_generated_test(ctx: dict[str, Any], test_id: int) -> None:
    await asyncio.to_thread(run_as_owner, "test", run_test, test_id)


class WorkerSettings:
    functions = [scan_repository, analyze_change, investigate_change, run_generated_test]
    redis_settings = RedisSettings.from_dsn(get_settings().redis_url)
    max_jobs = 4
    job_timeout = 60 * 30


def main() -> None:
    from aftermath.telemetry import setup_logging, setup_tracing

    setup_logging(get_settings().log_format)
    setup_tracing(get_settings().otel_endpoint, "aftermath-worker")
    run_worker(WorkerSettings)  # type: ignore[arg-type]


if __name__ == "__main__":
    main()
