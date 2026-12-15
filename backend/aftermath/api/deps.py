"""Shared helpers for routers."""

from __future__ import annotations

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from aftermath.api.schemas import AnalysisBrief, RepoOut, RevisionOut, RunOut
from aftermath.db.models import AnalysisRun, ChangeAnalysis, Repository, Revision

ACTOR = "local-user"  # replaced by the signed-in GitHub user once auth lands (Phase 5)


def get_repo_or_404(db: Session, repo_id: int) -> Repository:
    repo = db.get(Repository, repo_id)
    if repo is None:
        raise HTTPException(status_code=404, detail="Repository not found")
    return repo


def latest_runs(db: Session, repo_ids: list[int]) -> dict[int, AnalysisRun]:
    if not repo_ids:
        return {}
    sub = (
        select(func.max(AnalysisRun.id))
        .where(AnalysisRun.repository_id.in_(repo_ids))
        .group_by(AnalysisRun.repository_id)
    )
    runs = db.scalars(select(AnalysisRun).where(AnalysisRun.id.in_(sub))).all()
    return {r.repository_id: r for r in runs}


def repo_out(db: Session, repo: Repository, run: AnalysisRun | None = None) -> RepoOut:
    out = RepoOut.model_validate(repo)
    if repo.latest_revision_id:
        rev = db.get(Revision, repo.latest_revision_id)
        out.latest_revision = RevisionOut.model_validate(rev) if rev else None
    if run is None:
        run = latest_runs(db, [repo.id]).get(repo.id)
    out.latest_run = RunOut.model_validate(run) if run else None
    latest = db.scalar(
        select(ChangeAnalysis)
        .where(ChangeAnalysis.repository_id == repo.id, ChangeAnalysis.status == "done")
        .order_by(ChangeAnalysis.id.desc())
        .limit(1)
    )
    out.latest_analysis = AnalysisBrief.model_validate(latest) if latest else None
    return out
