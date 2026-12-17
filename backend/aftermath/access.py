"""Who is asking, what they may see, and whose secrets they may use.

Sign-in gives a session whose subject is one of:

- ``admin``: the server's own password (``AFTERMATH_AUTH_PASSWORD``), the owner account;
- ``github:<login>``: GitHub sign-in; an admin if the login is in ``ALLOWED_GITHUB_USERS``;
- ``user:<id>``: an account made with email and password.

Every one of them is a row in ``app_user``. The owner (``is_admin``) sees everything; everyone
else sees only repositories they connected and what was made from them. Objects that belong to
someone else answer 404, as if they did not exist.

The server's secrets (AI keys, the GitHub token, the GitHub App) serve only the owner's
repositories and runs. Other people bring their own AI key, stored encrypted here.
"""

from __future__ import annotations

import base64
import contextvars
import hashlib
import hmac
import secrets
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from cryptography.fernet import Fernet, InvalidToken
from sqlalchemy import select, true
from sqlalchemy.orm import Session

from aftermath.config import Settings, get_settings
from aftermath.db.models import Repository, User
from aftermath.db.session import session_scope

OWNER_HANDLE = "owner"
# Providers a public user may bring a key for. Ollama and custom endpoints take a base URL,
# which would let anyone point the server at an internal address, so they stay owner-only.
PUBLIC_PROVIDERS = (
    "anthropic",
    "openai",
    "gemini",
    "openrouter",
    "groq",
    "together",
    "deepseek",
    "mistral",
    "fireworks",
)


@dataclass(frozen=True)
class Principal:
    user_id: int | None
    is_admin: bool
    name: str  # shown in the audit log and the top bar


ANONYMOUS = Principal(None, False, "anonymous")

# Set while a background job runs, so its audit events land in the repository owner's log.
job_owner: contextvars.ContextVar[int | None] = contextvars.ContextVar("job_owner", default=None)
# Set by the auth middleware at the start of each request.
request_principal: contextvars.ContextVar[Principal | None] = contextvars.ContextVar(
    "request_principal", default=None
)


# ── passwords ──────────────────────────────────────────────────────────────────────────────


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=1, dklen=32)
    return f"scrypt$16384$8$1${base64.b64encode(salt).decode()}${base64.b64encode(digest).decode()}"


def check_password(password: str, stored: str | None) -> bool:
    if not stored or not stored.startswith("scrypt$"):
        return False
    try:
        _, n, r, p, salt, digest = stored.split("$")
        expected = base64.b64decode(digest)
        got = hashlib.scrypt(
            password.encode(),
            salt=base64.b64decode(salt),
            n=int(n),
            r=int(r),
            p=int(p),
            dklen=len(expected),
        )
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(got, expected)


# ── a user's own AI key ────────────────────────────────────────────────────────────────────


def _fernet(settings: Settings) -> Fernet:
    material = f"aftermath-user-key|{settings.secret_key or settings.database_url}"
    return Fernet(base64.urlsafe_b64encode(hashlib.sha256(material.encode()).digest()))


def encrypt_key(key: str, settings: Settings | None = None) -> str:
    return _fernet(settings or get_settings()).encrypt(key.encode()).decode()


def decrypt_key(token: str | None, settings: Settings | None = None) -> str | None:
    if not token:
        return None
    try:
        return _fernet(settings or get_settings()).decrypt(token.encode()).decode()
    except InvalidToken:
        return None


def key_summary(user: User, settings: Settings | None = None) -> dict[str, Any]:
    """What the person may see of their own key: never the key, only its last characters."""
    key = decrypt_key(user.ai_key, settings)
    return {
        "configured": bool(key),
        "provider": user.ai_provider if key else None,
        "model": user.ai_model if key else None,
        "hint": f"…{key[-4:]}" if key and len(key) >= 12 else ("set" if key else None),
    }


def settings_for_user_key(user: User, settings: Settings | None = None) -> Settings:
    """A copy of the settings with every server AI key removed and only this user's in place."""
    from aftermath.agents.providers import PROVIDERS

    s = settings or get_settings()
    cleared: dict[str, Any] = {p.key_setting: None for p in PROVIDERS if p.key_setting}
    cleared.update(ollama_base_url=None, custom_base_url=None, ai_env_fallback=False)
    key = decrypt_key(user.ai_key, s)
    provider = next((p for p in PROVIDERS if p.id == user.ai_provider), None)
    if key and provider and provider.key_setting and provider.id in PUBLIC_PROVIDERS:
        cleared[provider.key_setting] = key
    cleared.update(ai_provider=user.ai_provider or "", ai_model=user.ai_model)
    return s.model_copy(update=cleared)


# ── who is asking ──────────────────────────────────────────────────────────────────────────


def owner_user(db: Session) -> User:
    user = db.scalar(select(User).where(User.handle == OWNER_HANDLE))
    if user is None:
        user = User(handle=OWNER_HANDLE, is_admin=True)
        db.add(user)
        db.flush()
    return user


def _admins(settings: Settings) -> set[str]:
    return {x.strip().lower() for x in settings.allowed_github_users.split(",") if x.strip()}


def user_for_subject(db: Session, sub: str, settings: Settings | None = None) -> User | None:
    s = settings or get_settings()
    if sub == "admin":
        return owner_user(db)
    if sub.startswith("github:"):
        login = sub.removeprefix("github:")
        user = db.scalar(select(User).where(User.github_login == login))
        is_admin = login.lower() in _admins(s)
        if not is_admin and not s.allow_signup:
            return None  # off the allowlist, on a server without public accounts
        if user is None:
            user = User(handle=f"github:{login}", github_login=login, is_admin=is_admin)
            db.add(user)
            db.flush()
        elif user.is_admin != is_admin:
            user.is_admin = is_admin  # the allowlist decides, now
        return user
    if sub.startswith("user:"):
        try:
            return db.get(User, int(sub.removeprefix("user:")))
        except ValueError:
            return None
    return None


def display_name(user: User) -> str:
    if user.handle == OWNER_HANDLE:
        return "owner"
    return user.email or (f"github:{user.github_login}" if user.github_login else user.handle)


_cache: dict[str, tuple[Principal | None, float]] = {}
_cache_lock = threading.Lock()


def principal_for(sub: str | None) -> Principal:
    if not sub:
        return ANONYMOUS
    now = time.monotonic()
    with _cache_lock:
        hit = _cache.get(sub)
        if hit and hit[1] > now:
            return hit[0] or ANONYMOUS
    with session_scope() as db:
        user = user_for_subject(db, sub)
        p = Principal(user.id, user.is_admin, display_name(user)) if user else None
        if user is not None:
            last = user.last_seen_at
            if last is None or (datetime.now(UTC) - _aware(last)).total_seconds() > 300:
                user.last_seen_at = datetime.now(UTC)
    with _cache_lock:
        _cache[sub] = (p, now + 10)
    return p or ANONYMOUS


def forget(sub: str | None = None) -> None:
    """Drop cached sign-ins (one subject, or all of them)."""
    with _cache_lock:
        if sub is None:
            _cache.clear()
        else:
            _cache.pop(sub, None)


def _aware(t: datetime) -> datetime:
    return t if t.tzinfo else t.replace(tzinfo=UTC)


def current() -> Principal:
    """The person behind this request. Without sign-in (a private server) that is the owner."""
    from aftermath import auth

    p = request_principal.get()
    if p is not None:
        return p
    s = get_settings()
    if not auth.auth_enabled(s):
        return principal_for("admin")
    return principal_for(auth.current_user.get())


def ensure_owner() -> None:
    """Create the owner account if it is missing (at startup, before any request)."""
    with session_scope() as db:
        owner_user(db)


def subject_exists(sub: str) -> bool:
    return principal_for(sub) is not ANONYMOUS


# ── what they may see ──────────────────────────────────────────────────────────────────────


def can_see(repo: Repository, who: Principal | None = None) -> bool:
    who = who or current()
    return who.is_admin or (who.user_id is not None and repo.owner_id == who.user_id)


def repo_filter(column: Any, who: Principal | None = None) -> Any:
    """A WHERE clause limiting ``column`` (a repository id column) to visible repositories."""
    who = who or current()
    if who.is_admin:
        return true()
    if who.user_id is None:
        return column.in_([])
    return column.in_(select(Repository.id).where(Repository.owner_id == who.user_id))


def owner_is_admin(db: Session, repo: Repository) -> bool:
    """Whether the server's own credentials (GitHub token, App, AI keys) may serve this repo."""
    if repo.owner_id is None:
        return True
    owner = db.get(User, repo.owner_id)
    return bool(owner and owner.is_admin)


@contextmanager
def acting_for(owner_id: int | None) -> Iterator[None]:
    """Attribute a background job's audit events to the repository's owner."""
    token = job_owner.set(owner_id)
    try:
        yield
    finally:
        job_owner.reset(token)
