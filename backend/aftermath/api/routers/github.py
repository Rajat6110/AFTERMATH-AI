"""GitHub integration (Phase 5): the App webhook, per-repository policy, review comment drafts."""

from __future__ import annotations

import json
import secrets
from typing import Any, Literal
from urllib.parse import urlparse

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import JSONResponse, RedirectResponse
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from aftermath import access
from aftermath.api.deps import ACTOR, get_investigation_or_404, get_repo_or_404, require_admin
from aftermath.config import get_settings
from aftermath.db import audit
from aftermath.db.models import (
    ChangeAnalysis,
    GitHubCheck,
    Repository,
    ReviewDraft,
    User,
)
from aftermath.db.session import get_db
from aftermath.github import client, drafts, stored
from aftermath.github.checks import DEFAULT_POLICY, policy
from aftermath.github.client import app_configured, verify_signature
from aftermath.jobs.queue import enqueue_analysis, enqueue_scan

router = APIRouter(tags=["github"])

PR_ACTIONS = {"opened", "synchronize", "reopened", "ready_for_review"}


# ── status and policy ───────────────────────────────────────────────────────────────────────


@router.get("/api/github/status")
def github_status() -> dict[str, Any]:
    s = get_settings()
    configured = app_configured(s)
    slug = s.github_app_slug
    if not access.current().is_admin:
        # Other accounts learn only whether the server's App exists, nothing about its setup.
        return {
            "app_configured": configured,
            "app_source": None,
            "app_slug": None,
            "app_url": None,
            "install_url": None,
            "webhook_secret_configured": False,
            "token_configured": False,
            "oauth_configured": bool(s.github_oauth_client_id and s.github_oauth_client_secret),
            "allowed_github_users": [],
            "webhook_url": None,
            "public_url": s.public_url,
            "admin": False,
        }
    return {
        "admin": True,
        "app_configured": configured,
        "app_source": stored.source(s),
        "app_slug": slug,
        "app_url": f"{s.github_url}/apps/{slug}" if slug else None,
        "install_url": f"{s.github_url}/apps/{slug}/installations/new" if slug else None,
        "webhook_secret_configured": bool(s.github_webhook_secret),
        "token_configured": bool(s.github_token),
        "oauth_configured": bool(s.github_oauth_client_id and s.github_oauth_client_secret),
        "allowed_github_users": [u.strip() for u in s.allowed_github_users.split(",") if u.strip()],
        "webhook_url": f"{s.public_url.rstrip('/')}/api/github/webhook",
        "public_url": s.public_url,
    }


# ── creating the GitHub App from the UI (GitHub's manifest flow) ────────────────────────────

STATE_COOKIE = "aftermath_github_state"


def manifest(name: str) -> dict[str, Any]:
    """Everything GitHub needs to create the App, pointed at this deployment."""
    base = get_settings().public_url.rstrip("/")
    return {
        "name": name,
        "url": base,
        "description": "Aftermath: the blast radius of every pull request.",
        "hook_attributes": {"url": f"{base}/api/github/webhook", "active": True},
        "redirect_url": f"{base}/api/github/manifest/callback",
        "callback_urls": [f"{base}/api/auth/github/callback"],
        "setup_url": f"{base}/settings?github=installed",
        "public": False,
        "default_permissions": {
            "metadata": "read",
            "contents": "read",
            "pull_requests": "write",
            "checks": "write",
        },
        "default_events": ["pull_request", "push"],
    }


@router.get("/api/github/manifest")
def github_manifest(org: str | None = Query(None, max_length=39, pattern=r"^[A-Za-z0-9-]+$")):
    """The form a browser posts to GitHub to create the App in one step."""
    require_admin()
    s = get_settings()
    if app_configured(s):
        raise HTTPException(status_code=409, detail="A GitHub App is already connected")
    host = urlparse(s.public_url).hostname or "aftermath"
    name = f"Aftermath {host.split('.')[0][:16]} {secrets.token_hex(2)}"[:34]
    state = secrets.token_urlsafe(24)
    target = (
        f"{s.github_url}/organizations/{org}/settings/apps/new"
        if org
        else f"{s.github_url}/settings/apps/new"
    )
    body = {
        "action": f"{target}?state={state}",
        "manifest": json.dumps(manifest(name)),
        "name": name,
    }
    response = JSONResponse(body)
    response.set_cookie(
        STATE_COOKIE,
        state,
        max_age=900,
        httponly=True,
        samesite="lax",
        secure=s.public_url.startswith("https://"),
        path="/api/github",
    )
    return response


@router.get("/api/github/manifest/callback")
def github_manifest_callback(
    request: Request,
    code: str = Query(..., max_length=100),
    state: str = Query(..., max_length=100),
    db: Session = Depends(get_db),
):
    """GitHub sends the browser back here with a one-time code for the new App's credentials."""
    require_admin()
    s = get_settings()
    expected = request.cookies.get(STATE_COOKIE)
    if not expected or not secrets.compare_digest(expected, state):
        raise HTTPException(
            status_code=400, detail="This GitHub App setup link expired; start again"
        )
    try:
        with httpx.Client(
            base_url=s.github_api_url, timeout=20, transport=client.TRANSPORT
        ) as http:
            r = http.post(
                f"/app-manifests/{code}/conversions",
                headers={"Accept": "application/vnd.github+json"},
            )
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=502, detail=f"GitHub is unreachable: {exc}") from exc
    if r.status_code != 201:
        raise HTTPException(status_code=502, detail=f"GitHub refused the App setup: {r.text[:200]}")
    app = r.json()
    owner = (app.get("owner") or {}).get("login")
    values = {
        "github_app_id": app.get("id"),
        "github_app_slug": app.get("slug"),
        "github_app_private_key": app.get("pem"),
        "github_webhook_secret": app.get("webhook_secret"),
        "github_oauth_client_id": app.get("client_id"),
        "github_oauth_client_secret": app.get("client_secret"),
    }
    # GitHub sign-in starts out limited to the account that created the App.
    if (
        owner
        and not s.allowed_github_users
        and (app.get("owner") or {}).get("type") != "Organization"
    ):
        values["allowed_github_users"] = owner
    stored.save(s, values)
    audit.record(
        db, "github.app.created", app.get("slug"), actor=ACTOR, app_id=app.get("id"), owner=owner
    )
    db.commit()
    response = RedirectResponse(
        f"{s.public_url.rstrip('/')}/settings?github=created#github", status_code=303
    )
    response.delete_cookie(STATE_COOKIE, path="/api/github")
    return response


@router.delete("/api/github/app")
def github_forget_app(db: Session = Depends(get_db)) -> dict[str, Any]:
    """Forget an App created from the UI. Delete it on GitHub too (its settings page)."""
    require_admin()
    s = get_settings()
    if stored.source(s) != "saved":
        raise HTTPException(
            status_code=409, detail="No GitHub App saved here (one set in the environment stays)"
        )
    slug = s.github_app_slug
    stored.clear(s)
    audit.record(db, "github.app.forgotten", slug, actor=ACTOR)
    db.commit()
    return github_status()


class PolicyIn(BaseModel):
    github_checks: bool | None = None
    review_comments: Literal["off", "approval"] | None = None
    fail_on_high: bool | None = None


@router.get("/api/repos/{repo_id}/github")
def repo_github(repo_id: int, db: Session = Depends(get_db)) -> dict[str, Any]:
    repo = get_repo_or_404(db, repo_id)
    checks = db.execute(
        select(GitHubCheck.status, func.count())
        .where(GitHubCheck.repository_id == repo.id)
        .group_by(GitHubCheck.status)
    ).all()
    return {
        "provider": repo.provider,
        "installation_id": repo.installation_id,
        "policy": policy(repo),
        "checks": dict(checks),
    }


@router.patch("/api/repos/{repo_id}/github")
def update_repo_github(
    repo_id: int, body: PolicyIn, db: Session = Depends(get_db)
) -> dict[str, Any]:
    """A person decides which GitHub writes Aftermath may make for this repository."""
    repo = get_repo_or_404(db, repo_id)
    require_admin()
    if repo.provider != "github":
        raise HTTPException(status_code=409, detail="Only GitHub repositories have GitHub settings")
    changes = body.model_dump(exclude_none=True)
    repo.settings = {**DEFAULT_POLICY, **(repo.settings or {}), **changes}
    audit.record(db, "github.policy.changed", repo.full_name, actor=ACTOR, **changes)
    db.commit()
    return repo_github(repo_id, db)


# ── webhook ─────────────────────────────────────────────────────────────────────────────────


def _repo(db: Session, full_name: str) -> Repository | None:
    """The owner's copy of a repository: webhooks act only for the server's own accounts."""
    owner, _, name = full_name.partition("/")
    admins = select(User.id).where(User.is_admin.is_(True))
    return db.scalar(
        select(Repository)
        .where(
            Repository.provider == "github",
            func.lower(Repository.owner) == owner.lower(),
            func.lower(Repository.name) == name.lower(),
            (Repository.owner_id.is_(None)) | (Repository.owner_id.in_(admins)),
        )
        .order_by(Repository.id)
        .limit(1)
    )


@router.post("/api/github/webhook")
async def webhook(request: Request, db: Session = Depends(get_db)) -> dict[str, Any]:
    s = get_settings()
    stored.apply(s)
    secret = s.github_webhook_secret
    if not secret:
        raise HTTPException(
            status_code=503, detail="Webhooks are off: set AFTERMATH_GITHUB_WEBHOOK_SECRET"
        )
    body = await request.body()
    if not verify_signature(secret, body, request.headers.get("X-Hub-Signature-256")):
        raise HTTPException(status_code=401, detail="Bad signature")
    event = request.headers.get("X-GitHub-Event", "")
    delivery = request.headers.get("X-GitHub-Delivery")
    try:
        payload = json.loads(body)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="Body is not JSON") from exc
    action = payload.get("action")
    full = (payload.get("repository") or {}).get("full_name")
    audit.record(
        db,
        "github.webhook.received",
        full,
        actor="github",
        event=event,
        event_action=action,
        delivery=delivery,
    )

    result: dict[str, Any] = {"event": event, "handled": False}
    if event == "ping":
        result["handled"] = True
    elif event in ("installation", "installation_repositories"):
        result.update(_installation(db, payload))
    elif event == "pull_request" and action in PR_ACTIONS:
        result.update(_pull_request(db, payload))
    elif event == "push":
        result.update(_push(db, payload))
    else:
        result["reason"] = "event not used"
    db.commit()
    for analysis_id in result.pop("_enqueue_analysis", []):
        enqueue_analysis(analysis_id)
    if result.get("_enqueue_scan"):
        enqueue_scan(result.pop("_enqueue_scan"))
    return result


def _installation(db: Session, payload: dict[str, Any]) -> dict[str, Any]:
    inst = (payload.get("installation") or {}).get("id")
    action = payload.get("action")
    removed = action in ("deleted", "suspend") or payload.get("repositories_removed")
    names_added = [
        r["full_name"]
        for r in payload.get("repositories") or payload.get("repositories_added") or []
    ]
    names_removed = [r["full_name"] for r in payload.get("repositories_removed") or []]
    if action in ("deleted", "suspend"):
        names_removed += names_added
        names_added = []
    linked = []
    for full in names_added:
        repo = _repo(db, full)
        if repo is not None:
            repo.installation_id = inst
            linked.append(repo.full_name)
    for full in names_removed:
        repo = _repo(db, full)
        if repo is not None and (repo.installation_id == inst or removed):
            repo.installation_id = None
    return {"handled": True, "linked": linked}


def _pull_request(db: Session, payload: dict[str, Any]) -> dict[str, Any]:
    pr = payload.get("pull_request") or {}
    full = (payload.get("repository") or {}).get("full_name", "")
    repo = _repo(db, full)
    if repo is None:
        return {"reason": "repository not connected to Aftermath"}
    if not repo.latest_revision_id:
        return {"reason": "repository not scanned yet"}
    inst = (payload.get("installation") or {}).get("id")
    if inst and not repo.installation_id:
        repo.installation_id = inst
    a = ChangeAnalysis(
        repository_id=repo.id,
        kind="pr",
        pr_number=int(pr.get("number") or payload.get("number")),
        title=pr.get("title"),
        base_ref=(pr.get("base") or {}).get("ref"),
        head_ref=(pr.get("head") or {}).get("ref"),
    )
    db.add(a)
    db.flush()
    db.add(
        GitHubCheck(
            analysis_id=a.id,
            repository_id=repo.id,
            pr_number=a.pr_number,
            head_sha=(pr.get("head") or {}).get("sha") or "",
            status="queued" if policy(repo).get("github_checks") else "skipped",
        )
    )
    audit.record(
        db,
        "change.analysis.requested",
        repo.full_name,
        actor="github",
        analysis_id=a.id,
        pr=a.pr_number,
    )
    return {"handled": True, "analysis_id": a.id, "_enqueue_analysis": [a.id]}


def _push(db: Session, payload: dict[str, Any]) -> dict[str, Any]:
    repo = _repo(db, (payload.get("repository") or {}).get("full_name", ""))
    if repo is None:
        return {"reason": "repository not connected to Aftermath"}
    branch = (payload.get("ref") or "").removeprefix("refs/heads/")
    if branch != (repo.default_branch or (payload.get("repository") or {}).get("default_branch")):
        return {"reason": "not the default branch"}
    from aftermath.db.models import AnalysisRun

    if db.scalar(
        select(AnalysisRun.id).where(
            AnalysisRun.repository_id == repo.id, AnalysisRun.status.in_(("queued", "running"))
        )
    ):
        return {"reason": "a scan is already running"}
    run = AnalysisRun(repository_id=repo.id, kind="scan", message="Queued after a push")
    db.add(run)
    db.flush()
    audit.record(db, "repo.scan.requested", repo.full_name, actor="github", branch=branch)
    return {"handled": True, "run_id": run.id, "_enqueue_scan": run.id}


# ── review comment drafts ───────────────────────────────────────────────────────────────────


class DraftOut(BaseModel):
    model_config = {"from_attributes": True}
    id: int
    investigation_id: int
    finding_id: int | None
    path: str
    line: int
    body: str
    status: str
    url: str | None
    error: str | None


class DraftEdit(BaseModel):
    body: str = Field(..., min_length=1, max_length=20_000)


def _drafts(db: Session, inv_id: int) -> list[DraftOut]:
    rows = db.scalars(
        select(ReviewDraft)
        .where(ReviewDraft.investigation_id == inv_id)
        .order_by(ReviewDraft.path, ReviewDraft.line)
    ).all()
    return [DraftOut.model_validate(d) for d in rows]


def _draft(db: Session, draft_id: int) -> ReviewDraft:
    d = db.get(ReviewDraft, draft_id)
    if d is None:
        raise HTTPException(status_code=404, detail="Draft not found")
    get_investigation_or_404(db, d.investigation_id)  # 404 unless the person can see it
    return d


def _owners_repo(db: Session, repo_id: int) -> None:
    """Writing to GitHub goes through the owner's App, so only the owner's repositories may."""
    repo = db.get(Repository, repo_id)
    if repo is None or not access.owner_is_admin(db, repo):
        raise HTTPException(
            status_code=403,
            detail="Review comments are posted through the server owner's GitHub App, "
            "so they are available only on the owner's repositories",
        )


@router.get("/api/investigations/{inv_id}/review-drafts", response_model=list[DraftOut])
def list_drafts(inv_id: int, db: Session = Depends(get_db)) -> list[DraftOut]:
    get_investigation_or_404(db, inv_id)
    return _drafts(db, inv_id)


@router.post("/api/investigations/{inv_id}/review-drafts", response_model=list[DraftOut])
def make_drafts(inv_id: int, db: Session = Depends(get_db)) -> list[DraftOut]:
    """Draft line comments from the findings. Drafting writes nothing to GitHub."""
    _owners_repo(db, get_investigation_or_404(db, inv_id).repository_id)
    try:
        drafts.build_drafts(inv_id)
    except drafts.DraftError as exc:
        raise HTTPException(status_code=exc.status, detail=str(exc)) from exc
    db.expire_all()
    return _drafts(db, inv_id)


@router.patch("/api/review-drafts/{draft_id}", response_model=DraftOut)
def edit_draft(draft_id: int, body: DraftEdit, db: Session = Depends(get_db)) -> DraftOut:
    d = _draft(db, draft_id)
    if d.status == "posted":
        raise HTTPException(status_code=409, detail="Posted comments are edited on GitHub")
    d.body = body.body
    db.commit()
    return DraftOut.model_validate(d)


@router.post("/api/review-drafts/{draft_id}/post", response_model=DraftOut)
def approve_and_post(draft_id: int, db: Session = Depends(get_db)) -> DraftOut:
    """A person approves this one comment; it is posted to the pull request now."""
    _owners_repo(
        db, get_investigation_or_404(db, _draft(db, draft_id).investigation_id).repository_id
    )
    audit.record(db, "github.review_comment.approved", None, actor=ACTOR, draft_id=draft_id)
    db.commit()
    try:
        d = drafts.post_draft(draft_id)
    except drafts.DraftError as exc:
        raise HTTPException(status_code=exc.status, detail=str(exc)) from exc
    return DraftOut.model_validate(d)


@router.delete("/api/review-drafts/{draft_id}", status_code=204)
def discard_draft(draft_id: int, db: Session = Depends(get_db)) -> None:
    d = _draft(db, draft_id)
    if d.status == "posted":
        raise HTTPException(status_code=409, detail="Posted comments are deleted on GitHub")
    db.delete(d)
    db.commit()
