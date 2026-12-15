"""Resolving JavaScript / TypeScript module specifiers to files in the repository.

Handles relative paths (with or without extension, ``index`` files, ``.js`` specifiers that
name ``.ts`` sources), ``tsconfig.json`` / ``jsconfig.json`` ``baseUrl`` and ``paths`` aliases
(the nearest config above the importing file), and workspace packages (a ``package.json``
``name`` inside the repository). Anything else is an external package.
"""

from __future__ import annotations

import json
import posixpath
import re
from dataclasses import dataclass, field

from aftermath.analyzer.ts_parser import JS_EXTENSIONS

RESOLVE_ORDER = (".ts", ".tsx", ".d.ts", ".mts", ".cts", ".js", ".jsx", ".mjs", ".cjs")
CONFIG_NAMES = ("tsconfig.json", "jsconfig.json")


def strip_jsonc(text: str) -> str:
    """JSON with comments and trailing commas (tsconfig style) to plain JSON."""
    out, i, n = [], 0, len(text)
    in_str = False
    while i < n:
        c = text[i]
        if in_str:
            out.append(c)
            if c == "\\" and i + 1 < n:
                out.append(text[i + 1])
                i += 2
                continue
            if c == '"':
                in_str = False
            i += 1
        elif c == '"':
            in_str = True
            out.append(c)
            i += 1
        elif text.startswith("//", i):
            j = text.find("\n", i)
            i = n if j < 0 else j
        elif text.startswith("/*", i):
            j = text.find("*/", i + 2)
            i = n if j < 0 else j + 2
        else:
            out.append(c)
            i += 1
    return re.sub(r",(\s*[}\]])", r"\1", "".join(out))


def load_json(text: str | None) -> dict:
    if not text:
        return {}
    try:
        data = json.loads(strip_jsonc(text))
    except (ValueError, RecursionError):
        return {}
    return data if isinstance(data, dict) else {}


@dataclass
class _Config:
    dir: str
    base: str | None  # baseUrl, repository-relative
    paths: list[tuple[str, list[str]]] = field(default_factory=list)


def package_name(spec: str) -> str:
    """The npm package a bare specifier names: ``@scope/pkg`` or ``pkg``."""
    parts = spec.split("/")
    return "/".join(parts[:2]) if spec.startswith("@") and len(parts) > 1 else parts[0]


class JsModuleIndex:
    def __init__(self, files: list[str], read):
        """``files``: JS/TS paths in the graph; ``read(path)``: text of other repository files."""
        self.files = set(files)
        self.configs: list[_Config] = []
        self.packages: dict[str, tuple[str, dict]] = {}

    def add_config(self, path: str, text: str | None) -> None:
        data = load_json(text)
        opts = data.get("compilerOptions") or {}
        if not isinstance(opts, dict):
            return
        d = posixpath.dirname(path)
        base = opts.get("baseUrl")
        base_dir = posixpath.normpath(posixpath.join(d, base)) if isinstance(base, str) else None
        paths = []
        for pattern, targets in (opts.get("paths") or {}).items():
            if isinstance(targets, list):
                paths.append((pattern, [t for t in targets if isinstance(t, str)]))
        if base_dir is not None or paths:
            self.configs.append(_Config(d, base_dir, paths))

    def add_package(self, path: str, text: str | None) -> None:
        data = load_json(text)
        name = data.get("name")
        if isinstance(name, str) and name:
            self.packages[name] = (posixpath.dirname(path), data)

    def _config_for(self, importer: str) -> _Config | None:
        best: _Config | None = None
        for c in self.configs:
            inside = c.dir in ("", ".") or importer.startswith(c.dir.rstrip("/") + "/")
            if inside and (best is None or len(c.dir) > len(best.dir)):
                best = c
        return best

    def file_for(self, base: str) -> str | None:
        base = posixpath.normpath(base) if base else ""
        base = "" if base == "." else base
        if base.startswith("../"):
            return None
        if base in self.files:
            return base
        stem = base
        for ext in (".js", ".jsx", ".mjs", ".cjs"):
            if base.endswith(ext):  # ESM TypeScript writes ./x.js for x.ts
                stem = base[: -len(ext)]
                break
        for ext in RESOLVE_ORDER:
            if stem + ext in self.files:
                return stem + ext
        for ext in RESOLVE_ORDER:
            cand = posixpath.join(base, "index" + ext) if base else "index" + ext
            if cand in self.files:
                return cand
        return None

    def resolve(self, importer: str, spec: str) -> tuple[str | None, str | None]:
        """(file, None) inside the repository, (None, package) for a dependency, (None, None)."""
        spec = spec.split("?")[0]
        if spec.startswith("."):
            return self.file_for(posixpath.join(posixpath.dirname(importer), spec)), None
        if spec.startswith("/"):
            return self.file_for(spec.lstrip("/")), None
        cfg = self._config_for(importer)
        if cfg is not None:
            for pattern, targets in cfg.paths:
                m = _match(pattern, spec)
                if m is None:
                    continue
                root = cfg.base if cfg.base is not None else cfg.dir
                for t in targets:
                    found = self.file_for(posixpath.join(root, t.replace("*", m)))
                    if found:
                        return found, None
            if cfg.base is not None:
                found = self.file_for(posixpath.join(cfg.base, spec))
                if found:
                    return found, None
        name = package_name(spec)
        if name in self.packages:
            pkg_dir, data = self.packages[name]
            rest = spec[len(name) :].lstrip("/")
            if rest:
                for cand in (posixpath.join(pkg_dir, rest), posixpath.join(pkg_dir, "src", rest)):
                    found = self.file_for(cand)
                    if found:
                        return found, None
            else:
                for key in ("source", "types", "typings", "module", "main"):
                    entry = data.get(key)
                    if isinstance(entry, str):
                        found = self.file_for(posixpath.join(pkg_dir, entry))
                        if found:
                            return found, None
                for cand in (
                    posixpath.join(pkg_dir, "src", "index"),
                    posixpath.join(pkg_dir, "index"),
                ):
                    found = self.file_for(cand)
                    if found:
                        return found, None
        return None, name


def _match(pattern: str, spec: str) -> str | None:
    """What ``*`` matched when ``spec`` fits a tsconfig ``paths`` pattern ("" for exact)."""
    if "*" not in pattern:
        return "" if pattern == spec else None
    prefix, _, suffix = pattern.partition("*")
    if spec.startswith(prefix) and spec.endswith(suffix) and len(spec) >= len(prefix) + len(suffix):
        return spec[len(prefix) : len(spec) - len(suffix)]
    return None


def is_js_path(path: str) -> bool:
    return path.endswith(JS_EXTENSIONS)


def js_module_name(path: str) -> str:
    """A readable module name: the path without its extension (``src/app/Cart``)."""
    for ext in (".d.ts", *JS_EXTENSIONS):
        if path.endswith(ext):
            return path[: -len(ext)]
    return path
