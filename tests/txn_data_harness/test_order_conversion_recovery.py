"""Quote-to-Order conversion never blindly repeats after an uncertain write."""

from __future__ import annotations

import pytest

from scripts.txn_data_harness import cli, lifecycle
from scripts.txn_data_harness.lifecycle import (
    AssetPollResult,
    LifecycleError,
    create_order_from_quote,
)
from scripts.txn_data_harness.models import Manifest
from scripts.txn_data_harness.steps import StepContext, run_order

QUOTE_ID = "0Q0000000000001AAA"
ACCOUNT_ID = "001000000000001AAA"
ORDER_ID = "801000000000001AAA"


def _identity_queries(fake_client, orders):
    fake_client.query_responses.extend([
        [{"Id": QUOTE_ID, "QuoteAccountId": ACCOUNT_ID}], orders,
    ])


def _context(fake_client, org_context, billable_account, term_product, checkpoint=None):
    from dataclasses import replace

    account = replace(billable_account, id=ACCOUNT_ID)
    return StepContext(
        client=fake_client, org_context=org_context, run_id="DEMO-ORDER-1",
        account=account, lines=[], with_opportunity=False, poll_timeout=1,
        checkpoint=checkpoint,
    )


def _order(order_id=ORDER_ID):
    return [{"Id": order_id, "QuoteId": QUOTE_ID, "AccountId": ACCOUNT_ID,
             "OrderNumber": "00000123"}]


def test_create_order_from_quote_posts_once_and_reads_order_back(fake_client):
    _identity_queries(fake_client, [])
    _identity_queries(fake_client, _order())
    fake_client.post_responses.append([{
        "isSuccess": True,
        "outputValues": {"orderId": ORDER_ID, "orderNumber": "00000123"},
    }])

    assert create_order_from_quote(
        fake_client, QUOTE_ID, expected_account_id=ACCOUNT_ID, submit_if_absent=True
    ) == (ORDER_ID, "00000123")
    assert len(fake_client.posts) == 1
    assert fake_client.posts[0][1] == {"inputs": [{"quoteRecordId": QUOTE_ID}]}


def test_lost_response_reconciles_exact_order_without_retry(fake_client, monkeypatch):
    _identity_queries(fake_client, [])
    _identity_queries(fake_client, _order())
    calls = []

    def timeout(_path, _body, **kwargs):
        calls.append(kwargs)
        raise TimeoutError("response lost after request")

    monkeypatch.setattr(fake_client, "post", timeout)
    assert create_order_from_quote(
        fake_client, QUOTE_ID, expected_account_id=ACCOUNT_ID, submit_if_absent=True
    ) == (ORDER_ID, "00000123")
    assert calls == [{"retry": False}]


def test_uncertain_no_match_stops_and_never_reposts(fake_client, monkeypatch):
    _identity_queries(fake_client, [])
    _identity_queries(fake_client, [])
    calls = []

    def timeout(*_args, **kwargs):
        calls.append(kwargs)
        raise TimeoutError("lost response")

    monkeypatch.setattr(fake_client, "post", timeout)
    with pytest.raises(LifecycleError, match="outcome is unknown") as exc:
        create_order_from_quote(
            fake_client, QUOTE_ID, expected_account_id=ACCOUNT_ID, submit_if_absent=True
        )
    assert exc.value.failure_class == "deterministic"
    assert calls == [{"retry": False}]


def test_ambiguous_quote_matches_stop(fake_client):
    _identity_queries(fake_client, _order() + _order("801000000000002AAA"))
    with pytest.raises(LifecycleError, match="ambiguous conversion"):
        create_order_from_quote(
            fake_client, QUOTE_ID, expected_account_id=ACCOUNT_ID, submit_if_absent=True
        )
    assert fake_client.posts == []


def test_invalid_quote_id_stops_before_query_or_post(fake_client):
    with pytest.raises(LifecycleError, match="invalid Quote id"):
        create_order_from_quote(fake_client, "bad", expected_account_id=ACCOUNT_ID)
    assert fake_client.queries == []
    assert fake_client.posts == []


def test_explicit_rejection_is_distinguishable_and_not_retried(fake_client):
    _identity_queries(fake_client, [])
    _identity_queries(fake_client, [])
    fake_client.post_responses.append([{
        "isSuccess": False, "errors": [{"message": "known refusal"}],
    }])
    with pytest.raises(LifecycleError, match="explicitly rejected") as exc:
        create_order_from_quote(
            fake_client, QUOTE_ID, expected_account_id=ACCOUNT_ID, submit_if_absent=True
        )
    assert exc.value.failure_class == "deterministic"
    assert len(fake_client.posts) == 1


def test_empty_action_response_is_unknown_not_explicit_rejection(fake_client):
    _identity_queries(fake_client, [])
    _identity_queries(fake_client, [])
    fake_client.post_responses.append([])
    with pytest.raises(LifecycleError, match="indeterminate response") as exc:
        create_order_from_quote(
            fake_client, QUOTE_ID, expected_account_id=ACCOUNT_ID, submit_if_absent=True
        )
    assert exc.value.failure_class == "deterministic"
    assert len(fake_client.posts) == 1


def test_run_order_checkpoints_intent_before_post_and_reads_created_order_back(
    fake_client, org_context, billable_account, term_product
):
    checkpoints = []
    _identity_queries(fake_client, [])
    _identity_queries(fake_client, _order())
    fake_client.post_responses.append([{
        "isSuccess": True,
        "outputValues": {"orderId": ORDER_ID, "orderNumber": "00000123"},
    }])
    manifest = Manifest(run_id="DEMO-ORDER-1", quote_id=QUOTE_ID,
                        order_conversion_submitted=False)
    result = run_order(
        _context(fake_client, org_context, billable_account, term_product, checkpoints.append),
        manifest,
    )
    assert checkpoints and checkpoints[0].order_conversion_submitted is True
    assert result.order_id == ORDER_ID
    assert result.reached_stage == "order_draft"
    assert len(fake_client.posts) == 1


def test_run_order_resumes_intent_by_reconciliation_only(
    fake_client, org_context, billable_account, term_product
):
    _identity_queries(fake_client, [])
    manifest = Manifest(run_id="DEMO-ORDER-1", quote_id=QUOTE_ID,
                        order_conversion_submitted=True)
    with pytest.raises(LifecycleError, match="refusing to resubmit"):
        run_order(_context(fake_client, org_context, billable_account, term_product), manifest)
    assert fake_client.posts == []


def test_legacy_clean_quote_manifest_can_make_first_conversion(
    fake_client, org_context, billable_account, term_product
):
    _identity_queries(fake_client, [])
    _identity_queries(fake_client, _order())
    fake_client.post_responses.append([{
        "isSuccess": True,
        "outputValues": {"orderId": ORDER_ID, "orderNumber": "00000123"},
    }])
    manifest = Manifest(run_id="DEMO-ORDER-1", quote_id=QUOTE_ID)
    result = run_order(_context(fake_client, org_context, billable_account, term_product), manifest)
    assert result.order_id == ORDER_ID
    assert result.order_conversion_submitted is True


def test_legacy_failed_manifest_only_reconciles(fake_client, org_context, billable_account, term_product):
    _identity_queries(fake_client, [])
    manifest = Manifest(run_id="DEMO-ORDER-1", quote_id=QUOTE_ID, error="unknown old failure")
    with pytest.raises(LifecycleError, match="refusing to resubmit"):
        run_order(_context(fake_client, org_context, billable_account, term_product), manifest)
    assert fake_client.posts == []


def test_cli_step_from_order_draft_uses_manifest_order_without_reconversion(
    monkeypatch, fake_client, org_context, billable_account, term_product, tmp_path
):
    """A resumed public step continues after the persisted Order, never creates
    another Opportunity or converts the Quote again.
    """
    from scripts.txn_data_harness.steps import StepContext

    account = _context(fake_client, org_context, billable_account, term_product).account
    manifest = Manifest(
        run_id="DEMO-ORDER-RESUME",
        kind="sales_txn_quote",
        account_id=account.id,
        account_name=account.name,
        quote_id=QUOTE_ID,
        order_id=ORDER_ID,
        order_number="00000123",
        reached_stage="order_draft",
    )
    step_ctx = StepContext(
        client=fake_client,
        org_context=org_context,
        run_id=manifest.run_id,
        account=account,
        lines=[],
        with_opportunity=False,
        poll_timeout=1,
    )
    monkeypatch.setattr(cli, "load_manifest", lambda _path: manifest)
    monkeypatch.setattr(cli, "save_problem", lambda _manifest: None)
    monkeypatch.setattr(cli.SfRestClient, "from_alias", lambda *_a, **_kw: fake_client)
    monkeypatch.setattr(cli, "_resolve_step_account", lambda *_a, **_kw: account)
    monkeypatch.setattr(cli, "discover", lambda *_a, **_kw: org_context)
    monkeypatch.setattr(cli, "_settlement_for_step", lambda *_a, **_kw: None)
    monkeypatch.setattr(cli, "_build_step_context", lambda *_a, **_kw: step_ctx)
    monkeypatch.setattr(cli, "write_manifest", lambda _manifest: None)
    monkeypatch.setattr(lifecycle, "set_shipping_address", lambda *_a, **_kw: None)
    monkeypatch.setattr(lifecycle, "count_order_items", lambda *_a, **_kw: 1)
    monkeypatch.setattr(lifecycle, "activate_order", lambda *_a, **_kw: None)
    monkeypatch.setattr(
        lifecycle, "poll_billing_schedules", lambda *_a, **_kw: ["44bSCHEDULE"]
    )
    monkeypatch.setattr(
        lifecycle, "poll_assets", lambda *_a, **_kw: AssetPollResult(["02iASSET"], "converged")
    )
    monkeypatch.setattr(
        lifecycle,
        "create_order_from_quote",
        lambda *_a, **_kw: pytest.fail("resume must not reconvert the Quote"),
    )
    monkeypatch.setattr(
        lifecycle,
        "create_opportunity",
        lambda *_a, **_kw: pytest.fail("resume must not recreate the Opportunity"),
    )
    args = type("Args", (), {
        "manifest": str(tmp_path / "manifest.json"),
        "target_org": "scratch",
        "api_version": None,
        "transport": "requests",
        "account": None,
        "product": None,
        "opportunity_stage": None,
        "to_stage": "order_activated",
        "with_opportunity": False,
        "application_level": None,
        "config": None,
    })()

    assert cli._cmd_step(args) == 0
    assert manifest.order_id == ORDER_ID
    assert manifest.reached_stage == "order_activated"
    assert manifest.billing_schedule_ids == ["44bSCHEDULE"]
