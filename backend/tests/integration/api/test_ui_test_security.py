from datetime import timedelta
from pathlib import Path
from urllib.parse import urlsplit


def _task(db_session, settings):
    from app.db.models import UITestExecutionTask, UITestScenario

    scenario = UITestScenario(
        name="signed links",
        url="http://localhost:3000",
        scenario_description="verify report",
        environment={},
        recipients=[],
    )
    db_session.add(scenario)
    db_session.flush()
    task = UITestExecutionTask(
        scenario_id=scenario.id,
        name="signed task",
        case_version_ids=[],
        status="passed",
        runner_config={},
        aggregate={},
    )
    db_session.add(task)
    db_session.flush()
    return task


def test_signed_report_and_artifact_links_work_without_login_and_reject_tampering(client, db_session, monkeypatch):
    from app.core.config import settings
    from app.db.models import UITestArtifact
    from app.services.ui_test_service import signed_artifact_url, signed_report_url
    from app.core.time import utc_now

    monkeypatch.setattr(settings, "UI_TEST_PUBLIC_BASE_URL", "http://testserver")
    task = _task(db_session, settings)
    root = Path(settings.UPLOAD_DIR) / "ui-tests" / f"task-{task.id}"
    root.mkdir(parents=True, exist_ok=True)
    screenshot = root / "actual.png"
    report = root / "report.html"
    screenshot.write_bytes(b"png")
    report.write_text("<html>report</html>", encoding="utf-8")
    expires_at = utc_now() + timedelta(days=2)
    db_session.add_all([
        UITestArtifact(task_id=task.id, artifact_type="screenshot", path=f"ui-tests/task-{task.id}/actual.png", expires_at=expires_at),
        UITestArtifact(task_id=task.id, artifact_type="report", path=f"ui-tests/task-{task.id}/report.html", expires_at=expires_at),
    ])
    db_session.commit()

    artifact_url = urlsplit(signed_artifact_url(task, "actual.png", expires_at))
    response = client.get(f"{artifact_url.path}?{artifact_url.query}")
    assert response.status_code == 200
    assert response.content == b"png"

    report_url = urlsplit(signed_report_url(task, expires_at))
    response = client.get(f"{report_url.path}?{report_url.query}")
    assert response.status_code == 200
    assert "report" in response.text

    tampered = client.get(f"{artifact_url.path.replace('actual.png', 'other.png')}?{artifact_url.query}")
    assert tampered.status_code == 403
    expired = urlsplit(signed_artifact_url(task, "actual.png", utc_now() - timedelta(seconds=1)))
    assert client.get(f"{expired.path}?{expired.query}").status_code == 403


def test_expired_artifact_cleanup_preserves_approved_baseline(db_session):
    from app.core.config import settings
    from app.core.time import utc_now
    from app.db.models import UITestArtifact, UITestBaseline, UITestCase, UITestCaseVersion, UITestCheckpoint, UITestScenario
    from app.services.ui_test_service import cleanup_expired_artifacts

    scenario = UITestScenario(
        name="cleanup",
        url="http://localhost:3000",
        scenario_description="cleanup",
        environment={},
        recipients=[],
    )
    db_session.add(scenario)
    db_session.flush()
    case = UITestCase(scenario_id=scenario.id, title="cleanup case", description="cleanup", ordinal=0)
    db_session.add(case)
    db_session.flush()
    version = UITestCaseVersion(
        case_id=case.id,
        version_number=1,
        manifest={},
        source_code="",
        validation_results={},
        status="approved",
    )
    db_session.add(version)
    db_session.flush()
    checkpoint = UITestCheckpoint(case_version_id=version.id, name="baseline", step_index=0, assertion_type="screenshot", mask={}, wait_strategy={})
    db_session.add(checkpoint)
    db_session.flush()
    baseline_path = "ui-tests/baselines/keep.png"
    db_session.add(UITestBaseline(case_version_id=version.id, checkpoint_id=checkpoint.id, artifact_path=baseline_path, status="approved"))
    task = _task(db_session, settings)
    root = Path(settings.UPLOAD_DIR) / "ui-tests" / f"task-{task.id}"
    root.mkdir(parents=True, exist_ok=True)
    expired_path = root / "old.png"
    keep_path = Path(settings.UPLOAD_DIR) / baseline_path
    expired_path.write_bytes(b"old")
    keep_path.parent.mkdir(parents=True, exist_ok=True)
    keep_path.write_bytes(b"baseline")
    old_time = utc_now() - timedelta(days=1)
    db_session.add_all([
        UITestArtifact(task_id=task.id, artifact_type="screenshot", path=f"ui-tests/task-{task.id}/old.png", expires_at=old_time),
        UITestArtifact(task_id=task.id, artifact_type="screenshot", path=baseline_path, expires_at=old_time),
    ])
    db_session.commit()

    assert cleanup_expired_artifacts(db_session) == 1
    assert not expired_path.exists()
    assert keep_path.exists()
    preserved = db_session.query(UITestArtifact).filter(UITestArtifact.path == baseline_path).one()
    assert preserved.expires_at is None


def test_artifact_cleanup_applies_shorter_retention_to_existing_tasks(db_session, monkeypatch):
    from app.core.config import settings
    from app.core.time import utc_now
    from app.db.models import UITestArtifact
    from app.services.ui_test_service import cleanup_expired_artifacts

    monkeypatch.setattr(settings, "UI_TEST_ARTIFACT_RETENTION_DAYS", 7)
    monkeypatch.setattr(settings, "UI_TEST_FAILURE_ARTIFACT_RETENTION_DAYS", 14)
    task = _task(db_session, settings)
    task.status = "failed"
    task.finished_at = utc_now() - timedelta(days=15)
    root = Path(settings.UPLOAD_DIR) / "ui-tests" / f"task-{task.id}"
    root.mkdir(parents=True, exist_ok=True)
    artifact_path = root / "old-report.html"
    artifact_path.write_text("old report", encoding="utf-8")
    artifact = UITestArtifact(
        task_id=task.id,
        artifact_type="report",
        path=f"ui-tests/task-{task.id}/old-report.html",
        expires_at=utc_now() + timedelta(days=75),
    )
    db_session.add(artifact)
    db_session.commit()

    assert cleanup_expired_artifacts(db_session) == 1
    assert not artifact_path.exists()
    assert db_session.query(UITestArtifact).filter_by(id=artifact.id).first() is None
