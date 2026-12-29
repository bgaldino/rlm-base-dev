"""Read-only Dev Hub compatibility checks for pinned scratch shapes."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from . import live_auth

_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.@+-]*\Z")
_INSTANCE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{1,31}\Z")


def shape_definition(directory: str | Path, shape: str) -> tuple[Path, dict[str, Any]]:
    if not isinstance(shape, str) or not _NAME.fullmatch(shape):
        raise ValueError("Invalid org shape name")
    root = Path(directory).resolve()
    source = root / "source"
    try:
        from ..harness.config import load_cci
        cci = load_cci(source / "cumulusci.yml")
    except (OSError, ValueError, TypeError):
        raise ValueError("Unable to read job CumulusCI configuration") from None
    scratch = ((cci.get("orgs") or {}).get("scratch") or {})
    shape_def = scratch.get(shape) if isinstance(scratch, dict) else None
    config_file = shape_def.get("config_file") if isinstance(shape_def, dict) else None
    if not isinstance(config_file, str) or not config_file:
        raise ValueError("Selected org shape has no scratch definition")
    path = (source / config_file).resolve()
    try:
        path.relative_to(source.resolve())
    except ValueError:
        raise ValueError("Scratch definition path escapes the job source") from None
    try:
        config = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError):
        raise ValueError("Scratch definition is missing or invalid") from None
    if not isinstance(config, dict):
        raise ValueError("Scratch definition is invalid")
    return path, config


def _report(shape: str, instance: str | None, *, compatible: bool, verified: bool,
            reason: str) -> dict[str, Any]:
    return {"compatible": compatible, "verified": verified, "reason": reason,
            "shape": shape, "instance": instance}


def check_hub_compatibility(host: list[str], directory: str | Path, job: dict,
                            *, allow_unverified: bool = False) -> dict[str, Any]:
    """Check the selected hub for evidence relevant to a pinned instance.

    Active signup history is evidence the instance has been used, not a guarantee
    that a new signup will succeed. Missing history is unknown, not proof of
    incompatibility.
    """
    if not isinstance(job, dict):
        raise ValueError("Invalid isolated job")
    shape = job.get("org_shape")
    _, config = shape_definition(directory, shape)
    instance = config.get("instance")
    if instance is None:
        return _report(shape, None, compatible=True, verified=True, reason="unpinned")
    if not isinstance(instance, str) or not _INSTANCE.fullmatch(instance):
        raise ValueError("Pinned org shape has an invalid instance")
    hub = job.get("dev_hub")
    if not isinstance(hub, str) or not _NAME.fullmatch(hub):
        raise ValueError("Invalid Dev Hub alias")

    try:
        described = live_auth._run(
            host,
            ["sobject", "describe", "--sobject", "ScratchOrgInfo", "--target-org", hub, "--json"],
            label="ScratchOrgInfo field check",
        )
    except live_auth.SalesforceError:
        raise ValueError("Dev Hub ScratchOrgInfo field check failed") from None
    result = described.get("result")
    fields = result.get("fields") if isinstance(result, dict) else None
    if not isinstance(fields, list) or any(not isinstance(field, dict) for field in fields):
        raise ValueError("Dev Hub ScratchOrgInfo field check returned invalid data")
    instance_field = next((field for field in fields if field.get("name") == "Instance"), None)
    if not isinstance(instance_field, dict) or instance_field.get("createable") is not True:
        raise ValueError("Dev Hub cannot set ScratchOrgInfo.Instance for pinned scratch shapes")

    # The instance value comes from a validated repository shape. The SOQL
    # literal is additionally restricted above, so it cannot alter the query.
    try:
        records = live_auth._query(
            host, hub,
            "SELECT Id FROM ScratchOrgInfo "
            f"WHERE SignupInstance = '{instance}' AND Status = 'Active' AND ScratchOrg != null LIMIT 1",
            label="Pinned instance history check",
        )
    except live_auth.SalesforceError:
        return _unknown(shape, instance, allow_unverified, "instance-history-unavailable")
    if records:
        return _report(shape, instance, compatible=True, verified=True,
                       reason="active-signup-history; new signup support is not guaranteed")
    return _unknown(shape, instance, allow_unverified, "no-positive-instance-history")


def _unknown(shape: str, instance: str, allow_unverified: bool, reason: str) -> dict[str, Any]:
    if allow_unverified:
        return _report(shape, instance, compatible=True, verified=False,
                       reason=f"{reason}; explicit override")
    raise ValueError(
        f"Dev Hub compatibility for pinned instance {instance} is unverified ({reason}); "
        "use --allow-unverified-instance only if you accept the risk"
    )
