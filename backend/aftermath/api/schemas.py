"""API request/response models."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class ORM(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class RepoCreate(BaseModel):
    url: str = Field(..., description="https://github.com/owner/name, owner/name, or file:// (dev)")
    branch: str | None = Field(None, max_length=255)


class RunOut(ORM):
    id: int
    repository_id: int
    revision_id: int | None
    kind: str
    status: str
    stage: str
    progress: int
    message: str | None
    error: str | None
    created_at: datetime
    started_at: datetime | None
    completed_at: datetime | None


class RevisionOut(ORM):
    id: int
    commit_sha: str
    parent_sha: str | None
    branch: str | None
    message: str | None
    committed_at: datetime | None
    scanned_at: datetime | None


class RepoOut(ORM):
    id: int
    provider: str
    owner: str
    name: str
    full_name: str
    url: str
    default_branch: str | None
    status: str
    stats: dict[str, Any]
    created_at: datetime
    last_scanned_at: datetime | None
    latest_revision: RevisionOut | None = None
    latest_run: RunOut | None = None


class RepoCreated(BaseModel):
    repository: RepoOut
    run: RunOut


class FileOut(ORM):
    path: str
    language: str | None
    size: int
    loc: int
    excluded_reason: str | None
    parse_status: str


class TreeOut(BaseModel):
    revision: RevisionOut | None
    files: list[FileOut]


class FileContent(BaseModel):
    path: str
    language: str | None
    loc: int
    size: int
    content: str
    truncated: bool


class CommitOut(BaseModel):
    sha: str
    parents: list[str]
    author: str
    authored_at: datetime
    subject: str


class AuditOut(ORM):
    id: int
    actor: str
    action: str
    target: str | None
    details: dict[str, Any]
    created_at: datetime


class Overview(BaseModel):
    repositories: int
    ready: int
    files_indexed: int
    loc: int
    languages: int
    active_runs: int
    recent_runs: list[RunOut]
