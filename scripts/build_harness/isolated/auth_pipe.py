"""Transfer an org auth URL between isolated CLI invocations."""

from __future__ import annotations

import json
import re
import subprocess
from typing import Sequence


class HandoffError(RuntimeError):
    """Raised when auth export or import cannot be completed safely."""


class MissingExport(HandoffError):
    """The CLI has no transferable scratch credential."""


def _run(command: Sequence[str], *, input_text: str | None, timeout: float) -> subprocess.CompletedProcess[str]:
    """Run one CLI with private output and a deliberately small environment."""
    try:
        return subprocess.run(
            list(command),
            input=input_text,
            stdin=subprocess.DEVNULL if input_text is None else None,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            timeout=timeout,
            check=False,
            cwd="/",
            env={},
        )
    except subprocess.TimeoutExpired:
        raise HandoffError("Authentication handoff command timed out") from None
    except (OSError, ValueError):
        raise HandoffError("Authentication handoff command could not be started") from None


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
    if any(not isinstance(alias, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.@+-]*", alias)
           for alias in (source_alias, destination_alias)):
        raise HandoffError("Authentication handoff alias is invalid")
    if not isinstance(timeout, (int, float)) or timeout <= 0:
        raise HandoffError("Authentication handoff timeout is invalid")

    exported = _run(
        [*source, "org", "auth", "show-sfdx-auth-url", "--target-org", source_alias, "--json"],
        input_text=None,
        timeout=float(timeout),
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
    if auth_url is None:
        raise MissingExport("Authentication export did not contain a valid auth URL")
    if not isinstance(auth_url, str) or not re.fullmatch(
        r"force://[^:@\s]*:[^:@\s]*:[^:@\s]+@[A-Za-z0-9.-]+", auth_url,
    ):
        raise HandoffError("Authentication export did not contain a valid auth URL")

    # The CLI treats the next flag as a file argument unless stdin has an
    # explicit "-" value. Never let it consume --alias as the credential.
    imported = _run(
        [*destination, "org", "login", "sfdx-url", "--sfdx-url-stdin", "-", "--alias", destination_alias, "--json"],
        input_text=auth_url + "\n",
        timeout=float(timeout),
    )
    if imported.returncode != 0:
        raise HandoffError("Authentication import failed")
    try:
        result = json.loads(imported.stdout)
    except ValueError:
        raise HandoffError("Authentication import returned malformed output") from None
    if not isinstance(result, dict) or type(result.get("status")) is not int or result.get("status") != 0:
        raise HandoffError("Authentication import failed")
