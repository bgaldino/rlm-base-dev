"""Coordinate isolated scratch builds without sharing CLI homes."""

from __future__ import annotations

import fcntl
import hashlib
import json
import os
import re
import shutil
import sys
import threading
import time
import uuid
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from datetime import datetime
from pathlib import Path

from .admission import pending_hubs, registry_lock, release, reservation, reserve, snapshot_claims
from .lifecycle import Timeline, safe_reason
from .features import stage_features, verify_features
from .verification import require_flags, validate as validate_verification
from .hub_compat import check_hub_compatibility
from .statuses import signup_rejected
from .host_signup import SignupRejected, confirm_signup, create_scratch
from .live_auth import Salesforce, SalesforceError, register_worker_scratch
from .live_docker import Docker, DockerError, ENGINE_RECORD_VERSION, MAX_WORKERS, WORKER_CPUS, WORKER_MIB
from .fsutil import atomic_write_json, builds_base, digest
from .readiness import read_back
from .spec import (attempt_marker, materialize_work, runner_path, step_names, supports_step_control, validate_job,
                   validate_released_inputs, validate_scratch_steps)
from ..harness.io import now_utc as stamp
from ..harness.step_control import resume_boundary, validate_stop_after_step
from .telemetry import Monitor

CREATES = {"check", "run"}


def host_sf() -> list[str]:
    sf = shutil.which("sf")
    if not sf:
        raise ValueError("Install the Salesforce CLI on the host")
    # The auth pipe deliberately strips the parent environment. Do not forward
    # overrides for credentials, default orgs, proxies or Node options. A Linux
    # keyring (libsecret) is reached over the session bus, so forward only the
    # bus address and runtime dir, which select a socket and carry no secret.
    path = os.pathsep.join([str(Path(sf).absolute().parent), "/opt/homebrew/bin", "/usr/local/bin",
                            "/usr/bin", "/bin", "/usr/sbin", "/sbin"])
    bus = [f"{k}={os.environ[k]}" for k in ("DBUS_SESSION_BUS_ADDRESS", "XDG_RUNTIME_DIR")
           if sys.platform.startswith("linux") and os.environ.get(k)]
    return ["/usr/bin/env", f"HOME={Path.home()}", f"PATH={path}", *bus, "SF_DISABLE_LOG_FILE=true",
            "SF_DISABLE_TELEMETRY=true", "SF_DISABLE_AUTOUPDATE=true", str(Path(sf).absolute())]


def write_state(directory, state):
    atomic_write_json(directory / "live.json", state)


def _lock(stack, path, mode, wait=0.0):
    """Take an exclusive lock. ``wait`` retries briefly: the launcher's ownership
    check holds a shared lock on job.json for an instant, which is not a second coordinator."""
    if path.is_symlink():
        raise ValueError("Cannot lock a symlink")
    handle = stack.enter_context(path.open(mode))
    deadline = time.monotonic() + wait
    while True:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return
        except BlockingIOError as exc:
            if time.monotonic() >= deadline:
                raise ValueError(f"Already in use: {path.name}") from exc
            time.sleep(0.1)


def _inside(directory, relative):
    path = directory / relative
    if path.resolve() != path:
        raise ValueError("Unexpected link in worker output")
    return path


def _drop_checkout(directory):
    """Keep the host-side harness evidence, discard only the disposable working tree."""
    work = _inside(directory, "work")
    for item in work.iterdir():
        if item.name == ".harness":
            continue
        if item.is_symlink() or not item.is_dir():
            item.unlink()
        else:
            shutil.rmtree(item)


class Build:
    def __init__(self, directory, job, docker, host, state, base, stop, timeout, timeline=None,
                 signup_slots=None):
        self.directory, self.job, self.docker = directory, job, docker
        self.host, self.state, self.base = host, state, base
        self.stop, self.timeout = stop, timeout
        self.timeline = timeline or Timeline(directory, state.get("attempt", 1))
        self.phase = "admission"
        self.owner = state["owner"]
        self.alias = state["host_alias"]
        self.monitor = Monitor(directory, job, self.emit)
        self.signup_slots = signup_slots

    def set_phase(self, phase):
        self.phase = phase
        self.timeline.enter(phase)

    def emit(self, line):
        print(f"[{self.alias}] {line}", file=sys.stderr, flush=True)

    def record(self, status, **extra):
        if status == "passed":
            self.state.pop("reason", None)
        self.state.update(extra, status=status, updated_at=stamp())
        write_state(self.directory, self.state)
        self.monitor.poll()

    def sf(self):
        return Salesforce(self.host, self.docker.worker_sf(self.job, self.owner))

    def start(self):
        self.set_phase("checkout")
        # Cancellation releases the reservation under this same lock. Once
        # live.json exists it is too late to cancel an undispatched job.
        with registry_lock(self.base):
            claim = reservation(self.base, self.directory)
            if not claim or claim["owner"] != self.owner:
                return False
            self.record("starting")
        materialize_work(self.directory, self.job)
        self.set_phase("container_start")
        # A second coordinator may have taken the last slot during checkout.
        # Hold the lock until the new container is visible to Docker.occupied().
        with registry_lock(self.base):
            _capacity(self.docker, 1)
            # Record the engine before a worker can exist, so a repointed context
            # reads as unknown rather than as a worker that is gone.
            self.record("starting", daemon_id=self.docker.engine_id())
            container_id = self.docker.start(self.directory, self.job, self.state["image_id"], self.owner)
            self.record("starting", container_id=container_id)
        # Keep the alias lease, but run scratch creation outside the cross-job
        # registry lock. A dispatched signup must not be replayed.
        self.set_phase("signup_queue")
        with self.signup_slots:
            if self.stop.is_set():
                raise InterruptedError("Interrupted before signup")
            self.set_phase("signup")
            identity = create_scratch(
                self.host, self.directory, self.job, self.state["hub_id"],
                before_request=lambda: self.record("starting", signup_started_at=stamp()),
                # Durable before the reply is judged, so recovery can match on it.
                on_request_id=lambda request: self.record("starting", signup_id=request),
            )
            self.record("starting", identity=identity, host_verified=True, signup_completed_at=stamp())
        _settle_build_claim(self, self.base)
        return self.adopt()

    def adopt(self):
        self.set_phase("scratch_adoption")
        sf = self.sf()
        sf.provision_worker(self.job, self.state["identity"], self.state["hub_id"])
        identity = self.state["identity"]
        register_worker_scratch(self.docker, self.job, self.owner, identity)
        data = dict(org_alias=self.job["org_alias"], worker_sf_alias=self.job.get("worker_sf_alias", self.alias),
                    username=identity["username"], org_id=identity["org_id"], days=self.job["days"],
                    created_at=self.state["signup_started_at"])
        self.docker.exec(self.job, self.owner, [
            "bash", "-c", 'test -n "$CUMULUSCI_KEY" && exec /opt/pipx/venvs/cumulusci/bin/python '
            '-m scripts.build_harness.isolated.host_adoption'
        ], data=json.dumps(data))
        self.record("starting", scratch_adopted=True)
        if self.stop.is_set():
            raise RuntimeError("Interrupted before launch")
        return True

    def launch(self, attempt, stop_after_step=None, no_stop_after_step=False):
        self.set_phase("harness_launch")
        # Persist launch intent before Docker so a timeout cannot replay an attempt.
        for field in ("reason", "exit_code", "summary", "retained"):
            self.state.pop(field, None)
        extra = {}
        if attempt == 1:
            extra["adopt_scratch_id"] = self.state["identity"]["org_id"]
        self.record("running", attempt=attempt, launch_time=stamp(), dispatched=True, exclusive_start=True)
        if stop_after_step is not None or no_stop_after_step:
            extra.update(stop_after_step=stop_after_step, no_stop_after_step=no_stop_after_step)
        self.docker.launch(self.job, self.owner, attempt, **extra)

    def wait(self):
        self.phase = "monitor"
        self.timeline.enter("build" if self.state.get("signup_completed_at") else "monitor")
        marker = attempt_marker(self.directory, self.state["attempt"], "exit")
        launch = attempt_marker(self.directory, self.state["attempt"], "started")
        started = time.monotonic()
        deadline = started + self.timeout
        sample_at = 0
        while True:
            now = time.monotonic()
            finished = _inside(self.directory, marker).is_file()
            metrics = None
            if now >= sample_at or finished:
                try:
                    metrics = self.docker.metrics(self.job, self.owner)
                    if self.state.pop("metrics_unavailable", None):
                        write_state(self.directory, self.state)
                except DockerError:
                    # An unavailable counter must not block handoff. If the
                    # worker itself is gone, fail closed and keep the evidence.
                    self.docker.worker_sf(self.job, self.owner)
                    if not self.state.get("metrics_unavailable"):
                        self.emit("Warning: worker resource counters unavailable")
                        self.state["metrics_unavailable"] = True
                        write_state(self.directory, self.state)
                sample_at = now + 30
            self.monitor.poll(metrics)
            if finished:
                self.monitor.drain()
                return int(_inside(self.directory, marker).read_text().strip())
            if now - started > 90 and not _inside(self.directory, launch).is_file():
                self.set_phase("missing_launch_marker")
                raise TimeoutError("Could not confirm harness startup")
            if self.stop.is_set():
                raise InterruptedError("Operator detached")
            if now >= deadline:
                raise TimeoutError("Detached from worker")
            self.stop.wait(2)

    def identify(self, sf):
        self.set_phase("scratch_identity")
        identity = sf.identify(self.job, self.state["hub_id"])
        if self.state.get("identity", identity) != identity:
            raise ValueError("Scratch identity changed")
        return identity

    def finish(self, code):
        summary = self.monitor.summary()
        summary.pop("status", None)
        self.record("verifying", exit_code=code, summary=summary)
        self.set_phase("worker_connection")
        sf = self.sf()
        identity = self.identify(sf)
        # Never import anything back from a worker, including a legacy worker.
        sf.verify(self.alias, identity)
        if self.state.get("host_create"):
            sf.verify_worker_login(self.job, identity, allow_personas=True)
        if code == 4:
            checkpoint_path = _inside(self.directory, f"work/.harness/runs/{self.job['run_id']}/scenarios/"
                                                      f"{self.job['scenario_id']}/checkpoint.json")
            try:
                checkpoint = json.loads(checkpoint_path.read_text())
            except (OSError, ValueError) as exc:
                raise ValueError("Harness reported pause without a valid checkpoint") from exc
            if checkpoint.get("paused") is not True or checkpoint.get("attempt") != self.state["attempt"]:
                raise ValueError("Harness pause checkpoint does not match this attempt")
            self.record("paused", paused_after_step=checkpoint.get("paused_after_step"),
                        resume_from_step=checkpoint.get("resume_from_step"), retained=True)
            return
        if code:
            self.record("failed", reason="harness", retained=True)
            return
        self.set_phase("readiness")
        proof = read_back(self.docker, self.directory, self.job, self.owner, identity)
        self.record("verifying", readiness=proof)
        if self.state.get("feature_checks"):
            self.set_phase("feature_checks")
            self.state["features"] = verify_features(
                self.directory, self.job, self.host, identity, self.state.get("verification"))
        self.record("verifying", verified=True)
        self.cleanup()

    def cleanup(self):
        self.set_phase("before_cleanup")
        if self.state.get("dispatched") and not self.state.get("no_creation"):
            if not self.state.get("host_verified"):
                raise ValueError("Worker may hold the only scratch login")
            Salesforce(self.host).verify(self.alias, self.state["identity"])
            if "exit_code" not in self.state and not self.state.get("launch_cancelled"):
                if not self.state.get("exclusive_start"):
                    raise ValueError("Worker may still be running")
                # Compete atomically with the worker shell for this attempt's
                # start marker. A delayed docker exec must never start after
                # cleanup was authorized, and a running attempt always wins.
                attempt = self.state["attempt"]
                if _inside(self.directory, attempt_marker(self.directory, attempt, "exit")).exists():
                    raise ValueError("Collect the worker result with recover")
                try:
                    with _inside(self.directory, attempt_marker(self.directory, attempt, "started")).open("x") as marker:
                        marker.write("cancelled\n")
                except FileExistsError:
                    raise ValueError("Worker has started. Use recover before cleanup.") from None
                self.state["launch_cancelled"] = True
        self.state.update(cleanup_pending=True)
        write_state(self.directory, self.state)
        self.set_phase("worker_cleanup")
        self.docker.remove(self.job, self.owner, record=self.state)
        self.set_phase("post_cleanup_verification")
        if self.state.get("host_verified"):
            Salesforce(self.host).verify(self.alias, self.state["identity"])
        if self.state.get("verified") or self.state.get("no_creation") or self.state.get("host_create"):
            self.set_phase("checkout_cleanup")
            if (self.directory / "work").exists():
                _drop_checkout(self.directory)
        self.record("passed" if self.state.get("verified") else "failed",
                    cleanup_pending=False, retained=False, disposed_at=stamp())
        if self.state["status"] == "passed":
            self._release_source()

    def _release_source(self):
        """Drop reproducible inputs only after a durable pass and worker disposal."""
        source = self.job.get("source", {})
        if ("build_inputs" not in self.job or source.get("include_local") is not False
                or source.get("changed_files") != [] or not shutil.rmtree.avoids_symlink_attacks):
            return
        try:
            # Retain a changed checkout for inspection. Commit the receipt before
            # removal so a partial cleanup cannot invalidate the successful build.
            released = dict(self.state, source_released=True)
            validate_released_inputs(self.directory, released)
            validate_job(self.directory)
            write_state(self.directory, released)
            self.state.update(source_released=True)
            shutil.rmtree(_inside(self.directory, "source"))
            if "runner_digest" in self.job:
                shutil.rmtree(_inside(self.directory, "runner"))
        except (OSError, ValueError, KeyError, TypeError, RuntimeError):
            self.emit("Warning: source cleanup incomplete. Inspect retained artifacts before pruning.")

    def recover_signup(self, continue_signup):
        """Reconcile an existing request. Only an exact opt-in starts the build."""
        if signup_rejected(self.state):
            self.cleanup()
            return
        if self.state.get("host_verified") and not self.state.get("dispatched"):
            if self.state.get("reconciled"):
                identity = self.state.get("identity", {})
                if continue_signup and not self.state.get("signup_id"):
                    raise ValueError("No saved signup request ties the alias to this job")
                if continue_signup and continue_signup != identity.get("org_id"):
                    raise ValueError("Recovered org ID differs from requested signup")
                if not continue_signup:
                    self.cleanup()
                    return
            self.adopt()
            self.launch(1, self.state.get("stop_after_step"), self.state.get("stop_origin") == "cleared")
            self.finish(self.wait())
            return
        if self.state.get("signup_started_at") and not self.state.get("host_verified"):
            self.set_phase("signup_reconciliation")
            # Without the request ID the alias may name another org, for example
            # one an earlier rejection left behind. Never launch on that alone.
            if continue_signup and not self.state.get("signup_id"):
                raise ValueError("No saved signup request ties the alias to this job")
            identity = confirm_signup(self.host, self.job, self.state["hub_id"],
                                      datetime.fromisoformat(self.state["signup_started_at"]),
                                      None, self.state.get("signup_id"))
            if continue_signup:
                if identity["org_id"] != continue_signup:
                    raise ValueError("Recovered org ID differs from requested signup")
                self.state.pop("reason", None)
                self.record("starting", identity=identity, host_verified=True,
                            reconciled=True, signup_completed_at=stamp())
                _settle_build_claim(self, self.base)
                self.adopt()
                self.launch(1, self.state.get("stop_after_step"), self.state.get("stop_origin") == "cleared")
                self.finish(self.wait())
                return
            self.record("failed", identity=identity, host_verified=True, reconciled=True,
                        signup_completed_at=stamp())
            _settle_build_claim(self, self.base)
        self.cleanup()

    def execute(self, action, stop_after_step=None, no_stop_after_step=False, continue_signup=None):
        try:
            if action == "recover" and not self.state.get("dispatched") and not self.state.get("cleanup_pending"):
                self.recover_signup(continue_signup)
            elif action == "cleanup" or self.state.get("cleanup_pending"):
                self.cleanup()
            else:
                if action == "run":
                    if self.stop.is_set():
                        return {"run_id": self.job["run_id"], "status": "not_started"}
                    if not self.start():
                        return {"run_id": self.job["run_id"], "status": "cancelled"}
                    self.launch(1, stop_after_step, no_stop_after_step)
                elif action == "resume":
                    self.identify(self.sf())
                    self.launch(self.state["attempt"] + 1, stop_after_step, no_stop_after_step)
                elif action == "recover":
                    self.state.pop("reason", None)
                    self.record("running", reattached_at=stamp())
                self.finish(self.wait())
        except Exception as exc:
            # Never serialize a CLI exception, traceback, or raw log fragment.
            reason = safe_reason(f"{self.phase}.{type(exc).__name__}")
            self.emit(f"{self.state['status']} stopped ({reason})")
            if self.state.get("cleanup_pending"):
                self.record("cleanup_failed", reason=reason)
            elif isinstance(exc, SignupRejected):
                if exc.remote_attempt:
                    self.state["signup_rejected_remote"] = True
                else:
                    self.state["no_creation"] = True
                self.record("failed", reason="scratch-signup-rejected", retained=True)
                try:
                    self.cleanup()
                except Exception:
                    self.record("cleanup_failed", reason="scratch-signup-rejected", cleanup_pending=True)
            elif (self.state.get("signup_started_at") and not self.state.get("host_verified")
                  and not self.state.get("dispatched")):
                if isinstance(exc, SalesforceError) and exc.signup_id:
                    self.state["signup_id"] = exc.signup_id
                self.record("recoverable", reason=reason, retained=True)
            elif not self.state.get("dispatched") and not self.state.get("host_verified"):
                self.record("failed", reason=reason)
                try:
                    self.cleanup()
                except Exception:
                    self.record("cleanup_failed", cleanup_pending=True)
            else:
                self.record("recoverable", reason=reason, retained=True)
        self.timeline.enter(self.state["status"], self.state.get("reason"))
        return _result(self.state)


def unresolved_signup(state):
    """A host request needs an explicit choice between starting and releasing."""
    return bool(not signup_rejected(state) and not state.get("disposed_at")
                and state.get("host_create") and state.get("signup_started_at")
                and not state.get("dispatched") and not state.get("cleanup_pending")
                and (not state.get("host_verified") or state.get("reconciled")))


def _result(state):
    fields = ("run_id", "host_alias", "status", "reason", "exit_code", "summary", "readiness", "features",
              "verification", "disposed_at")
    result = {key: state[key] for key in fields if key in state}
    if unresolved_signup(state):
        result["unresolved_signup"] = True
    return result


def _capacity(docker, requested):
    cpu, memory = docker.capacity()
    slots = requested + docker.occupied()
    if slots > MAX_WORKERS:
        raise ValueError("At most four live workers per Docker daemon")
    if cpu < WORKER_CPUS * slots or memory < WORKER_MIB * slots:
        raise ValueError(f"Need {WORKER_CPUS * slots} CPUs and at least {WORKER_MIB * slots} MiB for these workers")


class ResumeBlockedError(ValueError):
    """The original scratch org or checkpoint is not available for resume."""


class HubCapacityError(ValueError):
    """The selected Hub cannot accommodate this batch."""

    def __init__(self, message, *, capacity=None, job_key=None):
        super().__init__(message)
        self.capacity = capacity
        self.job_key = job_key

    @classmethod
    def for_batch(cls, job, info, requested, pending):
        limiting = [limit for limit in ("active", "daily") if info[limit] < requested + pending]
        capacity = dict(active_remaining=info["active"], daily_remaining=info["daily"],
                        requested=requested, pending=pending, limiting=limiting)
        guidance = ("Wait for daily signups to replenish. Deleting orgs will not restore them."
                    if "daily" in limiting else "Wait for active slots to become available.")
        return cls(f"Insufficient Dev Hub capacity for {job['dev_hub']} "
                   f"({info['active']} active slots and {info['daily']} daily signups remaining, "
                   f"{requested} requested, {pending} reserved). {guidance}",
                   capacity=capacity, job_key=job["run_id"])


def _preflight(items, host, docker, workers, base):
    jobs = [job for _, job, _ in items]
    _capacity(docker, min(workers, len(jobs)))
    sf = Salesforce(host)
    claims = snapshot_claims(base, locked_unused={directory for directory, _, _ in items})
    hub_ids, by_id = {}, {}
    for name in dict.fromkeys(job["dev_hub"] for job in jobs):
        observed = sf.preflight(name)
        hub_ids[name] = observed["hub_id"]
        by_id[observed["hub_id"]] = observed
    # Aliases for one Hub all use its latest whole limits response, including
    # the server Date that anchors the propagation grace.
    hubs = {name: by_id[hub_id] for name, hub_id in hub_ids.items()}
    pending = pending_hubs(base, hubs, claims=claims,
                           aliases={job["sf_alias"].casefold() for job in jobs})
    requested = Counter(hubs[j["dev_hub"]]["hub_id"] for j in jobs)
    for job in jobs:
        info = hubs[job["dev_hub"]]
        key = info["hub_id"]
        if min(info["active"], info["daily"]) < requested[key] + pending[key]:
            raise HubCapacityError.for_batch(job, info, requested[key], pending[key])
    for _, job, state in items:
        sf.ensure_free(job["sf_alias"])
    return {name: {key: info[key] for key in ("hub_id", "active", "daily")} for name, info in hubs.items()}


def _load_job(path, lease, *, base, action, context, verification, continue_signup,
              stop_after_step, no_stop_after_step):
    directory = path.resolve(strict=True)
    if directory.stat().st_uid != os.getuid() or directory.stat().st_mode & 0o077:
        raise ValueError("Job directories must be private (0700)")
    _lock(lease, directory / "job.json", "rb", wait=5.0)
    state_path = _inside(directory, "live.json")
    state = None
    if state_path.exists():
        state = json.loads(state_path.read_text())
        if not isinstance(state, dict):
            raise ValueError("Invalid job lifecycle")
    released = state is not None and state.get("source_released")
    job = validate_released_inputs(directory, state) if released else validate_job(directory)
    if (not released and action in CREATES
            and not (runner_path(directory, job) / "isolated/host_adoption.py").is_file()):
        raise ValueError("Captured revision does not support host creation")
    resolved_stop = None if no_stop_after_step else (
        stop_after_step if stop_after_step is not None else job.get("stop_after_step")
    )
    stop_origin = ("cleared" if no_stop_after_step else "command" if stop_after_step is not None
                   else "scenario" if resolved_stop is not None else "none")
    alias_key = hashlib.sha256(job["sf_alias"].casefold().encode()).hexdigest()
    _lock(lease, base / f"alias-{alias_key}.lock", "a")
    job_digest = digest(directory)
    if state is not None:
        if (state.get("job_digest") != job_digest or state["run_id"] != job["run_id"]
                or state["host_alias"] != job["sf_alias"] or state["context"] != context):
            raise ValueError("Job identity, context or lifecycle mismatch")
        if state.get("disposed_at"):
            # Return the original receipt without changing the lifecycle or
            # touching Salesforce. A new build requires a fresh job.
            if action == "cleanup" or (
                action == "run" and state["status"] == "passed" and state.get("verified")
                and not state.get("org_deleted_at")
                and state.get("host_verified") and (verification is None or state.get("verification") == verification)
            ):
                return directory, job, state
            raise ValueError("Job already used and worker disposed")
        if action in CREATES:
            raise ValueError("Job already used. Recover or resume it instead.")
    elif action in CREATES:
        if _inside(directory, "work").exists():
            raise ValueError("Job already used. Inspect the existing checkout.")
        state = dict(version=ENGINE_RECORD_VERSION, feature_checks=verification is not None, verification=verification,
                     job_digest=job_digest, run_id=job["run_id"],
                     host_alias=job["sf_alias"], context=context,
                     owner=uuid.uuid4().hex, status="queued", created_at=stamp(), host_create=True,
                     source_commit=job.get("source", {}).get("commit"))
    else:
        raise ValueError("No live job to manage")
    if action not in CREATES:
        if continue_signup and not unresolved_signup(state):
            raise ValueError("Only an unresolved host signup can be continued")
        if action == "resume":
            checkpoint = _inside(directory, f"work/.harness/runs/{job['run_id']}/scenarios/"
                                            f"{job['scenario_id']}/checkpoint.json")
            if (state["status"] not in {"failed", "paused"} or not state.get("host_verified")
                    or not state.get("exit_code") or not checkpoint.is_file()):
                raise ResumeBlockedError("Resume requires a failed or paused build, verified login and checkpoint")
            checkpoint_data = json.loads(checkpoint.read_text())
            if state["status"] == "paused" and checkpoint_data.get("paused") is not True:
                raise ResumeBlockedError("Paused checkpoint is no longer resumable")
            boundary = resume_boundary(checkpoint_data)
            if stop_after_step is None and not no_stop_after_step:
                # A manual pause can precede a scheduled stop. Old checkpoints
                # marked every pause consumed, so prefer the actual boundary.
                resolved_stop = state.get("stop_after_step", resolved_stop)
                stop_origin = state.get("stop_origin", stop_origin)
                if (stop_origin == "cleared" or checkpoint_data.get("stop_after_step", resolved_stop) is None
                        or (resolved_stop is not None and resolved_stop < boundary)):
                    resolved_stop, stop_origin = None, "cleared"
            if resolved_stop is not None and resolved_stop < boundary:
                raise ResumeBlockedError(f"Step {resolved_stop} is before the resume boundary")
        if (action == "cleanup" and state.get("host_create") and state.get("signup_started_at")
                and not state.get("host_verified") and not signup_rejected(state)):
            raise ValueError("Recover the host signup before cleanup")
        if action == "recover" and not (state.get("dispatched") or state.get("cleanup_pending")
                                         or state.get("host_create")):
            raise ValueError("No launched worker to recover")
        if (action == "cleanup" and state.get("dispatched") and not state.get("no_creation")
                and not state.get("host_verified")):
            raise ValueError("Recover the scratch login before cleanup")
    stop_name = None
    if resolved_stop is not None and action in {"check", "run", "resume"}:
        if not supports_step_control(directory, job):
            raise ValueError("Captured revision does not support cooperative boundary stops")
        names = step_names(directory / "source")
        validate_stop_after_step(resolved_stop, set(names))
        stop_name = names[resolved_stop]
    if action in {"check", "run", "resume"}:
        state.update(stop_after_step=resolved_stop, stop_after_step_name=stop_name, stop_origin=stop_origin)
    state["planned_steps"] = job.get("planned_steps")
    return directory, job, state


def _admit(items, *, host, docker, workers, base, action, image, verification, allow_unverified):
    image_id = docker.image(image)
    for directory, job, state in items:
        if verification is not None:
            require_flags(verification, job["effective_flags"])
        state["scratch_steps"] = validate_scratch_steps(directory, job)
        state["compatibility"] = check_hub_compatibility(
            host, directory, job, allow_unverified=allow_unverified)
        if action == "run" and verification is not None:
            stage_features(directory, job, verification)
    with registry_lock(base):
        hubs = _preflight(items, host, docker, workers, base)
        if action == "check":
            return [dict(run_id=job["run_id"], host_alias=job["sf_alias"], status="ready",
                         compatibility=state["compatibility"], scratch_steps=state["scratch_steps"],
                         verification=verification,
                         capacity=hubs[job["dev_hub"]])
                    for _, job, state in items]
        with ExitStack() as rollback:
            for directory, job, state in items:
                info = hubs[job["dev_hub"]]
                state.update(image_id=image_id, hub_id=info["hub_id"])
                reserve(base, directory, job, state)
                rollback.callback(release, base, job, state)
            rollback.pop_all()


def _settle_build_claim(build, base):
    """Anchor or settle signup propagation without changing a build result."""
    try:
        with registry_lock(base, blocking=False):
            unused = ({build.directory} if not (build.state.get("dispatched")
                                               or build.state.get("signup_started_at")) else set())
            claims = snapshot_claims(base, locked_unused=unused)
            # Keep shutdown local. A confirmed claim can be reconciled by the
            # next admission or doctor without extending detach with CLI reads.
            if build.stop.is_set():
                return
            if (build.state.get("host_verified") is not True or not any(
                    claim["directory"] == str(build.directory) for _, claim, _ in claims)):
                return
            info = Salesforce(build.host).preflight(build.job["dev_hub"])
            if info["hub_id"] != build.state["hub_id"]:
                raise ValueError("Dev Hub identity changed")
            pending_hubs(base, {build.job["dev_hub"]: info}, claims=claims)
    except BlockingIOError:
        return  # Admission or another reconciler will handle this claim.
    except Exception:
        # A failed read or write keeps the signup reservation. It must not
        # replace a build outcome or free quota merely because cleanup ran.
        try:
            build.emit("Warning: signup quota reconciliation incomplete; reservation retained.")
        except Exception:
            pass


def _run_pool(builds, locks, stop, *, base, workers, action, stop_after_step, no_stop_after_step,
              continue_signup):
    if action == "run":
        for build in builds:
            build.timeline.enter("queued")
    # A detached or failed worker retains its memory allocation. Stop
    # admitting queued jobs instead of silently exceeding the VM budget.
    paused = threading.Event()

    def dispatch(build):
        with locks[build.directory]:
            try:
                if stop.is_set() or (action == "run" and paused.is_set()):
                    build.timeline.enter("not_started", "retained_worker" if paused.is_set() else None)
                    return {"run_id": build.job["run_id"], "status": "not_started"}
                if action != "run":
                    build.timeline.enter(action)
                clear = no_stop_after_step or build.state.get("stop_origin") == "cleared"
                target = build.state.get("stop_after_step") if action == "resume" else stop_after_step
                result = build.execute(action, target, clear, continue_signup)
                if result.get("status") in {"cancelled", "not_started"}:
                    build.timeline.enter(result["status"])
                if not result.get("disposed_at") and result.get("status") != "cancelled":
                    paused.set()
                return result
            finally:
                _settle_build_claim(build, base)

    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = [pool.submit(dispatch, build) for build in builds]
        try:
            return [f.result() for f in futures]
        except BaseException:
            # Let queued dispatches release their signup reservations in
            # finally. Cancelling their futures would skip that cleanup.
            stop.set()
            raise


def coordinate(directories: list[Path], *, action: str, context: str, image: str | None = None,
               workers: int = 2, timeout: int = 10800, allow_unverified: bool = False,
               verification: dict | None = None, stop_after_step: int | None = None,
               no_stop_after_step: bool = False,
               signup_workers: int = 4, continue_signup: str | None = None) -> list[dict]:
    if verification is not None:
        if action not in CREATES:
            raise ValueError("Recovery and resume use the original verification selection")
        verification = validate_verification(verification)
    if continue_signup is not None and (action != "recover" or len(directories) != 1
                                        or not isinstance(continue_signup, str)
                                        or not re.fullmatch(r"00D[A-Za-z0-9]{15}", continue_signup)):
        raise ValueError("Continue one signup with its full 18-character scratch org ID")
    if type(signup_workers) is not int or not 1 <= signup_workers <= 4:
        raise ValueError("Choose 1–4 signup workers")
    if not directories or not 1 <= workers <= MAX_WORKERS or timeout < 1:
        raise ValueError("Choose 1–4 workers, at least one job and a positive timeout")
    if action not in {"check", "run", "recover", "resume", "cleanup"}:
        raise ValueError("Unknown live command")
    if stop_after_step is not None and (type(stop_after_step) is not int or stop_after_step < 1):
        raise ValueError("stop_after_step must be a positive integer")
    if no_stop_after_step and stop_after_step is not None:
        raise ValueError("Choose either stop_after_step or no_stop_after_step")
    if action in CREATES and not image:
        raise ValueError("An installed image is required")
    host = host_sf()
    stop = threading.Event()
    with ExitStack() as stack:
        # Each job releases its own lock as soon as its worker finishes.
        base = builds_base()
        base.mkdir(mode=0o700, exist_ok=True)
        locks = {}
        items = []
        completed = []
        for path in directories:
            lease = stack.enter_context(ExitStack())
            directory, job, state = _load_job(
                path, lease, base=base, action=action, context=context, verification=verification,
                continue_signup=continue_signup, stop_after_step=stop_after_step,
                no_stop_after_step=no_stop_after_step,
            )
            locks[directory] = lease
            if state.get("disposed_at"):
                completed.append(_result(state))
            else:
                items.append((directory, job, state))
        if completed:
            if items:
                raise ValueError("Submit completed jobs separately from unfinished jobs")
            return completed
        if len({j["sf_alias"].casefold() for _, j, _ in items}) != len(items):
            raise ValueError("Duplicate Salesforce aliases")
        timelines = {}
        if action != "check":
            for directory, job, state in items:
                attempt = state.get("attempt", 1) + int(action == "resume")
                timeline = timelines[directory] = Timeline(directory, attempt)
                if action == "run":
                    timeline.enter("admission")
                    locks[directory].callback(timeline.close_pending)
        docker = Docker(context)
        if action in CREATES:
            ready = _admit(items, host=host, docker=docker, workers=workers, base=base, action=action,
                           image=image, verification=verification, allow_unverified=allow_unverified)
            if action == "check":
                return ready
        signup_slots = threading.BoundedSemaphore(signup_workers)
        builds = [Build(d, j, docker, host, s, base, stop, timeout, timelines[d], signup_slots)
                  for d, j, s in items]
        return _run_pool(builds, locks, stop, base=base, workers=workers, action=action,
                         stop_after_step=stop_after_step, no_stop_after_step=no_stop_after_step,
                         continue_signup=continue_signup)
