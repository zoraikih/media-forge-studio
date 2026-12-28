"""FastAPI application factory and the in-process job runner.

The runner is optional (MEDIAFORGE_JOB_RUNNER_ENABLED): the API can run
standalone behind the external worker (`python -m app.worker`). The runner
re-reads settings every cycle so the flag can be flipped at runtime.
"""

from __future__ import annotations

import logging
import threading
import time
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from . import __version__
from .api.routers.catalog import (
    auth_router, engines_router, retention_router, seed_engines, skills_router,
)
from .api.routers.assets import router as assets_router
from .api.routers.jobs import router as jobs_router
from .api.routers.projects import router as projects_router
from .api.routers.system import APP_VERSION, router as system_router
from .api.routers.workflows import router as workflows_router
from .core.config import get_settings
from .core.errors import register_exception_handlers
from .core.logging import configure_logging
from .core.ratelimit import RateLimitMiddleware
from .db.base import Base
from .db.session import configure_engine, get_engine, get_session_factory
from .skills.registry import seed_default_skills

log = logging.getLogger("mediaforge.app")

_runner_stop = threading.Event()
_runner_threads: list[threading.Thread] = []


def runner_loop(worker_id: str) -> None:
    from .services.jobs import claim_next_job, execute_job

    while not _runner_stop.is_set():
        try:
            settings = get_settings()
            if not settings.job_runner_enabled:
                _runner_stop.wait(timeout=0.5)
                continue
            db = get_session_factory()()
            try:
                job = claim_next_job(db, worker_id)
            finally:
                db.close()
            if job is None:
                _runner_stop.wait(timeout=0.25)
                continue
            execute_job(job.id, settings)
        except Exception:  # noqa: BLE001 - the runner must never die
            log.exception("runner cycle failed")
            _runner_stop.wait(timeout=1.0)


def start_runner(workers: int = 1) -> None:
    global _runner_threads
    if _runner_threads:
        return
    _runner_stop.clear()
    for index in range(workers):
        thread = threading.Thread(
            target=runner_loop, args=(f"inproc-{index + 1}",), daemon=True, name=f"mf-runner-{index + 1}"
        )
        thread.start()
        _runner_threads.append(thread)
    log.info("in-process job runner started", extra={"operation": f"workers={workers}"})


def stop_runner() -> None:
    _runner_stop.set()
    _runner_threads = []


def init_database(settings) -> None:
    configure_engine(settings.database_url)
    # The API and the worker may boot concurrently against an empty database:
    # a lost CREATE TABLE race is expected and resolves on retry.
    last_error: Exception | None = None
    for _attempt in range(4):
        try:
            Base.metadata.create_all(get_engine())
            last_error = None
            break
        except Exception as exc:  # noqa: BLE001 - concurrent DDL race
            last_error = exc
            time.sleep(1.5)
    if last_error is not None:
        raise last_error
    db = get_session_factory()()
    try:
        seed_engines(db)
        seed_default_skills(db)
        auth_service_ensure_admin(settings, db)
    finally:
        db.close()


def auth_service_ensure_admin(settings, db) -> None:
    from .services.auth import ensure_admin

    ensure_admin(db, settings)


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    configure_logging(settings.log_level, settings.log_format)
    init_database(settings)
    if settings.job_runner_enabled:
        start_runner(workers=1)
    yield
    stop_runner()


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title=settings.app_name,
        version=APP_VERSION or __version__,
        lifespan=lifespan,
        docs_url="/docs",
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=False,
        allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["*"],
    )
    # O5: rate limiting. Pure ASGI so SSE and downloads pass through untouched.
    # The middleware re-reads settings per request (env-driven, test-friendly).
    app.add_middleware(RateLimitMiddleware)
    register_exception_handlers(app)
    app.include_router(system_router, prefix=settings.api_v1_prefix)
    app.include_router(assets_router, prefix=settings.api_v1_prefix)
    app.include_router(jobs_router, prefix=settings.api_v1_prefix)
    app.include_router(workflows_router, prefix=settings.api_v1_prefix)
    app.include_router(projects_router, prefix=settings.api_v1_prefix)
    app.include_router(engines_router, prefix=settings.api_v1_prefix)
    app.include_router(skills_router, prefix=settings.api_v1_prefix)
    app.include_router(auth_router, prefix=settings.api_v1_prefix)
    app.include_router(retention_router, prefix=settings.api_v1_prefix)

    @app.get("/", include_in_schema=False)
    def root() -> dict:
        return {"name": settings.app_name, "version": APP_VERSION,
                "api": settings.api_v1_prefix, "docs": "/docs"}

    return app


app = create_app()


__all__ = ["app", "create_app", "init_database", "runner_loop", "start_runner", "stop_runner"]
