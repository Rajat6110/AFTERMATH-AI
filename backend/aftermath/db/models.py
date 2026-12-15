"""Database models.

Generic SQLAlchemy types only (``JSON`` rather than ``JSONB``) so the same models run on
PostgreSQL in production and SQLite in fast unit tests.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import (
    JSON,
    DateTime,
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


class Repository(Base):
    __tablename__ = "repository"
    __table_args__ = (UniqueConstraint("url", name="uq_repository_url"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    provider: Mapped[str] = mapped_column(String(32))  # github | git | local
    owner: Mapped[str] = mapped_column(String(255))
    name: Mapped[str] = mapped_column(String(255))
    url: Mapped[str] = mapped_column(String(1024))
    default_branch: Mapped[str | None] = mapped_column(String(255))
    installation_id: Mapped[int | None] = mapped_column(Integer)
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
