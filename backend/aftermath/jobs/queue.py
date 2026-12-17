"""Job dispatch.

* ``inline`` — a small thread pool inside the API process (local dev, tests).
* ``arq``    — jobs go to Redis and the separate worker process
               (``python -m aftermath.jobs.worker``).
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable
from concurrent.futures import Future, ThreadPoolExecutor

from aftermath.agents.pipeline import run_investigation
from aftermath.config import get_settings
from aftermath.impact.engine import run_analysis
from aftermath.ingest.scanner import run_scan
from aftermath.jobs.owner import run_as_owner
from aftermath.sandbox.runner import run_test

log = logging.getLogger(__name__)

_pool: ThreadPoolExecutor | None = None
_inflight: list[Future] = []


def _inline_pool() -> ThreadPoolExecutor:
    global _pool
    if _pool is None:
        _pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="aftermath-job")
    return _pool


async def _arq_enqueue(function: str, *args: object) -> None:
    from arq import create_pool
    from arq.connections import RedisSettings

    redis = await create_pool(RedisSettings.from_dsn(get_settings().redis_url))
    try:
        await redis.enqueue_job(function, *args)
    finally:
        await redis.aclose()


def _enqueue(arq_function: str, inline: Callable[[int], None], job_id: int, kind: str) -> None:
    if get_settings().job_backend == "arq":
        asyncio.run(_arq_enqueue(arq_function, job_id))
        return
    fut = _inline_pool().submit(run_as_owner, kind, inline, job_id)
    _inflight.append(fut)
    _inflight[:] = [f for f in _inflight if not f.done()]


def enqueue_scan(run_id: int) -> None:
    _enqueue("scan_repository", run_scan, run_id, "scan")


def enqueue_analysis(analysis_id: int) -> None:
    _enqueue("analyze_change", run_analysis, analysis_id, "analysis")


def enqueue_investigation(investigation_id: int) -> None:
    _enqueue("investigate_change", run_investigation, investigation_id, "investigation")


def enqueue_test_run(test_id: int) -> None:
    _enqueue("run_generated_test", run_test, test_id, "test")


def wait_for_inline_jobs(timeout: float = 120) -> None:
    """Block until queued inline jobs finish (tests)."""
    for fut in list(_inflight):
        fut.result(timeout=timeout)
