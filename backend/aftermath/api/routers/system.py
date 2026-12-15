"""Health, overview metrics, audit log, settings and GitHub repo picker."""

from __future__ import annotations

from typing import Any

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from aftermath import __version__
from aftermath.api.schemas import AuditOut, Overview, RunOut
from aftermath.config import get_settings
from aftermath.db.models import AnalysisRun, AuditEvent, File, Repository
from aftermath.db.session import get_db
from aftermath.ingest.filters import GENERATED_PATTERNS, SECRET_PATTERNS, VENDOR_DIRS

router = APIRouter(prefix="/api", tags=["system"])


@router.get("/health")
def health(db: Session = Depends(get_db)) -> dict[str, Any]:
    try:
        db.execute(text("SELECT 1"))
        db_ok = True
    except Exception:  # noqa: BLE001
        db_ok = False
    return {
        "status": "nominal" if db_ok else "degraded",
        "database": db_ok,
        "job_backend": get_settings().job_backend,
        "version": __version__,
    }


@router.get("/overview", response_model=Overview)
def overview(db: Session = Depends(get_db)) -> Overview:
    repos = db.scalars(select(Repository)).all()
    latest = [r.latest_revision_id for r in repos if r.latest_revision_id]
    files_indexed = 0
    if latest:
        files_indexed = (
            db.scalar(
                select(func.count(File.id)).where(
                    File.revision_id.in_(latest), File.excluded_reason.is_(None)
                )
            )
            or 0
        )
    languages = {
        lang["name"]
        for r in repos
        for lang in (r.stats or {}).get("languages", [])
        if lang.get("is_code")
    }
    active = (
        db.scalar(
            select(func.count(AnalysisRun.id)).where(AnalysisRun.status.in_(["queued", "running"]))
        )
        or 0
    )
    recent = db.scalars(select(AnalysisRun).order_by(AnalysisRun.id.desc()).limit(8)).all()
    return Overview(
        repositories=len(repos),
        ready=sum(1 for r in repos if r.status == "ready"),
        files_indexed=files_indexed,
        loc=sum((r.stats or {}).get("loc", 0) for r in repos),
        languages=len(languages),
        active_runs=active,
        recent_runs=[RunOut.model_validate(r) for r in recent],
    )


@router.get("/audit", response_model=list[AuditOut])
def audit_log(
    db: Session = Depends(get_db),
    limit: int = Query(100, ge=1, le=500),
    action: str | None = None,
) -> list[AuditOut]:
    q = select(AuditEvent).order_by(AuditEvent.id.desc()).limit(limit)
    if action:
        q = q.where(AuditEvent.action.startswith(action))
    return [AuditOut.model_validate(e) for e in db.scalars(q).all()]


# What the analyzer understands, per language (Settings → Language support).
LANGUAGE_SUPPORT = [
    {
        "language": "Python",
        "extensions": [".py", ".pyi"],
        "parser": "Python ast",
        "features": [
            "symbols", "imports and re-exports", "calls", "inheritance",
            "pytest fixtures", "decorator registration", "change impact",
        ],
    },
    {
        "language": "TypeScript",
        "extensions": [".ts", ".tsx", ".mts", ".cts"],
        "parser": "tree-sitter",
        "features": [
            "symbols", "imports, re-exports and barrels", "tsconfig paths", "calls",
            "inheritance", "JSX components", "change impact",
        ],
    },
    {
        "language": "JavaScript",
        "extensions": [".js", ".jsx", ".mjs", ".cjs"],
        "parser": "tree-sitter",
        "features": [
            "symbols", "ES modules and require()", "calls", "inheritance",
            "JSX components", "change impact",
        ],
    },
]  # fmt: skip


@router.get("/settings")
def settings_view() -> dict[str, Any]:
    s = get_settings()
    return {
        "allowed_git_hosts": s.allowed_git_hosts,
        "allow_local_repos": s.allow_local_repos,
        "github_token_configured": bool(s.github_token),
        "job_backend": s.job_backend,
        "clone_depth": s.clone_depth,
        "max_file_bytes": s.max_file_bytes,
        "max_files": s.max_files,
        "languages": LANGUAGE_SUPPORT,
        "exclusions": {
            "secret_patterns": SECRET_PATTERNS,
            "vendored_dirs": sorted(VENDOR_DIRS),
            "generated_patterns": GENERATED_PATTERNS,
        },
    }


@router.get("/github/repos")
def github_repos(q: str | None = None) -> dict[str, Any]:
    """Repositories visible to the configured GitHub token (for the connect picker)."""
    token = get_settings().github_token
    if not token:
        return {"configured": False, "repositories": []}
    try:
        resp = httpx.get(
            "https://api.github.com/user/repos",
            params={"per_page": 100, "sort": "updated", "affiliation": "owner,collaborator"},
            headers={
                "Authorization": f"Bearer {token}",
                "Accept": "application/vnd.github+json",
                "X-GitHub-Api-Version": "2022-11-28",
            },
            timeout=15,
        )
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=502, detail="GitHub is unreachable") from exc
    if resp.status_code != 200:
        raise HTTPException(status_code=502, detail=f"GitHub returned {resp.status_code}")
    repos = [
        {
            "full_name": r["full_name"],
            "private": r["private"],
            "default_branch": r.get("default_branch"),
            "description": r.get("description"),
            "language": r.get("language"),
            "updated_at": r.get("updated_at"),
            "url": r["html_url"],
        }
        for r in resp.json()
    ]
    if q:
        repos = [r for r in repos if q.lower() in r["full_name"].lower()]
    return {"configured": True, "repositories": repos}
