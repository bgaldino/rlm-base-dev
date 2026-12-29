"""Tests for plan/dry-run rendering in scripts.txn_data_harness.generate."""

from __future__ import annotations

from types import SimpleNamespace

from scripts.txn_data_harness.allocation import AllocatedRow, AllocationCandidate
from scripts.txn_data_harness.config import ProductOption, ScenarioSpec, load_scenarios_from_data
from scripts.txn_data_harness.discovery import Account, Product
from scripts.txn_data_harness.generate import _print_allocation_summary, _print_pst_spec
from scripts.txn_data_harness.models import ResolvedOption, ResolvedSpec


def _resolved(kind: str, target_stage: str, effective_stage: str) -> ResolvedSpec:
    account = Account(id="001ACC", name="Infinitech", billing_account_id="ba1")
    product = Product(
        id="01tP", name="Cloud License", sku="QB-LIC-CLOUD",
        pricebook_entry_id="01uPBE", unit_price=100.0,
    )
    spec = ScenarioSpec(
        account="Infinitech",
        products=[ProductOption(sku="QB-LIC-CLOUD", quantity=(1, 1))],
        target_stage=target_stage,
        with_opportunity=False,
        opportunity_stage=None,
        count=1,
        kind=kind,
    )
    option = ResolvedOption(product=product, quantity=(1, 1), discount=None)
    return ResolvedSpec(
        spec=spec, account=account, options=[option], effective_stage=effective_stage,
    )


def test_direct_order_plan_includes_order_draft_head(capsys) -> None:
    """``sales_txn_order`` STAGES starts with ``order_draft`` (no
    ``opportunity_created`` head); the plan listing must include the
    direct-order placement step rather than skipping to ``order_activated``."""
    r = _resolved("sales_txn_order", "order_activated", "order_activated")
    _print_pst_spec(r, 0, 1)
    out = capsys.readouterr().out
    stages_line = next(ln for ln in out.splitlines() if "Stages" in ln)
    assert "order_draft" in stages_line
    assert "order_activated" in stages_line


def test_quote_plan_skips_opportunity_head_by_default(capsys) -> None:
    """The quote path still drops the leading ``opportunity_created`` head when
    the scenario didn't opt into an Opportunity -- head is ``quote_placed``."""
    r = _resolved("sales_txn_quote", "invoice_posted", "invoice_posted")
    _print_pst_spec(r, 0, 1)
    out = capsys.readouterr().out
    stages_line = next(ln for ln in out.splitlines() if "Stages" in ln)
    assert "quote_placed" in stages_line
    assert "opportunity_created" not in stages_line


def test_allocation_summary_reports_quotas_pins_and_effective_stage_totals(capsys) -> None:
    spec = load_scenarios_from_data({"scenarios": [{
        "kind": "sales_txn_order", "target_stage": "order_draft", "count": 2,
        "product": "QB-API-FLEX",
        "accounts": {"source": "existing", "include_required": ["Infinitech"],
                     "distinct": 2, "per_account": 1},
    }]})[0]
    account_a = Account(id="001A", name="Infinitech")
    account_b = Account(id="001B", name="Apex Dynamics")
    resolved_a = SimpleNamespace(effective_stage="order_draft", account=account_a)
    resolved_b = SimpleNamespace(effective_stage="order_draft", account=account_b)
    rows = [
        AllocatedRow(0, 0, AllocationCandidate(account_a, resolved_a), True, "required account pin"),
        AllocatedRow(0, 1, AllocationCandidate(account_b, resolved_b), False, "deterministic eligible account allocation"),
    ]
    _print_allocation_summary([spec], {0: rows and [r.candidate for r in rows]}, [], allocated_rows=rows)
    out = capsys.readouterr().out
    assert "eligible=2/2" in out
    assert "Infinitech=1 (pinned)" in out
    assert "Apex Dynamics=1" in out
    assert "order_draft=2" in out
