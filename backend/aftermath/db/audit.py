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
    owner_id: int | None = None,
    **details: Any,
) -> AuditEvent:
    """Record an event in the audit log of ``owner_id``: by default the person making the
    request, or the repository owner a background job is working for."""
    from aftermath import access

    who = access.current() if access.job_owner.get() is None else None
    if actor == "local-user":
        actor = who.name if who and who.user_id is not None else actor
    if owner_id is None:
        owner_id = access.job_owner.get() or (who.user_id if who else None)
    event = AuditEvent(
        action=action, target=target, actor=actor, owner_id=owner_id, details=details
    )
    session.add(event)
    return event
