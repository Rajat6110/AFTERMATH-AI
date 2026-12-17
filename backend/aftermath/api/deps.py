"""Shared helpers for routers."""

from __future__ import annotations

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from aftermath import access
from aftermath.api.schemas import AnalysisBrief, RepoOut, RevisionOut, RunOut
from aftermath.db.models import (
    AnalysisRun,
    ChangeAnalysis,
    Investigation,
    Repository,
    Revision,
    TestRecommendation,
)

ACTOR = "local-user"  # the audit log records the signed-in person in its place


def get_repo_or_404(db: Session, repo_id: int) -> Repository:
    """The repository, if the person asking may see it. Someone else's answers 404."""
    repo = db.get(Repository, repo_id)
    if repo is None or not access.can_see(repo):
        raise HTTPException(status_code=404, detail="Repository not found")
    return repo


def _visible(db: Session, repository_id: int) -> bool:
    repo = db.get(Repository, repository_id)
    return repo is not None and access.can_see(repo)


def get_analysis_or_404(db: Session, analysis_id: int) -> ChangeAnalysis:
    a = db.get(ChangeAnalysis, analysis_id)
    if a is None or not _visible(db, a.repository_id):
        raise HTTPException(status_code=404, detail="Analysis not found")
    return a


def get_investigation_or_404(db: Session, inv_id: int) -> Investigation:
    inv = db.get(Investigation, inv_id)
    if inv is None or not _visible(db, inv.repository_id):
        raise HTTPException(status_code=404, detail="Investigation not found")
    return inv


def get_test_or_404(db: Session, test_id: int) -> TestRecommendation:
    t = db.get(TestRecommendation, test_id)
    if t is None:
        raise HTTPException(status_code=404, detail="Test not found")
    a = db.get(ChangeAnalysis, t.analysis_id)
    if a is None or not _visible(db, a.repository_id):
        raise HTTPException(status_code=404, detail="Test not found")
    return t


def require_admin() -> access.Principal:
    who = access.current()
    if not who.is_admin:
        raise HTTPException(status_code=403, detail="Only the owner of this server can do that")
    return who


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
