import os
import socket
import threading
import time
from typing import Any, Callable

from app.core.logging import LOGGER as logger
from app.db.session import SessionLocal
from app.core.time import utc_now
from app.services.job_service import (
    claim_next_job,
    complete_job,
    execute_job,
    fail_job,
    renew_job_lease,
    update_worker_heartbeat,
)


def parse_worker_task_types(value: str | None) -> set[str] | None:
    task_types = {item.strip() for item in (value or "").split(",") if item.strip()}
    return task_types or None


def maintain_job_lease(
    stop_event: Any,
    *,
    worker_id: str,
    job_id: int,
    started_at,
    lease_seconds: int = 600,
    renewal_interval_seconds: float = 5.0,
    session_factory: Callable = SessionLocal,
) -> None:
    while not stop_event.wait(renewal_interval_seconds):
        try:
            with session_factory() as db:
                update_worker_heartbeat(db, worker_id, started_at=started_at)
                if not renew_job_lease(db, job_id, lease_seconds=lease_seconds):
                    return
        except Exception:
            logger.exception(f"Failed to renew background job lease id={job_id}")


def run_worker(poll_seconds: float = 1.0) -> None:
    worker_id = f"{socket.gethostname()}:{os.getpid()}"
    allowed_task_types = parse_worker_task_types(os.getenv("WORKER_TASK_TYPES"))
    started_at = utc_now()
    lease_seconds = int(os.getenv("WORKER_JOB_LEASE_SECONDS", "600"))
    renewal_interval_seconds = float(os.getenv("WORKER_LEASE_RENEW_INTERVAL_SECONDS", "5"))
    last_heartbeat = 0.0
    task_scope = ",".join(sorted(allowed_task_types)) if allowed_task_types else "all"
    logger.info(f"Background job worker started id={worker_id} task_types={task_scope}")
    while True:
        with SessionLocal() as db:
            if time.monotonic() - last_heartbeat >= 5:
                update_worker_heartbeat(db, worker_id, started_at=started_at)
                last_heartbeat = time.monotonic()
            job = claim_next_job(
                db,
                lease_seconds=lease_seconds,
                allowed_task_types=allowed_task_types,
            )
            if not job:
                time.sleep(poll_seconds)
                continue
            stop_lease_renewal = threading.Event()
            lease_thread = threading.Thread(
                target=maintain_job_lease,
                kwargs={
                    "stop_event": stop_lease_renewal,
                    "worker_id": worker_id,
                    "job_id": job.id,
                    "started_at": started_at,
                    "lease_seconds": lease_seconds,
                    "renewal_interval_seconds": renewal_interval_seconds,
                },
                name=f"job-lease-{job.id}",
                daemon=True,
            )
            lease_thread.start()
            caught_error = None
            try:
                execute_job(db, job)
            except Exception as exc:
                logger.exception(f"Background job failed id={job.id} type={job.task_type}")
                caught_error = exc
            finally:
                stop_lease_renewal.set()
                lease_thread.join(timeout=renewal_interval_seconds + 1)

            if caught_error is None:
                complete_job(db, job.id)
            else:
                db.rollback()
                fail_job(db, job, caught_error)


if __name__ == "__main__":
    run_worker()
