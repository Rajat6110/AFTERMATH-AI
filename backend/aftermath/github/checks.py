"""Pull request check runs: started when a webhook queues an analysis, then completed.

Posting check runs is off for every repository until a person enables it (Repository settings).
GitHub problems never fail the analysis; they are recorded on the check and in the audit log.
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select

from aftermath.config import get_settings
from aftermath.db.models import (
    ChangeAnalysis,
    GitHubCheck,
    ImpactFinding,
    Repository,
    TestRecommendation,
)
from aftermath.db.session import session_scope
from aftermath.github.client import GitHub, GitHubError, token_for

log = logging.getLogger(__name__)

CHECK_NAME = "Aftermath impact"
DEFAULT_POLICY: dict[str, Any] = {
    "github_checks": False,
    "review_comments": "off",
    "fail_on_high": False,
}
MAX_SUMMARY = 60_000


def policy(repo: Repository) -> dict[str, Any]:
    return {**DEFAULT_POLICY, **(repo.settings or {})}


def _now() -> datetime:
    return datetime.now(UTC)


def _client(repo: Repository) -> GitHub:
    return GitHub(repo.owner, repo.name, token_for(repo.installation_id))


def on_analysis_started(analysis_id: int) -> None:
    """Mark the pull request's check run as in progress (if the repository allows check runs)."""
    with session_scope() as s:
        check = s.scalar(select(GitHubCheck).where(GitHubCheck.analysis_id == analysis_id))
        if check is None:
            return
        repo = s.get(Repository, check.repository_id)
        if not policy(repo).get("github_checks"):
            check.status = "skipped"
            return
        owner, name, inst, sha, pr = (
            repo.owner,
            repo.name,
            repo.installation_id,
            check.head_sha,
            check.pr_number,
        )
    try:
        gh = GitHub(owner, name, token_for(inst))
        out = gh.write(
            "POST",
            "/check-runs",
            {
                "name": CHECK_NAME,
                "head_sha": sha,
                "status": "in_progress",
                "details_url": _report_url(analysis_id),
                "output": {
                    "title": "Analysing the change",
                    "summary": "Aftermath is mapping what this pull request can affect.",
                },
            },
            "github.check_run.created",
            pr=pr,
            analysis_id=analysis_id,
        )
        status, run_id, error = "in_progress", out.get("id"), None
    except GitHubError as exc:
        status, run_id, error = "failed", None, str(exc)
    with session_scope() as s:
        check = s.scalar(select(GitHubCheck).where(GitHubCheck.analysis_id == analysis_id))
        check.status, check.check_run_id, check.error, check.updated_at = (
            status,
            run_id,
            error,
            _now(),
        )


def on_analysis_finished(analysis_id: int) -> None:
    """Complete the check run with the impact summary."""
    with session_scope() as s:
        check = s.scalar(select(GitHubCheck).where(GitHubCheck.analysis_id == analysis_id))
        if check is None or check.status == "skipped":
            return
        repo = s.get(Repository, check.repository_id)
        if not policy(repo).get("github_checks"):
            check.status = "skipped"
            return
        a = s.get(ChangeAnalysis, analysis_id)
        output, conclusion = check_output(s, a, policy(repo))
        owner, name, inst = repo.owner, repo.name, repo.installation_id
        sha, pr, run_id = check.head_sha, check.pr_number, check.check_run_id
    payload = {
        "name": CHECK_NAME,
        "status": "completed",
        "conclusion": conclusion,
        "completed_at": _now().isoformat(),
        "details_url": _report_url(analysis_id),
        "output": output,
    }
    try:
        gh = GitHub(owner, name, token_for(inst))
        if run_id:
            gh.write(
                "PATCH",
                f"/check-runs/{run_id}",
                payload,
                "github.check_run.completed",
                pr=pr,
                analysis_id=analysis_id,
            )
        else:
            out = gh.write(
                "POST", "/check-runs", {**payload, "head_sha": sha}, "github.check_run.completed",
                pr=pr, analysis_id=analysis_id,
            )  # fmt: skip
            run_id = out.get("id")
        status, error = "completed", None
    except GitHubError as exc:
        status, error = "failed", str(exc)
    with session_scope() as s:
        check = s.scalar(select(GitHubCheck).where(GitHubCheck.analysis_id == analysis_id))
        check.status, check.error, check.updated_at = status, error, _now()
        check.check_run_id = run_id
        check.conclusion = conclusion if status == "completed" else None


def _report_url(analysis_id: int) -> str:
    return f"{get_settings().public_url.rstrip('/')}/changes/{analysis_id}"


def check_output(s, a: ChangeAnalysis, pol: dict[str, Any]) -> tuple[dict[str, str], str]:
    """The check run's title, summary and details, and its conclusion."""
    url = _report_url(a.id)
    if a.status != "done":
        return (
            {
                "title": "Aftermath could not analyse this change",
                "summary": f"{a.error or 'The analysis failed.'}\n\n[Open in Aftermath]({url})",
            },
            "neutral",
        )
    summ = a.summary or {}
    findings = s.scalars(
        select(ImpactFinding)
        .where(ImpactFinding.analysis_id == a.id)
        .order_by(ImpactFinding.depth, ImpactFinding.confirmed.desc(), ImpactFinding.path)
    ).all()
    tests = s.scalars(
        select(TestRecommendation)
        .where(TestRecommendation.analysis_id == a.id, TestRecommendation.kind == "existing")
        .order_by(TestRecommendation.rank)
    ).all()
    affected = summ.get("affected_files", 0)
    level = (a.risk_level or "low").upper()
    files = "file" if affected == 1 else "files"
    title = f"{level.title()} risk ({a.risk_score}/100) · {affected} {files} affected"
    order = {"breaking": 0, "direct": 1, "transitive": 2}
    top = sorted(findings, key=lambda f: (order.get(f.severity, 3), not f.confirmed, f.depth))[:3]
    lines = [
        f"**Risk: {level}** ({a.risk_score}/100) · **{summ.get('direct', 0)}** direct and "
        f"**{summ.get('transitive', 0)}** further dependants · **{len(tests)}** tests recommended",
        "",
    ]
    if top:
        lines += ["### What this change can affect", ""]
        for i, f in enumerate(top, 1):
            tag = (
                "breaking"
                if f.severity == "breaking"
                else ("inferred" if not f.confirmed else f.severity)
            )
            lines.append(f"{i}. `{f.path}` ({tag}): {f.explanation}")
        lines.append("")
    else:
        lines += ["No other code in the dependency graph uses what changed.", ""]
    py_tests = [t.test_path for t in tests if t.test_path.endswith(".py")]
    if tests:
        lines += ["### Tests to run", ""]
        if py_tests:
            lines += ["```", "pytest " + " ".join(py_tests[:20]), "```"]
        other = [t.test_path for t in tests if not t.test_path.endswith(".py")]
        lines += [f"- `{p}`" for p in other[:20]]
        lines.append("")
    for w in summ.get("warnings") or []:
        lines.append(f"> {w}")
    lines += ["", f"[Full report, evidence and blast radius in Aftermath]({url})"]
    details = ["| Factor | Points | Why |", "|---|---|---|"] + [
        f"| {f['name']} | {f['points']}/{f['max']} | {f['detail']} |" for f in a.risk_factors or []
    ]
    conclusion = "success" if a.risk_level == "low" else "neutral"
    if a.risk_level == "high" and pol.get("fail_on_high"):
        conclusion = "failure"
    return {
        "title": title,
        "summary": "\n".join(lines)[:MAX_SUMMARY],
        "text": "\n".join(details)[:MAX_SUMMARY],
    }, conclusion
