"""Workflow endpoints: plan (proposal), review, execution and reads."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from ...api.deps import get_db, require_auth
from ...core.config import Settings, get_settings
from ...core.errors import conflict, not_found
from ...db.models import Workflow
from ...schemas import WorkflowPlanRequest, WorkflowRead
from ...services import workflows as workflow_service

router = APIRouter(tags=["workflows"])


def get_workflow(db: Session, workflow_id: str) -> Workflow:
    workflow = db.get(Workflow, workflow_id)
    if workflow is None:
        raise not_found("Workflow", workflow_id)
    return workflow


@router.post("/projects/{project_id}/workflows/plan", response_model=WorkflowRead, status_code=201)
def plan_workflow(
    project_id: str,
    payload: WorkflowPlanRequest,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    _auth=Depends(require_auth),
) -> WorkflowRead:
    workflow = workflow_service.create_workflow(
        db, project_id, payload.prompt, payload.asset_id, payload.use_ai, settings
    )
    db.refresh(workflow)
    return WorkflowRead(**workflow_service.workflow_read(db, workflow))


@router.get("/workflows/{workflow_id}", response_model=WorkflowRead)
def get_workflow_endpoint(
    workflow_id: str,
    db: Session = Depends(get_db),
    _auth=Depends(require_auth),
) -> WorkflowRead:
    return WorkflowRead(**workflow_service.workflow_read(db, get_workflow(db, workflow_id)))


@router.post("/workflows/{workflow_id}/approve", response_model=WorkflowRead)
def approve(
    workflow_id: str,
    db: Session = Depends(get_db),
    _auth=Depends(require_auth),
) -> WorkflowRead:
    workflow = workflow_service.approve_workflow(db, get_workflow(db, workflow_id))
    return WorkflowRead(**workflow_service.workflow_read(db, workflow))


@router.post("/workflows/{workflow_id}/reject", response_model=WorkflowRead)
def reject(
    workflow_id: str,
    db: Session = Depends(get_db),
    _auth=Depends(require_auth),
) -> WorkflowRead:
    workflow = workflow_service.reject_workflow(db, get_workflow(db, workflow_id))
    return WorkflowRead(**workflow_service.workflow_read(db, workflow))


@router.post("/workflows/{workflow_id}/execute", response_model=WorkflowRead)
def execute(
    workflow_id: str,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    _auth=Depends(require_auth),
) -> WorkflowRead:
    workflow = workflow_service.execute_workflow(db, get_workflow(db, workflow_id), settings)
    return WorkflowRead(**workflow_service.workflow_read(db, workflow))


@router.post("/workflows/{workflow_id}/cancel", response_model=WorkflowRead)
def cancel(
    workflow_id: str,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    _auth=Depends(require_auth),
) -> WorkflowRead:
    workflow = workflow_service.cancel_workflow(db, get_workflow(db, workflow_id), settings)
    return WorkflowRead(**workflow_service.workflow_read(db, workflow))


__all__ = ["router", "get_workflow"]
