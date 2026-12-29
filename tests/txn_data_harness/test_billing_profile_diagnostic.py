"""Safety checks for the isolated billing profile continuation command."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

from scripts.txn_data_harness import billing_profile_diagnostic as diagnostic


def _cli_result(result, returncode=0):
    return SimpleNamespace(returncode=returncode, stdout=json.dumps({"result": result}))


def test_confirmed_scratch_requires_matching_active_unexpired_org(monkeypatch):
    now = datetime.now(timezone.utc)
    calls = []

    org_id = "00D000000000001AAA"

    def run(command, **_kwargs):
        calls.append(command)
        if command[2] == "display":
            return _cli_result({"id": org_id, "username": "scratch"})
        if command[2] == "list":
            return _cli_result({"scratchOrgs": [{
                "orgId": org_id, "devHubUsername": "devhub",
                "status": "Active", "expirationDate": (now + timedelta(days=1)).isoformat(),
            }]})
        return _cli_result({"records": [{
            "ScratchOrg": org_id[:15],
            "ExpirationDate": (now + timedelta(days=1)).isoformat(),
        }]})

    monkeypatch.setattr(diagnostic.subprocess, "run", run)
    assert diagnostic._confirmed_scratch("scratch-alias") == (org_id, "devhub")
    assert calls[0][0:5] == ["sf", "org", "display", "--target-org", "scratch-alias"]
    assert calls[1][0:5] == ["sf", "org", "list", "--all", "--skip-connection-status"]
    assert calls[2][0:5] == ["sf", "data", "query", "--target-org", "devhub"]


def test_confirmed_scratch_refuses_non_scratch_or_expired(monkeypatch):
    now = datetime.now(timezone.utc)

    def run(command, **_kwargs):
        if command[2] == "display":
            return _cli_result({"id": "00D000000000001AAA"})
        if command[2] == "list":
            return _cli_result({"scratchOrgs": [{
            "orgId": "00D000000000002AAA", "status": "Active",
            "expirationDate": (now + timedelta(days=1)).isoformat(),
        }, {
            "orgId": "00D000000000001AAA", "status": "Expired",
            "expirationDate": (now - timedelta(days=1)).isoformat(),
        }]})
        raise AssertionError("Dev Hub query must not run for expired registration")

    monkeypatch.setattr(diagnostic.subprocess, "run", run)
    assert diagnostic._confirmed_scratch("alias") is None


def test_confirmed_scratch_fails_closed_when_cli_fails(monkeypatch):
    monkeypatch.setattr(
        diagnostic.subprocess,
        "run",
        lambda *_args, **_kwargs: SimpleNamespace(returncode=1, stdout="{}"),
    )
    assert diagnostic._confirmed_scratch("alias") is None
