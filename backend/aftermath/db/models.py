"""Database models.

Generic SQLAlchemy types only (``JSON`` rather than ``JSONB``) so the same models run on
PostgreSQL in production and SQLite in fast unit tests.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    MetaData,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


def utcnow() -> datetime:
    return datetime.now(UTC)


NAMING = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING)


class User(Base):
    """A person who signs in. The owner (admin) can see and do everything; everyone else sees
    only their own repositories and what was made from them."""

    __tablename__ = "app_user"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    # "owner" for the server's own password sign-in; "email:..." or "github:..." otherwise.
    handle: Mapped[str] = mapped_column(String(320), unique=True)
    email: Mapped[str | None] = mapped_column(String(320), unique=True)
    github_login: Mapped[str | None] = mapped_column(String(64), unique=True)
    password_hash: Mapped[str | None] = mapped_column(String(255))
    is_admin: Mapped[bool] = mapped_column(Boolean, default=False)
    # The person's own AI provider key, encrypted (see aftermath.access); never sent back.
    ai_provider: Mapped[str | None] = mapped_column(String(32))
    ai_model: Mapped[str | None] = mapped_column(String(200))
    ai_key: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Repository(Base):
    __tablename__ = "repository"
    __table_args__ = (UniqueConstraint("owner_id", "url", name="uq_repository_owner_url"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    provider: Mapped[str] = mapped_column(String(32))  # github | git | local
    owner_id: Mapped[int | None] = mapped_column(ForeignKey("app_user.id", ondelete="CASCADE"))
    owner: Mapped[str] = mapped_column(String(255))
    name: Mapped[str] = mapped_column(String(255))
    url: Mapped[str] = mapped_column(String(1024))
    default_branch: Mapped[str | None] = mapped_column(String(255))
    installation_id: Mapped[int | None] = mapped_column(Integer)
    # GitHub write policy, set by a person in the UI. Every write is off until enabled:
    # {"github_checks": bool, "review_comments": "off" | "approval", "fail_on_high": bool}
    settings: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, server_default="{}")
    status: Mapped[str] = mapped_column(String(32), default="pending")  # pending|ready|failed
    stats: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    latest_revision_id: Mapped[int | None] = mapped_column(
        ForeignKey("revision.id", ondelete="SET NULL", use_alter=True)
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    last_scanned_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    revisions: Mapped[list[Revision]] = relationship(
        back_populates="repository",
        foreign_keys="Revision.repository_id",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    runs: Mapped[list[AnalysisRun]] = relationship(
        back_populates="repository", cascade="all, delete-orphan", passive_deletes=True
    )
    analyses: Mapped[list[ChangeAnalysis]] = relationship(
        back_populates="repository", cascade="all, delete-orphan", passive_deletes=True
    )

    @property
    def full_name(self) -> str:
        return f"{self.owner}/{self.name}"


class Revision(Base):
    __tablename__ = "revision"
    __table_args__ = (UniqueConstraint("repository_id", "commit_sha", name="uq_revision_sha"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    repository_id: Mapped[int] = mapped_column(ForeignKey("repository.id", ondelete="CASCADE"))
    commit_sha: Mapped[str] = mapped_column(String(64))
    parent_sha: Mapped[str | None] = mapped_column(String(64))
    branch: Mapped[str | None] = mapped_column(String(255))
    message: Mapped[str | None] = mapped_column(Text)
    committed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    scanned_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    repository: Mapped[Repository] = relationship(
        back_populates="revisions", foreign_keys=[repository_id]
    )
    files: Mapped[list[File]] = relationship(
        back_populates="revision", cascade="all, delete-orphan", passive_deletes=True
    )


class File(Base):
    __tablename__ = "file"
    __table_args__ = (
        UniqueConstraint("revision_id", "path", name="uq_file_path"),
        Index("ix_file_revision", "revision_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    revision_id: Mapped[int] = mapped_column(ForeignKey("revision.id", ondelete="CASCADE"))
    path: Mapped[str] = mapped_column(String(2048))
    language: Mapped[str | None] = mapped_column(String(64))
    size: Mapped[int] = mapped_column(Integer, default=0)
    loc: Mapped[int] = mapped_column(Integer, default=0)
    content_hash: Mapped[str] = mapped_column(String(64))  # git blob id
    excluded_reason: Mapped[str | None] = mapped_column(String(64))
    parse_status: Mapped[str] = mapped_column(String(32), default="pending")

    revision: Mapped[Revision] = relationship(back_populates="files")


class AnalysisRun(Base):
    __tablename__ = "analysis_run"
    __table_args__ = (Index("ix_run_repository", "repository_id"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    repository_id: Mapped[int] = mapped_column(ForeignKey("repository.id", ondelete="CASCADE"))
    revision_id: Mapped[int | None] = mapped_column(ForeignKey("revision.id", ondelete="SET NULL"))
    kind: Mapped[str] = mapped_column(String(32), default="scan")
    status: Mapped[str] = mapped_column(String(32), default="queued")  # queued|running|done|failed
    stage: Mapped[str] = mapped_column(String(32), default="queued")
    progress: Mapped[int] = mapped_column(Integer, default=0)
    message: Mapped[str | None] = mapped_column(Text)
    error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    repository: Mapped[Repository] = relationship(back_populates="runs")


class AuditEvent(Base):
    __tablename__ = "audit_event"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    actor: Mapped[str] = mapped_column(String(255), default="system")
    owner_id: Mapped[int | None] = mapped_column(Integer, index=True)  # whose audit log it is in
    action: Mapped[str] = mapped_column(String(64))
    target: Mapped[str | None] = mapped_column(String(1024))
    details: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Symbol(Base):
    """A module, class, function or method defined in a file (Phase 2)."""

    __tablename__ = "symbol"
    __table_args__ = (
        Index("ix_symbol_revision", "revision_id"),
        Index("ix_symbol_file", "file_id"),
        Index("ix_symbol_qualname", "revision_id", "qualified_name"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    revision_id: Mapped[int] = mapped_column(ForeignKey("revision.id", ondelete="CASCADE"))
    file_id: Mapped[int] = mapped_column(ForeignKey("file.id", ondelete="CASCADE"))
    parent_id: Mapped[int | None] = mapped_column(ForeignKey("symbol.id", ondelete="CASCADE"))
    name: Mapped[str] = mapped_column(String(512))
    qualified_name: Mapped[str] = mapped_column(String(2048))
    kind: Mapped[str] = mapped_column(String(32))  # module | class | function | method
    start_line: Mapped[int] = mapped_column(Integer)
    end_line: Mapped[int] = mapped_column(Integer)
    signature: Mapped[str | None] = mapped_column(Text)
    docstring: Mapped[str | None] = mapped_column(Text)
    is_public: Mapped[bool] = mapped_column(default=True)
    is_test: Mapped[bool] = mapped_column(default=False)


class DependencyEdge(Base):
    """A dependency between two files (and, when known, two symbols), with its evidence."""

    __tablename__ = "dependency_edge"
    __table_args__ = (
        Index("ix_edge_revision", "revision_id"),
        Index("ix_edge_source_file", "source_file_id"),
        Index("ix_edge_target_file", "target_file_id"),
        Index("ix_edge_target_symbol", "target_symbol_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    revision_id: Mapped[int] = mapped_column(ForeignKey("revision.id", ondelete="CASCADE"))
    source_file_id: Mapped[int] = mapped_column(ForeignKey("file.id", ondelete="CASCADE"))
    target_file_id: Mapped[int | None] = mapped_column(ForeignKey("file.id", ondelete="CASCADE"))
    source_symbol_id: Mapped[int | None] = mapped_column(
        ForeignKey("symbol.id", ondelete="CASCADE")
    )
    target_symbol_id: Mapped[int | None] = mapped_column(
        ForeignKey("symbol.id", ondelete="CASCADE")
    )
    target_external: Mapped[str | None] = mapped_column(String(512))  # e.g. "requests"
    relationship_type: Mapped[str] = mapped_column(String(32))  # imports|calls|inherits|tests
    confidence: Mapped[str] = mapped_column(String(16))  # high | medium | low
    line: Mapped[int] = mapped_column(Integer)
    evidence: Mapped[str] = mapped_column(Text)  # the source line that creates the dependency
    # False for imports inside functions or `if TYPE_CHECKING:` (they cannot form import cycles)
    runtime: Mapped[bool] = mapped_column(default=True)


# ── Phase 3: change impact ─────────────────────────────────────────────────────────────


class ChangeAnalysis(Base):
    """One change (commit, branch comparison, pull request or pasted diff) and its impact."""

    __tablename__ = "change_analysis"
    __table_args__ = (Index("ix_change_analysis_repo", "repository_id", "created_at"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    repository_id: Mapped[int] = mapped_column(ForeignKey("repository.id", ondelete="CASCADE"))
    # The scanned revision whose dependency graph the blast cone was computed on.
    revision_id: Mapped[int | None] = mapped_column(ForeignKey("revision.id", ondelete="SET NULL"))
    kind: Mapped[str] = mapped_column(String(16))  # commit | compare | pr | diff
    title: Mapped[str | None] = mapped_column(String(512))
    base_ref: Mapped[str | None] = mapped_column(String(255))
    head_ref: Mapped[str | None] = mapped_column(String(255))
    base_sha: Mapped[str | None] = mapped_column(String(64))
    head_sha: Mapped[str | None] = mapped_column(String(64))
    pr_number: Mapped[int | None] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(16), default="queued")  # queued|running|done|failed
    stage: Mapped[str] = mapped_column(String(32), default="queued")
    error: Mapped[str | None] = mapped_column(Text)
    diff_text: Mapped[str | None] = mapped_column(Text)
    diff_truncated: Mapped[bool] = mapped_column(Boolean, default=False)
    files: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)
    files_changed: Mapped[int] = mapped_column(Integer, default=0)
    additions: Mapped[int] = mapped_column(Integer, default=0)
    deletions: Mapped[int] = mapped_column(Integer, default=0)
    risk_level: Mapped[str | None] = mapped_column(String(16))  # low | medium | high
    risk_score: Mapped[int | None] = mapped_column(Integer)
    risk_factors: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)
    summary: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    duration_ms: Mapped[int | None] = mapped_column(Integer)

    repository: Mapped[Repository] = relationship(back_populates="analyses")


class ChangedSymbol(Base):
    __tablename__ = "changed_symbol"
    __table_args__ = (Index("ix_changed_symbol_analysis", "analysis_id"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    analysis_id: Mapped[int] = mapped_column(ForeignKey("change_analysis.id", ondelete="CASCADE"))
    symbol_id: Mapped[int | None] = mapped_column(ForeignKey("symbol.id", ondelete="SET NULL"))
    path: Mapped[str] = mapped_column(String(2048))
    qualified_name: Mapped[str] = mapped_column(String(1024))  # relative to the module; "" = module
    kind: Mapped[str] = mapped_column(String(32))  # module | class | function | method
    # added | removed | renamed | signature_changed | body_changed | moved
    change_kind: Mapped[str] = mapped_column(String(32))
    old_path: Mapped[str | None] = mapped_column(String(2048))
    old_name: Mapped[str | None] = mapped_column(String(1024))
    old_signature: Mapped[str | None] = mapped_column(Text)
    new_signature: Mapped[str | None] = mapped_column(Text)
    old_start: Mapped[int | None] = mapped_column(Integer)
    old_end: Mapped[int | None] = mapped_column(Integer)
    new_start: Mapped[int | None] = mapped_column(Integer)
    new_end: Mapped[int | None] = mapped_column(Integer)
    is_public: Mapped[bool] = mapped_column(Boolean, default=True)
    dependants: Mapped[int] = mapped_column(Integer, default=0)


class ImpactFinding(Base):
    """A file inside the blast cone, with the shortest evidence chain that reaches it."""

    __tablename__ = "impact_finding"
    __table_args__ = (Index("ix_impact_finding_analysis", "analysis_id", "depth"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    analysis_id: Mapped[int] = mapped_column(ForeignKey("change_analysis.id", ondelete="CASCADE"))
    path: Mapped[str] = mapped_column(String(2048))
    depth: Mapped[int] = mapped_column(Integer)  # 1 = direct, 2+ = transitive
    is_test: Mapped[bool] = mapped_column(Boolean, default=False)
    confirmed: Mapped[bool] = mapped_column(Boolean, default=True)  # False = inferred
    severity: Mapped[str] = mapped_column(String(16))  # breaking | direct | transitive
    explanation: Mapped[str] = mapped_column(Text)
    evidence: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)
    symbols: Mapped[list[str]] = mapped_column(JSON, default=list)  # affected symbols in file
    source: Mapped[str] = mapped_column(String(16), default="rules")  # rules | agent
    verified: Mapped[bool] = mapped_column(Boolean, default=False)


class TestRecommendation(Base):
    __test__ = False  # not a pytest class
    __tablename__ = "test_recommendation"
    __table_args__ = (Index("ix_test_recommendation_analysis", "analysis_id"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    analysis_id: Mapped[int] = mapped_column(ForeignKey("change_analysis.id", ondelete="CASCADE"))
    test_path: Mapped[str] = mapped_column(String(2048))
    kind: Mapped[str] = mapped_column(String(16), default="existing")  # existing | generated
    rationale: Mapped[str] = mapped_column(Text)
    depth: Mapped[int] = mapped_column(Integer, default=1)
    rank: Mapped[int] = mapped_column(Integer, default=0)
    # recommended (existing tests) | proposed | approved | running | passed | failed | errored
    # | rejected (generated tests). Nothing runs until a person approves it.
    status: Mapped[str] = mapped_column(String(16), default="recommended")
    investigation_id: Mapped[int | None] = mapped_column(
        ForeignKey("investigation.id", ondelete="CASCADE")
    )
    code: Mapped[str | None] = mapped_column(Text)  # generated test source
    evidence: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)
    # Sandbox outcome per side: {"base": {...}, "head": {...}, "verdict": "..."}
    results: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    log: Mapped[str | None] = mapped_column(Text)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


# ── Phase 4: AI investigation ──────────────────────────────────────────────────────────


class Investigation(Base):
    """Agents reading the evidence of one change analysis and writing a grounded report."""

    __tablename__ = "investigation"
    __table_args__ = (Index("ix_investigation_analysis", "analysis_id", "created_at"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    analysis_id: Mapped[int] = mapped_column(ForeignKey("change_analysis.id", ondelete="CASCADE"))
    repository_id: Mapped[int] = mapped_column(ForeignKey("repository.id", ondelete="CASCADE"))
    status: Mapped[str] = mapped_column(String(16), default="queued")  # queued|running|done|failed
    stage: Mapped[str] = mapped_column(String(32), default="queued")
    provider: Mapped[str] = mapped_column(
        String(32), default="anthropic", server_default="anthropic"
    )
    model: Mapped[str] = mapped_column(String(200))
    # Whose AI key pays for it: "server" (the owner's keys) or "user" (the requester's own key).
    key_source: Mapped[str] = mapped_column(String(8), default="server", server_default="server")
    requested_by: Mapped[int | None] = mapped_column(Integer)
    error: Mapped[str | None] = mapped_column(Text)
    input_tokens: Mapped[int] = mapped_column(Integer, default=0)
    output_tokens: Mapped[int] = mapped_column(Integer, default=0)
    cache_read_tokens: Mapped[int] = mapped_column(Integer, default=0)
    cache_write_tokens: Mapped[int] = mapped_column(Integer, default=0)
    cost_usd: Mapped[float] = mapped_column(Float, default=0.0)
    budget_tokens: Mapped[int] = mapped_column(Integer, default=0)
    report: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    duration_ms: Mapped[int | None] = mapped_column(Integer)


class InvestigationEvent(Base):
    """One step of an investigation, streamed to the browser in order."""

    __tablename__ = "investigation_event"
    __table_args__ = (Index("ix_investigation_event_seq", "investigation_id", "seq"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    investigation_id: Mapped[int] = mapped_column(
        ForeignKey("investigation.id", ondelete="CASCADE")
    )
    seq: Mapped[int] = mapped_column(Integer)
    # agent_started | progress | tool_call | finding | agent_done | agent_skipped | error | done
    type: Mapped[str] = mapped_column(String(32))
    agent: Mapped[str | None] = mapped_column(String(32))
    data: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class InvestigationFinding(Base):
    """A claim in the final report. Every one cites code that was checked to exist."""

    __tablename__ = "investigation_finding"
    __table_args__ = (Index("ix_investigation_finding_inv", "investigation_id"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    investigation_id: Mapped[int] = mapped_column(
        ForeignKey("investigation.id", ondelete="CASCADE")
    )
    path: Mapped[str] = mapped_column(String(2048))
    line: Mapped[int | None] = mapped_column(Integer)
    severity: Mapped[str] = mapped_column(String(16))  # high | medium | low
    title: Mapped[str] = mapped_column(String(512))
    explanation: Mapped[str] = mapped_column(Text)
    evidence: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)
    # A person's judgement of the claim: confirmed | rejected (None = not reviewed).
    human_verdict: Mapped[str | None] = mapped_column(String(16))
    verdict_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ArchitectureBrief(Base):
    """The repository-analysis agent's summary, cached per scanned revision."""

    __tablename__ = "architecture_brief"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    revision_id: Mapped[int] = mapped_column(
        ForeignKey("revision.id", ondelete="CASCADE"), unique=True
    )
    model: Mapped[str] = mapped_column(String(64))
    brief: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


# ── Phase 5: GitHub integration ────────────────────────────────────────────────────────


class GitHubCheck(Base):
    """The check run Aftermath keeps on a pull request's head commit."""

    __tablename__ = "github_check"
    __table_args__ = (Index("ix_github_check_repo_pr", "repository_id", "pr_number"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    analysis_id: Mapped[int] = mapped_column(ForeignKey("change_analysis.id", ondelete="CASCADE"))
    repository_id: Mapped[int] = mapped_column(ForeignKey("repository.id", ondelete="CASCADE"))
    pr_number: Mapped[int] = mapped_column(Integer)
    head_sha: Mapped[str] = mapped_column(String(64))
    check_run_id: Mapped[int | None] = mapped_column(Integer)
    # skipped (policy off) | in_progress | completed | failed (GitHub refused or unreachable)
    status: Mapped[str] = mapped_column(String(16), default="skipped")
    conclusion: Mapped[str | None] = mapped_column(String(16))
    error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ReviewDraft(Base):
    """A pull request review comment drafted from a finding; posted only when a person says so."""

    __tablename__ = "review_draft"
    __table_args__ = (Index("ix_review_draft_inv", "investigation_id"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    investigation_id: Mapped[int] = mapped_column(
        ForeignKey("investigation.id", ondelete="CASCADE")
    )
    finding_id: Mapped[int | None] = mapped_column(
        ForeignKey("investigation_finding.id", ondelete="SET NULL")
    )
    path: Mapped[str] = mapped_column(String(2048))
    line: Mapped[int] = mapped_column(Integer)
    body: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(16), default="draft")  # draft|posted|failed
    github_comment_id: Mapped[int | None] = mapped_column(Integer)
    url: Mapped[str | None] = mapped_column(String(1024))
    error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    posted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class AppConfig(Base):
    """Settings saved from the UI, such as a GitHub App created with the manifest flow.

    Secret values are encrypted with a key derived from AFTERMATH_SECRET_KEY.
    """

    __tablename__ = "app_config"

    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[str] = mapped_column(Text)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
