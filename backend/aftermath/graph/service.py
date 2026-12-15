"""In-memory dependency graphs built from the stored edges, plus the metrics the UI shows.

The relational ``dependency_edge`` table is the source of truth; graphs are rebuilt from it
on demand and cached per (revision, scan time).
"""

from __future__ import annotations

import posixpath
import threading
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

import networkx as nx
from sqlalchemy import func, select

from aftermath.analyzer.pipeline import ANALYSED_LANGUAGES, is_test_path
from aftermath.db.models import DependencyEdge, File, Revision, Symbol
from aftermath.db.session import session_scope

STRUCTURAL = ("imports", "calls", "inherits")
CONFIDENCE_RANK = {"high": 3, "medium": 2, "low": 1}


@dataclass
class FileGraph:
    revision_id: int
    g: nx.DiGraph
    externals: Counter
    cycles: list[list[str]]
    in_cycle: set[str]
    clusters: dict[str, int]
    pagerank: dict[str, float]
    health: dict[str, Any]
    symbols: int
    test_targets: dict[str, set[str]] = field(default_factory=dict)  # file -> tests covering it

    def indegree(self, path: str) -> int:
        return self.g.in_degree(path)

    def hot_files(self, limit: int = 10) -> list[dict[str, Any]]:
        ranked = sorted(
            self.g.nodes,
            key=lambda n: (-self.g.in_degree(n), -self.pagerank.get(n, 0), n),
        )
        return [
            {
                "path": n,
                "importers": self.g.in_degree(n),
                "imports": self.g.out_degree(n),
                "loc": self.g.nodes[n]["loc"],
                "in_cycle": n in self.in_cycle,
            }
            for n in [
                n for n in ranked if self.g.in_degree(n) > 0 and not self.g.nodes[n]["is_test"]
            ][:limit]
        ]

    def summary(self) -> dict[str, Any]:
        return {
            "files": self.g.number_of_nodes(),
            "edges": self.g.number_of_edges(),
            "symbols": self.symbols,
            "cycles": len(self.cycles),
            "files_in_cycles": len(self.in_cycle),
            "health": self.health["score"],
            "parse_failed": sum(
                1 for n in self.g.nodes if self.g.nodes[n]["parse_status"] == "failed"
            ),
            "parse_partial": sum(
                1 for n in self.g.nodes if self.g.nodes[n]["parse_status"] == "partial"
            ),
            "external_packages": len(self.externals),
        }


_cache: dict[tuple[int, datetime | None], FileGraph] = {}
_lock = threading.Lock()


def _is_barrel(path: str) -> bool:
    """Package entry files (__init__.py, index.ts, ...) are meant to be imported widely."""
    base = posixpath.basename(path)
    return base == "__init__.py" or base.split(".")[0] == "index"


def _label(path: str) -> str:
    base = posixpath.basename(path)
    if _is_barrel(path):
        return f"{posixpath.basename(posixpath.dirname(path)) or '.'}/{base}"
    return base


def get_file_graph(revision_id: int) -> FileGraph:
    with session_scope() as s:
        rev = s.get(Revision, revision_id)
        key = (revision_id, rev.scanned_at if rev else None)
    with _lock:
        if key in _cache:
            return _cache[key]
    fg = build_file_graph(revision_id)
    with _lock:
        for k in [k for k in _cache if k[0] == revision_id]:
            del _cache[k]
        if len(_cache) > 16:
            _cache.pop(next(iter(_cache)))
        _cache[key] = fg
    return fg


def build_file_graph(revision_id: int) -> FileGraph:
    with session_scope() as s:
        files = s.execute(
            select(File.id, File.path, File.loc, File.parse_status).where(
                File.revision_id == revision_id,
                File.excluded_reason.is_(None),
                File.language.in_(ANALYSED_LANGUAGES),
            )
        ).all()
        edges = s.execute(
            select(
                DependencyEdge.source_file_id,
                DependencyEdge.target_file_id,
                DependencyEdge.target_external,
                DependencyEdge.relationship_type,
                DependencyEdge.confidence,
                DependencyEdge.runtime,
            ).where(DependencyEdge.revision_id == revision_id)
        ).all()
        symbol_count = (
            s.scalar(select(func.count(Symbol.id)).where(Symbol.revision_id == revision_id)) or 0
        )

    by_id = {fid: path for fid, path, _, _ in files}
    g = nx.DiGraph()
    for _fid, path, loc, status in files:
        g.add_node(
            path,
            loc=loc,
            parse_status=status,
            is_test=is_test_path(path),
            folder=path.split("/")[0] if "/" in path else ".",
        )

    externals: Counter = Counter()
    test_targets: dict[str, set[str]] = defaultdict(set)
    load_time = nx.DiGraph()  # module-level imports only: the edges that can form import cycles
    load_time.add_nodes_from(g.nodes)
    for src_id, tgt_id, external, typ, conf, runtime in edges:
        src = by_id.get(src_id)
        if src is None:
            continue
        if external:
            externals[external] += 1
            continue
        tgt = by_id.get(tgt_id)
        if tgt is None or tgt == src:
            continue
        if typ == "tests":
            test_targets[tgt].add(src)
            continue
        if typ not in STRUCTURAL:
            continue
        if typ == "imports" and runtime:
            load_time.add_edge(src, tgt)
        if g.has_edge(src, tgt):
            data = g.edges[src, tgt]
            data["types"].add(typ)
            data["weight"] += 1
            if CONFIDENCE_RANK[conf] > CONFIDENCE_RANK[data["confidence"]]:
                data["confidence"] = conf
        else:
            g.add_edge(src, tgt, types={typ}, weight=1, confidence=conf)

    cycles = [sorted(c) for c in nx.strongly_connected_components(load_time) if len(c) > 1]
    cycles.sort(key=len, reverse=True)
    in_cycle = {n for c in cycles for n in c}
    pagerank = pagerank_scores(g)
    clusters = _clusters(g)

    return FileGraph(
        revision_id=revision_id,
        g=g,
        externals=externals,
        cycles=cycles,
        in_cycle=in_cycle,
        clusters=clusters,
        pagerank=pagerank,
        health=health_score(g, cycles, in_cycle, test_targets),
        symbols=symbol_count,
        test_targets=dict(test_targets),
    )


def pagerank_scores(g: nx.DiGraph, alpha: float = 0.85, iterations: int = 50) -> dict[str, float]:
    """PageRank by power iteration (pure Python; avoids a numpy/scipy dependency)."""
    n = g.number_of_nodes()
    if n == 0:
        return {}
    rank = dict.fromkeys(g.nodes, 1.0 / n)
    out_deg = {u: g.out_degree(u) for u in g.nodes}
    for _ in range(iterations):
        dangling = alpha * sum(rank[u] for u in g.nodes if out_deg[u] == 0) / n
        new = dict.fromkeys(g.nodes, (1.0 - alpha) / n + dangling)
        for u, v in g.edges:
            new[v] += alpha * rank[u] / out_deg[u]
        delta = sum(abs(new[x] - rank[x]) for x in g.nodes)
        rank = new
        if delta < 1e-8 * n:
            break
    return rank


def _clusters(g: nx.DiGraph) -> dict[str, int]:
    if g.number_of_nodes() < 3 or g.number_of_edges() == 0:
        folders = sorted({g.nodes[n]["folder"] for n in g.nodes})
        return {n: folders.index(g.nodes[n]["folder"]) for n in g.nodes}
    communities = nx.community.louvain_communities(g.to_undirected(), seed=42)
    communities = sorted(communities, key=len, reverse=True)
    return {n: i for i, c in enumerate(communities) for n in c}


def health_score(
    g: nx.DiGraph,
    cycles: list[list[str]],
    in_cycle: set[str],
    test_targets: dict[str, set[str]],
) -> dict[str, Any]:
    """A 0–100 structural health heuristic. Every point lost is listed with its reason."""
    n = g.number_of_nodes()
    if n == 0:
        return {
            "score": 0,
            "factors": [{"name": "No analysable source files", "penalty": 100, "detail": ""}],
        }
    factors: list[dict[str, Any]] = []

    def lose(name: str, penalty: float, detail: str) -> None:
        if penalty >= 0.5:
            factors.append({"name": name, "penalty": round(penalty), "detail": detail})

    lose(
        "Import cycles",
        min(25.0, 60 * len(in_cycle) / n),
        f"{len(in_cycle)} files in {len(cycles)} cycle(s)",
    )
    failed = sum(1 for x in g.nodes if g.nodes[x]["parse_status"] == "failed")
    lose("Unparseable files", min(20.0, 100 * failed / n), f"{failed} file(s) could not be parsed")

    sources = [x for x in g.nodes if not g.nodes[x]["is_test"]]
    tests = n - len(sources)
    covered = sum(1 for x in sources if x in test_targets)
    if sources:
        share = covered / len(sources)
        lose(
            "Files no test imports",
            20 * (1 - share),
            f"{covered}/{len(sources)} source files are imported by a test ({tests} test files)",
        )

    threshold = max(10, int(0.3 * n))
    # A package __init__.py is meant to be imported widely, so it is not counted here.
    gods = [x for x in sources if g.in_degree(x) > threshold and not _is_barrel(x)]
    lose(
        "Overloaded modules",
        min(10.0, 3 * len(gods)),
        f"{len(gods)} file(s) imported by more than {threshold} files",
    )

    big = [x for x in sources if g.nodes[x]["loc"] > 1000]
    lose("Very large files", min(10.0, 2 * len(big)), f"{len(big)} file(s) over 1,000 lines")

    avg_out = sum(g.out_degree(x) for x in g.nodes) / n
    lose(
        "High coupling",
        min(10.0, max(0.0, (avg_out - 6) * 2)),
        f"files depend on {avg_out:.1f} others on average",
    )

    score = max(0, round(100 - sum(f["penalty"] for f in factors)))
    return {"score": score, "factors": factors}


# --- views for the API -------------------------------------------------------------------


def file_graph_view(
    fg: FileGraph,
    max_nodes: int = 300,
    include_tests: bool = True,
    folder: str | None = None,
    pinned: set[str] | None = None,
) -> dict[str, Any]:
    """The top ``max_nodes`` files by connectivity, plus any ``pinned`` file in the graph."""
    g = fg.g
    nodes = [
        n
        for n in g.nodes
        if (include_tests or not g.nodes[n]["is_test"])
        and (not folder or n == folder or n.startswith(folder.rstrip("/") + "/"))
    ]
    nodes.sort(key=lambda n: (-(g.in_degree(n) + g.out_degree(n)), -fg.pagerank.get(n, 0), n))
    shown = set(nodes[:max_nodes]) | {n for n in pinned or () if n in g}
    max_in = max((g.in_degree(n) for n in shown), default=0) or 1
    hot_cut = sorted((g.in_degree(n) for n in shown), reverse=True)[: max(1, len(shown) // 10)]
    hot_min = max(2, hot_cut[-1] if hot_cut else 2)
    return {
        "nodes": [
            {
                "id": n,
                "label": _label(n),
                "path": n,
                "loc": g.nodes[n]["loc"],
                "importers": g.in_degree(n),
                "imports": g.out_degree(n),
                "heat": round(g.in_degree(n) / max_in, 3),
                "hot": g.in_degree(n) >= hot_min,
                "cluster": fg.clusters.get(n, 0),
                "folder": g.nodes[n]["folder"],
                "in_cycle": n in fg.in_cycle,
                "is_test": g.nodes[n]["is_test"],
                "parse_status": g.nodes[n]["parse_status"],
            }
            for n in sorted(shown)
        ],
        "edges": [
            {
                "source": u,
                "target": v,
                "types": sorted(d["types"]),
                "weight": d["weight"],
                "confidence": d["confidence"],
            }
            for u, v, d in g.edges(data=True)
            if u in shown and v in shown
        ],
        "stats": {**fg.summary(), "shown": len(shown), "max": max_nodes, "total": len(nodes)},
    }
