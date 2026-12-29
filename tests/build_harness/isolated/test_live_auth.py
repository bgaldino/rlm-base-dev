from __future__ import annotations

import subprocess

import pytest

from scripts.build_harness.isolated import live_auth
from scripts.build_harness.isolated.live_auth import Salesforce, SalesforceError


ORG = "00D123456789012AAA"
HUB = "00D987654321098AAA"
EXPIRATION = "2027-01-04"
JOB = {"sf_alias": "RLM__trial", "dev_hub": "hub-a"}
IDENTITY = {"org_id": ORG, "username": "trial@example.invalid", "expiration": EXPIRATION, "edition": "Developer"}


def test_preflight_returns_only_remaining_capacity(monkeypatch):
    def one(prefix, alias, *, label):
        assert (prefix, alias) == (["sf"], "hub-a")
        return HUB

    def run(prefix, args, *, label):
        assert args[:3] == ["org", "list", "limits"]
        return {"result": [{"name": "DailyScratchOrgs", "remaining": 900},
                           {"name": "ActiveScratchOrgs", "remaining": 18}]}

    monkeypatch.setattr(live_auth, "_one_org", one)
    monkeypatch.setattr(live_auth, "_run", run)
    assert Salesforce(["sf"]).preflight("hub-a") == {"hub_id": HUB, "active": 18, "daily": 900}


def test_identify_requires_matching_active_hub_record(monkeypatch):
    monkeypatch.setattr(live_auth, "_one_org", lambda prefix, alias, **kw: HUB if alias == "hub-a" else ORG)
    monkeypatch.setattr(live_auth, "_display", lambda prefix, alias: {"id": ORG, "username": IDENTITY["username"]})
    monkeypatch.setattr(live_auth, "_scratch_record", lambda prefix, hub, username: {
        "ScratchOrg": ORG, "SignupUsername": username, "Status": "Active", "DurationDays": 7,
        "ExpirationDate": EXPIRATION, "Edition": "Developer",
    })
    sf = Salesforce(["sf"], ["worker-sf"])
    assert sf.identify({**JOB, "days": 7}, HUB) == IDENTITY


def test_identify_rejects_inactive_or_different_scratch_record(monkeypatch):
    monkeypatch.setattr(live_auth, "_one_org", lambda prefix, alias, **kw: HUB if alias == "hub-a" else ORG)
    monkeypatch.setattr(live_auth, "_display", lambda prefix, alias: {"id": ORG, "username": IDENTITY["username"]})
    monkeypatch.setattr(live_auth, "_scratch_record", lambda *args: {
        "ScratchOrg": ORG, "SignupUsername": IDENTITY["username"], "Status": "Deleted",
        "DurationDays": 7, "ExpirationDate": EXPIRATION, "Edition": "Developer",
    })
    with pytest.raises(SalesforceError, match="does not match"):
        Salesforce(["sf"], ["worker-sf"]).identify(JOB, HUB)


def test_handoff_checks_identity_and_verifies_after_transfer(monkeypatch):
    sf = Salesforce(["host-sf"], ["worker-sf"])
    ids = {("worker-sf", "RLM__trial"): ORG, ("host-sf", "hub-a"): HUB}
    monkeypatch.setattr(live_auth, "_one_org", lambda prefix, alias, **kw: ids[(prefix[0], alias)])
    monkeypatch.setattr(sf, "ensure_free", lambda alias: None)
    seen = []

    def pipe(source, destination, source_alias, destination_alias, *, timeout):
        seen.append((source, destination, source_alias, destination_alias, timeout))
        ids[("host-sf", destination_alias)] = ORG

    monkeypatch.setattr(live_auth, "transfer", pipe)
    monkeypatch.setattr(live_auth, "_display", lambda prefix, alias: {"id": ORG, "username": IDENTITY["username"], "expirationDate": EXPIRATION})
    job = {**JOB, "worker_sf_alias": JOB["sf_alias"], "sf_alias": "host-trial"}
    sf.handoff(job, IDENTITY, job["sf_alias"])
    assert seen == [(["worker-sf"], ["host-sf"], "RLM__trial", "host-trial", 120)]


def test_recover_accepts_only_exact_existing_identity(monkeypatch):
    sf = Salesforce(["host-sf"], ["worker-sf"])
    ids = {("worker-sf", "RLM__trial"): ORG, ("host-sf", "host-trial"): ORG,
           ("host-sf", "hub-a"): HUB}
    monkeypatch.setattr(live_auth, "_one_org", lambda prefix, alias, **kw: ids[(prefix[0], alias)])
    monkeypatch.setattr(live_auth, "_display", lambda prefix, alias: {"id": ORG, "username": IDENTITY["username"], "expirationDate": EXPIRATION})
    monkeypatch.setattr(live_auth, "transfer", lambda *args, **kwargs: pytest.fail("must not import again"))
    monkeypatch.setattr(sf, "ensure_free", lambda alias: pytest.fail("existing alias is recoverable"))
    assert sf.handoff(JOB, IDENTITY, "host-trial", recover=True) is None


def test_cli_error_does_not_expose_urls_tokens_or_stderr(monkeypatch):
    def failed(command, **kwargs):
        return subprocess.CompletedProcess(command, 1, stdout="force://secret", stderr="token=private")

    monkeypatch.setattr(subprocess, "run", failed)
    with pytest.raises(SalesforceError, match="failed") as error:
        live_auth._run(["sf"], ["org", "display"], label="Org display")
    assert "secret" not in str(error.value) and "private" not in str(error.value)
