import json
from pathlib import Path

from app.services import ui_script_executor


def test_sandbox_runner_captures_screenshots_for_all_tests():
    config = Path(__file__).parents[2] / "sandbox" / "config.mjs"
    assert "screenshot: 'on'" in config.read_text(encoding="utf-8")


def test_pre_submit_snapshot_injects_guard_only_into_entrypoint(tmp_path):
    root = tmp_path / "project"
    root.mkdir()
    entrypoint = root / "tests.spec.ts"
    entrypoint.write_text("import { test } from '@playwright/test';", encoding="utf-8")
    helper = root / "helper.ts"
    helper.write_text("export const value = 1;", encoding="utf-8")

    import tarfile
    stream = ui_script_executor.source_tar(root, guard_entrypoint="tests.spec.ts")
    with tarfile.open(fileobj=__import__('io').BytesIO(stream), mode="r") as archive:
        entry_source = archive.extractfile("tests.spec.ts").read().decode("utf-8")
        helper_source = archive.extractfile("helper.ts").read().decode("utf-8")
    assert "cc-test pre-submit guard" in entry_source
    assert "cloud-uat.cscec.com" in entry_source
    assert "cc-test pre-submit guard" not in helper_source


def test_extract_tar_streams_through_running_container(monkeypatch):
    calls = []

    def fake_docker(args, **kwargs):
        calls.append((args, kwargs))
        return 0, b"", b""

    monkeypatch.setattr(ui_script_executor, "docker", fake_docker)

    ui_script_executor.extract_tar("runner-1", "/work/project", b"tar-data", timeout=120)

    assert calls == [
        (
            [
                "exec",
                "-i",
                "runner-1",
                "tar",
                "-x",
                "--no-same-owner",
                "-C",
                "/work/project",
            ],
            {"payload": b"tar-data", "timeout": 120, "max_output": 1024 * 1024},
        )
    ]


def test_archive_directory_streams_from_running_container(monkeypatch):
    calls = []

    def fake_docker(args, **kwargs):
        calls.append((args, kwargs))
        return 0, b"tar-data", b""

    monkeypatch.setattr(ui_script_executor, "docker", fake_docker)

    result = ui_script_executor.archive_directory(
        "runner-1", "/results", timeout=90, max_output=4096
    )

    assert result == b"tar-data"
    assert calls == [
        (
            ["exec", "runner-1", "tar", "-c", "-C", "/results", "."],
            {"timeout": 90, "max_output": 4096},
        )
    ]


def test_sandbox_keeps_security_boundaries_and_browser_pid_budget(monkeypatch):
    calls = []

    def fake_docker(args, **kwargs):
        calls.append(args)
        return 0, b"", b""

    monkeypatch.setattr(ui_script_executor, "docker", fake_docker)
    monkeypatch.setattr(ui_script_executor, "_require_executor_worker", lambda: None)

    with ui_script_executor.sandbox(["example.com"]):
        pass

    runner_create = next(
        args
        for args in calls
        if args and args[0] == "create" and any(item.endswith("-run") for item in args)
    )
    assert ["--pids-limit", "512"] == runner_create[
        runner_create.index("--pids-limit") : runner_create.index("--pids-limit") + 2
    ]
    assert "--read-only" in runner_create
    assert ["--cap-drop", "ALL"] == runner_create[
        runner_create.index("--cap-drop") : runner_create.index("--cap-drop") + 2
    ]
    assert ["--security-opt", "no-new-privileges"] == runner_create[
        runner_create.index("--security-opt") : runner_create.index("--security-opt") + 2
    ]
    assert ["--user", "1000:1000"] == runner_create[
        runner_create.index("--user") : runner_create.index("--user") + 2
    ]
    assert ["--workdir", "/tmp"] == runner_create[
        runner_create.index("--workdir") : runner_create.index("--workdir") + 2
    ]


def test_cleanup_removes_only_expired_unreferenced_resources(monkeypatch):
    calls = []
    responses = {
        ("ps", "-aq", "--filter", "label=cc-test.sandbox=true"): b"container-old\ncontainer-new\n",
        ("network", "ls", "-q", "--filter", "label=cc-test.sandbox=true"): b"network-old\n",
        ("volume", "ls", "-q", "--filter", "label=cc-test.snapshot=true"): b"snapshot-active\nsnapshot-old\n",
    }

    def fake_docker(args, **kwargs):
        calls.append(args)
        key = tuple(args)
        if key in responses:
            return 0, responses[key], b""
        if "inspect" in args:
            identifier = args[args.index("inspect") + 1]
            expires = 200 if identifier == "container-new" else 50
            return 0, json.dumps({"cc-test.expires": str(expires)}).encode(), b""
        return 0, b"", b""

    monkeypatch.setattr(ui_script_executor, "docker", fake_docker)
    monkeypatch.setattr(ui_script_executor, "_require_executor_worker", lambda: None)

    removed = ui_script_executor.cleanup_sandbox_resources({"snapshot-active"}, now=100)

    assert removed == {"containers": 1, "networks": 1, "volumes": 1}
    assert ["rm", "-f", "container-old"] in calls
    assert ["rm", "-f", "container-new"] not in calls
    assert ["network", "rm", "network-old"] in calls
    assert ["volume", "rm", "snapshot-old"] in calls
    assert ["volume", "rm", "snapshot-active"] not in calls
