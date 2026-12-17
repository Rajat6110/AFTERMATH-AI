"""Sign-in endpoints: accounts (email and password), the owner's password, GitHub OAuth, the
current user and sign-out."""

from __future__ import annotations

import re
import secrets
import time
from typing import Any
from urllib.parse import urlencode

import httpx
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse, RedirectResponse
from pydantic import BaseModel, Field
from sqlalchemy import func, select

from aftermath import access, auth
from aftermath.config import get_settings
from aftermath.db import audit
from aftermath.db.models import User
from aftermath.db.session import session_scope

router = APIRouter(prefix="/api/auth", tags=["auth"])

# Tests replace this to serve GitHub's OAuth endpoints locally.
TRANSPORT: httpx.BaseTransport | None = None


EMAIL = re.compile(r"^[^@\s]{1,64}@[^@\s]+\.[^@\s]{2,}$")
MIN_PASSWORD = 10
# Compared against when an email has no account, so a miss takes as long as a wrong password.
_DUMMY_HASH = access.hash_password(secrets.token_urlsafe(16))


class LoginIn(BaseModel):
    email: str | None = Field(None, max_length=254)
    password: str = Field(..., min_length=1, max_length=500)


class SignupIn(BaseModel):
    email: str = Field(..., min_length=3, max_length=254)
    password: str = Field(..., min_length=1, max_length=500)


def _signed_in(sub: str, response: JSONResponse | RedirectResponse, method: str):
    response.set_cookie(value=auth.session_token(sub), **auth.cookie_kwargs())
    who = access.principal_for(sub)
    with session_scope() as s:
        audit.record(s, "auth.signed_in", None, actor=who.name, owner_id=who.user_id, method=method)
    return response


def account(who: access.Principal) -> dict[str, Any] | None:
    if who.user_id is None:
        return None
    with session_scope() as db:
        user = db.get(User, who.user_id)
        if user is None:
            return None
        return {
            "id": user.id,
            "name": who.name,
            "email": user.email,
            "github": user.github_login,
            "is_admin": user.is_admin,
            "ai_key": access.key_summary(user),
        }


@router.get("/me")
def me(request: Request) -> dict[str, Any]:
    s = get_settings()
    enabled = auth.auth_enabled(s)
    who = access.current() if (not enabled or request.cookies.get(auth.COOKIE)) else None
    if who is access.ANONYMOUS:
        who = None
    return {
        "enabled": enabled,
        "user": who.name if who else None,
        "account": account(who) if who else None,
        "methods": {
            "password": auth.password_enabled(s),
            "github": auth.github_enabled(s),
            "signup": s.allow_signup,
        },
    }


def _normal_email(raw: str) -> str:
    email = raw.strip().lower()
    if not EMAIL.match(email):
        raise HTTPException(status_code=422, detail="Enter a valid email address")
    return email


@router.post("/signup")
def signup(body: SignupIn) -> JSONResponse:
    s = get_settings()
    if not s.allow_signup:
        raise HTTPException(status_code=404, detail="This server does not take new accounts")
    email = _normal_email(body.email)
    if len(body.password) < MIN_PASSWORD:
        raise HTTPException(
            status_code=422, detail=f"Use a password of at least {MIN_PASSWORD} characters"
        )
    if body.password.strip().lower() == email:
        raise HTTPException(status_code=422, detail="Use a password that is not your email")
    with session_scope() as db:
        if db.scalar(select(func.count()).select_from(User).where(User.email == email)):
            raise HTTPException(
                status_code=409, detail="An account with this email already exists. Sign in."
            )
        user = User(
            handle=f"email:{email}",
            email=email,
            password_hash=access.hash_password(body.password),
            is_admin=False,
        )
        db.add(user)
        db.flush()
        audit.record(db, "auth.signed_up", None, actor=email, owner_id=user.id)
        sub = f"user:{user.id}"
    return _signed_in(sub, JSONResponse({"user": email}, status_code=201), "signup")


@router.post("/login")
def login(body: LoginIn) -> JSONResponse:
    s = get_settings()
    if body.email:
        # An account's sign-in. Repeated misses for one address slow that address down.
        email = body.email.strip().lower()
        if not auth.limiter.allow(f"login-email:{email}", s.login_rate_limit, 900.0):
            raise HTTPException(
                status_code=429, detail="Too many attempts for this account; wait 15 minutes."
            )
        with session_scope() as db:
            user = db.scalar(select(User).where(User.email == email))
            stored_hash = user.password_hash if user else None
            user_id = user.id if user else None
        ok = access.check_password(body.password, stored_hash or _DUMMY_HASH)
        if not ok or user_id is None or stored_hash is None:
            with session_scope() as db:
                audit.record(db, "auth.failed", None, actor="anonymous", method="email")
            raise HTTPException(status_code=401, detail="Wrong email or password")
        return _signed_in(f"user:{user_id}", JSONResponse({"user": email}), "email")
    if not auth.password_enabled(s):
        raise HTTPException(status_code=404, detail="Password sign-in is not enabled")
    if not auth.check_password(body.password):
        with session_scope() as db:
            audit.record(db, "auth.failed", None, actor="anonymous", method="password")
        raise HTTPException(status_code=401, detail="Wrong password")
    return _signed_in("admin", JSONResponse({"user": "owner"}), "password")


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
    if not login_name or (login_name.lower() not in allowed and not s.allow_signup):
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
