from __future__ import annotations

import json
import subprocess
from types import SimpleNamespace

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


@pytest.fixture
def quota_api(monkeypatch):
    state = SimpleNamespace(
        date="Tue, 29 Dec 2026 12:00:00 GMT", calls=[], org_reads=[],
        versions=[dict(version="66.0", url="/services/data/v66.0"),
                  dict(version="67.0", url="/services/data/v67.0"),
                  dict(version="67.0", url="/services/data/latest")],
        limits=dict(ActiveScratchOrgs=dict(Max=40, Remaining=18), DailyScratchOrgs=dict(Max=1000, Remaining=900)),
    )

    def one(prefix, alias, *, label):
        assert (prefix, alias) == (["sf"], "hub-a")
        state.org_reads.append(alias)
        return HUB

    def run(prefix, args, *, label):
        assert prefix == ["sf"] and args[:3] == ["api", "request", "rest"]
        assert args[4:] == ["--target-org", "hub-a", "--method", "GET", "--json"]
        path = args[3]
        state.calls.append(path)
        if path == "/services/data/":
            body, date = state.versions, "Mon, 28 Dec 2026 10:00:00 GMT"
        else:
            assert path == "/services/data/v67.0/limits"
            body, date = state.limits, state.date
        return dict(status=0, result=dict(statusCode=200, headers={"date": date, "set-cookie": "secret"}, body=body))

    monkeypatch.setattr(live_auth, "_one_org", one)
    monkeypatch.setattr(live_auth, "_run", run)
    return state


def test_preflight_returns_capacity_with_same_response_server_clock(quota_api):
    result = Salesforce(["sf"]).preflight("hub-a")
    assert result == dict(hub_id=HUB, active=18, daily=900, observed_at="2026-12-29T12:00:00+00:00")
    assert quota_api.calls == ["/services/data/", "/services/data/v67.0/limits"]
    assert quota_api.org_reads == ["hub-a", "hub-a"]
    assert "secret" not in json.dumps(result)


@pytest.mark.parametrize("override", [dict(Remaining=None), dict(Remaining="invalid"), dict(Remaining=-1),
                                      dict(Remaining=0.5), dict(Remaining=True), dict(Remaining=41), dict(Max=None)])
def test_preflight_rejects_invalid_remaining_or_maximum_limits(quota_api, override):
    quota_api.limits["ActiveScratchOrgs"].update(override)
    with pytest.raises(SalesforceError, match="limits are unavailable"):
        Salesforce(["sf"]).preflight("hub-a")


def test_preflight_requires_both_limits_and_accepts_zero(quota_api):
    quota_api.limits = dict(ActiveScratchOrgs=dict(Max=0, Remaining=0), DailyScratchOrgs=dict(Max=0, Remaining=0))
    result = Salesforce(["sf"]).preflight("hub-a")
    assert result["active"] == result["daily"] == 0
    del quota_api.limits["DailyScratchOrgs"]
    with pytest.raises(SalesforceError, match="limits are unavailable"):
        Salesforce(["sf"]).preflight("hub-a")


@pytest.mark.parametrize("header", [None, "invalid", "Tue, 29 Dec 2026 12:00:00"])
def test_preflight_requires_server_clock_instead_of_guessing_locally(quota_api, header):
    quota_api.date = header
    with pytest.raises(SalesforceError, match="server time is unavailable"):
        Salesforce(["sf"]).preflight("hub-a")


def test_preflight_rejects_foreign_advertised_resources(quota_api):
    quota_api.versions[-1]["url"] = "https://foreign.invalid/services/data/v67.0"
    with pytest.raises(SalesforceError, match="REST versions are unavailable"):
        Salesforce(["sf"]).preflight("hub-a")
    assert quota_api.calls == ["/services/data/"]


@pytest.mark.parametrize("result", [None, {}, dict(statusCode=500, body="private"), dict(statusCode="200")])
def test_preflight_checks_http_response_without_exposing_raw_data(quota_api, monkeypatch, result, capsys):
    monkeypatch.setattr(live_auth, "_run", lambda *a, **kw: dict(status=0, result=result))
    with pytest.raises(SalesforceError, match="limits are unavailable") as error:
        Salesforce(["sf"]).preflight("hub-a")
    assert "private" not in str(error.value) + str(capsys.readouterr())


def test_preflight_rechecks_hub_identity_after_reading_capacity(quota_api, monkeypatch):
    identities = iter([HUB, ORG])
    monkeypatch.setattr(live_auth, "_one_org", lambda *a, **kw: next(identities))
    with pytest.raises(SalesforceError, match="Dev Hub identity changed"):
        Salesforce(["sf"]).preflight("hub-a")


def test_preflight_cli_unavailable_is_not_zero_capacity(monkeypatch):
    monkeypatch.setattr(live_auth, "_one_org", lambda *a, **kw: HUB)
    monkeypatch.setattr(subprocess, "run", lambda *a, **kw: subprocess.CompletedProcess(a, 1, "private"))
    with pytest.raises(SalesforceError, match="Dev Hub limits check failed"):
        Salesforce(["sf"]).preflight("hub-a")


def test_worker_import_failure_does_not_log_private_cli_output(monkeypatch, capsys):
    secret = "canary-private-scratch-token"
    url = f"force://simulator::{secret}@offline.invalid"
    calls = []

    def run(command, **kwargs):
        assert kwargs["cwd"] == "/" and kwargs["env"] == {} and secret not in str(command)
        calls.append(command)
        if command[0] == "worker":
            assert kwargs["input"] == url + "\n"
            return subprocess.CompletedProcess(command, 1, url, secret)
        assert kwargs["stdin"] == subprocess.DEVNULL
        if command[1:3] == ["org", "display"]:
            result = dict(id=ORG, username=IDENTITY["username"], expirationDate=EXPIRATION, accessToken=secret)
        elif command[1:3] == ["data", "query"]:
            result = {"records": [{"Id": ORG}]}
        else:
            assert command[1:4] == ["org", "auth", "show-sfdx-auth-url"]
            assert command[command.index("--target-org") + 1] == IDENTITY["username"]
            result = {"sfdxAuthUrl": url}
        return subprocess.CompletedProcess(command, 0, json.dumps({"status": 0, "result": result}), secret)

    monkeypatch.setattr(subprocess, "run", run)
    with pytest.raises(SalesforceError, match="authorization transfer failed") as error:
        Salesforce(["host"], ["worker"]).provision_worker(JOB, IDENTITY, HUB)
    assert calls[-1][0] == "worker"
    assert secret not in str(error.value) + str(capsys.readouterr())


def test_identify_requires_matching_active_hub_record(monkeypatch):
    monkeypatch.setattr(live_auth, "_one_org", lambda prefix, alias, **kw: HUB if alias == "hub-a" else ORG)
    monkeypatch.setattr(live_auth, "_display", lambda prefix, alias: {"id": ORG, "username": IDENTITY["username"]})
    monkeypatch.setattr(live_auth, "_scratch_record", lambda prefix, hub, username: {
        "ScratchOrg": ORG, "SignupUsername": username, "Status": "Active", "DurationDays": 7,
        "ExpirationDate": EXPIRATION, "Edition": "Developer",
    })
    sf = Salesforce(["sf"], ["worker-sf"])
    assert sf.identify({**JOB, "days": 7}, HUB) == IDENTITY


@pytest.mark.parametrize("override", [
    {"Status": "Deleted"}, {"ScratchOrg": HUB}, {"SignupUsername": "other"},
    {"DurationDays": 30}, {"ExpirationDate": None},
])
def test_identify_rejects_inactive_or_different_scratch_record(monkeypatch, override):
    monkeypatch.setattr(live_auth, "_one_org", lambda prefix, alias, **kw: HUB if alias == "hub-a" else ORG)
    monkeypatch.setattr(live_auth, "_display", lambda prefix, alias: {"id": ORG, "username": IDENTITY["username"]})
    monkeypatch.setattr(live_auth, "_scratch_record", lambda *args: {
        "ScratchOrg": ORG, "SignupUsername": IDENTITY["username"], "Status": "Active",
        "DurationDays": 7, "ExpirationDate": EXPIRATION, "Edition": "Developer", **override,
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
    def timed_out(command, **kwargs):
        payload = dict(status=69, message=message + " secret")
        return subprocess.CompletedProcess(command, 69, stdout=json.dumps(payload), stderr="secret")

    monkeypatch.setattr(subprocess, "run", timed_out)
    with pytest.raises(SalesforceError) as error:
        live_auth._run(["sf"], ["org", "create", "scratch"], label="Create")
    assert error.value.signup_id == expected
    assert "secret" not in str(error.value)


@pytest.mark.parametrize("name, expected", [
    ("orgSnapshot", "local"),
    ("InvalidAncestorId", "local"),
    ("DurationDaysValidationMinError", "local"),
    ("RemoteOrgSignupFailed", "remote"),
    ("signupFailedUnknown", "remote"),
    ("InvalidParameter", None),
    ("TransportError", None),
])
def test_only_verified_signup_rejections_are_classified(monkeypatch, name, expected):
    def failed(command, **kwargs):
        payload = {"status": 1, "name": name, "message": "private details"}
        return subprocess.CompletedProcess(command, 1, stdout=json.dumps(payload), stderr="private")

    monkeypatch.setattr(subprocess, "run", failed)
    with pytest.raises(SalesforceError) as error:
        live_auth._run(["sf"], ["org", "create", "scratch"], label="Create")
    assert getattr(error.value, "signup_rejection", None) == expected
    assert "private" not in str(error.value)
