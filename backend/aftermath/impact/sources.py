"""Where a change comes from: a commit, two refs, a pull request, or a pasted diff.

Every source produces the same thing: a unified diff plus a way to read the old and new
version of each changed file. Git sources read blobs from the bare clone; a pasted diff
rebuilds the new file by applying its hunks to the scanned revision.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

import httpx

from aftermath.config import Settings
from aftermath.impact.diff import FileDiff, apply_hunks, parse_unified
from aftermath.ingest import git

MAX_DIFF_BYTES = 20_000_000
SHA_RE = re.compile(r"^[0-9a-fA-F]{7,40}$")
DIFF_ARGS = ["diff", "--no-color", "--no-ext-diff", "--no-textconv", "--find-renames", "-U3"]


class SourceError(ValueError):
    """The change could not be resolved; the message is shown to the user."""


Reader = Callable[[str], str | None]


@dataclass
class ChangeSource:
    files: list[FileDiff]
    read_old: Reader
    read_new: Reader
    base_sha: str | None = None
    head_sha: str | None = None
    base_ref: str | None = None
    head_ref: str | None = None
    title: str | None = None
    warnings: list[str] = field(default_factory=list)
    # Pasted diffs only: files whose hunks did not match the scanned revision.
    mismatched: list[str] = field(default_factory=list)


def _blob_reader(repo: Path, rev: str, max_bytes: int) -> Reader:
    def read(path: str) -> str | None:
        try:
            data = git.read_blob(repo, f"{rev}:{path}")
        except git.GitError:
            return None
        if len(data) > max_bytes or b"\0" in data[:8000]:
            return None
        return data.decode("utf-8", errors="replace")

    return read


def _diff(repo: Path, base: str, head: str) -> list[FileDiff]:
    out = git.run_git([*DIFF_ARGS, base, head, "--"], cwd=repo, timeout=300)
    if len(out) > MAX_DIFF_BYTES:
        raise SourceError("The diff is larger than 20 MB. Pick a smaller range.")
    if not out.strip():
        raise SourceError("The two revisions are identical; there is nothing to analyse.")
    return parse_unified(out)


def _valid_ref(repo: Path, ref: str) -> str:
    ref = ref.strip()
    if not ref or ref.startswith("-") or len(ref) > 255:
        raise SourceError(f"'{ref}' is not a valid branch or commit.")
    if SHA_RE.match(ref):
        return ref
    try:
        git.run_git(["check-ref-format", "--branch", ref], cwd=repo)
    except git.GitError as exc:
        raise SourceError(f"'{ref}' is not a valid branch name.") from exc
    return ref


def _resolve(repo: Path, ref: str, url: str, settings: Settings) -> str:
    """A commit sha for ``ref``, fetching the branch from the remote if needed."""
    ref = _valid_ref(repo, ref)
    for cand in (ref, f"refs/heads/{ref}", f"refs/remotes/origin/{ref}"):
        try:
            return git.rev_parse(repo, cand)
        except git.GitError:
            continue
    if SHA_RE.match(ref):
        raise SourceError(f"Commit {ref} is not in the fetched history.")
    try:
        git.run_git(
            [
                "fetch",
                "--no-tags",
                "--depth",
                str(settings.clone_depth),
                url,
                f"+refs/heads/{ref}:refs/remotes/origin/{ref}",
            ],
            cwd=repo,
            timeout=settings.clone_timeout_seconds,
            extra=git._auth_args(url, settings.github_token),
        )
    except git.GitError as exc:
        raise SourceError(f"Branch '{ref}' was not found on the remote.") from exc
    return git.rev_parse(repo, f"refs/remotes/origin/{ref}")


def from_commit(repo: Path, sha: str, settings: Settings) -> ChangeSource:
    sha = _valid_ref(repo, sha)
    try:
        head = git.rev_parse(repo, sha)
    except git.GitError as exc:
        raise SourceError(f"Commit {sha} is not in the fetched history.") from exc
    try:
        base = git.rev_parse(repo, f"{head}^")
    except git.GitError as exc:
        raise SourceError(
            "This commit's parent is outside the fetched history, so its diff cannot be computed."
        ) from exc
    info = git.log(repo, head, limit=1)
    return ChangeSource(
        files=_diff(repo, base, head),
        read_old=_blob_reader(repo, base, settings.max_file_bytes),
        read_new=_blob_reader(repo, head, settings.max_file_bytes),
        base_sha=base,
        head_sha=head,
        base_ref=base[:12],
        head_ref=head[:12],
        title=info[0].subject if info else None,
    )


def from_compare(repo: Path, base: str, head: str, url: str, settings: Settings) -> ChangeSource:
    base_sha = _resolve(repo, base, url, settings)
    head_sha = _resolve(repo, head, url, settings)
    warnings = []
    try:
        merge_base = git.run_git(["merge-base", base_sha, head_sha], cwd=repo).strip()
    except git.GitError:
        merge_base = base_sha
        warnings.append(
            "No common ancestor in the fetched history; compared the two tips directly."
        )
    return ChangeSource(
        files=_diff(repo, merge_base, head_sha),
        read_old=_blob_reader(repo, merge_base, settings.max_file_bytes),
        read_new=_blob_reader(repo, head_sha, settings.max_file_bytes),
        base_sha=merge_base,
        head_sha=head_sha,
        base_ref=base,
        head_ref=head,
        title=f"{base}...{head}",
        warnings=warnings,
    )


def pull_request_info(owner: str, name: str, number: int, token: str | None) -> dict | None:
    headers = {"Accept": "application/vnd.github+json", "User-Agent": "aftermath"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    try:
        r = httpx.get(
            f"https://api.github.com/repos/{owner}/{name}/pulls/{number}",
            headers=headers,
            timeout=15,
        )
    except httpx.HTTPError:
        return None
    return r.json() if r.status_code == 200 else None


def from_pull_request(
    repo: Path,
    number: int,
    url: str,
    owner: str,
    name: str,
    default_branch: str,
    settings: Settings,
    token: str | None = None,
) -> ChangeSource:
    token = token or settings.github_token
    info = pull_request_info(owner, name, number, token)
    base_branch = (info or {}).get("base", {}).get("ref") or default_branch
    try:
        git.run_git(
            [
                "fetch",
                "--no-tags",
                "--depth",
                str(settings.clone_depth),
                url,
                f"+refs/pull/{int(number)}/head:refs/remotes/pr/{int(number)}",
            ],
            cwd=repo,
            timeout=settings.clone_timeout_seconds,
            extra=git._auth_args(url, token),
        )
    except git.GitError as exc:
        raise SourceError(f"Pull request #{number} was not found.") from exc
    src = from_compare(repo, base_branch, f"refs/remotes/pr/{int(number)}", url, settings)
    src.head_ref = (info or {}).get("head", {}).get("ref") or f"pr/{number}"
    src.base_ref = base_branch
    src.title = (info or {}).get("title") or f"Pull request #{number}"
    return src


def from_pasted(text: str, read_scanned: Reader) -> ChangeSource:
    if len(text.encode()) > MAX_DIFF_BYTES:
        raise SourceError("The diff is larger than 20 MB.")
    files = parse_unified(text)
    by_new = {f.new_path: f for f in files if f.new_path}
    mismatched: list[str] = []

    def read_new(path: str) -> str | None:
        fd = by_new.get(path)
        if fd is None:
            return None
        if fd.old_path is None:
            return apply_hunks("", fd)
        old = read_scanned(fd.old_path)
        if old is None:
            return None
        new = apply_hunks(old, fd)
        if new is None:
            mismatched.append(path)
        return new

    return ChangeSource(
        files=files,
        read_old=read_scanned,
        read_new=read_new,
        title="Pasted diff",
        mismatched=mismatched,
    )
