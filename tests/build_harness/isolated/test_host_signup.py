from __future__ import annotations

from datetime import datetime, timezone

import pytest

from scripts.build_harness.isolated import host_signup, live_auth


ORG = "00D123456789012AAA"
HUB = "00D987654321098AAA"
USERNAME = "fresh@example.invalid"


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


def _patch_live(monkeypatch, *, record=None):
    monkeypatch.setattr(live_auth, "_one_org", lambda prefix, alias, **kw: HUB if alias == "hub" else ORG)
    monkeypatch.setattr(live_auth, "_display", lambda *a: {
        "id": ORG, "username": USERNAME, "expirationDate": "2027-01-04",
    })
    monkeypatch.setattr(live_auth.Salesforce, "ensure_free", lambda self, alias: None)
    monkeypatch.setattr(live_auth, "_query", lambda *a, **kw: [record or _record()])


@pytest.mark.parametrize("template, wait", [(False, 10), (True, 60)])
def test_create_uses_explicit_job_inputs_and_checks_host_and_hub(tmp_path, monkeypatch, template, wait):
    directory = _job_dir(tmp_path)
    if template:
        (directory / "source/definitions/ent.json").write_text('{"template":"0TTexample"}')
    _patch_live(monkeypatch)
    calls = []

    def run(host, args, *, label, timeout=None):
        calls.append((host, args, label))
        if args[:2] == ["alias", "list"]:
            return {"result": []}
        if args[:3] == ["org", "list", "auth"]:
            return {"result": {"scratchOrgs": [{"alias": "host-trial", "username": USERNAME}]}}
        assert args[:3] == ["org", "create", "scratch"]
        assert timeout == (wait + 1) * 60
        return {"result": {"username": USERNAME}}

    monkeypatch.setattr(live_auth, "_run", run)
    job = {"dev_hub": "hub", "org_shape": "ent", "days": 7, "sf_alias": "host-trial"}
    identity = host_signup.create_scratch(["host-sf"], directory, job, HUB)
    assert identity == {"org_id": ORG, "username": USERNAME,
                        "expiration": "2027-01-04", "edition": "Enterprise"}
    create = next(args for _, args, _ in calls if args[:3] == ["org", "create", "scratch"])
    assert create[create.index("--target-dev-hub") + 1] == "hub"
    assert create[create.index("--duration-days") + 1] == "7"
    assert create[create.index("--alias") + 1] == "host-trial"
    assert create[create.index("--definition-file") + 1].endswith("definitions/ent.json")
    assert "--no-namespace" in create and "--json" in create
    assert create[create.index("--wait") + 1] == str(wait)


def test_create_rejects_alias_that_is_an_existing_username_before_dispatch(tmp_path, monkeypatch):
    directory = _job_dir(tmp_path)
    _patch_live(monkeypatch)
    created = []

    def run(host, args, *, label, timeout=None):
        if args[:2] == ["alias", "list"]:
            return {"result": []}
        if args[:3] == ["org", "list", "auth"]:
            return {"result": {"nonScratchOrgs": [{"alias": "old-login", "username": "host-trial"}]}}
        if args[:3] == ["org", "create", "scratch"]:
            created.append(True)
        return {"result": {}}

    monkeypatch.setattr(live_auth, "_run", run)
    with pytest.raises(live_auth.SalesforceError, match="collides"):
        host_signup.create_scratch(["sf"], directory,
                                   {"dev_hub": "hub", "org_shape": "ent", "days": 7, "sf_alias": "host-trial"}, HUB)
    assert created == []


def test_create_never_retries_and_rejects_mismatched_duration(tmp_path, monkeypatch):
    directory = _job_dir(tmp_path)
    _patch_live(monkeypatch, record=_record(DurationDays=30))
    creates = []

    def run(host, args, *, label, timeout=None):
        if args[:2] == ["alias", "list"]:
            return {"result": []}
        if args[:3] == ["org", "list", "auth"]:
            return {"result": {}}
        if args[:3] == ["org", "create", "scratch"]:
            creates.append(args)
        return {"result": {}}

    monkeypatch.setattr(live_auth, "_run", run)
    with pytest.raises(live_auth.SalesforceError, match="does not match"):
        host_signup.create_scratch(["sf"], directory,
                                   {"dev_hub": "hub", "org_shape": "ent", "days": 7, "sf_alias": "host-trial"}, HUB)
    assert len(creates) == 1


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
