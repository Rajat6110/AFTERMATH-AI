"""Turn parsed files into stored symbols and evidence-backed dependency edges.

Resolution rules and the confidence they produce:

* imports that resolve to a repository file ............................. high
* ``from pkg import name`` re-exported through ``pkg/__init__.py`` ........ high (followed
  to the file that defines ``name``)
* calls/bases through a local definition or an imported name ............ high
* ``self.method()`` / ``Class.method()`` inside the same class ........... medium
* ``obj.method()`` where only one method of that name exists in the repo . low
* anything else (builtins, dynamic access) is not recorded

Every edge stores the source line that creates it, so the UI can always show *why*.
"""

from __future__ import annotations

import logging
import posixpath
import re
import time
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from sqlalchemy import delete, select, update

from aftermath.analyzer.js_modules import CONFIG_NAMES, JsModuleIndex, is_js_path, js_module_name
from aftermath.analyzer.modules import ModuleIndex
from aftermath.analyzer.python_parser import ParsedFile, Reference, parse_python
from aftermath.analyzer.ts_parser import JsParsedFile, parse_js
from aftermath.db.models import DependencyEdge, File, Symbol
from aftermath.db.session import session_scope
from aftermath.ingest import git

log = logging.getLogger(__name__)

_TEST_PATH = re.compile(
    r"(^|/)(tests?|testing|__tests__)/|(^|/)test_[^/]*\.py$|_test\.py$|(^|/)conftest\.py$"
    r"|\.(test|spec)\.[cm]?[jt]sx?$"
)
MAX_EVIDENCE = 300
# Method names too generic to guess a target for by name alone.
GENERIC_METHODS = {
    "get",
    "set",
    "run",
    "call",
    "close",
    "open",
    "read",
    "write",
    "update",
    "append",
    "add",
    "send",
    "start",
    "stop",
    "copy",
    "items",
    "keys",
    "values",
    "pop",
    "load",
    "save",
    "init",
    "format",
    "join",
    "split",
    "strip",
    "encode",
    "decode",
    "parse",
    "render",
    "process",
}


def _runtime(imp) -> bool:
    """True when the import runs as soon as the module is loaded."""
    return imp.scope == "" and not imp.type_only


def _family(path: str) -> str:
    return "js" if is_js_path(path) else "py"


def is_test_path(path: str) -> bool:
    return bool(_TEST_PATH.search(path))


@dataclass
class Binding:
    """What a name in a file's namespace refers to."""

    kind: str  # module | symbol | external
    path: str | None = None  # file in the repo
    qualname: str | None = None  # symbol qualname inside that file
    external: str | None = None


@dataclass
class _EdgeDraft:
    source_path: str
    target_path: str | None
    source_qual: str  # "" = module symbol
    target_qual: str | None
    external: str | None
    type: str
    confidence: str
    line: int
    pending: str | None = None  # imported name still to be followed through re-exports
    runtime: bool = True  # False for function-level and TYPE_CHECKING-only imports


class _Resolver:
    def __init__(self, parsed: dict[str, ParsedFile], index: ModuleIndex):
        self.parsed = parsed
        self.index = index
        self.defs: dict[str, dict[str, str]] = {
            p: {s.qualname: s.kind for s in pf.symbols} for p, pf in parsed.items()
        }
        # Method-name guesses stay within one language family.
        methods: dict[tuple[str, str], list[tuple[str, str]]] = defaultdict(list)
        for p, pf in parsed.items():
            for s in pf.symbols:
                if s.kind == "method":
                    methods[(_family(p), s.name)].append((p, s.qualname))
        self.methods_by_name = methods
        self.star: dict[str, list[str]] = defaultdict(list)  # export * from "x"
        # Relative or aliased JS imports that matched no file: analyzer gaps or broken code.
        self.unresolved_js: list[str] = []
        self.js_index: JsModuleIndex | None = None
        self.bindings: dict[str, dict[str, Binding]] = {}
        self.edges: list[_EdgeDraft] = []
        self.unresolved_calls = 0

    # --- imports -----------------------------------------------------------------------
    def bind_imports(self) -> None:
        for path, pf in self.parsed.items():
            table: dict[str, Binding] = {}
            for imp in pf.imports:
                self._bind_one(path, imp, table)
            self.bindings[path] = table

    def _bind_one(self, path: str, imp, table: dict[str, Binding]) -> None:
        if imp.names is None:  # import a.b.c [as x]
            target, matched = self.index.resolve_absolute(imp.module, path)
            local = imp.alias or imp.module.split(".")[0]
            if target:
                # `import a.b` binds `a`; record the edge to the deepest resolvable module.
                bind_path = (
                    target
                    if imp.alias
                    else (self.index.lookup(imp.module.split(".")[0], path) or target)
                )
                table[local] = Binding("module", bind_path)
                self._edge(
                    path,
                    target,
                    imp.scope,
                    None,
                    None,
                    "imports",
                    "high",
                    imp.line,
                    runtime=_runtime(imp),
                )
            else:
                table[local] = Binding("external", external=imp.module)
                self._edge(
                    path,
                    None,
                    imp.scope,
                    None,
                    imp.module.split(".")[0],
                    "imports",
                    "high",
                    imp.line,
                    runtime=_runtime(imp),
                )
            return

        # from X import a, b
        if imp.level:
            base = self.index.resolve_relative(path, imp.level, imp.module)
            ext = None
        else:
            base, matched = self.index.resolve_absolute(imp.module or "", path)
            if base and matched != imp.module:
                # Only a prefix resolved (e.g. `from pkg.missing import x`): treat as unresolved.
                base = None
            ext = None if base else (imp.module or "").split(".")[0]

        for name, asname in imp.names:
            local = asname or name
            if name == "*":
                if base:
                    self._edge(
                        path,
                        base,
                        imp.scope,
                        None,
                        None,
                        "imports",
                        "high",
                        imp.line,
                        runtime=_runtime(imp),
                    )
                    for qual in self.defs.get(base, {}):
                        if "." not in qual and not qual.startswith("_"):
                            table.setdefault(qual, Binding("symbol", base, qual))
                continue
            if base is None:
                if ext:
                    table[local] = Binding("external", external=f"{imp.module}.{name}")
                    self._edge(
                        path,
                        None,
                        imp.scope,
                        None,
                        ext,
                        "imports",
                        "high",
                        imp.line,
                        runtime=_runtime(imp),
                    )
                continue
            sub = self.index.submodule(base, name)
            if sub:
                table[local] = Binding("module", sub)
                self._edge(
                    path,
                    sub,
                    imp.scope,
                    None,
                    None,
                    "imports",
                    "high",
                    imp.line,
                    runtime=_runtime(imp),
                )
                continue
            table[local] = Binding("symbol", base, name)
            self._edge(
                path,
                base,
                imp.scope,
                None,
                None,
                "imports",
                "high",
                imp.line,
                pending_symbol=name,
                runtime=_runtime(imp),
            )

    def bind_js(self) -> None:
        """Bindings and import edges for JavaScript / TypeScript files.

        An import edge stays on the file the import names (a barrel ``index.ts`` included):
        loading that file is a real dependency. It points at a symbol only when that file
        defines the name itself; calls through a re-export still resolve to the defining
        function, through the bindings.
        """
        assert self.js_index is not None
        js = {p: pf for p, pf in self.parsed.items() if isinstance(pf, JsParsedFile)}

        def own_export(target: str, name: str) -> str | None:
            """The definition ``name`` refers to when ``target`` defines it itself."""
            pf = js.get(target)
            local = pf.exports.get(name, name) if pf else name
            return local if local in self.defs.get(target, {}) else None

        for path, pf in js.items():
            table = self.bindings.setdefault(path, {})
            # Exports under another name (export default main; export { a as b }).
            for exported, local in pf.exports.items():
                if exported != local and local in self.defs[path]:
                    table.setdefault(exported, Binding("symbol", path, local))
            for imp in pf.js_imports:
                target, package = self.js_index.resolve(path, imp.specifier)
                runtime = not imp.type_only and not imp.scope

                def edge(tgt, tgt_qual, external, imp=imp, runtime=runtime, path=path):
                    self._edge(
                        path, tgt, imp.scope, tgt_qual, external, "imports", "high", imp.line,
                        runtime=runtime,
                    )  # fmt: skip

                if target is None:
                    if not package:
                        self.unresolved_js.append(f"{path}:{imp.line} {imp.specifier}")
                    if package:
                        edge(None, None, package)
                        for _, local in imp.names:
                            if imp.kind not in ("reexport", "reexport_all"):
                                table.setdefault(local, Binding("external", external=package))
                    continue
                if imp.kind == "reexport_all":
                    self.star[path].append(target)
                    edge(target, None, None)
                    # export * re-exports every name the target defines (not its default).
                    exported = js[target].exports if target in js else {}
                    for name, local in exported.items():
                        if name != "default" and local in self.defs.get(target, {}):
                            edge(target, local, None)
                    continue
                if imp.kind == "side_effect" or not imp.names:
                    edge(target, None, None)
                    continue
                for name, local in imp.names:
                    if name == "*":
                        table[local] = Binding("module", target)
                        edge(target, None, None)
                        continue
                    table[local] = Binding("symbol", target, name)
                    edge(target, own_export(target, name), None)

    def resolve_reexports(self) -> None:
        """Point ``from pkg import name`` edges at the file that really defines ``name``."""
        for e in self.edges:
            if e.pending is None or e.target_path is None:
                continue
            path, qual = self._follow(e.target_path, e.pending)
            if qual is not None:
                e.target_path, e.target_qual = path, qual
        for table in self.bindings.values():
            for b in table.values():
                if b.kind == "symbol" and b.path and b.qualname:
                    path, qual = self._follow(b.path, b.qualname)
                    if qual is not None:
                        b.path, b.qualname = path, qual
                    elif path != b.path:
                        b.path = path

    def _follow(self, path: str, name: str, depth: int = 0) -> tuple[str, str | None]:
        if name in self.defs.get(path, {}):
            return path, name
        if depth >= 6:
            return path, None
        b = self.bindings.get(path, {}).get(name)
        if (
            b
            and b.kind == "symbol"
            and b.path
            and b.qualname
            and (b.path, b.qualname) != (path, name)
        ):
            return self._follow(b.path, b.qualname, depth + 1)
        if b and b.kind == "module" and b.path:
            return b.path, None
        for target in self.star.get(path, ()):  # export * from "./x"
            found, qual = self._follow(target, name, depth + 1)
            if qual is not None:
                return found, qual
        return path, None

    # --- calls and bases ---------------------------------------------------------------
    def resolve_references(self) -> None:
        for path, pf in self.parsed.items():
            for ref in pf.calls:
                self._reference(path, ref, "calls")
            for ref in pf.bases:
                self._reference(path, ref, "inherits")
            for ref in pf.registrations:
                # The decorator receives the function when the module is imported.
                self._edge(path, path, "", ref.target, None, "calls", "medium", ref.line)

    def add_fixture_edges(self) -> None:
        """pytest injects fixtures by parameter name: link each test (and fixture) to them.

        A fixture is looked up the way pytest does: the same file first, then ``conftest.py``
        in the file's directory and each parent directory.
        """
        fixtures: dict[str, dict[str, str]] = {}
        for path, pf in self.parsed.items():
            found = {s.name: s.qualname for s in pf.symbols if s.is_fixture and not s.parent}
            if found:
                fixtures[path] = found

        def lookup(path: str, name: str) -> tuple[str, str] | None:
            if name in fixtures.get(path, {}):
                return path, fixtures[path][name]
            d = posixpath.dirname(path)
            while True:
                conftest = posixpath.join(d, "conftest.py") if d else "conftest.py"
                if name in fixtures.get(conftest, {}):
                    return conftest, fixtures[conftest][name]
                if not d:
                    return None
                d = posixpath.dirname(d)

        for path, pf in self.parsed.items():
            if not (is_test_path(path) or path in fixtures):
                continue
            for s in pf.symbols:
                if not (s.is_fixture or s.name.startswith("test")) or s.kind == "class":
                    continue
                for name in s.params:
                    hit = lookup(path, name)
                    if hit and hit != (path, s.qualname):
                        self._edge(
                            path, hit[0], s.qualname, hit[1], None, "calls", "high", s.start_line
                        )

    def _enclosing_class(self, path: str, scope: str) -> str | None:
        parts = scope.split(".") if scope else []
        for i in range(len(parts), 0, -1):
            q = ".".join(parts[:i])
            if self.defs[path].get(q) == "class":
                return q
        return None

    def _reference(self, path: str, ref: Reference, kind: str) -> None:
        parts = ref.target.split(".")
        head, rest = parts[0], parts[1:]
        local_defs = self.defs[path]

        if head in ("self", "cls", "this") and rest:
            cls = self._enclosing_class(path, ref.scope)
            if cls and f"{cls}.{rest[0]}" in local_defs:
                self._edge(
                    path, path, ref.scope, f"{cls}.{rest[0]}", None, kind, "medium", ref.line
                )
                return
            return self._guess_method(path, ref, rest[-1], kind)

        # Local definition (innermost scope first, then module level).
        scope_parts = ref.scope.split(".") if ref.scope else []
        for i in range(len(scope_parts), -1, -1):
            prefix = ".".join(scope_parts[:i])
            qual = f"{prefix}.{head}" if prefix else head
            if qual in local_defs:
                target = qual
                conf = "high"
                if rest and f"{qual}.{rest[0]}" in local_defs:
                    target, conf = f"{qual}.{rest[0]}", "medium"
                self._edge(path, path, ref.scope, target, None, kind, conf, ref.line)
                return

        b = self.bindings.get(path, {}).get(head)
        if b is None:
            if rest:
                self._guess_method(path, ref, rest[-1], kind)
            return
        if b.kind == "external":
            return  # import edge already records the dependency on the package
        if b.kind == "symbol" and b.path:
            target = b.qualname
            conf = "high"
            if rest and target and f"{target}.{rest[0]}" in self.defs.get(b.path, {}):
                target, conf = f"{target}.{rest[0]}", "medium"
            if target and target in self.defs.get(b.path, {}):
                self._edge(path, b.path, ref.scope, target, None, kind, conf, ref.line)
            else:
                self._edge(path, b.path, ref.scope, None, None, kind, "medium", ref.line)
            return
        if b.kind == "module" and b.path:
            mod_path = b.path
            # Walk submodules: pkg.sub.func
            i = 0
            while i < len(rest):
                sub = self.index.submodule(mod_path, rest[i])
                if not sub:
                    break
                mod_path, i = sub, i + 1
            remaining = rest[i:]
            if not remaining:
                self._edge(path, mod_path, ref.scope, None, None, kind, "high", ref.line)
                return
            mod_path, qual = self._follow(mod_path, remaining[0])
            if qual is None:
                self._edge(path, mod_path, ref.scope, None, None, kind, "medium", ref.line)
                return
            conf = "high"
            if len(remaining) > 1 and f"{qual}.{remaining[1]}" in self.defs.get(mod_path, {}):
                qual, conf = f"{qual}.{remaining[1]}", "medium"
            self._edge(path, mod_path, ref.scope, qual, None, kind, conf, ref.line)

    def _guess_method(self, path: str, ref: Reference, name: str, kind: str) -> None:
        candidates = self.methods_by_name.get((_family(path), name), [])
        if (
            kind == "calls"
            and len(candidates) == 1
            and not name.startswith("__")
            and len(name) > 3
            and name not in GENERIC_METHODS
        ):
            target_path, qual = candidates[0]
            self._edge(path, target_path, ref.scope, qual, None, kind, "low", ref.line)
        else:
            self.unresolved_calls += 1

    # --- helpers -----------------------------------------------------------------------
    def _edge(
        self,
        src,
        tgt,
        src_qual,
        tgt_qual,
        external,
        typ,
        conf,
        line,
        pending_symbol: str | None = None,
        runtime: bool = True,
    ) -> None:
        self.edges.append(
            _EdgeDraft(
                src, tgt, src_qual, tgt_qual, external, typ, conf, line, pending_symbol, runtime
            )
        )

    def add_test_edges(self) -> None:
        """A test file exercises every non-test file it imports, calls into or subclasses."""
        seen: set[tuple[str, str]] = set()
        for e in list(self.edges):
            if (
                e.type in ("imports", "calls", "inherits")
                and e.target_path
                and e.target_path != e.source_path
                and is_test_path(e.source_path)
                and not is_test_path(e.target_path)
                and (e.source_path, e.target_path) not in seen
            ):
                seen.add((e.source_path, e.target_path))
                conf = "high" if e.confidence == "high" else "medium"
                self.edges.append(
                    _EdgeDraft(e.source_path, e.target_path, "", None, None, "tests", conf, e.line)
                )


ANALYSED_LANGUAGES = ("Python", "JavaScript", "TypeScript")


def analyze_revision(revision_id: int, repo_dir: Path, progress=None) -> dict[str, Any]:
    """Parse every indexed Python, JavaScript and TypeScript file and store symbols and edges."""
    t0 = time.perf_counter()
    with session_scope() as s:
        s.execute(delete(DependencyEdge).where(DependencyEdge.revision_id == revision_id))
        s.execute(update(Symbol).where(Symbol.revision_id == revision_id).values(parent_id=None))
        s.execute(delete(Symbol).where(Symbol.revision_id == revision_id))
        rows = s.execute(
            select(File.id, File.path, File.content_hash, File.language).where(
                File.revision_id == revision_id, File.excluded_reason.is_(None)
            )
        ).all()
        s.execute(
            update(File)
            .where(
                File.revision_id == revision_id,
                File.excluded_reason.is_(None),
                File.language.not_in(ANALYSED_LANGUAGES),
            )
            .values(parse_status="unsupported")
        )

    code = [(fid, path, sha) for fid, path, sha, lang in rows if lang in ANALYSED_LANGUAGES]
    configs = [
        (path, sha)
        for _, path, sha, _ in rows
        if posixpath.basename(path) in (*CONFIG_NAMES, "package.json")
    ]
    file_ids = {path: fid for fid, path, _ in code}
    sources: dict[str, list[str]] = {}
    parsed: dict[str, ParsedFile] = {}
    config_text: dict[str, str] = {}
    with git.BlobReader(repo_dir) as reader:
        for i, (_, path, sha) in enumerate(code):
            text = reader.read(sha).decode("utf-8", errors="replace")
            sources[path] = text.splitlines()
            parsed[path] = parse_js(text, path) if is_js_path(path) else parse_python(text, path)
            if progress and i % 100 == 0:
                progress.update(
                    "analyzing",
                    88 + int(6 * i / max(1, len(code))),
                    f"Parsed {i}/{len(code)} source files",
                )
        for path, sha in configs:
            config_text[path] = reader.read(sha).decode("utf-8", errors="replace")
    t_parse = time.perf_counter() - t0

    py_paths = [p for p in parsed if not is_js_path(p)]
    js_paths = [p for p in parsed if is_js_path(p)]
    index = ModuleIndex(py_paths)
    resolver = _Resolver(parsed, index)
    js_index = JsModuleIndex(js_paths, None)
    for path, text in sorted(config_text.items()):
        if posixpath.basename(path) == "package.json":
            js_index.add_package(path, text)
        else:
            js_index.add_config(path, text)
    resolver.js_index = js_index
    resolver.bind_imports()
    resolver.bind_js()
    resolver.resolve_reexports()
    resolver.resolve_references()
    resolver.add_fixture_edges()
    resolver.add_test_edges()

    with session_scope() as s:
        # Symbols: one module symbol per file, then its definitions (parents first).
        sym_ids: dict[tuple[str, str], int] = {}
        for path, pf in parsed.items():
            module_name = js_module_name(path) if is_js_path(path) else index.canonical[path]
            test_file = is_test_path(path)
            mod = Symbol(
                revision_id=revision_id,
                file_id=file_ids[path],
                name=module_name.split(".")[-1],
                qualified_name=module_name,
                kind="module",
                start_line=1,
                end_line=max(1, len(sources[path])),
                is_public=True,
                is_test=test_file,
            )
            s.add(mod)
            objs: list[tuple[str, Symbol, str | None]] = []
            for ps in pf.symbols:
                sym = Symbol(
                    revision_id=revision_id,
                    file_id=file_ids[path],
                    name=ps.name,
                    qualified_name=f"{module_name}.{ps.qualname}" if module_name else ps.qualname,
                    kind=ps.kind,
                    start_line=ps.start_line,
                    end_line=ps.end_line,
                    signature=ps.signature,
                    docstring=ps.docstring,
                    is_public=not any(
                        p.startswith("_") and not p.startswith("__") for p in ps.qualname.split(".")
                    ),
                    is_test=test_file
                    and (ps.name.startswith("test") or ps.name.startswith("Test")),
                )
                s.add(sym)
                objs.append((ps.qualname, sym, ps.parent))
            s.flush()
            sym_ids[(path, "")] = mod.id
            for qual, sym, _ in objs:
                sym_ids[(path, qual)] = sym.id
            for _qual, sym, parent in objs:
                sym.parent_id = sym_ids.get((path, parent)) if parent else mod.id

        seen: set[tuple] = set()
        batch: list[dict[str, Any]] = []
        type_counts: Counter[str] = Counter()
        for e in resolver.edges:
            src_sym = sym_ids.get((e.source_path, e.source_qual)) or sym_ids[(e.source_path, "")]
            tgt_sym = sym_ids.get((e.target_path, e.target_qual or "")) if e.target_path else None
            key = (src_sym, e.target_path, tgt_sym, e.external, e.type, e.runtime)
            if key in seen:
                continue
            seen.add(key)
            lines = sources[e.source_path]
            evidence = lines[e.line - 1].strip() if 0 < e.line <= len(lines) else ""
            batch.append(
                {
                    "revision_id": revision_id,
                    "source_file_id": file_ids[e.source_path],
                    "target_file_id": file_ids.get(e.target_path) if e.target_path else None,
                    "source_symbol_id": src_sym,
                    "target_symbol_id": tgt_sym,
                    "target_external": e.external,
                    "relationship_type": e.type,
                    "confidence": e.confidence,
                    "line": e.line,
                    "evidence": evidence[:MAX_EVIDENCE],
                    "runtime": e.runtime,
                }
            )
            type_counts[e.type] += 1
        for start in range(0, len(batch), 1000):
            s.execute(DependencyEdge.__table__.insert(), batch[start : start + 1000])

        failed = [p for p, pf in parsed.items() if pf.error]
        partial = [p for p, pf in parsed.items() if getattr(pf, "warning", None) and not pf.error]
        ok = [file_ids[p] for p, pf in parsed.items() if not pf.error and p not in partial]
        if ok:
            for start in range(0, len(ok), 1000):
                s.execute(
                    update(File)
                    .where(File.id.in_(ok[start : start + 1000]))
                    .values(parse_status="ok")
                )
        if partial:
            s.execute(
                update(File)
                .where(File.id.in_([file_ids[p] for p in partial]))
                .values(parse_status="partial")
            )
        if failed:
            s.execute(
                update(File)
                .where(File.id.in_([file_ids[p] for p in failed]))
                .values(parse_status="failed")
            )

    summary = {
        "python_files": len(py_paths),
        "js_files": len(js_paths),
        "parse_failed": len(failed),
        "parse_errors": {p: parsed[p].error for p in failed[:20]},
        "parse_partial": len(partial),
        "parse_warnings": {p: parsed[p].warning for p in partial[:20]},
        "symbols": len(sym_ids),
        "edges_by_type": dict(type_counts),
        "unresolved_calls": resolver.unresolved_calls,
        "unresolved_js_imports": len(resolver.unresolved_js),
        "unresolved_js_examples": resolver.unresolved_js[:10],
        "parse_seconds": round(t_parse, 3),
        "total_seconds": round(time.perf_counter() - t0, 3),
    }
    log.info("analyzed revision %s: %s", revision_id, summary)
    return summary
