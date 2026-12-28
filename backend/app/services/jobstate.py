"""Job state transitions and the append-only job event log.

Every state change of a job goes through transition()/fail() so the event log
(SSE) and the timestamps stay consistent. Terminal states never transition.
"""

from __future__ import annotations

import datetime

from sqlalchemy.orm import Session

from ..core.errors import conflict
from ..db.models import Job, JobEvent

TERMINAL_STATES = {"completed", "failed", "cancelled"}

ALLOWED_TRANSITIONS: dict[str, set[str]] = {
    "queued": {"preparing", "cancelled"},
    "preparing": {"running", "cancelled", "failed"},
    "running": {"validating", "cancelled", "failed"},
    "validating": {"completed", "cancelled", "failed"},
}


def append_event(db: Session, job: Job, state: str, message: str | None = None) -> None:
    db.add(JobEvent(job_id=job.id, state=state, message=message))
    db.flush()


def transition(db: Session, job: Job, state: str, message: str | None = None) -> Job:
    """Move a job to a new state and append an event.

    Re-entering the current state is tolerated (idempotent claims). Illegal
    moves raise a 409 so callers cannot silently corrupt the lifecycle.
    """
    if job.state == state:
        append_event(db, job, state, message)
        db.flush()
        return job
    if job.state in TERMINAL_STATES or state not in ALLOWED_TRANSITIONS.get(job.state, set()):
        raise conflict(
            f"Illegal job state transition: {job.state} -> {state}",
            {"job_id": job.id, "from": job.state, "to": state},
        )
    now = datetime.datetime.now(datetime.timezone.utc)
    if state == "running" and job.started_at is None:
        job.started_at = now
    if state in TERMINAL_STATES:
        job.finished_at = now
    job.state = state
    append_event(db, job, state, message)
    db.flush()
    return job


def fail(db: Session, job: Job, code: str, message: str, details: dict | None = None) -> Job:
    """Mark a job failed with a structured error; terminal, never raised past caller."""
    if job.state in TERMINAL_STATES:
        return job
    job.error_code = code
    job.error_message = message
    if details:
        existing = dict(job.result or {})
        existing.setdefault("error_details", details)
        job.result = existing
    return transition(db, job, "failed", f"{code}: {message}")


__all__ = ["TERMINAL_STATES", "append_event", "fail", "transition"]
