"""GitHub App credentials saved from the UI, applied on top of the environment.

The manifest flow (Settings, "Create GitHub App") returns an App id, private key, webhook
secret and OAuth client. They are kept in the ``app_config`` table, secrets encrypted with a key
derived from AFTERMATH_SECRET_KEY, and applied to the running settings. A value set in the
environment always wins over a saved one.
"""

from __future__ import annotations

import base64
import hashlib
import logging
import threading
import time
from datetime import UTC, datetime
from typing import Any

from cryptography.fernet import Fernet, InvalidToken
from sqlalchemy import delete, select

from aftermath.config import Settings
from aftermath.db.models import AppConfig
from aftermath.db.session import session_scope

log = logging.getLogger(__name__)

FIELDS = (
    "github_app_id",
    "github_app_slug",
    "github_app_private_key",
    "github_webhook_secret",
    "github_oauth_client_id",
    "github_oauth_client_secret",
    "allowed_github_users",
)
SECRET = {"github_app_private_key", "github_webhook_secret", "github_oauth_client_secret"}
TTL_SECONDS = 15

_lock = threading.Lock()
_loaded: dict[int, float] = {}  # settings object -> when saved values were last applied
_applied: dict[int, dict[str, Any]] = {}  # settings object -> values this module set on it


def _fernet(settings: Settings) -> Fernet:
    material = f"aftermath-config|{settings.secret_key or settings.database_url}"
    return Fernet(base64.urlsafe_b64encode(hashlib.sha256(material.encode()).digest()))


def _empty(field: str) -> Any:
    return "" if field == "allowed_github_users" else None


def apply(settings: Settings, force: bool = False) -> None:
    """Load saved values into ``settings`` (at most every few seconds).

    A field that already holds a value this module did not put there came from the
    environment, and is left alone.
    """
    key = id(settings)
    if not force and time.monotonic() - _loaded.get(key, 0) < TTL_SECONDS:
        return
    with _lock:
        try:
            with session_scope() as s:
                rows = {r.key: r.value for r in s.scalars(select(AppConfig))}
        except Exception:  # noqa: BLE001 — no table yet, or the database is down
            log.debug("saved settings unavailable", exc_info=True)
            _loaded[key] = time.monotonic()
            return
        fernet = _fernet(settings)
        mine = _applied.setdefault(key, {})
        for field in FIELDS:
            current = getattr(settings, field)
            if current and mine.get(field) != current:
                mine.pop(field, None)  # set from the environment (or by a test): it wins
                continue
            value: Any = None
            raw = rows.get(field)
            if raw is not None:
                try:
                    value = fernet.decrypt(raw.encode()).decode() if field in SECRET else raw
                except InvalidToken:
                    log.warning("saved %s cannot be decrypted (secret key changed?)", field)
            if value:
                setattr(settings, field, value)
                mine[field] = value
            elif field in mine:
                setattr(settings, field, _empty(field))
                mine.pop(field)
        _loaded[key] = time.monotonic()


def save(settings: Settings, values: dict[str, Any]) -> None:
    fernet = _fernet(settings)
    with session_scope() as s:
        for field, value in values.items():
            if field not in FIELDS or value in (None, ""):
                continue
            text = str(value)
            stored = fernet.encrypt(text.encode()).decode() if field in SECRET else text
            row = s.get(AppConfig, field)
            if row is None:
                s.add(AppConfig(key=field, value=stored, updated_at=datetime.now(UTC)))
            else:
                row.value, row.updated_at = stored, datetime.now(UTC)
    apply(settings, force=True)


def clear(settings: Settings) -> None:
    with session_scope() as s:
        s.execute(delete(AppConfig).where(AppConfig.key.in_(FIELDS)))
    apply(settings, force=True)


def source(settings: Settings) -> str | None:
    """Where the GitHub App comes from: "environment", "saved" or None."""
    apply(settings)
    if not (settings.github_app_id and settings.github_app_private_key):
        return None
    mine = _applied.get(id(settings), {})
    saved = "github_app_id" in mine and "github_app_private_key" in mine
    return "saved" if saved else "environment"
