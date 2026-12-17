"""The repository scan pipeline: clone → index files → compute stats.

Progress is written to the ``analysis_run`` row as it goes, so any process (the API's SSE
endpoint, the dashboard) can follow along without a message bus.
"""

from __future__ import annotations

import logging
import threading
import time
from collections import Counter, defaultdict
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sqlalchemy import delete, select

from aftermath.analyzer.pipeline import analyze_revision
from aftermath.config import Settings, get_settings
from aftermath.db import audit
from aftermath.db.models import AnalysisRun, File, Repository, Revision
from aftermath.db.session import session_scope
from aftermath.graph.service import build_file_graph
from aftermath.ingest import git
from aftermath.ingest.filters import exclusion_reason, looks_binary
from aftermath.ingest.languages import detect_language, is_code

log = logging.getLogger(__name__)


def clone_token(installation_id: int | None, settings: Settings) -> str | None:
    """The GitHub App's installation token when the App is installed on the repository, so
    private repositories clone; otherwise the server's personal token, if any."""
    if not settings.owner_credentials:
        return None
    if installation_id:
        from aftermath.github.client import GitHubError, token_for

        try:
            return token_for(installation_id, settings)
        except GitHubError:
            log.warning("no installation token for installation %s", installation_id)
    return settings.github_token


def repo_path(settings: Settings, repository_id: int) -> Path:
    return settings.repos_dir / f"{repository_id}.git"


_clone_locks: dict[int, threading.Lock] = {}
_clone_locks_guard = threading.Lock()


def ensure_clone(settings: Settings, repository_id: int) -> Path:
    """The repository's clone, cloned again if it is missing.

    Hosts with an ephemeral disk lose clones on every restart; the database keeps the URL.
    """
    dest = repo_path(settings, repository_id)
    if (dest / "HEAD").exists():
        return dest
    with _clone_locks_guard:
        lock = _clone_locks.setdefault(repository_id, threading.Lock())
    with lock:
        if (dest / "HEAD").exists():
            return dest
        with session_scope() as s:
            repo = s.get(Repository, repository_id)
            if repo is None:
                return dest
            url, branch, installation = repo.url, repo.default_branch, repo.installation_id
            from aftermath import access

            # The server's GitHub credentials serve only its owner's repositories.
            token = clone_token(installation, settings) if access.owner_is_admin(s, repo) else None
        log.info("clone of repository %s is missing; cloning it again", repository_id)
        git.clone_or_update(
            url,
            dest,
            branch,
            token,
            settings.clone_depth,
            settings.clone_timeout_seconds,
        )
    return dest


class Progress:
    """Throttled writer for run progress."""

    def __init__(self, run_id: int):
        self.run_id = run_id
        self._last = 0.0

    def update(
        self, stage: str, progress: int, message: str | None = None, force: bool = False
    ) -> None:
        now = time.monotonic()
        if not force and now - self._last < 0.25:
            return
        self._last = now
        with session_scope() as s:
            run = s.get(AnalysisRun, self.run_id)
            if run is None:
                return
            run.stage = stage
            run.progress = max(0, min(100, progress))
            if message is not None:
                run.message = message


def _count_loc(data: bytes) -> int:
    if not data:
        return 0
    return data.count(b"\n") + (0 if data.endswith(b"\n") else 1)


def run_scan(run_id: int, settings: Settings | None = None) -> None:
    settings = settings or get_settings()
    progress = Progress(run_id)

    with session_scope() as s:
        run = s.get(AnalysisRun, run_id)
        if run is None:
            log.warning("scan run %s vanished", run_id)
            return
        repo = s.get(Repository, run.repository_id)
        assert repo is not None
        run.status, run.stage, run.progress = "running", "cloning", 2
        run.started_at = datetime.now(UTC)
        run.message = f"Cloning {repo.full_name}"
        repository_id, url, branch = repo.id, repo.url, repo.default_branch
        installation = repo.installation_id

    try:
        _scan(run_id, repository_id, url, branch, settings, progress, installation)
    except Exception as exc:  # noqa: BLE001 — any failure ends the run, with a reason
        log.exception("scan %s failed", run_id)
        with session_scope() as s:
            run = s.get(AnalysisRun, run_id)
            repo = s.get(Repository, repository_id)
            if run:
                run.status, run.stage = "failed", "failed"
                run.error = str(exc)[:2000]
                run.message = "Scan failed"
                run.completed_at = datetime.now(UTC)
            if repo and repo.latest_revision_id is None:
                repo.status = "failed"
            audit.record(
                s,
                "repo.scan.failed",
                repo.full_name if repo else None,
                run_id=run_id,
                error=str(exc)[:500],
            )


def _scan(
    run_id: int,
    repository_id: int,
    url: str,
    branch: str | None,
    settings: Settings,
    progress: Progress,
    installation: int | None = None,
) -> None:
    dest = repo_path(settings, repository_id)
    fetched_branch = git.clone_or_update(
        url,
        dest,
        branch,
        clone_token(installation, settings),
        settings.clone_depth,
        settings.clone_timeout_seconds,
    )
    progress.update("indexing", 15, "Reading tree", force=True)

    if settings.max_repo_mb:
        size = sum(f.stat().st_size for f in dest.rglob("*") if f.is_file()) / 1_048_576
        if size > settings.max_repo_mb:
            raise RuntimeError(
                f"Repository is {size:.0f} MB; accounts on this server can scan repositories "
                f"up to {settings.max_repo_mb} MB."
            )
    head = git.log(dest, "HEAD", limit=1)[0]
    entries = list(git.ls_tree(dest, head.sha))
    if len(entries) > settings.max_files:
        raise RuntimeError(
            f"Repository has {len(entries)} files; the limit is {settings.max_files}."
        )

    with session_scope() as s:
        rev = s.scalar(
            select(Revision).where(
                Revision.repository_id == repository_id, Revision.commit_sha == head.sha
            )
        )
        if rev is None:
            rev = Revision(repository_id=repository_id, commit_sha=head.sha)
            s.add(rev)
        rev.parent_sha = head.parents[0] if head.parents else None
        rev.branch = fetched_branch
        rev.message = head.subject
        rev.committed_at = head.authored_at
        s.flush()
        revision_id = rev.id
        s.execute(delete(File).where(File.revision_id == revision_id))  # idempotent re-scan

    rows: list[dict[str, Any]] = []
    total = max(1, len(entries))
    with git.BlobReader(dest) as reader:
        for i, entry in enumerate(entries):
            rows.append(_index_entry(entry, reader, settings))
            if i % 200 == 0:
                progress.update("indexing", 15 + int(70 * i / total), f"Indexed {i}/{total} files")

    with session_scope() as s:
        for start in range(0, len(rows), 1000):
            s.execute(
                File.__table__.insert(),
                [{**r, "revision_id": revision_id} for r in rows[start : start + 1000]],
            )

    progress.update("analyzing", 88, "Parsing source files", force=True)
    analysis = analyze_revision(revision_id, dest, progress)

    progress.update("graph", 95, "Building dependency graph", force=True)
    stats = _compute_stats(rows, dest)
    graph = build_file_graph(revision_id)
    stats["analysis"] = analysis
    stats["graph"] = graph.summary()
    stats["hot_files"] = graph.hot_files(5)

    with session_scope() as s:
        repo = s.get(Repository, repository_id)
        run = s.get(AnalysisRun, run_id)
        rev = s.get(Revision, revision_id)
        assert repo and run and rev
        now = datetime.now(UTC)
        rev.scanned_at = now
        repo.default_branch = fetched_branch
        repo.latest_revision_id = revision_id
        repo.status = "ready"
        repo.stats = stats
        repo.last_scanned_at = now
        run.revision_id = revision_id
        run.status, run.stage, run.progress = "done", "done", 100
        run.message = f"Indexed {stats['file_count']} files at {head.sha[:7]}"
        run.completed_at = now
        audit.record(
            s,
            "repo.scan.completed",
            repo.full_name,
            run_id=run_id,
            commit=head.sha,
            files=stats["file_count"],
            excluded=stats["excluded_count"],
        )


def _index_entry(entry: git.TreeEntry, reader: git.BlobReader, settings: Settings) -> dict:
    row: dict[str, Any] = {
        "path": entry.path,
        "size": entry.size,
        "content_hash": entry.sha,
        "language": None,
        "loc": 0,
        "excluded_reason": None,
        "parse_status": "skipped",
    }
    if entry.type == "commit":
        row["excluded_reason"] = "submodule"
        return row
    if entry.mode == "120000":
        row["excluded_reason"] = "symlink"
        return row

    reason = exclusion_reason(entry.path, entry.size, settings.max_file_bytes)
    if reason:
        row["excluded_reason"] = reason
        return row

    data = reader.read(entry.sha)
    if looks_binary(data):
        row["excluded_reason"] = "binary"
        return row

    first_line = data[:200].split(b"\n", 1)[0].decode(errors="replace")
    row["language"] = detect_language(entry.path, first_line)
    row["loc"] = _count_loc(data)
    row["parse_status"] = "pending"
    return row


def _compute_stats(rows: list[dict[str, Any]], repo_dir: Path) -> dict[str, Any]:
    included = [r for r in rows if r["excluded_reason"] is None]
    excluded = Counter(r["excluded_reason"] for r in rows if r["excluded_reason"])
    langs: dict[str, dict[str, int]] = defaultdict(lambda: {"files": 0, "loc": 0})
    for r in included:
        lang = r["language"] or "Other"
        langs[lang]["files"] += 1
        langs[lang]["loc"] += r["loc"]

    code_loc = sum(v["loc"] for k, v in langs.items() if is_code(k)) or 1
    languages = sorted(
        (
            {
                "name": k,
                "files": v["files"],
                "loc": v["loc"],
                "is_code": is_code(k),
                "share": round(v["loc"] / code_loc, 4) if is_code(k) else 0.0,
            }
            for k, v in langs.items()
        ),
        key=lambda x: (-x["share"], -x["loc"]),
    )

    history = git.log(repo_dir, "HEAD", limit=200)
    authors = Counter(c.author for c in history)
    return {
        "file_count": len(included),
        "total_files": len(rows),
        "excluded_count": sum(excluded.values()),
        "excluded_by_reason": dict(excluded),
        "loc": sum(r["loc"] for r in included),
        "code_loc": sum(v["loc"] for k, v in langs.items() if is_code(k)),
        "size_bytes": sum(r["size"] for r in included),
        "languages": languages,
        "primary_language": next((x["name"] for x in languages if x["is_code"]), None),
        "contributors": [{"name": n, "commits": c} for n, c in authors.most_common(8)],
        "contributor_count": len(authors),
        "commits_scanned": len(history),
    }
