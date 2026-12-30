"""Conservatively prune old, disposed isolated-build artifacts."""
from __future__ import annotations

import fcntl
import hashlib
import json
import os
import re
import shutil
import stat
from contextlib import ExitStack
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

from . import admission, spec
from .statuses import signup_rejected
from .fsutil import RUN_ID, builds_base, digest, jobs_root, load_json, regular
from .live_docker import Docker, DockerError

_MIN_AGE_DAYS = 30


def _private_owned(path: Path) -> bool:
    info = path.lstat()
    return (not stat.S_ISLNK(info.st_mode) and info.st_uid == os.getuid()
            and info.st_mode & 0o077 == 0)


def _parse_time(value):
    if not isinstance(value, str):
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return None
    return parsed.astimezone(timezone.utc)


def _lock_files(directory: Path, stack: ExitStack) -> None:
    for name in ("job.json", ".submission.lock", ".reconnect.lock"):
        path = directory / name
        if name != "job.json" and not path.exists():
            continue
        if path.is_symlink() or not path.is_file():
            raise ValueError("Unsafe lock file")
        handle = stack.enter_context(path.open("rb"))
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise ValueError("Job is active") from exc


def _pending_claim(base: Path, run_id: str) -> bool:
    claims = base / "pending-signups"
    if claims.is_symlink():
        return True
    if not claims.exists():
        return False
    try:
        if not claims.is_dir() or not _private_owned(claims):
            return True
    except OSError:
        return True
    path = claims / f"{run_id}.json"
    return path.is_symlink() or path.exists()


def _eligible(directory: Path, cutoff: datetime, base: Path) -> tuple[bool, str | None]:
    try:
        if not RUN_ID.fullmatch(directory.name) or not directory.is_dir() or not _private_owned(directory):
            return False, "not_a_private_owned_job"
        if _pending_claim(base, directory.name):
            return False, "pending_signup_claim"
        job_path = directory / "job.json"
        if job_path.is_symlink() or not job_path.is_file() or job_path.stat().st_uid != os.getuid():
            return False, "missing_or_unsafe_state"
        manifest = (directory / "job.json").read_bytes()
        job = json.loads(manifest)
        if not isinstance(job, dict) or job.get("run_id") != directory.name or not job.get("sf_alias"):
            return False, "job_identity_mismatch"
        live_path = directory / "live.json"
        submission_path = directory / "submission.json"
        if live_path.is_symlink() or submission_path.is_symlink():
            return False, "unsafe_state"
        if live_path.exists():
            if not live_path.is_file() or live_path.stat().st_uid != os.getuid():
                return False, "missing_or_unsafe_state"
            state = json.loads(live_path.read_text(encoding="utf-8"))
            if (not isinstance(state, dict) or state.get("run_id") != directory.name
                    or state.get("host_alias") != job["sf_alias"]
                    or state.get("job_digest") != hashlib.sha256(manifest).hexdigest()):
                return False, "job_identity_mismatch"
            status = state.get("status")
            passed = (status == "passed" and state.get("verified") is True
                      and state.get("host_verified") is True)
            # A host-created job can fail before signup, during adoption or
            # between dispatch and the worker taking the exclusive start marker.
            before_launch = state.get("host_create") is True and not state.get("dispatched")
            before_signup = (before_launch and not state.get("signup_started_at")
                             and not state.get("identity") and not state.get("signup_completed_at"))
            cancelled = state.get("exclusive_start") is True and state.get("launch_cancelled") is True
            stopped = state.get("dispatched") is True and (state.get("exit_code") is not None or cancelled)
            released_failed = status == "failed" and (
                before_signup or signup_rejected(state) or (state.get("host_verified") is True and (before_launch or stopped))
            )
            if (not (passed or released_failed) or not state.get("disposed_at")
                    or state.get("retained") or state.get("cleanup_pending")):
                return False, "not_verified_and_released"
            timestamp = state.get("disposed_at")
        elif submission_path.exists():
            if not submission_path.is_file() or submission_path.stat().st_uid != os.getuid():
                return False, "missing_or_unsafe_state"
            submission = json.loads(submission_path.read_text(encoding="utf-8"))
            if not isinstance(submission, dict) or submission.get("status") not in {"cancelled", "submission_failed"}:
                return False, "submission_still_active"
            timestamp = submission.get("updated_at")
            if (directory / "work").exists():
                return False, "worker_checkout_exists"
        else:
            # A prepared job has never been submitted. Any work/checkout means
            # another phase started and must be reviewed instead of pruned.
            if (directory / "work").exists():
                return False, "worker_checkout_exists"
            timestamp = job.get("created_at")
        created = _parse_time(timestamp)
        if created is None or created > cutoff:
            return False, "too_recent_or_invalid_timestamp"
        return True, status if live_path.exists() else (submission.get("status") if submission_path.exists() else "prepared")
    except (OSError, ValueError, TypeError, KeyError, json.JSONDecodeError):
        return False, "unreadable_or_unsafe_job"


_WARNING = (
    "Forced pruning permanently removes job files, local edits, logs and recovery data. "
    "Idle workers, their credentials and pending reservations are discarded. "
    "You may lose the only login or evidence of an unresolved signup. "
    "Salesforce orgs and host logins are not deleted."
)


@dataclass(frozen=True)
class _Plan:
    summary: dict
    fingerprint: str
    job: dict
    state: dict
    claim: dict | None
    worker: str | None


def _force_plan(directory, base, cutoff) -> _Plan | None:
    """Inspect a locked job. A disconnected coordinator can leave a live worker behind."""
    raw = (directory / "job.json").read_bytes()
    job = json.loads(raw)
    if (not isinstance(job, dict) or job.get("run_id") != directory.name or not job.get("sf_alias")
            or (directory / "job.json").stat().st_uid != os.getuid()):
        raise ValueError("Not an owned job")
    digest = hashlib.sha256(raw).hexdigest()
    receipts = {}
    for name in ("live", "submission", "reconnect"):
        path = directory / (name + ".json")
        if path.is_symlink():
            raise ValueError("Unsafe receipt")
        if path.exists():
            if not path.is_file() or path.stat().st_uid != os.getuid():
                raise ValueError("Unsafe receipt")
            data = json.loads(path.read_bytes())
            if not isinstance(data, dict):
                raise ValueError("Invalid receipt")
            receipts[name] = data
    state = receipts.get("live", {})
    if "live" in receipts and (state.get("run_id") != directory.name or state.get("job_digest") != digest
                               or state.get("host_alias") != job["sf_alias"]):
        raise ValueError("Wrong job identity")
    claim = None
    if _pending_claim(base, directory.name):
        claim = admission.reservation(base, directory)
        if not isinstance(claim, dict) or not claim.get("owner") or (state and claim["owner"] != state.get("owner")):
            raise ValueError("Unexpected signup reservation")
    submission = receipts.get("submission", {})
    status = state.get("status") or submission.get("status") or "prepared"
    if cutoff is not None:
        stamp = (state.get("disposed_at") or state.get("updated_at") or submission.get("updated_at")
                 or job.get("created_at"))
        when = _parse_time(stamp)
        if when is None or when > cutoff:
            return None
    worker = None
    if state and not state.get("disposed_at"):
        docker = Docker(state.get("context"))
        # The recorded engine and container tie "no such container" to this launch.
        worker = docker.idle_worker(job, state.get("owner"), record=state)
    summary = dict(job=str(directory.relative_to(base / "runs")), status=status, host_alias=job["sf_alias"],
                   release_worker=bool(worker), release_reservation=bool(claim))
    fingerprint = hashlib.sha256(json.dumps(
        [summary, digest, receipts, claim, worker], sort_keys=True
    ).encode()).hexdigest()
    return _Plan(summary, fingerprint, job, state, claim, worker)


def _discard(directory, base, plan: _Plan):
    state = plan.state
    if plan.worker:
        docker = Docker(state["context"])
        # An accepted but delayed exec can still start after the first idle check.
        if state.get("dispatched") and state.get("exit_code") is None:
            attempt = state.get("attempt")
            if type(attempt) is not int or attempt < 1:
                raise ValueError("Invalid attempt")
            marker = directory / "work/.harness" / f"attempt-{attempt}.started"
            if marker.resolve() != marker:
                raise ValueError("Unsafe worker marker")
            if not marker.exists():
                if not state.get("exclusive_start"):
                    raise BlockingIOError("Cannot exclude delayed launch")
                with marker.open("x") as stream:
                    stream.write("cancelled\n")
        docker.remove(plan.job, state["owner"], idle_id=plan.worker, record=state)
    if plan.claim:
        with admission.registry_lock(base):
            if admission.reservation(base, directory) != plan.claim:
                raise ValueError("Signup reservation changed")
            admission.release(base, plan.job, plan.claim)
    shutil.rmtree(directory)


def discard_draft(directory: Path, original: os.stat_result, reviewed: str) -> bool:
    """Discard only an untouched, never submitted draft created by this review."""
    root = jobs_root()
    try:
        if (not shutil.rmtree.avoids_symlink_attacks or directory.parent != root
                or not regular(directory) or not _private_owned(root)
                or not os.path.samestat(directory.lstat(), original)):
            return False
        with ExitStack() as stack:
            _lock_files(directory, stack)
            if _eligible(directory, datetime.now(timezone.utc), root.parent) != (True, "prepared"):
                return False
            if digest(directory) != reviewed:
                return False
            job = spec.validate_job(directory)
            expected = {"source", "job.json", "scenario.json", "effective-flags.yml"}
            if job.get("runner_digest"):
                expected.add("runner")
            if {path.name for path in directory.iterdir()} != expected:
                return False
            shutil.rmtree(directory)
            return True
    except (OSError, ValueError, RuntimeError, TypeError, KeyError):
        return False


def _prune_verification(cutoff, older_than_days, apply):
    """Select only completed stand-alone verify-org receipts under the private root."""
    root = builds_base() / "verification"
    if not regular(root) or (root.exists() and (not root.is_dir() or not _private_owned(root))):
        raise ValueError("Unsafe verification receipt root")
    eligible, skipped, removed = [], [], []
    for directory in sorted(root.glob("verify-*")):
        try:
            receipt = directory / ".readback/features.json"
            if (not _private_owned(directory) or not directory.is_dir()
                    or not re.fullmatch(r"verify-[a-z0-9_]{8}", directory.name)
                    or (load_json(receipt) or {}).get("status") not in ("passed", "failed")):
                skipped.append({"job_key": directory.name, "reason": "missing_or_unsafe_state"})
                continue
            if receipt.stat().st_mtime >= cutoff.timestamp():
                skipped.append({"job_key": directory.name, "reason": "too_recent"})
                continue
            eligible.append(directory.name)
            if apply:
                shutil.rmtree(directory)
                removed.append(directory.name)
        except OSError:
            skipped.append({"job_key": directory.name, "reason": "unavailable"})
    return dict(root=str(root), older_than_days=older_than_days, apply=apply,
                eligible=eligible, skipped=skipped, removed=removed)


def prune_jobs(*, verification: bool = False, older_than_days: int | None = None, apply: bool = False,
               force: bool = False, jobs: list[Path] | None = None, confirm: str | None = None) -> dict:
    """Force can discard inactive jobs only after confirmation of a specific preview."""
    if confirm is not None and not (force and apply):
        raise ValueError("Use --confirm only with --force --apply")
    minimum = 0 if force else _MIN_AGE_DAYS
    if older_than_days is None:
        older_than_days = minimum
    if type(older_than_days) is not int or older_than_days < minimum:
        raise ValueError(f"older_than_days must be at least {minimum}")
    try:
        cutoff = datetime.now(timezone.utc) - timedelta(days=older_than_days)
    except OverflowError:
        raise ValueError("Artifact age exceeds the supported date range") from None
    # Source and CCI workspaces legitimately contain symlinks. Use descriptor-
    # relative deletion, which unlinks those entries without following targets.
    if apply and not shutil.rmtree.avoids_symlink_attacks:
        raise ValueError("Safe artifact removal is unsupported on this system")
    if verification:
        if force or jobs is not None:
            raise ValueError("Use --verification separately from --force and --job")
        return _prune_verification(cutoff, older_than_days, apply)
    root = jobs_root()
    parent = root.parent
    if parent.is_symlink() or (parent.exists() and not _private_owned(parent)):
        raise ValueError("Unsafe isolated-build artifact root")
    if root.is_symlink() or (root.exists() and (not root.is_dir() or not _private_owned(root))):
        raise ValueError("Unsafe isolated-build artifact root")

    eligible, skipped, removed = [], [], []
    candidates = list(_discover(root)) if root.exists() else []
    if jobs is not None:
        # Only filter discovered jobs. Never follow a user-supplied path to delete it.
        selected = {root / job for job in jobs}
        if not selected or selected.difference(candidates):
            raise ValueError("Select exact private job directories under ~/.rlm-builds/runs")
        candidates = [path for path in candidates if path in selected]
    plans = {}
    for directory in candidates:
        try:
            if directory.is_symlink() or not directory.is_dir() or not _private_owned(directory):
                skipped.append({"job_key": directory.name, "reason": "not_a_private_owned_job"})
                continue
        except OSError:
            skipped.append({"job_key": directory.name, "reason": "active_or_unsafe"})
            continue
        try:
            with ExitStack() as stack:
                _lock_files(directory, stack)
                if force:
                    plan = _force_plan(directory, parent, cutoff if older_than_days else None)
                    ok, reason = plan is not None, "too_recent_or_invalid_timestamp"
                else:
                    ok, reason = _eligible(directory, cutoff, parent)
                if not ok:
                    skipped.append({"job_key": directory.name, "reason": reason})
                    continue
                # Include the containing batch path for grouped runs while the
                # stable run ID remains the machine key.
                label = str(directory.relative_to(root))
                eligible.append(label)
                if force:
                    plans[label] = (plan.summary, plan.fingerprint)
                elif apply:
                    shutil.rmtree(directory)
                    removed.append(label)
        except DockerError:
            skipped.append({"job_key": directory.name, "reason": "worker_inactivity_unverified"})
        except (OSError, ValueError, TypeError):
            skipped.append({"job_key": directory.name, "reason": "active_or_unsafe"})
    result = dict(root=str(root), older_than_days=older_than_days, force=force, apply=apply,
                  eligible=eligible, skipped=skipped, removed=removed)
    if not force:
        return result
    token = hashlib.sha256(json.dumps(plans, sort_keys=True).encode()).hexdigest()[:16]
    result.update(warning=_WARNING, jobs=[row for row, _ in plans.values()], confirmation=token)
    if apply:
        if confirm != token:
            raise ValueError("Missing or stale confirmation. Preview the same selection with --force first.")
        for label, (_, expected) in plans.items():
            directory = root / label
            try:
                with ExitStack() as stack:
                    if not regular(directory) or not _private_owned(directory):
                        raise ValueError("Job changed")
                    _lock_files(directory, stack)
                    plan = _force_plan(directory, parent, cutoff if older_than_days else None)
                    if not plan or plan.fingerprint != expected:
                        raise ValueError("Job changed")
                    _discard(directory, parent, plan)
                    removed.append(label)
            except (OSError, ValueError, DockerError, TypeError):
                skipped.append({"job_key": directory.name, "reason": "changed_or_cleanup_failed"})
    return result


def _discover(root: Path, depth: int = 2):
    """Discover direct or grouped jobs without traversing links or unsafe folders."""
    for child in sorted(root.iterdir()):
        if child.name.startswith(".") or child.is_symlink() or not child.is_dir():
            continue
        try:
            if not _private_owned(child):
                continue
        except OSError:
            continue
        if RUN_ID.fullmatch(child.name):
            yield child
        elif depth and not (child / "job.json").exists():
            yield from _discover(child, depth - 1)
