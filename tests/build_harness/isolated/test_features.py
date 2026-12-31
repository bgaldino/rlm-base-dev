import json

import pytest

from scripts.build_harness.isolated import core_checks, features


@pytest.fixture
def job():
    return {"run_id": "run-" + "a" * 32, "sf_alias": "harness-test",
            "effective_flags": {"quote_est_tax": False, "tax": True,
                "large_stx": False, "personas": True, "quantumbit": True,
                "asset_lifecycle_actions": False, "prm": True,
                "prm_exp_bundle": True, "tso": False,
                "qb": True, "mfg": False, "refresh": False}}


def test_stage_expectations_use_full_guards(tmp_path, job):
    expected = features.stage_features(tmp_path, job)
    flags = expected["features"]
    assert flags["estimated_tax"]["enabled"] is False
    assert flags["large_stx"]["persona_assignment"] is False
    assert flags["asset_lifecycle_actions"]["enabled"] is False
    assert flags["prm_partner_grants"]["enabled"] is False
    assert json.loads((tmp_path / ".readback/features-expected.json").read_text()) == expected


def test_verify_checks_flags_before_live_queries(tmp_path, job):
    features.stage_features(tmp_path, job)
    job["effective_flags"]["prm"] = False
    with pytest.raises(ValueError, match="Staged feature expectations differ"):
        features.verify_features(tmp_path, job, ["sf"], {"org_id": "00D000000000001"})


def test_verify_rejects_missing_staged_expectation(tmp_path, job):
    with pytest.raises(ValueError, match="not staged"):
        features.verify_features(tmp_path, job, ["sf"], {"org_id": "00D000000000001"})


def test_verify_records_compact_receipt(tmp_path, job, monkeypatch):
    features.stage_features(tmp_path, job)
    def query(host, alias, query, *, label):
        if query == "SELECT Id FROM Organization":
            return [{"Id": "00D000000000001AAA"}]
        if query.startswith("SELECT DeveloperName"):
            return []
        if query.startswith("SELECT Id FROM PermissionSet"):
            return []
        return []
    def run(host, args, *, label):
        if args[0] == "sobject":
            return {"result": {"fields": [{"name":"Id"}]}}
        return {"result": {"records": []}}
    monkeypatch.setattr(features, "_one_org", lambda *a: "00D000000000001AAA")
    monkeypatch.setattr(core_checks, "_query", query)
    monkeypatch.setattr(features, "_run", run)
    monkeypatch.setattr(core_checks, "_run", run)
    result = features.verify_features(tmp_path, job, ["sf"], {"org_id": "00D000000000001AAA"})
    assert set(result["features"]) == {"estimated_tax", "large_stx", "asset_lifecycle_actions", "prm_partner_grants"}
    assert json.loads((tmp_path / ".readback/features.json").read_text()) == result


def test_schema_cached_once_per_object_and_rejects_partial_disabled_leakage(tmp_path, job, monkeypatch):
    job["effective_flags"].update(quote_est_tax=False, tax=True, large_stx=False,
                                   asset_lifecycle_actions=False, quantumbit=True)
    features.stage_features(tmp_path, job)
    calls = []
    monkeypatch.setattr(features, "_one_org", lambda *a: "00D000000000001AAA")
    monkeypatch.setattr(core_checks, "_query", lambda *a, **k: [])
    monkeypatch.setattr(core_checks, "_active_actions", lambda *a: set())
    def run(host, args, *, label):
        if args[0] == "sobject":
            calls.append(args[args.index("--sobject") + 1])
            names = {"Id"}
            if args[args.index("--sobject") + 1] == "Quote":
                names.add("TotalPriceWithTax")
            return {"result": {"fields": [{"name": n} for n in names]}}
        return {"result": {"records": []}}
    monkeypatch.setattr(features, "_run", run)
    monkeypatch.setattr(core_checks, "_run", run)
    with pytest.raises(features.SalesforceError, match="Feature schema mismatch"):
        features.verify_features(tmp_path, job, ["sf"], {"org_id": "00D000000000001AAA", "username": "builder"})
    assert calls.count("Quote") == 1
    assert calls.count("QuoteLineItem") == 1


def test_enabled_feature_schema_and_guarded_grants(tmp_path, job, monkeypatch):
    job["effective_flags"].update(quote_est_tax=True, tax=True, prm=True,
                                   prm_exp_bundle=True, tso=True, large_stx=True, personas=True)
    plan = features.stage_features(tmp_path, job)
    assert plan["features"]["prm_partner_grants"]["enabled"] is True
    assert len(plan["records"]["checks"]) == 6
    calls = []
    monkeypatch.setattr(features, "_one_org", lambda *a: "00D000000000001AAA")
    monkeypatch.setattr(core_checks, "_active_actions", lambda *a: set())
    def query(host, alias, query, *, label):
        calls.append(query)
        if "PermissionSetAssignment" in query:
            return [{"Assignee": {"Username": "builder", "Alias": "build"}},
                    {"Assignee": {"Username": "rep", "Alias": "salesrep"}}]
        return []
    monkeypatch.setattr(core_checks, "_query", query)
    monkeypatch.setattr(features, "_schema", lambda *a: set().union(*[
        {"Quote.TotalPriceWithTax", "Quote.TotalTaxAmount", "QuoteLineItem.TotalPriceWithTax",
         "QuoteLineItem.TotalTaxAmount", "QuoteLineItem.TaxTreatmentId"},
        {"Order.PreprocessingStatus", "Order.RLM_Preprocessing_Complete__c"}]))
    monkeypatch.setattr(features, "_verify_records", lambda *a: None)
    result = features.verify_features(tmp_path, job, ["sf"],
                                      {"org_id": "00D000000000001AAA", "username": "builder"})
    assert result["status"] == "passed"
    assert any("PermissionSetAssignment" in query for query in calls)


def test_invalid_assignment_payload_fails_with_a_specific_receipt(tmp_path, job, monkeypatch):
    features.stage_features(tmp_path, job)
    monkeypatch.setattr(features, "_one_org", lambda *a: "00D000000000001AAA")
    monkeypatch.setattr(features, "_schema", lambda *a: set())
    monkeypatch.setattr(core_checks, "_active_actions", lambda *a: set())
    monkeypatch.setattr(core_checks, "_query", lambda *a, **k: [{"Assignee": None}])
    with pytest.raises(features.SalesforceError, match="Invalid large assignment response"):
        features.verify_features(tmp_path, job, ["sf"], {"org_id": "00D000000000001AAA", "username": "builder"})
    receipt = json.loads((tmp_path / ".readback/features.json").read_text())
    assert receipt["status"] == "failed"
    assert receipt["check"] == "large_stx"
    assert receipt["reason"] == "Invalid large assignment response"


def test_unexpected_response_identifies_check_without_copying_its_contents(tmp_path, job, monkeypatch):
    features.stage_features(tmp_path, job)
    monkeypatch.setattr(features, "_one_org", lambda *args: "00D000000000001AAA")

    def invalid_schema(*args):
        raise KeyError("private response")

    monkeypatch.setattr(features, "_schema", invalid_schema)
    with pytest.raises(features.SalesforceError, match="checking schema") as error:
        features.verify_features(tmp_path, job, ["sf"], {"org_id": "00D000000000001AAA"})
    assert isinstance(error.value.__cause__, KeyError)
    receipt = (tmp_path / ".readback/features.json").read_text()
    assert "private response" not in receipt
    assert json.loads(receipt)["reason"] == "Unexpected response while checking schema"
