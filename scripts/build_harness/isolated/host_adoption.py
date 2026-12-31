"""Adopt a host-created scratch login into the worker's native CCI keychain.

This module intentionally constructs a ScratchOrgConfig from verified metadata.
It never calls ``get_org`` for a missing alias or reads ``sfdx_info``: either could
trigger a lazy scratch signup or print authentication material.
"""
from __future__ import annotations

import json
import sys
from datetime import datetime, timedelta, timezone
from typing import Any


def _parse_created_at(value: str) -> datetime:
    if not isinstance(value, str) or not value:
        raise ValueError("created_at must be a UTC ISO timestamp")
    normalized = value[:-1] + "+00:00" if value.endswith("Z") else value
    result = datetime.fromisoformat(normalized)
    if result.tzinfo is None or result.utcoffset() != timedelta(0):
        raise ValueError("created_at must include UTC timezone")
    return result.astimezone(timezone.utc).replace(tzinfo=None)


def adopt_host_created_scratch(
    runtime: Any,
    *,
    org_alias: str,
    org_id: str,
    username: str,
    worker_sf_alias: str,
    created_at: str,
    days: int,
) -> Any:
    """Store and verify a materialized CCI scratch config without creating an org."""
    if not all(isinstance(value, str) and value.strip() for value in
               (org_alias, org_id, username, worker_sf_alias)):
        raise ValueError("org alias, org ID, username and worker SF alias are required")
    if not isinstance(days, int) or isinstance(days, bool) or not 1 <= days <= 30:
        raise ValueError("days must be an integer from 1 to 30")
    created = _parse_created_at(created_at)

    from cumulusci.core.config import ScratchOrgConfig

    keychain = runtime.keychain
    config = {
        "created": True,
        "scratch": True,
        "org_id": org_id,
        "username": username,
        "sfdx_alias": worker_sf_alias,
        "date_created": created,
        "days": days,
        # Deliberately omit config_file. CCI's lazy create path requires it.
    }
    org = ScratchOrgConfig(config, org_alias, keychain=keychain)
    keychain.set_org(org)

    # Reload from the keychain, then check only local metadata. Do not touch
    # sfdx_info, whose fallback can call `sf org display` and expose credentials.
    adopted = keychain.reload_org(org_alias)
    if not isinstance(adopted, ScratchOrgConfig):
        raise ValueError("worker keychain did not reload a ScratchOrgConfig")
    if adopted.created is not True or adopted.scratch is not True or adopted.org_id != org_id:
        raise ValueError("worker keychain scratch identity did not match input")
    if adopted.username != username or adopted.sfdx_alias != worker_sf_alias:
        raise ValueError("worker keychain scratch login did not match input")
    if adopted.config_file:
        raise ValueError("adopted config unexpectedly permits lazy scratch creation")
    return adopted


def _main() -> int:
    try:
        payload = json.load(sys.stdin)
        if not isinstance(payload, dict):
            raise ValueError("input must be a JSON object")
        required = ("org_alias", "org_id", "username", "worker_sf_alias", "created_at", "days")
        if any(key not in payload for key in required):
            raise ValueError("input is missing required fields")

        from cumulusci.cli.runtime import CliRuntime

        runtime = CliRuntime()
        adopt_host_created_scratch(runtime, **{key: payload[key] for key in required})
        return 0
    except Exception as exc:
        # Keep diagnostics free of exception details: CCI/SF errors can contain
        # usernames, URLs, or token-bearing command output.
        print(f"host scratch adoption failed ({type(exc).__name__})", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(_main())
