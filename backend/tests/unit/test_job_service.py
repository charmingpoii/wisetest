from datetime import timedelta

from app.core.time import utc_now
from app.db.models import BackgroundJob, Document, TestCaseGenerationRun, TestCaseOutline, UITestExecutionTask, UITestScenario
from app.services.job_service import (
    cancel_testcase_generation,
    claim_next_job,
    complete_job,
    enqueue_job,
    fail_job,
    renew_job_lease,
    reconcile_pending_document_jobs,
    update_worker_heartbeat,
)
from app.db.models import WorkerHeartbeat


def test_job_can_be_claimed_and_retried(db_session):
    job = enqueue_job(db_session, "document.index", {"document_id": 123}, max_attempts=2, run_inline=False)

    claimed = claim_next_job(db_session)
    assert claimed.id == job.id
    assert claimed.status == "running"
    assert claimed.attempts == 1

    fail_job(db_session, claimed, RuntimeError("temporary"))
    db_session.refresh(claimed)
    assert claimed.status == "pending"
    assert claimed.last_error == "temporary"


def test_worker_claims_only_allowed_task_types_in_fifo_order(db_session):
    testcase_job = enqueue_job(
        db_session,
        "testcase.agentic",
        {"outline_id": 1},
        run_inline=False,
    )
    first_document_job = enqueue_job(
        db_session,
        "document.index",
        {"document_id": 1},
        run_inline=False,
    )
    enqueue_job(
        db_session,
        "document.index",
        {"document_id": 2},
        run_inline=False,
    )

    claimed = claim_next_job(db_session, allowed_task_types={"document.index"})

    assert claimed.id == first_document_job.id
    assert testcase_job.status == "pending"
    assert testcase_job.attempts == 0


def test_terminal_job_failure_updates_domain_status(db_session):
    document = Document(
        filename="doc.txt",
        original_name="doc.txt",
        file_path="/managed/doc.txt",
        file_type=".txt",
        file_size=1,
        status="processing",
    )
    db_session.add(document)
    db_session.commit()
    job = enqueue_job(
        db_session,
        "document.index",
        {"document_id": document.id},
        max_attempts=1,
        run_inline=False,
    )
    claimed = claim_next_job(db_session)

    fail_job(db_session, claimed, RuntimeError("permanent"))
    db_session.refresh(document)

    assert claimed.status == "failed"
    assert document.status == "failed"


def test_terminal_wiki_failure_does_not_change_index_status(db_session):
    document = Document(
        filename="wiki.txt",
        original_name="wiki.txt",
        file_path="/managed/wiki.txt",
        file_type=".txt",
        file_size=1,
        status="completed",
        wiki_status="processing",
    )
    db_session.add(document)
    db_session.commit()
    job = enqueue_job(
        db_session,
        "document.wiki",
        {"document_id": document.id},
        max_attempts=1,
        run_inline=False,
    )
    claimed = claim_next_job(db_session)

    fail_job(db_session, claimed, RuntimeError("wiki failed"))
    db_session.refresh(document)

    assert document.status == "completed"
    assert document.wiki_status == "failed"
    assert document.wiki_error_message == "wiki failed"


def test_notification_failure_does_not_change_ui_test_result(db_session):
    scenario = UITestScenario(
        name="notification isolation",
        url="http://localhost:3000",
        scenario_description="verify page",
        status="approved",
    )
    db_session.add(scenario)
    db_session.flush()
    task = UITestExecutionTask(
        scenario_id=scenario.id,
        name="completed task",
        case_version_ids=[],
        status="passed",
        notification_status="pending",
    )
    db_session.add(task)
    db_session.commit()
    enqueue_job(
        db_session,
        "ui_test.notify",
        {"task_id": task.id},
        max_attempts=1,
        run_inline=False,
    )
    claimed = claim_next_job(db_session)

    fail_job(db_session, claimed, RuntimeError("SMTP unavailable"))
    db_session.refresh(task)

    assert task.status == "passed"
    assert task.notification_status == "failed"


def test_expired_final_lease_is_reaped(db_session):
    document = Document(
        filename="lease.txt",
        original_name="lease.txt",
        file_path="/managed/lease.txt",
        file_type=".txt",
        file_size=1,
        status="processing",
    )
    db_session.add(document)
    db_session.commit()
    job = enqueue_job(
        db_session,
        "document.index",
        {"document_id": document.id},
        max_attempts=1,
        run_inline=False,
    )
    job.status = "running"
    job.attempts = 1
    job.lease_until = utc_now() - timedelta(seconds=1)
    db_session.commit()

    assert claim_next_job(db_session) is None
    db_session.refresh(job)
    db_session.refresh(document)
    assert job.status == "failed"
    assert document.status == "failed"


def test_active_jobs_are_deduplicated(db_session):
    first = enqueue_job(
        db_session,
        "document.index",
        {"document_id": 1},
        dedupe_key="document.index:1",
        run_inline=False,
    )
    second = enqueue_job(
        db_session,
        "document.index",
        {"document_id": 1},
        dedupe_key="document.index:1",
        run_inline=False,
    )

    assert first.id == second.id


def test_worker_heartbeat_is_updated(db_session):
    update_worker_heartbeat(db_session, "worker:test")
    first_seen = db_session.query(WorkerHeartbeat).filter_by(worker_id="worker:test").one().last_seen_at

    update_worker_heartbeat(db_session, "worker:test")
    heartbeat = db_session.query(WorkerHeartbeat).filter_by(worker_id="worker:test").one()

    assert heartbeat.last_seen_at >= first_seen


def test_running_job_lease_can_be_renewed(db_session):
    job = enqueue_job(
        db_session,
        "document.index",
        {"document_id": 123},
        run_inline=False,
    )
    claimed = claim_next_job(db_session, lease_seconds=1)
    original_lease = claimed.lease_until

    assert renew_job_lease(db_session, claimed.id, lease_seconds=60)
    db_session.refresh(claimed)

    assert claimed.status == "running"
    assert claimed.lease_until > original_lease


def test_pending_document_reconciliation_creates_one_active_index_job(db_session):
    document = Document(
        filename="legacy.txt",
        original_name="legacy.txt",
        file_path="/managed/legacy.txt",
        file_type=".txt",
        file_size=1,
        status="completed",
        parse_status="pending",
        index_status="pending",
    )
    db_session.add(document)
    db_session.commit()

    assert reconcile_pending_document_jobs(db_session) == 1
    assert reconcile_pending_document_jobs(db_session) == 0
    jobs = db_session.query(BackgroundJob).filter(
        BackgroundJob.task_type == "document.index",
        BackgroundJob.payload["document_id"].as_integer() == document.id,
        BackgroundJob.status == "pending",
    ).all()
    assert len(jobs) == 1


def test_cancelled_testcase_job_cannot_be_completed_or_retried(db_session):
    outline = TestCaseOutline(
        title="cancel generation",
        status="generating",
        scenes=[{"scene": "login"}],
    )
    db_session.add(outline)
    db_session.flush()
    run = TestCaseGenerationRun(outline_id=outline.id, status="generating")
    db_session.add(run)
    db_session.flush()
    job = BackgroundJob(
        task_type="testcase.agentic",
        payload={"outline_id": outline.id, "run_id": run.id},
        status="running",
        attempts=1,
        max_attempts=3,
    )
    db_session.add(job)
    db_session.commit()

    assert cancel_testcase_generation(db_session, run.id) is True
    complete_job(db_session, job.id)
    fail_job(db_session, job, RuntimeError("late failure"))

    db_session.expire_all()
    assert db_session.get(BackgroundJob, job.id).status == "cancelled"
    assert db_session.get(TestCaseGenerationRun, run.id).status == "cancelled"
    assert db_session.get(TestCaseOutline, outline.id).status == "cancelled"
