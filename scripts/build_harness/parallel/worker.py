"""Run one parallel-build probe in an isolated Docker container.

The job payload is prepared and verified by the parallel coordinator. This
module owns only the container, temporary writable checkout, and state volume
for one attempt; it never reads host Salesforce credentials.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import signal
import subprocess
import tempfile
import uuid
from pathlib import Path
from typing import Any


_RUN_ID_RE = re.compile(r"^run-[0-9a-f]{32}$")
_IMAGE_ID_RE = re.compile(r"^sha256:[0-9a-f]{64}$")
_LABEL_PREFIX = "org.rlm-base.parallel"
_DOCKER_COMMAND_TIMEOUT = 30


class WorkerError(RuntimeError):
    """A fail-closed worker setup or execution error."""


def _docker(*args: str, timeout: int = _DOCKER_COMMAND_TIMEOUT) -> str:
    try:
        completed = subprocess.run(
            ["docker", *args],
            check=False,
            capture_output=True,
            text=True,
            timeout=timeout,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise WorkerError(f"Docker command could not complete: {exc}") from exc
    if completed.returncode != 0:
        detail = (completed.stderr or completed.stdout).strip()
        raise WorkerError(f"Docker command failed ({completed.returncode}): {detail}")
    return completed.stdout.strip()


def _inspect_image(image: str) -> str:
    raw = _docker("image", "inspect", image)
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise WorkerError("Docker returned malformed image inspection data") from exc
    if not isinstance(data, list) or len(data) != 1 or not isinstance(data[0], dict):
        raise WorkerError("Docker did not resolve the image to exactly one local image")
    info = data[0]
    image_id = info.get("Id")
    config = info.get("Config")
    if not isinstance(image_id, str) or not _IMAGE_ID_RE.fullmatch(image_id):
        raise WorkerError("Docker image inspection did not return a content-addressed image ID")
    if not isinstance(config, dict):
        raise WorkerError("Docker image has no configuration; refusing an incompatible image")
    if config.get("User") != "rlm":
        raise WorkerError("Worker image must run as the non-root rlm user")
    entrypoint = config.get("Entrypoint")
    if entrypoint != ["/usr/bin/tini", "--", "/usr/local/bin/rlm-entrypoint"]:
        raise WorkerError("Worker image does not have the supported tini/rlm entrypoint")
    env = config.get("Env")
    if not isinstance(env, list) or "RLM_STATE_DIR=/home/rlm/.rlm-state" not in env:
        raise WorkerError("Worker image does not support the private RLM state volume")
    return image_id


def _load_job(job_dir: Path) -> tuple[dict[str, Any], Path, Path]:
    job_path = job_dir / "job.json"
    scenario_path = job_dir / "scenario.json"
    source_path = job_dir / "source"
    try:
        job = json.loads(job_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise WorkerError(f"Cannot read job.json: {exc}") from exc
    if not isinstance(job, dict):
        raise WorkerError("job.json must contain a JSON object")
    run_id = job.get("run_id")
    if not isinstance(run_id, str) or not _RUN_ID_RE.fullmatch(run_id):
        raise WorkerError("job.json has an invalid run_id")
    if not scenario_path.is_file():
        raise WorkerError("scenario.json is missing")
    try:
        scenario = json.loads(scenario_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise WorkerError(f"Cannot read scenario.json: {exc}") from exc
    if not isinstance(scenario, dict):
        raise WorkerError("scenario.json must contain a JSON object")
    if (
        not source_path.is_dir()
        or not (source_path / ".git").is_dir()
        or not (source_path / "cumulusci.yml").is_file()
    ):
        raise WorkerError("source must be a regular clone with a .git directory")
    return job, source_path, scenario_path


def _volume_labels(volume: str) -> dict[str, str] | None:
    try:
        raw = _docker("volume", "inspect", volume)
    except WorkerError as exc:
        message = str(exc).lower()
        if "no such volume" in message or "not found" in message:
            return None
        raise
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise WorkerError("Docker returned malformed volume inspection data") from exc
    if not isinstance(data, list) or len(data) != 1 or not isinstance(data[0], dict):
        raise WorkerError("Docker returned an unexpected volume inspection result")
    labels = data[0].get("Labels")
    return labels if isinstance(labels, dict) else {}


def _container_labels(container: str) -> dict[str, str] | None:
    try:
        raw = _docker("container", "inspect", container)
    except WorkerError as exc:
        message = str(exc).lower()
        if "no such container" in message or "not found" in message:
            return None
        raise
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise WorkerError("Docker returned malformed container inspection data") from exc
    if not isinstance(data, list) or len(data) != 1 or not isinstance(data[0], dict):
        raise WorkerError("Docker returned an unexpected container inspection result")
    config = data[0].get("Config")
    labels = config.get("Labels") if isinstance(config, dict) else None
    return labels if isinstance(labels, dict) else {}


def _cleanup_container(container: str, owner: str) -> None:
    labels = _container_labels(container)
    if labels is None:
        return
    if labels.get(f"{_LABEL_PREFIX}.owner") != owner:
        raise WorkerError(f"Refusing to remove container {container}: ownership label mismatch")
    _docker("container", "rm", "--force", container)


def _cleanup_volume(volume: str, owner: str) -> None:
    labels = _volume_labels(volume)
    if labels is None:
        return
    if labels.get(f"{_LABEL_PREFIX}.owner") != owner:
        raise WorkerError(f"Refusing to remove volume {volume}: ownership label mismatch")
    _docker("volume", "rm", volume)


def _last_json_line(stdout: str) -> dict[str, Any]:
    lines = [line.strip() for line in stdout.splitlines() if line.strip()]
    if not lines:
        raise WorkerError("Probe produced no JSON result")
    try:
        result = json.loads(lines[-1])
    except json.JSONDecodeError as exc:
        raise WorkerError("Probe's final output line is not valid JSON") from exc
    if not isinstance(result, dict):
        raise WorkerError("Probe result must be a JSON object")
    return result


def _write_report(job_dir: Path, report: dict[str, Any]) -> None:
    report_path = job_dir / "report.json"
    temporary = job_dir / f".report-{uuid.uuid4().hex}.tmp"
    temporary.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    os.replace(temporary, report_path)


def _run_container(command: list[str], timeout: int) -> str:
    """Wait with a bounded timeout and forward termination to the Docker CLI."""
    try:
        process = subprocess.Popen(
            command,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            start_new_session=True,
        )
    except OSError as exc:
        raise WorkerError(f"Could not start Docker worker: {exc}") from exc
    try:
        stdout, stderr = process.communicate(timeout=timeout)
    except BaseException as exc:
        # A signal or cancellation must not orphan the Docker CLI. The outer
        # lifecycle then removes the labeled container and its private volume.
        try:
            os.killpg(process.pid, signal.SIGTERM)
        except ProcessLookupError:
            pass
        try:
            process.communicate(timeout=2)
        except subprocess.TimeoutExpired:
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            process.communicate()
        if isinstance(exc, subprocess.TimeoutExpired):
            raise WorkerError(f"Worker timed out after {timeout} seconds") from exc
        raise
    if process.returncode != 0:
        detail = (stderr or stdout).strip()
        raise WorkerError(f"Worker container exited {process.returncode}: {detail}")
    return stdout


def run_worker(job_dir: Path, image: str, *, timeout: int = 300) -> dict[str, Any]:
    """Run and record one trusted probe in an isolated non-root container.

    ``job_dir`` must already contain a validated job payload and immutable
    regular clone. The source is copied to a private temporary writable checkout
    so CumulusCI, Robot, and build steps cannot mutate the job input or another
    worker's workspace.
    """
    job_dir = Path(job_dir).resolve()
    if timeout <= 0:
        raise ValueError("timeout must be positive")
    owner = uuid.uuid4().hex
    job: dict[str, Any] = {}
    image_id: str | None = None
    volume = ""
    container = ""
    volume_created = False
    report: dict[str, Any]
    try:
        job, source_path, scenario_path = _load_job(job_dir)
        run_id = job["run_id"]
        image_id = _inspect_image(image)
        probe_path = Path(__file__).with_name("probe.py").resolve()
        if not probe_path.is_file():
            raise WorkerError("Trusted probe.py is missing from the host checkout")

        # The random suffix makes retries distinct while run-id labels retain
        # useful ownership and traceability.
        attempt = uuid.uuid4().hex[:12]
        volume = f"rlm-parallel-{run_id[4:]}-{attempt}"
        container = f"rlm-parallel-{run_id[4:]}-{attempt}"
        labels = [
            "--label", f"{_LABEL_PREFIX}.owner={owner}",
            "--label", f"{_LABEL_PREFIX}.run-id={run_id}",
            "--label", f"{_LABEL_PREFIX}.image-id={image_id}",
        ]
        if _volume_labels(volume) is not None:
            raise WorkerError(f"Refusing pre-existing worker state volume: {volume}")
        _docker("volume", "create", *labels, volume)
        volume_created = True
        created_labels = _volume_labels(volume)
        if created_labels is None or created_labels.get(f"{_LABEL_PREFIX}.owner") != owner:
            raise WorkerError("Created worker volume is missing its ownership label")
        if created_labels.get(f"{_LABEL_PREFIX}.run-id") != run_id:
            raise WorkerError("Created worker volume is missing its run-id label")

        with tempfile.TemporaryDirectory(prefix=f".worker-{run_id[4:]}-", dir=job_dir) as scratch:
            scratch_path = Path(scratch)
            work_path = scratch_path / "work"
            input_path = scratch_path / "input"
            shutil.copytree(source_path, work_path, symlinks=True)
            input_path.mkdir()
            shutil.copy2(job_dir / "job.json", input_path / "job.json")
            shutil.copy2(scenario_path, input_path / "scenario.json")
            # Dedicated Docker VMs may share only the jobs root. Copy the host
            # probe into the existing read-only input mount, never from the job.
            shutil.copy2(probe_path, input_path / "probe.py")
            job_mount = f"type=bind,src={input_path},dst=/input,readonly"
            work_mount = f"type=bind,src={work_path},dst=/work"
            run_command = [
                "docker", "run", "--pull", "never", "--name", container, *labels,
                # Override Docker client proxy injection, including embedded credentials.
                *(arg for key in ("HTTP_PROXY", "HTTPS_PROXY", "FTP_PROXY", "ALL_PROXY", "NO_PROXY")
                  for name in (key, key.lower()) for arg in ("--env", f"{name}=")),
                "--network", "none", "--cpus", "1", "--memory", "850m",
                "--shm-size", "512m", "--user", "rlm", "--workdir", "/work",
                "--mount", job_mount, "--mount", work_mount,
                "--mount", f"type=volume,src={volume},dst=/home/rlm/.rlm-state",
                image_id, "bash", "-c",
                "exec python3 /input/probe.py /input/job.json /input/scenario.json",
            ]
            stdout = _run_container(run_command, timeout)
        result = _last_json_line(stdout)
        if result.get("run_id") != run_id:
            raise WorkerError("Probe result run_id does not match job.json")
        if result.get("status") != "passed":
            raise WorkerError("Probe did not report status 'passed'")
        result["image_id"] = image_id
        report = result
    except Exception as exc:
        report = {
            "run_id": job.get("run_id") if isinstance(job, dict) else None,
            "status": "failed",
            "error": str(exc),
        }
        if image_id:
            report["image_id"] = image_id
        try:
            _write_report(job_dir, report)
        except OSError as write_exc:
            raise WorkerError(f"{exc}; could not persist report: {write_exc}") from exc
        if isinstance(exc, WorkerError):
            raise
        raise WorkerError(str(exc)) from exc
    finally:
        cleanup_errors: list[str] = []
        if container:
            try:
                _cleanup_container(container, owner)
            except WorkerError as exc:
                cleanup_errors.append(str(exc))
        if volume and volume_created:
            try:
                _cleanup_volume(volume, owner)
            except WorkerError as exc:
                cleanup_errors.append(str(exc))
        if cleanup_errors:
            if "report" in locals() and report.get("status") == "passed":
                report = {**report, "status": "failed", "cleanup_errors": cleanup_errors}
                _write_report(job_dir, report)
            raise WorkerError("Worker cleanup failed: " + "; ".join(cleanup_errors))
    _write_report(job_dir, report)
    return report
