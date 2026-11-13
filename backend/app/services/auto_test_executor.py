"""Isolated pytest execution for API automation projects."""
import io
import json
from pathlib import Path
import tarfile

from app.core.config import settings
from app.services.ui_script_executor import SandboxError, archive_directory, docker, extract_tar, sandbox, source_tar, task_tar


def _read_json_artifact(payload: bytes, name: str) -> dict:
    try:
        with tarfile.open(fileobj=io.BytesIO(payload), mode="r:*") as archive:
            member = next((item for item in archive.getmembers() if item.isfile() and item.name.lstrip("./") == name), None)
            if not member or member.size > 10 * 1024 * 1024:
                return {}
            stream = archive.extractfile(member)
            return json.loads(stream.read().decode("utf-8")) if stream else {}
    except (tarfile.TarError, UnicodeError, json.JSONDecodeError, OSError):
        return {}


def execute_pytest_project(root: Path, *, variables: dict[str, str], allowed_hosts: list[str], timeout_seconds: int) -> tuple[int, bytes, str, dict]:
    with sandbox(allowed_hosts, build=True, runner_image=settings.API_SCRIPT_RUNNER_IMAGE) as container:
        extract_tar(container, "/work/project", source_tar(root))
        extract_tar(container, "/tmp", task_tar({}, variables))
        bootstrap = (
            "import json,os;"
            "values=json.load(open('/tmp/variables.json',encoding='utf-8'));"
            "env=os.environ.copy();env.update({str(k):str(v) for k,v in values.items()});"
            "os.chdir('/work/project');"
            "os.execvpe('python',['python','-m','pytest','-q','--disable-warnings',"
            "'--junitxml=/results/junit.xml','--json-report','--json-report-file=/results/report.json'],env)"
        )
        code, stdout, stderr = docker(
            ["exec", container, "python", "-c", bootstrap],
            timeout=timeout_seconds + 30,
            max_output=5 * 1024 * 1024,
            allow_failure=True,
        )
        artifacts = archive_directory(container, "/results", timeout=60, max_output=30 * 1024 * 1024)
    report = _read_json_artifact(artifacts, "report.json")
    return code, artifacts, (stdout + stderr).decode("utf-8", "replace")[-100000:], report
