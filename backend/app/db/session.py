"""Database engine and session management."""

from __future__ import annotations

from collections.abc import Generator

from sqlalchemy import create_engine
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

_engine: Engine | None = None
_session_factory: sessionmaker | None = None


def configure_engine(database_url: str) -> None:
    global _engine, _session_factory
    if database_url.startswith("sqlite"):
        connect_args = {"check_same_thread": False, "timeout": 30}
    else:
        connect_args = {}
    _engine = create_engine(database_url, connect_args=connect_args, pool_pre_ping=True)
    _session_factory = sessionmaker(bind=_engine, expire_on_commit=False, autoflush=False)


def get_engine() -> Engine:
    if _engine is None:
        raise RuntimeError("Database engine not configured")
    return _engine


def get_session_factory() -> sessionmaker:
    if _session_factory is None:
        raise RuntimeError("Database engine not configured")
    return _session_factory


def get_db() -> Generator[Session, None, None]:
    if _session_factory is None:
        raise RuntimeError("Database engine not configured")
    db = _session_factory()
    try:
        yield db
    finally:
        db.close()
