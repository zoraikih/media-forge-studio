"""Health, meta and root endpoints. Public by design (orchestration probes)."""

from __future__ import annotations

import datetime

from fastapi import APIRouter, Depends
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from ...core.config import Settings, get_settings
from ...db.models import Engine, Skill
from ...db.session import get_db
from ...schemas import HealthResponse, MetaResponse

router = APIRouter(tags=["system"])

APP_VERSION = "0.2.0"


@router.get("/health", response_model=HealthResponse)
def health(db: Session = Depends(get_db)) -> HealthResponse:
    database = "ok"
    try:
        db.execute(text("SELECT 1"))
    except Exception:  # noqa: BLE001
        database = "error"
    return HealthResponse(
        status="ok" if database == "ok" else "degraded",
        version=APP_VERSION,
        database=database,
        timestamp=datetime.datetime.now(datetime.timezone.utc),
    )


@router.get("/meta", response_model=MetaResponse)
def meta(
    settings: Settings = Depends(get_settings),
    db: Session = Depends(get_db),
) -> MetaResponse:
    engines = db.scalar(select(func.count()).select_from(Engine)) or 0
    skills = db.scalar(select(func.count()).select_from(Skill)) or 0
    return MetaResponse(
        api_version="v1",
        app_version=APP_VERSION,
        auth_mode=settings.auth_mode,
        upload_max_bytes=settings.upload_max_bytes,
        project_quota_bytes=settings.project_quota_bytes,
        job_runner_enabled=settings.job_runner_enabled,
        engines=int(engines),
        skills=int(skills),
        rate_limit_enabled=settings.rate_limit_enabled,
        rate_limit_requests=settings.rate_limit_requests,
        rate_limit_window_seconds=settings.rate_limit_window_seconds,
        malware_scan_mode=settings.malware_scan_mode,
        oidc_enabled=settings.oidc_enabled or settings.auth_mode == "oidc",
        signed_url_backend=settings.storage_backend,
    )


__all__ = ["router", "APP_VERSION"]
