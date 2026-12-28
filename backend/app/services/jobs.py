"""Job lifecycle runner and queue operations.

The runner validates inputs, executes an engine adapter (no shell), validates
every media output with ffprobe BEFORE registering it, and only then marks the
job completed. Job directories are unique per job and removed afterwards.
Workflow progress is synchronized after every terminal job outcome.
"""

from __future__ import annotations

import datetime
import logging
import shutil
import time
from pathlib import Path
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from ..core.config import Settings
from ..db.models import Asset, Job, JobOutput
from ..engines.base import AdapterError, JobCancelled
from ..engines.registry import adapter_for
from .cancellation import cancel_registry
from .jobstate import TERMINAL_STATES, append_event, fail, transition
from .storage import ObjectStorage, build_storage

log = logging.getLogger("mediaforge.jobs")


def _sync_workflow(job_id: str, settings: Settings) -> None:
    from ..db.session import get_session_factory
    from .workflows import sync_workflow_for_job

    db = get_session_factory()()
    try:
        job = db.get(Job, job_id)
        if job is not None and job.workflow_id:
            sync_workflow_for_job(db, job, settings)
    except Exception:  # noqa: BLE001
        log.exception("workflow sync failed", extra={"job_id": job_id})
        db.rollback()
    finally:
        db.close()


def execute_job(job_id: str, settings: Settings) -> None:
    from ..db.session import get_session_factory

    db: Session = get_session_factory()()
    workdir: Path | None = None
    try:
        job = db.get(Job, job_id)
        if job is None:
            return
        if job.state == "cancelled":
            return

        adapter = adapter_for(job.kind, settings)
        if adapter is None:
            fail(db, job, "unsupported_operation", f"No adapter registered for {job.kind}")
            db.commit()
            return

        cancel_event = cancel_registry.register(job_id)
        started_monotonic = time.monotonic()
        params = dict(job.params or {})
        delay_ms = int(params.get("delay_ms") or 0)
        if not 0 <= delay_ms <= 10_000:
            fail(db, job, "invalid_params", "delay_ms must be between 0 and 10000")
            db.commit()
            return

        transition(db, job, "preparing", "validating inputs and parameters")
        db.commit()

        if delay_ms:
            time.sleep(delay_ms / 1000)
        if cancel_event.is_set() or job.state == "cancelled":
            transition(db, job, "cancelled", "cancelled before execution")
            db.commit()
            return

        asset = db.get(Asset, job.asset_id) if job.asset_id else None
        errors = adapter.validate(job.kind, params)
        if errors:
            fail(db, job, "invalid_params", "Invalid job parameters", errors)
            db.commit()
            return

        storage = build_storage(settings)
        input_path = storage.path_for(asset.storage_key) if asset is not None else None
        if job.kind in ("probe", "extract_audio", "validate", "auto_silence_cut", "manim_render") and input_path is None:
            fail(db, job, "input_missing", "Input asset not found")
            db.commit()
            return

        extra_paths: dict[str, Path] = {}
        for name, asset_id in (params.get("extra_inputs") or {}).items():
            extra_asset = db.get(Asset, asset_id)
            if extra_asset is None:
                fail(db, job, "input_missing", f"Extra input not found: {name}")
                db.commit()
                return
            extra_paths[name] = storage.path_for(extra_asset.storage_key)

        workdir = Path(settings.storage_root) / "jobs" / job.id
        workdir.mkdir(parents=True, exist_ok=True)
        started_monotonic = time.monotonic()

        transition(db, job, "running", f"{job.kind} started")
        db.commit()
        log.info("job started", extra={"job_id": job.id, "operation": job.kind})

        try:
            result = adapter.run(
                job.kind, params, input_path, workdir, cancel_event, log.info, extra_paths
            )
        except JobCancelled:
            transition(db, job, "cancelled", "operation cancelled")
            db.commit()
            return
        except AdapterError as exc:
            job.result = {"stderr_tail": exc.stderr_tail}
            fail(db, job, exc.code, exc.message)
            db.commit()
            return

        transition(db, job, "validating", "validating outputs with ffprobe")
        db.commit()

        outputs_meta: list[dict[str, Any]] = []
        output_stem = Path(asset.original_name).stem if asset is not None else "media"
        for out in result.outputs:
            metadata: dict[str, Any] = {}
            if out.kind in ("audio", "video"):
                try:
                    metadata = adapter.probe(out.path)
                except Exception as exc:  # noqa: BLE001
                    fail(db, job, "validation_failed",
                         "Output failed ffprobe validation",
                         {"file": out.path.name, "error": str(exc)[:300]})
                    db.commit()
                    return
            stored = storage.save_file(out.path, out.suffix)
            asset_out = Asset(
                project_id=job.project_id,
                original_name=f"{output_stem}-{out.label}{out.suffix}",
                storage_key=stored.key,
                content_type=out.content_type,
                size_bytes=stored.size_bytes,
                checksum_sha256=stored.sha256,
                kind=out.kind,
                role="output",
                status="validated",
                metadata_json=metadata,
            )
            db.add(asset_out)
            db.flush()
            db.add(JobOutput(job_id=job.id, asset_id=asset_out.id, label=out.label))
            outputs_meta.append({
                "asset_id": asset_out.id, "label": out.label,
                "size_bytes": stored.size_bytes, "metadata": metadata,
            })

        if result.metadata.get("valid") is False:
            fail(db, job, "validation_failed", "Engine reported an invalid artifact")
            db.commit()
            return

        # O3: every node records its measured wall-clock time; the workflow
        # ledger aggregates these real numbers (never estimates).
        runtime_seconds = round(time.monotonic() - started_monotonic, 3)
        job.result = {**(result.metadata or {}), "outputs": outputs_meta,
                      "runtime_seconds": runtime_seconds}
        transition(db, job, "completed", f"{job.kind} completed")
        db.commit()
        log.info("job completed", extra={"job_id": job.id, "operation": job.kind})

    except Exception as exc:  # noqa: BLE001
        log.exception("job execution error", extra={"job_id": job_id})
        try:
            db.rollback()
            job = db.get(Job, job_id)
            if job is not None and job.state not in TERMINAL_STATES:
                fail(db, job, "internal_error", str(exc)[:500])
                db.commit()
        except Exception:  # noqa: BLE001
            db.rollback()
    finally:
        cancel_registry.unregister(job_id)
        if workdir is not None:
            shutil.rmtree(workdir, ignore_errors=True)
        db.close()
        _sync_workflow(job_id, settings)


def claim_next_job(db: Session, worker_id: str) -> Job | None:
    """Atomically claim the oldest queued job.

    Uses a conditional UPDATE (WHERE state='queued') instead of SELECT ... FOR
    UPDATE: SQLite ignores FOR UPDATE, which allowed two workers to claim the same
    job. The conditional update is atomic on both SQLite and PostgreSQL.
    """
    from sqlalchemy import update

    candidate_id = db.scalar(
        select(Job.id).where(Job.state == "queued").order_by(Job.created_at).limit(1)
    )
    if candidate_id is None:
        return None
    result = db.execute(
        update(Job)
        .where(Job.id == candidate_id, Job.state == "queued")
        .values(state="preparing", worker_id=worker_id,
                claimed_at=datetime.datetime.now(datetime.timezone.utc))
    )
    db.commit()
    if result.rowcount != 1:
        return None
    job = db.get(Job, candidate_id)
    append_event(db, job, "preparing", f"claimed by {worker_id}")
    db.commit()
    db.refresh(job)
    return job


def recover_stale_jobs(db: Session, worker_id: str | None = None, stale_seconds: int = 600) -> int:
    """Requeue in-flight jobs: this worker's own jobs on restart, or any job
    whose claim is older than the stale timeout (crashed worker detection)."""
    cutoff = datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(seconds=stale_seconds)
    query = select(Job).where(Job.state.in_(("preparing", "running", "validating")))
    if worker_id:
        query = query.where(
            (Job.worker_id == worker_id) | (Job.claimed_at.is_(None)) | (Job.claimed_at <= cutoff)
        )
    jobs = db.scalars(query).all()
    for job in jobs:
        job.state = "queued"
        job.worker_id = None
        job.claimed_at = None
        append_event(db, job, "queued", "requeued after recovery")
    db.commit()
    return len(jobs)


__all__ = ["claim_next_job", "execute_job", "recover_stale_jobs", "TERMINAL_STATES"]
