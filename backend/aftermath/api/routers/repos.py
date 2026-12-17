"""Repository endpoints: connect, list, scan, tree, file content, commits."""

from __future__ import annotations

import shutil

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from aftermath import access
from aftermath.api.deps import ACTOR, get_repo_or_404, latest_runs, repo_out
from aftermath.api.schemas import (
    CommitOut,
    FileContent,
    FileOut,
    RepoCreate,
    RepoCreated,
    RepoOut,
    RevisionOut,
    RunOut,
    TreeOut,
)
from aftermath.config import get_settings
from aftermath.db import audit
from aftermath.db.models import AnalysisRun, File, Repository, Revision
from aftermath.db.session import get_db
from aftermath.ingest import git
from aftermath.ingest.filters import is_secret_path
from aftermath.ingest.scanner import ensure_clone, repo_path
from aftermath.ingest.urls import InvalidRepoUrl, parse_repo_url
from aftermath.jobs.queue import enqueue_scan

router = APIRouter(prefix="/api/repos", tags=["repositories"])

MAX_CONTENT_BYTES = 512_000


def public_github_size_kb(owner: str, name: str) -> int | None:
    """GitHub's size for a public repository; -1 when GitHub says it does not exist (or is
    private); None when GitHub could not be asked."""
    try:
        r = httpx.get(
            f"https://api.github.com/repos/{owner}/{name}",
            headers={"Accept": "application/vnd.github+json", "User-Agent": "aftermath"},
            timeout=8,
        )
    except httpx.HTTPError:
        return None
    if r.status_code == 404:
        return -1
    if r.status_code != 200:
        return None
    return int(r.json().get("size") or 0)


def _start_scan(db: Session, repo: Repository) -> AnalysisRun:
    active = db.scalar(
        select(AnalysisRun).where(
            AnalysisRun.repository_id == repo.id,
            AnalysisRun.status.in_(["queued", "running"]),
        )
    )
    if active:
        return active
    if (
        repo.provider == "github"
        and repo.installation_id is None
        and access.owner_is_admin(db, repo)  # the App serves only the owner's repositories
    ):
        # With the GitHub App installed on the repository, private repositories clone too.
        from aftermath.github.client import find_installation

        repo.installation_id = find_installation(repo.owner, repo.name)
    run = AnalysisRun(repository_id=repo.id, kind="scan", message="Queued")
    db.add(run)
    audit.record(db, "repo.scan.requested", repo.full_name, actor=ACTOR)
    db.commit()
    enqueue_scan(run.id)
    return run


@router.get("", response_model=list[RepoOut])
def list_repos(db: Session = Depends(get_db)) -> list[RepoOut]:
    repos = db.scalars(
        select(Repository)
        .where(access.repo_filter(Repository.id))
        .order_by(Repository.created_at.desc())
    ).all()
    runs = latest_runs(db, [r.id for r in repos])
    return [repo_out(db, r, runs.get(r.id)) for r in repos]


@router.post("", response_model=RepoCreated, status_code=status.HTTP_201_CREATED)
def connect_repo(body: RepoCreate, db: Session = Depends(get_db)) -> RepoCreated:
    settings = get_settings()
    who = access.current()
    try:
        # Local paths reach the server's own disk: only its owner may connect them.
        local = settings.allow_local_repos and who.is_admin
        ref = parse_repo_url(body.url, settings.allowed_git_hosts, local)
    except InvalidRepoUrl as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    if db.scalar(
        select(Repository).where(Repository.url == ref.url, Repository.owner_id == who.user_id)
    ):
        raise HTTPException(status_code=409, detail=f"{ref.owner}/{ref.name} is already connected")
    if not who.is_admin:
        mine = db.scalar(
            select(func.count()).select_from(Repository).where(Repository.owner_id == who.user_id)
        )
        if mine >= settings.public_max_repos:
            raise HTTPException(
                status_code=403,
                detail=f"Each account can connect {settings.public_max_repos} repositories on "
                "this server. Remove one to connect another.",
            )
        if ref.provider == "github":
            size = public_github_size_kb(ref.owner, ref.name)
            if size == -1:
                raise HTTPException(
                    status_code=422,
                    detail=f"{ref.owner}/{ref.name} is not a public GitHub repository. "
                    "Accounts on this server can connect public repositories.",
                )
            if size is not None and size > settings.public_max_repo_mb * 1024:
                raise HTTPException(
                    status_code=413,
                    detail=f"{ref.owner}/{ref.name} is {size / 1024:.0f} MB. Accounts on this "
                    f"server can connect repositories up to {settings.public_max_repo_mb} MB.",
                )

    repo = Repository(
        owner_id=who.user_id,
        provider=ref.provider,
        owner=ref.owner,
        name=ref.name,
        url=ref.url,
        default_branch=body.branch,
        status="pending",
        stats={},
    )
    db.add(repo)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="Repository already connected") from exc
    audit.record(db, "repo.connected", repo.full_name, actor=ACTOR, url=ref.url)
    db.commit()
    run = _start_scan(db, repo)
    db.refresh(repo)
    return RepoCreated(repository=repo_out(db, repo, run), run=RunOut.model_validate(run))


@router.get("/{repo_id}", response_model=RepoOut)
def get_repo(repo_id: int, db: Session = Depends(get_db)) -> RepoOut:
    return repo_out(db, get_repo_or_404(db, repo_id))


@router.delete("/{repo_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_repo(repo_id: int, db: Session = Depends(get_db)) -> None:
    repo = get_repo_or_404(db, repo_id)
    settings = get_settings()
    name = repo.full_name
    repo.latest_revision_id = None
    db.flush()
    db.delete(repo)
    audit.record(db, "repo.deleted", name, actor=ACTOR)
    db.commit()
    path = repo_path(settings, repo_id).resolve()
    if path.is_relative_to(settings.repos_dir.resolve()) and path.exists():
        shutil.rmtree(path, ignore_errors=True)


@router.post("/{repo_id}/scan", response_model=RunOut, status_code=status.HTTP_202_ACCEPTED)
def rescan(repo_id: int, db: Session = Depends(get_db)) -> RunOut:
    run = _start_scan(db, get_repo_or_404(db, repo_id))
    return RunOut.model_validate(run)


@router.get("/{repo_id}/runs", response_model=list[RunOut])
def list_runs(repo_id: int, db: Session = Depends(get_db), limit: int = Query(20, le=100)):
    get_repo_or_404(db, repo_id)
    runs = db.scalars(
        select(AnalysisRun)
        .where(AnalysisRun.repository_id == repo_id)
        .order_by(AnalysisRun.id.desc())
        .limit(limit)
    ).all()
    return [RunOut.model_validate(r) for r in runs]


@router.get("/{repo_id}/tree", response_model=TreeOut)
def tree(repo_id: int, db: Session = Depends(get_db)) -> TreeOut:
    repo = get_repo_or_404(db, repo_id)
    if not repo.latest_revision_id:
        return TreeOut(revision=None, files=[])
    rev = db.get(Revision, repo.latest_revision_id)
    files = db.scalars(
        select(File).where(File.revision_id == repo.latest_revision_id).order_by(File.path)
    ).all()
    return TreeOut(
        revision=RevisionOut.model_validate(rev) if rev else None,
        files=[FileOut.model_validate(f) for f in files],
    )


@router.get("/{repo_id}/file", response_model=FileContent)
def file_content(
    repo_id: int, path: str = Query(..., max_length=2048), db: Session = Depends(get_db)
) -> FileContent:
    repo = get_repo_or_404(db, repo_id)
    if not repo.latest_revision_id:
        raise HTTPException(status_code=404, detail="Repository has not been scanned yet")
    f = db.scalar(
        select(File).where(File.revision_id == repo.latest_revision_id, File.path == path)
    )
    if f is None:
        raise HTTPException(status_code=404, detail="File not found")
    if f.excluded_reason or is_secret_path(f.path):
        raise HTTPException(
            status_code=403,
            detail=f"File is excluded from analysis ({f.excluded_reason or 'secret'})",
        )
    raw = git.read_blob(ensure_clone(get_settings(), repo.id), f.content_hash)
    truncated = len(raw) > MAX_CONTENT_BYTES
    return FileContent(
        path=f.path,
        language=f.language,
        loc=f.loc,
        size=f.size,
        content=raw[:MAX_CONTENT_BYTES].decode(errors="replace"),
        truncated=truncated,
    )


@router.get("/{repo_id}/commits", response_model=list[CommitOut])
def commits(
    repo_id: int, limit: int = Query(30, ge=1, le=100), db: Session = Depends(get_db)
) -> list[CommitOut]:
    repo = get_repo_or_404(db, repo_id)
    if repo.latest_revision_id is None:
        return []
    try:
        path = ensure_clone(get_settings(), repo.id)
        history = git.log(path, "HEAD", limit=limit)
    except git.GitError:
        return []
    return [CommitOut(**c.__dict__) for c in history]
