"""Password hashing, access tokens and request dependencies."""
from __future__ import annotations

import hashlib
import hmac
import uuid
from datetime import UTC, datetime, timedelta
from typing import Annotated

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerifyMismatchError
from fastapi import Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import text
from sqlalchemy.orm import Session

from .config import settings
from .db import Analysis, Profile, Workspace, session_for

hasher = PasswordHasher()
DUMMY_HASH = hasher.hash("no-such-account")
bearer = HTTPBearer(auto_error=False)


def verify_password(hashed: str, password: str) -> bool:
    try:
        return hasher.verify(hashed, password)
    except (VerifyMismatchError, InvalidHashError):
        return False


def make_token(user: Profile) -> str:
    expires = datetime.now(UTC) + timedelta(hours=settings.token_hours)
    return jwt.encode({"sub": str(user.id), "ver": user.token_version, "exp": expires}, settings.secret_key, "HS256")


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def current_user(credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)]) -> Profile:
    error = HTTPException(401, "Sign in to continue.", {"WWW-Authenticate": "Bearer"})
    if credentials is None:
        raise error
    try:
        claims = jwt.decode(credentials.credentials, settings.secret_key, ["HS256"], options={"require": ["exp", "sub"]})
        user_id = uuid.UUID(claims["sub"])
    except (jwt.InvalidTokenError, ValueError) as exc:
        raise error from exc
    with session_for(None) as db:
        user = db.get(Profile, user_id)
    if user is None or not user.is_active or user.token_version != claims.get("ver"):
        raise error
    return user


User = Annotated[Profile, Depends(current_user)]


def get_db(user: User):
    with session_for(user.id) as db:
        yield db


Db = Annotated[Session, Depends(get_db)]


def require_role(*roles: str):
    def check(user: User) -> Profile:
        if user.role not in roles:
            raise HTTPException(403, "Your role does not allow this action.")
        return user
    return check


Admin = Annotated[Profile, Depends(require_role("admin"))]
Analyst = Annotated[Profile, Depends(require_role("admin", "analyst"))]


def workspace_or_404(db: Session, workspace_id: uuid.UUID, edit: bool = False) -> Workspace:
    """Load a workspace the user may read. Row-level security hides the others."""
    from sqlalchemy import func, select
    ws = db.get(Workspace, workspace_id)
    if ws is None:
        raise HTTPException(404, "Workspace not found.")
    if edit and not db.scalar(select(func.can_edit_workspace(workspace_id))):
        raise HTTPException(403, "You can view this workspace but not change it.")
    return ws


def analysis_or_404(db: Session, analysis_id: uuid.UUID, edit: bool = False, completed: bool = False) -> Analysis:
    analysis = db.get(Analysis, analysis_id)
    if analysis is None:
        raise HTTPException(404, "Analysis not found.")
    if edit:
        workspace_or_404(db, analysis.workspace_id, edit=True)
    if completed and analysis.status != "completed":
        raise HTTPException(409, "The analysis has not completed yet.")
    return analysis


class RateLimit:
    """Sliding window for sign-in style endpoints, shared by every API process."""

    def __init__(self, limit: int, window: int):
        self.limit, self.window = limit, window

    def __call__(self, request: Request) -> None:
        # Addresses are personal data, so only a keyed digest is stored, and only for the window.
        address = request.client.host if request.client else "?"
        client = hmac.new(settings.secret_key.encode(), address.encode(), "sha256").hexdigest()
        with session_for(None) as db:
            db.execute(text("DELETE FROM attempts WHERE at < now() - make_interval(secs => :w)"), {"w": self.window})
            db.execute(text("INSERT INTO attempts (client) VALUES (:c)"), {"c": client})
            used = db.scalar(text("SELECT count(*) FROM attempts WHERE client = :c"), {"c": client})
            db.commit()
        if used > self.limit:
            raise HTTPException(429, "Too many attempts. Wait a few minutes and try again.")
