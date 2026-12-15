"""Blast cone: reverse reachability over the symbol dependency graph.

Starting from the symbols a change touches (the *seeds*), walk dependency edges backwards
(caller ← callee, importer ← imported, subclass ← base) and record, for every reached symbol,
the shortest chain of edges back to a seed. A chain is *confirmed* when every edge in it was
resolved with high or medium confidence, and *inferred* otherwise.
"""

from __future__ import annotations

import heapq
import threading
from dataclasses import dataclass, field

from sqlalchemy import select
from sqlalchemy.orm import Session

from aftermath.analyzer.pipeline import ANALYSED_LANGUAGES, is_test_path
from aftermath.db.models import DependencyEdge, File, Revision, Symbol

WALKED = ("imports", "calls", "inherits")


@dataclass
class SymbolIndex:
    # target symbol -> [(source symbol, edge id, type, confidence)]
    rev: dict[int, list[tuple[int, int, str, str]]] = field(default_factory=dict)
    sym_file: dict[int, int] = field(default_factory=dict)
    syms_by_file: dict[int, list[int]] = field(default_factory=dict)
    sym_parent: dict[int, int | None] = field(default_factory=dict)
    sym_kind: dict[int, str] = field(default_factory=dict)
    sym_rel: dict[int, str] = field(default_factory=dict)  # qualname relative to its module
    file_path: dict[int, str] = field(default_factory=dict)
    module_sym: dict[int, int] = field(default_factory=dict)  # file id -> module symbol
    by_rel: dict[tuple[str, str], int] = field(default_factory=dict)  # (path, rel qual) -> id

    def path_of(self, sym: int) -> str:
        return self.file_path[self.sym_file[sym]]

    def label(self, sym: int) -> str:
        path = self.path_of(sym)
        rel = self.sym_rel.get(sym, "")
        return f"{path}::{rel}" if rel else path

    def lookup(self, path: str, rel: str) -> tuple[int | None, bool]:
        """The symbol for ``rel`` in ``path``; else its nearest enclosing symbol (approximate)."""
        sym = self.by_rel.get((path, rel))
        if sym is not None:
            return sym, True
        parts = rel.split(".") if rel else []
        while parts:
            parts.pop()
            sym = self.by_rel.get((path, ".".join(parts)))
            if sym is not None:
                return sym, False
        return None, False


_cache: dict[tuple[int, str], SymbolIndex] = {}
_lock = threading.Lock()


def get_symbol_index(session: Session, revision_id: int) -> SymbolIndex:
    rev = session.get(Revision, revision_id)
    key = (revision_id, str(rev.scanned_at if rev else ""))
    with _lock:
        if key in _cache:
            return _cache[key]
    idx = build_symbol_index(session, revision_id)
    with _lock:
        for k in [k for k in _cache if k[0] == revision_id]:
            del _cache[k]
        _cache[key] = idx
        while len(_cache) > 4:
            _cache.pop(next(iter(_cache)))
    return idx


def build_symbol_index(session: Session, revision_id: int) -> SymbolIndex:
    idx = SymbolIndex()
    files = session.execute(
        select(File.id, File.path).where(
            File.revision_id == revision_id, File.language.in_(ANALYSED_LANGUAGES)
        )
    ).all()
    idx.file_path = dict(files)
    rows = session.execute(
        select(
            Symbol.id, Symbol.file_id, Symbol.parent_id, Symbol.kind, Symbol.qualified_name
        ).where(Symbol.revision_id == revision_id)
    ).all()
    module_qn: dict[int, str] = {}
    for sid, fid, _, kind, qn in rows:
        if kind == "module":
            idx.module_sym[fid] = sid
            module_qn[fid] = qn
    for sid, fid, parent, kind, qn in rows:
        if fid not in idx.file_path:
            continue
        mod = module_qn.get(fid, "")
        if kind == "module":
            rel = ""
        elif mod and qn.startswith(mod + "."):
            rel = qn[len(mod) + 1 :]
        else:
            rel = qn
        idx.sym_file[sid] = fid
        idx.syms_by_file.setdefault(fid, []).append(sid)
        idx.sym_parent[sid] = parent
        idx.sym_kind[sid] = kind
        idx.sym_rel[sid] = rel
        idx.by_rel.setdefault((idx.file_path[fid], rel), sid)
    edges = session.execute(
        select(
            DependencyEdge.id,
            DependencyEdge.source_symbol_id,
            DependencyEdge.target_symbol_id,
            DependencyEdge.relationship_type,
            DependencyEdge.confidence,
        ).where(
            DependencyEdge.revision_id == revision_id,
            DependencyEdge.relationship_type.in_(WALKED),
            DependencyEdge.target_symbol_id.is_not(None),
        )
    ).all()
    for eid, src, tgt, typ, conf in edges:
        if src == tgt or src not in idx.sym_file:
            continue
        idx.rev.setdefault(tgt, []).append((src, eid, typ, conf))
    return idx


@dataclass
class Reach:
    sym: int
    depth: int
    inferred: bool
    seed: int
    parent: int | None = None
    edge: int | None = None
    via: str | None = None  # calls | imports | inherits | subclass | uses-class
    confidence: str | None = None


@dataclass
class Cone:
    reached: dict[int, Reach]
    truncated: bool = False


CONSTRUCTORS = {"__init__", "__new__", "__post_init__"}


def blast_cone(
    idx: SymbolIndex,
    seeds: list[int],
    *,
    max_depth: int = 3,
    max_nodes: int = 50_000,
    class_fallback: set[int] | None = None,
) -> Cone:
    """Walk dependency edges backwards from ``seeds``.

    Depth counts files, not symbols: a hop to code in the same file is free, so a helper's
    in-file callers stay at depth 0 and the file that imports them is depth 1.

    ``class_fallback``: seed methods whose callers may not have been resolved (calls through an
    instance). For those, code that uses the enclosing class is included as *inferred*.
    """
    best: dict[int, Reach] = {}
    heap: list[tuple[int, int, int, int]] = []
    counter = 0
    for s in seeds:
        if s in idx.sym_file and s not in best:
            best[s] = Reach(s, 0, False, s)
            heapq.heappush(heap, (0, 0, counter, s))
            counter += 1
    truncated = False

    def offer(src: int, cur: Reach, eid: int | None, via: str, conf: str, inferred: bool) -> None:
        nonlocal counter, truncated
        step = 0 if idx.sym_file.get(src) == idx.sym_file.get(cur.sym) else 1
        cand = (cur.depth + step, inferred)
        if cand[0] > max_depth:
            return
        old = best.get(src)
        if old is not None and (old.depth, old.inferred) <= cand:
            return
        if old is None and len(best) >= max_nodes:
            truncated = True
            return
        best[src] = Reach(src, cand[0], inferred, cur.seed, cur.sym, eid, via, conf)
        heapq.heappush(heap, (cand[0], int(inferred), counter, src))
        counter += 1

    while heap:
        depth, inf, _, sym = heapq.heappop(heap)
        cur = best[sym]
        if (cur.depth, int(cur.inferred)) != (depth, inf):
            continue
        for src, eid, typ, conf in idx.rev.get(sym, ()):
            offer(src, cur, eid, typ, conf, cur.inferred or conf == "low")
        if idx.sym_kind.get(sym) == "module" and not cur.inferred:
            # Module-level code is affected, so the module can fail or change while it loads:
            # every file importing anything from it is affected too.
            for other in idx.syms_by_file.get(idx.sym_file.get(sym), ()):
                if other != sym:
                    for src, eid, typ, conf in idx.rev.get(other, ()):
                        if typ == "imports":
                            offer(src, cur, eid, typ, conf, cur.inferred or conf == "low")
        if idx.sym_kind.get(sym) == "method":
            cls = idx.sym_parent.get(sym)
            name = idx.sym_rel.get(sym, "").rsplit(".", 1)[-1]
            # Calls through an instance (and dynamic dispatch such as ast.NodeVisitor's) are
            # rarely resolved without types, so a reached method stands in for its class:
            # users of the class are reached as inferred. A guess never builds on a guess:
            # only methods reached through confirmed links stand in for their class.
            through_class = not cur.inferred
            if cls is not None:
                for src, eid, typ, conf in idx.rev.get(cls, ()):
                    if typ == "inherits":
                        # A subclass inherits the changed method.
                        offer(src, cur, eid, "subclass", conf, cur.inferred or conf == "low")
                    elif name in CONSTRUCTORS:
                        # `Cls(...)` runs the initialiser: every caller of the class is affected.
                        offer(src, cur, eid, typ, conf, cur.inferred or conf == "low")
                    elif through_class:
                        offer(src, cur, eid, "uses-class", "low", True)
    return Cone(best, truncated)


def chain(cone: Cone, sym: int) -> list[Reach]:
    """Reaches from ``sym`` back to its seed (``sym`` first, seed last)."""
    out = []
    cur: Reach | None = cone.reached.get(sym)
    while cur is not None:
        out.append(cur)
        cur = cone.reached.get(cur.parent) if cur.parent is not None else None
    return out


def is_test(path: str) -> bool:
    return is_test_path(path)
