"""Pull request review comments drafted from an investigation's findings.

GitHub only accepts line comments on lines inside the pull request's diff, so each finding is
anchored on its own line when that line is in the diff, else on the changed line its evidence
cites. Nothing is posted until a person approves the single comment, and only when the
repository allows review comments.
"""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import delete, select

from aftermath.db.models import (
    ChangeAnalysis,
    GitHubCheck,
    Investigation,
    InvestigationFinding,
    Repository,
    ReviewDraft,
)
from aftermath.db.session import session_scope
from aftermath.github.checks import policy
from aftermath.github.client import GitHub, GitHubError, token_for
from aftermath.impact.diff import DiffError, parse_unified

FOOTER = "\n\n_Drafted by Aftermath from a verified finding and posted after review._"


class DraftError(Exception):
    def __init__(self, message: str, status: int = 409):
        super().__init__(message)
        self.status = status


def commentable_lines(diff_text: str | None) -> dict[str, set[int]]:
    """Head-side line numbers inside the diff's hunks (added and context lines), per file."""
    try:
        files = parse_unified(diff_text) if diff_text else []
    except DiffError:
        return {}
    out: dict[str, set[int]] = {}
    for fd in files:
        if not fd.new_path:
            continue
        lines = out.setdefault(fd.new_path, set())
        for h in fd.hunks:
            n = h.new_start
            for raw in h.lines:
                if raw.startswith("-") or raw.startswith("\\"):
                    continue
                lines.add(n)
                n += 1
    return out


def build_drafts(investigation_id: int) -> int:
    """Replace this investigation's unposted drafts with fresh ones. Returns how many."""
    with session_scope() as s:
        inv = s.get(Investigation, investigation_id)
        if inv is None:
            raise DraftError("Investigation not found", 404)
        a = s.get(ChangeAnalysis, inv.analysis_id)
        if a.kind != "pr" or not a.pr_number:
            raise DraftError("Review comments can only be drafted for pull request analyses.")
        diff_lines = commentable_lines(a.diff_text)
        findings = s.scalars(
            select(InvestigationFinding).where(InvestigationFinding.investigation_id == inv.id)
        ).all()
        s.execute(
            delete(ReviewDraft).where(
                ReviewDraft.investigation_id == inv.id, ReviewDraft.status != "posted"
            )
        )
        merged: dict[tuple[str, int], list[tuple[int, str]]] = {}
        for f in findings:
            if f.human_verdict == "rejected":
                continue
            anchor = _anchor(f, diff_lines)
            if anchor is None:
                continue
            where = f"{f.path}:{f.line}" if f.line else f.path
            elsewhere = "" if anchor[0] == f.path else f"\n\nShows up in `{where}`."
            body = f"**{f.severity.title()} impact: {f.title}**\n\n{f.explanation}{elsewhere}"
            merged.setdefault(anchor, []).append((f.id, body))
        for (path, line), items in merged.items():
            s.add(
                ReviewDraft(
                    investigation_id=inv.id,
                    finding_id=items[0][0],
                    path=path,
                    line=line,
                    body="\n\n---\n\n".join(b for _, b in items) + FOOTER,
                )
            )
        return len(merged)


def _anchor(f: InvestigationFinding, diff_lines: dict[str, set[int]]) -> tuple[str, int] | None:
    if f.line and f.line in diff_lines.get(f.path, ()):
        return f.path, f.line
    for e in f.evidence or []:
        if e.get("side") == "head" and e.get("line") in diff_lines.get(e.get("path"), ()):
            return e["path"], e["line"]
    return None


def post_draft(draft_id: int) -> ReviewDraft:
    """Post one approved draft as a line comment on the pull request."""
    with session_scope() as s:
        d = s.get(ReviewDraft, draft_id)
        if d is None:
            raise DraftError("Draft not found", 404)
        if d.status == "posted":
            raise DraftError("This comment was already posted.")
        inv = s.get(Investigation, d.investigation_id)
        a = s.get(ChangeAnalysis, inv.analysis_id)
        repo = s.get(Repository, a.repository_id)
        if policy(repo).get("review_comments") != "approval":
            raise DraftError(
                "Review comments are off for this repository. Allow them in the repository's "
                "GitHub settings first."
            )
        check = s.scalar(select(GitHubCheck).where(GitHubCheck.analysis_id == a.id))
        commit = (check.head_sha if check else None) or a.head_sha
        if not commit:
            raise DraftError("The pull request's head commit is unknown.")
        owner, name, inst, pr = repo.owner, repo.name, repo.installation_id, a.pr_number
        payload = {
            "body": d.body,
            "commit_id": commit,
            "path": d.path,
            "line": d.line,
            "side": "RIGHT",
        }
    try:
        out = GitHub(owner, name, token_for(inst)).write(
            "POST", f"/pulls/{pr}/comments", payload, "github.review_comment.posted",
            pr=pr, draft_id=draft_id, file=payload["path"], line=payload["line"],
        )  # fmt: skip
        status, cid, url, error = "posted", out.get("id"), out.get("html_url"), None
    except GitHubError as exc:
        status, cid, url, error = "failed", None, None, str(exc)
    with session_scope() as s:
        d = s.get(ReviewDraft, draft_id)
        d.status, d.github_comment_id, d.url, d.error = status, cid, url, error
        d.posted_at = datetime.now(UTC) if status == "posted" else None
        s.flush()
        s.expunge(d)
        return d
