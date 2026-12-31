"""Transfer an org auth URL between isolated CLI invocations."""

from __future__ import annotations

import json
import re
from .sf_cli import NAME, run_cli


class HandoffError(RuntimeError):
    """Raised when auth export or import cannot be completed safely."""


def transfer(
    source: list[str],
    destination: list[str],
    source_alias: str,
    destination_alias: str,
    *,
    timeout: float = 10,
) -> None:
    """Export an auth URL from source and pipe it directly into destination."""
    if not source or not destination or not all(isinstance(part, str) for part in (*source, *destination)):
        raise HandoffError("Authentication handoff command is invalid")
    if any(not isinstance(alias, str) or not NAME.fullmatch(alias)
           for alias in (source_alias, destination_alias)):
        raise HandoffError("Authentication handoff alias is invalid")
    if not isinstance(timeout, (int, float)) or timeout <= 0:
        raise HandoffError("Authentication handoff timeout is invalid")

    exported = run_cli(
        [*source, "org", "auth", "show-sfdx-auth-url", "--target-org", source_alias, "--json"],
        label="Authentication export", error=HandoffError, timeout=float(timeout),
    )
    if exported.returncode != 0:
        raise HandoffError("Authentication export failed")
    try:
        payload = json.loads(exported.stdout)
        result = payload.get("result") if isinstance(payload, dict) else None
        auth_url = result.get("sfdxAuthUrl") if isinstance(result, dict) else None
    except (ValueError, AttributeError, TypeError):
        payload = None
        auth_url = None
    if (
        not isinstance(payload, dict)
        or type(payload.get("status")) is not int
        or payload.get("status") != 0
        or not isinstance(payload.get("result"), dict)
    ):
        raise HandoffError("Authentication export returned malformed output")
    if not isinstance(auth_url, str) or not re.fullmatch(
        r"force://[^:@\s]*:[^:@\s]*:[^:@\s]+@[A-Za-z0-9.-]+", auth_url,
    ):
        raise HandoffError("Authentication export did not contain a valid auth URL")

    # The CLI treats the next flag as a file argument unless stdin has an
    # explicit "-" value. Never let it consume --alias as the credential.
    imported = run_cli(
        [*destination, "org", "login", "sfdx-url", "--sfdx-url-stdin", "-", "--alias", destination_alias, "--json"],
        input_text=auth_url + "\n",
        label="Authentication import", error=HandoffError, timeout=float(timeout),
    )
    if imported.returncode != 0:
        raise HandoffError("Authentication import failed")
    try:
        result = json.loads(imported.stdout)
    except ValueError:
        raise HandoffError("Authentication import returned malformed output") from None
    if not isinstance(result, dict) or type(result.get("status")) is not int or result.get("status") != 0:
        raise HandoffError("Authentication import failed")
