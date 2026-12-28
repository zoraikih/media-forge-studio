"""Authentication service: password hashing, sessions, admin bootstrap."""

from __future__ import annotations

import datetime
import logging
import secrets

from sqlalchemy.exc import IntegrityError

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..core.config import Settings
from ..core.errors import unauthorized
from ..core.security import hash_token
from ..db.models import Session as UserSession
from ..db.models import User

log = logging.getLogger("mediaforge.auth")
_hasher = PasswordHasher()


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password_hash: str, password: str) -> bool:
    try:
        return _hasher.verify(password_hash, password)
    except VerifyMismatchError:
        return False


def get_user_by_username(db: Session, username: str) -> User | None:
    return db.scalar(select(User).where(User.username == username))


def create_session(db: Session, user: User, ttl_hours: int) -> tuple[str, UserSession]:
    token = secrets.token_urlsafe(32)
    row = UserSession(
        user_id=user.id,
        token_hash=hash_token(token),
        expires_at=datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(hours=ttl_hours),
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return token, row


def revoke_session(db: Session, token: str) -> bool:
    row = db.scalar(select(UserSession).where(UserSession.token_hash == hash_token(token)))
    if row is None or row.revoked_at is not None:
        return False
    row.revoked_at = datetime.datetime.now(datetime.timezone.utc)
    db.commit()
    return True


def login(db: Session, username: str, password: str, ttl_hours: int) -> tuple[str, User, UserSession]:
    user = get_user_by_username(db, username.strip())
    if user is None or not user.is_active or not verify_password(user.password_hash, password):
        raise unauthorized("Invalid username or password")
    token, row = create_session(db, user, ttl_hours)
    return token, user, row


def ensure_admin(db: Session, settings: Settings) -> str | None:
    """Create the single admin user from environment variables (never hardcoded)."""
    if not settings.admin_username or not settings.admin_password:
        return None
    existing = get_user_by_username(db, settings.admin_username)
    if existing is not None:
        return existing.username
    user = User(
        username=settings.admin_username.strip(),
        password_hash=hash_password(settings.admin_password),
        role="admin",
    )
    db.add(user)
    try:
        db.commit()
    except IntegrityError:
        # Another process (API vs worker) bootstrapped the same admin first.
        db.rollback()
        existing = get_user_by_username(db, settings.admin_username)
        if existing is None:
            raise
        return existing.username
    log.info("bootstrap admin user created", extra={"job_id": f"user={user.username}"})
    return user.username


__all__ = [
    "create_session", "ensure_admin", "get_user_by_username", "hash_password",
    "login", "revoke_session", "verify_password",
]
