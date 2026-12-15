"""Phase 5: GitHub App webhooks, check runs and approval-gated review comments.

GitHub is replaced by an httpx MockTransport that records every request, so the tests can
assert exactly which writes happen, and that none happen without the configured approval.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import time

import httpx
import jwt
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from sqlalchemy import select

from aftermath.agents import pipeline
from aftermath.config import get_settings
from aftermath.db.models import GitHubCheck, Repository
from aftermath.db.session import session_scope
from aftermath.github import client as gh_client
from aftermath.github.client import verify_signature
from aftermath.impact import sources
from aftermath.jobs.queue import wait_for_inline_jobs
from tests.conftest import _git
from tests.test_agents import GOOD, Scripted
from tests.test_impact import _apply, shop  # noqa: F401 (fixture)

SECRET = "webhook-secret"
APP_ID = "4242"
INSTALLATION = 77
MONEY = "src/shop/utils/money.py"


@pytest.fixture(scope="module")
def app_key():
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pem = key.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
    ).decode()
    return pem, key.public_key()


class FakeGitHub:
    def __init__(self, public_key, fail_checks: bool = False):
        self.public_key = public_key
        self.fail_checks = fail_checks
        self.requests: list[tuple[str, str, dict]] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content) if request.content else {}
        path = request.url.path
        self.requests.append((request.method, path, body))
        auth = request.headers.get("Authorization", "")
        if path == f"/app/installations/{INSTALLATION}/access_tokens":
            claims = jwt.decode(auth.removeprefix("Bearer "), self.public_key, algorithms=["RS256"])
            assert claims["iss"] == APP_ID
            return httpx.Response(
                201, json={"token": "ghs_installation", "expires_at": "2099-01-01T00:00:00Z"}
            )
        assert auth == "Bearer ghs_installation", auth
        if path.endswith("/check-runs") or "/check-runs/" in path:
            if self.fail_checks:
                return httpx.Response(500, json={"message": "GitHub is down"})
            return httpx.Response(201 if request.method == "POST" else 200, json={"id": 99})
        if path.endswith("/pulls/7/comments"):
            return httpx.Response(
                201,
                json={"id": 555, "html_url": "https://github.com/acme/shop/pull/7#discussion_r555"},
            )
        return httpx.Response(404, json={"message": "Not Found"})

    def writes(self):
        return [(m, p) for m, p, _ in self.requests if m != "GET" and "access_tokens" not in p]


@pytest.fixture()
def github(monkeypatch, app_key):
    pem, public = app_key
    s = get_settings()
    monkeypatch.setattr(s, "github_webhook_secret", SECRET)
    monkeypatch.setattr(s, "github_app_id", APP_ID)
    monkeypatch.setattr(
        s, "github_app_private_key", pem.replace("\n", "\\n")
    )  # as an env var holds it
    monkeypatch.setattr(s, "public_url", "https://aftermath.example")
    fake = FakeGitHub(public)
    monkeypatch.setattr(gh_client, "TRANSPORT", httpx.MockTransport(fake))
    monkeypatch.setattr(gh_client, "_tokens", {})
    monkeypatch.setattr(
        sources,
        "pull_request_info",
        lambda *a: {
            "title": "Show three decimals",
            "base": {"ref": "main"},
            "head": {"ref": "decimals"},
        },
    )
    return fake


@pytest.fixture()
def pr_repo(client, shop):  # noqa: F811
    """The scanned benchmark, presented as github.com/acme/shop, with pull request #7."""
    rid, repo = shop
    _git(repo, "checkout", "-q", "-b", "decimals")
    _apply(repo, [{"path": MONEY, "find": ".2f", "replace": ".3f"}])
    _git(repo, "commit", "-q", "-am", "Show three decimals")
    head = _git_out(repo, "rev-parse", "HEAD")
    _git(repo, "update-ref", "refs/pull/7/head", head)
    _git(repo, "checkout", "-q", "main")
    with session_scope() as s:
        r = s.get(Repository, rid)
        r.provider, r.owner, r.name, r.default_branch = "github", "acme", "shop", "main"
    return rid, repo, head


def _git_out(repo, *args) -> str:
    import subprocess

    return subprocess.run(
        ["git", *args], cwd=repo, capture_output=True, text=True, check=True
    ).stdout.strip()


def send(client, event: str, payload: dict, secret: str = SECRET, sign: bool = True):
    body = json.dumps(payload).encode()
    headers = {
        "X-GitHub-Event": event,
        "X-GitHub-Delivery": "d-1",
        "Content-Type": "application/json",
    }
    if sign:
        headers["X-Hub-Signature-256"] = (
            "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
        )
    return client.post("/api/github/webhook", content=body, headers=headers)


def pr_event(head: str, action: str = "opened") -> dict:
    return {
        "action": action,
        "number": 7,
        "installation": {"id": INSTALLATION},
        "repository": {"full_name": "Acme/Shop", "default_branch": "main"},
        "pull_request": {
            "number": 7,
            "title": "Show three decimals",
            "head": {"ref": "decimals", "sha": head},
            "base": {"ref": "main"},
        },
    }


# ── signatures ──────────────────────────────────────────────────────────────────────────────


def test_signature_verification():
    body = b'{"a": 1}'
    good = "sha256=" + hmac.new(b"k", body, hashlib.sha256).hexdigest()
    assert verify_signature("k", body, good)
    assert not verify_signature("k", body + b" ", good)
    assert not verify_signature("other", body, good)
    assert not verify_signature("k", body, None) and not verify_signature("k", body, "sha1=abc")


def test_webhook_refuses_unsigned_or_unconfigured(client, monkeypatch):
    assert send(client, "ping", {}).status_code == 503  # no secret configured
    monkeypatch.setattr(get_settings(), "github_webhook_secret", SECRET)
    assert send(client, "ping", {}, sign=False).status_code == 401
    assert send(client, "ping", {}, secret="wrong").status_code == 401
    assert send(client, "ping", {"zen": "hi"}).json()["handled"] is True


# ── pull requests and check runs ────────────────────────────────────────────────────────────


def test_pr_webhook_without_policy_writes_nothing(client, pr_repo, github):
    rid, _, head = pr_repo
    r = send(client, "pull_request", pr_event(head))
    assert r.status_code == 200 and r.json()["handled"], r.json()
    wait_for_inline_jobs()
    a = client.get(f"/api/analyses/{r.json()['analysis_id']}").json()
    assert a["status"] == "done" and a["kind"] == "pr" and a["pr_number"] == 7, a["error"]
    assert ("src/shop/utils/money.py", "fmt", "body_changed") in {
        (c["path"], c["qualified_name"], c["change_kind"]) for c in a["changed_symbols"]
    }
    assert github.writes() == []  # the repository has not allowed check runs
    with session_scope() as s:
        check = s.scalar(select(GitHubCheck))
        assert check.status == "skipped" and check.head_sha == head
    pulls = client.get(f"/api/repos/{rid}/github").json()
    assert pulls["installation_id"] == INSTALLATION and pulls["policy"]["github_checks"] is False


def test_pr_webhook_posts_a_check_run(client, pr_repo, github):
    rid, _, head = pr_repo
    assert client.patch(f"/api/repos/{rid}/github", json={"github_checks": True}).json()["policy"][
        "github_checks"
    ]
    t0 = time.monotonic()
    r = send(client, "pull_request", pr_event(head, "synchronize"))
    wait_for_inline_jobs()
    elapsed = time.monotonic() - t0
    assert elapsed < 300  # exit criterion: a check run within 5 minutes

    writes = [(m, p, b) for m, p, b in github.requests if "access_tokens" not in p]
    (m1, p1, created), (m2, p2, done) = writes
    assert (m1, p1) == ("POST", "/repos/acme/shop/check-runs")
    assert created["head_sha"] == head and created["status"] == "in_progress"
    assert (m2, p2) == ("PATCH", "/repos/acme/shop/check-runs/99")
    assert done["status"] == "completed" and done["conclusion"] in ("success", "neutral")
    out = done["output"]
    assert "affected" in out["title"] and "risk" in out["title"]
    assert "src/shop/services/billing.py" in out["summary"]  # a top finding
    assert "pytest tests/test_billing.py" in out["summary"]
    assert f"https://aftermath.example/changes/{r.json()['analysis_id']}" == done["details_url"]
    assert "| Reach |" in out["text"]
    with session_scope() as s:
        check = s.scalar(select(GitHubCheck))
        assert (check.status, check.check_run_id) == ("completed", 99)
    actions = {e["action"] for e in client.get("/api/audit").json()}
    assert {
        "github.webhook.received",
        "github.check_run.created",
        "github.check_run.completed",
        "github.policy.changed",
    } <= actions


def test_github_failure_does_not_fail_the_analysis(client, pr_repo, github):
    rid, _, head = pr_repo
    github.fail_checks = True
    client.patch(f"/api/repos/{rid}/github", json={"github_checks": True})
    r = send(client, "pull_request", pr_event(head))
    wait_for_inline_jobs()
    assert client.get(f"/api/analyses/{r.json()['analysis_id']}").json()["status"] == "done"
    with session_scope() as s:
        check = s.scalar(select(GitHubCheck))
        assert check.status == "failed" and "GitHub is down" in check.error
    assert "github.check_run.created.failed" in {
        e["action"] for e in client.get("/api/audit").json()
    }


def test_unconnected_and_other_events(client, pr_repo, github):
    rid, _, head = pr_repo
    other = {**pr_event(head), "repository": {"full_name": "someone/else"}}
    assert (
        send(client, "pull_request", other).json()["reason"]
        == "repository not connected to Aftermath"
    )
    assert (
        send(client, "pull_request", {**pr_event(head), "action": "closed"}).json()["reason"]
        == "event not used"
    )
    pushed = send(
        client, "push", {"ref": "refs/heads/feature", "repository": {"full_name": "acme/shop"}}
    ).json()
    assert pushed["reason"] == "not the default branch"
    main = send(
        client, "push", {"ref": "refs/heads/main", "repository": {"full_name": "acme/shop"}}
    ).json()
    assert main["handled"] and main["run_id"]
    wait_for_inline_jobs()
    removed = send(
        client,
        "installation",
        {
            "action": "deleted",
            "installation": {"id": INSTALLATION},
            "repositories": [{"full_name": "acme/shop"}],
        },
    )
    assert removed.json()["handled"]
    assert client.get(f"/api/repos/{rid}/github").json()["installation_id"] is None
    added = send(
        client,
        "installation_repositories",
        {
            "action": "added",
            "installation": {"id": 5},
            "repositories_added": [{"full_name": "ACME/shop"}],
        },
    )
    assert added.json()["linked"] == ["acme/shop"]
    assert github.writes() == []


# ── review comments ─────────────────────────────────────────────────────────────────────────


def test_review_comments_need_policy_and_approval(client, pr_repo, github, monkeypatch):
    rid, _, head = pr_repo
    backend = Scripted()
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
    monkeypatch.setattr(pipeline, "make_backend", lambda provider, settings: backend)
    r = send(client, "pull_request", pr_event(head))
    wait_for_inline_jobs()
    aid = r.json()["analysis_id"]
    inv = client.post(f"/api/analyses/{aid}/investigations").json()
    wait_for_inline_jobs()
    assert client.get(f"/api/investigations/{inv['id']}").json()["status"] == "done"

    drafts = client.post(f"/api/investigations/{inv['id']}/review-drafts").json()
    # The finding shows up in billing.py, outside the diff, so it is anchored
    # on the changed line its evidence cites.
    assert [(d["path"], d["line"], d["status"]) for d in drafts] == [(MONEY, 2, "draft")]
    assert (
        GOOD["title"] in drafts[0]["body"]
        and "Shows up in `src/shop/services/billing.py:8`" in drafts[0]["body"]
    )
    assert github.writes() == []  # drafting writes nothing

    did = drafts[0]["id"]
    refused = client.post(f"/api/review-drafts/{did}/post")
    assert refused.status_code == 409 and "off for this repository" in refused.json()["detail"]
    edited = client.patch(f"/api/review-drafts/{did}", json={"body": "Edited by a person."}).json()
    assert edited["body"] == "Edited by a person."

    client.patch(f"/api/repos/{rid}/github", json={"review_comments": "approval"})
    posted = client.post(f"/api/review-drafts/{did}/post").json()
    assert posted["status"] == "posted" and posted["url"].endswith("discussion_r555")
    method, path, body = [x for x in github.requests if x[1].endswith("/comments")][0]
    assert (method, path) == ("POST", "/repos/acme/shop/pulls/7/comments")
    assert body == {
        "body": "Edited by a person.",
        "commit_id": head,
        "path": MONEY,
        "line": 2,
        "side": "RIGHT",
    }
    assert client.post(f"/api/review-drafts/{did}/post").status_code == 409  # once only
    assert client.patch(f"/api/review-drafts/{did}", json={"body": "x"}).status_code == 409
    actions = [e["action"] for e in client.get("/api/audit").json()]
    assert "github.review_comment.approved" in actions and "github.review_comment.posted" in actions

    # Regenerating keeps what was posted; rejected findings are never drafted.
    fid = client.get(f"/api/investigations/{inv['id']}").json()["findings"][0]["id"]
    client.post(f"/api/investigation-findings/{fid}/verdict", json={"verdict": "rejected"})
    again = client.post(f"/api/investigations/{inv['id']}/review-drafts").json()
    assert [d["status"] for d in again] == ["posted"]


def test_drafts_only_for_pull_requests(client, shop, monkeypatch):  # noqa: F811
    from tests.test_agents import _fmt_analysis, _investigate

    backend = Scripted()
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
    monkeypatch.setattr(pipeline, "make_backend", lambda provider, settings: backend)
    _, a = _fmt_analysis(client, shop)
    inv = _investigate(client, a["id"])
    r = client.post(f"/api/investigations/{inv['id']}/review-drafts")
    assert r.status_code == 409 and "pull request" in r.json()["detail"]
