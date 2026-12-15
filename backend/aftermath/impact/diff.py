"""Parse unified diffs (``git diff`` output or a plain ``diff -u``) into files and hunks."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

HUNK_RE = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@ ?(.*)$")


class DiffError(ValueError):
    pass


@dataclass
class Hunk:
    old_start: int
    old_len: int
    new_start: int
    new_len: int
    section: str
    lines: list[str] = field(default_factory=list)  # each keeps its ' ', '+', '-' or '\\' prefix


@dataclass
class FileDiff:
    old_path: str | None  # None when the file is new
    new_path: str | None  # None when the file was deleted
    binary: bool = False
    hunks: list[Hunk] = field(default_factory=list)
    hidden: str | None = None  # why the content was withheld (e.g. a secret file)

    @property
    def path(self) -> str:
        return self.new_path or self.old_path or ""

    @property
    def status(self) -> str:
        if self.old_path is None:
            return "added"
        if self.new_path is None:
            return "deleted"
        if self.old_path != self.new_path:
            return "renamed"
        return "modified"

    @property
    def additions(self) -> int:
        return sum(1 for h in self.hunks for ln in h.lines if ln.startswith("+"))

    @property
    def deletions(self) -> int:
        return sum(1 for h in self.hunks for ln in h.lines if ln.startswith("-"))

    def removed_lines(self) -> set[int]:
        """Line numbers in the old file that were removed or replaced."""
        out: set[int] = set()
        for h in self.hunks:
            n = h.old_start
            for ln in h.lines:
                if ln.startswith("-"):
                    out.add(n)
                    n += 1
                elif ln.startswith(" "):
                    n += 1
        return out

    def added_lines(self) -> set[int]:
        """Line numbers in the new file that were added or replaced."""
        out: set[int] = set()
        for h in self.hunks:
            n = h.new_start
            for ln in h.lines:
                if ln.startswith("+"):
                    out.add(n)
                    n += 1
                elif ln.startswith(" "):
                    n += 1
        return out

    def render(self) -> str:
        a = f"a/{self.old_path}" if self.old_path else "/dev/null"
        b = f"b/{self.new_path}" if self.new_path else "/dev/null"
        head = [f"diff --git a/{self.old_path or self.new_path} b/{self.new_path or self.old_path}"]
        if self.old_path is None:
            head.append("new file mode 100644")
        elif self.new_path is None:
            head.append("deleted file mode 100644")
        elif self.old_path != self.new_path:
            head += [f"rename from {self.old_path}", f"rename to {self.new_path}"]
        if self.hidden:
            return "\n".join([*head, f"# content withheld: {self.hidden}"]) + "\n"
        if self.binary:
            return "\n".join([*head, f"Binary files {a} and {b} differ"]) + "\n"
        if not self.hunks:
            return "\n".join(head) + "\n"
        lines = [*head, f"--- {a}", f"+++ {b}"]
        for h in self.hunks:
            sec = f" {h.section}" if h.section else ""
            lines.append(f"@@ -{h.old_start},{h.old_len} +{h.new_start},{h.new_len} @@{sec}")
            lines += h.lines
        return "\n".join(lines) + "\n"


def _unquote(p: str) -> str:
    p = p.strip()
    if len(p) >= 2 and p[0] == p[-1] == '"':
        raw = p[1:-1].encode("latin-1", "backslashreplace").decode("unicode_escape")
        p = raw.encode("latin-1", "replace").decode("utf-8", "replace")
    return p


def _strip_prefix(p: str) -> str | None:
    p = _unquote(p.split("\t", 1)[0])
    if p == "/dev/null":
        return None
    if p.startswith(("a/", "b/")):
        return p[2:]
    return p


def _git_header_paths(line: str) -> tuple[str | None, str | None]:
    rest = line[len("diff --git ") :]
    if rest.startswith('"'):
        m = re.match(r'("(?:[^"\\]|\\.)*")\s+(.*)$', rest)
        if m:
            return _strip_prefix(m.group(1)), _strip_prefix(m.group(2))
    # Unquoted: "a/x b/x". Split on " b/" so paths with spaces still work.
    idx = rest.find(" b/")
    if idx != -1:
        return _strip_prefix(rest[:idx]), _strip_prefix(rest[idx + 1 :])
    parts = rest.split(" ")
    if len(parts) == 2:
        return _strip_prefix(parts[0]), _strip_prefix(parts[1])
    return None, None


def parse_unified(text: str) -> list[FileDiff]:
    """Parse a unified diff. Raises DiffError when nothing in it looks like a diff."""
    lines = text.replace("\r\n", "\n").split("\n")
    files: list[FileDiff] = []
    cur: FileDiff | None = None
    i = 0
    n = len(lines)
    while i < n:
        line = lines[i]
        if line.startswith("diff --git "):
            old, new = _git_header_paths(line)
            cur = FileDiff(old, new)
            files.append(cur)
            i += 1
            continue
        if cur is not None and not cur.hunks:
            if line.startswith("new file mode"):
                cur.old_path = None
            elif line.startswith("deleted file mode"):
                cur.new_path = None
            elif line.startswith("rename from "):
                cur.old_path = _unquote(line[len("rename from ") :])
            elif line.startswith("rename to "):
                cur.new_path = _unquote(line[len("rename to ") :])
            elif line.startswith("Binary files ") or line == "GIT binary patch":
                cur.binary = True
        if line.startswith("--- ") and i + 1 < n and lines[i + 1].startswith("+++ "):
            old = _strip_prefix(line[4:])
            new = _strip_prefix(lines[i + 1][4:])
            if cur is None or cur.hunks:
                cur = FileDiff(old, new)
                files.append(cur)
            else:
                cur.old_path, cur.new_path = old, new
            i += 2
            continue
        m = HUNK_RE.match(line)
        if m and cur is not None:
            old_len = int(m.group(2)) if m.group(2) is not None else 1
            new_len = int(m.group(4)) if m.group(4) is not None else 1
            hunk = Hunk(int(m.group(1)), old_len, int(m.group(3)), new_len, m.group(5).strip())
            i += 1
            o, nw = old_len, new_len
            # Count lines rather than trusting prefixes, so content that looks like a header
            # ("--- x") inside a hunk is read as content.
            while i < n and (o > 0 or nw > 0 or (i < n and lines[i].startswith("\\"))):
                ln = lines[i]
                if ln.startswith("\\"):
                    hunk.lines.append(ln)
                elif ln.startswith("+"):
                    hunk.lines.append(ln)
                    nw -= 1
                elif ln.startswith("-"):
                    hunk.lines.append(ln)
                    o -= 1
                elif ln.startswith(" ") or ln == "":
                    hunk.lines.append(ln if ln else " ")
                    o -= 1
                    nw -= 1
                else:
                    break
                i += 1
            cur.hunks.append(hunk)
            continue
        i += 1
    files = [f for f in files if f.old_path or f.new_path]
    if not files:
        raise DiffError(
            "No file changes found. Paste a unified diff (for example `git diff` output)."
        )
    return files


def apply_hunks(old: str, fd: FileDiff) -> str | None:
    """Rebuild the new file from the old one. Returns None if the context does not match."""
    src = old.split("\n")
    out: list[str] = []
    pos = 0  # 0-based index into src
    for h in fd.hunks:
        start = max(h.old_start - 1, 0) if h.old_len else h.old_start
        if start < pos or start > len(src):
            return None
        out.extend(src[pos:start])
        pos = start
        for ln in h.lines:
            if ln.startswith("\\"):
                continue
            body = ln[1:]
            if ln.startswith("+"):
                out.append(body)
                continue
            if pos >= len(src) or src[pos] != body:
                return None
            if ln.startswith(" "):
                out.append(body)
            pos += 1
    out.extend(src[pos:])
    return "\n".join(out)
