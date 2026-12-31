import pytest

from scripts.build_harness.isolated import portal_checks
from scripts.build_harness.isolated.check import Context
from scripts.build_harness.isolated.live_auth import SalesforceError


def _verify(monkeypatch, key, flags, *, networks=None, permissions=None):
    def query(host, alias, soql, *, label):
        assert host == ["sf"] and alias == "test"
        if "FROM Network" in soql:
            assert networks is not None
            assert ("'Billing Portal'" if key == "billing_portal" else "'rlm'") in soql
            return networks
        assert permissions is not None and "FROM PermissionSet" in soql
        assert ("'RLM_BillingUI'" if key == "billing_ui" else "'RLM_Partner_Community_User_Perm_Set'") in soql
        return permissions

    monkeypatch.setattr(portal_checks, "_query", query)
    check = portal_checks.CHECKS[key]
    context = Context(host=["sf"], alias="test", identity={}, schema=set())
    return check.verify(context, check.expect(flags))


def test_each_check_declares_its_own_flags():
    assert {key: check.flags for key, check in portal_checks.CHECKS.items()} == {
        "billing_ui": ("billing_ui",),
        "billing_portal": ("billing", "billing_portal", "billing_portal_deploy"),
        "prm_portal": ("prm", "prm_exp_bundle", "tso"),
    }


@pytest.mark.parametrize("deployed,status", [(True, "Live"), (False, "UnderConstruction")])
def test_billing_template_and_bundle_have_distinct_states(monkeypatch, deployed, status):
    flags = dict(billing=True, billing_portal=True, billing_portal_deploy=deployed)
    row = dict(Name="Billing Portal", UrlPathPrefix="billing", Status=status, Id="private")
    assert _verify(monkeypatch, "billing_portal", flags, networks=[row]) == {
        "enabled": True, "network_status": status,
    }
    flags["billing_portal_deploy"] = not deployed
    with pytest.raises(SalesforceError, match="status mismatch"):
        _verify(monkeypatch, "billing_portal", flags, networks=[row])


@pytest.mark.parametrize("missing", ["billing", "billing_portal"])
def test_billing_requires_both_creation_flags(monkeypatch, missing):
    flags = dict(billing=True, billing_portal=True, billing_portal_deploy=True)
    flags[missing] = False
    assert _verify(monkeypatch, "billing_portal", flags, networks=[]) == {
        "enabled": False, "network_status": None,
    }
    with pytest.raises(SalesforceError, match="count mismatch"):
        _verify(monkeypatch, "billing_portal", flags, networks=[{}])


@pytest.mark.parametrize("prm,bundle,tso", [
    (True, True, True), (True, True, False), (True, False, True), (False, True, True),
])
def test_prm_bundle_is_independent_of_publication(monkeypatch, prm, bundle, tso):
    flags = dict(prm=prm, prm_exp_bundle=bundle, tso=tso)
    deployed = prm and bundle and tso
    networks = [dict(Name="rlm", UrlPathPrefix="partners", Status="UnderConstruction")] if prm else []
    marker = [dict(Name="RLM_Partner_Community_User_Perm_Set", IsOwnedByProfile=False)]
    result = _verify(monkeypatch, "prm_portal", flags, networks=networks, permissions=marker if deployed else [])
    assert result == {
        "enabled": prm, "network_status": "UnderConstruction" if prm else None,
        "partner_permission_set": deployed,
    }
    with pytest.raises(SalesforceError, match="permission set mismatch"):
        _verify(monkeypatch, "prm_portal", flags, networks=networks, permissions=[] if deployed else marker)


@pytest.mark.parametrize("rows", [
    [], [{}, {}], {},  # missing, ambiguous or incomplete
    {"Name": "rlm", "UrlPathPrefix": "wrong", "Status": "Live"},
    {"Name": "unexpected", "UrlPathPrefix": "partners", "Status": "Live"},
    {"Name": "rlm", "UrlPathPrefix": "partners", "Status": "private"},
])
def test_invalid_network_fails_without_echoing_data(monkeypatch, rows):
    with pytest.raises(SalesforceError, match="network .* mismatch") as exc:
        _verify(monkeypatch, "prm_portal", {"prm": True}, networks=rows if isinstance(rows, list) else [rows])
    assert "private" not in str(exc.value)


def test_billing_ui_independent_guard_and_permission_set_validation(monkeypatch):
    enabled = dict(billing_ui=True, billing=False)
    marker = dict(Name="RLM_BillingUI", IsOwnedByProfile=False, Id="private")
    assert _verify(monkeypatch, "billing_ui", enabled, permissions=[marker]) == {"enabled": True}
    assert _verify(monkeypatch, "billing_ui", {"billing": True}, permissions=[]) == {"enabled": False}
    for rows in ([], [{}], [dict(marker, IsOwnedByProfile=True)], [dict(marker, Name="other")], [marker, marker]):
        with pytest.raises(SalesforceError, match="permission set mismatch"):
            _verify(monkeypatch, "billing_ui", enabled, permissions=rows)
    with pytest.raises(SalesforceError, match="permission set mismatch"):
        _verify(monkeypatch, "billing_ui", {}, permissions=[marker])
