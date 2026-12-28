"""Shared API dependencies."""

from __future__ import annotations

from fastapi import Query

from ..core.config import Settings, get_settings
from ..core.security import AuthContext, require_auth
from ..db.session import get_db

__all__ = [
    "AuthContext",
    "Settings",
    "get_settings",
    "require_auth",
    "get_db",
    "pagination",
]


def pagination(
    limit: int = Query(50, ge=1, le=200, description="Maximum items to return"),
    offset: int = Query(0, ge=0, description="Items to skip"),
) -> tuple[int, int]:
    return limit, offset
