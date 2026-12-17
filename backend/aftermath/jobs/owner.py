"""Run a background job as the owner of its repository.

Each job is attributed to the repository's owner in the audit log. A repository the server's
owner did not connect runs without the server's GitHub token, and an investigation that a user
pays for with their own AI key runs with only that key.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from aftermath import access
from aftermath.config import Settings, get_settings
from aftermath.db.models import (
    AnalysisRun,
    ChangeAnalysis,
    Investigation,
    Repository,
    TestRecommendation,
    User,
)
from aftermath.db.session import session_scope


def _repository_id(s: Any, kind: str, job_id: int) -> int | None:
    if kind == "scan":
        row = s.get(AnalysisRun, job_id)
    elif kind == "analysis":
        row = s.get(ChangeAnalysis, job_id)
    elif kind == "investigation":
        row = s.get(Investigation, job_id)
    else:
        t = s.get(TestRecommendation, job_id)
        row = s.get(ChangeAnalysis, t.analysis_id) if t else None
    return row.repository_id if row else None


def job_settings(
    kind: str, job_id: int, base: Settings | None = None
) -> tuple[Settings, int | None]:
    """The settings a job runs with, and whose audit log its events belong to."""
    settings = base or get_settings()
    with session_scope() as s:
        repo_id = _repository_id(s, kind, job_id)
        repo = s.get(Repository, repo_id) if repo_id else None
        if repo is None:
            return settings, None
        owner_id = repo.owner_id
        if not access.owner_is_admin(s, repo):
            settings = settings.model_copy(
                update={
                    "github_token": None,
                    "owner_credentials": False,
                    "max_files": min(settings.max_files, settings.public_max_files),
                    "max_repo_mb": settings.public_max_repo_mb,
                }
            )
        if kind == "investigation":
            inv = s.get(Investigation, job_id)
            if inv is not None and inv.key_source == "user":
                user = s.get(User, inv.requested_by) if inv.requested_by else None
                if user is not None:
                    settings = access.settings_for_user_key(user, settings)
    return settings, owner_id


def run_as_owner(kind: str, fn: Callable[..., None], job_id: int) -> None:
    settings, owner_id = job_settings(kind, job_id)
    with access.acting_for(owner_id):
        fn(job_id, settings=settings)
