"""Projects and their asset/job/workflow listings."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ...api.deps import get_db, pagination, require_auth
from ...core.config import Settings, get_settings
from ...core.errors import not_found
from ...db.models import Asset, Job, Project, Workflow
from ...schemas import ProjectCreate, ProjectRead, ProjectUpdate

router = APIRouter(prefix="/projects", tags=["projects"])


def project_read(db: Session, project: Project) -> dict:
    asset_count = db.scalar(select(func.count()).select_from(Asset).where(Asset.project_id == project.id)) or 0
    job_count = db.scalar(select(func.count()).select_from(Job).where(Job.project_id == project.id)) or 0
    workflow_count = db.scalar(
        select(func.count()).select_from(Workflow).where(Workflow.project_id == project.id)
    ) or 0
    return {
        "id": project.id,
        "name": project.name,
        "description": project.description,
        "created_at": project.created_at,
        "updated_at": project.updated_at,
        "asset_count": int(asset_count),
        "job_count": int(job_count),
        "workflow_count": int(workflow_count),
    }


def get_project(db: Session, project_id: str) -> Project:
    project = db.get(Project, project_id)
    if project is None:
        raise not_found("Project", project_id)
    return project


@router.post("", response_model=ProjectRead, status_code=201)
def create_project(
    payload: ProjectCreate,
    db: Session = Depends(get_db),
    _auth=Depends(require_auth),
) -> ProjectRead:
    project = Project(name=payload.name, description=payload.description)
    db.add(project)
    db.commit()
    db.refresh(project)
    return ProjectRead(**project_read(db, project))


@router.get("", response_model=list[ProjectRead])
def list_projects(
    db: Session = Depends(get_db),
    _auth=Depends(require_auth),
    limits: tuple[int, int] = Depends(pagination),
) -> list[ProjectRead]:
    limit, offset = limits
    rows = db.scalars(select(Project).order_by(Project.created_at.desc()).offset(offset).limit(limit)).all()
    return [ProjectRead(**project_read(db, p)) for p in rows]


@router.get("/{project_id}", response_model=ProjectRead)
def get_project_endpoint(
    project_id: str,
    db: Session = Depends(get_db),
    _auth=Depends(require_auth),
) -> ProjectRead:
    return ProjectRead(**project_read(db, get_project(db, project_id)))


@router.patch("/{project_id}", response_model=ProjectRead)
def update_project(
    project_id: str,
    payload: ProjectUpdate,
    db: Session = Depends(get_db),
    _auth=Depends(require_auth),
) -> ProjectRead:
    project = get_project(db, project_id)
    if payload.name is not None:
        project.name = payload.name
    if payload.description is not None:
        project.description = payload.description
    db.commit()
    db.refresh(project)
    return ProjectRead(**project_read(db, project))


@router.get("/{project_id}/assets", response_model=list[dict])
def list_project_assets(
    project_id: str,
    db: Session = Depends(get_db),
    _auth=Depends(require_auth),
    limits: tuple[int, int] = Depends(pagination),
) -> list[dict]:
    get_project(db, project_id)
    limit, offset = limits
    from .assets import asset_read

    rows = db.scalars(
        select(Asset).where(Asset.project_id == project_id).order_by(Asset.created_at.desc())
        .offset(offset).limit(limit)
    ).all()
    return [asset_read(a) for a in rows]


@router.get("/{project_id}/jobs", response_model=list[dict])
def list_project_jobs(
    project_id: str,
    db: Session = Depends(get_db),
    _auth=Depends(require_auth),
    limits: tuple[int, int] = Depends(pagination),
) -> list[dict]:
    get_project(db, project_id)
    limit, offset = limits
    from .jobs import job_read

    rows = db.scalars(
        select(Job).where(Job.project_id == project_id).order_by(Job.created_at.desc())
        .offset(offset).limit(limit)
    ).all()
    return [job_read(db, j) for j in rows]


__all__ = ["router", "get_project", "project_read"]
