"""Engines, skills, auth and retention endpoints."""

from __future__ import annotations

import datetime

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ...api.deps import get_db, require_auth
from ...core.config import Settings, get_settings
from ...core.errors import conflict, not_found
from ...core.security import AuthContext, extract_token
from ...db.models import Engine, Skill, User
from ...engines.registry import ENGINE_SPECS, check_engine_health, engine_names
from ...schemas import (
    LoginRequest, LoginResponse, LogoutResponse, MeResponse, RetentionReport,
    SkillCreate, SkillRead, SkillUpdate, UserRead,
)
from ...services import auth as auth_service
from ...services.retention import apply_retention
from ...services.storage import build_storage
from ...skills.registry import (
    seed_default_skills, set_skill_enabled, skill_to_dict, validate_skill_payload,
)

engines_router = APIRouter(prefix="/engines", tags=["engines"])
skills_router = APIRouter(prefix="/skills", tags=["skills"])
auth_router = APIRouter(prefix="/auth", tags=["auth"])
retention_router = APIRouter(prefix="/retention", tags=["retention"])


def seed_engines(db: Session) -> int:
    created = 0
    for spec in ENGINE_SPECS:
        existing = db.scalar(select(Engine).where(Engine.name == spec["name"]))
        if existing is not None:
            continue
        db.add(Engine(
            name=spec["name"], adapter=spec["adapter"], version=spec["version"],
            capabilities=spec.get("capabilities", {}),
            description=spec.get("description"), enabled=True,
        ))
        created += 1
    if created:
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
            created = 0
    return created


def _engine_dict(engine: Engine, with_health: bool) -> dict:
    status, detail = ("unknown", "not checked")
    if with_health:
        status, detail = check_engine_health(engine.name, get_settings())
    return {
        "id": engine.id, "name": engine.name, "adapter": engine.adapter,
        "version": engine.version, "capabilities": engine.capabilities or {},
        "enabled": engine.enabled, "description": engine.description,
        "health": {"status": status, "detail": detail} if with_health else None,
        "checked_at": datetime.datetime.now(datetime.timezone.utc) if with_health else None,
    }


@engines_router.get("")
def list_engines(
    db: Session = Depends(get_db),
    _auth=Depends(require_auth),
) -> list[dict]:
    rows = db.scalars(select(Engine).order_by(Engine.name)).all()
    return [_engine_dict(engine, with_health=True) for engine in rows]


@engines_router.get("/names", response_model=list[str])
def list_engine_names() -> list[str]:
    return engine_names()


@skills_router.get("", response_model=list[SkillRead])
def list_skills(
    group: str | None = None,
    db: Session = Depends(get_db),
    _auth=Depends(require_auth),
) -> list[SkillRead]:
    query = select(Skill).order_by(Skill.name)
    if group:
        query = query.where(Skill.group == group)
    rows = db.scalars(query).all()
    return [SkillRead(**skill_to_dict(s)) for s in rows]


@skills_router.post("", response_model=SkillRead, status_code=201)
def create_skill(
    payload: SkillCreate,
    db: Session = Depends(get_db),
    _auth=Depends(require_auth),
) -> SkillRead:
    data = payload.model_dump()
    validate_skill_payload(data, db)
    engine = db.scalar(select(Engine).where(Engine.name == data.get("engine"))) if data.get("engine") else None
    skill = Skill(
        name=data["name"], group=data["group"], version=data["version"],
        description=data.get("description"), engine_id=engine.id if engine else None,
        source=data.get("source", "user"), metadata_json=data.get("metadata") or {},
        enabled=True,
    )
    db.add(skill)
    db.commit()
    db.refresh(skill)
    return SkillRead(**skill_to_dict(skill))


@skills_router.patch("/{skill_id}", response_model=SkillRead)
def update_skill(
    skill_id: str,
    payload: SkillUpdate,
    db: Session = Depends(get_db),
    _auth=Depends(require_auth),
) -> SkillRead:
    skill = db.get(Skill, skill_id)
    if skill is None:
        raise not_found("Skill", skill_id)
    if payload.enabled is not None:
        set_skill_enabled(db, skill, payload.enabled)
    if payload.description is not None:
        skill.description = payload.description
    if payload.metadata is not None:
        skill.metadata_json = payload.metadata
    db.commit()
    db.refresh(skill)
    return SkillRead(**skill_to_dict(skill))


class LogoutRequest(BaseModel):
    token: str


@auth_router.post("/login", response_model=LoginResponse)
def login(
    payload: LoginRequest,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> LoginResponse:
    token, user, session = auth_service.login(
        db, payload.username, payload.password, settings.session_ttl_hours
    )
    return LoginResponse(
        token=token, token_type="bearer", expires_at=session.expires_at,
        user=UserRead(
            id=user.id, username=user.username, role=user.role,
            is_active=user.is_active, created_at=user.created_at,
        ),
    )


@auth_router.post("/logout", response_model=LogoutResponse)
def logout(
    payload: LogoutRequest,
    db: Session = Depends(get_db),
) -> LogoutResponse:
    return LogoutResponse(ok=True, revoked=auth_service.revoke_session(db, payload.token))


@auth_router.post("/logout-request", response_model=LogoutResponse)
def logout_request(
    request: Request,
    db: Session = Depends(get_db),
) -> LogoutResponse:
    token = extract_token(request) or ""
    return LogoutResponse(ok=True, revoked=auth_service.revoke_session(db, token))


@auth_router.get("/me", response_model=MeResponse)
def me(
    auth: AuthContext = Depends(require_auth),
    db: Session = Depends(get_db),
) -> MeResponse:
    user = db.get(User, auth.user_id) if auth.user_id else None
    return MeResponse(
        mode=auth.mode, subject=auth.subject, role=auth.role,
        user=UserRead(
            id=user.id, username=user.username, role=user.role,
            is_active=user.is_active, created_at=user.created_at,
        ) if user else None,
    )


class RetentionRequest(BaseModel):
    days: int | None = None


@retention_router.post("/dry-run", response_model=RetentionReport)
def retention_dry_run(
    payload: RetentionRequest | None = None,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    _auth=Depends(require_auth),
) -> RetentionReport:
    days = payload.days if (payload is not None and payload.days is not None) else settings.retention_days
    report = apply_retention(db, build_storage(settings), days, dry_run=True)
    return RetentionReport(**report)


@retention_router.post("/apply", response_model=RetentionReport)
def retention_apply(
    payload: RetentionRequest | None = None,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    _auth=Depends(require_auth),
) -> RetentionReport:
    days = payload.days if (payload is not None and payload.days is not None) else settings.retention_days
    if days <= 0:
        raise conflict("Retention is disabled (retention_days=0); configure it first")
    report = apply_retention(db, build_storage(settings), days, dry_run=False)
    return RetentionReport(**report)


__all__ = [
    "auth_router", "engines_router", "retention_router", "seed_engines",
    "skills_router",
]
