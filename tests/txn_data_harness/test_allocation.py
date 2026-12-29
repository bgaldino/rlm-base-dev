from datetime import date
from types import SimpleNamespace

import pytest

from scripts.txn_data_harness.allocation import (
    AllocationCandidate,
    allocate_scenarios,
    resolve_candidate_pools,
    validate_plan_structure,
)
from scripts.txn_data_harness.config import (
    ConfigError,
    load_plan_config,
    load_scenarios_from_data,
)


def _account(name, account_id):
    return SimpleNamespace(name=name, id=account_id)


def _spec(accounts=None, count=4):
    data = {
        "plan": {"seed": 42, "as_of": "2026-12-15", "max_transactions": 6,
                 "on_eligibility_change": "strict"},
        "scenarios": [{"kind": "sales_txn_quote", "target_stage": "invoice_posted",
                       "product": "QB-API-FLEX", "count": count,
                       "accounts": accounts or {"source": "existing", "include_required": ["Acme"],
                                                  "distinct": 2, "per_account": 2}}],
    }
    return data


def test_plan_and_pooled_scenario_parse_and_anchor_opportunity_date():
    data = _spec()
    plan = load_plan_config(data)
    spec = load_scenarios_from_data(data)[0]
    assert plan.as_of == date(2026, 12, 15)
    assert spec.account_allocation.include_required == ("Acme",)
    assert spec.account_allocation.distinct == 2
    assert spec.opportunity_close_date == date(2027, 1, 14)
    assert spec.source_config["opportunity_close_date"] == "2027-01-14"
    assert spec.source_config["accounts"] == {
        "source": "existing", "include_required": ["Acme"],
        "distinct": 2, "per_account": 2,
    }
    replayed = load_scenarios_from_data({"scenarios": [spec.source_config]}, as_of=spec.as_of)[0]
    assert replayed.opportunity_close_date == spec.opportunity_close_date
    assert replayed.account_allocation == spec.account_allocation


def test_opportunity_close_date_relative_override_is_anchored():
    data = _spec()
    data["scenarios"][0]["opportunity_close_date"] = "+5"
    assert load_scenarios_from_data(data)[0].opportunity_close_date == date(2026, 12, 20)


def test_allocation_is_grouped_and_preserves_required_pin_order():
    spec = load_scenarios_from_data(_spec())[0]
    candidates = [
        AllocationCandidate(_account("Zulu", "003"), "z-resolved"),
        AllocationCandidate(_account("Acme", "001"), "a-resolved"),
        AllocationCandidate(_account("Beta", "002"), "b-resolved"),
    ]
    result = allocate_scenarios([spec], {0: candidates})
    assert not result.shortfalls
    assert [row.candidate.account.name for row in result.rows] == ["Acme", "Acme", "Beta", "Beta"]
    assert [row.row_index for row in result.rows] == [0, 1, 2, 3]
    assert [row.pinned for row in result.rows] == [True, True, False, False]


def test_allowlist_is_enforced_even_when_candidate_pool_contains_extra_accounts():
    data = _spec({"source": "existing", "allowlist": ["Acme", "Beta"],
                  "distinct": 2, "per_account": 2})
    spec = load_scenarios_from_data(data)[0]
    candidates = [
        AllocationCandidate(_account("Acme", "001"), "a"),
        AllocationCandidate(_account("Beta", "002"), "b"),
        AllocationCandidate(_account("Zulu", "003"), "z"),
    ]
    result = allocate_scenarios([spec], {0: candidates})
    assert [row.candidate.account.name for row in result.rows] == ["Acme", "Acme", "Beta", "Beta"]
    assert any("allowlist" in rejection.reason for rejection in result.rejections)


@pytest.mark.parametrize("accounts", [
    {"source": "new", "distinct": 2, "per_account": 2},
    {"include_required": ["Acme", "acme"], "distinct": 2, "per_account": 2},
    {"include_required": ["Acme"], "distinct": 2, "per_account": 1},
])
def test_invalid_account_pool_constraints_fail_closed(accounts):
    with pytest.raises(ConfigError):
        load_scenarios_from_data(_spec(accounts, count=4))


@pytest.mark.parametrize("bad", [[], False, 0, {"seed": 1, "future": True}])
def test_invalid_plan_controls_fail_closed(bad):
    with pytest.raises(ConfigError):
        load_plan_config({"plan": bad})


def test_non_integer_pooled_count_is_rejected():
    data = _spec()
    data["scenarios"][0]["count"] = 6.5
    with pytest.raises(ConfigError, match="count must be an integer"):
        load_scenarios_from_data(data)


def test_plan_max_transactions_is_a_hard_limit():
    data = _spec()
    data["plan"]["max_transactions"] = 3
    with pytest.raises(ConfigError, match="scenarios request 4 transactions"):
        load_scenarios_from_data(data)


def test_ingestion_can_allocate_accounts_but_cannot_set_opportunity_date():
    data = {"plan": {"as_of": "2026-12-15"}, "scenarios": [{
        "kind": "invoice_ingestion", "target_stage": "invoice_draft", "count": 2,
        "accounts": {"source": "existing", "distinct": 2, "per_account": 1},
        "invoice_lines": [{"name": "One line", "quantity": 1, "unit_price": 10}],
    }]}
    spec = load_scenarios_from_data(data)[0]
    assert spec.account_allocation.distinct == 2
    assert spec.source_config["accounts"]["per_account"] == 1
    data["scenarios"][0]["opportunity_close_date"] = "+5"
    with pytest.raises(ConfigError, match="opportunity_close_date"):
        load_scenarios_from_data(data)


def test_candidate_pool_uses_preloaded_accounts_and_rejects_ambiguous_names():
    spec = load_scenarios_from_data(_spec())[0]
    accounts = [_account("Acme", "001"), _account("Acme", "002"), _account("Beta", "003")]
    calls = []

    def resolver(candidate_spec, account):
        calls.append(account.id)
        return SimpleNamespace(account=account, effective_stage=candidate_spec.target_stage)

    pools, rejections = resolve_candidate_pools(None, None, [spec], resolver, accounts=accounts)
    assert calls == ["003"]
    assert any("ambiguous" in rejection.reason for rejection in rejections)
    result = allocate_scenarios([spec], pools)
    assert result.shortfalls


def test_candidate_pool_filters_bounded_allowlist_before_resolution():
    data = _spec({"source": "existing", "allowlist": ["Acme", "Beta"],
                  "distinct": 2, "per_account": 2})
    spec = load_scenarios_from_data(data)[0]
    accounts = [_account("Acme", "001"), _account("Beta", "002"), _account("Zulu", "003")]
    calls = []

    def resolver(candidate_spec, account):
        calls.append(account.name)
        return SimpleNamespace(account=account, effective_stage=candidate_spec.target_stage)

    pools, _ = resolve_candidate_pools(None, None, [spec], resolver, accounts=accounts)
    assert calls == ["Acme", "Beta"]
    assert len(allocate_scenarios([spec], pools).rows) == 4


def test_ingestion_candidate_eligibility_does_not_require_billing_profile():
    data = {"scenarios": [{
        "kind": "invoice_ingestion", "target_stage": "invoice_draft", "count": 1,
        "accounts": {"source": "existing", "distinct": 1, "per_account": 1},
        "invoice_lines": [{"name": "One line", "quantity": 1, "unit_price": 10}],
    }]}
    spec = load_scenarios_from_data(data)[0]
    address = SimpleNamespace(is_complete=True)
    account = SimpleNamespace(
        name="Pipeline", id="001", billing_account_id=None,
        bill_to_contact_id="003", billing_address=address, shipping_address=address,
    )
    pools, rejections = resolve_candidate_pools(
        None, None, [spec],
        lambda candidate_spec, candidate: SimpleNamespace(
            account=candidate, effective_stage=candidate_spec.target_stage
        ),
        accounts=[account],
    )
    assert not rejections
    assert len(allocate_scenarios([spec], pools).rows) == 1


def test_candidate_pool_rejects_missing_account_identity_without_stringifying_none():
    spec = load_scenarios_from_data(_spec())[0]
    pools, rejections = resolve_candidate_pools(
        None, None, [spec], lambda *_: pytest.fail("resolver should not run"),
        accounts=[SimpleNamespace(name="No ID", id=None)],
    )
    assert not pools[0]
    assert "missing account ID or name" in rejections[0].reason


def _frozen_rows(spec, account_groups):
    rows = []
    for account_id, pinned, count in account_groups:
        for _ in range(count):
            scenario_index = 0
            row_index = len(rows)
            rows.append({
                "row_key": f"scenario-001-row-{row_index + 1:05d}",
                "scenario_index": scenario_index, "row_index": row_index,
                "kind": spec.kind, "account_id": account_id,
                "account_name": {"001": "Acme", "002": "Beta", "003": "Gamma"}.get(account_id, account_id),
                "original_account_id": account_id, "allocation_pinned": pinned,
            })
    return {"rows": rows}


def test_v2_frozen_plan_structure_accepts_exact_pins_and_quotas():
    spec = load_scenarios_from_data(_spec({
        "source": "existing", "include_required": ["Acme"],
        "distinct": 2, "per_account": 2,
    }))[0]
    candidates = [
        AllocationCandidate(_account("Acme", "001"), "a"),
        AllocationCandidate(_account("Beta", "002"), "b"),
    ]
    payload = _frozen_rows(spec, [("001", True, 2), ("002", False, 2)])
    validate_plan_structure(payload, [spec], {0: candidates})


@pytest.mark.parametrize("mutate,match", [
    (lambda rows: rows.pop(), "has 3 rows"),
    (lambda rows: rows[0].update(row_index=[]), "invalid row_index"),
    (lambda rows: rows[0].update(scenario_index=44), "invalid scenario_index"),
    (lambda rows: rows[0].update(allocation_pinned=False), "required account"),
])
def test_v2_frozen_plan_structure_rejects_tampered_rows(mutate, match):
    from scripts.txn_data_harness.planning import PlanError

    spec = load_scenarios_from_data(_spec({
        "source": "existing", "include_required": ["Acme"],
        "distinct": 2, "per_account": 2,
    }))[0]
    candidates = [
        AllocationCandidate(_account("Acme", "001"), "a"),
        AllocationCandidate(_account("Beta", "002"), "b"),
    ]
    payload = _frozen_rows(spec, [("001", True, 2), ("002", False, 2)])
    mutate(payload["rows"])
    with pytest.raises(PlanError, match=match):
        validate_plan_structure(payload, [spec], {0: candidates})


def test_v2_frozen_plan_structure_rejects_quota_reshuffle():
    from scripts.txn_data_harness.planning import PlanError

    spec = load_scenarios_from_data(_spec({
        "source": "existing", "include_required": ["Acme"],
        "distinct": 3, "per_account": 2,
    }, count=6))[0]
    candidates = [
        AllocationCandidate(_account("Acme", "001"), "a"),
        AllocationCandidate(_account("Beta", "002"), "b"),
        AllocationCandidate(_account("Gamma", "003"), "g"),
    ]
    payload = _frozen_rows(spec, [("001", True, 2), ("002", False, 2), ("003", False, 2)])
    for row in payload["rows"][-2:]:
        row["account_id"] = "002"
        row["account_name"] = "Beta"
        row["original_account_id"] = "002"
    with pytest.raises(PlanError, match="account quotas"):
        validate_plan_structure(payload, [spec], {0: candidates})


def test_v2_frozen_plan_structure_rejects_saved_account_outside_allowlist():
    from scripts.txn_data_harness.planning import PlanError

    spec = load_scenarios_from_data(_spec({
        "source": "existing", "include_required": ["Acme"],
        "allowlist": ["Acme", "Beta"], "distinct": 2, "per_account": 2,
    }))[0]
    candidates = [
        AllocationCandidate(_account("Acme", "001"), "a"),
        AllocationCandidate(_account("Beta", "002"), "b"),
        AllocationCandidate(_account("Gamma", "003"), "g"),
    ]
    payload = _frozen_rows(spec, [("001", True, 2), ("003", False, 2)])
    with pytest.raises(PlanError, match="outside the configured allowlist"):
        validate_plan_structure(payload, [spec], {0: candidates})


def test_automatic_plan_structure_allows_missing_unpinned_candidate_only():
    spec = load_scenarios_from_data(_spec({
        "source": "existing", "include_required": ["Acme"],
        "distinct": 2, "per_account": 2,
    }))[0]
    candidates = [AllocationCandidate(_account("Acme", "001"), "a")]
    payload = _frozen_rows(spec, [("001", True, 2), ("002", False, 2)])
    validate_plan_structure(payload, [spec], {0: candidates}, eligibility_mode="automatic")
