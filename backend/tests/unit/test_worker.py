from contextlib import nullcontext

from app.services.job_service import claim_next_job, enqueue_job
from app.worker import maintain_job_lease, parse_worker_task_types


def test_worker_task_types_are_parsed_and_deduplicated():
    assert parse_worker_task_types(" document.index,document.wiki,document.index ") == {
        "document.index",
        "document.wiki",
    }
    assert parse_worker_task_types("") is None
    assert parse_worker_task_types(None) is None


def test_worker_renews_the_active_job_lease(db_session):
    job = enqueue_job(
        db_session,
        "testcase.agentic",
        {"outline_id": 1},
        run_inline=False,
    )
    claimed = claim_next_job(db_session, lease_seconds=1)
    original_lease = claimed.lease_until

    class StopAfterOneRenewal:
        calls = 0

        def wait(self, _interval):
            self.calls += 1
            return self.calls > 1

    maintain_job_lease(
        StopAfterOneRenewal(),
        worker_id="worker:test",
        job_id=claimed.id,
        started_at=None,
        lease_seconds=60,
        session_factory=lambda: nullcontext(db_session),
    )
    db_session.refresh(claimed)

    assert claimed.lease_until > original_lease
