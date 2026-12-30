"""Manage long-lived, Docker workers for isolated harness builds."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any

from . import LEGACY_WORKER_LABEL, WORKER_LABEL
from ..harness.task_events import EVENT_ID
from .fsutil import RUN_ID

MAX_WORKERS = 4
WORKER_CPUS = 2
WORKER_GIB = 4
WORKER_MIB = WORKER_GIB * 1024
_IMAGE_ID_RE = re.compile(r"^sha256:[0-9a-f]{64}$")
_OWNER_RE = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9_.-]{0,99}$")
_PROXY_NAMES = ("HTTP_PROXY", "HTTPS_PROXY", "FTP_PROXY", "ALL_PROXY", "NO_PROXY")
_ENGINE_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9:_.-]{0,199}$")
_CONTAINER_ID_RE = re.compile(r"^[0-9a-f]{64}$")
# Live states from this version on record the engine before a worker can exist.
ENGINE_RECORD_VERSION = 3


class DockerError(RuntimeError):
    """A Docker worker operation failed or could not be verified."""


class Docker:
    """Docker client pinned to one named local Unix-socket context."""

    def __init__(self, context: str):
        if not isinstance(context, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,99}", context):
            raise DockerError("Invalid Docker context name")
        executable = shutil.which("docker")
        if not executable:
            raise DockerError("Docker executable was not found")
        self.executable = str(Path(executable).resolve())
        self.context = context
        raw = self._call(self.executable, "context", "inspect", context, "--format",
                         "{{json .Endpoints.docker.Host}}")
        try:
            endpoint = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise DockerError("Docker context returned an invalid endpoint") from exc
        if not isinstance(endpoint, str) or not endpoint.startswith("unix://") or not endpoint[7:].startswith("/"):
            raise DockerError("Docker context must resolve to a local Unix socket")
        self.endpoint = endpoint

    @classmethod
    def review_defaults(cls, context: str, image: str) -> tuple[str, str]:
        """Resolve blank Build Manager inputs locally, then freeze the selection for review."""
        if not context:
            executable = shutil.which("docker")
            if not executable:
                raise DockerError("Install Docker and start a local engine. See docs/guides/isolated-docker-builds.md.")
            contexts = cls._call(executable, "context", "ls", "--format", "{{.Name}}").splitlines()
            dedicated = "colima-rlm-builds"
            context = dedicated if dedicated in contexts else cls._call(executable, "context", "show")
        if not _IMAGE_ID_RE.fullmatch(image):
            reference = image or "rlm-base:latest"
            if reference.startswith("-") or any(c.isspace() for c in reference):
                raise DockerError("Enter a local image name:tag, digest or full image ID")
            docker = cls(context)  # Reject remote endpoints before inspecting an image.
            try:
                image = docker._run("image", "inspect", reference, "--format", "{{.Id}}")
            except DockerError as exc:
                raise DockerError(
                    f"Could not find the selected RLM image on {context}. Start the engine and install "
                    "the local image, or check Advanced Docker settings."
                ) from exc
            if not _IMAGE_ID_RE.fullmatch(image):
                raise DockerError("Docker did not return a pinned image ID.")
        # The coordinator checks image compatibility and capacity again at check and launch.
        return context, image

    def _base(self) -> list[str]:
        return [self.executable, "--host", self.endpoint]

    @staticmethod
    def _call(*command: str, timeout: int = 30) -> str:
        try:
            result = subprocess.run(
                list(command), stdin=subprocess.DEVNULL, capture_output=True, text=True,
                timeout=timeout, check=False,
            )
        except (OSError, subprocess.TimeoutExpired):
            raise DockerError("Docker command could not complete") from None
        if result.returncode:
            # Docker output can contain paths, environment values, or service data.
            raise DockerError(f"Docker command failed (exit {result.returncode})")
        return result.stdout.strip()

    def _run(self, *args: str, timeout: int = 30) -> str:
        return self._call(*self._base(), *args, timeout=timeout)

    def _job(self, job: dict[str, Any], owner: str) -> tuple[str, str]:
        if not isinstance(job, dict) or not isinstance(job.get("run_id"), str) or not RUN_ID.fullmatch(job["run_id"]):
            raise DockerError("Invalid job run_id")
        if not isinstance(owner, str) or not _OWNER_RE.fullmatch(owner):
            raise DockerError("Invalid worker owner")
        return job["run_id"], f"rlm-build-{job['run_id'][4:]}"

    def image(self, image: str) -> str:
        """Resolve and validate a pinned, already-local RLM worker image."""
        if not isinstance(image, str) or not image or image.startswith("-"):
            raise DockerError("Invalid local RLM image reference")
        raw = self._run("image", "inspect", image)
        try:
            data = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise DockerError("Docker returned malformed image inspection data") from exc
        if not isinstance(data, list) or len(data) != 1 or not isinstance(data[0], dict):
            raise DockerError("Docker did not resolve exactly one local image")
        info = data[0]
        image_id = info.get("Id")
        config = info.get("Config")
        if not isinstance(image_id, str) or not _IMAGE_ID_RE.fullmatch(image_id) or not isinstance(config, dict):
            raise DockerError("Image is not a content-addressed local image")
        labels = config.get("Labels") or {}
        if config.get("User") != "rlm" or config.get("Entrypoint") != ["/usr/bin/tini", "--", "/usr/local/bin/rlm-entrypoint"]:
            raise DockerError("Image is not a supported RLM worker image")
        if "RLM_STATE_DIR=/home/rlm/.rlm-state" not in (config.get("Env") or []):
            raise DockerError("RLM image does not support private worker state")
        # A digest is required so a mutable tag cannot change between validation and launch.
        if not re.fullmatch(r"(?:[^@\s]+@)?sha256:[0-9a-f]{64}", image):
            raise DockerError("Pin the worker image by digest or image ID")
        if labels and labels.get("org.rlm-base.image") not in (None, "worker"):
            raise DockerError("Image label does not identify an RLM worker")
        return image_id

    def capacity(self) -> tuple[int, int]:
        """Return daemon CPU count and total memory in MiB."""
        raw = self._run("info", "--format", "{{json .}}")
        try:
            info = json.loads(raw)
            cpus, memory = int(info["NCPU"]), int(info["MemTotal"])
        except (json.JSONDecodeError, KeyError, TypeError, ValueError) as exc:
            raise DockerError("Docker daemon returned invalid capacity data") from exc
        if cpus < 1 or memory < 1:
            raise DockerError("Docker daemon reported unusable capacity")
        return cpus, memory // (1024 * 1024)

    def engine_id(self) -> str:
        """The daemon's own ID. A context name can be repointed at another engine."""
        engine = self._run("info", "--format", "{{.ID}}")
        if not _ENGINE_ID_RE.fullmatch(engine):
            raise DockerError("Docker daemon did not report an engine ID")
        return engine

    def occupied(self) -> int:
        """Count current and retained legacy workers, including stopped ones."""
        ids = set()
        for label in (WORKER_LABEL, LEGACY_WORKER_LABEL):
            raw = self._run("ps", "--all", "--quiet", "--filter", f"label={label}.run-id")
            ids.update(line.strip() for line in raw.splitlines() if line.strip())
        return len(ids)

    @staticmethod
    def _matches(labels, owner, run_id):
        # Never combine label families or ignore conflicting new ownership.
        prefix = WORKER_LABEL if any(k.startswith(WORKER_LABEL + ".") for k in labels) else LEGACY_WORKER_LABEL
        return labels.get(f"{prefix}.owner") == owner and labels.get(f"{prefix}.run-id") == run_id

    def _inspect(self, container: str) -> dict[str, Any] | None:
        try:
            result = subprocess.run([*self._base(), "container", "inspect", container],
                                    capture_output=True, text=True, timeout=30, check=False)
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise DockerError("Docker inspection could not complete") from exc
        if result.returncode:
            if "no such container" in (result.stderr or "").lower():
                return None
            raise DockerError(f"Docker inspection failed (exit {result.returncode})")
        try:
            data = json.loads(result.stdout)
        except json.JSONDecodeError as exc:
            raise DockerError("Docker returned malformed container inspection data") from exc
        if not isinstance(data, list) or len(data) != 1 or not isinstance(data[0], dict):
            raise DockerError("Docker returned an unexpected container inspection result")
        return data[0]

    def _locate(self, job: dict[str, Any], owner: str, record: dict[str, Any] | None) -> tuple[str, dict | None]:
        """Find this job's worker. ``None`` means absent only when it is tied to the launch.

        ``record`` is the live state. Its engine and container IDs prove that "no such
        container" comes from the engine that started the worker. Without them, for a
        state written before they were recorded, absence is unknown.

        The recorded container ID is looked up first: a worker renamed since launch is
        still present. The name is a fallback only when neither finds the worker.
        """
        run_id, name = self._job(job, owner)
        engine = container = None
        if record is not None:
            engine, container = record.get("daemon_id"), record.get("container_id")
            if engine is not None and (not isinstance(engine, str) or not _ENGINE_ID_RE.fullmatch(engine)):
                raise DockerError("Recorded Docker engine ID is invalid")
            if container is not None and (engine is None or not isinstance(container, str)
                                          or not _CONTAINER_ID_RE.fullmatch(container)):
                raise DockerError("Recorded worker container ID is invalid")
            if engine is not None and self.engine_id() != engine:
                raise DockerError("The Docker context now points at a different engine")
        info = self._inspect(container) if container is not None else None
        if info is not None and info.get("Id") != container:
            raise DockerError("Worker container differs from the one launched")
        if info is None:
            info = self._inspect(name)
        if info is None:
            if record is not None and engine is None and (
                    type(record.get("version")) is not int or record["version"] < ENGINE_RECORD_VERSION):
                raise DockerError("Cannot tie a missing worker to its launch")
            return run_id, None
        if not self._matches((info.get("Config") or {}).get("Labels") or {}, owner, run_id):
            raise DockerError("Worker ownership check failed")
        if container is not None and info.get("Id") != container:
            raise DockerError("Worker container differs from the one launched")
        return run_id, info

    def _owned(self, job: dict[str, Any], owner: str, *, running: bool = False) -> tuple[str, str]:
        run_id, container = self._job(job, owner)
        info = self._inspect(container)
        if info is None:
            raise DockerError("Worker container does not exist")
        labels = (info.get("Config") or {}).get("Labels") or {}
        if not self._matches(labels, owner, run_id):
            raise DockerError("Worker ownership check failed")
        if running and not (info.get("State") or {}).get("Running"):
            raise DockerError("Worker container is not running")
        return run_id, container

    def start(self, directory: Path, job: dict[str, Any], image_id: str, owner: str) -> str:
        """Start the worker and return its full container ID for the live state."""
        run_id, container = self._job(job, owner)
        if not _IMAGE_ID_RE.fullmatch(image_id):
            raise DockerError("Worker image must be a validated image ID")
        root = Path(directory).resolve(strict=True)
        work, scenario = root / "work", root / "scenario.json"
        if (not work.is_dir() or work.is_symlink() or not scenario.is_file()
                or scenario.is_symlink() or any(c in str(root) for c in (",", "\n", '"'))):
            raise DockerError("Worker directory must contain work/ and scenario.json")
        if self._inspect(container) is not None:
            raise DockerError("Refusing to replace a pre-existing worker container")
        # --rm: a worker that exits or is killed takes its writable layer, and the
        # key in ~/.rlm-env, with it. Recovery never reads a stopped worker: every
        # worker operation requires it running, and evidence is in the bind mount.
        args = ["run", "--detach", "--rm", "--pull", "never", "--name", container,
                "--label", f"{WORKER_LABEL}.owner={owner}", "--label", f"{WORKER_LABEL}.run-id={run_id}",
                "--network", "bridge", "--cpus", str(WORKER_CPUS), "--memory", f"{WORKER_GIB}g", "--shm-size", "1g",
                "--cap-drop", "ALL", "--security-opt", "no-new-privileges", "--log-driver", "none",
                "--workdir", "/work", "--mount", f"type=bind,src={work},dst=/work",
                "--mount", f"type=bind,src={scenario},dst=/scenario.json,readonly",
                "--tmpfs", "/home/rlm/.rlm-state:rw,noexec,nosuid,size=512m,mode=1777",
                # Temporary data plans hold an org access token while a load runs.
                "--tmpfs", "/tmp:rw,nosuid,nodev,size=1g,mode=1777"]
        for key in _PROXY_NAMES:
            args.extend(("--env", f"{key}=", "--env", f"{key.lower()}="))
        args.extend((image_id, "serve"))
        self._run(*args, timeout=60)
        self._owned(job, owner, running=True)
        worker_id = (self._inspect(container) or {}).get("Id")
        if not isinstance(worker_id, str) or not _CONTAINER_ID_RE.fullmatch(worker_id):
            raise DockerError("Worker inspection did not return a container ID")
        # The entrypoint wires up the CLI homes and generates the CCI key.
        # Verify mounts as the image user before consuming a Hub signup.
        self._run("exec", container, "sh", "-ec",
                  "test -r /scenario.json && test -r /work/cumulusci.yml && test -w /work && "
                  "mkdir -p /work/.harness && test -w /work/.harness")
        # Do not transfer scratch credentials until startup has finished.
        self._run("exec", container, "sh", "-c",
                  'for n in $(seq 1 50); do test -s "$HOME/.rlm-env" && '
                  'test -L "$HOME/.sf" && test -L "$HOME/.cumulusci" && exit 0; '
                  'sleep 0.2; done; exit 1')
        return worker_id

    def worker_sf(self, job: dict[str, Any], owner: str) -> list[str]:
        _, container = self._owned(job, owner, running=True)
        return [*self._base(), "exec", "-i", "-w", "/work", container, "sf"]

    def exec(self, job: dict[str, Any], owner: str, command: list[str], data: str | None = None,
             timeout: float = 60) -> str:
        _, container = self._owned(job, owner, running=True)
        if not isinstance(command, list) or not command or any(not isinstance(part, str) for part in command):
            raise DockerError("Worker command must be a non-empty string list")
        try:
            result = subprocess.run([*self._base(), "exec", "-i", "-w", "/work", container, *command],
                                    input=data, capture_output=True, text=True, timeout=timeout, check=False,
                                    env={})
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise DockerError("Worker command could not complete") from exc
        if result.returncode:
            raise DockerError(f"Worker command failed (exit {result.returncode})")
        return result.stdout

    def launch(self, job: dict[str, Any], owner: str, attempt: int, *,
               stop_after_step: int | None = None, no_stop_after_step: bool = False,
               adopt_scratch_id: str | None = None) -> None:
        run_id, container = self._owned(job, owner, running=True)
        if type(attempt) is not int or attempt < 1:
            raise DockerError("Attempt number must be a positive integer")
        if stop_after_step is not None and (type(stop_after_step) is not int or stop_after_step < 1):
            raise DockerError("Stop step must be a positive integer")
        if no_stop_after_step and stop_after_step is not None:
            raise DockerError("Choose either a stop step or no stop")
        mode = "resume" if attempt > 1 else "run"
        if adopt_scratch_id is not None and (
            attempt != 1 or not re.fullmatch(r"00D[A-Za-z0-9]{12}(?:[A-Za-z0-9]{3})?", adopt_scratch_id)
        ):
            raise DockerError("Adoption requires a scratch ID and a new run")
        script = r'''set -eu
umask 077
id=$1; scenario=$2; action=$3; attempt=$4; stop_mode=$5; stop_step=$6; scratch_id=${7:-}
test -s /home/rlm/.rlm-env
mkdir -p .harness
started=.harness/attempt-$attempt.started
finished=.harness/attempt-$attempt.finished
exitfile=.harness/attempt-$attempt.exit
if test -e "$started" || test -e "$finished" || test -e "$exitfile"; then exit 1; fi
# Bash noclobber uses exclusive creation for a missing regular file.
# A concurrent cleanup can win this race and prevent a delayed launch.
start_time=$(date -u +%Y-%m-%dT%H:%M:%SZ)
(set -C; printf '%s\n' "$start_time" > "$started") || exit 1
set +e
export RLM_BUILD_ATTEMPT="$attempt"
export RLM_CCI_PYTHON=/opt/pipx/venvs/cumulusci/bin/python
set -- "$action" --scenario "$scenario" --scenarios-file /scenario.json --run-id "$id" --keep-orgs --format json
if test -n "$scratch_id"; then set -- "$@" --adopt-scratch-id "$scratch_id"; fi
if test "$stop_mode" = step; then set -- "$@" --stop-after-step "$stop_step"; fi
if test "$stop_mode" = clear; then set -- "$@" --no-stop-after-step; fi
python3 -u scripts/build_harness/harness.py "$@" > ".harness/attempt-$attempt.console" 2>&1
code=$?
set -e
date -u +%Y-%m-%dT%H:%M:%SZ > "$finished.tmp"
mv "$finished.tmp" "$finished"
printf '%s\n' "$code" > "$exitfile.tmp"
mv "$exitfile.tmp" "$exitfile"
exit 0
'''
        scenario = job.get("scenario_id")
        if not isinstance(scenario, str) or not EVENT_ID.fullmatch(scenario):
            raise DockerError("Invalid scenario ID")
        if no_stop_after_step:
            stop_mode, stop_step = "clear", ""
        elif stop_after_step is not None:
            stop_mode, stop_step = "step", str(stop_after_step)
        else:
            stop_mode, stop_step = "default", ""
        self._run("exec", "-d", "-w", "/work", container, "bash", "-c", script,
                  "rlm-worker", run_id, scenario, mode, str(attempt), stop_mode, stop_step,
                  *([adopt_scratch_id] if adopt_scratch_id else []), timeout=30)

    def metrics(self, job: dict[str, Any], owner: str) -> dict[str, int | float]:
        _, container = self._owned(job, owner, running=True)
        values = self._run("exec", container, "bash", "-lc",
                           "cat /sys/fs/cgroup/memory.current /sys/fs/cgroup/memory.peak /sys/fs/cgroup/memory.events /sys/fs/cgroup/cpu.stat")
        lines = values.splitlines()
        try:
            current, peak = int(lines[0]), int(lines[1])
            rest = [line.split() for line in lines[2:]]
            memory_events = {key: value for key, value, *_ in rest if key in {"oom", "oom_kill", "oom_group_kill"}}
            cpu = {key: value for key, value, *_ in rest if key in {"usage_usec"}}
            return {"ram_mib": current // (1024 * 1024), "peak_mib": peak // (1024 * 1024),
                    "oom_kills": int(memory_events.get("oom_kill", "0")),
                    "cpu_seconds": int(cpu["usage_usec"]) / 1_000_000}
        except (ValueError, KeyError, IndexError) as exc:
            raise DockerError("Worker cgroup metrics are malformed") from exc

    def idle_worker(self, job: dict[str, Any], owner: str, *, record: dict[str, Any] | None = None) -> str | None:
        """An idle service runs only tini and sleep. Detached builds have extra processes."""
        _, info = self._locate(job, owner, record)
        if info is None:
            return None
        worker = info.get("Id")
        status = (info.get("State") or {}).get("Status")
        if not isinstance(worker, str) or not worker:
            raise DockerError("Worker identity unavailable")
        if status == "running":
            # Docker needs the PID column to identify the container's processes.
            processes = self._run("top", worker, "-eo", "pid,comm").splitlines()[1:]
            names = [line.split(maxsplit=1)[-1] for line in processes if line.strip()]
            if sorted(names) != ["sleep", "tini"]:
                raise BlockingIOError("Worker is active")
        elif status not in ("created", "exited", "dead"):
            raise DockerError("Cannot establish worker inactivity")
        return worker

    def remove(self, job: dict[str, Any], owner: str, *, idle_id: str | None = None,
               record: dict[str, Any] | None = None) -> None:
        if idle_id is not None:
            if self.idle_worker(job, owner, record=record) != idle_id:
                raise DockerError("Worker changed during pruning")
            self._remove_id(idle_id)
            return
        _, info = self._locate(job, owner, record)
        if info is None:
            return
        container_id = info.get("Id")
        if not isinstance(container_id, str) or not container_id:
            raise DockerError("Worker inspection did not return a container ID")
        self._remove_id(container_id)

    def _remove_id(self, container_id: str) -> None:
        self._run("rm", "--force", container_id)
        if self._inspect(container_id) is not None:
            raise DockerError("Worker removal could not be verified")
