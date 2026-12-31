from __future__ import annotations

import json

import pytest

from scripts.build_harness.isolated import hub_compat, live_auth


def _job_dir(tmp_path, *, shape="pinned", instance="USA1234"):
    source = tmp_path / "source"
    (source / "definitions").mkdir(parents=True)
    (source / "cumulusci.yml").write_text(
        "orgs:\n  scratch:\n    pinned:\n      config_file: definitions/custom.json\n"
    )
    (source / "definitions" / "custom.json").write_text(json.dumps({"instance": instance}))
    return tmp_path


def _describe(monkeypatch, fields):
    monkeypatch.setattr(live_auth, "_run", lambda *args, **kwargs: {"result": {"fields": fields}})


def test_unpinned_shape_skips_cli_check(tmp_path, monkeypatch):
    source = tmp_path / "source"
    source.mkdir()
    (source / "cumulusci.yml").write_text("orgs:\n  scratch:\n    open:\n      config_file: unpinned.json\n")
    (source / "unpinned.json").write_text("{}")
    monkeypatch.setattr(live_auth, "_run", lambda *a, **k: pytest.fail("must not call CLI"))
    assert hub_compat.check_hub_compatibility(["sf"], tmp_path, {"org_shape": "open"}) == {
        "compatible": True, "verified": True, "reason": "unpinned", "shape": "open", "instance": None,
    }


def test_missing_createable_instance_field_rejects_even_with_override(tmp_path, monkeypatch):
    _job_dir(tmp_path)
    _describe(monkeypatch, [{"name": "Id", "createable": False}])
    with pytest.raises(ValueError, match="cannot set ScratchOrgInfo.Instance"):
        hub_compat.check_hub_compatibility(["sf"], tmp_path,
                                           {"org_shape": "pinned", "dev_hub": "hub"},
                                           allow_unverified=True)


def test_positive_signup_instance_history_verifies_support(tmp_path, monkeypatch):
    _job_dir(tmp_path)
    _describe(monkeypatch, [{"name": "Instance", "createable": True}])
    seen = []

    def query(prefix, hub, soql, *, label):
        seen.append((prefix, hub, soql))
        return [{"Id": "0WO000000000001"}]

    monkeypatch.setattr(live_auth, "_query", query)
    report = hub_compat.check_hub_compatibility(["sf"], tmp_path, {"org_shape": "pinned", "dev_hub": "hub"})
    assert report == {"compatible": True, "verified": True,
                      "reason": "active-signup-history; new signup support is not guaranteed",
                      "shape": "pinned", "instance": "USA1234"}
    assert "SignupInstance = 'USA1234'" in seen[0][2]
    assert "Status = 'Active' AND ScratchOrg != null" in seen[0][2]


def test_unknown_history_requires_explicit_override(tmp_path, monkeypatch):
    _job_dir(tmp_path)
    _describe(monkeypatch, [{"name": "Instance", "createable": True}])
    monkeypatch.setattr(live_auth, "_query", lambda *a, **k: [])
    job = {"org_shape": "pinned", "dev_hub": "hub"}
    with pytest.raises(ValueError, match="no-positive-instance-history"):
        hub_compat.check_hub_compatibility(["sf"], tmp_path, job)
    report = hub_compat.check_hub_compatibility(["sf"], tmp_path, job, allow_unverified=True)
    assert report["compatible"] is True and report["verified"] is False
    assert report["reason"] == "no-positive-instance-history; explicit override"


def test_cli_failure_is_sanitized_and_can_be_overridden(tmp_path, monkeypatch):
    _job_dir(tmp_path)

    def fail(*args, **kwargs):
        raise live_auth.SalesforceError("private token details")

    monkeypatch.setattr(live_auth, "_run", fail)
    job = {"org_shape": "pinned", "dev_hub": "hub"}
    with pytest.raises(ValueError, match="field check failed") as error:
        hub_compat.check_hub_compatibility(["sf"], tmp_path, job)
    assert "private" not in str(error.value)
    with pytest.raises(ValueError, match="field check failed"):
        hub_compat.check_hub_compatibility(["sf"], tmp_path, job, allow_unverified=True)


def test_definition_path_cannot_escape_job_source(tmp_path):
    source = tmp_path / "source"
    source.mkdir()
    (source / "cumulusci.yml").write_text("orgs:\n  scratch:\n    pinned:\n      config_file: ../outside.json\n")
    with pytest.raises(ValueError, match="escapes"):
        hub_compat.check_hub_compatibility(["sf"], tmp_path, {"org_shape": "pinned", "dev_hub": "hub"})
