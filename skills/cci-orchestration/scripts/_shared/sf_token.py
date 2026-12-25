#!/usr/bin/env python3
# GENERATED COPY of scripts/sf_token.py. Do not edit: change the source and run scripts/ai/sync_skill_copies.py.
"""Org instance URL and access token from the sf CLI, without SF_TEMP_SHOW_SECRETS.

Since sf 2.136.8 (May 2026, forcedotcom/cli#3560), ``sf org display --json`` redacts
``result.accessToken`` to a placeholder unless ``SF_TEMP_SHOW_SECRETS=true`` is
set. :func:`org_auth` takes the instance URL from ``sf org display`` and, when
the token it returns is not a real one, fetches it with
``sf org auth show-access-token --json``, which sf never redacts. Scripts that
call Salesforce REST directly use this so they keep working once the variable is
gone. (CumulusCI 4.10.1, the project's minimum, has the same fallback for its own
token reads, so nothing in the supported setup needs the variable.)

A real token starts with the org's ``00D`` Id prefix. Matching that, rather than
the placeholder wording, keeps the check stable if sf changes its text. This is
the only copy of the rule: ``robot/rlm-base/resources/SalesforceAPI.py`` imports it.

The token is never logged, printed, or put in an exception message, and a JSON
decode error from a command whose stdout may hold the token is never chained.

Stdlib only, so any script can import it after putting ``scripts/`` on
``sys.path``::

    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from sf_token import org_auth
"""

import json
import logging
import subprocess
from typing import Tuple

from sf_errors import sf_error_message

_logger = logging.getLogger(__name__)

_REAL_TOKEN_PREFIX = "00D"
DEFAULT_TIMEOUT = 60


class SfTokenError(RuntimeError):
    """The sf CLI could not provide an instance URL or a usable access token."""


def looks_like_a_real_token(token) -> bool:
    return isinstance(token, str) and token.startswith(_REAL_TOKEN_PREFIX)


def _run_json(args, alias: str, timeout: int, *, credential: bool = False) -> dict:
    """Run ``sf <args> --json`` and return the parsed ``result`` object.

    With ``credential``, a failure reports only the alias and return code: the
    command prints the token on stdout, and a failed or partial run could too.
    """
    label = "sf " + " ".join(args)
    try:
        proc = subprocess.run(
            ["sf", *args, "--json"], capture_output=True, text=True, timeout=timeout
        )
    except subprocess.TimeoutExpired:
        # `from None`: TimeoutExpired keeps the captured stdout, which can hold
        # the token.
        raise SfTokenError(
            f"{label} timed out after {timeout} seconds for org '{alias}'."
        ) from None
    if proc.returncode != 0:
        if credential:
            raise SfTokenError(
                f"{label} failed for org '{alias}' (rc={proc.returncode}). "
                f"Run `{label}` without --json to see why."
            )
        # The JSON failure `message` (stdout) is the cause; stderr often holds only an update
        # notice. Raw stdout is left out because `sf org display` prints the token there when
        # the SF_TEMP_SHOW_SECRETS shim is on; sf_error_message reads only the failure message.
        detail = sf_error_message(proc)
        raise SfTokenError(
            f"{label} failed for org '{alias}' (rc={proc.returncode}): {detail}"
        )
    try:
        data = json.loads(proc.stdout)
    except json.JSONDecodeError:
        # `from None`: the decode error keeps the raw stdout in `.doc`.
        raise SfTokenError(f"{label} returned non-JSON output for org '{alias}'.") from None
    result = data.get("result") if isinstance(data, dict) else None
    if result is None:
        return {}
    if not isinstance(result, dict):
        raise SfTokenError(
            f"{label} returned an unexpected JSON shape for org '{alias}'."
        )
    return result


def org_auth(alias: str, timeout: int = DEFAULT_TIMEOUT) -> Tuple[str, str]:
    """Return ``(instance_url, access_token)`` for an sf CLI alias or username."""
    if not alias:
        raise SfTokenError("An sf org alias or username is required.")
    info = _run_json(["org", "display", "--target-org", alias], alias, timeout)
    instance_url = (info.get("instanceUrl") or "").rstrip("/")
    if not instance_url:
        raise SfTokenError(f"sf org display did not return instanceUrl for org '{alias}'.")
    token = info.get("accessToken")
    if not looks_like_a_real_token(token):
        _logger.info(
            "sf org display returned a redacted or missing accessToken; "
            "falling back to sf org auth show-access-token"
        )
        token = _run_json(
            ["org", "auth", "show-access-token", "--target-org", alias], alias, timeout,
            credential=True,
        ).get("accessToken")
        if not looks_like_a_real_token(token):
            raise SfTokenError(
                f"sf org auth show-access-token did not return a usable access "
                f"token for org '{alias}'."
            )
    return instance_url, token
