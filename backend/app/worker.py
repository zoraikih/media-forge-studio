"""Independent worker entry point: python -m app.worker [workers]

Claims queued jobs from the database (atomic conditional UPDATE) and executes
them. Recoverable in-flight jobs are requeued on start. The worker never talks
HTTP and never trusts job parameters beyond the adapter allowlist.
"""

from __future__ import annotations

import logging
import signal
import sys
import time

from .core.config import get_settings
from .core.logging import configure_logging
from .db.session import configure_engine, get_session_factory
from .main import init_database
from .services.jobs import claim_next_job, execute_job, recover_stale_jobs

log = logging.getLogger("mediaforge.worker")
_stop = False


def _handle_signal(signum, _frame) -> None:
    global _stop
    _stop = True


def run(workers: int = 2) -> None:
    settings = get_settings()
    configure_logging(settings.log_level, settings.log_format)
    init_database(settings)
    configure_engine(settings.database_url)
    db = get_session_factory()()
    try:
        recovered = recover_stale_jobs(db, stale_seconds=settings.stale_job_seconds)
        if recovered:
            log.info("recovered stale jobs", extra={"operation": f"count={recovered}"})
    finally:
        db.close()

    signal.signal(signal.SIGTERM, _handle_signal)
    signal.signal(signal.SIGINT, _handle_signal)
    log.info("worker started", extra={"operation": f"workers={workers}"})

    threads = []
    for index in range(max(1, workers)):
        import threading

        thread = threading.Thread(target=_loop, args=(f"worker-{index + 1}", settings), daemon=True)
        thread.start()
        threads.append(thread)
    while any(thread.is_alive() for thread in threads):
        time.sleep(0.5)
    log.info("worker stopped")


def _loop(worker_id: str, settings) -> None:
    from .db.session import get_session_factory as _factory

    while not _stop:
        db = _factory()()
        try:
            job = claim_next_job(db, worker_id)
        finally:
            db.close()
        if job is None:
            time.sleep(0.5)
            continue
        execute_job(job.id, settings)


if __name__ == "__main__":
    workers = int(sys.argv[1]) if len(sys.argv) > 1 else 2
    run(workers)
