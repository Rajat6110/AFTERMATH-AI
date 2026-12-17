"""Sign-in, sessions and rate limits (Phase 5).

Sign-in is on when the server has a password (``AFTERMATH_AUTH_PASSWORD``) or a GitHub OAuth
app (``AFTERMATH_GITHUB_OAUTH_CLIENT_ID`` / ``_SECRET``, limited to
``AFTERMATH_ALLOWED_GITHUB_USERS``). Without either, the API is open: that is for a server only
you can reach, such as local development.

Sessions are HMAC-signed cookies (``payload.signature``) that expire; nothing is stored server
side. Every ``/api`` route needs one except health, sign-in itself and the GitHub webhook (which
is verified by its own signature).
"""

from __future__ import annotations

import base64
import contextvars
import hashlib
import hmac
import json
import logging
import time
from collections import defaultdict, deque
from typing import Any

from aftermath.config import Settings, get_settings

log = logging.getLogger(__name__)

COOKIE = "aftermath_session"
OPEN_PATHS = ("/api/health", "/api/auth/", "/api/github/webhook")
WRITE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}

current_user: contextvars.ContextVar[str | None] = contextvars.ContextVar(
    "current_user", default=None
)


def password_enabled(s: Settings | None = None) -> bool:
    return bool((s or get_settings()).auth_password)


def github_enabled(s: Settings | None = None) -> bool:
    from aftermath.github import stored

    s = s or get_settings()
    stored.apply(s)
    return bool(s.github_oauth_client_id and s.github_oauth_client_secret)


def auth_enabled(s: Settings | None = None) -> bool:
    s = s or get_settings()
    return password_enabled(s) or github_enabled(s) or s.allow_signup


def _key(s: Settings) -> bytes:
    if s.secret_key:
        return s.secret_key.encode()
    # Without a configured key, derive one from the other secrets so sessions still verify;
    # changing the password then signs everyone out, which is what you want.
    material = f"{s.auth_password}|{s.github_oauth_client_secret}"
    return hashlib.sha256(b"aftermath-session|" + material.encode()).digest()


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode().rstrip("=")


def _unb64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def sign(payload: dict[str, Any], s: Settings | None = None) -> str:
    s = s or get_settings()
    body = _b64(json.dumps(payload, separators=(",", ":"), sort_keys=True).encode())
    mac = hmac.new(_key(s), body.encode(), hashlib.sha256).hexdigest()
    return f"{body}.{mac}"


def verify(token: str | None, s: Settings | None = None) -> dict[str, Any] | None:
    """The payload of a valid, unexpired token; None otherwise."""
    if not token or "." not in token:
        return None
    s = s or get_settings()
    body, _, mac = token.rpartition(".")
    expected = hmac.new(_key(s), body.encode(), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected, mac):
        return None
    try:
        payload = json.loads(_unb64(body))
    except (ValueError, json.JSONDecodeError):
        return None
    if not isinstance(payload, dict) or payload.get("exp", 0) < time.time():
        return None
    return payload


def session_token(user: str, s: Settings | None = None) -> str:
    s = s or get_settings()
    return sign({"sub": user, "exp": int(time.time()) + s.session_days * 86400}, s)


def check_password(given: str, s: Settings | None = None) -> bool:
    s = s or get_settings()
    return bool(s.auth_password) and hmac.compare_digest(given.encode(), s.auth_password.encode())


def cookie_kwargs(s: Settings | None = None) -> dict[str, Any]:
    s = s or get_settings()
    return {
        "key": COOKIE,
        "httponly": True,
        "samesite": "lax",
        "secure": s.public_url.startswith("https://"),
        "max_age": s.session_days * 86400,
        "path": "/",
    }


class RateLimiter:
    """A sliding window per key (user or client address), in memory per API process."""

    def __init__(self) -> None:
        self.hits: dict[str, deque[float]] = defaultdict(deque)

    def allow(self, key: str, limit: int, window: float = 60.0) -> bool:
        if limit <= 0:
            return True
        now = time.monotonic()
        q = self.hits[key]
        while q and q[0] <= now - window:
            q.popleft()
        if len(q) >= limit:
            return False
        q.append(now)
        return True


limiter = RateLimiter()


def from_web_app(scope: dict[str, Any]) -> bool:
    """True when the request carries the web app's marker (AFTERMATH_PROXY_SECRET)."""
    secret = get_settings().proxy_secret
    given = dict(scope.get("headers", [])).get(b"x-aftermath-proxy", b"")
    return bool(secret and given) and hmac.compare_digest(given, secret.encode())


def _client(scope: dict[str, Any]) -> str:
    """The caller's address, for rate limits.

    X-Forwarded-For is only read when AFTERMATH_TRUSTED_PROXY_HOPS says how many proxies of
    ours sit in front of the API; the entry they added is used, never the client's own entries,
    which anyone can forge to dodge the login limit.
    """
    s = get_settings()
    hops = s.trusted_proxy_hops
    headers = dict(scope.get("headers", []))
    if s.web_proxy_hops and from_web_app(scope):
        hops = s.web_proxy_hops  # forwarded by our web app: its proxies come first
    if hops > 0:
        value = headers.get(b"x-forwarded-for")
        if value:
            chain = [p.strip() for p in value.decode().split(",") if p.strip()]
            if chain:
                return chain[max(0, len(chain) - hops)]
    client = scope.get("client")
    return client[0] if client else "unknown"


def _cookie(scope: dict[str, Any]) -> str | None:
    for name, value in scope.get("headers", []):
        if name == b"cookie":
            for part in value.decode().split(";"):
                k, _, v = part.strip().partition("=")
                if k == COOKIE:
                    return v
    return None


class AuthMiddleware:
    """Requires a session on /api (when sign-in is on) and rate-limits writes."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or not scope["path"].startswith("/api"):
            return await self.app(scope, receive, send)
        from starlette.concurrency import run_in_threadpool

        from aftermath import access

        s = get_settings()
        path, method = scope["path"], scope["method"]
        user = None
        if auth_enabled(s):
            payload = verify(_cookie(scope), s)
            user = payload.get("sub") if payload else None
            principal = await run_in_threadpool(access.principal_for, user) if user else None
            if principal is access.ANONYMOUS:
                user, principal = None, None  # the account behind the cookie is gone
            if user is None and not path.startswith(OPEN_PATHS) and method != "OPTIONS":
                return await _json(send, 401, {"detail": "Sign in required"})
        else:
            principal = await run_in_threadpool(access.principal_for, "admin")
        who = user or _client(scope)
        if method in WRITE_METHODS and not path.startswith("/api/github/webhook"):
            if path == "/api/auth/login":
                key, limit, window = f"login:{_client(scope)}", s.login_rate_limit, 60.0
            elif path == "/api/auth/signup":
                key, limit, window = f"signup:{_client(scope)}", s.signup_per_hour, 3600.0
                if not limiter.allow("signup:all", s.signup_global_per_hour, 3600.0):
                    return await _json(
                        send, 429, {"detail": "Sign-ups are paused for a while; try again later."}
                    )
            else:
                key, limit, window = f"write:{who}", s.rate_limit_per_minute, 60.0
            if not limiter.allow(key, limit, window):
                return await _json(
                    send, 429, {"detail": "Too many requests; wait a minute and try again."}
                )
        scope.setdefault("state", {})["user"] = principal.name if principal else None
        token = current_user.set(user)
        ptoken = access.request_principal.set(principal)
        try:
            await self.app(scope, receive, send)
        finally:
            access.request_principal.reset(ptoken)
            current_user.reset(token)


async def _json(send, status: int, body: dict[str, Any]) -> None:
    data = json.dumps(body).encode()
    await send(
        {
            "type": "http.response.start",
            "status": status,
            "headers": [
                (b"content-type", b"application/json"),
                (b"content-length", str(len(data)).encode()),
            ],
        }
    )
    await send({"type": "http.response.body", "body": data})
