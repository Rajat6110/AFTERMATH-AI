"""Creating the GitHub App from the UI with GitHub's manifest flow."""

from __future__ import annotations

import hashlib
import hmac
import json

import httpx
import pytest
from sqlalchemy import select

from aftermath import auth
from aftermath.config import get_settings
from aftermath.db.models import AppConfig
from aftermath.db.session import session_scope
from aftermath.github import client as gh_client
from aftermath.github import stored
from tests.test_github import app_key  # noqa: F401 (fixture)


@pytest.fixture()
def fake_github(monkeypatch, app_key):  # noqa: F811
    pem, _public = app_key
    calls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(f"{request.method} {request.url.path}")
        if (
            request.method == "POST"
            and request.url.path == "/app-manifests/one-time-code/conversions"
        ):
            return httpx.Response(
                201,
                json={
                    "id": 4242,
                    "slug": "aftermath-demo",
                    "pem": pem,
                    "webhook_secret": "whsec-from-github",
                    "client_id": "Iv1.client",
                    "client_secret": "client-secret",
                    "owner": {"login": "amitesh", "type": "User"},
                },
            )
        return httpx.Response(404, json={"message": "Not Found"})

    monkeypatch.setattr(gh_client, "TRANSPORT", httpx.MockTransport(handler))
    yield calls
    stored.clear(get_settings())


def test_manifest_flow_creates_and_forgets_the_app(client, fake_github):
    s = get_settings()
    assert client.get("/api/github/status").json()["app_configured"] is False

    form = client.get("/api/github/manifest").json()
    manifest = json.loads(form["manifest"])
    assert form["action"].startswith("https://github.com/settings/apps/new?state=")
    assert manifest["hook_attributes"]["url"] == f"{s.public_url}/api/github/webhook"
    assert manifest["redirect_url"] == f"{s.public_url}/api/github/manifest/callback"
    assert manifest["default_permissions"]["checks"] == "write"
    assert manifest["public"] is False and len(manifest["name"]) <= 34
    state = form["action"].split("state=")[1]

    # A callback with someone else's state is refused.
    bad = client.get(
        "/api/github/manifest/callback?code=one-time-code&state=forged", follow_redirects=False
    )
    assert bad.status_code == 400

    done = client.get(
        f"/api/github/manifest/callback?code=one-time-code&state={state}", follow_redirects=False
    )
    assert done.status_code == 303 and done.headers["location"].endswith(
        "/settings?github=created#github"
    )
    # Creating the App turns on GitHub sign-in, so from here on requests need a session.
    assert client.get("/api/github/status").status_code == 401
    client.cookies.set(auth.COOKIE, auth.session_token("admin"))
    status = client.get("/api/github/status").json()
    assert status["app_configured"] and status["app_source"] == "saved"
    assert status["install_url"] == "https://github.com/apps/aftermath-demo/installations/new"
    assert status["oauth_configured"] and status["allowed_github_users"] == ["amitesh"]

    # Secrets are stored encrypted.
    with session_scope() as db:
        rows = {r.key: r.value for r in db.scalars(select(AppConfig))}
    assert "BEGIN" not in rows["github_app_private_key"]
    assert rows["github_webhook_secret"] != "whsec-from-github"
    assert rows["github_app_id"] == "4242"

    # Webhooks verify with the saved secret.
    body = json.dumps({"zen": "Keep it logically awesome."}).encode()
    sig = "sha256=" + hmac.new(b"whsec-from-github", body, hashlib.sha256).hexdigest()
    hook = client.post(
        "/api/github/webhook",
        content=body,
        headers={
            "X-GitHub-Event": "ping",
            "X-Hub-Signature-256": sig,
            "Content-Type": "application/json",
        },
    )
    assert hook.status_code == 200 and hook.json()["handled"]

    # One App at a time; then it can be forgotten.
    assert client.get("/api/github/manifest").status_code == 409
    after = client.delete("/api/github/app").json()
    assert after["app_configured"] is False and after["oauth_configured"] is False
    assert s.github_webhook_secret is None and s.allowed_github_users == ""
    audit = [e["action"] for e in client.get("/api/audit").json()]
    assert "github.app.created" in audit and "github.app.forgotten" in audit


def test_environment_app_wins_and_cannot_be_forgotten(client, monkeypatch, fake_github):
    s = get_settings()
    monkeypatch.setattr(s, "github_app_id", "999")
    monkeypatch.setattr(s, "github_app_private_key", "pem-from-env")
    status = client.get("/api/github/status").json()
    assert status["app_source"] == "environment"
    assert client.delete("/api/github/app").status_code == 409
    assert client.get("/api/github/manifest").status_code == 409


def test_organisation_apps_post_to_the_organisation(client, fake_github):
    form = client.get("/api/github/manifest?org=acme-corp").json()
    assert form["action"].startswith(
        "https://github.com/organizations/acme-corp/settings/apps/new?state="
    )
    assert client.get("/api/github/manifest?org=bad/org").status_code == 422
