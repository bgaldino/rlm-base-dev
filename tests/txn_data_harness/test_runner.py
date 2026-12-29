"""Tests for Transaction Data Harness runner helpers."""

from __future__ import annotations

import random
from datetime import date

import pytest

from scripts.txn_data_harness.config import ConfigError, ProductOption, ScenarioSpec
from scripts.txn_data_harness.discovery import Account, PostalAddress
from scripts.txn_data_harness.handlers.sales_txn_quote import SalesTxnQuoteHandler
from scripts.txn_data_harness.lifecycle import LifecycleError
from scripts.txn_data_harness.models import (
    EndDateOverride,
    LineItem,
    Manifest,
    PlannedRow,
    ResolvedOption,
    ResolvedSpec,
    Term,
)
from scripts.txn_data_harness.runner import (
    _resolve_end_date,
    _resolve_term,
    draw_lines,
    draw_exact_lines,
    draw_start_date,
    effective_stage,
    remaining_steps,
    run_batch,
    stage_cap_reason,
    stage_sequence,
)


def _opt(**overrides) -> ProductOption:
    """Build a minimal ProductOption with quantity=(1,1) and overrides."""
    base = dict(sku=None, quantity=(1, 1), discount=None)
    base.update(overrides)
    return ProductOption(**base)


def _spec(count: int = 1, target_stage: str = "invoice_posted") -> ScenarioSpec:
    return ScenarioSpec(
        account="Infinitech",
        products=[],
        target_stage=target_stage,
        with_opportunity=False,
        opportunity_stage=None,
        count=count,
    )


def test_effective_stage_allows_quote_activation_when_prerequisites_exist(pipeline_account) -> None:
    assert effective_stage("invoice_posted", pipeline_account) == "invoice_posted"
    assert effective_stage("order_activated", pipeline_account) == "order_activated"
    assert effective_stage("quote_placed", pipeline_account) == "quote_placed"


def test_effective_stage_preserves_billable_target(billable_account) -> None:
    assert effective_stage("invoice_posted", billable_account) == "invoice_posted"


def test_no_profile_quote_can_reach_posted_with_contact_and_complete_addresses() -> None:
    address = PostalAddress("1 Main", "San Francisco", "CA", "94105", "US")
    account = Account(
        id="001A", name="Apex Dynamics", bill_to_contact_id="003A",
        billing_address=address, shipping_address=address,
    )
    assert account.is_billing_ready is False  # legacy name remains profile presence
    assert account.has_billing_profile is False
    assert account.activation_prerequisites_met is True
    assert effective_stage("invoice_posted", account) == "invoice_posted"
    with pytest.raises(ConfigError, match="requires a BillingAccount profile for settlement"):
        effective_stage("payment_applied", account)


def test_no_profile_quote_missing_address_is_capped_at_order_draft() -> None:
    account = Account(id="001A", name="Apex Dynamics", bill_to_contact_id="003A")
    assert effective_stage("invoice_posted", account) == "order_draft"


def test_no_profile_direct_order_with_prerequisites_can_reach_posted() -> None:
    account = Account(
        id="001A", name="Apex Dynamics", bill_to_contact_id="003A",
        billing_address=PostalAddress("1 Main", "San Francisco", "CA", "94105", "US"),
        shipping_address=PostalAddress("1 Main", "San Francisco", "CA", "94105", "US"),
    )
    assert effective_stage("invoice_posted", account, kind="sales_txn_order") == "invoice_posted"


def test_no_profile_direct_order_missing_address_stays_at_order_draft() -> None:
    account = Account(id="001A", name="Apex Dynamics", bill_to_contact_id="003A")
    assert effective_stage("order_activated", account, kind="sales_txn_order") == "order_draft"
    assert stage_cap_reason(
        "order_activated", account, kind="sales_txn_order", effective="order_draft"
    ) == "missing a complete billing address, a complete shipping address"


def test_stage_sequence_handles_opportunity_only() -> None:
    assert stage_sequence("opportunity_created", with_opportunity=False) == ["opportunity_created"]


def test_stage_sequence_can_prepend_opportunity() -> None:
    assert stage_sequence("order_draft", with_opportunity=True) == [
        "opportunity_created", "quote_placed", "order_draft",
    ]


def test_draw_start_date_picks_within_range(monkeypatch) -> None:
    monkeypatch.setattr("scripts.txn_data_harness.runner.random.randint", lambda _lo, _hi: 2)
    assert draw_start_date((date(2026, 1, 1), date(2026, 1, 5))) == date(2026, 1, 3)


def test_draw_lines_always_returns_at_least_one_line(monkeypatch, term_product) -> None:
    option = ResolvedOption(
        product=term_product,
        quantity=(2, 2),
        discount=(10, 10),
        period_boundary="Anniversary",
        billing_frequency="Monthly",
    )
    monkeypatch.setattr("scripts.txn_data_harness.runner.random.random", lambda: 0.99)
    monkeypatch.setattr("scripts.txn_data_harness.runner.random.choice", lambda items: items[0])
    lines = draw_lines([option])

    assert len(lines) == 1
    assert lines[0].quantity == 2
    assert lines[0].discount_percent == 10
    assert lines[0].period_boundary == "Anniversary"
    assert lines[0].billing_frequency == "Monthly"


def test_draw_lines_honors_explicit_count_bounds_and_keeps_declaration_order(term_product) -> None:
    options = [
        ResolvedOption(product=term_product, quantity=(1, 1), discount=None)
        for _ in range(3)
    ]

    lines = draw_lines(options, random.Random(2), min_lines=2, max_lines=2)

    assert len(lines) == 2
    assert [line.product for line in lines] == [term_product, term_product]


def test_draw_exact_lines_preserves_order_and_duplicate_options(term_product) -> None:
    first = ResolvedOption(product=term_product, quantity=(1, 1), discount=(10, 10))
    second = ResolvedOption(product=term_product, quantity=(3, 3), discount=(20, 20))
    lines = draw_exact_lines([first, second])
    assert [line.quantity for line in lines] == [1, 3]
    assert [line.discount_percent for line in lines] == [10, 20]


def test_draw_exact_lines_is_deterministic_with_supplied_rng(term_product) -> None:
    import random

    options = [ResolvedOption(product=term_product, quantity=(1, 8), discount=(0, 50))]
    first = draw_exact_lines(options, rng=random.Random(41))
    second = draw_exact_lines(options, rng=random.Random(41))
    assert [line.to_manifest_record() for line in first] == [
        line.to_manifest_record() for line in second
    ]


def test_run_batch_rejects_planned_row_count_before_dispatch() -> None:
    with pytest.raises(ConfigError, match="planned row count 1 does not match"):
        run_batch(None, None, [], concurrency=1, poll_timeout=0,
                  planned_rows=[PlannedRow(row_key="scenario-1-row-1", resolved=None)])


def test_remaining_steps_fresh_run_uses_full_sequence() -> None:
    assert remaining_steps(None, "order_draft", with_opportunity=False) == [
        "quote_placed", "order_draft",
    ]
    assert remaining_steps(None, "order_draft", with_opportunity=True) == [
        "opportunity_created", "quote_placed", "order_draft",
    ]


def test_remaining_steps_resumes_after_reached_stage() -> None:
    assert remaining_steps("quote_placed", "invoice_posted", with_opportunity=False) == [
        "order_draft", "order_activated", "usage_upload", "invoice_draft", "invoice_posted",
    ]


def test_remaining_steps_empty_when_already_at_target() -> None:
    assert remaining_steps("invoice_posted", "invoice_posted", with_opportunity=False) == []
    assert remaining_steps("invoice_draft", "order_draft", with_opportunity=False) == []


# ---------------------------------------------------------------------------
# Retry policy -- SalesTransactionBaseHandler.run
# ---------------------------------------------------------------------------
#
# These exercise the retry/backoff/classify loop on the base handler (the one
# every PST kind shares). They patch :func:`execute_step` so a fake can simulate
# step-level failure + checkpoint behavior without touching the lifecycle layer.
# The base handler translates public stages through STEP_GRAPH before calling
# ``execute_step``, so the recorded step names are the *internal* names
# (``order_from_quote`` for the public ``order_draft`` stage on the quote path).
#
# Phase 4 deleted ``runner.run_scenario`` -- the prior wrapper around this loop
# -- so these are the load-bearing retry-policy tests for the PST spine.

# Public stage -> internal step name on the quote path. Mirrors
# :attr:`SalesTxnQuoteHandler.STEP_GRAPH`. Kept here (instead of imported) so
# a future divergence is forced to surface in the test assertions, not as a
# silent translation.
_QUOTE_INTERNAL = {"order_draft": "order_from_quote"}


def _step_after(public_stage: str) -> str:
    """Internal step name produced by executing ``public_stage`` on the quote
    path. The fake ``execute_step`` advances the manifest's ``reached_stage``
    to the *public* name, which is what the resume math needs."""
    return _QUOTE_INTERNAL.get(public_stage, public_stage)


def _resolved_for(billable_account, term_product):
    return ResolvedSpec(
        spec=_spec(),
        account=billable_account,
        options=[ResolvedOption(product=term_product, quantity=(1, 1), discount=None)],
        effective_stage="invoice_posted",
    )


def _patch_base(monkeypatch, fake_execute_step):
    """Wire ``fake_execute_step`` into the base handler and silence checkpoint
    persistence so the retry-policy tests don't touch disk."""
    monkeypatch.setattr(
        "scripts.txn_data_harness.handlers.sales_transaction_base.execute_step",
        fake_execute_step,
    )
    monkeypatch.setattr(
        "scripts.txn_data_harness.handlers.sales_transaction_base.write_manifest",
        lambda *_a, **_kw: None,
    )


def test_handler_run_retries_transient_then_succeeds(
    monkeypatch, org_context, billable_account, term_product
) -> None:
    """A transient failure mid-chain retries from the last checkpointed stage
    and the second attempt succeeds. Mirrors the legacy ``run_scenario``
    transient-retry contract, now owned by the base handler."""
    calls: list[str] = []
    attempt = {"n": 0}

    def flaky(step, ctx, manifest):
        calls.append(step)
        # Fail on the first attempt's order_activated step, AFTER advancing
        # past quote_placed + order_draft so the manifest carries
        # reached_stage="order_draft" into retry.
        if step == "order_activated" and attempt["n"] == 0:
            attempt["n"] = 1
            manifest.reached_stage = "order_draft"
            raise LifecycleError("order_activated", "request timed out")
        manifest.reached_stage = {
            "quote_placed": "quote_placed",
            "order_from_quote": "order_draft",
            "order_activated": "order_activated",
            "usage_upload": "usage_upload",
            "invoice_draft": "invoice_draft",
            "invoice_posted": "invoice_posted",
        }[step]
        return manifest

    _patch_base(monkeypatch, flaky)
    sleeps: list[float] = []

    manifest = SalesTxnQuoteHandler().run(
        client=object(), ctx=org_context, run_id="R-1",
        resolved=_resolved_for(billable_account, term_product),
        poll_timeout=1, max_retries=2, sleep=sleeps.append,
    )

    # Attempt 1 ran through order_activated and failed; attempt 2 resumed
    # from order_activated.
    assert calls == [
        # attempt 1
        "quote_placed", "order_from_quote", "order_activated",
        # attempt 2 (resumes after the order_draft checkpoint)
        "order_activated", "usage_upload", "invoice_draft", "invoice_posted",
    ]
    assert manifest.attempts == 2
    assert manifest.error is None
    assert manifest.failure_class is None
    assert manifest.reached_stage == "invoice_posted"
    assert len(sleeps) == 1  # one backoff between the two attempts


def test_handler_run_retries_activate_after_partial_activate_failure(
    monkeypatch, org_context, billable_account, term_product
) -> None:
    """``run_activate`` leaves the durable barrier at ``order_draft`` when a
    derived activation poll (BillingSchedule / asset) fails, so the retry
    must rerun ``order_activated`` -- not skip ahead to usage. This pins
    the resume-after-partial-activate behavior on the handler."""
    calls: list[str] = []
    attempt = {"n": 0}

    def flaky(step, ctx, manifest):
        calls.append(step)
        if step == "order_activated" and attempt["n"] == 0:
            attempt["n"] = 1
            manifest.reached_stage = "order_draft"
            raise LifecycleError("billing_schedule", "request timed out")
        manifest.reached_stage = {
            "quote_placed": "quote_placed",
            "order_from_quote": "order_draft",
            "order_activated": "order_activated",
            "usage_upload": "usage_upload",
            "invoice_draft": "invoice_draft",
            "invoice_posted": "invoice_posted",
        }[step]
        return manifest

    _patch_base(monkeypatch, flaky)
    sleeps: list[float] = []

    manifest = SalesTxnQuoteHandler().run(
        client=object(), ctx=org_context, run_id="R-1",
        resolved=_resolved_for(billable_account, term_product),
        poll_timeout=1, max_retries=2, sleep=sleeps.append,
    )

    assert calls == [
        "quote_placed", "order_from_quote", "order_activated",
        "order_activated", "usage_upload", "invoice_draft", "invoice_posted",
    ]
    assert manifest.error is None
    assert manifest.reached_stage == "invoice_posted"


def test_handler_run_retries_post_after_partial_post_failure(
    monkeypatch, org_context, billable_account, term_product
) -> None:
    """``invoice_draft`` is complete (invoice id observed), but posting did
    not reach its durable barrier; retry must rerun only ``invoice_posted``."""
    calls: list[str] = []
    attempt = {"n": 0}

    def flaky(step, ctx, manifest):
        calls.append(step)
        if step == "invoice_posted" and attempt["n"] == 0:
            attempt["n"] = 1
            manifest.reached_stage = "invoice_draft"
            manifest.invoice_id = "3ttINVOICE"
            raise LifecycleError("invoice_posted", "request timed out")
        manifest.reached_stage = {
            "quote_placed": "quote_placed",
            "order_from_quote": "order_draft",
            "order_activated": "order_activated",
            "usage_upload": "usage_upload",
            "invoice_draft": "invoice_draft",
            "invoice_posted": "invoice_posted",
        }[step]
        return manifest

    _patch_base(monkeypatch, flaky)
    sleeps: list[float] = []

    manifest = SalesTxnQuoteHandler().run(
        client=object(), ctx=org_context, run_id="R-1",
        resolved=_resolved_for(billable_account, term_product),
        poll_timeout=1, max_retries=2, sleep=sleeps.append,
    )

    assert calls == [
        "quote_placed", "order_from_quote", "order_activated",
        "usage_upload", "invoice_draft", "invoice_posted",
        # retry: only invoice_posted
        "invoice_posted",
    ]
    assert manifest.error is None
    assert manifest.reached_stage == "invoice_posted"


def test_handler_run_does_not_retry_deterministic(
    monkeypatch, org_context, billable_account, term_product
) -> None:
    """A deterministic precondition failure (e.g. missing required field)
    fails fast and is never retried -- regardless of how many retries
    are budgeted."""
    calls: list[str] = []

    def failing(step, ctx, manifest):
        calls.append(step)
        raise LifecycleError(
            "order_draft", "quote_id is required before order_draft"
        )

    _patch_base(monkeypatch, failing)
    sleeps: list[float] = []

    manifest = SalesTxnQuoteHandler().run(
        client=object(), ctx=org_context, run_id="R-1",
        resolved=_resolved_for(billable_account, term_product),
        poll_timeout=1, max_retries=2, sleep=sleeps.append,
    )

    assert len(calls) == 1  # failed fast on the very first step, no retry
    assert manifest.attempts == 1
    assert manifest.failure_class == "deterministic"
    assert "is required before" in manifest.error
    assert sleeps == []


def test_handler_run_exhausts_retry_budget(
    monkeypatch, org_context, billable_account, term_product
) -> None:
    """When every attempt hits a transient failure, the handler stops after
    1 + max_retries attempts and the manifest records the final transient
    failure with its attempt count."""

    def always_transient(step, ctx, manifest):
        raise LifecycleError("order_activated", "request timed out")

    _patch_base(monkeypatch, always_transient)
    sleeps: list[float] = []

    manifest = SalesTxnQuoteHandler().run(
        client=object(), ctx=org_context, run_id="R-1",
        resolved=_resolved_for(billable_account, term_product),
        poll_timeout=1, max_retries=2, sleep=sleeps.append,
    )

    # 1 initial + 2 retries = 3 attempts, 2 backoffs.
    assert manifest.attempts == 3
    assert manifest.failure_class == "transient"
    assert manifest.error is not None
    assert len(sleeps) == 2


def test_run_batch_emits_start_and_completion_callbacks(
    monkeypatch, billable_account, term_product
) -> None:
    resolved = ResolvedSpec(
        spec=_spec(count=2),
        account=billable_account,
        options=[ResolvedOption(product=term_product, quantity=(1, 1), discount=None)],
        effective_stage="invoice_posted",
    )
    started = []
    completed = []

    def fake_handler_run(self, **kwargs):
        # ``run_batch`` dispatches through ``SCENARIO_HANDLERS[kind].run``;
        # the retry/dispatch loop lives on the base handler. Patch the
        # handler method directly to keep this test focused on batching
        # callbacks rather than re-exercising the retry policy.
        return Manifest(run_id=kwargs["run_id"], reached_stage="invoice_posted")

    from scripts.txn_data_harness.handlers.sales_txn_quote import (
        SalesTxnQuoteHandler,
    )
    monkeypatch.setattr(SalesTxnQuoteHandler, "run", fake_handler_run)

    result = run_batch(
        client=object(),
        ctx=object(),
        resolved=[resolved],
        concurrency=5,
        poll_timeout=1,
        on_start=lambda base, total, workers: started.append((base, total, workers)),
        on_complete=lambda done, total, manifest, _path: completed.append(
            (done, total, manifest.run_id)
        ),
    )

    assert result.total == 2
    assert result.failures == 0
    assert started[0][1:] == (2, 2)
    assert [item[0] for item in completed] == [1, 2]


def test_run_batch_forwards_planned_row_key_and_fixed_lines(
    monkeypatch, billable_account, term_product
) -> None:
    resolved = ResolvedSpec(
        spec=_spec(count=1), account=billable_account,
        options=[ResolvedOption(product=term_product, quantity=(1, 1), discount=None)],
        effective_stage="invoice_posted",
    )
    planned_line = LineItem(product=term_product, quantity=4)
    planned = PlannedRow(
        row_key="scenario-1-row-1", resolved=resolved,
        lines=[planned_line], start_date=date(2026, 4, 2),
    )
    observed = []

    def fake_handler_run(self, **kwargs):
        observed.append(kwargs)
        return Manifest(run_id=kwargs["run_id"])

    monkeypatch.setattr(SalesTxnQuoteHandler, "run", fake_handler_run)
    run_batch(object(), object(), [resolved], concurrency=1, poll_timeout=1,
              planned_rows=[planned])
    assert observed[0]["planned_row_key"] == "scenario-1-row-1"
    assert observed[0]["lines"] == [planned_line]
    assert observed[0]["start_date"] == date(2026, 4, 2)


# ---------------------------------------------------------------------------
# _resolve_term -- fallback chain and unit-vs-PSM consistency
# ---------------------------------------------------------------------------


class TestResolveTerm:
    """The 4-step fallback chain + unit consistency rule from runner._resolve_term.

    Order: line override -> scenario default -> product.default_term ->
    Term(12, "Months"). Bare-int config promotes ``unit`` from the resolved
    PSM; explicit unit must equal the PSM unit (no implicit PBE switching).
    """

    def test_line_override_beats_scenario_and_psm_default(self, annual_term_product):
        spec = ScenarioSpec(
            account=None, products=[], target_stage="invoice_posted",
            with_opportunity=False, opportunity_stage=None, count=1,
            term=Term(2, "Annual"),
        )
        opt = _opt(term=Term(3, "Annual"))
        assert _resolve_term(opt, spec, annual_term_product) == Term(3, "Annual")

    def test_scenario_default_falls_through_when_no_line_override(self, annual_term_product):
        spec = ScenarioSpec(
            account=None, products=[], target_stage="invoice_posted",
            with_opportunity=False, opportunity_stage=None, count=1,
            term=Term(2, "Annual"),
        )
        assert _resolve_term(_opt(), spec, annual_term_product) == Term(2, "Annual")

    def test_psm_default_when_no_config_term(self, annual_term_product):
        spec = ScenarioSpec(
            account=None, products=[], target_stage="invoice_posted",
            with_opportunity=False, opportunity_stage=None, count=1,
        )
        # annual_term_product carries pricing_term=1, pricing_term_unit="Annual".
        assert _resolve_term(_opt(), spec, annual_term_product) == Term(1, "Annual")

    def test_hardcoded_default_when_psm_has_no_term(self, term_product):
        # Strip the PSM's declared term so neither config nor product has one.
        from dataclasses import replace
        bare = replace(term_product, pricing_term=None, pricing_term_unit=None)
        spec = ScenarioSpec(
            account=None, products=[], target_stage="invoice_posted",
            with_opportunity=False, opportunity_stage=None, count=1,
        )
        assert _resolve_term(_opt(), spec, bare) == Term(12, "Months")

    def test_bare_int_promotes_unit_from_psm(self, quarterly_term_product):
        """``term: 4`` on a Quarterly SOM resolves to ``Term(4, "Quarterly")``."""
        spec = ScenarioSpec(
            account=None, products=[], target_stage="invoice_posted",
            with_opportunity=False, opportunity_stage=None, count=1,
        )
        opt = _opt(term=Term(4, None))
        assert _resolve_term(opt, spec, quarterly_term_product) == Term(4, "Quarterly")

    def test_bare_int_with_missing_psm_unit_raises(self, term_product):
        """Bare-int term + PSM missing ``PricingTermUnit`` must fail loud.

        A silent ``Months`` fallback would write the wrong SubscriptionTermUnit
        on a non-monthly PSM and the platform validation error would point
        miles from the cause. Force the author to pin the unit explicitly.
        """
        from dataclasses import replace
        bare = replace(term_product, pricing_term_unit=None)
        spec = ScenarioSpec(
            account=None, products=[], target_stage="invoice_posted",
            with_opportunity=False, opportunity_stage=None, count=1,
        )
        opt = _opt(term=Term(4, None))
        with pytest.raises(ConfigError, match="PricingTermUnit"):
            _resolve_term(opt, spec, bare)

    def test_explicit_matching_unit_passes(self, quarterly_term_product):
        spec = ScenarioSpec(
            account=None, products=[], target_stage="invoice_posted",
            with_opportunity=False, opportunity_stage=None, count=1,
        )
        opt = _opt(term=Term(4, "Quarterly"))
        assert _resolve_term(opt, spec, quarterly_term_product) == Term(4, "Quarterly")

    def test_explicit_unit_mismatch_raises(self, quarterly_term_product):
        """Quarterly PSM + ``unit: Annual`` is incoherent: the line is bound to
        a PBE whose SOM is Quarterly; sending Annual would silently desynchronize
        the line cadence from the billing engine. Author must pin a matching
        ``selling_model:`` explicitly.
        """
        spec = ScenarioSpec(
            account=None, products=[], target_stage="invoice_posted",
            with_opportunity=False, opportunity_stage=None, count=1,
        )
        opt = _opt(term=Term(1, "Annual"))
        with pytest.raises(ConfigError, match="PricingTermUnit"):
            _resolve_term(opt, spec, quarterly_term_product)

    def test_evergreen_with_term_raises(self, evergreen_product):
        """Evergreen lines must reject any term config -- EndDate (and now
        SubscriptionTerm) are rejected by createOrderFromQuote."""
        spec = ScenarioSpec(
            account=None, products=[], target_stage="invoice_posted",
            with_opportunity=False, opportunity_stage=None, count=1,
        )
        opt = _opt(term=Term(12, "Months"))
        with pytest.raises(ConfigError, match="Evergreen"):
            _resolve_term(opt, spec, evergreen_product)

    def test_evergreen_without_term_returns_none(self, evergreen_product):
        spec = ScenarioSpec(
            account=None, products=[], target_stage="invoice_posted",
            with_opportunity=False, opportunity_stage=None, count=1,
        )
        assert _resolve_term(_opt(), spec, evergreen_product) is None

    def test_end_date_without_term_raises(self, annual_term_product):
        """``end_date`` without any term cadence (line / scenario / PSM)
        would silently fall through to ``Term(12, "Months")``; surface it
        as ConfigError instead so the author has to be explicit.
        """
        from dataclasses import replace
        # Strip the PSM's term so neither config nor product carries one.
        bare = replace(annual_term_product, pricing_term=None, pricing_term_unit=None)
        spec = ScenarioSpec(
            account=None, products=[], target_stage="invoice_posted",
            with_opportunity=False, opportunity_stage=None, count=1,
        )
        opt = _opt(end_date=EndDateOverride(months=12))
        with pytest.raises(ConfigError, match="end_date requires an accompanying term"):
            _resolve_term(opt, spec, bare)


# ---------------------------------------------------------------------------
# _resolve_end_date -- line wins over scenario; TermDefined-only
# ---------------------------------------------------------------------------


class TestResolveEndDate:
    """``end_date`` override resolution: line beats scenario; rejected on
    non-TermDefined products at resolve time so the lifecycle never has to
    deal with an incoherent override.
    """

    def test_line_override_beats_scenario(self, annual_term_product):
        spec = ScenarioSpec(
            account=None, products=[], target_stage="invoice_posted",
            with_opportunity=False, opportunity_stage=None, count=1,
            end_date=EndDateOverride(absolute=date(2027, 1, 14)),
        )
        opt = _opt(end_date=EndDateOverride(absolute=date(2028, 12, 31)))
        out = _resolve_end_date(opt, spec, annual_term_product)
        assert out is not None
        assert out.absolute == date(2028, 12, 31)

    def test_scenario_default_falls_through(self, annual_term_product):
        spec = ScenarioSpec(
            account=None, products=[], target_stage="invoice_posted",
            with_opportunity=False, opportunity_stage=None, count=1,
            end_date=EndDateOverride(absolute=date(2027, 1, 14)),
        )
        out = _resolve_end_date(_opt(), spec, annual_term_product)
        assert out is not None
        assert out.absolute == date(2027, 1, 14)

    def test_none_when_neither_set(self, annual_term_product):
        spec = ScenarioSpec(
            account=None, products=[], target_stage="invoice_posted",
            with_opportunity=False, opportunity_stage=None, count=1,
        )
        assert _resolve_end_date(_opt(), spec, annual_term_product) is None

    def test_evergreen_with_end_date_raises(self, evergreen_product):
        spec = ScenarioSpec(
            account=None, products=[], target_stage="invoice_posted",
            with_opportunity=False, opportunity_stage=None, count=1,
        )
        opt = _opt(end_date=EndDateOverride(months=12))
        with pytest.raises(ConfigError, match="Evergreen"):
            _resolve_end_date(opt, spec, evergreen_product)


# ---------------------------------------------------------------------------
# LineItem manifest round-trip carries end_date
# ---------------------------------------------------------------------------


def test_line_item_manifest_round_trip_preserves_end_date(term_product) -> None:
    """``cli step`` resume reads LineItems back from the manifest; the
    end_date override must survive the round-trip so a resumed place picks
    the same EndDate.
    """
    line = LineItem(
        product=term_product,
        quantity=2,
        discount_percent=10.0,
        term=Term(12, "Months"),
        end_date=EndDateOverride(absolute=date(2027, 1, 14)),
    )
    record = line.to_manifest_record()
    assert record["end_date"] == {"absolute": "2027-01-14"}

    restored = LineItem.from_manifest_record(record, term_product)
    assert restored.end_date == EndDateOverride(absolute=date(2027, 1, 14))


def test_line_item_manifest_round_trip_preserves_months_offset(term_product) -> None:
    line = LineItem(
        product=term_product,
        quantity=1,
        term=Term(12, "Months"),
        end_date=EndDateOverride(months=12),
    )
    record = line.to_manifest_record()
    assert record["end_date"] == {"months": 12}

    restored = LineItem.from_manifest_record(record, term_product)
    assert restored.end_date == EndDateOverride(months=12)


def test_line_item_manifest_round_trip_omits_end_date_when_unset(term_product) -> None:
    line = LineItem(product=term_product, quantity=1, term=Term(12, "Months"))
    record = line.to_manifest_record()
    assert "end_date" not in record

    restored = LineItem.from_manifest_record(record, term_product)
    assert restored.end_date is None
