"""Verify a pre-registered scratch org without triggering CCI signup."""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

_CCI_CHECK = """import json, sys
good = False
org = None
try:
    from cumulusci.cli.runtime import CliRuntime
    from cumulusci.core.config import ScratchOrgConfig
    org = CliRuntime().keychain.get_org(sys.argv[1])
    good = (isinstance(org, ScratchOrgConfig) and org.scratch and org.created and not org.expired
            and org.sfdx_alias == sys.argv[2]
            and not getattr(org, 'config_file', None))
except Exception:
    good = False
print(json.dumps({'registered_scratch': bool(good), 'org_id': org.config.get('org_id') if good else None}))
"""


def matching_org_ids(*values: Any) -> bool:
    """Compare case-sensitive 15-character IDs and retain any full ID suffix checks."""
    if not values or not all(
        isinstance(value, str) and re.fullmatch(r"00D[A-Za-z0-9]{12}(?:[A-Za-z0-9]{3})?", value)
        for value in values
    ):
        return False
    return len({value[:15] for value in values}) == 1 and len({value for value in values if len(value) == 18}) <= 1


def _probe(root: Path, command: list[str], timeout: int) -> dict | None:
    """Never surface credentials from command output or malformed responses.

    None means the probe could not run or gave no usable answer (inconclusive); a dict is an answer."""
    try:
        result = subprocess.run(
            command, cwd=str(root), capture_output=True, text=True, timeout=timeout, check=False,
        )
        payload = json.loads(result.stdout) if result.returncode == 0 else None
    except (OSError, subprocess.TimeoutExpired, ValueError):
        return None
    return payload if isinstance(payload, dict) else None


def check_adopted_org(root: Path, org_alias: str, sf_alias: str, expected_id: str) -> tuple[str | None, bool]:
    """Return (safe error or None, inconclusive).

    inconclusive is True when a probe could not run (timeout, missing CLI, bad output), so the
    org was neither confirmed nor refuted; False with an error is a confirmed mismatch."""
    cci = _probe(root, [os.environ.get("RLM_CCI_PYTHON", sys.executable), "-c", _CCI_CHECK, org_alias, sf_alias], 30)
    sf_payload = _probe(root, ["sf", "org", "display", "--target-org", sf_alias, "--json"], 45)
    sf = (sf_payload or {}).get("result")
    observed = sf.get("id") if isinstance(sf, dict) else None
    if cci and cci.get("registered_scratch") is True and matching_org_ids(expected_id, cci.get("org_id"), observed):
        return None, False
    return (
        f"Adoption blocked: CCI scratch registration and sf alias `{sf_alias}` must both identify "
        f"Organization.Id `{expected_id}`. Observed `{observed if matching_org_ids(observed) else 'unavailable'}`."
    ), cci is None or sf_payload is None


def verify_adopted_org(root: Path, org_alias: str, sf_alias: str, expected_id: str) -> str | None:
    """Return a safe error if either the CCI registration or SF alias fails to match."""
    return check_adopted_org(root, org_alias, sf_alias, expected_id)[0]


def display_org_id(root: Path, sf_alias: str) -> str | None:
    """The Organization.Id `sf org display` reports for an alias, or None when it gives no valid one.

    Recorded at signup so a later resume or deletion can tell the org it built from a
    different org that has since been given the same alias."""
    payload = _probe(root, ["sf", "org", "display", "--target-org", sf_alias, "--json"], 45)
    org = (payload or {}).get("result")
    observed = org.get("id") if isinstance(org, dict) else None
    return observed if matching_org_ids(observed) else None
