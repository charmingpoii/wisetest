"""Trusted Docker control plane. Uploaded code only runs in disposable containers."""
import contextlib
import hashlib
import io
import json
import os
from pathlib import Path
import subprocess
import tarfile
import tempfile
import time
import uuid

from app.core.config import settings


class SandboxError(RuntimeError):
    pass


def _require_executor_worker():
    if not settings.UI_SCRIPT_SANDBOX_ENABLED or not settings.UI_SCRIPT_EXECUTOR_WORKER:
        raise SandboxError("Script execution is disabled outside the dedicated isolated executor worker")


def docker(args, *, payload=None, timeout=60, max_output=2 * 1024 * 1024, allow_failure=False):
    # Spool output with a hard bound; npm/test output cannot grow API memory.
    with tempfile.TemporaryFile() as output, tempfile.TemporaryFile() as error, tempfile.TemporaryFile() as input_file:
        if payload:
            input_file.write(payload)
        input_file.seek(0)
        process = subprocess.Popen(["docker", *args], stdin=input_file, stdout=output, stderr=error)
        deadline = time.monotonic() + timeout
        try:
            while process.poll() is None:
                if time.monotonic() >= deadline or os.fstat(output.fileno()).st_size + os.fstat(error.fileno()).st_size > max_output:
                    raise SandboxError("Sandbox command exceeded its time or output limit")
                time.sleep(0.1)
            if os.fstat(output.fileno()).st_size + os.fstat(error.fileno()).st_size > max_output:
                raise SandboxError("Sandbox output exceeds limit")
            output.seek(0)
            error.seek(0)
            data, diagnostics = output.read(), error.read()
            if process.returncode and not allow_failure:
                # Never interpolate arguments or raw diagnostics; these may contain secrets.
                raise SandboxError("Sandbox infrastructure command failed")
            return process.returncode, data, diagnostics
        finally:
            if process.poll() is None:
                process.kill()
            process.wait()


PRE_SUBMIT_GUARD = r'''/* cc-test pre-submit guard: injected into the immutable execution snapshot. */
import { test as __ccPreSubmitTest } from '@playwright/test';

__ccPreSubmitTest.beforeEach(async ({ page }) => {
  await page.route('**/*', async (route) => {
    const request = route.request();
    const url = new URL(request.url());
    const guardedAction = /(?:submit|confirm|approval|approve|commit)/i.test(url.pathname) ||
      [...url.searchParams.values()].some((value) => /(?:submit|confirm|approval|approve|commit)/i.test(value));
    if (url.hostname === 'cloud-uat.cscec.com' && guardedAction) {
      await route.abort('blockedbyclient');
      return;
    }
    await route.continue();
  });
  await page.addInitScript(() => {
    const forbidden = /提交|确认申请|确认订阅|^确认$/;
    document.addEventListener('click', (event) => {
      if (location.hostname !== 'cloud-uat.cscec.com') return;
      const target = event.target instanceof Element ? event.target.closest('button,a,[role="button"],input[type="submit"]') : null;
      const label = target?.textContent?.replace(/\s+/g, '') || (target instanceof HTMLInputElement ? target.value : '');
      if (forbidden.test(label)) {
        event.preventDefault();
        event.stopImmediatePropagation();
      }
    }, true);
  });
});
'''
PRE_SUBMIT_GUARD_CJS = PRE_SUBMIT_GUARD.replace(
    "import { test as __ccPreSubmitTest } from '@playwright/test';",
    "const { test: __ccPreSubmitTest } = require('@playwright/test');",
)


def source_tar(root: Path, *, guard_entrypoint: str | None = None):
    data = io.BytesIO()
    with tarfile.open(fileobj=data, mode="w") as archive:
        for file in sorted(root.rglob("*")):
            if file.is_symlink():
                raise SandboxError("Source links are forbidden")
            info = archive.gettarinfo(str(file), arcname=file.relative_to(root).as_posix())
            info.uid = info.gid = 1000
            info.uname = info.gname = "node"
            info.mode = 0o755 if file.is_dir() else 0o644
            if file.is_file():
                if guard_entrypoint and file.relative_to(root).as_posix() == guard_entrypoint:
                    guard = PRE_SUBMIT_GUARD_CJS if file.suffix == ".cjs" else PRE_SUBMIT_GUARD
                    guarded_source = guard.encode("utf-8") + file.read_bytes()
                    info.size = len(guarded_source)
                    archive.addfile(info, io.BytesIO(guarded_source))
                else:
                    with file.open("rb") as handle:
                        archive.addfile(info, handle)
            else:
                archive.addfile(info)
    return data.getvalue()


def task_tar(input_data, variables):
    stream = io.BytesIO()
    with tarfile.open(fileobj=stream, mode="w") as archive:
        for name, value in [("task.json", input_data), ("variables.json", variables)]:
            data = json.dumps(value).encode()
            info = tarfile.TarInfo(name)
            info.size, info.uid, info.gid, info.mode = len(data), 1000, 1000, 0o600
            archive.addfile(info, io.BytesIO(data))
    return stream.getvalue()


def extract_tar(container: str, destination: str, payload: bytes, *, timeout: int = 60) -> None:
    """Extract a trusted, locally generated tar stream into a running container."""
    docker(
        ["exec", "-i", container, "tar", "-x", "--no-same-owner", "-C", destination],
        payload=payload,
        timeout=timeout,
        max_output=1024 * 1024,
    )


def archive_directory(
    container: str,
    source: str,
    *,
    timeout: int = 60,
    max_output: int = 2 * 1024 * 1024,
) -> bytes:
    _, payload, _ = docker(
        ["exec", container, "tar", "-c", "-C", source, "."],
        timeout=timeout,
        max_output=max_output,
    )
    return payload


def _resource_labels(kind: str, identifier: str) -> dict[str, str]:
    label_path = ".Config.Labels" if kind == "container" else ".Labels"
    command = ["inspect", identifier, "--format", "{{json " + label_path + "}}"]
    if kind != "container":
        command.insert(0, kind)
    code, output, _ = docker(command, allow_failure=True)
    if code:
        return {}
    try:
        labels = json.loads(output.decode("utf-8"))
    except (UnicodeError, json.JSONDecodeError):
        return {}
    return labels if isinstance(labels, dict) else {}


def cleanup_sandbox_resources(referenced_snapshots: set[str], *, now: int | None = None) -> dict[str, int]:
    """Remove expired disposable resources without touching referenced snapshots."""
    _require_executor_worker()
    current = int(time.time()) if now is None else int(now)
    removed = {"containers": 0, "networks": 0, "volumes": 0}
    listings = (
        ("container", ["ps", "-aq", "--filter", "label=cc-test.sandbox=true"], ["rm", "-f"]),
        ("network", ["network", "ls", "-q", "--filter", "label=cc-test.sandbox=true"], ["network", "rm"]),
        ("volume", ["volume", "ls", "-q", "--filter", "label=cc-test.snapshot=true"], ["volume", "rm"]),
    )
    for kind, list_command, remove_command in listings:
        _, output, _ = docker(list_command, allow_failure=True)
        for identifier in output.decode("utf-8", "replace").splitlines():
            identifier = identifier.strip()
            if not identifier or (kind == "volume" and identifier in referenced_snapshots):
                continue
            labels = _resource_labels(kind, identifier)
            try:
                expires = int(labels.get("cc-test.expires", ""))
            except (TypeError, ValueError):
                continue
            if expires > current:
                continue
            code, _, _ = docker([*remove_command, identifier], allow_failure=True)
            if code == 0:
                removed[f"{kind}s"] += 1
    return removed


@contextlib.contextmanager
def sandbox(hosts, *, snapshot=None, build=False, runner_image=None):
    _require_executor_worker()
    runner_image = runner_image or settings.UI_SCRIPT_RUNNER_IMAGE
    token = "ui-script-" + uuid.uuid4().hex
    network, gateway, container = token + "-net", token + "-gateway", token + "-run"
    label = ["--label", "cc-test.sandbox=true", "--label", f"cc-test.expires={int(time.time()) + 2100}"]
    try:
        docker(["network", "create", "--internal", *label, network])
        docker(["create", "--name", gateway, *label, "--network", "bridge", "--user", "65534:65534", "--read-only", "--cap-drop", "ALL", "--security-opt", "no-new-privileges", "--memory", "128m", "--pids-limit", "64", "--cpus", "0.5", "--env", "SANDBOX_ALLOWED_HOSTS=" + json.dumps(hosts), settings.UI_SCRIPT_PROXY_IMAGE])
        docker(["network", "connect", "--alias", "gateway", network, gateway])
        docker(["start", gateway])
        args = ["create", "--name", container, *label, "--network", network, "--user", "1000:1000", "--workdir", "/tmp", "--read-only", "--cap-drop", "ALL", "--security-opt", "no-new-privileges", "--pids-limit", "512", "--cpus", "2", "--memory", "2g", "--memory-swap", "2g", "--shm-size", "128m", "--tmpfs", "/tmp:rw,nosuid,nodev,size=256m,uid=1000,gid=1000", "--tmpfs", "/results:rw,nosuid,nodev,size=128m,uid=1000,gid=1000", "--env", "HOME=/tmp", "--env", "CI=true", "--env", "PLAYWRIGHT_SKIP_BROWSER_DOWNLOAD=1", "--env", "UI_SCRIPT_RUNNER_CONFIG_VERSION=" + settings.UI_SCRIPT_RUNNER_CONFIG_VERSION, "--env", "HTTPS_PROXY=http://gateway:8080", "--env", "HTTP_PROXY=http://gateway:8080"]
        if snapshot:
            if not snapshot.startswith("ui-script-snapshot-") or not all(c.isalnum() or c == "-" for c in snapshot):
                raise SandboxError("Invalid dependency snapshot identifier")
            args += ["--mount", f"type=volume,source={snapshot},target=/work/project,readonly"]
        else:
            args += ["--tmpfs", "/work:rw,nosuid,nodev,size=1g,uid=1000,gid=1000"]
        args += [runner_image]
        docker(args)
        docker(["start", container])
        if build:
            docker(["exec", container, "mkdir", "-p", "/work/project"])
        yield container
    finally:
        for name in (container, gateway):
            docker(["rm", "-f", name], allow_failure=True)
        docker(["network", "rm", network], allow_failure=True)


def build_snapshot(version):
    from app.services.ui_script_storage import managed_path
    key, image_id = snapshot_cache_key(version)
    # The cache key identifies equivalent contents; the published volume itself
    # is unique so a retry can never overwrite a snapshot used by an earlier run.
    volume = "ui-script-snapshot-" + key[:32] + "-" + uuid.uuid4().hex[:16]
    with sandbox(["registry.npmjs.org"], build=True) as container:
        extract_tar(
            container,
            "/work/project",
            source_tar(
                managed_path(version.bundle_path),
                guard_entrypoint=version.entrypoint if version.execution_mode == "pre_submit" else None,
            ),
        )
        if version.source_type == "single_spec":
            docker(["exec", container, "ln", "-s", "/opt/runner/node_modules", "/work/project/node_modules"])
            logs = b"Single spec uses the platform Playwright installation."
        else:
            code, stdout, stderr = docker(["exec", "--workdir", "/work/project", container, "npm", "ci", "--ignore-scripts", "--no-audit", "--no-fund", "--registry=https://registry.npmjs.org", "--userconfig=/dev/null", "--globalconfig=/dev/null", "--proxy=http://gateway:8080", "--https-proxy=http://gateway:8080"], timeout=600, allow_failure=True)
            logs = stdout + stderr
            if code:
                raise SandboxError("npm ci failed; verify lockfile, registry access and dependency compatibility")
        docker(["exec", container, "test", "-f", "/work/project/node_modules/@playwright/test/cli.js"])
        bundle = archive_directory(
            container,
            "/work/project",
            max_output=1024 * 1024 * 1024,
            timeout=120,
        )
    helper = "ui-script-publish-" + uuid.uuid4().hex
    docker([
        "volume", "create",
        "--label", "cc-test.snapshot=true",
        "--label", f"cc-test.expires={int(time.time()) + 2100}",
        volume,
    ])
    published = False
    try:
        # This trusted helper only publishes the already validated tar stream.
        # Root is required to initialize a new Docker volume; uploaded code is
        # never executed here and runtime containers stay unprivileged/read-only.
        docker(["create", "--name", helper, "--network", "none", "--user", "0:0", "--read-only", "--cap-drop", "ALL", "--security-opt", "no-new-privileges", "--mount", f"type=volume,source={volume},target=/work/project", settings.UI_SCRIPT_RUNNER_IMAGE])
        docker(["start", helper])
        extract_tar(helper, "/work/project", bundle, timeout=120)
        published = True
    finally:
        docker(["rm", "-f", helper], allow_failure=True)
        if not published:
            docker(["volume", "rm", volume], allow_failure=True)
    return {"cache_key": key, "volume": volume, "image_id": image_id, "registry": "https://registry.npmjs.org"}, logs.decode("utf-8", "replace")[-100000:]


def snapshot_cache_key(version):
    _require_executor_worker()
    _, image_data, _ = docker(["image", "inspect", settings.UI_SCRIPT_RUNNER_IMAGE, "--format", "{{.Id}}"])
    image_id = image_data.decode().strip()
    key = hashlib.sha256((image_id + version.source_hash + (version.dependency_lock_hash or "platform") + version.execution_mode + hashlib.sha256(PRE_SUBMIT_GUARD.encode()).hexdigest()).encode()).hexdigest()
    return key, image_id


def execute_snapshot(version, *, profile, secrets, timeout_seconds=300, retries=1):
    metadata = version.dependency_snapshot
    _, image_data, _ = docker(["image", "inspect", settings.UI_SCRIPT_RUNNER_IMAGE, "--format", "{{.Id}}"])
    if metadata.get("image_id") != image_data.decode().strip():
        raise SandboxError("Runner image changed; rebuild this version before execution")
    with sandbox(profile.allowed_hosts, snapshot=metadata["volume"]) as container:
        extract_tar(
            container,
            "/tmp",
            task_tar(
                {
                    "entrypoint": version.entrypoint,
                    "config_path": version.config_path,
                    "timeout_seconds": timeout_seconds,
                    "retries": retries,
                    "execution_mode": version.execution_mode,
                },
                {**profile.variables, **secrets},
            ),
        )
        # This trusted wrapper is fixed; user variables are never command arguments.
        bootstrap = "const fs=require('fs');const cp=require('child_process');const vars=JSON.parse(fs.readFileSync('/tmp/variables.json','utf8'));const r=cp.spawnSync(process.execPath,['/work/project/node_modules/@playwright/test/cli.js','test','--config=/opt/runner/config.mjs'],{cwd:'/work/project',env:{...process.env,...vars},stdio:'inherit'});process.exit(r.status??1);"
        code, stdout, stderr = docker(["exec", container, "node", "-e", bootstrap], timeout=timeout_seconds + 30, allow_failure=True)
        artifacts = archive_directory(
            container,
            "/results",
            max_output=140 * 1024 * 1024,
            timeout=60,
        )
    return code, artifacts, (stdout + stderr).decode("utf-8", "replace")[-100000:]
