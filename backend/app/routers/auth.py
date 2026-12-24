"""Accounts and sign-in."""
import logging
import secrets
import smtplib
import ssl
from datetime import UTC, datetime, timedelta
from email.message import EmailMessage

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from ..config import settings
from ..db import PasswordReset, Profile, audit, session_for
from ..schemas import ForgotPassword, Login, PasswordChange, ProfileUpdate, Register, ResetPassword
from ..security import DUMMY_HASH, Db, RateLimit, User, hash_token, hasher, make_token, verify_password

router = APIRouter(prefix="/auth", tags=["Authentication"])
log = logging.getLogger("ecosite.auth")
limit = Depends(RateLimit(20, 300))


def profile_out(u: Profile) -> dict:
    return {"id": u.id, "email": u.email, "full_name": u.full_name, "organisation": u.organisation, "role": u.role,
            "is_active": u.is_active, "created_at": u.created_at}


@router.post("/register", status_code=201, dependencies=[limit])
def register(body: Register):
    email = body.email.lower()
    with session_for(None) as db:
        user = Profile(email=email, full_name=body.full_name, organisation=body.organisation, role="analyst",
                       password_hash=hasher.hash(body.password))
        db.add(user)
        try:
            db.commit()
        except IntegrityError as exc:
            raise HTTPException(409, "An account with this email already exists.") from exc
        db.refresh(user)
    return {"access_token": make_token(user), "user": profile_out(user)}


@router.post("/login", dependencies=[limit])
def login(body: Login):
    with session_for(None) as db:
        user = db.scalar(select(Profile).where(Profile.email == body.email.lower()))
    # Hash either way, so response time does not reveal whether the account exists.
    ok = verify_password(user.password_hash if user else DUMMY_HASH, body.password)
    if not user or not ok:
        raise HTTPException(401, "The email or password is incorrect.")
    if not user.is_active:
        raise HTTPException(403, "This account has been disabled. Contact an administrator.")
    return {"access_token": make_token(user), "user": profile_out(user)}


def send_reset(email: str, link: str) -> None:
    if not settings.smtp_host:
        if settings.environment == "development":
            log.warning("SMTP is not configured. Password reset link for development: %s", link)
        else:
            log.error("SMTP is not configured, so a password reset email could not be sent.")
        return
    message = EmailMessage()
    message["Subject"], message["From"], message["To"] = "Reset your Ecosite password", settings.smtp_from or settings.smtp_user, email
    message.set_content(f"Open this link within one hour to choose a new password:\n\n{link}\n\nIgnore this email if you did not ask for it.")
    with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=20) as smtp:
        smtp.starttls(context=ssl.create_default_context())
        if settings.smtp_user:
            smtp.login(settings.smtp_user, settings.smtp_password)
        smtp.send_message(message)


@router.post("/forgot-password", dependencies=[limit])
def forgot_password(body: ForgotPassword, tasks: BackgroundTasks):
    with session_for(None) as db:
        user = db.scalar(select(Profile).where(Profile.email == body.email.lower(), Profile.is_active))
        if user:
            token = secrets.token_urlsafe(32)
            db.add(PasswordReset(token_hash=hash_token(token), profile_id=user.id, expires_at=datetime.now(UTC) + timedelta(hours=1)))
            db.commit()
            tasks.add_task(send_reset, user.email, f"{settings.frontend_url}/forgot-password?token={token}")
    return {"message": "If an account exists for this address, a reset link has been sent."}


@router.post("/reset-password", dependencies=[limit])
def reset_password(body: ResetPassword):
    with session_for(None) as db:
        reset = db.get(PasswordReset, hash_token(body.token), with_for_update=True)
        if not reset or reset.used_at or reset.expires_at < datetime.now(UTC):
            raise HTTPException(400, "This reset link is invalid or has expired. Request a new one.")
        user = db.get(Profile, reset.profile_id)
        user.password_hash, user.token_version = hasher.hash(body.password), user.token_version + 1
        reset.used_at = datetime.now(UTC)
        db.commit()
    return {"message": "Your password has been changed. Sign in with the new password."}


@router.get("/me")
def me(user: User):
    return profile_out(user)


@router.patch("/me")
def update_me(body: ProfileUpdate, user: User, db: Db):
    row = db.get(Profile, user.id)
    for key, value in body.model_dump(exclude_none=True).items():
        setattr(row, key, value)
    db.commit()
    return profile_out(row)


@router.post("/change-password")
def change_password(body: PasswordChange, user: User, db: Db):
    if not verify_password(user.password_hash, body.current_password):
        raise HTTPException(400, "The current password is incorrect.")
    row = db.get(Profile, user.id)
    row.password_hash, row.token_version = hasher.hash(body.new_password), row.token_version + 1
    audit(db, "password.changed", "profile", user.id)
    db.commit()
    return {"access_token": make_token(row)}
