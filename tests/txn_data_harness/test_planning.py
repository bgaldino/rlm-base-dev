"""Frozen plan shape, deterministic row expansion and safe local persistence."""

from __future__ import annotations

import json
from datetime import date
from types import SimpleNamespace

import pytest

from scripts.txn_data_harness.config import AccountAllocationSpec, ScenarioSpec
from scripts.txn_data_harness import cli
from scripts.txn_data_harness.allocation import AllocationCandidate, AllocatedRow
from scripts.txn_data_harness.discovery import Account, Product
from scripts.txn_data_harness.models import ResolvedOption, ResolvedSpec
from scripts.txn_data_harness.planning import (
    PlanError,
    check_row_limit,
    compare_rows,
    create_plan,
    expand_rows,
    read_plan,
    row_snapshot,
    parse_as_of,
    reconcile_plan_rows,
    validate_replay,
    write_plan,
)


def resolved_spec(count: int = 2) -> ResolvedSpec:
    product = Product(
        id="01t000000000001", name="Data", sku="DUP", pricebook_entry_id="01u000000000001",
        unit_price=10, selling_model_name="Evergreen",
    )
    spec = ScenarioSpec(
        account="Acme", products=[], target_stage="quote_placed", with_opportunity=False,
        opportunity_stage=None, count=count, kind="sales_txn_quote", selection="exact",
        source_config={"kind": "sales_txn_quote", "account": "Acme", "count": count},
    )
    option = ResolvedOption(product=product, quantity=(1, 3), discount=(0, 10))
    return ResolvedSpec(
        spec=spec, account=Account(id="001000000000001", name="Acme"),
        options=[option, option], effective_stage="quote_placed",
    )


class IdentityClient:
    instance_url = "https://example.my.salesforce.com/"

    def __init__(self, org_id="00D000000000001"):
        self.org_id = org_id

    def query(self, soql):
        assert soql == "SELECT Id FROM Organization LIMIT 1"
        return [{"Id": self.org_id}]


def test_expansion_is_repeatable_and_preserves_duplicate_exact_lines():
    resolved = [resolved_spec()]

    first = expand_rows(resolved, seed=29, as_of=date(2026, 12, 29))
    second = expand_rows(resolved, seed=29, as_of=date(2026, 12, 29))

    assert [row.row_key for row in first] == [
        "scenario-001-row-00001", "scenario-001-row-00002"
    ]
    assert [[line.product.id for line in row.lines] for row in first] == [
        [line.product.id for line in row.lines] for row in second
    ]
    assert all(len(row.lines) == 2 for row in first)
    assert [line.quantity for line in first[0].lines] == [
        line.quantity for line in second[0].lines
    ]


def test_row_snapshot_has_stable_keys_and_concrete_line_ids():
    row = expand_rows([resolved_spec(1)], seed=3, as_of=date(2026, 12, 29))[0]

    snapshot = __import__(
        "scripts.txn_data_harness.planning", fromlist=["row_snapshot"]
    ).row_snapshot(row)

    assert snapshot["lines"][0]["line_key"] == "scenario-001-row-00001/line-0001"
    assert snapshot["lines"][0]["product_id"] == "01t000000000001"
    assert snapshot["lines"][0]["pricebook_entry_id"] == "01u000000000001"


def test_hard_limit_runs_before_row_expansion():
    with pytest.raises(PlanError, match="hard maximum"):
        check_row_limit([SimpleNamespace(count=501)])


def test_as_of_is_a_required_iso_date_when_supplied():
    assert parse_as_of("2026-12-29") == date(2026, 12, 29)
    with pytest.raises(PlanError, match="ISO date"):
        parse_as_of("tomorrow")


@pytest.mark.parametrize("args", [
    ["plan", "--target-org", "x", "--seed", "4"],
    ["plan", "--target-org", "x", "--as-of", "tomorrow", "--save-plan", "plan.json"],
    ["run", "--target-org", "x", "--plan", ""],
])
def test_invalid_frozen_plan_options_are_refused_before_auth(args, capsys):
    assert cli.main(args) == 4
    assert "ERROR:" in capsys.readouterr().err


def test_plan_replay_rejects_even_zero_count_override_before_auth(tmp_path, capsys):
    path = tmp_path / "plan.json"
    path.write_text(json.dumps({
        "plan_version": 1, "seed": 1, "as_of": "2026-12-29",
        "org": {"instance_url": "https://example.my.salesforce.com", "org_id": "00D"},
        "api_version": "68.0", "execution": {}, "scenarios": [{}], "rows": [{}],
    }))

    assert cli.main(["run", "--target-org", "x", "--plan", str(path), "--count", "0"]) == 4
    assert "--count" in capsys.readouterr().err


def test_plan_round_trips_json_and_binds_to_org_and_api_version(tmp_path):
    payload = create_plan(
        target_org="demo", client=IdentityClient(), api_version="68.0",
        specs=[resolved_spec(1).spec],
        rows=expand_rows([resolved_spec(1)], seed=2, as_of=date(2026, 12, 29)),
        seed=2, as_of=date(2026, 12, 29), concurrency=4, poll_timeout=180, max_retries=2,
    )
    path = write_plan(tmp_path / "demo-plan.json", payload)

    loaded = read_plan(path)

    validate_replay(loaded, client=IdentityClient(), api_version="68.0")
    with pytest.raises(PlanError, match="org identity"):
        validate_replay(loaded, client=IdentityClient("00D000000000002"), api_version="68.0")
    with pytest.raises(PlanError, match="API version"):
        validate_replay(loaded, client=IdentityClient(), api_version="67.0")
    assert path.stat().st_mode & 0o777 == 0o600


def test_plan_path_is_exclusive_and_tampered_rows_are_refused(tmp_path):
    payload = create_plan(
        target_org="demo", client=IdentityClient(), api_version="68.0",
        specs=[resolved_spec(1).spec],
        rows=expand_rows([resolved_spec(1)], seed=2, as_of=date(2026, 12, 29)),
        seed=2, as_of=date(2026, 12, 29), concurrency=1, poll_timeout=10, max_retries=0,
    )
    path = write_plan(tmp_path / "plan.json", payload)
    with pytest.raises(PlanError, match="already exists"):
        write_plan(path, payload)
    altered = json.loads(path.read_text())
    altered["rows"][0]["lines"][0]["quantity"] += 1
    with pytest.raises(PlanError, match="no longer match"):
        compare_rows(altered["rows"], expand_rows(
            [resolved_spec(1)], seed=2, as_of=date(2026, 12, 29)
        ))


@pytest.mark.parametrize("version", [True, 3, "1"])
def test_invalid_version_is_refused(tmp_path, version):
    path = tmp_path / "bad.json"
    path.write_text(json.dumps({"plan_version": version}))

    with pytest.raises(PlanError, match="unsupported plan version"):
        read_plan(path)


def test_version_one_legacy_plan_round_trips_and_rejects_truncation(tmp_path):
    resolved = [resolved_spec(count=2)]
    rows = expand_rows(resolved, seed=11, as_of=date(2026, 12, 29))
    current = create_plan(
        target_org="fake", client=IdentityClient(), api_version="68.0",
        specs=[resolved[0].spec], rows=rows, seed=11, as_of=date(2026, 12, 29),
        concurrency=1, poll_timeout=10, max_retries=0,
    )
    legacy_keys = {
        "row_key", "kind", "account_id", "target_stage", "effective_stage",
        "with_opportunity", "settlement", "start_date", "lines",
    }
    current["plan_version"] = 1
    current.pop("plan", None)
    current["rows"] = [
        {key: value for key, value in row_snapshot(row).items() if key in legacy_keys}
        for row in rows
    ]
    path = tmp_path / "legacy.json"
    path.write_text(json.dumps(current))
    legacy = read_plan(path)
    compare_rows(legacy["rows"], rows, plan_version=1)

    current["rows"] = current["rows"][:1]
    path.write_text(json.dumps(current))
    with pytest.raises(PlanError):
        compare_rows(read_plan(path)["rows"], rows, plan_version=1)


def _pooled_fixture(*, c_eligible: bool):
    base = resolved_spec(count=6)
    base.spec.account_allocation = AccountAllocationSpec(
        source="existing", include_required=("A",), distinct=3, per_account=2,
    )
    candidates = {}
    for offset, name in enumerate(("A", "B", "C", "D")):
        account = Account(id=f"001{name}00000000001", name=name)
        spec = ScenarioSpec(
            account=name, products=[], target_stage="quote_placed", with_opportunity=False,
            opportunity_stage=None, count=6, kind="sales_txn_quote", selection="exact",
            account_allocation=base.spec.account_allocation,
            source_config={"kind": "sales_txn_quote", "count": 6},
        )
        resolved = ResolvedSpec(
            spec=spec, account=account, options=base.options, effective_stage="quote_placed"
        )
        reasons = () if name != "C" or c_eligible else ("requested stage is capped",)
        candidates[name] = AllocationCandidate(account, resolved, reasons)
    allocated = [
        AllocatedRow(0, index, candidates["A" if index < 2 else "B" if index < 4 else "C"],
                     index < 2, "required account pin" if index < 2 else "deterministic allocation")
        for index in range(6)
    ]
    rows = expand_rows([base], seed=11, as_of=date(2026, 12, 29), allocated_rows=allocated)
    return base, candidates, rows, [row_snapshot(row) for row in rows]


def test_automatic_replay_replaces_ineligible_group_and_strict_lists_both_slots():
    base, candidates, _, saved = _pooled_fixture(c_eligible=False)
    pool = {0: list(candidates.values())}

    with pytest.raises(PlanError) as exc:
        reconcile_plan_rows(saved, [base.spec], [base], pool, seed=11,
                            as_of=date(2026, 12, 29), mode="strict")
    assert "row-00005" in str(exc.value) and "row-00006" in str(exc.value)

    rows = reconcile_plan_rows(saved, [base.spec], [base], pool, seed=11,
                               as_of=date(2026, 12, 29), mode="automatic")
    assert [row.resolved.account.name for row in rows] == ["A", "A", "B", "B", "D", "D"]
    assert all("became ineligible" in row.replacement_reason for row in rows[-2:])


def test_resume_locks_prior_replacement_group_when_original_returns():
    base, candidates, _, saved = _pooled_fixture(c_eligible=True)
    pool = {0: list(candidates.values())}
    rows = reconcile_plan_rows(
        saved, [base.spec], [base], pool, seed=11, as_of=date(2026, 12, 29),
        mode="automatic", locked_accounts={saved[4]["row_key"]: candidates["D"].account.id},
        locked_reasons={saved[4]["row_key"]: "prior replacement"},
        started_rows={saved[4]["row_key"]},
    )
    assert [row.resolved.account.name for row in rows] == ["A", "A", "B", "B", "D", "D"]
