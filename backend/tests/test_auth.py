"""Phase 5: sign-in, sessions, protected routes and rate limits."""

from __future__ import annotations

import time

import httpx
import pytest

from aftermath import auth
from aftermath.api.routers import auth as auth_router
from aftermath.config import get_settings
from tests.test_impact import shop  # noqa: F401 (fixture)


@pytest.fixture()
def password(monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "auth_password", "correct horse")
    monkeypatch.setattr(s, "secret_key", "test-secret")
    return s


def test_open_without_sign_in_configured(client):
    assert client.get("/api/repos").status_code == 200
    me = client.get("/api/auth/me").json()
    assert me["enabled"] is False
    assert me["user"] == "owner" and me["account"]["is_admin"] is True
    assert me["methods"] == {"password": False, "github": False, "signup": False}


def test_password_sign_in_protects_the_api(client, password):
    assert client.get("/api/repos").status_code == 401
    assert client.get("/api/health").status_code == 200  # stays open for load balancers
    assert client.post("/api/github/webhook", content=b"{}").status_code in (
        401,
        503,
    )  # own signature
    assert client.post("/api/auth/login", json={"password": "wrong"}).status_code == 401
    ok = client.post("/api/auth/login", json={"password": "correct horse"})
    assert ok.status_code == 200 and auth.COOKIE in ok.cookies
    assert client.get("/api/repos").status_code == 200
    assert client.get("/api/auth/me").json()["user"] == "owner"
    actions = [(e["action"], e["actor"]) for e in client.get("/api/audit").json()]
    assert ("auth.signed_in", "owner") in actions and ("auth.failed", "anonymous") in actions
    client.post("/api/auth/logout")
    client.cookies.clear()
    assert client.get("/api/repos").status_code == 401


def test_sessions_cannot_be_forged_or_reused_after_expiry(client, password):
    good = auth.session_token("admin")
    body, _, mac = good.rpartition(".")
    forged = auth.sign(
        {"sub": "admin", "exp": int(time.time()) + 100},
        get_settings().model_copy(update={"secret_key": "other"}),
    )
    expired = auth.sign({"sub": "admin", "exp": int(time.time()) - 1})
    for token in (forged, expired, body + ".deadbeef", "garbage", ""):
        client.cookies.set(auth.COOKIE, token)
        assert client.get("/api/repos").status_code == 401, token
    client.cookies.set(auth.COOKIE, good)
    assert client.get("/api/repos").status_code == 200


def test_signed_in_user_is_the_audit_actor(client, password, sample_repo):
    client.post("/api/auth/login", json={"password": "correct horse"})
    client.post("/api/repos", json={"url": f"file://{sample_repo}"})
    from aftermath.jobs.queue import wait_for_inline_jobs

    wait_for_inline_jobs()
    events = client.get("/api/audit").json()
    assert any(e["action"] == "repo.connected" and e["actor"] == "owner" for e in events), events[
        :5
    ]


def test_github_oauth(client, monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "github_oauth_client_id", "cid")
    monkeypatch.setattr(s, "github_oauth_client_secret", "csecret")
    monkeypatch.setattr(s, "allowed_github_users", "Octo-Cat, other")
    monkeypatch.setattr(s, "public_url", "https://aftermath.example")
    login = {"name": "octo-cat"}

    def github(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/login/oauth/access_token":
            assert (
                b"code=the-code" in request.content and b"client_secret=csecret" in request.content
            )
            return httpx.Response(200, json={"access_token": "gho_x"})
        assert request.headers["Authorization"] == "Bearer gho_x"
        return httpx.Response(200, json={"login": login["name"]})

    monkeypatch.setattr(auth_router, "TRANSPORT", httpx.MockTransport(github))
    start = client.get("/api/auth/github/start?next=/changes", follow_redirects=False)
    assert start.status_code == 302 and start.headers["location"].startswith(
        "https://github.com/login/oauth/authorize?"
    )
    assert (
        "redirect_uri=https%3A%2F%2Faftermath.example%2Fapi%2Fauth%2Fgithub%2Fcallback"
        in start.headers["location"]
    )
    state = httpx.URL(start.headers["location"]).params["state"]

    assert client.get("/api/auth/github/callback?code=the-code&state=forged.123").status_code == 400
    done = client.get(
        f"/api/auth/github/callback?code=the-code&state={state}", follow_redirects=False
    )
    assert done.status_code == 302 and done.headers["location"] == "/changes"
    cookie = done.headers["set-cookie"]
    assert "Secure" in cookie and "HttpOnly" in cookie  # https public URL: browsers only
    token = cookie.split(f"{auth.COOKIE}=", 1)[1].split(";", 1)[0]
    assert auth.verify(token)["sub"] == "github:octo-cat"

    client.cookies.clear()
    login["name"] = "stranger"
    refused = client.get(
        f"/api/auth/github/callback?code=the-code&state={state}", follow_redirects=False
    )
    assert refused.status_code == 403 and "stranger" in refused.json()["detail"]
    evil = client.get("/api/auth/github/start?next=//evil.example", follow_redirects=False)
    assert "%2F%2Fevil" not in evil.headers["location"]  # open redirects are dropped


def test_rate_limits(client, password, monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "login_rate_limit", 3)
    monkeypatch.setattr(auth, "limiter", auth.RateLimiter())
    codes = [client.post("/api/auth/login", json={"password": "x"}).status_code for _ in range(5)]
    assert codes == [401, 401, 401, 429, 429]

    monkeypatch.setattr(s, "rate_limit_per_minute", 2)
    monkeypatch.setattr(auth, "limiter", auth.RateLimiter())
    client.cookies.set(auth.COOKIE, auth.session_token("admin"))
    codes = [client.post("/api/repos", json={"url": "nope"}).status_code for _ in range(3)]
    assert codes[:2] != [429, 429] and codes[2] == 429
    assert client.get("/api/repos").status_code == 200  # reads are not limited


def test_forged_forwarded_for_does_not_dodge_the_login_limit(client, password, monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "login_rate_limit", 2)
    monkeypatch.setattr(auth, "limiter", auth.RateLimiter())

    def attempt(xff: str) -> int:
        return client.post(
            "/api/auth/login", json={"password": "x"}, headers={"X-Forwarded-For": xff}
        ).status_code

    # No trusted proxy: the header is ignored, so new fake addresses do not reset the limit.
    assert [attempt(f"10.0.0.{i}") for i in range(3)] == [401, 401, 429]

    # One trusted proxy: only the entry it appended counts, whatever the client put before it.
    monkeypatch.setattr(s, "trusted_proxy_hops", 1)
    monkeypatch.setattr(auth, "limiter", auth.RateLimiter())
    assert [attempt(f"10.0.0.{i}, 203.0.113.7") for i in range(3)] == [401, 401, 429]
    assert attempt("203.0.113.8") == 401  # a different real address has its own limit


def test_database_url_from_a_host_gets_the_driver():
    from aftermath.config import Settings

    for url in ("postgres://u:p@h:5432/d", "postgresql://u:p@h:5432/d"):
        assert Settings(database_url=url).database_url == "postgresql+psycopg://u:p@h:5432/d"
    sqlite = "sqlite:///x.db"
    assert Settings(database_url=sqlite).database_url == sqlite


def test_daily_investigation_cap(client, shop, monkeypatch):  # noqa: F811
    from aftermath.agents import pipeline
    from aftermath.jobs.queue import wait_for_inline_jobs
    from tests.test_agents import Scripted, _fmt_analysis

    monkeypatch.setattr(get_settings(), "max_investigations_per_day", 1)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "k")
    backend = Scripted()
    monkeypatch.setattr(pipeline, "make_backend", lambda provider, settings: backend)
    _, a = _fmt_analysis(client, shop)
    assert client.post(f"/api/analyses/{a['id']}/investigations").status_code == 202
    wait_for_inline_jobs()
    second = client.post(f"/api/analyses/{a['id']}/investigations")
    assert second.status_code == 429 and "daily limit of 1" in second.json()["detail"]
