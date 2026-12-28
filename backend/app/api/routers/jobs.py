"""Job endpoints: creation with upfront validation, reads, SSE events, cancel."""

from __future__ import annotations

import asyncio
import datetime
import json

from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from ...api.deps import get_db, require_auth
from ...core.config import Settings, get_settings
from ...core.errors import conflict, not_found, validation_error
from ...db.models import Asset, Job, JobEvent, JobOutput
from ...engines.registry import adapter_for
from ...schemas import JobCancelResponse, JobCreate, JobRead
from ...services.cancellation import cancel_registry
from ...services.jobstate import TERMINAL_STATES, transition
from .projects import get_project

router = APIRouter(tags=["jobs"])


def job_read(db: Session, job: Job) -> dict:
    outputs = db.scalars(select(JobOutput).where(JobOutput.job_id == job.id).order_by(JobOutput.id)).all()
    return {
        "id": job.id,
        "project_id": job.project_id,
        "asset_id": job.asset_id,
        "workflow_id": job.workflow_id,
        "node_id": job.node_id,
        "kind": job.kind,
        "state": job.state,
        "params": job.params or {},
        "result": job.result or {},
        "error_code": job.error_code,
        "error_message": job.error_message,
        "created_at": job.created_at,
        "started_at": job.started_at,
        "finished_at": job.finished_at,
        "updated_at": job.updated_at,
        "outputs": [
            {"id": o.id, "job_id": o.job_id, "asset_id": o.asset_id, "label": o.label,
             "created_at": o.created_at}
            for o in outputs
        ],
    }


def get_job(db: Session, job_id: str) -> Job:
    job = db.get(Job, job_id)
    if job is None:
        raise not_found("Job", job_id)
    return job


@router.post("/projects/{project_id}/jobs", response_model=JobRead, status_code=202)
def create_job(
    project_id: str,
    payload: JobCreate,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    _auth=Depends(require_auth),
) -> JobRead:
    get_project(db, project_id)
    asset = db.get(Asset, payload.asset_id)
    if asset is None or asset.project_id != project_id:
        raise not_found("Asset", payload.asset_id)

    adapter = adapter_for(payload.kind, settings)
    if adapter is None:
        raise validation_error(f"Unsupported job kind: {payload.kind}")
    errors = adapter.validate(payload.kind, payload.params)
    if errors:
        raise validation_error("Job parameters are invalid", errors)

    job = Job(
        project_id=project_id,
        asset_id=asset.id,
        kind=payload.kind,
        state="queued",
        params={**payload.params, "asset_id": asset.id},
    )
    db.add(job)
    db.flush()
    from ...services.jobstate import append_event

    append_event(db, job, "queued", f"{job.kind} queued")
    db.commit()
    db.refresh(job)
    return JobRead(**job_read(db, job))


@router.get("/jobs/{job_id}", response_model=JobRead)
def get_job_endpoint(
    job_id: str,
    db: Session = Depends(get_db),
    _auth=Depends(require_auth),
) -> JobRead:
    return JobRead(**job_read(db, get_job(db, job_id)))


@router.get("/jobs/{job_id}/events")
def job_events(
    job_id: str,
    db: Session = Depends(get_db),
    _auth=Depends(require_auth),
) -> StreamingResponse:
    job = get_job(db, job_id)

    def format_event(event: JobEvent) -> str:
        payload = json.dumps({
            "id": event.id,
            "job_id": event.job_id,
            "state": event.state,
            "message": event.message,
            "created_at": event.created_at.isoformat(),
        }, ensure_ascii=False)
        return f"event: state\ndata: {payload}\n\n"

    async def generator():
        last_id = 0
        deadline = asyncio.get_event_loop().time() + 120
        while True:
            fresh = db.scalars(
                select(JobEvent).where(JobEvent.job_id == job_id, JobEvent.id > last_id)
                .order_by(JobEvent.id)
            ).all()
            for event in fresh:
                last_id = event.id
                yield format_event(event)
            current = db.get(Job, job_id)
            if current is not None and current.state in TERMINAL_STATES:
                return
            if asyncio.get_event_loop().time() > deadline:
                return
            await asyncio.sleep(0.25)

    return StreamingResponse(generator(), media_type="text/event-stream")


@router.post("/jobs/{job_id}/cancel", response_model=JobCancelResponse)
def cancel_job(
    job_id: str,
    db: Session = Depends(get_db),
    _auth=Depends(require_auth),
) -> JobCancelResponse:
    job = get_job(db, job_id)
    if job.state in TERMINAL_STATES:
        raise conflict("Job already finished", {"state": job.state})
    message = "cancel requested"
    cancel_registry.request(job.id)
    transition(db, job, "cancelled", message)
    db.commit()
    db.refresh(job)
    return JobCancelResponse(id=job.id, state=job.state, message=message)


__all__ = ["router", "get_job", "job_read"]
