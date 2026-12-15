"""Audit trail helper: every repository access and analysis run is recorded."""

from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from aftermath.db.models import AuditEvent


def record(
    session: Session,
    action: str,
    target: str | None = None,
    actor: str = "system",
    **details: Any,
) -> AuditEvent:
    event = AuditEvent(action=action, target=target, actor=actor, details=details)
    session.add(event)
    return event
