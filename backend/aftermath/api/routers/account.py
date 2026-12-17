"""The signed-in person's own account: their AI key, and deleting the account."""

from __future__ import annotations

import shutil
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from aftermath import access, auth
from aftermath.config import get_settings
from aftermath.db import audit
from aftermath.db.models import Repository, User
from aftermath.db.session import get_db
from aftermath.ingest.scanner import repo_path

router = APIRouter(prefix="/api/me", tags=["account"])


class AiKeyIn(BaseModel):
    provider: str = Field(..., max_length=32)
    model: str | None = Field(None, max_length=200)
    key: str = Field(..., min_length=8, max_length=500)


def _me(db: Session) -> User:
    who = access.current()
    user = db.get(User, who.user_id) if who.user_id else None
    if user is None:
        raise HTTPException(status_code=401, detail="Sign in required")
    return user


@router.get("/ai-key")
def get_ai_key(db: Session = Depends(get_db)) -> dict[str, Any]:
    user = _me(db)
    return {**access.key_summary(user), "providers": list(access.PUBLIC_PROVIDERS)}


@router.put("/ai-key")
def put_ai_key(body: AiKeyIn, db: Session = Depends(get_db)) -> dict[str, Any]:
    """Save the person's own key, encrypted. Their investigations use it, and only theirs."""
    if body.provider not in access.PUBLIC_PROVIDERS:
        raise HTTPException(
            status_code=422,
            detail="Choose one of: " + ", ".join(access.PUBLIC_PROVIDERS),
        )
    key = body.key.strip()
    if any(c.isspace() for c in key):
        raise HTTPException(status_code=422, detail="That does not look like an API key")
    user = _me(db)
    user.ai_provider = body.provider
    user.ai_model = (body.model or "").strip() or None
    user.ai_key = access.encrypt_key(key)
    audit.record(db, "account.ai_key.saved", None, provider=body.provider)
    db.commit()
    return access.key_summary(user)


@router.delete("/ai-key")
def delete_ai_key(db: Session = Depends(get_db)) -> dict[str, Any]:
    user = _me(db)
    user.ai_provider = user.ai_model = user.ai_key = None
    audit.record(db, "account.ai_key.removed", None)
    db.commit()
    return access.key_summary(user)


@router.delete("")
def delete_account(db: Session = Depends(get_db)) -> JSONResponse:
    """Delete the account, its repositories and everything Aftermath made from them."""
    user = _me(db)
    if user.is_admin:
        raise HTTPException(status_code=403, detail="The owner's account cannot be deleted here")
    settings = get_settings()
    repo_ids = list(db.scalars(select(Repository.id).where(Repository.owner_id == user.id)))
    for repo in db.scalars(select(Repository).where(Repository.owner_id == user.id)):
        repo.latest_revision_id = None
    db.flush()
    for repo in db.scalars(select(Repository).where(Repository.owner_id == user.id)):
        db.delete(repo)
    db.flush()
    db.delete(user)
    db.commit()
    for rid in repo_ids:
        path = repo_path(settings, rid).resolve()
        if path.is_relative_to(settings.repos_dir.resolve()) and path.exists():
            shutil.rmtree(path, ignore_errors=True)
    access.forget()
    response = JSONResponse({"deleted": True})
    response.delete_cookie(auth.COOKIE, path="/")
    return response
