"""Resolve host-defined verification profiles to small, serializable plans."""
from __future__ import annotations

import re
from pathlib import Path

import yaml

from . import core_checks, portal_checks

PROFILES = Path(__file__).resolve().parents[3] / "config/verification-profiles.yml"
DEFAULT = "enhanced"
LEGACY = ("estimated_tax", "large_stx", "asset_lifecycle_actions", "prm_partner_grants")


def _catalog(*groups):
    result = {}
    for group in groups:
        for key, check in group.items():
            if key in result or not re.fullmatch(r"[a-z][a-z0-9_]*", key):
                raise ValueError(f"Duplicate or invalid verification ID: {key}")
            result[key] = check
    return result


CHECKS = _catalog(core_checks.CHECKS, portal_checks.CHECKS)


def plan(name, checks):
    """Validate even saved plans without rereading a possibly changed profile."""
    if not isinstance(name, str) or not re.fullmatch(r"[a-z][a-z0-9_-]{0,47}", name):
        raise ValueError("Invalid verification profile name")
    if (not isinstance(checks, list) or not checks
            or any(not isinstance(key, str) or key not in CHECKS for key in checks)
            or len(checks) != len(set(checks))):
        raise ValueError(f"Choose one or more distinct verification checks for {name} from {', '.join(CHECKS)}")
    return {"profile": name, "checks": list(checks)}


def validate(selection):
    if not isinstance(selection, dict) or set(selection) != {"profile", "checks"}:
        raise ValueError("Invalid verification selection")
    return plan(selection["profile"], selection["checks"])


def profiles():
    """Load trusted names and check IDs only. Job source cannot supply commands."""
    try:
        data = yaml.safe_load(PROFILES.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError) as exc:
        raise ValueError("Cannot read config/verification-profiles.yml") from exc
    if not isinstance(data, dict) or DEFAULT not in data or "custom" in data:
        raise ValueError("Verification profiles must include enhanced and reserve custom for manual selection")
    return {key: plan(key, checks) for key, checks in data.items()}


def resolve(profile=None, checks=None):
    if checks is not None:
        if profile not in (None, "custom"):
            raise ValueError("Choose a named verification profile or individual checks")
        return plan("custom", checks)
    options = profiles()
    name = DEFAULT if profile is None else profile
    if name not in options:
        raise ValueError(f"Choose a verification profile from {', '.join(options)} or supply --verify-check")
    return options[name]


def require_flags(selection, flags):
    """An incomplete flag file must never look like a disabled feature."""
    required = {name for key in validate(selection)["checks"] for name in CHECKS[key].flags}
    missing = sorted(name for name in required if not isinstance(flags.get(name), bool))
    if missing:
        raise ValueError("Expected boolean effective flags for " + ", ".join(missing))
