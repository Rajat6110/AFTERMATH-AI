"""Thin, safe wrapper around the git CLI.

Repositories are stored as bare clones: we never check out a working tree, so nothing in a
repository is ever executed, and file contents are only read as git blobs.
"""

from __future__ import annotations

import base64
import os
import subprocess
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urlparse

SAFE_CONFIG = [
    "-c",
    "core.hooksPath=/dev/null",
    "-c",
    "protocol.ext.allow=never",
    "-c",
    "core.fsmonitor=false",
    "-c",
    "credential.helper=",
]


class GitError(RuntimeError):
    pass


@dataclass(frozen=True)
class TreeEntry:
    mode: str
    type: str  # blob | commit (submodule) | tree
    sha: str
    size: int
    path: str


@dataclass(frozen=True)
class CommitInfo:
    sha: str
    parents: list[str]
    author: str
    authored_at: datetime
    subject: str


def _env() -> dict[str, str]:
    env = dict(os.environ)
    env["GIT_TERMINAL_PROMPT"] = "0"
    env["GIT_ASKPASS"] = "/bin/true"
    return env


def _auth_args(url: str, token: str | None) -> list[str]:
    if not token or urlparse(url).hostname != "github.com":
        return []
    basic = base64.b64encode(f"x-access-token:{token}".encode()).decode()
    return ["-c", f"http.https://github.com/.extraHeader=Authorization: Basic {basic}"]


def run_git(
    args: list[str],
    cwd: Path | None = None,
    timeout: int = 120,
    extra: list[str] | None = None,
) -> str:
    cmd = ["git", *SAFE_CONFIG, *(extra or []), *args]
    try:
        proc = subprocess.run(
            cmd, cwd=cwd, env=_env(), capture_output=True, timeout=timeout, check=False
        )
    except subprocess.TimeoutExpired as exc:
        raise GitError(f"git {args[0]} timed out after {timeout}s") from exc
    if proc.returncode != 0:
        msg = proc.stderr.decode(errors="replace").strip().splitlines()
        # Never echo auth headers back; git does not print them, but be defensive.
        detail = next((line for line in reversed(msg) if line.strip()), "unknown error")
        raise GitError(f"git {args[0]} failed: {detail}")
    return proc.stdout.decode(errors="replace")


def clone_or_update(
    url: str,
    dest: Path,
    branch: str | None,
    token: str | None,
    depth: int,
    timeout: int,
) -> str:
    """Make ``dest`` a bare clone of ``url`` with ``branch`` (or the default) up to date.

    Returns the branch name that was fetched.
    """
    auth = _auth_args(url, token)
    if not (dest / "HEAD").exists():
        dest.parent.mkdir(parents=True, exist_ok=True)
        args = ["clone", "--bare", "--single-branch", "--no-tags", "--depth", str(depth)]
        if branch:
            args += ["--branch", branch]
        run_git([*args, url, str(dest)], timeout=timeout, extra=auth)
        if branch:
            return branch
        return run_git(["symbolic-ref", "--short", "HEAD"], cwd=dest).strip()

    target = branch or run_git(["symbolic-ref", "--short", "HEAD"], cwd=dest).strip()
    run_git(
        [
            "fetch",
            "--no-tags",
            "--depth",
            str(depth),
            url,
            f"+refs/heads/{target}:refs/heads/{target}",
        ],
        cwd=dest,
        timeout=timeout,
        extra=auth,
    )
    run_git(["symbolic-ref", "HEAD", f"refs/heads/{target}"], cwd=dest)
    return target


def rev_parse(repo: Path, rev: str = "HEAD") -> str:
    return run_git(["rev-parse", "--verify", f"{rev}^{{commit}}"], cwd=repo).strip()


def ls_tree(repo: Path, rev: str) -> Iterator[TreeEntry]:
    out = run_git(["ls-tree", "-r", "-l", "-z", "--full-tree", rev], cwd=repo, timeout=300)
    for record in out.split("\0"):
        if not record:
            continue
        meta, path = record.split("\t", 1)
        mode, typ, sha, size = meta.split()
        yield TreeEntry(mode, typ, sha, int(size) if size != "-" else 0, path)


_LOG_FMT = "%H%x1f%P%x1f%an%x1f%at%x1f%s%x1e"


def log(
    repo: Path, rev: str = "HEAD", limit: int = 50, path: str | None = None
) -> list[CommitInfo]:
    args = ["log", f"-n{int(limit)}", f"--format={_LOG_FMT}", rev]
    if path:
        args += ["--", path]
    out = run_git(args, cwd=repo)
    commits = []
    for rec in out.split("\x1e"):
        rec = rec.strip("\n")
        if not rec:
            continue
        sha, parents, author, at, subject = rec.split("\x1f", 4)
        commits.append(
            CommitInfo(
                sha=sha,
                parents=parents.split() if parents else [],
                author=author,
                authored_at=datetime.fromtimestamp(int(at), tz=UTC),
                subject=subject,
            )
        )
    return commits


def file_history(
    repo: Path, rev: str = "HEAD", limit: int = 500
) -> list[tuple[int, str, list[str]]]:
    """(author time, author, changed paths) for the most recent commits, newest first."""
    out = run_git(
        ["log", f"-n{int(limit)}", "--no-merges", "--format=%x1e%at%x1f%an", "--name-only", rev],
        cwd=repo,
    )
    history = []
    for rec in out.split("\x1e"):
        rec = rec.strip("\n")
        if not rec:
            continue
        head, _, names = rec.partition("\n")
        at, _, author = head.partition("\x1f")
        history.append((int(at), author, [n for n in names.splitlines() if n.strip()]))
    return history


def read_blob(repo: Path, sha: str, max_bytes: int | None = None) -> bytes:
    proc = subprocess.run(
        ["git", *SAFE_CONFIG, "cat-file", "blob", sha],
        cwd=repo,
        env=_env(),
        capture_output=True,
        timeout=60,
        check=False,
    )
    if proc.returncode != 0:
        raise GitError(f"cannot read blob {sha}")
    return proc.stdout if max_bytes is None else proc.stdout[:max_bytes]


class BlobReader:
    """Streams many blobs through one ``git cat-file --batch`` process."""

    def __init__(self, repo: Path):
        self._proc = subprocess.Popen(
            ["git", *SAFE_CONFIG, "cat-file", "--batch"],
            cwd=repo,
            env=_env(),
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
        )

    def read(self, sha: str) -> bytes:
        assert self._proc.stdin and self._proc.stdout
        self._proc.stdin.write(f"{sha}\n".encode())
        self._proc.stdin.flush()
        header = self._proc.stdout.readline().decode().split()
        if len(header) < 3 or header[1] == "missing":
            raise GitError(f"blob {sha} missing")
        size = int(header[2])
        data = self._proc.stdout.read(size)
        self._proc.stdout.read(1)  # trailing newline
        return data

    def close(self) -> None:
        if self._proc.stdin:
            self._proc.stdin.close()
        self._proc.wait(timeout=10)

    def __enter__(self) -> BlobReader:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()
