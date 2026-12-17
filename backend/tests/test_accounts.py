"""Public accounts: sign-up, isolation between people, the owner's secrets, limits.

The owner's repository is connected while the server is still open (like local development),
then sign-in and public accounts are switched on and a second person signs up.
"""

from __future__ import annotations

from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from aftermath import access, auth
from aftermath.agents import pipeline
from aftermath.config import get_settings
from aftermath.db.models import AuditEvent, Investigation, Repository, User
from aftermath.db.session import session_scope
from aftermath.jobs.queue import wait_for_inline_jobs
from tests.test_agents import MONEY, Scripted
from tests.test_impact import _apply, _working_diff, shop  # noqa: F401 (fixture)

OWNER_PASSWORD = "owner-password-123"
ALICE = {"email": "Alice@Example.com", "password": "alice-password-1"}


@pytest.fixture()
def public(client, shop, monkeypatch):  # noqa: F811
    """The owner's repository exists; now the server takes public accounts."""
    s = get_settings()
    monkeypatch.setattr(s, "auth_password", OWNER_PASSWORD)
    monkeypatch.setattr(s, "secret_key", "test-secret")
    monkeypatch.setattr(s, "allow_signup", True)
    auth.limiter.hits.clear()
    access.forget()
    client.cookies.clear()
    assert client.post("/api/auth/login", json={"password": OWNER_PASSWORD}).status_code == 200
    return shop


@pytest.fixture()
def alice(client):
    from aftermath.api.main import app

    with TestClient(app) as c:
        r = c.post("/api/auth/signup", json=ALICE)
        assert r.status_code == 201, r.text
        yield c


def _diff_analysis(c, rid: int, repo) -> dict[str, Any]:
    _apply(repo, [{"path": MONEY, "find": ".2f", "replace": ".3f"}])
    r = c.post(f"/api/repos/{rid}/analyses", json={"kind": "diff", "diff": _working_diff(repo)})
    assert r.status_code == 202, r.text
    wait_for_inline_jobs()
    return r.json()


def _give_to(rid: int, email: str) -> None:
    with session_scope() as s:
        user = s.scalar(select(User).where(User.email == email))
        s.get(Repository, rid).owner_id = user.id


# ── sign-up and sign-in ───────────────────────────────────────────────────────────────────


def test_signup_and_sign_in(public, client):
    from aftermath.api.main import app

    with TestClient(app) as c:
        assert c.get("/api/auth/me").json()["methods"]["signup"] is True
        bad = [
            ({"email": "not-an-email", "password": "long-enough-1"}, 422),
            ({"email": "bob@example.com", "password": "short"}, 422),
        ]
        for body, code in bad:
            assert c.post("/api/auth/signup", json=body).status_code == code
        r = c.post(
            "/api/auth/signup", json={"email": "bob@example.com", "password": "bob-pass-123"}
        )
        assert r.status_code == 201
        me = c.get("/api/auth/me").json()
        assert me["user"] == "bob@example.com"
        assert me["account"]["is_admin"] is False and me["account"]["ai_key"]["configured"] is False
        again = {"email": "BOB@example.com", "password": "another-pass-1"}
        assert c.post("/api/auth/signup", json=again).status_code == 409

        c.post("/api/auth/logout")
        c.cookies.clear()
        assert c.get("/api/repos").status_code == 401
        wrong = {"email": "bob@example.com", "password": "wrong-pass-12"}
        assert c.post("/api/auth/login", json=wrong).status_code == 401
        nobody = {"email": "nobody@example.com", "password": "bob-pass-123"}
        assert c.post("/api/auth/login", json=nobody).status_code == 401
        right = {"email": "Bob@Example.com", "password": "bob-pass-123"}
        assert c.post("/api/auth/login", json=right).status_code == 200
        assert c.get("/api/repos").json() == []

    with session_scope() as s:
        user = s.scalar(select(User).where(User.email == "bob@example.com"))
        assert user.password_hash.startswith("scrypt$") and "bob-pass" not in user.password_hash


def test_signup_needs_the_switch_and_is_rate_limited(public, client, monkeypatch):
    from aftermath.api.main import app

    s = get_settings()
    with TestClient(app) as c:
        monkeypatch.setattr(s, "allow_signup", False)
        body = {"email": "carol@example.com", "password": "carol-pass-12"}
        assert c.post("/api/auth/signup", json=body).status_code == 404
        monkeypatch.setattr(s, "allow_signup", True)
        monkeypatch.setattr(s, "signup_per_hour", 2)
        auth.limiter.hits.clear()
        codes = [
            c.post(
                "/api/auth/signup", json={"email": f"p{i}@example.com", "password": "pass-word-12"}
            ).status_code
            for i in range(3)
        ]
        assert codes == [201, 201, 429]


# ── each person sees only their own things ────────────────────────────────────────────────


def test_another_persons_things_are_not_found(public, client, alice):
    rid, repo = public
    analysis = _diff_analysis(client, rid, repo)
    run_id = client.get(f"/api/repos/{rid}/runs").json()[0]["id"]
    assert [r["id"] for r in client.get("/api/repos").json()] == [rid]

    assert alice.get("/api/repos").json() == []
    for path in (
        f"/api/repos/{rid}",
        f"/api/repos/{rid}/tree",
        f"/api/repos/{rid}/runs",
        f"/api/repos/{rid}/graph",
        f"/api/repos/{rid}/analyses",
        f"/api/repos/{rid}/github",
        f"/api/analyses/{analysis['id']}",
        f"/api/runs/{run_id}",
        f"/api/runs/{run_id}/events",
    ):
        assert alice.get(path).status_code == 404, path
    assert alice.delete(f"/api/repos/{rid}").status_code == 404
    assert alice.post(f"/api/repos/{rid}/scan").status_code == 404
    assert alice.post(f"/api/analyses/{analysis['id']}/investigations").status_code == 404
    assert alice.get("/api/analyses").json() == []
    overview = alice.get("/api/overview").json()
    assert overview["repositories"] == 0 and overview["recent_runs"] == []
    assert alice.get("/api/metrics").json()["scans"]["total"] == 0
    actors = {e["actor"] for e in alice.get("/api/audit").json()}
    assert actors <= {"alice@example.com"}, actors

    # The owner still sees everything.
    assert client.get(f"/api/analyses/{analysis['id']}").status_code == 200
    assert client.get("/api/metrics").json()["scans"]["total"] >= 1


def test_local_paths_and_server_settings_are_the_owners(public, client, alice):
    rid, repo = public
    r = alice.post("/api/repos", json={"url": f"file://{repo}"})
    assert r.status_code == 422
    for method, path in (
        ("GET", "/api/github/manifest"),
        ("DELETE", "/api/github/app"),
    ):
        assert alice.request(method, path).status_code == 403, path
    assert alice.get("/api/github/repos").json() == {"configured": False, "repositories": []}
    assert alice.get("/api/request").status_code == 403
    assert client.get("/api/request").json()["trusted_proxy_hops"] == 0
    status = alice.get("/api/github/status").json()
    assert status["admin"] is False and status["allowed_github_users"] == []
    settings = alice.get("/api/settings").json()
    assert settings["admin"] is False and settings["limits"]["repositories"] == 3

    _give_to(rid, "alice@example.com")
    patch = alice.patch(f"/api/repos/{rid}/github", json={"github_checks": True})
    assert patch.status_code == 403  # GitHub writes go through the owner's App


def test_jobs_for_other_people_never_get_the_owners_github_credentials(public, client, alice):
    from aftermath.db.models import AnalysisRun
    from aftermath.ingest.scanner import clone_token
    from aftermath.jobs.owner import job_settings

    rid, _ = public
    s = get_settings()
    with session_scope() as db:
        run_id = db.scalar(select(AnalysisRun.id).where(AnalysisRun.repository_id == rid))
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(s, "github_token", "ghp_owner_token")
        owner_settings, _ = job_settings("scan", run_id)
        assert clone_token(None, owner_settings) == "ghp_owner_token"
        _give_to(rid, "alice@example.com")
        public_settings, owner_id = job_settings("scan", run_id)
        assert public_settings.github_token is None and public_settings.owner_credentials is False
        assert clone_token(12345, public_settings) is None
        assert public_settings.max_files == s.public_max_files
        assert public_settings.max_repo_mb == s.public_max_repo_mb
        with session_scope() as db:
            assert owner_id == db.scalar(select(User.id).where(User.email == "alice@example.com"))


# ── the owner's AI keys are the owner's ───────────────────────────────────────────────────


@pytest.fixture()
def capture(monkeypatch):
    seen: list[Any] = []
    backend = Scripted()

    def make(provider, settings):
        seen.append((provider.id, settings))
        return backend

    monkeypatch.setattr(pipeline, "make_backend", make)
    return seen


def test_public_accounts_bring_their_own_key(public, client, alice, capture, monkeypatch):
    rid, repo = public
    s = get_settings()
    monkeypatch.setattr(s, "anthropic_api_key", "sk-ant-OWNER-secret-0000")
    monkeypatch.setenv("OPENAI_API_KEY", "sk-OWNER-env-secret")
    _give_to(rid, "alice@example.com")
    analysis = _diff_analysis(alice, rid, repo)

    r = alice.post(f"/api/analyses/{analysis['id']}/investigations")
    assert r.status_code == 403 and "Your AI key" in r.json()["detail"]
    status = alice.get("/api/ai/status").json()
    assert status["configured"] is False
    assert all(p["id"] != "ollama" for p in alice.get("/api/ai/providers").json()["providers"])

    bad = alice.put("/api/me/ai-key", json={"provider": "ollama", "key": "whatever-123"})
    assert bad.status_code == 422
    put = alice.put(
        "/api/me/ai-key",
        json={"provider": "anthropic", "model": "claude-opus-5-5", "key": "sk-ant-ALICE-key-9876"},
    )
    assert put.status_code == 200, put.text
    assert put.json() == {
        "configured": True,
        "provider": "anthropic",
        "model": "claude-opus-5-5",
        "hint": "…9876",
    }
    assert "ALICE" not in alice.get("/api/me/ai-key").text
    assert "ALICE" not in alice.get("/api/auth/me").text
    with session_scope() as db:
        stored = db.scalar(select(User.ai_key).where(User.email == "alice@example.com"))
        assert stored and "ALICE" not in stored  # encrypted at rest

    r = alice.post(f"/api/analyses/{analysis['id']}/investigations")
    assert r.status_code == 202, r.text
    wait_for_inline_jobs()
    provider, used = capture[-1]
    assert provider == "anthropic" and used.anthropic_api_key == "sk-ant-ALICE-key-9876"
    assert used.openai_api_key is None and used.ai_env_fallback is False
    from aftermath.agents.providers import BY_ID, provider_key

    assert provider_key(BY_ID["openai"], used) is None  # the owner's env key is out of reach
    with session_scope() as db:
        inv = db.get(Investigation, r.json()["id"])
        assert inv.key_source == "user"

    # The owner's own investigations still use the server's key.
    with session_scope() as db:
        db.get(Repository, rid).owner_id = access.owner_user(db).id
    capture.clear()
    _apply(repo, [{"path": MONEY, "find": ".3f", "replace": ".4f"}])
    r = client.post(
        f"/api/repos/{rid}/analyses", json={"kind": "diff", "diff": _working_diff(repo)}
    )
    wait_for_inline_jobs()
    r = client.post(f"/api/analyses/{r.json()['id']}/investigations")
    assert r.status_code == 202, r.text
    wait_for_inline_jobs()
    assert capture[-1][1].anthropic_api_key == "sk-ant-OWNER-secret-0000"

    assert alice.delete("/api/me/ai-key").json()["configured"] is False


def test_shared_ai_quota_for_public_accounts(public, client, alice, capture, monkeypatch):
    rid, repo = public
    s = get_settings()
    monkeypatch.setattr(s, "anthropic_api_key", "sk-ant-OWNER-secret-0000")
    monkeypatch.setattr(s, "public_ai_daily_limit", 1)
    _give_to(rid, "alice@example.com")
    analysis = _diff_analysis(alice, rid, repo)
    r = alice.post(f"/api/analyses/{analysis['id']}/investigations")
    assert r.status_code == 202, r.text
    wait_for_inline_jobs()
    with session_scope() as db:
        assert db.get(Investigation, r.json()["id"]).key_source == "server"
    r = alice.post(f"/api/analyses/{analysis['id']}/investigations")
    assert r.status_code == 403


# ── limits ────────────────────────────────────────────────────────────────────────────────


def test_public_limits(public, client, alice, monkeypatch):
    rid, repo = public
    s = get_settings()
    from aftermath.api.routers import repos as repos_router

    monkeypatch.setattr(repos_router, "public_github_size_kb", lambda o, n: 10)
    monkeypatch.setattr(s, "public_max_repos", 0)
    r = alice.post("/api/repos", json={"url": "https://github.com/octocat/hello-world"})
    assert r.status_code == 403 and "Each account can connect 0" in r.json()["detail"]

    monkeypatch.setattr(s, "public_max_repos", 3)
    monkeypatch.setattr(repos_router, "public_github_size_kb", lambda o, n: 900 * 1024)
    r = alice.post("/api/repos", json={"url": "https://github.com/octocat/hello-world"})
    assert r.status_code == 413
    monkeypatch.setattr(repos_router, "public_github_size_kb", lambda o, n: -1)
    r = alice.post("/api/repos", json={"url": "https://github.com/octocat/private-thing"})
    assert r.status_code == 422 and "public" in r.json()["detail"]

    _give_to(rid, "alice@example.com")
    monkeypatch.setattr(s, "public_analyses_per_day", 1)
    _diff_analysis(alice, rid, repo)
    r = alice.post(f"/api/repos/{rid}/analyses", json={"kind": "diff", "diff": _working_diff(repo)})
    assert r.status_code == 429

    monkeypatch.setattr(s, "public_investigations_per_day", 0)
    analysis_id = alice.get("/api/analyses").json()[0]["id"]
    r = alice.post(f"/api/analyses/{analysis_id}/investigations")
    assert r.status_code == 429


def test_audit_events_belong_to_their_account(public, client, alice):
    with session_scope() as db:
        alice_id = db.scalar(select(User.id).where(User.email == "alice@example.com"))
        mine = db.scalars(select(AuditEvent).where(AuditEvent.owner_id == alice_id)).all()
        assert {e.action for e in mine} >= {"auth.signed_up", "auth.signed_in"}


def test_delete_account(public, client, alice):
    rid, _ = public
    _give_to(rid, "alice@example.com")
    assert client.delete("/api/me").status_code == 403  # not the owner's account
    assert alice.delete("/api/me").json() == {"deleted": True}
    alice.cookies.clear()
    with session_scope() as db:
        assert db.scalar(select(User).where(User.email == "alice@example.com")) is None
        assert db.get(Repository, rid) is None


# ── the caller's address behind Render's proxies (chains as measured on Render) ───────────

DIRECT = "160.79.106.106, 172.71.150.21, 10.26.144.30"
DIRECT_FORGED = "9.9.9.9, 160.79.106.70, 104.22.100.14, 10.26.144.30"
VIA_WEB = "160.79.106.83, 104.22.93.119, 10.28.35.208, 74.220.48.143, 172.71.150.35, 10.26.144.30"
VIA_WEB_FORGED = "9.9.9.9, 160.79.106.84, 104.23.109.87, 10.26.144.30, " + (
    "74.220.48.143, 172.71.151.180, 10.30.71.126"
)


@pytest.mark.parametrize(
    ("xff", "proxy", "expected"),
    [
        (DIRECT, None, "160.79.106.106"),
        (DIRECT_FORGED, None, "160.79.106.70"),
        (VIA_WEB, "web-secret", "160.79.106.83"),
        (VIA_WEB_FORGED, "web-secret", "160.79.106.84"),
        # A forged marker is ignored: the address is the one that reached the API's proxies.
        (DIRECT_FORGED, "guessed", "160.79.106.70"),
        (VIA_WEB, None, "74.220.48.143"),
    ],
)
def test_client_address_behind_render(monkeypatch, xff, proxy, expected):
    s = get_settings()
    monkeypatch.setattr(s, "trusted_proxy_hops", 3)
    monkeypatch.setattr(s, "web_proxy_hops", 6)
    monkeypatch.setattr(s, "proxy_secret", "web-secret")
    headers = [(b"x-forwarded-for", xff.encode())]
    if proxy:
        headers.append((b"x-aftermath-proxy", proxy.encode()))
    assert auth._client({"headers": headers, "client": ("10.26.144.30", 1)}) == expected
