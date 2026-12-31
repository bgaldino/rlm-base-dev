"""Submit one finite coordinator and inspect its jobs without contacting Docker."""
from __future__ import annotations

import fcntl
import json
import os
from pathlib import Path
import select
import subprocess
import sys
import threading
import time
from contextlib import ExitStack

from ..harness.step_control import STOP_REQUEST_FILENAME, read_stop_request

from .statuses import RECOVERY, VISIBLE
from .live_auth import SIGNUP_ID
from .sf_cli import NAME
from . import admission, lifecycle, live, telemetry, verification
from .spec import attempt_marker, supports_step_control
from .fsutil import RUN_ID, atomic_write_json, builds_base, digest, jobs_root, load_json, regular
from .live_docker import MAX_WORKERS, WORKER_CPUS, WORKER_MIB
from .timeline import read_timeline

ROOT = Path(__file__).resolve().parents[3]
MODULE = "scripts.build_harness.isolated.launcher"
# The worker harness's own refusal codes (harness.py EXIT_CONFIG_ERROR, EXIT_RESUME_BLOCKED).
WORKER_CONFIG_ERROR = 20
WORKER_RESUME_BLOCKED = 30


def doctor(context, image, dev_hub):
    """Read host services and refresh local reservations without changing an org."""
    from .live import host_sf
    from .live_auth import Salesforce, SalesforceError
    from .live_docker import Docker

    # Use the same targeted calls and sanitized environment as admission.
    # Listing all orgs is slow and may omit a working Hub alias.
    try:
        base = builds_base()
        with ExitStack() as locks:
            claims = []
            pending_dir = base / "pending-signups"
            if pending_dir.exists() or pending_dir.is_symlink():
                if not regular(base) or not base.is_dir():
                    raise ValueError("Invalid local build directory")
                locks.enter_context(admission.registry_lock(base))
                claims = admission.snapshot_claims(base)
            limits = Salesforce(host_sf()).preflight(dev_hub)
            held = admission.pending_hubs(base, {dev_hub: limits}, claims=claims)
            reserved = held[limits["hub_id"]]
    except SalesforceError:
        raise ValueError("Cannot read the selected Dev Hub's scratch limits. Check the login and permissions.") from None
    context, image = Docker.review_defaults(context, image)
    docker = Docker(context)
    image_id = docker.image(image)
    cpus, memory = docker.capacity()
    total = min(MAX_WORKERS, cpus // WORKER_CPUS, memory // WORKER_MIB)
    occupied = docker.occupied()
    available = max(0, total - occupied)
    return {"context": context, "image_id": image_id, "worker_slots": available,
            "worker_total": total, "worker_occupied": occupied,
            "active_remaining": max(0, limits["active"] - reserved),
            "daily_remaining": max(0, limits["daily"] - reserved), "checks": [
        {"name": "salesforce_cli", "status": "ready"},
        {"name": "dev_hub", "status": "connected"},
        {"name": "docker_context", "status": "local"},
        {"name": "worker_image", "status": "ready", "image_id": image_id},
        {"name": "docker_capacity", "status": "ready" if available else "full", "cpus": cpus, "memory_mib": memory},
    ]}


def _read_job(directory):
    if (not RUN_ID.fullmatch(directory.name) or directory.resolve() != directory
            or directory.stat().st_mode & 0o077 or directory.stat().st_uid != os.getuid()):
        raise ValueError("Select a private isolated job directory")
    job = load_json(directory / "job.json") or {}
    if job.get("run_id") != directory.name or not NAME.fullmatch(str(job.get("sf_alias") or "")):
        raise ValueError("Invalid job identity")
    return job


def _owned(path):
    """An exclusive file lock survives terminal exit but disappears on process death."""
    if not path.is_file() or not regular(path):
        return False
    with path.open("rb") as handle:
        try:
            fcntl.flock(handle, fcntl.LOCK_SH | fcntl.LOCK_NB)
        except BlockingIOError:
            return True
    return False


def timeline(directory):
    """Read validated task observations on demand. Older snapshots may have none."""
    directory = Path(directory).absolute()
    job = _read_job(directory)
    state = load_json(directory / "live.json") or {}
    monitor = telemetry.Monitor(directory, job, lambda _: None, summary_only=True)
    return read_timeline(monitor, state)


def _phase_details(directory, state, submission):
    """Resolve the lease-aware phase without reading progress summaries or task timelines."""
    active = _owned(directory / "job.json")
    pending = None
    if not state and active:
        pending = admission.reservation(builds_base(), directory)
    queued = not state and (pending or (submission.get("status") == "submitted"
                                        and _owned(directory / ".submission.lock")))
    phase = state.get("status", "prepared")
    # A detached reconnect acknowledges before taking the job lease. Its
    # receipt supersedes the old terminal state only until the next live write.
    reconnect = load_json(directory / "reconnect.json") or {}
    reconnect_error = None
    if state and reconnect and reconnect.get("previous_update") == state.get("updated_at"):
        if reconnect.get("status") == "submitted":
            queued = _owned(directory / ".reconnect.lock")
            if not queued:
                reconnect_error = "interrupted"
        elif reconnect.get("status") == "submission_failed":
            reconnect_error = "submission_failed"
    if queued:
        phase = "queued"
    elif not state and submission:
        phase = submission.get("status", "not_started")
        if phase == "submitted":
            phase = "interrupted"
    elif phase in ("starting", "running", "verifying") and not active:
        phase = "detached"
    if phase not in VISIBLE:
        phase = "unknown"
    return dict(phase=phase, visible_phase=reconnect_error or phase,
                active=active, pending=pending, queued=queued,
                reconnect=reconnect, reconnect_error=reconnect_error)


def phase(directory, *, state=None):
    """Return only the lease-aware visible phase for a job, without summaries."""
    directory = Path(directory).absolute()
    job = _read_job(directory)
    if state is None:
        state = load_json(directory / "live.json") or {}
    submission = load_json(directory / "submission.json") or {}
    if state and (state.get("run_id") != directory.name or state.get("host_alias") != job["sf_alias"]):
        raise ValueError("Live state belongs to a different job")
    return _phase_details(directory, state, submission)["visible_phase"]


def _next_action(status, actions, state, timing, capacity, blocked_by):
    if blocked_by:
        return f"Batch blocked by Dev Hub capacity for {blocked_by}. Review that job or submit separately."
    if timing["reason"] == "hub_full" and capacity:
        return ("Wait for daily signups to replenish. Deleting orgs will not restore them."
                if "daily" in capacity["limiting"] else "Wait for active scratch slots to become available.")
    if "recover_signup" in actions:
        signup_id = state.get("signup_id")
        if not (isinstance(signup_id, str) and SIGNUP_ID.fullmatch(signup_id)):
            # Recovery refuses to continue without the saved request, so do not offer it.
            return ("No signup request ID was saved, so this build cannot continue. Run plain recover to "
                    "release the worker and keep the host login, then check the original org by hand as "
                    "the isolated builds guide describes. Do not retry signup.")
        return (f"If login is incomplete, run sf org resume scratch --job-id {signup_id} --wait 60 on the host. "
                "Verify the original org ID. Use recover --continue-signup ORG_ID to start the build. "
                "Plain recover releases the worker and ends the build. Do not retry signup.")
    if state.get("org_deleted_at"):
        return "Scratch org deleted. Build evidence retained."
    if status == "starting" and timing["phase"] == "signup":
        return "Waiting for Salesforce to provision the scratch org. Large templates can take longer."
    if status == "starting" and timing["phase"] == "signup_queue":
        return "Waiting for a host signup slot."
    if "recover" in actions:
        return "Recover this worker before starting another attempt."
    if "resume" in actions:
        if status == "paused":
            return "Resume from the saved checkpoint when ready."
        return "Check the failure and fix prerequisites before resuming."
    if status == "failed" and state.get("disposed_at"):
        return "Check the failure and prepare a new job."
    return {
        "submission_failed": "Check admission and review the job again.",
        "prepared": "Check and review before creating an org.",
        "queued": "Waiting for a worker slot.",
        "running": "Monitor progress or request a pause.",
        "starting": "Wait for worker startup.",
        "verifying": "Wait for host access and verification.",
        "passed": "Open the verified org." if "open" in actions else "Check host access.",
        "cancelled": "Prepare a new job to try again.",
    }.get(status, "Inspect job state before taking action.")


def status(directory):
    directory = Path(directory).absolute()
    job = _read_job(directory)
    state = load_json(directory / "live.json") or {}
    submission = load_json(directory / "submission.json") or {}
    if state and (state.get("run_id") != directory.name or state.get("host_alias") != job["sf_alias"]):
        raise ValueError("Live state belongs to a different job")
    monitor = telemetry.Monitor(directory, job, lambda _: None, summary_only=True)
    summary = monitor.summary()
    sample = summary["metrics"]
    phase_info = _phase_details(directory, state, submission)
    active, pending, queued = (phase_info["active"], phase_info["pending"], phase_info["queued"])
    phase, reconnect, reconnect_error = (phase_info["phase"], phase_info["reconnect"],
                                         phase_info["reconnect_error"])
    last = max((p.stat().st_mtime for p in (monitor.events_path, monitor.metrics_path,
                                         directory / "live.json", directory / "submission.json",
                                         directory / "reconnect.json")
                if regular(p) and p.is_file()), default=directory.stat().st_mtime)
    age = max(0, int(time.time() - last))
    checkpoint = load_json(monitor.scenario_dir / "checkpoint.json") or {}
    stop = state.get("stop_after_step", job.get("stop_after_step"))
    request_path = monitor.scenario_dir / STOP_REQUEST_FILENAME
    if phase == "running" and regular(request_path):
        request = read_stop_request(request_path, run_id=directory.name, scenario_id=job["scenario_id"],
                                    attempt=state.get("attempt"))
        if request:
            stop = request["after_step"]
    actions = ["cancel"] if pending else []
    verified = bool(state.get("host_verified")) and not state.get("org_deleted_at")
    if verified:
        actions.append("open")
    if not state.get("disposed_at"):
        if phase == "running" and supports_step_control(directory, job):
            actions.append("stop")
        if not active and not queued:
            if phase in RECOVERY and (
                    state.get("dispatched") or state.get("cleanup_pending") or state.get("host_create")):
                actions.append("recover_signup" if live.unresolved_signup(state) else "recover")
            if (phase in ("failed", "paused") and verified and checkpoint
                    and state.get("exit_code")):
                actions.append("resume")
            unstarted = (phase == "recoverable" and state.get("exclusive_start")
                         and type(state.get("attempt")) is int and state["attempt"] > 0
                         and not attempt_marker(directory, state["attempt"], "started").exists())
            if verified and phase in ("failed", "paused", "recoverable") and ("exit_code" in state or unstarted):
                actions.append("cleanup")
    # Keep the previous worker's valid recovery actions when admission failed.
    if reconnect_error:
        phase = reconnect_error
    timing = lifecycle.summary(directory, state, coordinator_active=active)
    if not timing["reason"] and (not state or reconnect_error):
        timing["reason"] = lifecycle.safe_reason((reconnect if reconnect_error else submission).get("reason"))
    capacity = submission.get("capacity") if phase == "submission_failed" else None
    if isinstance(capacity, dict) and isinstance(capacity.get("limiting"), list):
        timing["reason"] = "hub_full"
    blocked_by = submission.get("blocked_by") if phase == "submission_failed" and not state else None
    if isinstance(blocked_by, str) and RUN_ID.fullmatch(blocked_by) and blocked_by != directory.name:
        timing["reason"] = "batch_blocked"
        capacity = None
    else:
        blocked_by = None
    next_action = _next_action(phase, actions, state, timing, capacity, blocked_by)
    heartbeat = timing["heartbeat_age_seconds"]
    failed_task = None
    if phase == "failed":
        try:
            failed_task = next((row["task"] for row in reversed(read_timeline(monitor, state))
                                if row["attempt"] == state.get("attempt") and row["status"] == "failed"), None)
        except (ValueError, OSError):
            pass  # Optional task evidence must not block recovery.
    selected = state.get("verification")
    if selected is not None:
        selected = verification.validate(selected)
    elif state.get("feature_checks"):
        selected = verification.plan("legacy", list(verification.LEGACY))
    # The worker harness's own code keeps a refusal (20, 30) distinct from a
    # failed step after a detached caller has gone. The status stays "failed".
    exit_code = state.get("exit_code") if state else submission.get("exit_code")
    if type(exit_code) is not int:
        exit_code = None
    return dict(run_id=directory.name, job_dir=str(directory), host_alias=job["sf_alias"],
                context=(pending or state).get("context"), status=phase, host_verified=verified,
                exit_code=exit_code,
                verified=state.get("verified") is True, failed_task=failed_task,
                capacity=capacity, blocked_by=blocked_by, org_deleted_at=state.get("org_deleted_at"),
                next_action=next_action, verification=selected,
                expiration=(state.get("identity") or {}).get("expiration"),
                last_step=summary.get("last_step"), host_created=bool(state.get("host_create")),
                signup_seconds=(timing["phases"].get("signup") if state.get("host_create")
                                else summary.get("signup_seconds")),
                retry_seconds=summary.get("retry_seconds"), **timing,
                steps=summary["steps"], planned_steps=job.get("planned_steps"), retries=summary["retries"],
                task=summary["last_activity"], ram_mib=sample.get("ram_mib"), peak_mib=sample.get("peak_mib"),
                step_seconds=summary["step_seconds"], updated=last, age_seconds=age,
                stale=phase == "detached" or (phase == "running" and
                                               (heartbeat if heartbeat is not None else age) > 90),
                stop_after_step=stop if stop == "current" or type(stop) is int else None,
                actions=actions, paused_after_step=checkpoint.get("paused_after_step"),
                attempt=state.get("attempt"), disposed=bool(state.get("disposed_at")))


def cancel(directory, *, context):
    """Withdraw one admitted job before checkout. Never stop a running worker."""
    directory = Path(directory).resolve(strict=True)
    job = _read_job(directory)
    base = builds_base()
    with admission.registry_lock(base):
        if (directory / "live.json").exists():
            raise ValueError("Checkout has started. Use stop at a step boundary instead.")
        claim = admission.reservation(base, directory)
        if not claim or claim["context"] != context or not _owned(directory / "job.json"):
            raise ValueError("No active queue reservation in this context")
        admission.release(base, job, claim)
        _record(directory, "cancelled")
    return dict(run_id=directory.name, status="cancelled")


def _discover(root, depth=2):
    """Include grouped batches without traversing job snapshots or linked directories."""
    if not regular(root) or not root.is_dir():
        return
    for child in root.iterdir():
        if child.name.startswith(".") or child.is_symlink() or not child.is_dir():
            continue
        if RUN_ID.fullmatch(child.name):
            yield child
        elif depth and child.stat().st_uid == os.getuid() and not (child / "job.json").exists():
            yield from _discover(child, depth - 1)


def statuses(directories=(), jobs_dir=None):
    """Discover recent jobs. Ignore incomplete siblings only during discovery."""
    root = Path(jobs_dir or jobs_root()).expanduser()
    rows = []
    for directory in directories or _discover(root):
        try:
            rows.append(status(directory))
        except (OSError, ValueError, TypeError, AttributeError, KeyError):
            if directories:
                raise
    return sorted(rows, key=lambda row: row["updated"], reverse=True)


def open_org(directory):
    """Revalidate the saved org identity immediately before opening its host alias."""
    directory = Path(directory).absolute()
    row = status(directory)
    state = load_json(directory / "live.json") or {}
    if "open" not in row["actions"] or not state.get("identity"):
        raise ValueError("A verified host login is required")
    host = live.host_sf()
    alias = row["host_alias"]
    live.Salesforce(host).verify(alias, state["identity"])
    result = subprocess.run([*host, "org", "open", "--target-org", alias],
                            cwd="/", env={}, capture_output=True, timeout=90)
    if result.returncode:
        raise ValueError("Could not open the verified host alias")


def result_code(command, result):
    """Map coordinator rows to the shared (exit code, error type, message) outcome."""
    statuses = [row.get("status") for row in result if isinstance(row, dict)] if isinstance(result, list) else []
    if any(status in RECOVERY for status in statuses):
        return 50, "recovery_needed", "Worker recovery or cleanup is required."
    if any(status == "resume_blocked" for status in statuses):
        return 30, "resume_blocked", "Resume is blocked by the current job state."
    if "paused" in statuses and all(status in {"passed", "paused"} for status in statuses):
        return 4, "paused", "The build paused at a resumable checkpoint."
    if command == "cleanup":
        success = all(row.get("disposed_at") for row in result)
    elif command in {"check", "run", "recover", "resume"}:
        success = all(status in {"ready", "passed", "submitted", "running", "queued", "starting"}
                      for status in statuses) and len(statuses) == len(result)
    else:
        success = True
    if success:
        return 0, None, None
    # A worker harness that refused its configuration or a resume (exit 20 or 30)
    # did not fail a step. Keep that distinct when every unsuccessful row is one.
    if command in {"run", "recover", "resume"} and isinstance(result, list):
        unsuccessful = [row for row in result if not isinstance(row, dict) or row.get("status") not in
                        {"ready", "passed", "submitted", "running", "queued", "starting"}]
        codes = {row.get("exit_code") if isinstance(row, dict) and row.get("status") == "failed" else None
                 for row in unsuccessful}
        if codes == {WORKER_RESUME_BLOCKED}:
            return 30, "resume_blocked", "The worker harness refused to resume from its checkpoint."
        if codes == {WORKER_CONFIG_ERROR}:
            return 20, "validation", "The worker harness rejected the build configuration."
    return 10, "failed", "The operation failed."


def stop_target(raw):
    """A step number, or the literal ``current`` for a blank or named target."""
    raw = (raw or "").strip()
    return int(raw) if raw.isdecimal() else raw or "current"


_IDENTITY = ("attempt", "host_alias", "run_id", "status")


def act(directory, operation, *, expected=None, step=""):
    """Run one job action for the CLI and TUI alike and return ``(code, message)``.

    ``expected`` is a status row the caller showed the user. The action is refused
    if the job has since changed, so a confirmation never applies to a new attempt.
    """
    path = Path(directory).absolute()
    current = status(path)
    required = {"clear": ("stop",), "recover": ("recover", "recover_signup")}.get(operation, (operation,))
    if not any(name in current["actions"] for name in required) or (
            expected is not None and any(current[key] != expected[key] for key in _IDENTITY)):
        raise ValueError("Job changed. Refresh its status before acting.")
    context = current["context"]
    if operation in ("resume", "recover"):
        result = submit([path], action=operation, context=context, workers=1)
        command = operation
    elif operation == "cleanup":
        result = live.coordinate([path], action="cleanup", context=context, workers=1)
        command = operation
    elif operation == "open":
        open_org(path)
        return 0, "Opened the verified org."
    elif operation == "cancel":
        cancel(path, context=context)
        return 0, "Cancelled."
    elif operation in ("stop", "clear"):
        from .stop import request_stop
        request_stop(path, after_step=stop_target(step), clear=operation == "clear", context=context)
        return 0, "Request sent. Wait for the harness to confirm."
    else:
        raise ValueError(f"Unsupported action: {operation}")
    code, _kind, message = result_code(command, result)
    if code == 0 and operation == "cleanup" and not result[0].get("disposed_at"):
        code, message = 10, "Cleanup could not be confirmed. Check worker status."
    return code, message or "Action submitted."


class SubmissionError(RuntimeError):
    """A public reason from the local coordinator handshake."""


def submit(directories, *, reviewed=None, **options):
    """Return only after the independent coordinator has acknowledged the submission."""
    paths = [Path(d).resolve(strict=True) for d in directories]
    if not paths or len(set(paths)) != len(paths) or options.get("action") not in {"run", "resume", "recover"}:
        raise ValueError("Choose distinct jobs and a supported launch action")
    for directory in paths:
        _read_job(directory)
    request = dict(paths=list(map(str, paths)), options=options,
                   reviewed=reviewed if reviewed is not None else [digest(d) for d in paths])
    read_fd, write_fd = os.pipe()
    try:
        process = subprocess.Popen(
            [sys.executable, "-m", MODULE, str(write_fd)], cwd=ROOT, stdin=subprocess.PIPE,
            start_new_session=True, pass_fds=(write_fd,), stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        os.close(write_fd)
        write_fd = None
        threading.Thread(target=process.wait, daemon=True).start()
        try:
            with process.stdin as stream:
                stream.write(json.dumps(request).encode())
        except BrokenPipeError:
            raise SubmissionError("Coordinator exited before receiving the submission.") from None
        if not select.select([read_fd], [], [], 30)[0]:
            raise SubmissionError("Submission unconfirmed. Check status before retrying.")
        reply = os.read(read_fd, 1)
        if reply == b"0":
            raise SubmissionError("Submission refused. Check job ownership and the reviewed inputs.")
        if reply != b"1":
            raise SubmissionError("Coordinator exited before confirming the submission. Check job status.")
    finally:
        os.close(read_fd)
        if write_fd is not None:
            os.close(write_fd)
    return [dict(run_id=p.name, job_dir=str(p), status="submitted") for p in paths]


def _record(directory, status, reason=None, *, capacity=None, previous=None, blocked_by=None,
            exit_code=None):
    # The original batch can still write submission.json while a sibling runs.
    path = directory / ("reconnect.json" if previous else "submission.json")
    atomic_write_json(path, dict(status=status, updated_at=live.stamp(), reason=reason, capacity=capacity,
                                 blocked_by=blocked_by, exit_code=exit_code if type(exit_code) is int else None,
                                 previous_update=previous.get("updated_at") if previous else None))


def _coordinate(request, ack):
    directories = [Path(p) for p in request["paths"]]
    options = request["options"]
    previous = {}
    with ExitStack() as stack:
        with os.fdopen(ack, "wb", buffering=0) as response:
            try:
                for directory in directories:
                    _read_job(directory)
                    # The batch submitter may still be monitoring a sibling after
                    # this job's own coordinator lease has been released.
                    lock = ".submission.lock" if options["action"] == "run" else ".reconnect.lock"
                    live._lock(stack, directory / lock, "a")
                    if _owned(directory / "job.json"):
                        raise ValueError("Already running")
                    if options["action"] == "run" and (directory / "live.json").exists():
                        raise ValueError("Already started")
                    if options["action"] != "run":
                        previous[directory] = load_json(directory / "live.json")
                        if not previous[directory]:
                            raise ValueError("No live job to manage")
                if [digest(d) for d in directories] != request["reviewed"]:
                    raise ValueError("Reviewed job changed")
                for directory in directories:
                    _record(directory, "submitted", previous=previous.get(directory))
            except ValueError:
                response.write(b"0")
                return
            response.write(b"1")
        try:
            results = live.coordinate(directories, **options)
        except Exception as exc:
            # Never persist a CLI exception message. The foreground check
            # command can explain an admission refusal without exposing auth.
            for directory in directories:
                if isinstance(exc, live.HubCapacityError):
                    if exc.job_key == directory.name or len(directories) == 1:
                        _record(directory, "submission_failed", "hub_full", capacity=exc.capacity)
                    else:
                        _record(directory, "submission_failed", "batch_blocked", blocked_by=exc.job_key)
                else:
                    _record(directory, "submission_failed", lifecycle.safe_reason(f"admission.{type(exc).__name__}"),
                            previous=previous.get(directory))
            return
        for directory, result in zip(directories, results, strict=True):
            _record(directory, result["status"], result.get("reason"), previous=previous.get(directory),
                    exit_code=result.get("exit_code"))


if __name__ == "__main__":
    os.umask(0o077)
    _coordinate(json.load(sys.stdin), int(sys.argv[1]))
