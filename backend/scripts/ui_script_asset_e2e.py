"""Run the production acceptance flow for an imported Playwright script."""

from __future__ import annotations

import argparse
import hashlib
import json
import secrets
import sys
import time
from datetime import UTC, datetime

import httpx

from app.core.security import get_password_hash
from app.db.models import Role, UITestArtifact, UITestScriptBuild, User
from app.db.session import SessionLocal


TERMINAL_TASK_STATUSES = {"passed", "failed", "infrastructure_error", "cancelled"}


class AcceptanceError(RuntimeError):
    pass


def emit(phase: str, **values) -> None:
    print(json.dumps({"phase": phase, **values}, ensure_ascii=True), flush=True)


class APIClient:
    def __init__(self, base_url: str) -> None:
        self.client = httpx.Client(base_url=base_url.rstrip("/"), timeout=30)

    def close(self) -> None:
        self.client.close()

    def json(self, method: str, path: str, **kwargs):
        response = self.client.request(method, path, **kwargs)
        if response.status_code >= 400:
            raise AcceptanceError(
                f"{method} {path} returned HTTP {response.status_code}: {response.text[-2000:]}"
            )
        payload = response.json()
        if payload.get("code") != 200:
            raise AcceptanceError(f"{method} {path} returned application error: {payload}")
        return payload.get("data")

    def login(self, username: str, password: str) -> None:
        data = self.json("POST", "/auth/login", json={"username": username, "password": password})
        self.client.headers["Authorization"] = f"Bearer {data['token']['access_token']}"


def create_temporary_user() -> tuple[int, str, str]:
    username = f"acceptance_{datetime.now(UTC).strftime('%Y%m%d_%H%M%S')}"
    password = secrets.token_urlsafe(32)
    with SessionLocal() as db:
        role = db.query(Role).filter(Role.name == "super_admin", Role.is_system.is_(True)).first()
        if not role:
            raise AcceptanceError("The system super_admin role is unavailable")
        user = User(
            username=username,
            full_name="Production acceptance",
            hashed_password=get_password_hash(password),
            role_id=role.id,
            is_active=True,
            is_superuser=True,
        )
        db.add(user)
        db.commit()
        db.refresh(user)
        return user.id, username, password


def deactivate_temporary_user(user_id: int) -> None:
    with SessionLocal() as db:
        user = db.get(User, user_id)
        if user:
            user.is_active = False
            user.hashed_password = get_password_hash(secrets.token_urlsafe(48))
            db.commit()


def wait_for_build(client: APIClient, asset_id: int, version_id: int, timeout: int):
    deadline = time.monotonic() + timeout
    last_status = None
    while time.monotonic() < deadline:
        asset = client.json("GET", f"/ui-test/script-assets/{asset_id}")
        version = next(item for item in asset["versions"] if item["id"] == version_id)
        if version["status"] != last_status:
            emit("build_status", asset_id=asset_id, version_id=version_id, status=version["status"])
            last_status = version["status"]
        if version["status"] == "review_pending":
            return version
        if version["status"] == "build_failed":
            with SessionLocal() as db:
                build = (
                    db.query(UITestScriptBuild)
                    .filter(UITestScriptBuild.script_version_id == version_id)
                    .order_by(UITestScriptBuild.id.desc())
                    .first()
                )
                hint = build.error_category if build else "unknown"
            raise AcceptanceError(f"Script build failed with category {hint}; inspect the redacted build log")
        time.sleep(2)
    raise AcceptanceError(f"Script build exceeded {timeout} seconds")


def wait_for_task(client: APIClient, asset_id: int, task_id: int, timeout: int):
    deadline = time.monotonic() + timeout
    last_status = None
    while time.monotonic() < deadline:
        task = client.json("GET", f"/ui-test/script-assets/{asset_id}/execution-tasks/{task_id}")
        if task["status"] != last_status:
            emit("execution_status", task_id=task_id, status=task["status"])
            last_status = task["status"]
        if task["status"] in TERMINAL_TASK_STATUSES and task.get("notification_status") != "pending":
            return task
        time.sleep(2)
    raise AcceptanceError(f"Script execution exceeded {timeout} seconds")


def artifact_relative_path(task_id: int, stored_path: str) -> str:
    prefix = f"ui-tests/task-{task_id}/"
    if not stored_path.startswith(prefix):
        raise AcceptanceError(f"Artifact is outside the task root: {stored_path}")
    return stored_path[len(prefix) :]


def verify_artifacts(client: APIClient, task_id: int, secret: str) -> list[dict]:
    with SessionLocal() as db:
        records = db.query(UITestArtifact).filter(UITestArtifact.task_id == task_id).all()
        metadata = [
            {
                "type": item.artifact_type,
                "path": item.path,
                "size": item.size,
                "sha256": item.sha256,
            }
            for item in records
        ]
    if not metadata:
        raise AcceptanceError("Execution completed without artifact records")
    verified = []
    secret_bytes = secret.encode("utf-8")
    for item in metadata:
        relative = artifact_relative_path(task_id, item["path"])
        response = client.client.get(f"/ui-test/execution-tasks/{task_id}/artifacts/{relative}")
        if response.status_code != 200 or not response.content:
            raise AcceptanceError(
                f"Artifact download failed for {relative}: HTTP {response.status_code}, bytes={len(response.content)}"
            )
        digest = hashlib.sha256(response.content).hexdigest()
        if digest != item["sha256"] or len(response.content) != item["size"]:
            raise AcceptanceError(f"Artifact integrity mismatch for {relative}")
        if secret_bytes in response.content:
            raise AcceptanceError(f"Environment secret leaked into artifact {relative}")
        verified.append({"type": item["type"], "bytes": len(response.content), "sha256": digest})
    return verified


def run(args) -> dict:
    user_id, username, password = create_temporary_user()
    client = APIClient(args.api_base)
    asset_id = environment_id = schedule_id = None
    secret = secrets.token_urlsafe(36)
    try:
        client.login(username, password)
        emit("authenticated", temporary_user_id=user_id)

        stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
        environment = client.json(
            "POST",
            "/ui-test/environments",
            json={
                "name": f"Acceptance environment {stamp}",
                "description": "Temporary production acceptance environment",
                "variables": {"BASE_URL": args.target_url},
                "secrets": {"ACCEPTANCE_TOKEN": secret},
                "remove_secrets": [],
                "allowed_hosts": [args.allowed_host],
            },
        )
        environment_id = environment["id"]
        serialized_environment = json.dumps(environment, sort_keys=True)
        if secret in serialized_environment or environment.get("secret_names") != ["ACCEPTANCE_TOKEN"]:
            raise AcceptanceError("Environment API exposed a secret or lost its secret-name metadata")
        with SessionLocal() as db:
            from app.db.models import UITestEnvironmentProfile

            stored = db.get(UITestEnvironmentProfile, environment_id)
            if not stored or not stored.secret_variables_encrypted or secret in stored.secret_variables_encrypted:
                raise AcceptanceError("Environment secret was not encrypted at rest")
        emit("environment_verified", environment_id=environment_id, revision=environment["revision"])

        source = """import { test, expect } from '@playwright/test';

test('production acceptance', async ({ page, context }) => {
  const blockedPage = await context.newPage();
  let blocked = false;
  try {
    await blockedPage.goto('https://www.iana.org/', { waitUntil: 'domcontentloaded', timeout: 15000 });
  } catch {
    blocked = true;
  }
  await blockedPage.close();
  expect(blocked).toBeTruthy();
  await page.goto(process.env.BASE_URL || 'https://example.com/', { waitUntil: 'domcontentloaded' });
  await expect(page).toHaveTitle(/Example Domain/);
  await expect(page.getByRole('heading', { name: 'Example Domain' })).toBeVisible();
});
"""
        imported = client.json(
            "POST",
            "/ui-test/script-assets/import",
            data={"name": f"Acceptance script {stamp}", "entrypoint": "acceptance.spec.ts"},
            files={"file": ("acceptance.spec.ts", source.encode("utf-8"), "text/plain")},
        )
        asset_id = imported["id"]
        version = imported["versions"][-1]
        version_id = version["id"]
        if version["source_type"] != "single_spec" or version["entrypoint"] != "acceptance.spec.ts":
            raise AcceptanceError("Imported script metadata is incorrect")
        emit("script_imported", asset_id=asset_id, version_id=version_id)

        queued = client.json("POST", f"/ui-test/script-assets/{asset_id}/versions/{version_id}/build")
        emit("build_queued", job_id=queued["job_id"])
        built = wait_for_build(client, asset_id, version_id, args.build_timeout)
        if built.get("validation_results", {}).get("build") != "passed":
            raise AcceptanceError("Build reached review_pending without passed validation metadata")

        approved = client.json(
            "POST",
            f"/ui-test/script-assets/{asset_id}/versions/{version_id}/approval",
            json={"decision": "approved"},
        )
        if approved["status"] != "approved":
            raise AcceptanceError("Script approval was not persisted")
        emit("script_approved", version_id=version_id)

        schedule = client.json(
            "POST",
            f"/ui-test/script-assets/{asset_id}/versions/{version_id}/schedules",
            json={
                "name": f"Acceptance disabled schedule {stamp}",
                "schedule": "0 3 * * *",
                "timezone": "Asia/Shanghai",
                "enabled": False,
                "recipients": [],
                "environment_profile_id": environment_id,
                "timeout_seconds": args.execution_timeout,
                "retries": 0,
            },
        )
        schedule_id = schedule["id"]
        if schedule["enabled"] or schedule["script_version_id"] != version_id:
            raise AcceptanceError("Disabled schedule did not pin the approved script version")
        if schedule["environment_profile_revision"] != environment["revision"]:
            raise AcceptanceError("Schedule did not pin the environment revision")
        emit("schedule_verified", schedule_id=schedule_id, enabled=False)

        created = client.json(
            "POST",
            f"/ui-test/script-assets/{asset_id}/versions/{version_id}/execution-tasks",
            json={
                "environment_profile_id": environment_id,
                "timeout_seconds": args.execution_timeout,
                "retries": 0,
            },
        )
        task_id = created["id"]
        emit("execution_queued", task_id=task_id, job_id=created["job_id"])
        task = wait_for_task(client, asset_id, task_id, args.execution_timeout + 60)
        if task["status"] != "passed" or task.get("aggregate", {}).get("passed") != 1:
            raise AcceptanceError(
                f"Imported Playwright execution ended as {task['status']}: {json.dumps(task.get('run'), ensure_ascii=True)[-2000:]}"
            )

        report = client.client.get(f"/ui-test/execution-tasks/{task_id}/report")
        if report.status_code != 200 or "text/html" not in report.headers.get("content-type", "") or not report.content:
            raise AcceptanceError(
                f"HTML report is invalid: HTTP {report.status_code}, bytes={len(report.content)}"
            )
        artifacts = verify_artifacts(client, task_id, secret)
        emit("artifacts_verified", task_id=task_id, count=len(artifacts))

        return {
            "asset_id": asset_id,
            "version_id": version_id,
            "schedule_id": schedule_id,
            "task_id": task_id,
            "status": task["status"],
            "report_bytes": len(report.content),
            "report_sha256": hashlib.sha256(report.content).hexdigest(),
            "artifacts": artifacts,
        }
    finally:
        try:
            if schedule_id is not None:
                client.json("DELETE", f"/ui-test/schedules/{schedule_id}")
            if asset_id is not None:
                client.json("DELETE", f"/ui-test/script-assets/{asset_id}")
            if environment_id is not None:
                client.json("DELETE", f"/ui-test/environments/{environment_id}")
        except Exception as exc:
            emit("cleanup_warning", error=str(exc)[-1000:])
        finally:
            client.close()
            deactivate_temporary_user(user_id)
            emit("temporary_identity_disabled", temporary_user_id=user_id)


def parse_args():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--api-base", default="http://127.0.0.1:8000")
    parser.add_argument("--target-url", default="https://example.com/")
    parser.add_argument("--allowed-host", default="example.com")
    parser.add_argument("--build-timeout", type=int, default=300)
    parser.add_argument("--execution-timeout", type=int, default=120)
    return parser.parse_args()


def main() -> int:
    try:
        result = run(parse_args())
    except (AcceptanceError, KeyError, StopIteration, ValueError, httpx.HTTPError) as exc:
        emit("failed", error=str(exc))
        return 1
    emit("completed", **result)
    return 0


if __name__ == "__main__":
    sys.exit(main())
