"""Run the real UI automation generation, approval, execution, and artifact flow."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import time
from datetime import UTC, datetime
from urllib.error import HTTPError, URLError
from urllib.parse import urljoin, urlparse
from urllib.request import Request, urlopen


TERMINAL_EXECUTION_STATUSES = {
    "passed",
    "failed",
    "infrastructure_error",
    "baseline_pending",
    "cancelled",
}


class AcceptanceError(RuntimeError):
    pass


class APIClient:
    def __init__(self, base_url: str) -> None:
        self.base_url = base_url.rstrip("/") + "/"
        self.token: str | None = None

    def request(self, method: str, path: str, payload: dict | None = None) -> tuple[bytes, str]:
        url = urljoin(self.base_url, path.lstrip("/"))
        headers = {"Accept": "application/json"}
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        data = None
        if payload is not None:
            data = json.dumps(payload).encode("utf-8")
            headers["Content-Type"] = "application/json"
        request = Request(url, data=data, headers=headers, method=method)
        try:
            with urlopen(request, timeout=30) as response:
                return response.read(), response.headers.get_content_type()
        except HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")[-4000:]
            raise AcceptanceError(f"{method} {path} returned HTTP {exc.code}: {detail}") from exc
        except URLError as exc:
            raise AcceptanceError(f"{method} {path} failed: {exc.reason}") from exc

    def json(self, method: str, path: str, payload: dict | None = None):
        body, _ = self.request(method, path, payload)
        response = json.loads(body.decode("utf-8"))
        if response.get("code") != 200:
            raise AcceptanceError(f"{method} {path} returned application error: {response}")
        return response.get("data")

    def login(self, username: str, password: str) -> None:
        data = self.json("POST", "/auth/login", {"username": username, "password": password})
        self.token = data["token"]["access_token"]


def emit(phase: str, **values) -> None:
    print(json.dumps({"phase": phase, **values}, ensure_ascii=True), flush=True)


def wait_for_scenario(client: APIClient, scenario_id: int, timeout: int):
    deadline = time.monotonic() + timeout
    last_status = None
    while time.monotonic() < deadline:
        scenario = client.json("GET", f"/ui-test/scenarios/{scenario_id}")
        status = scenario["status"]
        if status != last_status:
            emit("generation_status", scenario_id=scenario_id, status=status)
            last_status = status
        if status in {"review_pending", "approved"}:
            return scenario
        if status == "generation_failed":
            raise AcceptanceError("Codex generation reached generation_failed; inspect worker-ui-generate logs")
        time.sleep(2)
    raise AcceptanceError(f"Codex generation exceeded {timeout} seconds")


def wait_for_execution(client: APIClient, task_id: int, timeout: int):
    deadline = time.monotonic() + timeout
    last_status = None
    while time.monotonic() < deadline:
        task = client.json("GET", f"/ui-test/execution-tasks/{task_id}")
        status = task["status"]
        if status != last_status:
            emit("execution_status", task_id=task_id, status=status)
            last_status = status
        if status in TERMINAL_EXECUTION_STATUSES and task.get("notification_status") != "pending":
            return task
        time.sleep(2)
    raise AcceptanceError(f"Playwright execution exceeded {timeout} seconds")


def direct_api_path(value: str) -> str:
    parsed = urlparse(value)
    path = parsed.path if parsed.scheme else value
    return path[4:] if path.startswith("/api/") else path


def run(args) -> dict:
    password = os.getenv("UI_E2E_PASSWORD")
    if not password:
        raise AcceptanceError("UI_E2E_PASSWORD must be set in the process environment")

    client = APIClient(args.api_base)
    client.login(os.getenv("UI_E2E_USERNAME", "admin"), password)
    emit("authenticated", api_base=args.api_base)

    target_username = os.getenv("UI_E2E_TARGET_USERNAME")
    target_password = os.getenv("UI_E2E_TARGET_PASSWORD")
    if bool(target_username) != bool(target_password):
        raise AcceptanceError("UI_E2E_TARGET_USERNAME and UI_E2E_TARGET_PASSWORD must be set together")

    timestamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
    scenario_payload = {
        "name": f"Core E2E {timestamp}",
        "url": args.target_url,
        "scenario_description": args.scenario,
        "recipients": [],
    }
    if target_username and target_password:
        scenario_payload.update({"auth_username": target_username, "auth_password": target_password})
    scenario = client.json(
        "POST",
        "/ui-test/scenarios",
        scenario_payload,
    )
    if bool(scenario.get("has_credentials")) != bool(target_username):
        raise AcceptanceError("Scenario credential configuration was not persisted")
    scenario_id = scenario["id"]
    generation = client.json(
        "POST",
        f"/ui-test/scenarios/{scenario_id}/generations",
        {"generator": "codex"},
    )
    emit("generation_queued", scenario_id=scenario_id, job_id=generation["job_id"])

    scenario = wait_for_scenario(client, scenario_id, args.generation_timeout)
    versions = [case["versions"][-1] for case in scenario["cases"] if case.get("versions")]
    if not versions:
        raise AcceptanceError("Codex generation completed without any case versions")
    evidence = [version.get("validation_results", {}).get("exploration_evidence", {}) for version in versions]
    mcp_tool_calls = max((int(item.get("mcp_tool_calls") or 0) for item in evidence), default=0)
    mcp_tool_errors = max((int(item.get("mcp_tool_errors") or 0) for item in evidence), default=0)
    agents = {item.get("agent") for item in evidence}
    if "codex" not in agents or mcp_tool_calls <= 0:
        raise AcceptanceError(f"Generation lacks Codex MCP evidence: agents={sorted(str(item) for item in agents)}, mcp_tool_calls={mcp_tool_calls}")
    if mcp_tool_errors >= mcp_tool_calls:
        raise AcceptanceError(
            f"All Codex MCP calls failed: mcp_tool_calls={mcp_tool_calls}, mcp_tool_errors={mcp_tool_errors}"
        )
    emit(
        "generation_verified",
        case_count=len(versions),
        agent="codex",
        mcp_tool_calls=mcp_tool_calls,
        mcp_tool_errors=mcp_tool_errors,
    )

    version_ids = [version["id"] for version in versions]
    client.json("POST", f"/ui-test/scenarios/{scenario_id}/approve", {"case_version_ids": version_ids})
    emit("versions_approved", version_ids=version_ids)

    created = client.json(
        "POST",
        "/ui-test/execution-tasks",
        {
            "scenario_id": scenario_id,
            "name": f"Core E2E execution {timestamp}",
            "case_version_ids": version_ids,
            "notify": False,
        },
    )
    task_id = created["id"]
    emit("execution_queued", task_id=task_id, job_id=created["job_id"])
    task = wait_for_execution(client, task_id, args.execution_timeout)
    if task["status"] not in {"passed", "baseline_pending"}:
        failures = [
            {
                "case_version_id": item["case_version_id"],
                "status": item["status"],
                "error_category": item.get("error_category"),
                "message": str(item.get("result", {}).get("message") or "")[-1000:],
            }
            for item in task.get("case_runs", [])
        ]
        raise AcceptanceError(f"Playwright execution ended as {task['status']}: {json.dumps(failures, ensure_ascii=True)}")
    if not task.get("case_runs"):
        raise AcceptanceError("Execution completed without case runs")

    report, report_type = client.request("GET", f"/ui-test/execution-tasks/{task_id}/report")
    if report_type != "text/html" or not report:
        raise AcceptanceError(f"Report response is invalid: content_type={report_type}, bytes={len(report)}")

    artifact_path = None
    for case_run in task["case_runs"]:
        candidates = (case_run.get("result", {}).get("checkpoints") or []) + (case_run.get("result", {}).get("artifacts") or [])
        artifact_path = next((item.get("path") for item in candidates if isinstance(item, dict) and item.get("path")), None)
        if artifact_path:
            break
    artifact_bytes = 0
    artifact_type = None
    if artifact_path:
        artifact, artifact_type = client.request("GET", direct_api_path(artifact_path))
        artifact_bytes = len(artifact)
        if not artifact:
            raise AcceptanceError("The first execution artifact is empty")

    return {
        "scenario_id": scenario_id,
        "generation_job_id": generation["job_id"],
        "case_count": len(versions),
        "mcp_tool_calls": mcp_tool_calls,
        "mcp_tool_errors": mcp_tool_errors,
        "task_id": task_id,
        "status": task["status"],
        "aggregate": task.get("aggregate", {}),
        "report_bytes": len(report),
        "report_sha256": hashlib.sha256(report).hexdigest(),
        "artifact_bytes": artifact_bytes,
        "artifact_content_type": artifact_type,
    }


def parse_args():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--api-base", default=os.getenv("UI_E2E_API_BASE", "http://127.0.0.1:18000"))
    parser.add_argument("--target-url", default=os.getenv("UI_E2E_TARGET_URL", "http://frontend"))
    parser.add_argument(
        "--scenario",
        default=(
            "验证登录页面，但不要输入账号密码。确认用户名输入框、密码输入框和登录按钮均可见。"
        ),
    )
    parser.add_argument("--generation-timeout", type=int, default=720)
    parser.add_argument("--execution-timeout", type=int, default=300)
    return parser.parse_args()


def main() -> int:
    try:
        result = run(parse_args())
    except (AcceptanceError, KeyError, ValueError, json.JSONDecodeError) as exc:
        emit("failed", error=str(exc))
        return 1
    emit("completed", **result)
    return 0


if __name__ == "__main__":
    sys.exit(main())
