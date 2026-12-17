"""AI investigations (Phase 4): start one, follow it live, review findings, approve tests."""

from __future__ import annotations

import asyncio
import json
from collections import defaultdict
from datetime import UTC, datetime, timedelta
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.responses import PlainTextResponse, StreamingResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from aftermath import access
from aftermath.agents.prompts import DESCRIPTIONS, SPECS
from aftermath.agents.providers import (
    BY_ID,
    PROVIDERS,
    ProviderError,
    default_provider,
    is_configured,
    list_models,
    provider_base,
    resolve,
)
from aftermath.agents.view import ChangeView, ViewError
from aftermath.api.deps import (
    ACTOR,
    get_analysis_or_404,
    get_investigation_or_404,
    get_test_or_404,
)
from aftermath.api.schemas import (
    AnalysisBrief,
    GeneratedTestOut,
    InvestigationBrief,
    InvestigationCreate,
    InvestigationDetail,
    InvestigationEventOut,
    InvestigationFindingOut,
    VerdictIn,
)
from aftermath.config import Settings, get_settings
from aftermath.db import audit
from aftermath.db.models import (
    ChangeAnalysis,
    Investigation,
    InvestigationEvent,
    InvestigationFinding,
    Repository,
    Revision,
    TestRecommendation,
    User,
)
from aftermath.db.session import get_db, session_scope
from aftermath.ingest.scanner import ensure_clone
from aftermath.jobs.queue import enqueue_investigation, enqueue_test_run
from aftermath.sandbox import runner as sandbox_runner

router = APIRouter(tags=["investigations"])

ACTIVE = ("queued", "running")


def _now() -> datetime:
    return datetime.now(UTC)


def ai_configured() -> bool:
    return default_provider(get_settings()) is not None


def _ai_settings() -> Settings:
    """The settings an AI call may use for the person asking: the server's for its owner, and
    for everyone else only their own key."""
    who = access.current()
    s = get_settings()
    if who.is_admin:
        return s
    with session_scope() as db:
        user = db.get(User, who.user_id) if who.user_id else None
        return access.settings_for_user_key(user or User(handle="anonymous"), s)


def _default(s: Settings | None = None) -> dict[str, Any]:
    s = s or get_settings()
    p = default_provider(s)
    if p is None:
        return {"provider": None, "model": None}
    model = (s.ai_model if s.ai_provider == p.id else None) or p.default_model
    return {"provider": p.id, "model": model}


def _names(db: Session, analysis_ids: set[int]) -> dict[int, tuple[str | None, str | None]]:
    if not analysis_ids:
        return {}
    rows = db.execute(
        select(ChangeAnalysis.id, ChangeAnalysis.title, Repository.owner, Repository.name)
        .join(Repository, Repository.id == ChangeAnalysis.repository_id)
        .where(ChangeAnalysis.id.in_(analysis_ids))
    ).all()
    return {i: (title, f"{owner}/{name}") for i, title, owner, name in rows}


def _brief(inv: Investigation, names: dict, counts: dict[int, int]) -> InvestigationBrief:
    out = InvestigationBrief.model_validate(inv)
    out.headline = (inv.report or {}).get("headline")
    out.findings_count = counts.get(inv.id, 0)
    out.analysis_title, out.repository_name = names.get(inv.analysis_id, (None, None))
    return out


def _counts(db: Session, ids: list[int]) -> dict[int, int]:
    if not ids:
        return {}
    return dict(
        db.execute(
            select(InvestigationFinding.investigation_id, func.count())
            .where(InvestigationFinding.investigation_id.in_(ids))
            .group_by(InvestigationFinding.investigation_id)
        ).all()
    )


def _get(db: Session, inv_id: int) -> Investigation:
    return get_investigation_or_404(db, inv_id)


def _test_out(t: TestRecommendation, names: dict) -> GeneratedTestOut:
    out = GeneratedTestOut.model_validate(t)
    out.analysis_title, out.repository_name = names.get(t.analysis_id, (None, None))
    return out


# ── status ──────────────────────────────────────────────────────────────────────────────────


@router.get("/api/ai/status")
def ai_status() -> dict[str, Any]:
    s = _ai_settings()
    d = _default(s)
    who = access.current()
    shared = 0 if who.is_admin else get_settings().public_ai_daily_limit
    return {
        "configured": d["provider"] is not None or shared > 0,
        "provider": d["provider"],
        "model": d["model"],
        # "server": the owner's keys; "user": the person's own key; None: no key yet.
        "key_source": "server" if who.is_admin else ("user" if d["provider"] else None),
        "shared_daily_limit": shared,
        "providers": [p.id for p in PROVIDERS if is_configured(p, s)],
        "budget_tokens": s.investigation_token_budget,
        "sandbox": {
            "mode": s.sandbox,
            "available": s.sandbox == "docker" and sandbox_runner.docker_available(),
        },
    }


@router.get("/api/ai/providers")
def ai_providers() -> dict[str, Any]:
    """Every supported provider and whether this server has it configured (never the key).

    For anyone but the owner, "configured" means their own key, and only hosted providers are
    listed (a base URL would let anyone point the server at an internal address)."""
    s = _ai_settings()
    admin = access.current().is_admin
    out = []
    for p in PROVIDERS:
        if not admin and p.id not in access.PUBLIC_PROVIDERS:
            continue
        key_var = f"AFTERMATH_{p.key_setting.upper()}" if p.key_setting else None
        base_var = (
            f"AFTERMATH_{p.base_setting.upper()}"
            if p.base_setting and p.id != "anthropic"
            else None
        )
        out.append(
            {
                "id": p.id,
                "label": p.label,
                "configured": is_configured(p, s),
                "default_model": (s.ai_model if s.ai_provider == p.id else None) or p.default_model,
                "base_url": provider_base(p, s),
                "key_variable": key_var,
                "also_reads": list(p.key_env),
                "base_variable": base_var,
                "structured_output": p.structured == "json_schema",
                "note": p.note,
            }
        )
    return {**_default(s), "providers": out}


@router.get("/api/ai/providers/{provider_id}/models")
def ai_provider_models(provider_id: str) -> dict[str, Any]:
    s = _ai_settings()
    p = BY_ID.get(provider_id)
    if p is None:
        raise HTTPException(status_code=404, detail="Unknown provider")
    if not is_configured(p, s):
        raise HTTPException(status_code=409, detail=f"{p.label} is not configured")
    try:
        return {"provider": p.id, "models": list_models(p, s)}
    except Exception as exc:  # noqa: BLE001 - a provider that cannot list models is not fatal
        return {"provider": p.id, "models": [], "error": str(exc)[:300]}


# ── investigations ──────────────────────────────────────────────────────────────────────────


@router.post(
    "/api/analyses/{analysis_id}/investigations",
    response_model=InvestigationBrief,
    status_code=status.HTTP_202_ACCEPTED,
)
def create_investigation(
    analysis_id: int, body: InvestigationCreate | None = None, db: Session = Depends(get_db)
) -> InvestigationBrief:
    a = get_analysis_or_404(db, analysis_id)
    if a.status != "done":
        raise HTTPException(status_code=409, detail="The change analysis has not finished yet")
    body = body or InvestigationCreate()
    s = get_settings()
    who = access.current()
    since = datetime.now(UTC) - timedelta(days=1)

    def count(*where: Any) -> int:
        return db.scalar(
            select(func.count())
            .select_from(Investigation)
            .where(Investigation.created_at >= since, *where)
        )

    key_source, use = "server", s
    if not who.is_admin:
        if count(Investigation.requested_by == who.user_id) >= s.public_investigations_per_day:
            raise HTTPException(
                status_code=429,
                detail=f"Each account can run {s.public_investigations_per_day} investigations "
                "a day on this server. Try again tomorrow.",
            )
        user = db.get(User, who.user_id)
        if user is not None and user.ai_key:
            key_source, use = "user", access.settings_for_user_key(user, s)
        elif (
            not s.public_ai_daily_limit
            or count(
                Investigation.requested_by == who.user_id, Investigation.key_source == "server"
            )
            >= s.public_ai_daily_limit
        ):
            raise HTTPException(
                status_code=403,
                detail="Add your own AI key in Settings (Your AI key) to run investigations. "
                "It is stored encrypted and used only for your runs.",
            )
    # The server's keys have their own daily budget, whoever spends them.
    cap = s.max_investigations_per_day
    if key_source == "server" and cap and count(Investigation.key_source == "server") >= cap:
        raise HTTPException(
            status_code=429,
            detail=f"The daily limit of {cap} investigations is reached "
            "(AFTERMATH_MAX_INVESTIGATIONS_PER_DAY); it protects the AI provider's budget.",
        )
    try:
        provider, model = resolve(use, body.provider, body.model)
    except ProviderError as exc:
        code = 422 if body.provider or body.model else 503
        raise HTTPException(status_code=code, detail=str(exc)) from exc
    running = db.scalar(
        select(Investigation.id).where(
            Investigation.analysis_id == a.id, Investigation.status.in_(ACTIVE)
        )
    )
    if running:
        raise HTTPException(status_code=409, detail=f"Investigation {running} is already running")
    inv = Investigation(
        analysis_id=a.id,
        repository_id=a.repository_id,
        provider=provider.id,
        model=model,
        key_source=key_source,
        requested_by=who.user_id,
        budget_tokens=s.investigation_token_budget,
    )
    db.add(inv)
    db.flush()
    audit.record(
        db, "investigation.requested", None, actor=ACTOR, investigation_id=inv.id, analysis_id=a.id
    )
    db.commit()
    enqueue_investigation(inv.id)
    return _brief(inv, _names(db, {a.id}), {})


@router.get("/api/investigations", response_model=list[InvestigationBrief])
def list_investigations(
    analysis_id: int | None = None,
    repo: int | None = None,
    limit: int = Query(50, ge=1, le=200),
    db: Session = Depends(get_db),
) -> list[InvestigationBrief]:
    q = (
        select(Investigation)
        .where(access.repo_filter(Investigation.repository_id))
        .order_by(Investigation.created_at.desc(), Investigation.id.desc())
    )
    if analysis_id is not None:
        q = q.where(Investigation.analysis_id == analysis_id)
    if repo is not None:
        q = q.where(Investigation.repository_id == repo)
    items = db.scalars(q.limit(limit)).all()
    names = _names(db, {i.analysis_id for i in items})
    counts = _counts(db, [i.id for i in items])
    return [_brief(i, names, counts) for i in items]


@router.get("/api/investigations/{inv_id}", response_model=InvestigationDetail)
def get_investigation(inv_id: int, db: Session = Depends(get_db)) -> InvestigationDetail:
    inv = _get(db, inv_id)
    names = _names(db, {inv.analysis_id})
    findings = db.scalars(
        select(InvestigationFinding)
        .where(InvestigationFinding.investigation_id == inv.id)
        .order_by(InvestigationFinding.id)
    ).all()
    tests = db.scalars(
        select(TestRecommendation)
        .where(TestRecommendation.investigation_id == inv.id)
        .order_by(TestRecommendation.rank)
    ).all()
    base = _brief(inv, names, {inv.id: len(findings)})
    a = db.get(ChangeAnalysis, inv.analysis_id)
    analysis = AnalysisBrief.model_validate(a) if a else None
    if analysis:
        analysis.repository_name = names.get(inv.analysis_id, (None, None))[1]
    return InvestigationDetail(
        **base.model_dump(),
        report=inv.report or {},
        analysis=analysis,
        findings=[InvestigationFindingOut.model_validate(f) for f in findings],
        tests=[_test_out(t, names) for t in tests],
    )


@router.delete("/api/investigations/{inv_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_investigation(inv_id: int, db: Session = Depends(get_db)) -> None:
    inv = _get(db, inv_id)
    if inv.status in ACTIVE:
        raise HTTPException(status_code=409, detail="The investigation is still running")
    running = db.scalar(
        select(TestRecommendation.id).where(
            TestRecommendation.investigation_id == inv.id,
            TestRecommendation.status.in_(("approved", "running")),
        )
    )
    if running:
        raise HTTPException(status_code=409, detail="One of its tests is running")
    db.delete(inv)
    audit.record(db, "investigation.deleted", None, actor=ACTOR, investigation_id=inv_id)
    db.commit()


def _events_after(inv_id: int, after: int) -> tuple[list[dict[str, Any]], str | None]:
    with session_scope() as s:
        inv = s.get(Investigation, inv_id)
        if inv is None:
            return [], None
        rows = s.scalars(
            select(InvestigationEvent)
            .where(InvestigationEvent.investigation_id == inv_id, InvestigationEvent.seq > after)
            .order_by(InvestigationEvent.seq)
            .limit(500)
        ).all()
        return [
            InvestigationEventOut.model_validate(r).model_dump(mode="json") for r in rows
        ], inv.status


@router.get("/api/investigations/{inv_id}/events", response_model=list[InvestigationEventOut])
def list_events(inv_id: int, after: int = 0, db: Session = Depends(get_db)) -> list[dict[str, Any]]:
    _get(db, inv_id)
    return _events_after(inv_id, after)[0]


@router.get("/api/investigations/{inv_id}/stream")
async def stream_events(inv_id: int, request: Request, after: int = 0) -> StreamingResponse:
    """Server-Sent Events: each investigation event as it is written, then ``end``."""
    _, st = await asyncio.to_thread(_events_after, inv_id, 10**9)
    if st is None:
        raise HTTPException(status_code=404, detail="Investigation not found")

    async def stream():
        last, idle = after, 0.0
        while True:
            if await request.is_disconnected():
                return
            events, st = await asyncio.to_thread(_events_after, inv_id, last)
            for e in events:
                last = e["seq"]
                yield f"id: {e['seq']}\nevent: step\ndata: {json.dumps(e)}\n\n"
            if st is None or (st not in ACTIVE and not events):
                yield f"event: end\ndata: {json.dumps({'status': st})}\n\n"
                return
            if events:
                idle = 0.0
            else:
                idle += 0.5
                if idle >= 15:
                    idle = 0.0
                    yield ": keep-alive\n\n"
            await asyncio.sleep(0.5)

    headers = {"Cache-Control": "no-cache", "X-Accel-Buffering": "no"}
    return StreamingResponse(stream(), media_type="text/event-stream", headers=headers)


@router.get("/api/investigations/{inv_id}/export")
def export_investigation(
    inv_id: int, format: str = Query("md", pattern="^(md|json)$"), db: Session = Depends(get_db)
):
    detail = get_investigation(inv_id, db)
    stem = f"aftermath-investigation-{inv_id}"
    if format == "json":
        body = json.dumps(detail.model_dump(mode="json"), indent=2)
        return PlainTextResponse(
            body,
            media_type="application/json",
            headers={"Content-Disposition": f'attachment; filename="{stem}.json"'},
        )
    return PlainTextResponse(
        to_markdown(detail),
        media_type="text/markdown",
        headers={"Content-Disposition": f'attachment; filename="{stem}.md"'},
    )


def to_markdown(d: InvestigationDetail) -> str:
    r = d.report or {}
    a = d.analysis
    lines = [f"# Investigation {d.id}: {d.analysis_title or 'change'}", ""]
    if a:
        lines += [
            f"- Repository: {d.repository_name}",
            f"- Change: {a.kind} {a.base_ref or a.base_sha or ''}"
            f" → {a.head_ref or a.head_sha or ''}",
            f"- Rules-engine risk: {a.risk_level} ({a.risk_score}/100)",
        ]
    lines += [
        f"- Model: {d.model} · "
        f"{d.input_tokens + d.cache_read_tokens + d.cache_write_tokens:,} input"
        f" and {d.output_tokens:,} output tokens · about ${d.cost_usd:.2f}",
        "",
    ]
    if r.get("headline"):
        lines += [f"**{r['headline']}**", ""]
    if r.get("summary_points"):
        lines += ["## What we found", ""] + [f"- {p}" for p in r["summary_points"]] + [""]
    if d.findings:
        lines += ["## Findings", ""]
        for f in d.findings:
            where = f"{f.path}:{f.line}" if f.line else f.path
            lines += [
                f"### {f.severity.upper()} · {f.title}",
                "",
                f"`{where}`",
                "",
                f.explanation,
                "",
            ]
            for e in f.evidence:
                lines.append(f"- `{e['path']}:{e['line']}` ({e['side']}): `{e['quote']}`")
            lines.append("")
    if d.tests:
        lines += ["## Generated tests", ""]
        for t in d.tests:
            verdict = (t.results or {}).get("verdict_text") or f"status: {t.status}"
            lines += [
                f"### `{t.test_path}`",
                "",
                t.rationale,
                "",
                f"_{verdict}_",
                "",
                "```python",
                t.code or "",
                "```",
                "",
            ]
    if r.get("open_questions"):
        lines += ["## Open questions", ""] + [f"- {q}" for q in r["open_questions"]] + [""]
    ev = r.get("evidence") or {}
    rejected = r.get("rejected_claims") or []
    lines += [
        "## Evidence",
        "",
        f"Every finding above cites code that Aftermath checked. {len(rejected)} claim(s) were "
        f"removed because their evidence did not match the code. References checked: "
        f"{ev.get('verified', 0)} verified of {ev.get('refs', 0)} cited.",
        "",
    ]
    return "\n".join(lines)


@router.post(
    "/api/investigation-findings/{finding_id}/verdict", response_model=InvestigationFindingOut
)
def set_verdict(finding_id: int, body: VerdictIn, db: Session = Depends(get_db)):
    f = db.get(InvestigationFinding, finding_id)
    if f is None:
        raise HTTPException(status_code=404, detail="Finding not found")
    try:
        _get(db, f.investigation_id)
    except HTTPException:
        raise HTTPException(status_code=404, detail="Finding not found") from None
    f.human_verdict = body.verdict
    f.verdict_at = _now() if body.verdict else None
    audit.record(
        db,
        "investigation.finding.verdict",
        f.path,
        actor=ACTOR,
        finding_id=f.id,
        verdict=body.verdict,
    )
    db.commit()
    return InvestigationFindingOut.model_validate(f)


@router.get("/api/analyses/{analysis_id}/source")
def side_source(
    analysis_id: int,
    path: str,
    side: str = Query("head", pattern="^(base|head)$"),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """A file as it is before (base) or after (head) a change, for evidence links."""
    a = get_analysis_or_404(db, analysis_id)
    rev = db.get(Revision, a.revision_id) if a.revision_id else None
    base = a.base_sha or (rev.commit_sha if rev else None)
    if not base:
        raise HTTPException(status_code=409, detail="The analysis has no base revision")
    view = ChangeView(ensure_clone(get_settings(), a.repository_id), base, a.head_sha, a.diff_text)
    try:
        text = view.read(path, side)
    except ViewError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    if text is None:
        raise HTTPException(status_code=404, detail=f"{path} does not exist on the {side} side")
    return {"path": path, "side": side, "content": text[:400_000], "truncated": len(text) > 400_000}


# ── generated tests ─────────────────────────────────────────────────────────────────────────


@router.get("/api/tests", response_model=list[GeneratedTestOut])
def list_tests(
    status_: str | None = Query(None, alias="status"),
    repo: int | None = None,
    limit: int = Query(200, ge=1, le=500),
    db: Session = Depends(get_db),
) -> list[GeneratedTestOut]:
    q = (
        select(TestRecommendation)
        .join(ChangeAnalysis, ChangeAnalysis.id == TestRecommendation.analysis_id)
        .where(
            TestRecommendation.kind == "generated",
            access.repo_filter(ChangeAnalysis.repository_id),
        )
        .order_by(TestRecommendation.id.desc())
    )
    if status_:
        q = q.where(TestRecommendation.status == status_)
    if repo is not None:
        q = q.where(ChangeAnalysis.repository_id == repo)
    items = db.scalars(q.limit(limit)).all()
    names = _names(db, {t.analysis_id for t in items})
    return [_test_out(t, names) for t in items]


def _generated(db: Session, test_id: int) -> TestRecommendation:
    t = get_test_or_404(db, test_id)
    if t.kind != "generated":
        raise HTTPException(status_code=404, detail="Generated test not found")
    return t


@router.get("/api/tests/{test_id}", response_model=GeneratedTestOut)
def get_test(test_id: int, db: Session = Depends(get_db)) -> GeneratedTestOut:
    t = _generated(db, test_id)
    return _test_out(t, _names(db, {t.analysis_id}))


@router.post("/api/tests/{test_id}/approve", response_model=GeneratedTestOut)
def approve_test(test_id: int, db: Session = Depends(get_db)) -> GeneratedTestOut:
    """A person approves running this test once. Each run needs its own approval."""
    t = _generated(db, test_id)
    if t.status in ("approved", "running"):
        raise HTTPException(status_code=409, detail="This test is already queued or running")
    s = get_settings()
    if s.sandbox != "docker" or not sandbox_runner.docker_available():
        raise HTTPException(
            status_code=409,
            detail="This server has no Docker sandbox, so it cannot run tests. Copy the test and "
            "run it in your own clone, or run Aftermath on a host with Docker.",
        )
    t.status, t.approved_at = "approved", _now()
    audit.record(db, "test.approved", t.test_path, actor=ACTOR, test_id=t.id)
    db.commit()
    enqueue_test_run(t.id)
    return _test_out(t, _names(db, {t.analysis_id}))


@router.post("/api/tests/{test_id}/reject", response_model=GeneratedTestOut)
def reject_test(test_id: int, db: Session = Depends(get_db)) -> GeneratedTestOut:
    t = _generated(db, test_id)
    if t.status in ("approved", "running"):
        raise HTTPException(status_code=409, detail="This test is already queued or running")
    t.status = "rejected"
    audit.record(db, "test.rejected", t.test_path, actor=ACTOR, test_id=t.id)
    db.commit()
    return _test_out(t, _names(db, {t.analysis_id}))


# ── agents ──────────────────────────────────────────────────────────────────────────────────


@router.get("/api/agents")
def agents(db: Session = Depends(get_db)) -> dict[str, Any]:
    s = get_settings()
    stats: dict[str, dict[str, float]] = defaultdict(lambda: defaultdict(float))
    recent = db.scalars(
        select(Investigation)
        .where(Investigation.status == "done", access.repo_filter(Investigation.repository_id))
        .order_by(Investigation.id.desc())
        .limit(200)
    ).all()
    for inv in recent:
        for name, a in ((inv.report or {}).get("agents") or {}).items():
            st = stats[name]
            if a.get("status") == "done":
                st["runs"] += 1
                st["duration_ms"] += a.get("duration_ms", 0)
                st["tool_calls"] += a.get("tool_calls", 0)
                st["input_tokens"] += a.get("input_tokens", 0)
                st["output_tokens"] += a.get("output_tokens", 0)
                st["cost_usd"] += a.get("cost_usd", 0)
            elif a.get("status") in ("skipped", "cached"):
                st["skipped"] += 1
            elif a.get("status") == "failed":
                st["failed"] += 1
    verdicts = dict(
        db.execute(
            select(InvestigationFinding.human_verdict, func.count())
            .join(Investigation, Investigation.id == InvestigationFinding.investigation_id)
            .where(
                InvestigationFinding.human_verdict.is_not(None),
                access.repo_filter(Investigation.repository_id),
            )
            .group_by(InvestigationFinding.human_verdict)
        ).all()
    )
    reviewed = sum(verdicts.values())
    totals = db.execute(
        select(
            func.count(),
            func.coalesce(func.sum(Investigation.cost_usd), 0.0),
            func.avg(Investigation.duration_ms),
        ).where(Investigation.status == "done", access.repo_filter(Investigation.repository_id))
    ).one()
    out = []
    for spec in SPECS:
        st = stats.get(spec.name, {})
        runs = int(st.get("runs", 0))
        out.append(
            {
                "name": spec.name,
                "description": DESCRIPTIONS[spec.name],
                "effort": spec.effort,
                "tools": spec.tools,
                "runs": runs,
                "skipped": int(st.get("skipped", 0)),
                "failed": int(st.get("failed", 0)),
                "avg_duration_ms": int(st["duration_ms"] / runs) if runs else None,
                "avg_tool_calls": round(st["tool_calls"] / runs, 1) if runs else None,
                "avg_cost_usd": round(st["cost_usd"] / runs, 4) if runs else None,
                "tokens": int(st.get("input_tokens", 0) + st.get("output_tokens", 0)),
            }
        )
    return {
        **_default(),
        "configured": ai_configured(),
        "budget_tokens": s.investigation_token_budget,
        "agents": out,
        "investigations": {
            "done": totals[0],
            "cost_usd": round(float(totals[1]), 4),
            "avg_duration_ms": int(totals[2]) if totals[2] else None,
        },
        "human_review": {
            "reviewed": reviewed,
            "confirmed": verdicts.get("confirmed", 0),
            "rejected": verdicts.get("rejected", 0),
            "rejected_rate": round(verdicts.get("rejected", 0) / reviewed, 3) if reviewed else None,
        },
    }
