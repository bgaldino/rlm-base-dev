from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from scripts.build_harness.isolated import host_signup, live_auth


ORG = "00D123456789012AAA"
HUB = "00D987654321098AAA"
USERNAME = "fresh@example.invalid"
JOB = {"dev_hub": "hub", "org_shape": "ent", "days": 7, "sf_alias": "host-trial"}


def _job_dir(tmp_path):
    source = tmp_path / "source"
    (source / "definitions").mkdir(parents=True)
    (source / "cumulusci.yml").write_text(
        "orgs:\n  scratch:\n    ent:\n      config_file: definitions/ent.json\n"
    )
    (source / "definitions" / "ent.json").write_text('{"edition":"Enterprise"}\n')
    return tmp_path


def _record(**overrides):
    return {
        "ScratchOrg": ORG, "SignupUsername": USERNAME, "Status": "Active",
        "DurationDays": 7, "ExpirationDate": "2027-01-04", "Edition": "Enterprise",
        "CreatedDate": datetime.now(timezone.utc).isoformat(), **overrides,
    }


def _patch_live(monkeypatch, *, record=None, login=USERNAME):
    monkeypatch.setattr(live_auth, "_one_org", lambda prefix, alias, **kw: HUB if alias == "hub" else ORG)
    monkeypatch.setattr(live_auth, "_display", lambda *a: {
        "id": ORG, "username": USERNAME, "expirationDate": "2027-01-04",
    })
    monkeypatch.setattr(live_auth.Salesforce, "ensure_free", lambda self, alias: None)
    monkeypatch.setattr(live_auth, "_query", lambda *a, **kw: [record or _record()])

    creates = []

    def run(host, args, *, label, timeout=None):
        if args[:3] == ["org", "list", "auth"]:
            return {"result": {"scratchOrgs": [{"username": login}]}}
        assert args[:3] == ["org", "create", "scratch"]
        creates.append((args, timeout))
        return {"result": {"username": USERNAME}}

    monkeypatch.setattr(live_auth, "_run", run)
    return creates


@pytest.mark.parametrize("template, wait", [(False, 10), (True, 60)])
def test_create_uses_explicit_job_inputs_and_checks_host_and_hub(tmp_path, monkeypatch, template, wait):
    directory = _job_dir(tmp_path)
    if template:
        (directory / "source/definitions/ent.json").write_text('{"template":"0TTexample"}')
    creates = _patch_live(monkeypatch)
    identity = host_signup.create_scratch(["host-sf"], directory, JOB, HUB)
    assert identity == {"org_id": ORG, "username": USERNAME,
                        "expiration": "2027-01-04", "edition": "Enterprise"}
    (create, timeout), = creates
    assert timeout == (wait + 1) * 60
    assert create[create.index("--target-dev-hub") + 1] == "hub"
    assert create[create.index("--duration-days") + 1] == "7"
    assert create[create.index("--alias") + 1] == "host-trial"
    assert create[create.index("--definition-file") + 1].endswith("definitions/ent.json")
    assert "--no-namespace" in create and "--json" in create
    assert create[create.index("--wait") + 1] == str(wait)


def test_create_rejects_alias_that_is_an_existing_username_before_dispatch(tmp_path, monkeypatch):
    directory = _job_dir(tmp_path)
    creates = _patch_live(monkeypatch, login=JOB["sf_alias"])
    with pytest.raises(live_auth.SalesforceError, match="collides"):
        host_signup.create_scratch(["sf"], directory, JOB, HUB)
    assert not creates


def test_symlinked_job_directory_rejected_before_signup(tmp_path, monkeypatch):
    job = _job_dir(tmp_path / "actual")
    link = tmp_path / "link"
    link.symlink_to(job, target_is_directory=True)
    creates = _patch_live(monkeypatch)
    with pytest.raises(live_auth.SalesforceError, match="Job directory"):
        host_signup.create_scratch(["sf"], link, JOB, HUB)
    assert not creates


@pytest.mark.parametrize("mismatch", [
    {"DurationDays": 30}, {"ScratchOrg": HUB}, {"ExpirationDate": "2027-01-10"},
    {"CreatedDate": None}, {"Status": "Deleted"},
])
def test_create_never_retries_mismatched_registration(tmp_path, monkeypatch, mismatch):
    directory = _job_dir(tmp_path)
    creates = _patch_live(monkeypatch, record=_record(**mismatch))
    with pytest.raises(live_auth.SalesforceError, match="does not match"):
        host_signup.create_scratch(["sf"], directory, JOB, HUB)
    assert len(creates) == 1


def test_recovery_checks_registration_window_against_original_request(monkeypatch):
    started = datetime.now(timezone.utc) - timedelta(hours=1)
    record = _record(CreatedDate=(started + timedelta(minutes=1)).isoformat())
    creates = _patch_live(monkeypatch, record=record)
    assert host_signup.confirm_signup(["sf"], JOB, HUB, started)["org_id"] == ORG
    record["CreatedDate"] = (started + timedelta(minutes=20)).isoformat()
    with pytest.raises(live_auth.SalesforceError, match="does not match"):
        host_signup.confirm_signup(["sf"], JOB, HUB, started)
    assert not creates


@pytest.mark.parametrize("returned_id, edition", [
    (ORG, "Developer Edition"), (HUB, "Developer Edition"), (ORG, None),
])
def test_null_template_edition_requires_matching_live_org(monkeypatch, returned_id, edition):
    def query(prefix, alias, soql, **kwargs):
        assert prefix == ["sf"] and alias == "scratch"
        assert "OrganizationType FROM Organization" in soql
        return [{"Id": returned_id, "OrganizationType": edition}]

    monkeypatch.setattr(live_auth, "_query", query)
    if returned_id == ORG and edition:
        assert live_auth.scratch_edition(["sf"], "scratch", ORG, {"Edition": None}) == edition
    else:
        with pytest.raises(live_auth.SalesforceError):
            live_auth.scratch_edition(["sf"], "scratch", ORG, {"Edition": None})
