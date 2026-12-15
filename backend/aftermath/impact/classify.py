"""Turn a file diff plus the old and new source into a list of changed symbols."""

from __future__ import annotations

from dataclasses import dataclass

from aftermath.analyzer.ts_parser import JS_EXTENSIONS
from aftermath.impact.diff import FileDiff
from aftermath.impact.outline import Def, Outline, outline
from aftermath.impact.ts_outline import ts_outline

# A change that alters what code does or how it is called. "cosmetic" (comments, docstrings,
# formatting) is recorded but never seeds the blast cone.
BREAKING = {"removed", "renamed", "signature_changed", "moved"}


@dataclass
class Change:
    path: str  # file the symbol lives in after the change (old path if removed)
    qualname: str  # "" = module-level code
    kind: str  # module | class | function | method
    change_kind: str
    is_public: bool = True
    old_path: str | None = None
    old_name: str | None = None
    old_signature: str | None = None
    new_signature: str | None = None
    old_start: int | None = None
    old_end: int | None = None
    new_start: int | None = None
    new_end: int | None = None
    shape: str | None = None  # for cross-file move detection

    @property
    def seed_path(self) -> str:
        """Where this symbol lived before the change (what dependants referenced)."""
        return self.old_path or self.path

    @property
    def seed_name(self) -> str:
        return self.old_name if self.old_name is not None else self.qualname


@dataclass
class FileChanges:
    changes: list[Change]
    parse_error: str | None = None


def outline_for(path: str, source: str) -> Outline:
    """The outline for the file's language."""
    if path.endswith(JS_EXTENSIONS):
        return ts_outline(source, path)
    return outline(source)


def _touched(o: Outline, lines: set[int], source: str) -> tuple[set[str], bool]:
    """Innermost definitions containing any of ``lines``; flag for module-level lines.

    Blank lines between definitions do not count as module-level code: removing a
    method usually takes the blank line after it along.
    """
    text = source.splitlines()
    quals: set[str] = set()
    module = False
    for ln in lines:
        d = o.innermost(ln)
        if d is None:
            if 0 < ln <= len(text) and text[ln - 1].strip():
                module = True
        else:
            quals.add(d.qualname)
    return quals, module


def _change(
    path: str, d: Def, kind: str, *, old: Def | None = None, new: Def | None = None
) -> Change:
    return Change(
        path=path,
        qualname=d.qualname,
        kind=d.kind,
        change_kind=kind,
        is_public=d.is_public,
        old_signature=old.signature if old else None,
        new_signature=new.signature if new else None,
        old_start=old.start if old else None,
        old_end=old.end if old else None,
        new_start=new.start if new else None,
        new_end=new.end if new else None,
        shape=d.shape,
    )


def classify_file(fd: FileDiff, old_src: str | None, new_src: str | None) -> FileChanges:
    old = outline_for(fd.old_path or fd.path, old_src) if old_src is not None else None
    new = outline_for(fd.path, new_src) if new_src is not None else None
    errors = [f"{side}: {o.error}" for side, o in (("old", old), ("new", new)) if o and not o.ok]
    old = old if old and old.ok else None
    new = new if new and new.ok else None
    path = fd.path
    out: list[Change] = []

    if fd.status == "deleted":
        if old:
            out += [_change(path, d, "removed", old=d) for d in old.defs.values()]
        out.append(Change(path, "", "module", "removed"))
        return FileChanges(out, "; ".join(errors) or None)
    if fd.status == "added":
        if new:
            out += [_change(path, d, "added", new=d) for d in new.defs.values()]
        out.append(Change(path, "", "module", "added"))
        return FileChanges(out, "; ".join(errors) or None)
    if fd.status == "renamed":
        # Every importer of the old module path is affected, whatever changed inside.
        out.append(Change(path, "", "module", "moved", old_path=fd.old_path))

    removed_lines = fd.removed_lines()
    added_lines = fd.added_lines()
    old_q, old_mod = (
        _touched(old, removed_lines, old_src or "") if old else (set(), bool(removed_lines))
    )
    new_q, new_mod = (
        _touched(new, added_lines, new_src or "") if new else (set(), bool(added_lines))
    )
    old_defs = old.defs if old else {}
    new_defs = new.defs if new else {}

    removed: list[Def] = []
    added: list[Def] = []
    for q in sorted(old_q | new_q):
        o, n = old_defs.get(q), new_defs.get(q)
        if o and n:
            if o.signature != n.signature:
                out.append(_change(path, n, "signature_changed", old=o, new=n))
            elif o.own != n.own:
                out.append(_change(path, n, "body_changed", old=o, new=n))
            else:
                out.append(_change(path, n, "cosmetic", old=o, new=n))
        elif o:
            removed.append(o)
        elif n:
            added.append(n)

    # Same parent, same kind, same body under a different name: a rename.
    for o in list(removed):
        match = next(
            (n for n in added if n.kind == o.kind and n.parent == o.parent and n.shape == o.shape),
            None,
        )
        if match:
            removed.remove(o)
            added.remove(match)
            c = _change(path, match, "renamed", old=o, new=match)
            c.old_name = o.qualname
            out.append(c)
    out += [_change(path, d, "removed", old=d) for d in removed]
    out += [_change(path, d, "added", new=d) for d in added]

    if (old_mod or new_mod) and fd.status != "renamed":
        if old is None or new is None:
            mod_kind = "body_changed"
        else:
            mod_kind = "cosmetic" if old.module_own == new.module_own else "body_changed"
        out.append(Change(path, "", "module", mod_kind))
    if errors and not out:
        # Unparseable on one side: fall back to "the module changed".
        out.append(Change(path, "", "module", "body_changed"))
    return FileChanges(out, "; ".join(errors) or None)


def detect_moves(changes: list[Change]) -> None:
    """A symbol removed from one file and added to another under the same name is a move."""
    removed = [c for c in changes if c.change_kind == "removed" and c.qualname]
    added = [c for c in changes if c.change_kind == "added" and c.qualname]
    leaf = lambda c: c.qualname.split(".")[-1]  # noqa: E731
    for r in removed:
        candidates = [
            a for a in added if a.path != r.path and a.kind == r.kind and leaf(a) == leaf(r)
        ]
        # Prefer an identical body when several files gained a symbol with that name.
        match = next((a for a in candidates if a.shape == r.shape), None) or (
            candidates[0] if len(candidates) == 1 else None
        )
        if match:
            added.remove(match)
            match.change_kind = "moved"
            match.old_path = r.path
            match.old_name = r.qualname
            match.old_signature = r.old_signature
            match.old_start, match.old_end = r.old_start, r.old_end
            r.change_kind = "_merged"
    changes[:] = [c for c in changes if c.change_kind != "_merged"]
