from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from scripts.build_harness.isolated import host_signup, live_auth


ORG = "00D123456789012AAA"
HUB = "00D987654321098AAA"
USERNAME = "fresh@example.invalid"
REQUEST = "2SR123456789012AAA"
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
        "Id": REQUEST, "ScratchOrg": ORG, "SignupUsername": USERNAME, "Status": "Active",
        "DurationDays": 7, "ExpirationDate": "2027-01-04", "Edition": "Enterprise",
        "CreatedDate": datetime.now(timezone.utc).isoformat(), **overrides,
    }


def _created(**overrides):
    return {"status": 0, "result": {"orgId": ORG, "username": USERNAME,
                                    "scratchOrgInfo": {"Id": REQUEST}, **overrides}}


def _patch_live(monkeypatch, *, record=None, login=USERNAME, created=None):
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
        return _created() if created is None else created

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


@pytest.mark.parametrize("created", [
    {"status": 0, "result": {}}, {"status": 0},
    _created(orgId=None), _created(username=None), _created(orgId=None, username=None),
])
def test_create_response_without_identity_is_ambiguous_not_verified(tmp_path, monkeypatch, created):
    directory = _job_dir(tmp_path)
    creates = _patch_live(monkeypatch, created=created)
    with pytest.raises(live_auth.SalesforceError, match="no scratch identity") as error:
        host_signup.create_scratch(["sf"], directory, JOB, HUB)
    assert len(creates) == 1
    info = created.get("result", {}).get("scratchOrgInfo")
    assert error.value.signup_id == (REQUEST if info else None)


@pytest.mark.parametrize("override", [
    {"orgId": HUB}, {"username": "other@example.invalid"},
])
def test_create_response_for_another_org_is_rejected(tmp_path, monkeypatch, override):
    directory = _job_dir(tmp_path)
    _patch_live(monkeypatch, created=_created(**override))
    with pytest.raises(live_auth.SalesforceError, match="Create response does not match"):
        host_signup.create_scratch(["sf"], directory, JOB, HUB)


def test_signup_request_id_must_match_hub_row(tmp_path, monkeypatch):
    directory = _job_dir(tmp_path)
    other = "2SR999999999999AAA"
    _patch_live(monkeypatch, created=_created(scratchOrgInfo={"Id": other}))
    with pytest.raises(live_auth.SalesforceError, match="signup request"):
        host_signup.create_scratch(["sf"], directory, JOB, HUB)
    started = datetime.now(timezone.utc)
    assert host_signup.confirm_signup(["sf"], JOB, HUB, started, None, REQUEST)["org_id"] == ORG
    assert host_signup.confirm_signup(["sf"], JOB, HUB, started, None, REQUEST[:15])["org_id"] == ORG
    for saved in (other, "not-an-id"):
        with pytest.raises(live_auth.SalesforceError, match="signup request"):
            host_signup.confirm_signup(["sf"], JOB, HUB, started, None, saved)


@pytest.mark.parametrize("created, record", [
    (_created(orgId=HUB), None),  # The reply names another org.
    (_created(scratchOrgInfo={"Id": "2SR999999999999AAA"}), None),  # The Hub row does not match.
    ({"status": 0, "result": {"scratchOrgInfo": {"Id": REQUEST}}}, None),  # No identity.
    (_created(), _record(DurationDays=30)),  # The registration does not match.
])
def test_request_id_is_saved_before_the_reply_is_judged(tmp_path, monkeypatch, created, record):
    saved, at_judgement = [], []

    class Reply(dict):
        """Notes what was saved when the reply's identity is first read, which starts the judging."""

        def _judged(self, key):
            if key in {"orgId", "username"} and not at_judgement:
                at_judgement.append(list(saved))

        def get(self, key, default=None):
            self._judged(key)
            return super().get(key, default)

        def __getitem__(self, key):
            self._judged(key)
            return super().__getitem__(key)

    created = dict(created, result=Reply(created["result"]))
    directory = _job_dir(tmp_path)
    _patch_live(monkeypatch, created=created, record=record)
    with pytest.raises(live_auth.SalesforceError) as error:
        host_signup.create_scratch(["sf"], directory, JOB, HUB, on_request_id=saved.append)
    expected = created["result"]["scratchOrgInfo"]["Id"]
    assert at_judgement == [[expected]], "the request id must be saved before the reply is judged"
    assert saved == [expected] and error.value.signup_id == expected


def test_timed_out_request_id_is_saved(tmp_path, monkeypatch):
    directory = _job_dir(tmp_path)
    _patch_live(monkeypatch)

    def timed_out(host, args, *, label, timeout=None):
        if args[:3] == ["org", "list", "auth"]:
            return {"result": []}
        error = live_auth.SalesforceError("timed out")
        error.signup_id = REQUEST
        raise error

    monkeypatch.setattr(live_auth, "_run", timed_out)
    saved = []
    with pytest.raises(live_auth.SalesforceError):
        host_signup.create_scratch(["sf"], directory, JOB, HUB, on_request_id=saved.append)
    assert saved == [REQUEST]
