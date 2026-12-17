"""Analysis runs and their live progress stream (Server-Sent Events)."""

from __future__ import annotations

import asyncio
import json

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from aftermath import access
from aftermath.api.schemas import RunOut
from aftermath.db.models import AnalysisRun, Repository
from aftermath.db.session import get_db, session_scope

router = APIRouter(prefix="/api/runs", tags=["runs"])

TERMINAL = {"done", "failed"}


def _visible(run_id: int) -> bool:
    with session_scope() as s:
        run = s.get(AnalysisRun, run_id)
        return run is not None and access.can_see(s.get(Repository, run.repository_id))


def _snapshot(run_id: int) -> dict | None:
    with session_scope() as s:
        run = s.get(AnalysisRun, run_id)
        return RunOut.model_validate(run).model_dump(mode="json") if run else None


@router.get("/{run_id}", response_model=RunOut)
def get_run(run_id: int, db: Session = Depends(get_db)) -> RunOut:
    run = db.get(AnalysisRun, run_id)
    if run is None or not access.can_see(db.get(Repository, run.repository_id)):
        raise HTTPException(status_code=404, detail="Run not found")
    return RunOut.model_validate(run)


@router.get("/{run_id}/events")
async def run_events(run_id: int, request: Request, interval: float = 0.4) -> StreamingResponse:
    if not await asyncio.to_thread(_visible, run_id):
        raise HTTPException(status_code=404, detail="Run not found")

    async def stream():
        last: str | None = None
        idle = 0.0
        while True:
            if await request.is_disconnected():
                return
            snap = await asyncio.to_thread(_snapshot, run_id)
            if snap is None:
                yield "event: end\ndata: {}\n\n"
                return
            payload = json.dumps(snap)
            if payload != last:
                last, idle = payload, 0.0
                yield f"event: progress\ndata: {payload}\n\n"
            if snap["status"] in TERMINAL:
                yield f"event: end\ndata: {payload}\n\n"
                return
            idle += interval
            if idle >= 15:
                idle = 0.0
                yield ": keep-alive\n\n"
            await asyncio.sleep(max(0.1, min(interval, 2.0)))

    headers = {"Cache-Control": "no-cache", "X-Accel-Buffering": "no"}
    return StreamingResponse(stream(), media_type="text/event-stream", headers=headers)
