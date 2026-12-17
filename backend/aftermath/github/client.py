"""Talking to GitHub as the Aftermath GitHub App (or, without one, with a personal token).

Every write goes through ``GitHub.write``, which records it in the audit log.
"""

from __future__ import annotations

import hashlib
import hmac
import time
from typing import Any

import httpx

from aftermath.config import Settings, get_settings

# Tests replace this to serve GitHub's API locally.
TRANSPORT: httpx.BaseTransport | None = None
_tokens: dict[int, tuple[str, float]] = {}  # installation id -> (token, expires at)


class GitHubError(Exception):
    def __init__(self, message: str, status: int | None = None):
        super().__init__(message)
        self.status = status


def verify_signature(secret: str, body: bytes, header: str | None) -> bool:
    """GitHub's X-Hub-Signature-256: HMAC-SHA256 of the raw body, compared in constant time."""
    if not header or not header.startswith("sha256="):
        return False
    expected = hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, header.removeprefix("sha256="))


def app_configured(settings: Settings | None = None) -> bool:
    from aftermath.github import stored

    s = settings or get_settings()
    stored.apply(s)
    return bool(s.github_app_id and s.github_app_private_key)


def _http(settings: Settings) -> httpx.Client:
    return httpx.Client(base_url=settings.github_api_url, timeout=20, transport=TRANSPORT)


def app_jwt(settings: Settings) -> str:
    import jwt

    key = (settings.github_app_private_key or "").replace("\\n", "\n")
    now = int(time.time())
    return jwt.encode(
        {"iat": now - 60, "exp": now + 540, "iss": str(settings.github_app_id)},
        key,
        algorithm="RS256",
    )


def installation_token(installation_id: int, settings: Settings | None = None) -> str:
    s = settings or get_settings()
    cached = _tokens.get(installation_id)
    if cached and cached[1] > time.time() + 60:
        return cached[0]
    with _http(s) as http:
        r = http.post(
            f"/app/installations/{installation_id}/access_tokens",
            headers={
                "Authorization": f"Bearer {app_jwt(s)}",
                "Accept": "application/vnd.github+json",
            },
        )
    if r.status_code != 201:
        raise GitHubError(f"GitHub refused an installation token: {_message(r)}", r.status_code)
    data = r.json()
    # A token lives for an hour; keep it for 50 minutes.
    _tokens[installation_id] = (data["token"], time.time() + 50 * 60)
    return data["token"]


def find_installation(owner: str, name: str, settings: Settings | None = None) -> int | None:
    """The App's installation id on a repository, or None if the App is not installed there."""
    s = settings or get_settings()
    if not app_configured(s):
        return None
    with _http(s) as http:
        try:
            r = http.get(
                f"/repos/{owner}/{name}/installation",
                headers={
                    "Authorization": f"Bearer {app_jwt(s)}",
                    "Accept": "application/vnd.github+json",
                },
            )
        except httpx.HTTPError:
            return None
    return r.json().get("id") if r.status_code == 200 else None


def token_for(installation_id: int | None, settings: Settings | None = None) -> str | None:
    """The App's installation token for a repository, else the server's personal token."""
    s = settings or get_settings()
    if not s.owner_credentials:
        return None
    if installation_id and app_configured(s):
        return installation_token(installation_id, s)
    return s.github_token


class GitHub:
    """Requests on behalf of one repository."""

    def __init__(self, owner: str, name: str, token: str | None, settings: Settings | None = None):
        if not token:
            raise GitHubError(
                "No GitHub credentials: install the Aftermath GitHub App on this repository or "
                "set AFTERMATH_GITHUB_TOKEN."
            )
        self.owner, self.name, self.token = owner, name, token
        self.settings = settings or get_settings()

    def _request(self, method: str, path: str, json: Any = None) -> Any:
        headers = {
            "Authorization": f"Bearer {self.token}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "aftermath",
        }
        with _http(self.settings) as http:
            try:
                r = http.request(method, path, json=json, headers=headers)
            except httpx.HTTPError as exc:
                raise GitHubError(f"GitHub is unreachable: {exc}") from exc
        if r.status_code >= 400:
            raise GitHubError(_message(r), r.status_code)
        return r.json() if r.content else None

    def read(self, path: str) -> Any:
        return self._request("GET", f"/repos/{self.owner}/{self.name}{path}")

    def write(
        self, method: str, path: str, payload: dict[str, Any], action: str, **audit: Any
    ) -> Any:
        """A write to GitHub. Recorded in the audit log whether it succeeds or not."""
        from aftermath.db import audit as audit_log
        from aftermath.db.session import session_scope

        target = f"{self.owner}/{self.name}"
        try:
            out = self._request(method, f"/repos/{target}{path}", payload)
        except GitHubError as exc:
            with session_scope() as s:
                audit_log.record(
                    s, f"{action}.failed", target, actor="aftermath", error=str(exc)[:300], **audit
                )
            raise
        with session_scope() as s:
            audit_log.record(s, action, target, actor="aftermath", **audit)
        return out


def _message(r: httpx.Response) -> str:
    try:
        data = r.json()
        msg = data.get("message") if isinstance(data, dict) else str(data)
    except ValueError:
        msg = r.text[:200]
    return f"HTTP {r.status_code}: {msg}"
