"""Live product metrics and recorded benchmark results."""

from __future__ import annotations

import json
import statistics
from collections import Counter
from datetime import datetime
from functools import lru_cache
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from aftermath import access
from aftermath.db.models import (
    AnalysisRun,
    ChangeAnalysis,
    Investigation,
    InvestigationFinding,
    TestRecommendation,
)
from aftermath.db.session import get_db

router = APIRouter(prefix="/api", tags=["metrics"])

BENCHMARKS = Path(__file__).resolve().parents[2] / "data" / "benchmarks.json"
WINDOW = 500  # most recent rows per kind


@lru_cache(maxsize=1)
def load_benchmarks() -> dict[str, Any]:
    try:
        return json.loads(BENCHMARKS.read_text())
    except (OSError, ValueError):
        return {}


def _ms(start: datetime | None, end: datetime | None) -> int | None:
    if start is None or end is None:
        return None
    return int((end - start).total_seconds() * 1000)


def _summary(statuses: list[str], durations: list[int | None]) -> dict[str, Any]:
    counts = Counter(statuses)
    finished = counts.get("done", 0) + counts.get("failed", 0)
    values = sorted(d for d in durations if d is not None)
    return {
        "total": len(statuses),
        "by_status": dict(counts),
        "failure_rate": round(counts.get("failed", 0) / finished, 3) if finished else None,
        "median_ms": int(statistics.median(values)) if values else None,
        "p90_ms": values[min(len(values) - 1, int(len(values) * 0.9))] if values else None,
    }


@router.get("/metrics")
def metrics(db: Session = Depends(get_db)) -> dict[str, Any]:
    scans = db.execute(
        select(AnalysisRun.status, AnalysisRun.started_at, AnalysisRun.completed_at)
        .where(access.repo_filter(AnalysisRun.repository_id))
        .order_by(AnalysisRun.id.desc())
        .limit(WINDOW)
    ).all()
    analyses = db.execute(
        select(ChangeAnalysis.status, ChangeAnalysis.duration_ms)
        .where(access.repo_filter(ChangeAnalysis.repository_id))
        .order_by(ChangeAnalysis.id.desc())
        .limit(WINDOW)
    ).all()
    invs = db.execute(
        select(
            Investigation.status,
            Investigation.duration_ms,
            Investigation.cost_usd,
            Investigation.provider,
            Investigation.input_tokens,
            Investigation.output_tokens,
        )
        .where(access.repo_filter(Investigation.repository_id))
        .order_by(Investigation.id.desc())
        .limit(WINDOW)
    ).all()
    done = [i for i in invs if i.status == "done"]
    costs = sorted(i.cost_usd or 0.0 for i in done)
    investigations = _summary([i.status for i in invs], [i.duration_ms for i in done])
    investigations.update(
        cost_usd=round(sum(costs), 4),
        median_cost_usd=round(statistics.median(costs), 4) if costs else None,
        tokens=sum((i.input_tokens or 0) + (i.output_tokens or 0) for i in invs),
        by_provider=dict(Counter(i.provider or "unknown" for i in invs)),
    )

    generated = db.execute(
        select(TestRecommendation.status, TestRecommendation.results)
        .join(ChangeAnalysis, ChangeAnalysis.id == TestRecommendation.analysis_id)
        .where(
            TestRecommendation.kind == "generated",
            access.repo_filter(ChangeAnalysis.repository_id),
        )
    ).all()
    verdicts = Counter(
        (r.results or {}).get("verdict") for r in generated if (r.results or {}).get("verdict")
    )
    ran = sum(verdicts.values())
    green_on_base = verdicts.get("catches", 0) + verdicts.get("guards", 0)

    reviews = Counter(
        v
        for (v,) in db.execute(
            select(InvestigationFinding.human_verdict)
            .join(Investigation, Investigation.id == InvestigationFinding.investigation_id)
            .where(
                InvestigationFinding.human_verdict.is_not(None),
                access.repo_filter(Investigation.repository_id),
            )
        ).all()
    )
    reviewed = sum(reviews.values())

    return {
        "scans": _summary(
            [s.status for s in scans], [_ms(s.started_at, s.completed_at) for s in scans]
        ),
        "analyses": _summary([a.status for a in analyses], [a.duration_ms for a in analyses]),
        "investigations": investigations,
        "generated_tests": {
            "total": len(generated),
            "by_status": dict(Counter(r.status for r in generated)),
            "verdicts": dict(verdicts),
            "ran": ran,
            "green_on_base_rate": round(green_on_base / ran, 3) if ran else None,
            "catches_rate": round(verdicts.get("catches", 0) / ran, 3) if ran else None,
        },
        "human_review": {
            "reviewed": reviewed,
            "confirmed": reviews.get("confirmed", 0),
            "rejected": reviews.get("rejected", 0),
            "mistake_rate": round(reviews.get("rejected", 0) / reviewed, 3) if reviewed else None,
        },
        "benchmarks": load_benchmarks(),
        "window": WINDOW,
    }
