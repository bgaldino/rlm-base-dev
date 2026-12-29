"""Tests for composable lifecycle step handlers."""

from __future__ import annotations

from datetime import date

import pytest

from scripts.txn_data_harness import lifecycle
from scripts.txn_data_harness.discovery import PostalAddress
from scripts.txn_data_harness.lifecycle import AssetPollResult, LifecycleError
from scripts.txn_data_harness.models import LineItem, Manifest
from scripts.txn_data_harness.steps import (
    StepContext,
    execute_step,
    run_activate,
    run_opportunity,
    run_post,
    run_quote,
)


def _ctx(fake_client, org_context, billable_account, term_product, checkpoint=None) -> StepContext:
    return StepContext(
        client=fake_client,
        org_context=org_context,
        run_id="DEMO-1",
        account=billable_account,
        lines=[LineItem(product=term_product, quantity=1)],
        with_opportunity=False,
        poll_timeout=1,
        checkpoint=checkpoint,
    )


def test_run_quote_updates_manifest(monkeypatch, fake_client, org_context, billable_account, term_product) -> None:
    monkeypatch.setattr(
        "scripts.txn_data_harness.steps.lifecycle.place_sales_transaction",
        lambda *_args, **_kwargs: "0Q0QUOTE",
    )
    manifest = run_quote(_ctx(fake_client, org_context, billable_account, term_product), Manifest(run_id="DEMO-1"))
    assert manifest.quote_id == "0Q0QUOTE"
    assert manifest.reached_stage == "quote_placed"


def test_run_quote_checkpoints_partial_quote_id_on_failure(
    monkeypatch, fake_client, org_context, billable_account, term_product
) -> None:
    checkpoints = []

    def fail_place(*_args, **_kwargs):
        raise LifecycleError("quote_placed", "PST failed", record_id="0Q0PARTIAL")

    monkeypatch.setattr(
        "scripts.txn_data_harness.steps.lifecycle.place_sales_transaction",
        fail_place,
    )
    manifest = Manifest(run_id="DEMO-1")
    with pytest.raises(LifecycleError):
        run_quote(
            _ctx(fake_client, org_context, billable_account, term_product, checkpoints.append),
            manifest,
        )
    assert manifest.quote_id == "0Q0PARTIAL"
    assert checkpoints and checkpoints[0].quote_id == "0Q0PARTIAL"


def test_run_opportunity_uses_and_checkpoints_scenario_stage_and_date(
    monkeypatch, fake_client, org_context, billable_account, term_product
) -> None:
    checkpoints: list[Manifest] = []
    ctx = _ctx(fake_client, org_context, billable_account, term_product, checkpoints.append)
    ctx.opportunity_stage = "Qualification"
    ctx.opportunity_close_date = date(2027, 2, 12)
    calls = []

    def fake_create(_client, _account, stage_name, run_id, *, close_date):
        assert checkpoints
        assert checkpoints[-1].opportunity_stage == "Qualification"
        assert checkpoints[-1].opportunity_close_date == "2027-02-12"
        calls.append((stage_name, run_id, close_date))
        return "006OPPORTUNITY"

    monkeypatch.setattr(
        "scripts.txn_data_harness.steps.lifecycle.create_opportunity", fake_create
    )
    manifest = run_opportunity(ctx, Manifest(run_id="DEMO-1"))

    assert calls == [("Qualification", "DEMO-1", date(2027, 2, 12))]
    assert manifest.opportunity_id == "006OPPORTUNITY"
    assert manifest.opportunity_stage == "Qualification"
    assert manifest.opportunity_close_date == "2027-02-12"
    assert manifest.reached_stage == "opportunity_created"


def test_run_opportunity_resume_uses_manifest_stage_and_date(
    monkeypatch, fake_client, org_context, billable_account, term_product
) -> None:
    ctx = _ctx(fake_client, org_context, billable_account, term_product)
    ctx.opportunity_stage = "Prospecting"
    ctx.opportunity_close_date = date(2028, 1, 1)
    calls = []
    monkeypatch.setattr(
        "scripts.txn_data_harness.steps.lifecycle.create_opportunity",
        lambda _client, _account, stage_name, _run_id, *, close_date: (
            calls.append((stage_name, close_date)) or "006RESUMED"
        ),
    )
    manifest = Manifest(
        run_id="DEMO-1",
        opportunity_stage="Needs Analysis",
        opportunity_close_date="2027-02-12",
    )

    run_opportunity(ctx, manifest)

    assert calls == [("Needs Analysis", date(2027, 2, 12))]


def test_execute_step_rejects_unknown_step(fake_client, org_context, billable_account, term_product) -> None:
    with pytest.raises(LifecycleError, match="unknown lifecycle step"):
        execute_step(
            "not-a-step",
            _ctx(fake_client, org_context, billable_account, term_product),
            Manifest(run_id="DEMO-1"),
        )


def test_order_step_requires_quote_id(fake_client, org_context, billable_account, term_product) -> None:
    # Step registry uses internal names after the Phase 2 split; the
    # quote-path's public ``order_draft`` stage maps to ``order_from_quote``
    # via :class:`SalesTxnQuoteHandler.STEP_GRAPH`.
    with pytest.raises(LifecycleError, match="quote_id is required"):
        execute_step(
            "order_from_quote",
            _ctx(fake_client, org_context, billable_account, term_product),
            Manifest(run_id="DEMO-1"),
        )


def test_order_direct_step_places_and_writes_app_usage_assignment(
    monkeypatch, fake_client, org_context, billable_account, term_product
) -> None:
    """The order_direct step MUST follow ``place_order_transaction`` with a
    ``create_app_usage_assignment`` POST -- without that row, downstream
    activation is a silent no-op (no BillingSchedule, no Asset). See
    docs/contracts-sales-txn-order.md §2a.
    """
    called: list[str] = []

    def fake_place(*_args, **_kwargs):
        called.append("place")
        return ("801ORDER", "00000999")

    def fake_aua(_client, order_id):
        called.append(f"aua:{order_id}")
        return "0pVAUA"

    monkeypatch.setattr(
        "scripts.txn_data_harness.steps.lifecycle.place_order_transaction",
        fake_place,
    )
    monkeypatch.setattr(
        "scripts.txn_data_harness.steps.lifecycle.create_app_usage_assignment",
        fake_aua,
    )
    manifest = execute_step(
        "order_direct",
        _ctx(fake_client, org_context, billable_account, term_product),
        Manifest(run_id="DEMO-1"),
    )
    assert called == ["place", "aua:801ORDER"]
    assert manifest.order_id == "801ORDER"
    assert manifest.order_number == "00000999"
    assert manifest.quote_id is None
    assert manifest.reached_stage == "order_draft"


def test_order_direct_step_checkpoints_partial_order_id_on_failure(
    monkeypatch, fake_client, org_context, billable_account, term_product
) -> None:
    """PST commits the Order header even on pricing-engine failure, same
    orphan rule as the quote path. The step must checkpoint that id before
    re-raising so cleanup can find it."""
    checkpoints: list[Manifest] = []

    def fail_place(*_args, **_kwargs):
        raise LifecycleError("order", "pricing failed", record_id="801PARTIAL")

    monkeypatch.setattr(
        "scripts.txn_data_harness.steps.lifecycle.place_order_transaction",
        fail_place,
    )
    manifest = Manifest(run_id="DEMO-1")
    with pytest.raises(LifecycleError):
        execute_step(
            "order_direct",
            _ctx(
                fake_client, org_context, billable_account, term_product,
                checkpoint=checkpoints.append,
            ),
            manifest,
        )
    assert manifest.order_id == "801PARTIAL"
    assert checkpoints and checkpoints[0].order_id == "801PARTIAL"


def test_activate_step_requires_order_id(fake_client, org_context, billable_account, term_product) -> None:
    with pytest.raises(LifecycleError, match="order_id is required"):
        execute_step(
            "order_activated",
            _ctx(fake_client, org_context, billable_account, term_product),
            Manifest(run_id="DEMO-1"),
        )


def test_run_activate_uses_order_item_count_for_bs_and_order_id_for_assets(
    monkeypatch, fake_client, org_context, billable_account, term_product
) -> None:
    """Bundle case: one input LineItem expands into many OrderItems on the
    order. ``run_activate`` must derive the BS poll's ``expected_count`` from
    the OrderItem count (not ``len(ctx.lines)``), and pass the manifest's
    ``order_id`` to ``poll_assets`` so the AssetActionSource path can
    attribute every bundle-expanded asset back to this order.
    """
    captured: dict[str, object] = {}

    monkeypatch.setattr(
        "scripts.txn_data_harness.steps.lifecycle.set_shipping_address",
        lambda *_a, **_kw: None,
    )
    monkeypatch.setattr(
        "scripts.txn_data_harness.steps.lifecycle.activate_order",
        lambda *_a, **_kw: None,
    )

    def fake_count(_client, order_id):
        assert order_id == "801ORDER"
        return 7  # bundle expanded to seven OrderItems

    def fake_bs(_client, _order_id, expected_count, timeout, **_kwargs):
        captured["bs_expected"] = expected_count
        return [f"BS-{i}" for i in range(expected_count)]

    def fake_assets(_client, order_id, timeout):
        captured["assets_order_id"] = order_id
        return AssetPollResult([f"A-{i}" for i in range(5)], "converged")

    monkeypatch.setattr(
        "scripts.txn_data_harness.steps.lifecycle.count_order_items", fake_count
    )
    monkeypatch.setattr(
        "scripts.txn_data_harness.steps.lifecycle.poll_billing_schedules", fake_bs
    )
    monkeypatch.setattr(
        "scripts.txn_data_harness.steps.lifecycle.poll_assets", fake_assets
    )

    ctx = _ctx(fake_client, org_context, billable_account, term_product)
    # One input line (the bundle root) on the scenario, even though the
    # server-side bundle expansion produced seven OrderItems.
    assert len(ctx.lines) == 1
    manifest = Manifest(run_id="DEMO-1", order_id="801ORDER")

    run_activate(ctx, manifest)

    assert captured == {"bs_expected": 7, "assets_order_id": "801ORDER"}
    assert len(manifest.billing_schedule_ids) == 7
    assert len(manifest.asset_ids) == 5
    assert manifest.reached_stage == "order_activated"


def test_direct_order_activation_fills_only_missing_billing_fields(
    monkeypatch, fake_client, org_context, billable_account, term_product
) -> None:
    captured: dict[str, object] = {}
    billable_account.billing_account_id = None
    billable_account.bill_to_contact_id = "003CONTACT"
    billable_account.billing_address = PostalAddress(
        "1 Main St", "Boston", "MA", "02110", "US"
    )
    monkeypatch.setattr(
        "scripts.txn_data_harness.steps.lifecycle.set_shipping_address",
        lambda *_a, **_kw: None,
    )
    monkeypatch.setattr(
        "scripts.txn_data_harness.steps.lifecycle.count_order_items", lambda *_a: 1
    )
    monkeypatch.setattr(
        "scripts.txn_data_harness.steps.lifecycle.activate_order", lambda *_a: None
    )
    monkeypatch.setattr(
        "scripts.txn_data_harness.steps.lifecycle.poll_billing_schedules",
        lambda *_a, **_kw: ["BS1"],
    )
    monkeypatch.setattr(
        "scripts.txn_data_harness.steps.lifecycle.poll_assets",
        lambda *_a, **_kw: AssetPollResult(["AS1"], "converged"),
    )
    monkeypatch.setattr(
        "scripts.txn_data_harness.steps.lifecycle.ensure_direct_order_billing_fields",
        lambda _client, _order_id, account: captured.update(account=account.id),
    )

    ctx = _ctx(fake_client, org_context, billable_account, term_product)
    run_activate(ctx, Manifest(run_id="DEMO-1", kind="sales_txn_order", order_id="802ORDER"))
    assert captured == {"account": billable_account.id}


def test_quote_activation_does_not_use_direct_order_billing_fallback(
    monkeypatch, fake_client, org_context, billable_account, term_product
) -> None:
    called = []
    monkeypatch.setattr(
        "scripts.txn_data_harness.steps.lifecycle.set_shipping_address",
        lambda *_a, **_kw: None,
    )
    monkeypatch.setattr(
        "scripts.txn_data_harness.steps.lifecycle.ensure_direct_order_billing_fields",
        lambda *_a, **_kw: called.append(True),
    )
    monkeypatch.setattr(
        "scripts.txn_data_harness.steps.lifecycle.count_order_items", lambda *_a: 1
    )
    monkeypatch.setattr(
        "scripts.txn_data_harness.steps.lifecycle.activate_order", lambda *_a: None
    )
    monkeypatch.setattr(
        "scripts.txn_data_harness.steps.lifecycle.poll_billing_schedules",
        lambda *_a, **_kw: ["BS1"],
    )
    monkeypatch.setattr(
        "scripts.txn_data_harness.steps.lifecycle.poll_assets",
        lambda *_a, **_kw: AssetPollResult(["AS1"], "converged"),
    )
    run_activate(
        _ctx(fake_client, org_context, billable_account, term_product),
        Manifest(run_id="DEMO-1", kind="sales_txn_quote", order_id="802ORDER"),
    )
    assert called == []


def test_profile_backed_direct_order_skips_billing_fallback(
    monkeypatch, fake_client, org_context, billable_account, term_product
) -> None:
    called = []
    monkeypatch.setattr(
        "scripts.txn_data_harness.steps.lifecycle.set_shipping_address",
        lambda *_a, **_kw: None,
    )
    monkeypatch.setattr(
        "scripts.txn_data_harness.steps.lifecycle.ensure_direct_order_billing_fields",
        lambda *_a, **_kw: called.append(True),
    )
    monkeypatch.setattr(
        "scripts.txn_data_harness.steps.lifecycle.count_order_items", lambda *_a: 1
    )
    monkeypatch.setattr(
        "scripts.txn_data_harness.steps.lifecycle.activate_order", lambda *_a: None
    )
    monkeypatch.setattr(
        "scripts.txn_data_harness.steps.lifecycle.poll_billing_schedules",
        lambda *_a, **_kw: ["BS1"],
    )
    monkeypatch.setattr(
        "scripts.txn_data_harness.steps.lifecycle.poll_assets",
        lambda *_a, **_kw: AssetPollResult(["AS1"], "converged"),
    )
    run_activate(
        _ctx(fake_client, org_context, billable_account, term_product),
        Manifest(run_id="DEMO-1", kind="sales_txn_order", order_id="802ORDER"),
    )
    assert called == []


def test_direct_order_billing_fallback_preserves_existing_fields(
    fake_client, billable_account
) -> None:
    billable_account.bill_to_contact_id = "003CONTACT"
    billable_account.billing_address = PostalAddress(
        "1 Main St", "Boston", "MA", "02110", "US"
    )
    fake_client.query_responses = [
        [{"AccountId": billable_account.id, "Status": "Draft", "BillingCity": "Boston"}],
        [{"Id": "003CONTACT"}],
        [{
            "BillToContactId": "003CONTACT", "BillingStreet": "1 Main St",
            "BillingCity": "Boston", "BillingState": "MA",
            "BillingPostalCode": "02110", "BillingCountry": "US",
        }],
    ]

    lifecycle.ensure_direct_order_billing_fields(
        fake_client, "802ORDER", billable_account
    )

    assert fake_client.patches == [(
        "/services/data/v67.0/sobjects/Order/802ORDER",
        {
            "BillToContactId": "003CONTACT", "BillingStreet": "1 Main St",
            "BillingState": "MA", "BillingPostalCode": "02110",
            "BillingCountry": "US",
        },
    )]


def test_direct_order_fallback_keeps_complete_custom_billing_address(
    fake_client, billable_account
) -> None:
    billable_account.bill_to_contact_id = None
    billable_account.billing_address = PostalAddress(
        "1 Main St", "Boston", "MA", "02110", "US"
    )
    fake_client.query_responses = [[{
        "AccountId": billable_account.id, "Status": "Draft",
        "BillingStreet": "99 Custom Ave", "BillingCity": "New York",
        "BillingState": "NY", "BillingPostalCode": "10001", "BillingCountry": "US",
    }]]

    lifecycle.ensure_direct_order_billing_fields(
        fake_client, "802ORDER", billable_account
    )

    assert fake_client.patches == []


def test_direct_order_fallback_refuses_mixed_partial_address(fake_client, billable_account) -> None:
    billable_account.billing_address = PostalAddress(
        "1 Main St", "Boston", "MA", "02110", "US"
    )
    fake_client.query_responses = [[{
        "AccountId": billable_account.id, "Status": "Draft",
        "BillingStreet": "99 Custom Ave", "BillingCity": None,
    }]]

    with pytest.raises(LifecycleError, match="partial and differs"):
        lifecycle.ensure_direct_order_billing_fields(
            fake_client, "802ORDER", billable_account
        )
    assert fake_client.patches == []


def test_run_activate_does_not_mark_stage_when_billing_poll_fails(
    monkeypatch, fake_client, org_context, billable_account, term_product
) -> None:
    monkeypatch.setattr(
        "scripts.txn_data_harness.steps.lifecycle.set_shipping_address",
        lambda *_a, **_kw: None,
    )
    monkeypatch.setattr(
        "scripts.txn_data_harness.steps.lifecycle.count_order_items",
        lambda *_a, **_kw: 1,
    )
    monkeypatch.setattr(
        "scripts.txn_data_harness.steps.lifecycle.activate_order",
        lambda *_a, **_kw: None,
    )

    def fail_billing_poll(*_a, **_kw):
        raise LifecycleError("billing_schedule", "request timed out")

    monkeypatch.setattr(
        "scripts.txn_data_harness.steps.lifecycle.poll_billing_schedules",
        fail_billing_poll,
    )

    manifest = Manifest(run_id="DEMO-1", reached_stage="order_draft", order_id="801ORDER")
    with pytest.raises(LifecycleError, match="request timed out"):
        run_activate(
            _ctx(fake_client, org_context, billable_account, term_product),
            manifest,
        )

    assert manifest.reached_stage == "order_draft"
    assert manifest.billing_schedule_ids == []


def test_run_activate_does_not_mark_stage_when_asset_poll_hard_fails(
    monkeypatch, fake_client, org_context, billable_account, term_product
) -> None:
    monkeypatch.setattr(
        "scripts.txn_data_harness.steps.lifecycle.set_shipping_address",
        lambda *_a, **_kw: None,
    )
    monkeypatch.setattr(
        "scripts.txn_data_harness.steps.lifecycle.count_order_items",
        lambda *_a, **_kw: 1,
    )
    monkeypatch.setattr(
        "scripts.txn_data_harness.steps.lifecycle.activate_order",
        lambda *_a, **_kw: None,
    )
    monkeypatch.setattr(
        "scripts.txn_data_harness.steps.lifecycle.poll_billing_schedules",
        lambda *_a, **_kw: ["BS-1"],
    )

    def fail_asset_poll(*_a, **_kw):
        raise LifecycleError("activate", "request timed out")

    monkeypatch.setattr(
        "scripts.txn_data_harness.steps.lifecycle.poll_assets",
        fail_asset_poll,
    )

    manifest = Manifest(run_id="DEMO-1", reached_stage="order_draft", order_id="801ORDER")
    with pytest.raises(LifecycleError, match="request timed out"):
        run_activate(
            _ctx(fake_client, org_context, billable_account, term_product),
            manifest,
        )

    assert manifest.reached_stage == "order_draft"
    assert manifest.billing_schedule_ids == ["BS-1"]
    assert manifest.asset_ids == []


def test_post_step_requires_invoice_id(fake_client, org_context, billable_account, term_product) -> None:
    with pytest.raises(LifecycleError, match="invoice_id is required"):
        execute_step(
            "invoice_posted",
            _ctx(fake_client, org_context, billable_account, term_product),
            Manifest(run_id="DEMO-1"),
        )


def test_run_post_records_optional_order_link_failure(
    monkeypatch, fake_client, org_context, billable_account, term_product
) -> None:
    monkeypatch.setattr(
        "scripts.txn_data_harness.steps.lifecycle.post_invoice",
        lambda *_a, **_kw: "INV-1",
    )

    def fail_link(*_a, **_kw):
        raise LifecycleError("post", "request timed out")

    monkeypatch.setattr(
        "scripts.txn_data_harness.steps.lifecycle.link_invoice_to_order",
        fail_link,
    )

    manifest = Manifest(run_id="DEMO-1", invoice_id="INV-ID", order_id="801ORDER")
    run_post(_ctx(fake_client, org_context, billable_account, term_product), manifest)

    assert manifest.reached_stage == "invoice_posted"
    assert manifest.invoice_number == "INV-1"
    assert manifest.invoice_order_link_status == "failed"
    assert "request timed out" in (manifest.invoice_order_link_error or "")
