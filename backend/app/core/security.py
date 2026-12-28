"""Authentication and authorization primitives (single-user first, multi-user ready)."""

from __future__ import annotations

import datetime
import hashlib
import hmac
from dataclasses import dataclass

from fastapi import Depends, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db.models import Session as UserSession
from ..db.models import User
from ..db.session import get_db
from .config import Settings, get_settings
from .errors import unauthorized


@dataclass(frozen=True)
class AuthContext:
    mode: str
    subject: str
    user_id: str | None = None
    role: str = "anonymous"


def _utcnow() -> datetime.datetime:
    return datetime.datetime.now(datetime.timezone.utc)


def _as_utc(value: datetime.datetime) -> datetime.datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=datetime.timezone.utc)
    return value.astimezone(datetime.timezone.utc)


def extract_token(request: Request) -> str | None:
    supplied = request.headers.get("x-api-key")
    if supplied:
        return supplied.strip()
    auth = request.headers.get("authorization", "")
    if auth.lower().startswith("bearer "):
        return auth[7:].strip()
    if request.url.path.endswith("/events"):
        return request.query_params.get("token")
    return None


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


async def require_auth(
    request: Request,
    settings: Settings = Depends(get_settings),
    db: Session = Depends(get_db),
) -> AuthContext:
    if settings.auth_mode == "none":
        return AuthContext(mode="none", subject="anonymous")

    supplied = extract_token(request)
    if not supplied:
        raise unauthorized()

    # O5: dedicated OIDC mode. The static token is accepted only when the
    # migration flag allows it, otherwise it would be a bypass.
    if settings.auth_mode == "oidc":
        if settings.oidc_allow_static_token and settings.auth_token and hmac.compare_digest(
            supplied, settings.auth_token
        ):
            return AuthContext(mode="api-token", subject="api-token", role="admin")
        return await _verify_oidc(settings, supplied)

    if settings.auth_token and hmac.compare_digest(supplied, settings.auth_token):
        return AuthContext(mode="api-token", subject="api-token", role="admin")

    row = db.scalar(select(UserSession).where(UserSession.token_hash == hash_token(supplied)))
    if row is not None and row.revoked_at is None and _as_utc(row.expires_at) > _utcnow():
        user = db.get(User, row.user_id)
        if user is not None and user.is_active:
            return AuthContext(mode="session", subject=user.username, user_id=user.id, role=user.role)

    # O5: optional federation alongside local tokens.
    if settings.oidc_enabled:
        return await _verify_oidc(settings, supplied)
    raise unauthorized()


async def _verify_oidc(settings: Settings, token: str) -> AuthContext:
    from starlette.concurrency import run_in_threadpool

    from ..services.oidc import get_oidc_verifier
    verifier = get_oidc_verifier(settings)
    return await run_in_threadpool(verifier.verify, token)


async def optional_auth(
    request: Request,
    settings: Settings = Depends(get_settings),
    db: Session = Depends(get_db),
) -> AuthContext | None:
    """Authenticate if credentials are present; return None instead of 401.

    Used by endpoints that have a second, signature-based access path
    (signed download URLs). It never raises on bad credentials.
    """
    try:
        return await require_auth(request, settings, db)
    except Exception:  # noqa: BLE001 - optional path must not 401
        return None


__all__ = ["AuthContext", "extract_token", "hash_token", "optional_auth", "require_auth"]
