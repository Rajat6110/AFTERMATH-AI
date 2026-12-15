"""Read-only access to both sides of a change, for agents and for evidence checks.

``base`` is the revision the change starts from; ``head`` is the result of the change. For a
commit, comparison or pull request, head is a commit in the bare clone. For a pasted diff it is
rebuilt by applying the stored diff to the base files.

Secret-looking files are never readable, whatever an agent asks for.
"""

from __future__ import annotations

import posixpath
import re
from dataclasses import dataclass, field
from pathlib import Path

from aftermath.impact.diff import DiffError, FileDiff, apply_hunks, parse_unified
from aftermath.ingest import git
from aftermath.ingest.filters import is_secret_path

MAX_FILE_BYTES = 1_000_000
SIDES = ("base", "head")


class ViewError(Exception):
    """A request an agent can recover from (bad path, secret file, missing revision)."""


def clean_path(path: str) -> str:
    """Normalise a model-supplied path; reject anything that leaves the repository."""
    p = posixpath.normpath(path.strip().lstrip("/").replace("\\", "/"))
    if p in ("", ".") or p.startswith("../") or p == ".." or "\0" in p:
        raise ViewError(f"'{path}' is not a path inside the repository.")
    return p


@dataclass
class ChangeView:
    repo_dir: Path
    base_sha: str
    head_sha: str | None
    diff_text: str | None
    _cache: dict[tuple[str, str], str | None] = field(default_factory=dict)
    _diffs: dict[str, FileDiff] | None = None

    @property
    def diffs(self) -> dict[str, FileDiff]:
        if self._diffs is None:
            try:
                files = parse_unified(self.diff_text) if self.diff_text else []
            except DiffError:
                files = []
            self._diffs = {f.new_path or f.old_path or "": f for f in files}
            # Deleted files are looked up by their old path.
            for f in files:
                if f.new_path is None and f.old_path:
                    self._diffs[f.old_path] = f
        return self._diffs

    def _blob(self, sha: str, path: str) -> str | None:
        try:
            data = git.read_blob(self.repo_dir, f"{sha}:{path}")
        except git.GitError:
            return None
        if len(data) > MAX_FILE_BYTES or b"\0" in data[:8000]:
            return None
        return data.decode("utf-8", errors="replace")

    def read(self, path: str, side: str = "head") -> str | None:
        """File text on one side of the change; None if it does not exist there."""
        if side not in SIDES:
            raise ViewError("side must be 'base' or 'head'.")
        path = clean_path(path)
        if is_secret_path(path):
            raise ViewError(f"{path} looks like a secret file; its contents are never read.")
        key = (side, path)
        if key not in self._cache:
            self._cache[key] = self._read(path, side)
        return self._cache[key]

    def _read(self, path: str, side: str) -> str | None:
        if side == "base":
            return self._blob(self.base_sha, path)
        if self.head_sha:
            return self._blob(self.head_sha, path)
        fd = self.diffs.get(path)
        if fd is None:
            # Renamed away or untouched: an untouched file is the same on both sides.
            renamed_from = any(
                f.old_path == path and f.new_path != path for f in self.diffs.values()
            )
            return None if renamed_from else self._blob(self.base_sha, path)
        if fd.new_path is None:
            return None  # deleted
        old = "" if fd.old_path is None else self._blob(self.base_sha, fd.old_path)
        return None if old is None else apply_hunks(old, fd)

    def lines(self, path: str, start: int, end: int, side: str = "head") -> list[tuple[int, str]]:
        text = self.read(path, side)
        if text is None:
            raise ViewError(f"{path} does not exist on the {side} side.")
        all_lines = text.splitlines()
        start = max(1, start)
        end = min(len(all_lines), max(start, end))
        return [(n, all_lines[n - 1]) for n in range(start, end + 1)]

    def grep(self, word: str, limit: int = 40) -> list[tuple[str, int, str]]:
        """Whole-word matches in Python files on the base side (secret files excluded)."""
        if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]{1,80}", word):
            raise ViewError("find_usages takes a single identifier, such as a function name.")
        try:
            out = git.run_git(
                ["grep", "-n", "-w", "-I", "--no-color", "-e", word, self.base_sha, "--", "*.py"],
                cwd=self.repo_dir,
                timeout=60,
            )
        except git.GitError:
            return []  # git grep exits 1 when nothing matches
        hits = []
        for line in out.splitlines():
            # <sha>:<path>:<line>:<text>
            parts = line.split(":", 3)
            if len(parts) < 4 or is_secret_path(parts[1]):
                continue
            try:
                hits.append((parts[1], int(parts[2]), parts[3].strip()[:200]))
            except ValueError:
                continue
            if len(hits) >= limit:
                break
        return hits

    def log(self, path: str, limit: int = 8) -> list[git.CommitInfo]:
        return git.log(self.repo_dir, self.base_sha, limit=limit, path=clean_path(path))

    def blame(self, path: str, start: int, end: int) -> list[tuple[int, str, str, str]]:
        """(line, short sha, author, text) on the base side."""
        path = clean_path(path)
        if is_secret_path(path):
            raise ViewError(f"{path} looks like a secret file; its contents are never read.")
        try:
            out = git.run_git(
                [
                    "blame",
                    "--line-porcelain",
                    "-L",
                    f"{max(1, start)},{max(start, end)}",
                    self.base_sha,
                    "--",
                    path,
                ],
                cwd=self.repo_dir,
                timeout=60,
            )
        except git.GitError as exc:
            raise ViewError(f"Cannot blame {path} on the base side.") from exc
        rows: list[tuple[int, str, str, str]] = []
        sha = author = ""
        lineno = 0
        for line in out.splitlines():
            if line.startswith("\t"):
                rows.append((lineno, sha[:10], author, line[1:]))
            elif line.startswith("author "):
                author = line[7:]
            else:
                head = line.split(" ")
                if len(head) >= 3 and re.fullmatch(r"[0-9a-f]{40}", head[0]):
                    sha, lineno = head[0], int(head[2])
        return rows
