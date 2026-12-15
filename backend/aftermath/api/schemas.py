"""API request/response models."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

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
    latest_analysis: AnalysisBrief | None = None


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


# ── Phase 3: change analysis ─────────────────────────────────────────────────────────


class AnalysisCreate(BaseModel):
    kind: Literal["commit", "compare", "pr", "diff"]
    commit: str | None = Field(None, max_length=64)
    base: str | None = Field(None, max_length=255)
    head: str | None = Field(None, max_length=255)
    pr: int | None = Field(None, ge=1)
    diff: str | None = Field(None, max_length=20_000_000)
    title: str | None = Field(None, max_length=512)


class AnalysisBrief(ORM):
    id: int
    repository_id: int
    kind: str
    title: str | None
    base_ref: str | None
    head_ref: str | None
    base_sha: str | None
    head_sha: str | None
    pr_number: int | None
    status: str
    stage: str
    error: str | None
    files_changed: int
    additions: int
    deletions: int
    risk_level: str | None
    risk_score: int | None
    summary: dict[str, Any]
    created_at: datetime
    completed_at: datetime | None
    duration_ms: int | None
    repository_name: str | None = None


class ChangedSymbolOut(ORM):
    id: int
    symbol_id: int | None
    path: str
    qualified_name: str
    kind: str
    change_kind: str
    old_path: str | None
    old_name: str | None
    old_signature: str | None
    new_signature: str | None
    old_start: int | None
    old_end: int | None
    new_start: int | None
    new_end: int | None
    is_public: bool
    dependants: int


class FindingOut(ORM):
    id: int
    path: str
    depth: int
    is_test: bool
    confirmed: bool
    severity: str
    explanation: str
    evidence: list[dict[str, Any]]
    symbols: list[str]
    source: str
    verified: bool


class TestOut(ORM):
    __test__ = False
    id: int
    test_path: str
    kind: str
    rationale: str
    depth: int
    rank: int
    status: str


class AnalysisDetail(AnalysisBrief):
    files: list[dict[str, Any]]
    risk_factors: list[dict[str, Any]]
    diff_truncated: bool
    changed_symbols: list[ChangedSymbolOut] = []
    findings: list[FindingOut] = []
    tests: list[TestOut] = []


RepoOut.model_rebuild()


# ── Phase 4: investigations ─────────────────────────────────────────────────────────────


class GeneratedTestOut(ORM):
    __test__ = False
    id: int
    analysis_id: int
    investigation_id: int | None
    test_path: str
    kind: str
    rationale: str
    status: str
    code: str | None
    evidence: list[dict[str, Any]]
    results: dict[str, Any]
    log: str | None
    approved_at: datetime | None
    started_at: datetime | None
    finished_at: datetime | None
    repository_name: str | None = None
    analysis_title: str | None = None


class InvestigationFindingOut(ORM):
    id: int
    path: str
    line: int | None
    severity: str
    title: str
    explanation: str
    evidence: list[dict[str, Any]]
    human_verdict: str | None


class InvestigationCreate(BaseModel):
    provider: str | None = Field(None, max_length=32)
    model: str | None = Field(None, max_length=200)


class InvestigationBrief(ORM):
    id: int
    analysis_id: int
    repository_id: int
    status: str
    stage: str
    provider: str
    model: str
    error: str | None
    input_tokens: int
    output_tokens: int
    cache_read_tokens: int
    cache_write_tokens: int
    cost_usd: float
    budget_tokens: int
    created_at: datetime
    completed_at: datetime | None
    duration_ms: int | None
    headline: str | None = None
    findings_count: int = 0
    repository_name: str | None = None
    analysis_title: str | None = None


class InvestigationDetail(InvestigationBrief):
    report: dict[str, Any]
    analysis: AnalysisBrief | None = None
    findings: list[InvestigationFindingOut] = []
    tests: list[GeneratedTestOut] = []


class InvestigationEventOut(ORM):
    seq: int
    type: str
    agent: str | None
    data: dict[str, Any]
    created_at: datetime


class VerdictIn(BaseModel):
    verdict: Literal["confirmed", "rejected"] | None
