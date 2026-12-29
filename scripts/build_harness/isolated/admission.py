"""Short cross-process critical sections for local isolated builds."""

from __future__ import annotations

import fcntl
import json
from collections import Counter
from contextlib import contextmanager
from pathlib import Path

from .fsutil import atomic_write_json


@contextmanager
def registry_lock(base: Path):
    """Serialize admission and CLI registry writes, never a whole build."""
    path = base / "coordinator.lock"
    if path.is_symlink():
        raise ValueError("Cannot lock a symlink")
    with path.open("a") as handle:
        fcntl.flock(handle, fcntl.LOCK_EX)
        yield


def _pending(base):
    path = base / "pending-signups"
    if path.is_symlink():
        raise ValueError("Unsafe signup directory")
    path.mkdir(mode=0o700, exist_ok=True)
    return path


def reserve(base, directory, job, state):
    """Account for a signup before Salesforce can include it in its limits."""
    root = _pending(base)
    target = root / (job["run_id"] + ".json")
    if target.is_symlink() or target.exists():
        raise ValueError("Scratch signup already reserved")
    atomic_write_json(target, dict(directory=str(directory), owner=state["owner"],
                                   hub_id=state["hub_id"], context=state.get("context"),
                                   host_alias=job.get("sf_alias")))


def reservation(base, directory):
    """Return only this exact job's reservation. Serialize changes with registry_lock."""
    path = _pending(base) / (directory.name + ".json")
    if path.is_symlink():
        raise ValueError("Unsafe signup reservation")
    if not path.is_file():
        return None
    claim = json.loads(path.read_text())
    if claim.get("directory") != str(directory):
        raise ValueError("Signup reservation directory mismatch")
    return claim


def release(base, job, state):
    path = _pending(base) / (job["run_id"] + ".json")
    if path.is_symlink():
        raise ValueError("Unsafe signup reservation")
    if path.exists() and json.loads(path.read_text())["owner"] == state["owner"]:
        path.unlink()


def pending_hubs(base, hubs, *, locked_unused=(), aliases=()):
    """Count requests that are still in flight, including detached workers.

    Release a completed signup after the Hub counters have moved. If a monitor
    is detached before confirming creation, retain the claim until recovery.
    """
    totals = Counter()
    limits = {info["hub_id"]: info for info in hubs.values()}
    for path in _pending(base).glob("*.json"):
        if path.is_symlink():
            raise ValueError("Unsafe signup reservation")
        claim = json.loads(path.read_text())
        directory = Path(claim["directory"])
        if directory.name != path.stem or directory.resolve() != directory:
            raise ValueError("Invalid signup reservation")
        live = directory / "live.json"
        state = json.loads(live.read_text()) if live.is_file() else {}
        if state and state.get("owner") != claim["owner"]:
            raise ValueError("Signup reservation owner changed")
        # A verified host alias can precede propagation of the Hub counters.
        done = state.get("no_creation") or state.get("disposed_at")
        if not live.exists() and directory in locked_unused:
            # The caller already owns this unused job's exclusive lock. A
            # previous process died after reserving it but before dispatch.
            done = True
        elif not state.get("dispatched") and not state.get("signup_started_at"):
            # A coordinator that died before launch no longer holds this job.
            try:
                job_file = (directory / "job.json").open("rb")
            except FileNotFoundError:
                # Keep claims for incomplete directories. Only a missing
                # directory with no live state can be treated as abandoned.
                done = done or (not state and not directory.exists())
            else:
                with job_file:
                    try:
                        fcntl.flock(job_file, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    except BlockingIOError:
                        pass
                    else:
                        done = True
        elif state.get("signup_completed_at") and claim["hub_id"] in limits:
            previous = state["capacity_at_admission"]
            current = limits[claim["hub_id"]]
            # One observed decrement must not release multiple concurrent
            # signups admitted against the same limits snapshot.
            ahead = state.get("reserved_before", 0)
            if all(current[key] < previous[key] - ahead for key in ("active", "daily")):
                done = True
        if done:
            path.unlink()
        else:
            alias = claim.get("host_alias") or state.get("host_alias")
            if alias and alias.casefold() in aliases:
                raise ValueError("Scratch alias reserved by another signup. Recover the original job first.")
            totals[claim["hub_id"]] += 1
    return totals
