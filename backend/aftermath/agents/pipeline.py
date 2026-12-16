"""An investigation: five agents read the evidence of a change analysis and write a report.

1. Repository analysis    background brief of the codebase (cached per scanned revision)
2. Dependency mapping     checks the rules engine's links, especially inferred ones
3. Impact assessment      what the change does to the code that depends on it
4. Test generation        small pytest tests for the findings (run only after approval)
5. Review                 drops unsupported claims, merges duplicates, writes the summary

Grounding is enforced in code, not left to the model: every evidence reference is checked
against the repository before and after the review, and a finding with no verified reference is
removed from the report (and listed, with the reason, under rejected claims).
"""

from __future__ import annotations

import json
import logging
import posixpath
import re
import time
from collections import Counter
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, select

from aftermath.agents import prompts
from aftermath.agents.llm import AgentError, AgentSpec, Backend, Runner
from aftermath.agents.providers import ProviderError, make_backend, resolve
from aftermath.agents.schemas import (
    ArchitectureBriefOut,
    AssessmentOut,
    DependencyMapOut,
    FindingOut,
    ReviewOut,
    TestGenerationOut,
)
from aftermath.agents.tools import Toolbox, check_ref
from aftermath.agents.view import ChangeView, ViewError, clean_path
from aftermath.analyzer.pipeline import is_test_path
from aftermath.config import Settings, get_settings
from aftermath.db import audit
from aftermath.db.models import (
    ArchitectureBrief,
    ChangeAnalysis,
    ChangedSymbol,
    ImpactFinding,
    Investigation,
    InvestigationEvent,
    InvestigationFinding,
    Repository,
    Revision,
    TestRecommendation,
)
from aftermath.db.session import session_factory, session_scope
from aftermath.graph.service import get_file_graph
from aftermath.ingest.scanner import ensure_clone
from aftermath.telemetry import span

log = logging.getLogger(__name__)

AGENTS = [
    "repository_analysis",
    "dependency_mapping",
    "impact_assessment",
    "test_generation",
    "review",
]
MAX_DIFF_CHARS = 60_000
MAX_FILE_DIFF_CHARS = 12_000


def _now() -> datetime:
    return datetime.now(UTC)


class Events:
    """Appends investigation events; each is committed at once so the browser sees it live."""

    def __init__(self, investigation_id: int):
        self.id = investigation_id
        with session_scope() as s:
            self.seq = (
                s.scalar(
                    select(func.max(InvestigationEvent.seq)).where(
                        InvestigationEvent.investigation_id == investigation_id
                    )
                )
                or 0
            )

    def __call__(self, type_: str, agent: str | None, data: dict[str, Any]) -> None:
        self.seq += 1
        with session_scope() as s:
            s.add(
                InvestigationEvent(
                    investigation_id=self.id, seq=self.seq, type=type_, agent=agent, data=data
                )
            )


def _stage(inv_id: int, stage: str) -> None:
    with session_scope() as s:
        inv = s.get(Investigation, inv_id)
        if inv:
            inv.stage = stage


# ── grounding ──────────────────────────────────────────────────────────────────────────────


def ground(
    view: ChangeView, findings: list[FindingOut]
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Check every reference. Keep findings with at least one verified reference.

    Returns (kept, rejected). Kept findings carry only their verified references.
    """
    kept, rejected = [], []
    for f in findings:
        refs, failures = [], []
        for r in f.evidence:
            try:
                path = clean_path(r.path)
            except ViewError as exc:
                failures.append(str(exc))
                continue
            ok, why = check_ref(view, path, r.line, r.side, r.quote)
            if ok:
                refs.append(
                    {"path": path, "line": r.line, "side": r.side, "quote": r.quote.strip()}
                )
            else:
                failures.append(f"{r.path}:{r.line} ({r.side}): {why}")
        item = {
            "path": f.path,
            "line": f.line,
            "severity": f.severity,
            "title": f.title.strip(),
            "explanation": f.explanation.strip(),
            "evidence": refs,
        }
        if refs:
            kept.append(item)
        else:
            rejected.append({**item, "reason": "; ".join(failures) or "no evidence was cited"})
    return kept, rejected


# ── context for the prompts ────────────────────────────────────────────────────────────────


def _diff_excerpt(view: ChangeView) -> str:
    parts, total = [], 0
    for fd in view.diffs.values():
        text = fd.render()
        if len(text) > MAX_FILE_DIFF_CHARS:
            text = (
                text[:MAX_FILE_DIFF_CHARS] + f"\n… ({fd.path}: rest of this file's diff omitted)\n"
            )
        if total + len(text) > MAX_DIFF_CHARS:
            parts.append("… (diffs of further files omitted; read them with read_lines)\n")
            break
        parts.append(text)
        total += len(text)
    return "".join(parts) or "(no textual diff stored)"


def _change_context(s, a: ChangeAnalysis) -> dict[str, Any]:
    symbols = s.scalars(select(ChangedSymbol).where(ChangedSymbol.analysis_id == a.id)).all()
    findings = s.scalars(
        select(ImpactFinding)
        .where(ImpactFinding.analysis_id == a.id)
        .order_by(ImpactFinding.depth, ImpactFinding.confirmed.desc(), ImpactFinding.path)
        .limit(40)
    ).all()
    tests = s.scalars(
        select(TestRecommendation)
        .where(TestRecommendation.analysis_id == a.id, TestRecommendation.kind == "existing")
        .order_by(TestRecommendation.rank)
        .limit(20)
    ).all()
    return {
        "change": {
            "title": a.title,
            "kind": a.kind,
            "base": a.base_ref or a.base_sha,
            "head": a.head_ref or a.head_sha,
            "files": [
                {
                    k: f.get(k)
                    for k in ("path", "old_path", "status", "additions", "deletions", "note")
                }
                for f in a.files[:80]
            ],
        },
        "changed_symbols": [
            {
                "path": c.path,
                "symbol": c.qualified_name or "(module-level code)",
                "kind": c.kind,
                "change": c.change_kind,
                "old_signature": c.old_signature,
                "new_signature": c.new_signature,
                "old_name": c.old_name,
                "old_path": c.old_path,
                "lines_head": [c.new_start, c.new_end] if c.new_start else None,
                "used_by": c.dependants,
            }
            for c in symbols
            if c.change_kind != "cosmetic"
        ][:60],
        "risk": {
            "level": a.risk_level,
            "score": a.risk_score,
            "factors": [
                {k: f[k] for k in ("name", "points", "max", "detail")} for f in a.risk_factors
            ],
        },
        "affected_files": [
            {
                "path": f.path,
                "depth": f.depth,
                "link": "confirmed" if f.confirmed else "inferred",
                "severity": f.severity,
                "why": f.explanation,
                "chain": [
                    f"{e.get('from')} {e.get('via')} {e.get('to')}"
                    f" at {e.get('path')}:{e.get('line')}"
                    for e in f.evidence[:4]
                ],
            }
            for f in findings
        ],
        "existing_tests": [t.test_path for t in tests],
        "summary": {
            k: a.summary.get(k) for k in ("direct", "transitive", "affected_files", "warnings")
        },
    }


def _repo_context(s, repo: Repository, revision_id: int) -> dict[str, Any]:
    fg = get_file_graph(revision_id)
    dirs = Counter(p.split("/")[0] if "/" in p else "." for p in fg.g.nodes)
    return {
        "repository": repo.full_name,
        "default_branch": repo.default_branch,
        "python_files": fg.g.number_of_nodes(),
        "top_level": dict(dirs.most_common(15)),
        "most_imported": [
            {"path": h["path"], "imported_by": h["importers"]} for h in fg.hot_files(15)
        ],
        "languages": [
            {"name": lang["name"], "files": lang["files"]}
            for lang in (repo.stats or {}).get("languages", [])[:6]
        ],
    }


def _test_dir(revision_id: int) -> str:
    """Where this repository keeps its tests, for naming generated test files."""
    fg = get_file_graph(revision_id)
    dirs = Counter(
        posixpath.dirname(p)
        for p in fg.g.nodes
        if is_test_path(p) and posixpath.basename(p).startswith("test")
    )
    return dirs.most_common(1)[0][0] if dirs else "tests"


def _test_file_name(directory: str, wanted: str, taken: set[str], view: ChangeView) -> str:
    stem = re.sub(
        r"[^a-z0-9_]+", "_", posixpath.basename(wanted).lower().removesuffix(".py")
    ).strip("_")
    if not stem.startswith("test"):
        stem = f"test_{stem or 'aftermath'}"
    base = posixpath.join(directory, stem) if directory else stem
    path, n = f"{base}.py", 1
    while path in taken or _exists(view, path):
        n += 1
        path = f"{base}_{n}.py"
    taken.add(path)
    return path


def _exists(view: ChangeView, path: str) -> bool:
    try:
        return view.read(path, "head") is not None
    except ViewError:
        return True


def _as_json(data: Any) -> str:
    return json.dumps(data, indent=1, default=str)


# ── the pipeline ───────────────────────────────────────────────────────────────────────────


def run_investigation(
    investigation_id: int, settings: Settings | None = None, backend: Backend | None = None
) -> None:
    settings = settings or get_settings()
    started = time.monotonic()
    emit = Events(investigation_id)
    with session_scope() as s:
        inv = s.get(Investigation, investigation_id)
        if inv is None or inv.status not in ("queued", "running"):
            return
        inv.status, inv.stage, inv.started_at = "running", "starting", _now()
        inv.budget_tokens = settings.investigation_token_budget
    try:
        with span("investigation.run", investigation_id=investigation_id):
            _run(investigation_id, settings, backend, emit, started)
    except Exception as exc:  # noqa: BLE001 - every failure is reported on the investigation
        if not isinstance(exc, AgentError):
            log.exception("investigation %s failed", investigation_id)
        message = str(exc) if isinstance(exc, AgentError) else f"Unexpected error: {exc}"
        emit("error", None, {"message": message})
        with session_scope() as s:
            inv = s.get(Investigation, investigation_id)
            if inv:
                inv.status, inv.stage, inv.error = "failed", "failed", message[:2000]
                inv.completed_at = _now()
                inv.duration_ms = int((time.monotonic() - started) * 1000)
                audit.record(
                    s,
                    "investigation.failed",
                    None,
                    investigation_id=investigation_id,
                    error=message[:300],
                )


def _run(
    inv_id: int, settings: Settings, backend: Backend | None, emit: Events, started: float
) -> None:
    with session_scope() as s:
        inv = s.get(Investigation, inv_id)
        a = s.get(ChangeAnalysis, inv.analysis_id)
        repo = s.get(Repository, a.repository_id)
        if a.revision_id is None:
            raise AgentError("The repository was re-scanned or removed since this analysis ran.")
        rev = s.get(Revision, a.revision_id)
        revision_id = a.revision_id
        change = _change_context(s, a)
        repo_ctx = _repo_context(s, repo, revision_id)
        base_sha = a.base_sha or rev.commit_sha
        view = ChangeView(ensure_clone(settings, repo.id), base_sha, a.head_sha, a.diff_text)
        cached = s.scalar(
            select(ArchitectureBrief).where(ArchitectureBrief.revision_id == revision_id)
        )
        cached_brief = cached.brief if cached else None
        full_name = repo.full_name
        provider_id, model_id = inv.provider, inv.model

    agents: dict[str, dict[str, Any]] = {n: {"status": "pending"} for n in AGENTS}

    # Early exit: nothing that other code can depend on changed.
    if not change["changed_symbols"]:
        for n in AGENTS:
            agents[n] = {"status": "skipped", "reason": "Only cosmetic or non-Python changes."}
            emit("agent_skipped", n, {"reason": agents[n]["reason"]})
        _finish(
            inv_id,
            started,
            report={
                "headline": "Nothing to investigate: no changed Python code is used elsewhere.",
                "summary_points": [
                    "Only comments, docstrings, formatting or non-Python files changed."
                ],
                "open_questions": [],
                "confidence": "high",
                "confidence_reason": "No changed symbol can affect other code.",
                "agents": agents,
                "rejected_claims": [],
                "evidence": {"refs": 0, "verified": 0},
                "early_exit": True,
            },
            findings=[],
            tests=[],
            usage=None,
            emit=emit,
            name=full_name,
        )
        return

    try:
        provider, model = resolve(settings, provider_id, model_id)
        backend = backend or make_backend(provider, settings)
    except ProviderError as exc:
        raise AgentError(str(exc)) from exc
    toolbox = Toolbox(session_factory(), view, revision_id)
    runner = Runner(backend, settings, toolbox, emit, model=model, provider=provider.id)

    def run(name: str, spec: AgentSpec, prompt: str):
        _stage(inv_id, name)
        emit("agent_started", name, {"effort": spec.effort, "tools": spec.tools})
        t_calls = toolbox.calls
        try:
            res = runner.run(spec, prompt)
        except AgentError as exc:
            agents[name] = {"status": "failed", "error": str(exc)}
            emit("agent_failed", name, {"error": str(exc)})
            raise
        agents[name] = {
            "status": "done",
            "duration_ms": res.duration_ms,
            "tool_calls": toolbox.calls - t_calls,
            "input_tokens": res.usage.input_tokens
            + res.usage.cache_read_tokens
            + res.usage.cache_write_tokens,
            "output_tokens": res.usage.output_tokens,
            "cost_usd": round(res.usage.cost_usd, 4),
            "model": res.model,
        }
        emit("agent_done", name, agents[name])
        _save_usage(inv_id, runner)
        return res.output

    # 1. Repository analysis (cached per revision).
    if cached_brief:
        brief = cached_brief
        agents["repository_analysis"] = {
            "status": "cached",
            "reason": "Brief reused for this revision.",
        }
        emit(
            "agent_skipped",
            "repository_analysis",
            {"reason": "Reused the brief cached for this revision."},
        )
    else:
        out: ArchitectureBriefOut = run(
            "repository_analysis",
            prompts.REPOSITORY_ANALYSIS,
            prompts.repo_prompt(_as_json(repo_ctx)),
        )
        brief = out.model_dump()
        with session_scope() as s:
            if not s.scalar(
                select(ArchitectureBrief).where(ArchitectureBrief.revision_id == revision_id)
            ):
                s.add(ArchitectureBrief(revision_id=revision_id, model=model, brief=brief))

    # 2. Dependency mapping: only when the cone has links worth checking.
    to_check = [f for f in change["affected_files"] if f["depth"] == 1 or f["link"] == "inferred"][
        :15
    ]
    if to_check:
        mapping: DependencyMapOut = run(
            "dependency_mapping",
            prompts.DEPENDENCY_MAPPING,
            prompts.mapping_prompt(
                _as_json(brief), _as_json(change["changed_symbols"]), _as_json(to_check)
            ),
        )
        verdicts = [v.model_dump() for v in mapping.verdicts]
    else:
        verdicts = []
        agents["dependency_mapping"] = {
            "status": "skipped",
            "reason": "No affected files to check.",
        }
        emit(
            "agent_skipped",
            "dependency_mapping",
            {"reason": agents["dependency_mapping"]["reason"]},
        )

    # 3. Impact assessment.
    assessment: AssessmentOut = run(
        "impact_assessment",
        prompts.IMPACT_ASSESSMENT,
        prompts.assessment_prompt(
            _as_json(brief), _as_json(change), _as_json(verdicts), _diff_excerpt(view)
        ),
    )
    drafts, rejected = ground(view, assessment.findings)
    for f in drafts:
        emit(
            "finding",
            "impact_assessment",
            {"title": f["title"], "path": f["path"], "severity": f["severity"]},
        )
    for r in rejected:
        emit("claim_rejected", "impact_assessment", {"title": r["title"], "reason": r["reason"]})

    # 4. Test generation: needs something to test and budget left.
    tests: list[dict[str, Any]] = []
    if drafts and runner.budget_left > settings.investigation_token_budget * 0.25:
        try:
            gen: TestGenerationOut = run(
                "test_generation",
                prompts.TEST_GENERATION,
                prompts.testgen_prompt(
                    _as_json(brief.get("conventions", [])),
                    _as_json(drafts),
                    _as_json(change["existing_tests"]),
                    _as_json(change["changed_symbols"]),
                ),
            )
            directory, taken = _test_dir(revision_id), set()
            for t in gen.tests[:3]:
                refs = []
                for r in t.evidence:
                    try:
                        ok, _ = check_ref(view, clean_path(r.path), r.line, r.side, r.quote)
                    except ViewError:
                        ok = False
                    if ok:
                        refs.append(r.model_dump())
                tests.append(
                    {
                        "test_path": _test_file_name(directory, t.file_name, taken, view),
                        "code": t.code,
                        "rationale": t.rationale.strip(),
                        "evidence": refs,
                    }
                )
        except AgentError as exc:
            # Tests are a bonus: keep the investigation going without them.
            log.warning("test generation failed: %s", exc)
    else:
        if drafts:
            why = "Token budget kept for the review."
        elif rejected:
            why = "No finding survived evidence checks."
        else:
            why = "Nothing likely to break, so there is nothing to test."
        agents["test_generation"] = {"status": "skipped", "reason": why}
        emit("agent_skipped", "test_generation", {"reason": why})

    # 5. Review, then a final grounding pass on what it kept.
    review: ReviewOut = run(
        "review",
        prompts.REVIEW,
        prompts.review_prompt(
            _as_json(drafts), _as_json(rejected), _as_json(tests), _as_json(change["risk"])
        ),
    )
    final, rejected_late = ground(view, review.findings)
    rejected += rejected_late
    refs = sum(len(f.evidence) for f in assessment.findings) + sum(
        len(f.evidence) for f in review.findings
    )
    verified = sum(len(f["evidence"]) for f in drafts) + sum(len(f["evidence"]) for f in final)

    order = {"high": 0, "medium": 1, "low": 2}
    final.sort(key=lambda f: order.get(f["severity"], 3))
    _finish(
        inv_id,
        started,
        report={
            "headline": review.headline.strip(),
            "summary_points": review.summary_points,
            "open_questions": review.open_questions or assessment.open_questions,
            "confidence": review.confidence,
            "confidence_reason": review.confidence_reason,
            "agents": agents,
            "rejected_claims": rejected,
            "evidence": {"refs": refs, "verified": verified},
            "verdicts": verdicts,
            "brief": brief,
            "early_exit": False,
            "cost_known": runner.usage.cost_known,
        },
        findings=final,
        tests=tests,
        usage=runner,
        emit=emit,
        name=full_name,
    )


def _save_usage(inv_id: int, runner: Runner) -> None:
    u = runner.usage
    with session_scope() as s:
        inv = s.get(Investigation, inv_id)
        if inv:
            inv.input_tokens, inv.output_tokens = u.input_tokens, u.output_tokens
            inv.cache_read_tokens, inv.cache_write_tokens = (
                u.cache_read_tokens,
                u.cache_write_tokens,
            )
            inv.cost_usd = round(u.cost_usd, 5)


def _finish(
    inv_id: int,
    started: float,
    *,
    report: dict[str, Any],
    findings: list[dict[str, Any]],
    tests: list[dict[str, Any]],
    usage: Runner | None,
    emit: Events,
    name: str,
) -> None:
    if usage is not None:
        _save_usage(inv_id, usage)
    with session_scope() as s:
        inv = s.get(Investigation, inv_id)
        for f in findings:
            s.add(InvestigationFinding(investigation_id=inv_id, **f))
        for i, t in enumerate(tests):
            s.add(
                TestRecommendation(
                    analysis_id=inv.analysis_id,
                    investigation_id=inv_id,
                    kind="generated",
                    status="proposed",
                    depth=0,
                    rank=i,
                    **t,
                )
            )
        inv.report = report
        inv.status, inv.stage = "done", "done"
        inv.completed_at = _now()
        inv.duration_ms = int((time.monotonic() - started) * 1000)
        audit.record(
            s,
            "investigation.completed",
            name,
            investigation_id=inv_id,
            findings=len(findings),
            tests=len(tests),
            cost_usd=round(inv.cost_usd, 4),
        )
    emit("done", None, {"findings": len(findings), "tests": len(tests)})
