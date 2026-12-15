"""Run one change analysis: diff → changed symbols → blast cone → tests → risk."""

from __future__ import annotations

import logging
import posixpath
import time
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sqlalchemy import select

from aftermath.analyzer.ts_parser import JS_EXTENSIONS
from aftermath.config import Settings, get_settings
from aftermath.db import audit
from aftermath.db.models import (
    ChangeAnalysis,
    ChangedSymbol,
    DependencyEdge,
    File,
    ImpactFinding,
    Repository,
    Revision,
    TestRecommendation,
)
from aftermath.db.session import session_scope
from aftermath.graph.service import get_file_graph
from aftermath.impact import sources
from aftermath.impact.classify import BREAKING, Change, classify_file, detect_moves
from aftermath.impact.cone import Cone, SymbolIndex, blast_cone, chain, get_symbol_index, is_test
from aftermath.impact.diff import DiffError, FileDiff
from aftermath.impact.risk import RiskInputs, score
from aftermath.ingest import git
from aftermath.ingest.filters import exclusion_reason, is_secret_path
from aftermath.ingest.languages import detect_language
from aftermath.ingest.scanner import ensure_clone
from aftermath.telemetry import span

log = logging.getLogger(__name__)

MAX_STORED_DIFF = 5_000_000
MAX_TESTS = 60
VERB = {
    "calls": "calls",
    "imports": "imports",
    "inherits": "subclasses",
    "subclass": "inherits from the class of",
    "uses-class": "uses the class of",
}
CHANGE_WORDS = {
    "removed": "removed",
    "renamed": "renamed",
    "signature_changed": "signature changed",
    "body_changed": "changed",
    "moved": "moved",
    "added": "added",
    "cosmetic": "comments or formatting only",
}


def _now() -> datetime:
    return datetime.now(UTC)


def _stage(analysis_id: int, stage: str) -> None:
    with session_scope() as s:
        a = s.get(ChangeAnalysis, analysis_id)
        if a:
            a.stage = stage


def run_analysis(analysis_id: int, settings: Settings | None = None) -> None:
    settings = settings or get_settings()
    started = time.monotonic()
    with session_scope() as s:
        a = s.get(ChangeAnalysis, analysis_id)
        if a is None:
            return
        repo = s.get(Repository, a.repository_id)
        assert repo is not None
        a.status, a.stage, a.started_at = "running", "diff", _now()
        a.revision_id = repo.latest_revision_id
        ctx = {
            "repo_id": repo.id,
            "full_name": repo.full_name,
            "url": repo.url,
            "owner": repo.owner,
            "name": repo.name,
            "default_branch": repo.default_branch or "main",
            "revision_id": repo.latest_revision_id,
            "kind": a.kind,
            "base_ref": a.base_ref,
            "head_ref": a.head_ref,
            "pr_number": a.pr_number,
            "diff": a.diff_text,
            "installation_id": repo.installation_id,
        }
    _github_hook("on_analysis_started", analysis_id)
    try:
        if ctx["revision_id"] is None:
            raise sources.SourceError("Scan the repository before analysing changes.")
        with span("analysis.run", analysis_id=analysis_id, kind=ctx["kind"], repo=ctx["full_name"]):
            _run(analysis_id, ctx, settings, started)
    except (sources.SourceError, DiffError, git.GitError) as exc:
        _fail(analysis_id, ctx, str(exc))
    except Exception as exc:  # noqa: BLE001 — any failure ends the analysis, with a reason
        log.exception("change analysis %s failed", analysis_id)
        _fail(analysis_id, ctx, f"Analysis failed: {exc}")
    _github_hook("on_analysis_finished", analysis_id)


def _github_hook(name: str, analysis_id: int) -> None:
    """Pull request check runs (Phase 5). A GitHub problem never fails the analysis."""
    from aftermath.github import checks

    try:
        getattr(checks, name)(analysis_id)
    except Exception:  # noqa: BLE001
        log.exception("GitHub check update failed for analysis %s", analysis_id)


def _github_token(ctx: dict[str, Any], settings: Settings) -> str | None:
    from aftermath.github.client import GitHubError, token_for

    try:
        return token_for(ctx.get("installation_id"), settings)
    except GitHubError:
        return settings.github_token


def _fail(analysis_id: int, ctx: dict[str, Any], message: str) -> None:
    with session_scope() as s:
        a = s.get(ChangeAnalysis, analysis_id)
        if a:
            a.status, a.stage, a.error = "failed", "failed", message[:2000]
            a.completed_at = _now()
        audit.record(s, "change.analysis.failed", ctx["full_name"], analysis_id=analysis_id)


def _scanned_reader(revision_id: int, repo_dir: Path, settings: Settings) -> sources.Reader:
    with session_scope() as s:
        blobs = {
            p: h
            for p, h, why in s.execute(
                select(File.path, File.content_hash, File.excluded_reason).where(
                    File.revision_id == revision_id
                )
            ).all()
            if not why and h
        }

    def read(path: str) -> str | None:
        sha = blobs.get(path)
        if not sha:
            return None
        data = git.read_blob(repo_dir, sha)
        return None if len(data) > settings.max_file_bytes else data.decode("utf-8", "replace")

    return read


def _source(ctx: dict[str, Any], repo_dir: Path, settings: Settings) -> sources.ChangeSource:
    kind = ctx["kind"]
    if kind == "commit":
        return sources.from_commit(repo_dir, ctx["head_ref"], settings)
    if kind == "compare":
        return sources.from_compare(
            repo_dir,
            ctx["base_ref"] or ctx["default_branch"],
            ctx["head_ref"],
            ctx["url"],
            settings,
        )
    if kind == "pr":
        return sources.from_pull_request(
            repo_dir,
            ctx["pr_number"],
            ctx["url"],
            ctx["owner"],
            ctx["name"],
            ctx["default_branch"],
            settings,
            token=_github_token(ctx, settings),
        )
    if kind == "diff":
        return sources.from_pasted(
            ctx["diff"] or "", _scanned_reader(ctx["revision_id"], repo_dir, settings)
        )
    raise sources.SourceError(f"Unknown change kind '{kind}'.")


def _is_python(path: str) -> bool:
    """Whether the change engine understands this file (Python, JavaScript, TypeScript)."""
    return path.endswith((".py", ".pyi", *JS_EXTENSIONS))


def _file_rows(files: list[FileDiff], settings: Settings) -> list[dict[str, Any]]:
    rows = []
    for fd in files:
        lang = detect_language(fd.path, None)
        why = fd.hidden or (
            "binary" if fd.binary else exclusion_reason(fd.path, 0, settings.max_file_bytes)
        )
        rows.append(
            {
                "path": fd.path,
                "old_path": fd.old_path,
                "status": fd.status,
                "additions": fd.additions,
                "deletions": fd.deletions,
                "language": lang,
                "analysed": _is_python(fd.path) and not why,
                "note": why
                if why
                else (None if _is_python(fd.path) else "not analysed: language not supported yet"),
            }
        )
    return rows


def _run(analysis_id: int, ctx: dict[str, Any], settings: Settings, started: float) -> None:
    try:
        repo_dir = ensure_clone(settings, ctx["repo_id"])
    except Exception as exc:  # noqa: BLE001
        raise sources.SourceError(f"The repository could not be cloned again: {exc}") from exc
    if not (repo_dir / "HEAD").exists():
        raise sources.SourceError("The repository clone is missing; re-scan it first.")
    src = _source(ctx, repo_dir, settings)
    warnings = list(src.warnings)

    for fd in src.files:
        if is_secret_path(fd.path) or (fd.old_path and is_secret_path(fd.old_path)):
            fd.hunks, fd.hidden = [], "looks like a secret file; its contents are never read"
    file_rows = _file_rows(src.files, settings)
    diff_text = "".join(fd.render() for fd in src.files)
    truncated = len(diff_text) > MAX_STORED_DIFF
    with session_scope() as s:
        a = s.get(ChangeAnalysis, analysis_id)
        assert a is not None
        a.stage = "symbols"
        a.diff_text = diff_text[:MAX_STORED_DIFF]
        a.diff_truncated = truncated
        a.files = file_rows
        a.files_changed = len(src.files)
        a.additions = sum(r["additions"] for r in file_rows)
        a.deletions = sum(r["deletions"] for r in file_rows)
        a.base_sha, a.head_sha = src.base_sha, src.head_sha
        a.base_ref = src.base_ref or a.base_ref
        a.head_ref = src.head_ref or a.head_ref
        a.title = a.title or src.title
        revision = s.get(Revision, ctx["revision_id"])
        graph_sha = revision.commit_sha if revision else None

    # ── changed symbols ───────────────────────────────────────────────────────────────
    changes: list[Change] = []
    parse_failed: list[str] = []
    for fd, row in zip(src.files, file_rows, strict=True):
        if not row["analysed"]:
            continue
        old_src = src.read_old(fd.old_path) if fd.old_path else None
        new_src = src.read_new(fd.new_path) if fd.new_path else None
        result = classify_file(fd, old_src, new_src)
        if result.parse_error:
            parse_failed.append(fd.path)
            row["note"] = f"could not parse ({result.parse_error[:120]})"
        changes += result.changes
    detect_moves(changes)
    if src.mismatched:
        warnings.append(
            f"{len(src.mismatched)} file(s) in the pasted diff do not match the scanned revision;"
            " their changes are attributed to whole modules."
        )
    if graph_sha and src.base_sha and graph_sha != src.base_sha and graph_sha != src.head_sha:
        warnings.append(
            f"Dependencies come from the scanned commit {graph_sha[:10]}, not the change's base"
            f" {src.base_sha[:10]}; links added or removed in between are not reflected."
        )
    _stage(analysis_id, "cone")

    # ── blast cone ────────────────────────────────────────────────────────────────────
    with session_scope() as s:
        idx = get_symbol_index(s, ctx["revision_id"])
    syms_by_path: dict[str, list[int]] = {}
    for sym, fid in idx.sym_file.items():
        syms_by_path.setdefault(idx.file_path[fid], []).append(sym)

    seeds: dict[int, int] = {}  # symbol -> index into changes
    approximate = 0
    fallback: set[int] = set()
    for i, c in enumerate(changes):
        if c.change_kind in ("added", "cosmetic"):
            continue
        if c.qualname == "" and c.change_kind in ("moved", "removed"):
            for sym in syms_by_path.get(c.seed_path, []):
                seeds.setdefault(sym, i)
            continue
        sym, exact = idx.lookup(c.seed_path, c.seed_name)
        if sym is None:
            continue
        if not exact:
            approximate += 1
        seeds.setdefault(sym, i)
        if c.kind == "method" and exact:
            fallback.add(sym)
    if approximate:
        warnings.append(
            f"{approximate} changed symbol(s) are not in the scanned graph; their enclosing"
            " class or module was used instead."
        )
    max_depth = settings.impact_max_depth
    cone = blast_cone(
        idx,
        list(seeds),
        max_depth=max(max_depth, settings.impact_test_depth),
        class_fallback=fallback,
    )
    if cone.truncated:
        warnings.append("The blast cone was cut off at 50,000 symbols.")

    changed_paths = {p for fd in src.files for p in (fd.old_path, fd.new_path) if p}
    reached = _findings(cone, idx, changes, seeds, changed_paths, max_depth)
    # Past max_depth only test files were kept: they feed test selection, not the findings.
    findings = [f for f in reached if f["depth"] <= max_depth]
    _stage(analysis_id, "risk")

    # ── tests and risk ────────────────────────────────────────────────────────────────
    fg = get_file_graph(ctx["revision_id"])
    tests = _tests(src.files, reached, fg.test_targets)
    dependants: Counter[int] = Counter()
    for f in findings:
        if f["depth"] == 1:
            dependants[f["change_index"]] += 1
    hot = fg.hot_files(10)
    hot_rank = {h["path"]: (i, h["importers"]) for i, h in enumerate(hot)}
    source_findings = [f for f in findings if not f["is_test"]]
    covered_paths = {p for p in changed_paths if _is_python(p) and not is_test(p) and p in fg.g} | {
        f["path"] for f in source_findings
    }
    churn_avg, window = _churn(repo_dir, sorted(changed_paths)[:100])
    inputs = RiskInputs(
        graph_files=fg.g.number_of_nodes(),
        direct=sum(1 for f in source_findings if f["depth"] == 1),
        transitive=sum(1 for f in source_findings if f["depth"] > 1),
        breaking=[
            (c.seed_name or c.seed_path, dependants[i])
            for i, c in enumerate(changes)
            if c.change_kind in BREAKING and c.is_public and c.qualname
        ],
        hot_changed=[(p, *hot_rank[p]) for p in changed_paths if p in hot_rank],
        coverage_total=len(covered_paths),
        coverage_hit=sum(1 for p in covered_paths if fg.test_targets.get(p)),
        churn_avg=churn_avg,
        churn_window=window,
        inferred=sum(1 for f in findings if not f["confirmed"]),
        affected=len(findings),
        parse_failed=parse_failed,
    )
    total, level, factors = score(inputs)

    # ── persist ───────────────────────────────────────────────────────────────────────
    with session_scope() as s:
        a = s.get(ChangeAnalysis, analysis_id)
        assert a is not None
        for i, c in enumerate(changes):
            sym, _ = idx.lookup(c.seed_path, c.seed_name) if c.change_kind != "added" else (None, 0)
            s.add(
                ChangedSymbol(
                    analysis_id=analysis_id,
                    symbol_id=sym,
                    path=c.path,
                    qualified_name=c.qualname,
                    kind=c.kind,
                    change_kind=c.change_kind,
                    old_path=c.old_path,
                    old_name=c.old_name,
                    old_signature=c.old_signature,
                    new_signature=c.new_signature,
                    old_start=c.old_start,
                    old_end=c.old_end,
                    new_start=c.new_start,
                    new_end=c.new_end,
                    is_public=c.is_public,
                    dependants=dependants[i],
                )
            )
        for f in findings:
            s.add(
                ImpactFinding(
                    analysis_id=analysis_id,
                    path=f["path"],
                    depth=f["depth"],
                    is_test=f["is_test"],
                    confirmed=f["confirmed"],
                    severity=f["severity"],
                    explanation=f["explanation"],
                    evidence=f["evidence"],
                    symbols=f["symbols"],
                )
            )
        for rank, t in enumerate(tests):
            s.add(
                TestRecommendation(
                    analysis_id=analysis_id,
                    test_path=t["path"],
                    rationale=t["rationale"],
                    depth=t["depth"],
                    rank=rank,
                )
            )
        by_depth = Counter(f["depth"] for f in source_findings)
        a.files = file_rows
        a.risk_score, a.risk_level, a.risk_factors = total, level, factors
        a.summary = {
            "direct": inputs.direct,
            "transitive": inputs.transitive,
            "affected_files": len(source_findings),
            "affected_tests": sum(1 for f in findings if f["is_test"]),
            "recommended_tests": len(tests),
            "changed_symbols": sum(1 for c in changes if c.change_kind != "cosmetic"),
            "seeds": len(seeds),
            "by_depth": {str(d): n for d, n in sorted(by_depth.items())},
            "max_depth": max_depth,
            "test_depth": settings.impact_test_depth,
            "graph_revision": graph_sha,
            "truncated": cone.truncated,
            "warnings": warnings,
            "parse_failed": parse_failed,
        }
        a.status, a.stage = "done", "done"
        a.completed_at = _now()
        a.duration_ms = int((time.monotonic() - started) * 1000)
        audit.record(
            s,
            "change.analysis.completed",
            ctx["full_name"],
            analysis_id=analysis_id,
            kind=ctx["kind"],
            risk=level,
            affected=len(source_findings),
        )


def _short(idx: SymbolIndex, sym: int) -> str:
    rel = idx.sym_rel.get(sym, "")
    if rel:
        return rel + ("()" if idx.sym_kind.get(sym) in ("function", "method") else "")
    return f"{posixpath.basename(idx.path_of(sym))} (module level)"


def _findings(
    cone: Cone,
    idx: SymbolIndex,
    changes: list[Change],
    seeds: dict[int, int],
    changed_paths: set[str],
    max_depth: int,
) -> list[dict[str, Any]]:
    """One finding per reached file, with its shortest chain back to a change.

    Beyond ``max_depth`` only test files are kept (for test selection).
    """
    best: dict[str, int] = {}
    symbols: dict[str, list[str]] = {}
    for sym, r in cone.reached.items():
        if r.depth == 0:
            continue
        path = idx.path_of(sym)
        if r.depth > max_depth and not is_test(path):
            continue
        if path in changed_paths:
            continue
        rel = idx.sym_rel.get(sym, "")
        if rel:
            symbols.setdefault(path, []).append(rel)
        cur = best.get(path)
        key = (r.depth, r.inferred, idx.sym_kind.get(sym) == "module")
        if cur is None:
            best[path] = sym
            continue
        cr = cone.reached[cur]
        if key < (cr.depth, cr.inferred, idx.sym_kind.get(cur) == "module"):
            best[path] = sym

    chains = {path: chain(cone, sym) for path, sym in best.items()}
    edge_ids = {r.edge for ch in chains.values() for r in ch if r.edge is not None}
    edges: dict[int, tuple[int, str]] = {}
    with session_scope() as s:
        ids = list(edge_ids)
        for i in range(0, len(ids), 1000):
            for eid, line, ev in s.execute(
                select(DependencyEdge.id, DependencyEdge.line, DependencyEdge.evidence).where(
                    DependencyEdge.id.in_(ids[i : i + 1000])
                )
            ).all():
                edges[eid] = (line, ev)

    out = []
    for path, ch in chains.items():
        head, seed = ch[0], ch[-1]
        c_index = seeds.get(seed.sym, 0)
        change = changes[c_index]
        steps = []
        for r in reversed(ch[:-1]):  # from the seed outwards
            line, ev = edges.get(r.edge or -1, (None, None))
            steps.append(
                {
                    "from": idx.label(r.sym),
                    "to": idx.label(r.parent) if r.parent is not None else None,
                    "via": r.via,
                    "confidence": r.confidence,
                    "path": idx.path_of(r.sym),
                    "line": line,
                    "evidence": ev,
                    "inferred": r.confidence == "low",
                }
            )
        hops = [
            f"{_short(idx, r.sym)} {VERB.get(r.via or '', r.via)} {_short(idx, r.parent)}"
            for r in ch[:-1]
            if r.parent is not None
        ]
        what = change.seed_name or posixpath.basename(change.seed_path)
        explanation = " → ".join(hops) + f"; {what} was {CHANGE_WORDS[change.change_kind]}"
        breaking = change.change_kind in BREAKING
        out.append(
            {
                "path": path,
                "depth": head.depth,
                "is_test": is_test(path),
                "confirmed": not head.inferred,
                "severity": "breaking"
                if head.depth == 1 and breaking and not head.inferred
                else "direct"
                if head.depth == 1
                else "transitive",
                "explanation": explanation,
                "evidence": steps,
                "symbols": sorted(set(symbols.get(path, [])))[:25],
                "change_index": c_index,
            }
        )
    out.sort(key=lambda f: (f["depth"], not f["confirmed"], f["path"]))
    return out


def _tests(
    files: list[FileDiff], findings: list[dict[str, Any]], test_targets: dict[str, set[str]]
) -> list[dict[str, Any]]:
    picked: dict[str, dict[str, Any]] = {}

    def add(path: str, depth: int, rationale: str) -> None:
        if posixpath.basename(path) == "conftest.py":
            return  # fixtures, not tests: pytest loads it for the tests that need it
        if path not in picked or picked[path]["depth"] > depth:
            picked[path] = {"path": path, "depth": depth, "rationale": rationale}

    for fd in files:
        if fd.new_path and _is_python(fd.new_path) and is_test(fd.new_path):
            add(fd.new_path, 0, "Changed in this diff.")
    for f in findings:
        if f["is_test"]:
            add(f["path"], f["depth"], f["explanation"])
    sources_hit = [(fd.old_path or fd.path, 0) for fd in files if not is_test(fd.path)]
    sources_hit += [(f["path"], f["depth"]) for f in findings if not f["is_test"]]
    for path, depth in sources_hit:
        for t in sorted(test_targets.get(path, ())):
            what = "is changed" if depth == 0 else f"is affected at depth {depth}"
            add(t, depth + 1, f"Tests {path}, which {what}.")
    return sorted(picked.values(), key=lambda t: (t["depth"], t["path"]))[:MAX_TESTS]


def _churn(repo_dir: Path, paths: list[str], window: int = 300) -> tuple[float, int]:
    if not paths:
        return 0.0, 0
    try:
        out = git.run_git(
            ["log", f"-n{window}", "--format=%x1e", "--name-only", "HEAD", "--", *paths],
            cwd=repo_dir,
            timeout=60,
        )
        total = int(
            git.run_git(["rev-list", "--count", f"--max-count={window}", "HEAD"], cwd=repo_dir)
        )
    except (git.GitError, ValueError):
        return 0.0, 0
    touched = Counter(line for line in out.splitlines() if line and line != "\x1e")
    return sum(touched.get(p, 0) for p in paths) / len(paths), total
