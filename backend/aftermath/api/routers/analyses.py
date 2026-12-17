"""Change analysis endpoints (Phase 3): start an analysis, read its impact, list refs and PRs."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from aftermath import access
from aftermath.api.deps import ACTOR, get_analysis_or_404, get_repo_or_404
from aftermath.api.schemas import (
    AnalysisBrief,
    AnalysisCreate,
    AnalysisDetail,
    ChangedSymbolOut,
    FindingOut,
    TestOut,
)
from aftermath.config import get_settings
from aftermath.db import audit
from aftermath.db.models import (
    ChangeAnalysis,
    ChangedSymbol,
    ImpactFinding,
    Repository,
    TestRecommendation,
)
from aftermath.db.session import get_db
from aftermath.impact.diff import DiffError, parse_unified
from aftermath.ingest import git
from aftermath.jobs.queue import enqueue_analysis

router = APIRouter(tags=["analyses"])

ACTIVE = ("queued", "running")


def _brief(a: ChangeAnalysis, name: str | None = None) -> AnalysisBrief:
    out = AnalysisBrief.model_validate(a)
    out.repository_name = name
    return out


def _get(db: Session, analysis_id: int) -> ChangeAnalysis:
    return get_analysis_or_404(db, analysis_id)


@router.post(
    "/api/repos/{repo_id}/analyses",
    response_model=AnalysisBrief,
    status_code=status.HTTP_202_ACCEPTED,
)
def create_analysis(repo_id: int, body: AnalysisCreate, db: Session = Depends(get_db)):
    repo = get_repo_or_404(db, repo_id)
    if not repo.latest_revision_id:
        raise HTTPException(status_code=409, detail="Scan the repository before analysing changes")
    who = access.current()
    cap = get_settings().public_analyses_per_day
    if not who.is_admin and cap:
        since = datetime.now(UTC) - timedelta(days=1)
        today = db.scalar(
            select(func.count())
            .select_from(ChangeAnalysis)
            .join(Repository, Repository.id == ChangeAnalysis.repository_id)
            .where(Repository.owner_id == who.user_id, ChangeAnalysis.created_at >= since)
        )
        if today >= cap:
            raise HTTPException(
                status_code=429,
                detail=f"Each account can run {cap} change analyses a day on this server. "
                "Try again tomorrow.",
            )
    a = ChangeAnalysis(repository_id=repo.id, kind=body.kind, title=body.title)
    if body.kind == "commit":
        if not body.commit:
            raise HTTPException(status_code=422, detail="Give a commit sha")
        a.head_ref = body.commit.strip()
    elif body.kind == "compare":
        if not body.head:
            raise HTTPException(status_code=422, detail="Give the head branch or commit")
        a.base_ref = (body.base or repo.default_branch or "main").strip()
        a.head_ref = body.head.strip()
    elif body.kind == "pr":
        if not body.pr:
            raise HTTPException(status_code=422, detail="Give a pull request number")
        a.pr_number = body.pr
    else:
        if not body.diff or not body.diff.strip():
            raise HTTPException(status_code=422, detail="Paste a unified diff")
        try:
            parse_unified(body.diff)
        except DiffError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        a.diff_text = body.diff
    db.add(a)
    db.flush()
    audit.record(
        db, "change.analysis.requested", repo.full_name, actor=ACTOR, analysis_id=a.id, kind=a.kind
    )
    db.commit()
    enqueue_analysis(a.id)
    db.refresh(a)
    return _brief(a, repo.full_name)


@router.get("/api/repos/{repo_id}/analyses", response_model=list[AnalysisBrief])
def list_repo_analyses(
    repo_id: int, limit: int = Query(30, ge=1, le=200), db: Session = Depends(get_db)
):
    repo = get_repo_or_404(db, repo_id)
    rows = db.scalars(
        select(ChangeAnalysis)
        .where(ChangeAnalysis.repository_id == repo_id)
        .order_by(ChangeAnalysis.id.desc())
        .limit(limit)
    ).all()
    return [_brief(a, repo.full_name) for a in rows]


@router.get("/api/analyses", response_model=list[AnalysisBrief])
def recent_analyses(limit: int = Query(10, ge=1, le=100), db: Session = Depends(get_db)):
    rows = db.execute(
        select(ChangeAnalysis, Repository)
        .join(Repository, Repository.id == ChangeAnalysis.repository_id)
        .where(access.repo_filter(ChangeAnalysis.repository_id))
        .order_by(ChangeAnalysis.id.desc())
        .limit(limit)
    ).all()
    return [_brief(a, r.full_name) for a, r in rows]


@router.get("/api/analyses/{analysis_id}", response_model=AnalysisDetail)
def get_analysis(analysis_id: int, db: Session = Depends(get_db)):
    a = _get(db, analysis_id)
    repo = db.get(Repository, a.repository_id)
    out = AnalysisDetail.model_validate(a)
    out.repository_name = repo.full_name if repo else None
    if a.status == "done":
        out.changed_symbols = [
            ChangedSymbolOut.model_validate(c)
            for c in db.scalars(
                select(ChangedSymbol)
                .where(ChangedSymbol.analysis_id == a.id)
                .order_by(ChangedSymbol.path, ChangedSymbol.id)
            )
        ]
        out.findings = [
            FindingOut.model_validate(f)
            for f in db.scalars(
                select(ImpactFinding)
                .where(ImpactFinding.analysis_id == a.id)
                .order_by(ImpactFinding.depth, ImpactFinding.confirmed.desc(), ImpactFinding.path)
            )
        ]
        out.tests = [
            TestOut.model_validate(t)
            for t in db.scalars(
                select(TestRecommendation)
                .where(
                    TestRecommendation.analysis_id == a.id,
                    TestRecommendation.kind == "existing",
                )
                .order_by(TestRecommendation.rank)
            )
        ]
    return out


@router.get("/api/analyses/{analysis_id}/diff")
def get_diff(analysis_id: int, db: Session = Depends(get_db)) -> dict[str, Any]:
    a = _get(db, analysis_id)
    if a.status != "done" or not a.diff_text:
        return {"files": [], "truncated": a.diff_truncated}
    try:
        files = parse_unified(a.diff_text)
    except DiffError:
        files = []
    hidden = {
        f["path"]: f.get("note") for f in a.files if f.get("note", "") and "secret" in f["note"]
    }
    return {
        "truncated": a.diff_truncated,
        "files": [
            {
                "path": f.path,
                "old_path": f.old_path,
                "status": f.status,
                "binary": f.binary,
                "hidden": hidden.get(f.path),
                "hunks": [
                    {
                        "old_start": h.old_start,
                        "old_len": h.old_len,
                        "new_start": h.new_start,
                        "new_len": h.new_len,
                        "section": h.section,
                        "lines": h.lines,
                    }
                    for h in f.hunks
                ],
            }
            for f in files
        ],
    }


@router.get("/api/analyses/{analysis_id}/cone")
def get_cone(analysis_id: int, db: Session = Depends(get_db)) -> dict[str, Any]:
    a = _get(db, analysis_id)
    findings = db.execute(
        select(
            ImpactFinding.path, ImpactFinding.depth, ImpactFinding.confirmed, ImpactFinding.is_test
        ).where(ImpactFinding.analysis_id == a.id)
    ).all()
    return {
        "analysis_id": a.id,
        "repository_id": a.repository_id,
        "title": a.title,
        "risk_level": a.risk_level,
        "seeds": sorted({p for f in a.files for p in (f["path"], f.get("old_path")) if p}),
        "affected": [
            {"path": p, "depth": d, "confirmed": c, "is_test": t} for p, d, c, t in findings
        ],
    }


@router.delete("/api/analyses/{analysis_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_analysis(analysis_id: int, db: Session = Depends(get_db)) -> None:
    a = _get(db, analysis_id)
    if a.status in ACTIVE:
        raise HTTPException(status_code=409, detail="The analysis is still running")
    db.delete(a)
    audit.record(db, "change.analysis.deleted", None, actor=ACTOR, analysis_id=analysis_id)
    db.commit()


@router.get("/api/repos/{repo_id}/branches")
def branches(repo_id: int, db: Session = Depends(get_db)) -> dict[str, Any]:
    repo = get_repo_or_404(db, repo_id)
    settings = get_settings()
    names: list[str] = []
    try:
        out = git.run_git(
            ["ls-remote", "--heads", repo.url],
            timeout=30,
            extra=git._auth_args(
                repo.url, settings.github_token if access.owner_is_admin(db, repo) else None
            ),
        )
        names = sorted(
            line.split("refs/heads/", 1)[1] for line in out.splitlines() if "refs/heads/" in line
        )
    except git.GitError:
        pass
    return {"default": repo.default_branch, "branches": names[:500]}


@router.get("/api/repos/{repo_id}/pulls")
def pulls(repo_id: int, db: Session = Depends(get_db)) -> dict[str, Any]:
    repo = get_repo_or_404(db, repo_id)
    if repo.provider != "github":
        return {"available": False, "pulls": []}
    from aftermath.ingest.scanner import clone_token

    # The App's token, else the server's token: only for the owner's own repositories.
    token = (
        clone_token(repo.installation_id, get_settings())
        if access.owner_is_admin(db, repo)
        else None
    )
    headers = {"Accept": "application/vnd.github+json", "User-Agent": "aftermath"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    try:
        r = httpx.get(
            f"https://api.github.com/repos/{repo.owner}/{repo.name}/pulls",
            params={"state": "open", "per_page": 30, "sort": "updated", "direction": "desc"},
            headers=headers,
            timeout=15,
        )
    except httpx.HTTPError:
        return {"available": False, "pulls": []}
    if r.status_code != 200:
        return {"available": False, "pulls": []}
    # Aftermath's latest analysis of each pull request, for status chips.
    latest: dict[int, AnalysisBrief] = {}
    for a in db.scalars(
        select(ChangeAnalysis)
        .where(ChangeAnalysis.repository_id == repo.id, ChangeAnalysis.kind == "pr")
        .order_by(ChangeAnalysis.id.desc())
        .limit(500)
    ):
        latest.setdefault(a.pr_number, _brief(a))
    return {
        "available": True,
        "pulls": [
            {
                "number": p["number"],
                "title": p["title"],
                "author": (p.get("user") or {}).get("login"),
                "head": p["head"]["ref"],
                "base": p["base"]["ref"],
                "updated_at": p["updated_at"],
                "draft": p.get("draft", False),
                "analysis": latest[p["number"]].model_dump(mode="json")
                if p["number"] in latest
                else None,
            }
            for p in r.json()
        ],
    }
