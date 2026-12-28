"""Workflow orchestrator: plan -> approval -> node jobs -> validated deliverables.

Jobs are created only when their dependencies are complete. Input references use
"@<node>.<output_index>" and are resolved from actual validated job outputs, so
no planner-supplied filename ever reaches an engine.
"""

from __future__ import annotations

import datetime
import logging
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..core.config import Settings
from ..core.errors import AppError, conflict, not_found, validation_error
from ..db.models import Asset, Job, JobOutput, Project, Workflow
from .cancellation import cancel_registry
from .jobstate import TERMINAL_STATES, append_event, transition
from .planner import create_plan, validate_plan

log = logging.getLogger("mediaforge.workflows")

WORKFLOW_STATES = ("proposed", "approved", "rejected", "executing", "completed", "failed", "cancelled")


def create_workflow(
    db: Session, project_id: str, prompt: str, asset_id: str, use_ai: bool, settings: Settings
) -> Workflow:
    project = db.get(Project, project_id)
    if project is None:
        raise not_found("Project", project_id)
    asset = db.get(Asset, asset_id)
    if asset is None or asset.project_id != project_id:
        raise not_found("Asset", asset_id)

    plan = create_plan(prompt, asset, settings, use_ai=use_ai,
                       scene_pack_policy=settings.scene_pack_policy)
    errors = validate_plan(plan)
    if errors:
        raise validation_error("Planner produced an invalid plan", errors)

    nodes = {node["id"]: {"state": "pending", "job_id": None, "outputs": []} for node in plan["nodes"]}
    workflow = Workflow(
        project_id=project_id,
        title=plan["title"],
        prompt=prompt,
        template=plan["template"],
        source=plan.get("planner", {}).get("source", "planner"),
        model=plan.get("planner", {}).get("model"),
        plan=plan,
        nodes=nodes,
        state="proposed",
    )
    db.add(workflow)
    db.commit()
    db.refresh(workflow)
    return workflow


def get_workflow(db: Session, workflow_id: str) -> Workflow:
    workflow = db.get(Workflow, workflow_id)
    if workflow is None:
        raise not_found("Workflow", workflow_id)
    return workflow


def approve_workflow(db: Session, workflow: Workflow) -> Workflow:
    if workflow.state != "proposed":
        raise conflict("Workflow already reviewed or running", {"state": workflow.state})
    workflow.state = "approved"
    workflow.approved_at = datetime.datetime.now(datetime.timezone.utc)
    db.commit()
    db.refresh(workflow)
    return workflow


def reject_workflow(db: Session, workflow: Workflow) -> Workflow:
    if workflow.state != "proposed":
        raise conflict("Workflow already reviewed or running", {"state": workflow.state})
    workflow.state = "rejected"
    workflow.finished_at = datetime.datetime.now(datetime.timezone.utc)
    db.commit()
    db.refresh(workflow)
    return workflow


def execute_workflow(db: Session, workflow: Workflow, settings: Settings) -> Workflow:
    if workflow.state != "approved":
        raise conflict("Workflow must be approved before execution", {"state": workflow.state})
    workflow.state = "executing"
    workflow.executed_at = datetime.datetime.now(datetime.timezone.utc)
    db.commit()
    advance_workflow(db, workflow, settings)
    db.refresh(workflow)
    return workflow


def _resolve_input(workflow: Workflow, reference: str) -> str | None:
    if reference == "source":
        return workflow.plan.get("source_asset_id")
    if reference.startswith("@"):
        try:
            node_id, index = reference[1:].split(".")
            outputs = workflow.nodes.get(node_id, {}).get("outputs", [])
            return outputs[int(index)] if outputs else None
        except (ValueError, IndexError):
            return None
    return None


def _create_node_job(db: Session, workflow: Workflow, node: dict) -> Job:
    params: dict[str, Any] = dict(node.get("params", {}))
    primary: str | None = None
    extra: dict[str, str] = {}
    for name, reference in node.get("inputs", {}).items():
        asset_id = _resolve_input(workflow, reference)
        if asset_id is None:
            raise conflict(
                "Workflow input could not be resolved",
                {"node": node["id"], "input": name, "reference": reference},
            )
        if name == "asset":
            primary = asset_id
        else:
            extra[name] = asset_id
    if primary:
        params["asset_id"] = primary
    if extra:
        params["extra_inputs"] = extra
    job = Job(
        project_id=workflow.project_id,
        asset_id=primary,
        workflow_id=workflow.id,
        node_id=node["id"],
        kind=node["op"],
        state="queued",
        params=params,
    )
    db.add(job)
    db.flush()
    append_event(db, job, "queued", f"node {node['id']} queued")
    nodes = dict(workflow.nodes)
    nodes[node["id"]] = {"state": "running", "job_id": job.id, "outputs": []}
    workflow.nodes = nodes
    return job


def _validate_job(db: Session, workflow: Workflow) -> Job | None:
    entry = workflow.nodes.get("validate", {})
    job_id = entry.get("job_id")
    return db.get(Job, job_id) if job_id else None


def _collect_deliverables(db: Session, workflow: Workflow, settings: Settings | None = None) -> dict:
    nodes = workflow.nodes
    plan_ids = [node["id"] for node in workflow.plan.get("nodes", [])]
    outputs = {node_id: nodes.get(node_id, {}).get("outputs", []) for node_id in plan_ids}
    validate_job = _validate_job(db, workflow)

    def pick(node_id: str, index: int) -> str | None:
        values = outputs.get(node_id) or []
        return values[index] if len(values) > index else None

    render_job = db.get(Job, nodes.get("render_narrated", {}).get("job_id")) if nodes.get("render_narrated", {}).get("job_id") else None
    render_meta = (render_job.result or {}) if render_job is not None else {}
    ledger = {"nodes": {}, "total_seconds": 0.0, "estimated_cost_usd": None}
    for node_id in plan_ids:
        entry_job_id = nodes.get(node_id, {}).get("job_id")
        node_job = db.get(Job, entry_job_id) if entry_job_id else None
        seconds = (node_job.result or {}).get("runtime_seconds") if node_job is not None else None
        if isinstance(seconds, (int, float)) and seconds > 0:
            ledger["nodes"][node_id] = round(seconds, 3)
            ledger["total_seconds"] = round(ledger["total_seconds"] + seconds, 3)
    if settings is not None and ledger["total_seconds"] > 0:
        ledger["estimated_cost_usd"] = round(
            ledger["total_seconds"] / 3600.0 * float(settings.cpu_cost_usd_per_hour), 4)
    return {
        "ledger": ledger,
        "video_asset_id": pick("concat", 0),
        "srt_asset_id": pick("render_narrated", 1) or pick("transcribe", 0),
        "raw_transcript_asset_id": pick("transcribe", 1),
        "captions_scenes_asset_id": pick("render_narrated", 2),
        "validation_asset_id": pick("validate", 0),
        "validation": validate_job.result if validate_job is not None else None,
        "captions": render_meta.get("captions"),
        "scenes": render_meta.get("scenes"),
        "timing_method": render_meta.get("timing_method"),
        "jobs": {node_id: {"job_id": nodes.get(node_id, {}).get("job_id"),
                           "state": nodes.get(node_id, {}).get("state")} for node_id in plan_ids},
    }


def advance_workflow(db: Session, workflow: Workflow, settings: Settings) -> None:
    """Create jobs for ready nodes and finalize the workflow when possible."""
    if workflow.state not in ("approved", "executing"):
        return
    plan_nodes = workflow.plan.get("nodes", [])
    nodes = dict(workflow.nodes)
    for node in plan_nodes:
        entry = dict(nodes.get(node["id"], {"state": "pending", "job_id": None, "outputs": []}))
        if entry.get("state") != "pending":
            continue
        dependencies = node.get("depends_on", [])
        if all(nodes.get(dep, {}).get("state") == "completed" for dep in dependencies):
            _create_node_job(db, workflow, node)
            nodes = dict(workflow.nodes)

    states = {node_id: nodes.get(node_id, {}).get("state") for node_id in nodes}
    if any(state in ("failed", "cancelled") for state in states.values()):
        workflow.state = "failed" if "failed" in states.values() else "cancelled"
        workflow.error_code = "node_failed"
        workflow.error_message = "One or more workflow nodes failed or were cancelled"
        workflow.finished_at = datetime.datetime.now(datetime.timezone.utc)
        db.commit()
        return
    if plan_nodes and all(states.get(node["id"]) == "completed" for node in plan_nodes):
        validate_job = _validate_job(db, workflow)
        if validate_job is None or validate_job.result.get("valid") is not True:
            workflow.state = "failed"
            workflow.error_code = "validation_failed"
            workflow.error_message = "Final output failed validation"
        else:
            workflow.state = "completed"
            workflow.result = _collect_deliverables(db, workflow, settings)
        workflow.finished_at = datetime.datetime.now(datetime.timezone.utc)
        db.commit()
        return
    db.commit()


def sync_workflow_for_job(db: Session, job: Job, settings: Settings) -> None:
    """Record a job outcome on its workflow node and advance the workflow."""
    if not job.workflow_id or not job.node_id:
        return
    workflow = db.get(Workflow, job.workflow_id)
    if workflow is None:
        return
    nodes = dict(workflow.nodes)
    entry = dict(nodes.get(job.node_id, {}))
    entry["state"] = job.state
    entry["job_id"] = job.id
    if job.state == "completed":
        outputs = db.scalars(
            select(JobOutput.asset_id).where(JobOutput.job_id == job.id).order_by(JobOutput.id)
        ).all()
        entry["outputs"] = list(outputs)
    nodes[job.node_id] = entry
    workflow.nodes = nodes
    db.flush()
    advance_workflow(db, workflow, settings)


def cancel_workflow(db: Session, workflow: Workflow, settings: Settings) -> Workflow:
    if workflow.state in ("completed", "failed", "cancelled", "rejected"):
        raise conflict("Workflow already finished", {"state": workflow.state})
    jobs = db.scalars(select(Job).where(Job.workflow_id == workflow.id)).all()
    for job in jobs:
        if job.state == "queued":
            transition(db, job, "cancelled", "workflow cancelled")
        elif job.state in ("preparing", "running", "validating"):
            cancel_registry.request(job.id)
    nodes = dict(workflow.nodes)
    for node_id, entry in list(nodes.items()):
        entry = dict(entry)
        if entry.get("state") == "pending":
            entry["state"] = "cancelled"
            nodes[node_id] = entry
    workflow.nodes = nodes
    workflow.state = "cancelled"
    workflow.finished_at = datetime.datetime.now(datetime.timezone.utc)
    db.commit()
    db.refresh(workflow)
    return workflow


def workflow_read(db: Session, workflow: Workflow) -> dict:
    nodes = dict(workflow.nodes)
    for entry in nodes.values():
        job_id = entry.get("job_id")
        if job_id:
            job = db.get(Job, job_id)
            if job is not None:
                entry["job_state"] = job.state
                entry["job_error_code"] = job.error_code
                entry["job_error_message"] = job.error_message
    return {
        "id": workflow.id,
        "project_id": workflow.project_id,
        "title": workflow.title,
        "prompt": workflow.prompt,
        "template": workflow.template,
        "source": workflow.source,
        "model": workflow.model,
        "plan": workflow.plan,
        "nodes": nodes,
        "state": workflow.state,
        "error_code": workflow.error_code,
        "error_message": workflow.error_message,
        "created_at": workflow.created_at,
        "approved_at": workflow.approved_at,
        "executed_at": workflow.executed_at,
        "finished_at": workflow.finished_at,
        "result": workflow.result,
    }


__all__ = [
    "WORKFLOW_STATES", "advance_workflow", "approve_workflow", "cancel_workflow",
    "create_workflow", "execute_workflow", "get_workflow", "reject_workflow",
    "sync_workflow_for_job", "workflow_read",
]
