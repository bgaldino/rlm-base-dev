"""Short cross-process critical sections for local isolated builds."""

from __future__ import annotations

import fcntl
import json
from collections import Counter
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .fsutil import atomic_write_json

# Limits can lag by five minutes; one second covers HTTP Date precision.
# https://developer.salesforce.com/docs/platform/api-rest/guide/resources-limits.html
_LIMITS_PROPAGATION_GRACE = timedelta(minutes=5, seconds=1)


@contextmanager
def registry_lock(base: Path, *, blocking=True):
    """Serialize admission and CLI registry writes, never a whole build."""
    path = base / "coordinator.lock"
    if path.is_symlink():
        raise ValueError("Cannot lock a symlink")
    with path.open("a") as handle:
        flags = fcntl.LOCK_EX | (0 if blocking else fcntl.LOCK_NB)
        fcntl.flock(handle, flags)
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


def snapshot_claims(base, *, locked_unused=()):
    """Freeze confirmation evidence before querying limits, under registry_lock."""
    claims = []
    for path in _pending(base).glob("*.json"):
        if path.is_symlink():
            raise ValueError("Unsafe signup reservation")
        claim = json.loads(path.read_text())
        if (not isinstance(claim, dict) or any(
                not isinstance(claim.get(key), str) or not claim[key]
                for key in ("directory", "owner", "hub_id"))):
            raise ValueError("Invalid signup reservation")
        directory = Path(claim["directory"])
        if directory.name != path.stem or directory.resolve() != directory:
            raise ValueError("Invalid signup reservation")
        live = directory / "live.json"
        if live.is_symlink():
            raise ValueError("Unsafe signup lifecycle")
        state = json.loads(live.read_text()) if live.is_file() else {}
        if not isinstance(state, dict):
            raise ValueError("Invalid signup lifecycle")
        if state and state.get("owner") != claim["owner"]:
            raise ValueError("Signup reservation owner changed")
        done = state.get("no_creation") is True
        if directory in locked_unused and not (state.get("dispatched") or state.get("signup_started_at")):
            # The caller owns this unused job's exclusive lock. This includes
            # a checkout failure before the signup request was sent.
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
        if done:
            path.unlink()
        else:
            claims.append((path, claim, state))
    return claims


def _server_time(value):
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except (AttributeError, TypeError, ValueError) as exc:
        raise ValueError("Invalid quota server timestamp or deadline") from exc
    if parsed.tzinfo is None:
        raise ValueError("Quota server timestamps and deadlines must be timezone-aware")
    return parsed.astimezone(timezone.utc)


def pending_hubs(base, hubs, *, claims=None, locked_unused=(), aliases=()):
    """Hold confirmed signups through the documented five-minute limits lag.

    The first server observation after confirmation starts a durable grace
    period. Its extra second covers HTTP Date's one-second precision. Later
    observations can release it regardless of quota replenishment or deletion.
    Unconfirmed requests never age automatically.
    """
    if claims is None:
        claims = snapshot_claims(base, locked_unused=locked_unused)
    totals = Counter()
    limits = {info["hub_id"]: info for info in hubs.values()}
    for path, claim, state in claims:
        if state.get("host_verified") is True and claim["hub_id"] in limits:
            observed = _server_time(limits[claim["hub_id"]]["observed_at"])
            if "limits_safe_after" not in claim:
                deadline = (observed + _LIMITS_PROPAGATION_GRACE).isoformat()
                atomic_write_json(path, dict(claim, limits_safe_after=deadline))
                claim["limits_safe_after"] = deadline
            if observed >= _server_time(claim["limits_safe_after"]):
                path.unlink()
                continue
        alias = claim.get("host_alias") or state.get("host_alias")
        if alias is not None and not isinstance(alias, str):
            raise ValueError("Invalid reserved scratch alias")
        if alias and alias.casefold() in aliases:
            raise ValueError("Scratch alias reserved by another signup. Recover the original job first.")
        totals[claim["hub_id"]] += 1
    return totals
