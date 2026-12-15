"""Sign-in endpoints: password, GitHub OAuth, the current user and sign-out."""

from __future__ import annotations

import secrets
import time
from typing import Any
from urllib.parse import urlencode

import httpx
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse, RedirectResponse
from pydantic import BaseModel, Field

from aftermath import auth
from aftermath.config import get_settings
from aftermath.db import audit
from aftermath.db.session import session_scope

router = APIRouter(prefix="/api/auth", tags=["auth"])

# Tests replace this to serve GitHub's OAuth endpoints locally.
TRANSPORT: httpx.BaseTransport | None = None


class LoginIn(BaseModel):
    password: str = Field(..., min_length=1, max_length=500)


def _signed_in(user: str, response: JSONResponse | RedirectResponse, method: str):
    response.set_cookie(value=auth.session_token(user), **auth.cookie_kwargs())
    with session_scope() as s:
        audit.record(s, "auth.signed_in", None, actor=user, method=method)
    return response


@router.get("/me")
def me(request: Request) -> dict[str, Any]:
    s = get_settings()
    payload = auth.verify(request.cookies.get(auth.COOKIE))
    return {
        "enabled": auth.auth_enabled(s),
        "user": payload.get("sub") if payload else None,
        "methods": {"password": auth.password_enabled(s), "github": auth.github_enabled(s)},
    }


@router.post("/login")
def login(body: LoginIn) -> JSONResponse:
    if not auth.password_enabled():
        raise HTTPException(status_code=404, detail="Password sign-in is not enabled")
    if not auth.check_password(body.password):
        with session_scope() as s:
            audit.record(s, "auth.failed", None, actor="anonymous", method="password")
        raise HTTPException(status_code=401, detail="Wrong password")
    return _signed_in("admin", JSONResponse({"user": "admin"}), "password")


@router.post("/logout")
def logout() -> JSONResponse:
    response = JSONResponse({"ok": True})
    response.delete_cookie(auth.COOKIE, path="/")
    return response


def _callback_url() -> str:
    return f"{get_settings().public_url.rstrip('/')}/api/auth/github/callback"


@router.get("/github/start")
def github_start(next: str = "/") -> RedirectResponse:
    s = get_settings()
    if not auth.github_enabled(s):
        raise HTTPException(status_code=404, detail="GitHub sign-in is not enabled")
    safe_next = next if next.startswith("/") and not next.startswith("//") else "/"
    state = auth.sign({"n": secrets.token_hex(8), "next": safe_next, "exp": int(time.time()) + 600})
    query = urlencode(
        {
            "client_id": s.github_oauth_client_id,
            "redirect_uri": _callback_url(),
            "state": state,
            "scope": "read:user",
        }
    )
    return RedirectResponse(f"https://github.com/login/oauth/authorize?{query}", status_code=302)


@router.get("/github/callback")
def github_callback(code: str = "", state: str = "") -> RedirectResponse:
    s = get_settings()
    if not auth.github_enabled(s):
        raise HTTPException(status_code=404, detail="GitHub sign-in is not enabled")
    st = auth.verify(state)
    if st is None:
        raise HTTPException(
            status_code=400, detail="Sign-in expired or was tampered with; try again"
        )
    with httpx.Client(timeout=20, transport=TRANSPORT) as http:
        r = http.post(
            "https://github.com/login/oauth/access_token",
            data={
                "client_id": s.github_oauth_client_id,
                "client_secret": s.github_oauth_client_secret,
                "code": code,
                "redirect_uri": _callback_url(),
            },
            headers={"Accept": "application/json"},
        )
        token = r.json().get("access_token") if r.status_code == 200 else None
        if not token:
            raise HTTPException(status_code=401, detail="GitHub did not confirm the sign-in")
        u = http.get(
            "https://api.github.com/user",
            headers={"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json"},
        )
    login_name = (u.json().get("login") or "") if u.status_code == 200 else ""
    allowed = {x.strip().lower() for x in s.allowed_github_users.split(",") if x.strip()}
    if not login_name or login_name.lower() not in allowed:
        with session_scope() as db:
            audit.record(
                db, "auth.refused", None, actor=f"github:{login_name or '?'}", method="github"
            )
        raise HTTPException(
            status_code=403, detail=f"GitHub user {login_name or '?'} is not allowed on this server"
        )
    return _signed_in(
        f"github:{login_name}", RedirectResponse(st.get("next") or "/", status_code=302), "github"
    )
