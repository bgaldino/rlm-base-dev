"""Verify a pre-registered scratch org without triggering CCI signup."""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

# Each CCI script exits non-zero when it cannot answer (CumulusCI missing, an unreadable keychain,
# any other error), so a probe failure is never read as a negative answer. An alias CumulusCI does
# not know is an answer: `OrgNotFound` is caught on its own.
_CCI_CHECK = """import json, sys
try:
    from cumulusci.cli.runtime import CliRuntime
    from cumulusci.core.config import ScratchOrgConfig
    from cumulusci.core.exceptions import OrgNotFound
    keychain = CliRuntime().keychain
    try:
        org = keychain.get_org(sys.argv[1])
    except OrgNotFound:
        org = None
    good = (isinstance(org, ScratchOrgConfig) and org.scratch and org.created and not org.expired
            and org.sfdx_alias == sys.argv[2]
            and not getattr(org, 'config_file', None))
    org_id = org.config.get('org_id') if good else None
except Exception:
    sys.exit(3)
print(json.dumps({'registered_scratch': bool(good), 'org_id': org_id if isinstance(org_id, str) else None}))
"""

# The registration CumulusCI resolves for `--org <alias>` on every task and on scratch_delete.
# Reads the stored config only: touching `sfdx_info` or `org_id` on the object could make
# CumulusCI create an org.
_CCI_BINDING = """import json, sys
try:
    from cumulusci.cli.runtime import CliRuntime
    from cumulusci.core.config import ScratchOrgConfig
    from cumulusci.core.exceptions import OrgNotFound
    keychain = CliRuntime().keychain
    try:
        org = keychain.get_org(sys.argv[1])
    except OrgNotFound:
        org = None
    live = bool(isinstance(org, ScratchOrgConfig) and org.scratch and org.created and not org.expired)
    org_id = org.config.get('org_id') if live else None
except Exception:
    sys.exit(3)
print(json.dumps({'live': live, 'org_id': org_id if isinstance(org_id, str) else None}))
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
    except Exception:  # any failure to run or read the probe is inconclusive, never an answer
        return None
    return payload if isinstance(payload, dict) else None


def check_adopted_org(root: Path, org_alias: str, sf_alias: str, expected_id: str) -> tuple[str | None, bool]:
    """Return (safe error or None, inconclusive).

    inconclusive is True when a probe could not run or gave no usable answer (timeout, missing
    CLI, CumulusCI import or keychain error, malformed output), so the org was neither confirmed
    nor refuted; False with an error means both probes answered and they do not match."""
    try:
        cci = _probe(root, [os.environ.get("RLM_CCI_PYTHON", sys.executable), "-c", _CCI_CHECK, org_alias, sf_alias], 30)
        sf_payload = _probe(root, ["sf", "org", "display", "--target-org", sf_alias, "--json"], 45)
    except Exception:
        cci = sf_payload = None
    sf = (sf_payload or {}).get("result")
    observed = sf.get("id") if isinstance(sf, dict) else None
    cci_answered = cci is not None and isinstance(cci.get("registered_scratch"), bool)
    if cci_answered and cci["registered_scratch"] is True and matching_org_ids(expected_id, cci.get("org_id"), observed):
        return None, False
    # A negative CCI answer refutes on its own; otherwise the sf read must have given an id.
    refuted = cci_answered and (cci["registered_scratch"] is False or matching_org_ids(observed))
    return (
        f"Adoption blocked: CCI scratch registration and sf alias `{sf_alias}` must both identify "
        f"Organization.Id `{expected_id}`. Observed `{observed if matching_org_ids(observed) else 'unavailable'}`."
    ), not refuted


def check_cci_binding(root: Path, org_alias: str, expected_id: str) -> tuple[str | None, bool]:
    """Whether CumulusCI's registration for `org_alias` is a live scratch org with `expected_id`.

    Returns (safe error or None, inconclusive), as check_adopted_org does. Every task and the
    scratch deletion run as `--org <org_alias>`, so CumulusCI's registration, not the sf alias,
    decides which org they act on."""
    try:
        cci = _probe(root, [os.environ.get("RLM_CCI_PYTHON", sys.executable), "-c", _CCI_BINDING, org_alias], 30)
    except Exception:
        cci = None
    if cci is None or not isinstance(cci.get("live"), bool):
        return (f"Could not read CumulusCI's registration of `{org_alias}` to confirm it is "
                f"Organization.Id `{expected_id}`."), True
    if cci["live"] and matching_org_ids(expected_id, cci.get("org_id")):
        return None, False
    if not cci["live"]:
        return (f"CumulusCI has no live scratch registration for `{org_alias}` (missing, expired or not "
                f"created), so a task would not run against Organization.Id `{expected_id}`."), False
    registered = cci.get("org_id")
    return (f"CumulusCI's registration of `{org_alias}` names Organization.Id "
            f"`{registered if matching_org_ids(registered) else 'unavailable'}`, not `{expected_id}`."), False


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
