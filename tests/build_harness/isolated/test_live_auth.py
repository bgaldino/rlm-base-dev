from __future__ import annotations

import subprocess

import pytest

from scripts.build_harness.isolated import live_auth
from scripts.build_harness.isolated.live_auth import Salesforce, SalesforceError


ORG = "00D123456789012AAA"
HUB = "00D987654321098AAA"
EXPIRATION = "2027-01-04"
JOB = {"sf_alias": "RLM__trial", "dev_hub": "hub-a", "days": 7}
IDENTITY = {"org_id": ORG, "username": "trial@example.invalid", "expiration": EXPIRATION, "edition": "Developer"}


def test_worker_receives_only_verified_scratch_login(monkeypatch):
    sf = Salesforce(["host"], ["worker"])
    monkeypatch.setattr(live_auth, "_one_org", lambda *a, **kw: ORG)
    monkeypatch.setattr(live_auth, "_display", lambda *a: {
        "id": ORG, "username": IDENTITY["username"], "expirationDate": EXPIRATION})
    transferred = []
    monkeypatch.setattr(live_auth, "transfer", lambda *a, **kw: transferred.append(a))
    accounts = [{"username": IDENTITY["username"], "orgId": ORG}]
    monkeypatch.setattr(live_auth, "_run", lambda *a, **kw: {"result": accounts})
    job = dict(JOB, worker_sf_alias="private-worker")
    sf.provision_worker(job, IDENTITY, HUB)
    assert transferred == [(["host"], ["worker"], IDENTITY["username"], "private-worker")]
    with pytest.raises(SalesforceError, match="Unsafe"):
        sf.provision_worker(job, IDENTITY, ORG)
    assert len(transferred) == 1
    accounts.append({"orgId": HUB})
    with pytest.raises(SalesforceError, match="only"):
        sf.verify_worker_login(job, IDENTITY)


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


def test_cli_error_does_not_expose_urls_tokens_or_stderr(monkeypatch):
    def failed(command, **kwargs):
        return subprocess.CompletedProcess(command, 1, stdout="force://secret", stderr="token=private")

    monkeypatch.setattr(subprocess, "run", failed)
    with pytest.raises(SalesforceError, match="failed") as error:
        live_auth._run(["sf"], ["org", "display"], label="Org display")
    assert "secret" not in str(error.value) and "private" not in str(error.value)


def test_persona_login_allowed_only_after_adoption_and_only_for_same_org(monkeypatch):
    from scripts.build_harness.isolated import live_auth
    worker = live_auth.Salesforce(["host"], ["worker"])
    rows = [dict(orgId=IDENTITY["org_id"], username=IDENTITY["username"]),
            dict(orgId=IDENTITY["org_id"], username="rep@example.invalid")]
    monkeypatch.setattr(live_auth, "_run", lambda *a, **kw: {"result": rows})
    monkeypatch.setattr(live_auth, "_one_org", lambda *a, **kw: IDENTITY["org_id"])
    job = {"sf_alias": "scratch"}
    with pytest.raises(live_auth.SalesforceError):
        worker.verify_worker_login(job, IDENTITY)
    worker.verify_worker_login(job, IDENTITY, allow_personas=True)
    rows[-1]["orgId"] = "00D999999999999AAA"
    with pytest.raises(live_auth.SalesforceError):
        worker.verify_worker_login(job, IDENTITY, allow_personas=True)


@pytest.mark.parametrize("message, expected", [
    ("Resume with --job-id 2SR123456789012AAA", "2SR123456789012AAA"),
    ("2SR123456789012AAA 2SR000000000000AAA", None),
    ("2SR123456789012AAAA", None),
])
def test_timeout_preserves_only_unambiguous_signup_id(monkeypatch, message, expected):
    import json

    def timed_out(command, **kwargs):
        payload = dict(status=69, message=message + " secret")
        return subprocess.CompletedProcess(command, 69, stdout=json.dumps(payload), stderr="secret")

    monkeypatch.setattr(subprocess, "run", timed_out)
    with pytest.raises(SalesforceError) as error:
        live_auth._run(["sf"], ["org", "create", "scratch"], label="Create")
    assert error.value.signup_id == expected
    assert "secret" not in str(error.value)
