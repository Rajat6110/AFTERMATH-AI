"""Map repository paths to Python module names and resolve imports back to files."""

from __future__ import annotations

import posixpath
from collections import defaultdict

STRIP_ROOTS = ("src", "lib", "python")


def _parent(path: str) -> str:
    return posixpath.dirname(path)


class ModuleIndex:
    """Knows every Python file in a revision and how each one can be imported."""

    def __init__(self, paths: list[str]):
        self.paths = set(paths)
        self.canonical: dict[str, str] = {}
        self._by_name: dict[str, list[str]] = defaultdict(list)
        for p in sorted(self.paths):
            names = self._names_for(p)
            self.canonical[p] = names[0]
            for n in names:
                if p not in self._by_name[n]:
                    self._by_name[n].append(p)

    def is_package(self, path: str) -> bool:
        return posixpath.basename(path) == "__init__.py"

    def _names_for(self, path: str) -> list[str]:
        """Canonical name first (relative to the top package's parent), then aliases."""
        parts = path[:-3].split("/")
        if parts[-1] == "__init__":
            parts = parts[:-1]
        # Climb while the directory is a package (has __init__.py).
        root = _parent(path)
        if self.is_package(path):
            root = _parent(root)
        while root and f"{root}/__init__.py" in self.paths:
            root = _parent(root)
        depth = len([x for x in root.split("/") if x]) if root else 0
        names = []
        canonical = ".".join(parts[depth:])
        if canonical:
            names.append(canonical)
        full = ".".join(parts)
        if full and full not in names:
            names.append(full)  # namespace packages / repo-root absolute imports
        if parts and parts[0] in STRIP_ROOTS and len(parts) > 1:
            stripped = ".".join(parts[1:])
            if stripped not in names:
                names.append(stripped)
        return names or [posixpath.basename(path)[:-3]]

    def lookup(self, name: str, importer: str) -> str | None:
        """The file for module ``name``; on ambiguity prefer the one closest to the importer."""
        candidates = self._by_name.get(name)
        if not candidates:
            return None
        if len(candidates) == 1:
            return candidates[0]
        return max(candidates, key=lambda c: len(posixpath.commonpath([c, importer])))

    def resolve_absolute(self, module: str, importer: str) -> tuple[str | None, str]:
        """Longest importable prefix of ``module``. Returns (path, matched_name)."""
        parts = module.split(".")
        for i in range(len(parts), 0, -1):
            name = ".".join(parts[:i])
            path = self.lookup(name, importer)
            if path:
                return path, name
        return None, ""

    def resolve_relative(self, importer: str, level: int, module: str | None) -> str | None:
        """Resolve ``from <dots><module> import`` in path space (exact, no guessing)."""
        base = _parent(importer)
        for _ in range(level - 1):
            base = _parent(base)
        if module:
            base = posixpath.join(base, *module.split(".")) if base else "/".join(module.split("."))
        return self.file_for_dir_or_module(base)

    def file_for_dir_or_module(self, base: str) -> str | None:
        for candidate in (f"{base}.py", f"{base}/__init__.py" if base else "__init__.py"):
            if candidate in self.paths:
                return candidate
        return None

    def submodule(self, package_file: str, name: str) -> str | None:
        """``from pkg import name`` where ``name`` is itself a module of ``pkg``."""
        if not self.is_package(package_file):
            return None
        return self.file_for_dir_or_module(posixpath.join(_parent(package_file), name))
