"""Dependency graph, file inspector, hot files, cycles and symbol search (Phase 2)."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, aliased

from aftermath.api.deps import get_repo_or_404
from aftermath.db.models import (
    ChangeAnalysis,
    DependencyEdge,
    File,
    ImpactFinding,
    Repository,
    Symbol,
)
from aftermath.db.session import get_db
from aftermath.graph.service import FileGraph, file_graph_view, get_file_graph

router = APIRouter(prefix="/api/repos/{repo_id}", tags=["graph"])

SYMBOL_KINDS = ("class", "function", "method")


def _ready(db: Session, repo_id: int) -> Repository:
    repo = get_repo_or_404(db, repo_id)
    if not repo.latest_revision_id:
        raise HTTPException(status_code=409, detail="Repository has not been scanned yet")
    return repo


def _graph(repo: Repository) -> FileGraph:
    assert repo.latest_revision_id
    return get_file_graph(repo.latest_revision_id)


@router.get("/graph")
def graph(
    repo_id: int,
    level: str = Query("file", pattern="^(file|symbol)$"),
    max_nodes: int = Query(300, alias="max", ge=10, le=5000),
    include_tests: bool = True,
    folder: str | None = None,
    analysis: int | None = Query(None, description="Always include this analysis's blast cone"),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    repo = _ready(db, repo_id)
    if level == "file":
        pinned: set[str] = set()
        if analysis is not None:
            a = db.get(ChangeAnalysis, analysis)
            if a is not None and a.repository_id == repo.id:
                pinned = {f["path"] for f in a.files} | set(
                    db.scalars(select(ImpactFinding.path).where(ImpactFinding.analysis_id == a.id))
                )
        return file_graph_view(_graph(repo), max_nodes, include_tests, folder, pinned)
    return _symbol_graph(db, repo.latest_revision_id, max_nodes, include_tests, folder)


def _symbol_graph(
    db: Session, revision_id: int, max_nodes: int, include_tests: bool, folder: str | None
) -> dict[str, Any]:
    ss, ts = aliased(Symbol), aliased(Symbol)
    sf = aliased(File)
    rows = db.execute(
        select(
            ss.id,
            ss.qualified_name,
            ss.kind,
            ss.is_test,
            sf.path,
            ts.id,
            ts.qualified_name,
            ts.kind,
            ts.is_test,
            DependencyEdge.relationship_type,
            DependencyEdge.confidence,
        )
        .join(ss, ss.id == DependencyEdge.source_symbol_id)
        .join(ts, ts.id == DependencyEdge.target_symbol_id)
        .join(sf, sf.id == ss.file_id)
        .where(
            DependencyEdge.revision_id == revision_id,
            DependencyEdge.relationship_type.in_(["calls", "inherits"]),
            ss.id != ts.id,
        )
    ).all()
    tf_path = dict(
        db.execute(
            select(Symbol.id, File.path)
            .join(File, File.id == Symbol.file_id)
            .where(Symbol.revision_id == revision_id)
        ).all()
    )
    nodes: dict[int, dict[str, Any]] = {}
    edges: dict[tuple[int, int], dict[str, Any]] = {}
    for sid, sq, sk, st, spath, tid, tq, tk, tt, typ, conf in rows:
        if not include_tests and (st or tt):
            continue
        if folder and not spath.startswith(folder.rstrip("/") + "/"):
            continue
        for nid, q, k, t, p in ((sid, sq, sk, st, spath), (tid, tq, tk, tt, tf_path.get(tid))):
            node = nodes.setdefault(
                nid,
                {
                    "id": str(nid),
                    "label": q.rsplit(".", 1)[-1],
                    "qualified_name": q,
                    "kind": k,
                    "path": p,
                    "is_test": t,
                    "importers": 0,
                    "imports": 0,
                },
            )
            node.setdefault("_q", q)
        key = (sid, tid)
        if key not in edges:
            edges[key] = {
                "source": str(sid),
                "target": str(tid),
                "types": [typ],
                "weight": 1,
                "confidence": conf,
            }
            nodes[tid]["importers"] += 1
            nodes[sid]["imports"] += 1
        else:
            edges[key]["weight"] += 1
    ranked = sorted(nodes.values(), key=lambda n: -(n["importers"] + n["imports"]))
    shown = {n["id"] for n in ranked[:max_nodes]}
    max_in = max((n["importers"] for n in ranked[:max_nodes]), default=1) or 1
    out_nodes = []
    for n in ranked[:max_nodes]:
        n.pop("_q", None)
        n["heat"] = round(n["importers"] / max_in, 3)
        n["hot"] = n["importers"] >= max(3, max_in * 0.5)
        n["cluster"] = 0
        n["in_cycle"] = False
        out_nodes.append(n)
    return {
        "nodes": out_nodes,
        "edges": [e for e in edges.values() if e["source"] in shown and e["target"] in shown],
        "stats": {
            "files": len({n["path"] for n in nodes.values()}),
            "edges": len(edges),
            "symbols": len(nodes),
            "shown": len(shown),
            "max": max_nodes,
            "total": len(nodes),
        },
    }


@router.get("/hotfiles")
def hot_files(repo_id: int, limit: int = Query(10, ge=1, le=100), db: Session = Depends(get_db)):
    return _graph(_ready(db, repo_id)).hot_files(limit)


@router.get("/cycles")
def cycles(repo_id: int, db: Session = Depends(get_db)) -> list[list[str]]:
    return _graph(_ready(db, repo_id)).cycles


@router.get("/health")
def health(repo_id: int, db: Session = Depends(get_db)) -> dict[str, Any]:
    fg = _graph(_ready(db, repo_id))
    return {**fg.health, "summary": fg.summary(), "external_packages": fg.externals.most_common(25)}


def _edge_rows(
    db: Session,
    revision_id: int,
    *,
    source_file: int | None = None,
    target_file: int | None = None,
    source_symbol: int | None = None,
    target_symbol: int | None = None,
) -> list[dict[str, Any]]:
    sf, tf = aliased(File), aliased(File)
    ss, ts = aliased(Symbol), aliased(Symbol)
    q = (
        select(
            DependencyEdge.relationship_type,
            DependencyEdge.confidence,
            DependencyEdge.line,
            DependencyEdge.evidence,
            DependencyEdge.target_external,
            sf.path,
            tf.path,
            ss.id,
            ss.qualified_name,
            ss.kind,
            ts.id,
            ts.qualified_name,
            ts.kind,
        )
        .join(sf, sf.id == DependencyEdge.source_file_id)
        .outerjoin(tf, tf.id == DependencyEdge.target_file_id)
        .join(ss, ss.id == DependencyEdge.source_symbol_id)
        .outerjoin(ts, ts.id == DependencyEdge.target_symbol_id)
        .where(DependencyEdge.revision_id == revision_id)
        .order_by(sf.path, DependencyEdge.line)
    )
    if source_file is not None:
        q = q.where(DependencyEdge.source_file_id == source_file)
    if target_file is not None:
        q = q.where(DependencyEdge.target_file_id == target_file)
    if source_symbol is not None:
        q = q.where(DependencyEdge.source_symbol_id == source_symbol)
    if target_symbol is not None:
        q = q.where(DependencyEdge.target_symbol_id == target_symbol)
    return [
        {
            "type": r[0],
            "confidence": r[1],
            "line": r[2],
            "evidence": r[3],
            "external": r[4],
            "source_path": r[5],
            "target_path": r[6],
            "source_symbol": {"id": r[7], "qualified_name": r[8], "kind": r[9]},
            "target_symbol": {"id": r[10], "qualified_name": r[11], "kind": r[12]}
            if r[10]
            else None,
        }
        for r in db.execute(q.limit(2000)).all()
    ]


@router.get("/graph/file")
def file_detail(
    repo_id: int, path: str = Query(..., max_length=2048), db: Session = Depends(get_db)
) -> dict[str, Any]:
    repo = _ready(db, repo_id)
    rev = repo.latest_revision_id
    f = db.scalar(select(File).where(File.revision_id == rev, File.path == path))
    if f is None:
        raise HTTPException(status_code=404, detail="File not found")
    fg = _graph(repo)
    incoming = [e for e in _edge_rows(db, rev, target_file=f.id) if e["source_path"] != path]
    outgoing = _edge_rows(db, rev, source_file=f.id)
    symbols = db.scalars(
        select(Symbol).where(Symbol.file_id == f.id).order_by(Symbol.start_line)
    ).all()
    sym_in = dict(
        db.execute(
            select(DependencyEdge.target_symbol_id, func.count(DependencyEdge.id))
            .where(
                DependencyEdge.target_file_id == f.id,
                DependencyEdge.source_file_id != f.id,
                DependencyEdge.relationship_type.in_(["calls", "inherits", "imports"]),
            )
            .group_by(DependencyEdge.target_symbol_id)
        ).all()
    )
    in_graph = path in fg.g
    return {
        "path": f.path,
        "language": f.language,
        "loc": f.loc,
        "parse_status": f.parse_status,
        "metrics": {
            "importers": fg.g.in_degree(path) if in_graph else 0,
            "imports": fg.g.out_degree(path) if in_graph else 0,
            "pagerank": round(fg.pagerank.get(path, 0.0), 5),
            "in_cycle": path in fg.in_cycle,
            "cluster": fg.clusters.get(path),
        },
        "cycle": next((c for c in fg.cycles if path in c), None),
        "tested_by": sorted(fg.test_targets.get(path, set())),
        "incoming": [e for e in incoming if e["type"] != "tests"],
        "outgoing_internal": [e for e in outgoing if e["target_path"] and e["type"] != "tests"],
        "outgoing_external": sorted({e["external"] for e in outgoing if e["external"]}),
        "symbols": [
            {
                "id": s.id,
                "name": s.name,
                "qualified_name": s.qualified_name,
                "kind": s.kind,
                "start_line": s.start_line,
                "end_line": s.end_line,
                "signature": s.signature,
                "docstring": s.docstring,
                "is_public": s.is_public,
                "is_test": s.is_test,
                "used_by": sym_in.get(s.id, 0),
            }
            for s in symbols
            if s.kind != "module"
        ],
    }


@router.get("/symbols")
def search_symbols(
    repo_id: int,
    q: str = Query(..., min_length=1, max_length=200),
    limit: int = Query(30, ge=1, le=100),
    db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    repo = _ready(db, repo_id)
    like = f"%{q.lower()}%"
    rows = db.execute(
        select(Symbol, File.path)
        .join(File, File.id == Symbol.file_id)
        .where(
            Symbol.revision_id == repo.latest_revision_id,
            or_(func.lower(Symbol.name).like(like), func.lower(File.path).like(like)),
        )
        .order_by(func.length(Symbol.name), Symbol.name)
        .limit(limit)
    ).all()
    return [
        {
            "id": s.id,
            "name": s.name,
            "qualified_name": s.qualified_name,
            "kind": s.kind,
            "path": path,
            "start_line": s.start_line,
        }
        for s, path in rows
    ]


@router.get("/symbols/{symbol_id}")
def symbol_detail(repo_id: int, symbol_id: int, db: Session = Depends(get_db)) -> dict[str, Any]:
    repo = _ready(db, repo_id)
    s = db.get(Symbol, symbol_id)
    if s is None or s.revision_id != repo.latest_revision_id:
        raise HTTPException(status_code=404, detail="Symbol not found")
    path = db.scalar(select(File.path).where(File.id == s.file_id))
    rev = repo.latest_revision_id
    return {
        "id": s.id,
        "name": s.name,
        "qualified_name": s.qualified_name,
        "kind": s.kind,
        "path": path,
        "start_line": s.start_line,
        "end_line": s.end_line,
        "signature": s.signature,
        "docstring": s.docstring,
        "callers": [e for e in _edge_rows(db, rev, target_symbol=s.id) if e["type"] != "tests"],
        "callees": [e for e in _edge_rows(db, rev, source_symbol=s.id) if e["target_symbol"]],
    }
