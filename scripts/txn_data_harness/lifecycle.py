"""The transaction lifecycle, transcribed from the live-verified contracts.

Each function isolates one lifecycle step behind a single call so the rest of
the tool is endpoint/shape-agnostic. Bodies, response shapes, ordering hazards,
and async behavior are exactly as locked in ``scripts/txn_data_harness/CONTRACTS.md``
(verified against a Revenue Cloud R262 scratch org, API v67.0). When changing
anything here, re-verify against the org and update CONTRACTS.md in the same
change.

Step ordering (hard barriers -- see CONTRACTS.md "Timing & Sequencing"):

    (opportunity) -> place(quote) -> create_order -> set_shipping_address
        -> activate_order -> [activation auto-generates BillingSchedule + Asset]

``set_shipping_address`` is MANDATORY before ``activate_order``:
createOrderFromQuote does not copy the account's shipping address, and
activation hard-fails FAILED_ACTIVATION without it.
"""

from __future__ import annotations

import logging
import random
import re
import threading
import time
from datetime import date, datetime, timedelta, timezone
from typing import Any, Callable, NamedTuple, Optional

from .auth import SfRestClient
from .discovery import Account, PostalAddress, Product, _sql_escape
from .models import LineItem, ResolvedInvoiceLine, ResolvedInvoiceOverrides
from .term import Term

log = logging.getLogger("txn_data_harness.lifecycle")

# Poll cadence for async/derived records (asset, billing schedule).
_POLL_INTERVAL = 5  # seconds between poll ticks

_BILLING_SCHEDULE_SUCCESS = {"ReadyForInvoicing", "CompletelyBilled"}

_VALID_CATEGORY_ENUMS = frozenset({
    "Initial Sale", "Amendment", "Renewal", "Cancellation",
})


class AssetPollResult(NamedTuple):
    """Return type for :func:`poll_assets` — carries both IDs and convergence status."""

    asset_ids: list[str]
    status: str  # "converged" | "timeout_empty" | "timeout_partial"


class LifecycleError(RuntimeError):
    """A lifecycle step failed in a way the run should surface, not swallow.

    ``failure_class`` pins the retry classification (see
    ``failure.classify_exception``) when the message text must not decide it:
    ``"deterministic"`` for a failure a scenario retry must never replay, such
    as a credit POST whose outcome is unknown.
    """

    def __init__(
        self,
        step: str,
        detail: str,
        record_id: Optional[str] = None,
        failure_class: Optional[str] = None,
    ):
        self.step = step
        self.detail = detail
        self.record_id = record_id
        self.failure_class = failure_class
        super().__init__(f"[{step}] {detail}" + (f" (id={record_id})" if record_id else ""))



class SettlementError(LifecycleError):
    """A credit/payment settlement failure with a pinned retry class.

    ``failure_class`` defaults to ``deterministic``; it is pinned
    ``transient`` where a retry is safe and may succeed: a retryable 4xx
    (420/429 or a retryable ``errorCode``; nothing was created), a 5xx or
    timeout outside a write (``settlement_failure_class``), or an application
    level whose read failed transiently. Pinned either way, so the message
    text never decides: settlement messages embed run and record ids whose
    digits (``...T150342Z`` holds "503") would match ``failure.py``'s
    transient patterns. A write whose outcome is unknown is never transient.
    """

    def __init__(
        self,
        step: str,
        detail: str,
        record_id: Optional[str] = None,
        failure_class: Optional[str] = "deterministic",
    ):
        super().__init__(step, detail, record_id, failure_class)

def _iso_today() -> str:
    return date.today().isoformat()


def _iso_days(days: int) -> str:
    return (date.today() + timedelta(days=days)).isoformat()


def _sobject_path(client: SfRestClient, obj: str, record_id: str = "") -> str:
    base = f"/services/data/v{client.api_version}/sobjects/{obj}"
    return f"{base}/{record_id}" if record_id else base


# ---------------------------------------------------------------------------
# Step 1 -- Opportunity (optional head). Synchronous standard sObject create.
# ---------------------------------------------------------------------------
def create_opportunity(
    client: SfRestClient,
    account: Account,
    stage_name: str,
    run_id: str,
    close_date: Optional[date] = None,
) -> str:
    # Callers with a frozen plan pass its concrete date. The optional fallback
    # preserves the historical +30-day behavior for legacy direct callers.
    resolved_close_date = close_date or (date.today() + timedelta(days=30))
    body = {
        "Name": f"{run_id} Opportunity",
        "AccountId": account.id,
        "StageName": stage_name,
        "CloseDate": resolved_close_date.isoformat(),
        "Description": run_id,
    }
    if account.currency_iso_code:
        body["CurrencyIsoCode"] = account.currency_iso_code
    result = client.post(_sobject_path(client, "Opportunity"), body)
    if not result or not result.get("success"):
        raise LifecycleError("opportunity", f"create failed: {result}")
    opp_id = result["id"]
    log.info("opportunity %s created", opp_id)
    return opp_id


# ---------------------------------------------------------------------------
# Step 2 -- Quote via Place Sales Transaction (PST). Synchronous (no polling).
# ---------------------------------------------------------------------------
class BundleLink(NamedTuple):
    """One parent-child pair of a saved bundle composition.

    ``parent`` and ``child`` index into the ``lines`` passed to
    :func:`place_sales_transaction`; the other fields come from the
    ``ProductRelatedComponent`` row that joins the two products.
    """

    parent: int
    child: int
    component_id: str  # ProductRelatedComponent.Id
    relationship_type_id: str  # ProductRelatedComponent.ProductRelationshipTypeId
    # AssociatedQuoteLinePricing, required on the relationship: IncludedInBundlePrice
    # or NotIncludedInBundlePrice, from the component's DoesBundlePriceIncludeChild.
    pricing: str


def resolve_bundle_links(client: SfRestClient, lines: list[LineItem]) -> list[BundleLink]:
    """Link ``lines[0]`` (the bundle root) to every later line.

    Reads the root's ``ProductRelatedComponent`` rows; each later line must be
    one of the root's child products. A relationship's pricing follows the
    component's ``DoesBundlePriceIncludeChild``. Needs the root and at least one
    child: a root alone is a plain bundle line, placed without ``bundle_links``.
    """
    if len(lines) < 2:
        raise LifecycleError("quote", "a saved composition needs the root and at least one child line")
    root = lines[0].product.id
    rows = client.query(
        "SELECT Id, ChildProductId, ProductRelationshipTypeId, DoesBundlePriceIncludeChild "
        "FROM ProductRelatedComponent "
        f"WHERE ParentProductId = '{_sql_escape(root)}' AND ChildProductId != null"
    )
    by_child = {r["ChildProductId"]: r for r in rows}
    links = []
    for i, line in enumerate(lines[1:], start=1):
        row = by_child.get(line.product.id)
        if row is None:
            raise LifecycleError(
                "quote", f"{line.product.sku or line.product.name} is not a component of the root"
            )
        pricing = ("IncludedInBundlePrice" if row["DoesBundlePriceIncludeChild"]
                   else "NotIncludedInBundlePrice")
        links.append(BundleLink(0, i, row["Id"], row["ProductRelationshipTypeId"], pricing))
    return links


def place_sales_transaction(
    client: SfRestClient,
    account: Account,
    lines: list[LineItem],
    pricebook_id: str,
    run_id: str,
    opportunity_id: Optional[str] = None,
    start_date: Optional[date] = None,
    bundle_links: Optional[list[BundleLink]] = None,
) -> str:
    """Place a quote with one or more lines. Returns the Quote id.

    ``bundle_links`` places a bundle with a saved composition in the same call:
    one ``QuoteLineRelationship`` per parent-child pair, with configuration
    ``Skip`` so the configurator neither adds nor removes components. Build the links with
    :func:`resolve_bundle_links`.

    Each :class:`LineItem` becomes a QuoteLineItem in the place graph, so a
    scenario can place a **multi-line** quote (one referenceId per line). A
    line's ``discount_percent`` (0..100), when given, sets its ``Discount``
    (a standard percent field, createable). PST runs with ``pricingPref:
    "System"``, so the pricing engine *consumes* the discount and reflects it in
    the derived net prices, which flow through to the posted invoice. Verified
    live (CONTRACTS.md "Line discounts"): a 25% input drove QuoteLineItem
    ``NetUnitPrice`` to 337.50 (= 450 x 0.75) and the Posted Invoice
    ``TotalAmount`` to the discounted figure. NOTE: the engine does not
    round-trip the input onto ``QuoteLineItem.Discount`` -- that field reads back
    ``0`` post-place; the discount lives in the net prices, not that column.

    Gotchas locked in CONTRACTS.md:
      * use QuoteAccountId (AccountId is not writable on the graph record)
      * do NOT send ProductSellingModelId on the line (FLS error -- verified
        unwritable even as admin; the engine resolves the model from the PBE)
      * EndDate is selling-model-dependent (set by ``product.needs_end_date``):
        TermDefined REQUIRES it (else END_DATE_MISSING); Evergreen and OneTime
        REJECT it at createOrderFromQuote ("can't specify EndDate for
        evergreen/one-time order products"). StartDate is safe for all.
      * PST commits the Quote header even on isSuccess:false -> caller records
        the returned id for cleanup regardless.

    Term handling is per-line (see ``LineItem.term``). For TermDefined
    products the harness writes the author-input fields ``SubscriptionTerm`` +
    ``SubscriptionTermUnit`` -- the platform derives ``EndDate`` from
    ``StartDate`` + those two fields (live-verified on a 262
    scratch org: input SubscriptionTerm=1 Annual + StartDate=2026-01-15
    read back as EndDate=2027-01-14, platform's inclusive ``start + term - 1
    day`` convention). The same input also drives platform recalculation of the
    auto-calc fields ``PricingTerm`` / ``PricingTermCount``; the harness writes
    neither.

    When ``line.end_date`` is set, the harness ALSO writes an explicit
    ``EndDate`` (resolved against the line's StartDate). The platform honors
    the override and prorates ``PricingTermCount`` against the actual span,
    e.g. an explicit Jan 15 -> Jan 15 next year (366 days) yields
    ``PricingTermCount = 366/365 = 1.0027`` instead of the derived 1.0. Used
    for co-terming a multi-line quote to a single calendar anchor.

    ``start_date`` (default today) sets every line's ``StartDate``; the
    platform anchors the TermDefined ``EndDate`` off it. Pass a
    per-transaction date to spread quotes over time.
    """
    if not lines:
        raise LifecycleError("quote", "no lines to place")
    start_iso = (start_date or date.today()).isoformat()
    quote_record: dict[str, Any] = {
        "attributes": {"method": "POST", "type": "Quote"},
        "Name": f"{run_id} Quote",
        "QuoteAccountId": account.id,
        "Pricebook2Id": pricebook_id,
        "Description": run_id,
    }
    if account.currency_iso_code:
        quote_record["CurrencyIsoCode"] = account.currency_iso_code
    if opportunity_id:
        quote_record["OpportunityId"] = opportunity_id

    records: list[dict[str, Any]] = [{"referenceId": "refQuote", "record": quote_record}]
    for i, line in enumerate(lines):
        line_record: dict[str, Any] = {
            "attributes": {"method": "POST", "type": "QuoteLineItem"},
            "QuoteId": "@{refQuote.id}",
            "Product2Id": line.product.id,
            "PricebookEntryId": line.product.pricebook_entry_id,
            "Quantity": str(line.quantity),
            "StartDate": start_iso,
        }
        # Only term-defined products take a term / EndDate. The runner is
        # responsible for ensuring TermDefined lines arrive with a Term and
        # non-TermDefined lines arrive with ``term is None``.
        if line.product.needs_end_date:
            if line.term is None:
                raise LifecycleError(
                    "quote",
                    f"TermDefined product '{line.product.sku}' has no resolved "
                    f"term; runner must populate LineItem.term",
                )
            line_record["SubscriptionTerm"] = line.term.count
            line_record["SubscriptionTermUnit"] = line.term.unit
            # Opt-in EndDate override: when set, the platform honors the
            # explicit date and prorates PricingTermCount against the
            # actual span (e.g. 366/365 == 1.0027 for a Jan 15 -> Jan 15
            # next year input). Without an override the platform derives
            # EndDate from StartDate + SubscriptionTerm (Branch A).
            if line.end_date is not None:
                if line.resolved_end_date:
                    line_record["EndDate"] = line.resolved_end_date
                else:
                    line_start = start_date or date.today()
                    iso = line.end_date.resolve(line_start).isoformat()
                    line_record["EndDate"] = iso
                    line.resolved_end_date = iso
        if line.discount_percent is not None:
            line_record["Discount"] = line.discount_percent
        # Products with a proration policy require these at place time; not
        # derivable from the selling model, so they come from config per product.
        if line.period_boundary is not None:
            line_record["PeriodBoundary"] = line.period_boundary
        if line.billing_frequency is not None:
            line_record["BillingFrequency"] = line.billing_frequency
        records.append({"referenceId": f"refQuoteLine{i}", "record": line_record})
    for j, link in enumerate(bundle_links or []):
        records.append({"referenceId": f"refQuoteLineRel{j}", "record": {
            "attributes": {"method": "POST", "type": "QuoteLineRelationship"},
            "MainQuoteLineId": f"@{{refQuoteLine{link.parent}.id}}",
            "AssociatedQuoteLineId": f"@{{refQuoteLine{link.child}.id}}",
            "ProductRelatedComponentId": link.component_id,
            "ProductRelationshipTypeId": link.relationship_type_id,
            "AssociatedQuoteLinePricing": link.pricing,
        }})

    body = {
        "pricingPref": "System",
        "taxPref": "Skip",
        "graph": {"graphId": "createQuote", "records": records},
    }
    if bundle_links:
        body["configurationPref"] = {"configurationMethod": "Skip"}
    result = client.post(
        f"/services/data/v{client.api_version}/connect/rev/sales-transaction/actions/place",
        body,
    )
    quote_id = result.get("salesTransactionId") if isinstance(result, dict) else None
    if not result or not result.get("isSuccess"):
        errs = result.get("errorResponse") if isinstance(result, dict) else result
        raise LifecycleError("quote", f"PST place failed: {errs}", record_id=quote_id)
    summary = ", ".join(
        f"{l.product.sku} x{l.quantity}"
        + (f" @{l.discount_percent}%off" if l.discount_percent is not None else "")
        + (
            f" term={l.term.count}{l.term.unit}"
            if l.term is not None
            else ""
        )
        for l in lines
    )
    log.info("quote %s placed (%d line(s): %s)", quote_id, len(lines), summary)
    return quote_id


# ---------------------------------------------------------------------------
# Step 2 (direct-Order variant) -- Place Sales Transaction with Order graph.
# Synchronous; mirrors place_sales_transaction shape with three swaps:
#   1) graph root is Order (writable AccountId), not Quote (QuoteAccountId).
#   2) graph includes one OrderAction(Type=Add) whose id is referenced from
#      every OrderItem -- without it the assetization pipeline never engages.
#   3) line objects are OrderItem: ServiceDate (not StartDate), and the
#      selling-model unit is inherited from the PBE (no SubscriptionTermUnit).
# See docs/contracts-sales-txn-order.md for the live-verified contract.
# ---------------------------------------------------------------------------
def place_order_transaction(
    client: SfRestClient,
    account: Account,
    lines: list[LineItem],
    pricebook_id: str,
    run_id: str,
    start_date: Optional[date] = None,
) -> tuple[str, Optional[str]]:
    """Place an Order via PST with the Order/OrderAction/OrderItem graph.

    Returns ``(order_id, order_number)``. The PST response carries only the
    Order id (``salesTransactionId``); ``OrderNumber`` is read back from the
    persisted Order row.

    Gotchas locked in docs/contracts-sales-txn-order.md (live-verified on
    a 262 scratch org):

      * ``Order.AccountId`` is writable directly (unlike Quote, which uses
        ``QuoteAccountId``).
      * ``Order.OpportunityId`` does NOT exist on the Revenue Cloud
        Order sobject in R262 -- describe carries no Opportunity field at
        all. The direct-Order PST graph CANNOT link an Order to an
        Opportunity at place time; passing the field returns
        ``INVALID_FIELD`` ("No such column 'OpportunityId' on sobject of
        type Order"). DIVERGES from the quote path, where
        ``Quote.OpportunityId`` is writable. (Live-verified 2026-06-25.)
      * ``OrderItem.ServiceDate`` -- the field does not have ``StartDate``.
      * ``OrderItem.SubscriptionTerm`` only -- ``SubscriptionTermUnit`` does
        not exist; the unit is inherited from the PBE-bound
        ``ProductSellingModel``. ``EndDate`` is auto-derived from
        ``ServiceDate + SubscriptionTerm`` (inclusive start+term-1 day, same
        as the quote-path's QuoteLineItem rule).
      * ``OrderAction(Type=Add)`` MUST be included. Without it the
        assetization pipeline cannot consume the Order (verified on
        PROBE-ACT). The harness also sets ``OrderActionId`` on every
        OrderItem, though on 264 lines without it are linked automatically.
      * ``OrderItem.Discount`` (percent) round-trips on readback -- DIVERGES
        from ``QuoteLineItem.Discount`` which reads back 0.
      * PST commits the Order header even when ``isSuccess:false`` for
        pricing-engine failures (same orphan rule as Quote); parse-time
        failures (``INVALID_FIELD`` etc) return ``salesTransactionId=""``
        and commit nothing.

    The caller MUST follow this call with :func:`create_app_usage_assignment`
    before :func:`activate_order`; without that row activation is a silent
    no-op (no BillingSchedule, no Asset, no AsyncOperationTracker). See
    :func:`create_app_usage_assignment` for the rationale.
    """
    if not lines:
        raise LifecycleError("order", "no lines to place")
    start_iso = (start_date or date.today()).isoformat()
    order_record: dict[str, Any] = {
        "attributes": {"method": "POST", "type": "Order"},
        "Name": f"{run_id} Order",
        "AccountId": account.id,
        "Pricebook2Id": pricebook_id,
        "EffectiveDate": start_iso,
        "Status": "Draft",
        "Description": run_id,
    }
    if account.currency_iso_code:
        order_record["CurrencyIsoCode"] = account.currency_iso_code
    # NOTE: Order has no OpportunityId field on R262 (verified via describe
    # against a 262 scratch org on 2026-06-25). The quote path links via
    # Quote.OpportunityId; the direct-Order path cannot. A scenario can still
    # run with with_opportunity: true on sales_txn_order -- the Opportunity is
    # created and tracked on the manifest -- but the Order is not linked to
    # it. The handler logs a warning when this combination is requested.

    order_action_record: dict[str, Any] = {
        "attributes": {"method": "POST", "type": "OrderAction"},
        "OrderId": "@{refOrder.id}",
        "Type": "Add",
    }

    records: list[dict[str, Any]] = [
        {"referenceId": "refOrder", "record": order_record},
        {"referenceId": "refOrderAction", "record": order_action_record},
    ]
    for i, line in enumerate(lines):
        line_record: dict[str, Any] = {
            "attributes": {"method": "POST", "type": "OrderItem"},
            "OrderId": "@{refOrder.id}",
            "OrderActionId": "@{refOrderAction.id}",
            "Product2Id": line.product.id,
            "PricebookEntryId": line.product.pricebook_entry_id,
            "Quantity": str(line.quantity),
            "ServiceDate": start_iso,
        }
        if line.product.needs_end_date:
            if line.term is None:
                raise LifecycleError(
                    "order",
                    f"TermDefined product '{line.product.sku}' has no resolved "
                    f"term; runner must populate LineItem.term",
                )
            line_record["SubscriptionTerm"] = line.term.count
            # NOTE: OrderItem has no SubscriptionTermUnit. The unit is
            # inherited from the PBE-bound ProductSellingModel; sending a
            # unit field would fail INVALID_FIELD. EndDate override still
            # works via the platform's inclusive start+term-1 day rule.
            if line.end_date is not None:
                if line.resolved_end_date:
                    line_record["EndDate"] = line.resolved_end_date
                else:
                    line_start = start_date or date.today()
                    iso = line.end_date.resolve(line_start).isoformat()
                    line_record["EndDate"] = iso
                    line.resolved_end_date = iso
        if line.discount_percent is not None:
            line_record["Discount"] = line.discount_percent
        if line.period_boundary is not None:
            line_record["PeriodBoundary"] = line.period_boundary
        if line.billing_frequency is not None:
            # OrderItem carries BillingFrequency2; BillingFrequency exists only on
            # QuoteLineItem [Measured: 264 snapshot; billing-setup, measured-264.md].
            line_record["BillingFrequency2"] = line.billing_frequency
        records.append({"referenceId": f"refOrderLine{i}", "record": line_record})

    body = {
        "pricingPref": "System",
        "taxPref": "Skip",
        "graph": {"graphId": "createOrderDirect", "records": records},
    }
    result = client.post(
        f"/services/data/v{client.api_version}/connect/rev/sales-transaction/actions/place",
        body,
    )
    order_id = result.get("salesTransactionId") if isinstance(result, dict) else None
    if not result or not result.get("isSuccess"):
        errs = result.get("errorResponse") if isinstance(result, dict) else result
        raise LifecycleError("order", f"PST place failed: {errs}", record_id=order_id)
    rows = client.query(
        f"SELECT OrderNumber FROM Order WHERE Id = '{order_id}'"
    )
    order_number = rows[0].get("OrderNumber") if rows else None
    summary = ", ".join(
        f"{l.product.sku} x{l.quantity}"
        + (f" @{l.discount_percent}%off" if l.discount_percent is not None else "")
        + (
            f" term={l.term.count}{l.term.unit or ''}"
            if l.term is not None
            else ""
        )
        for l in lines
    )
    log.info(
        "order %s (%s) placed direct (%d line(s): %s)",
        order_id, order_number, len(lines), summary,
    )
    return order_id, order_number


# ---------------------------------------------------------------------------
# Step 2a (direct-Order only) -- create the AppUsageAssignment that gates the
# Revenue Cloud assetization pipeline. ``createOrderFromQuote`` writes this row
# implicitly; the PST direct-Order graph does not, so the harness must.
# ---------------------------------------------------------------------------
def create_app_usage_assignment(client: SfRestClient, order_id: str) -> str:
    """Mark ``order_id`` as a Revenue Lifecycle Management order.

    Without this row, ``Order.Status = 'Activated'`` is a silent no-op: no
    BillingSchedule, no Asset, no AssetActionSource, no AsyncOperationTracker
    -- the assetization pipeline never engages. With it, activation behaves
    identically to the quote-path. See docs/contracts-sales-txn-order.md §2a.

    Returns the created AppUsageAssignment id (cosmetic; the harness rarely
    has to reference it again).
    """
    body = {
        "AppUsageType": "RevenueLifecycleManagement",
        "RecordId": order_id,
    }
    result = client.post(_sobject_path(client, "AppUsageAssignment"), body)
    if not result or not result.get("success"):
        raise LifecycleError(
            "order",
            f"AppUsageAssignment create failed: {result}",
            record_id=order_id,
        )
    aua_id = result["id"]
    log.info("order %s AppUsageAssignment %s created", order_id, aua_id)
    return aua_id


# ---------------------------------------------------------------------------
# Step 3 -- Order via createOrderFromQuote standard action. Synchronous.
# ---------------------------------------------------------------------------
def create_order_from_quote(
    client: SfRestClient,
    quote_id: str,
    *,
    expected_account_id: Optional[str] = None,
    submit_if_absent: bool = True,
    on_submit_intent: Optional[Callable[[], None]] = None,
) -> tuple[str, str]:
    """Create or reconcile the single Order converted from ``quote_id``.

    Callers must checkpoint conversion intent before setting
    ``submit_if_absent=True``. A transport error is an unknown outcome: query
    by QuoteId and AccountId, accept exactly one matching Order, otherwise
    stop without another POST. The standard action POST is never retried by
    this function.
    """
    return _reconcile_order_from_quote(
        client, quote_id, expected_account_id=expected_account_id,
        submit_if_absent=submit_if_absent, on_submit_intent=on_submit_intent,
    )


_SF_ID = re.compile(r"^[A-Za-z0-9]{15}(?:[A-Za-z0-9]{3})?$")


def _valid_sf_id(value: object) -> bool:
    return isinstance(value, str) and bool(_SF_ID.fullmatch(value))


def _matching_order_for_quote(
    client: SfRestClient, quote_id: str, expected_account_id: Optional[str]
) -> list[dict]:
    """Read the quote identity and all converted Orders, failing closed."""
    if not _valid_sf_id(quote_id):
        raise LifecycleError(
            "order", f"invalid Quote id for conversion reconciliation: {quote_id!r}",
            failure_class="deterministic",
        )
    quote_rows = client.query(
        "SELECT Id, QuoteAccountId FROM Quote "
        f"WHERE Id = '{quote_id}' LIMIT 2"
    )
    if len(quote_rows) != 1 or quote_rows[0].get("Id") != quote_id:
        raise LifecycleError(
            "order", f"quote {quote_id} could not be uniquely verified",
            failure_class="deterministic",
        )
    quote_account_id = quote_rows[0].get("QuoteAccountId")
    if not _valid_sf_id(quote_account_id):
        raise LifecycleError(
            "order", f"quote {quote_id} has no valid QuoteAccountId",
            failure_class="deterministic",
        )
    if expected_account_id and quote_account_id != expected_account_id:
        raise LifecycleError(
            "order", f"quote {quote_id} belongs to a different Account",
            failure_class="deterministic",
        )
    rows = client.query(
        "SELECT Id, QuoteId, AccountId, OrderNumber FROM Order "
        f"WHERE QuoteId = '{quote_id}'"
    )
    for row in rows:
        if not _valid_sf_id(row.get("Id")) or row.get("QuoteId") != quote_id:
            raise LifecycleError(
                "order", f"invalid Order returned while reconciling quote {quote_id}",
                failure_class="deterministic",
            )
    if len(rows) > 1:
        raise LifecycleError(
            "order", f"ambiguous conversion: quote {quote_id} has {len(rows)} Orders",
            failure_class="deterministic",
        )
    if rows and rows[0].get("AccountId") != quote_account_id:
        raise LifecycleError(
            "order", f"converted Order for quote {quote_id} has a different Account",
            record_id=rows[0].get("Id"), failure_class="deterministic",
        )
    return rows


def _reconcile_order_from_quote(
    client: SfRestClient,
    quote_id: str,
    expected_account_id: Optional[str],
    *,
    submit_if_absent: bool,
    on_submit_intent: Optional[Callable[[], None]] = None,
) -> tuple[str, str]:
    """At most one non-retrying createOrderFromQuote submission."""
    existing = _matching_order_for_quote(client, quote_id, expected_account_id)
    if existing:
        return existing[0]["Id"], existing[0].get("OrderNumber", "")
    if not submit_if_absent:
        raise LifecycleError(
            "order",
            f"conversion outcome for quote {quote_id} is uncertain; no matching Order "
            "was found, so refusing to resubmit",
            failure_class="deterministic",
        )

    if on_submit_intent is not None:
        on_submit_intent()
    body = {"inputs": [{"quoteRecordId": quote_id}]}
    try:
        result = client.post(
            f"/services/data/v{client.api_version}/actions/standard/createOrderFromQuote",
            body,
            retry=False,
        )
    except Exception as exc:  # network/server outcome can be unknown after a write
        try:
            found = _matching_order_for_quote(client, quote_id, expected_account_id)
        except LifecycleError as reconcile_error:
            raise reconcile_error from exc
        if found:
            return found[0]["Id"], found[0].get("OrderNumber", "")
        raise LifecycleError(
            "order",
            f"createOrderFromQuote outcome is unknown for quote {quote_id}; "
            f"no matching Order was found ({type(exc).__name__}); refusing to resubmit",
            failure_class="deterministic",
        ) from exc
    entry = result[0] if isinstance(result, list) and result else None
    if isinstance(entry, dict) and entry.get("isSuccess") is False:
        errs = entry.get("errors") if entry else result
        try:
            found = _matching_order_for_quote(client, quote_id, expected_account_id)
        except LifecycleError as reconcile_error:
            raise reconcile_error
        if found:
            return found[0]["Id"], found[0].get("OrderNumber", "")
        raise LifecycleError(
            "order", f"createOrderFromQuote explicitly rejected: {errs}",
            failure_class="deterministic",
        )
    if not isinstance(entry, dict) or entry.get("isSuccess") is not True:
        try:
            found = _matching_order_for_quote(client, quote_id, expected_account_id)
        except LifecycleError as reconcile_error:
            raise reconcile_error
        if found:
            return found[0]["Id"], found[0].get("OrderNumber", "")
        raise LifecycleError(
            "order",
            f"createOrderFromQuote returned an indeterminate response for quote {quote_id}; "
            "no matching Order was found, refusing to resubmit",
            failure_class="deterministic",
        )
    out = entry.get("outputValues", {})
    order_id = out.get("orderId")
    order_number = out.get("orderNumber")
    if not _valid_sf_id(order_id):
        raise LifecycleError(
            "order", f"createOrderFromQuote returned an invalid Order id: {order_id!r}",
            failure_class="deterministic",
        )
    found = _matching_order_for_quote(client, quote_id, expected_account_id)
    if not found or found[0]["Id"] != order_id:
        raise LifecycleError(
            "order",
            f"createOrderFromQuote returned {order_id}, but QuoteId reconciliation "
            f"did not find exactly that Order for quote {quote_id}",
            record_id=order_id,
            failure_class="deterministic",
        )
    order_number = found[0].get("OrderNumber") or order_number
    log.info("order %s (%s) created", order_id, order_number)
    return order_id, order_number or ""


# ---------------------------------------------------------------------------
# Step 3b -- Set shipping address (MANDATORY before activate). PATCH -> 204.
# ---------------------------------------------------------------------------
def set_shipping_address(client: SfRestClient, order_id: str, account: Account) -> None:
    """Copy the account's shipping address onto the order.

    createOrderFromQuote leaves the order's shipping address null, and
    activation hard-fails FAILED_ACTIVATION without it. The address is
    fetched at discovery time and cached on ``account.shipping_address``.
    """
    addr = account.shipping_address
    if addr is None:
        raise LifecycleError(
            "activate",
            f"account {account.name} has no shipping address to copy onto the order",
        )
    payload = addr.to_sf_fields("Shipping")
    if not payload:
        raise LifecycleError(
            "activate",
            f"account {account.name} has no shipping address to copy onto the order",
        )
    client.patch(_sobject_path(client, "Order", order_id), payload)
    log.info("order %s shipping address set (%s)", order_id, payload.get("ShippingCity"))


# ---------------------------------------------------------------------------
# Step 4 -- Activate order. Plain Order.Status PATCH (NOT the connect endpoint).
# PATCH returns 204 empty body on success.
# ---------------------------------------------------------------------------
def activate_order(client: SfRestClient, order_id: str) -> None:
    client.patch(_sobject_path(client, "Order", order_id), {"Status": "Activated"})
    log.info("order %s activated", order_id)


def ensure_direct_order_billing_fields(
    client: SfRestClient, order_id: str, account: Account
) -> None:
    """Fill missing direct-order billing fields from the same Account.

    Salesforce activation can require BillToContactId and a billing address
    even when the Account has no BillingAccount. Preserve any values already
    copied onto the Order, and never update the Account or Contact.
    """
    rows = client.query(
        "SELECT Id, AccountId, Status, BillToContactId, BillingStreet, BillingCity, "
        "BillingState, BillingPostalCode, BillingCountry "
        f"FROM Order WHERE Id = '{_sql_escape(order_id)}'"
    )
    if (
        len(rows) != 1
        or rows[0].get("AccountId") != account.id
        or rows[0].get("Status") != "Draft"
    ):
        raise LifecycleError(
            "activate", "direct-order draft identity could not be verified",
            record_id=order_id, failure_class="deterministic",
        )
    order = rows[0]
    payload: dict[str, str] = {}
    if not order.get("BillToContactId") and account.bill_to_contact_id:
        contacts = client.query(
            "SELECT Id FROM Contact "
            f"WHERE Id = '{_sql_escape(account.bill_to_contact_id)}' "
            f"AND AccountId = '{_sql_escape(account.id)}' LIMIT 1"
        )
        if contacts:
            payload["BillToContactId"] = account.bill_to_contact_id
    if account.billing_address:
        account_fields = account.billing_address.to_sf_fields("Billing")
        missing = {key: value for key, value in account_fields.items() if not order.get(key)}
        if missing:
            mismatched = [
                key for key, value in account_fields.items()
                if order.get(key) and value and order[key] != value
            ]
            if mismatched:
                raise LifecycleError(
                    "activate",
                    "direct-order billing address is partial and differs from the Account; "
                    "refusing to mix address values",
                    record_id=order_id,
                    failure_class="deterministic",
                )
            payload.update({key: value for key, value in missing.items() if value})
    if not payload:
        return
    client.patch(_sobject_path(client, "Order", order_id), payload)
    verify = client.query(
        "SELECT BillToContactId, BillingStreet, BillingCity, BillingState, "
        "BillingPostalCode, BillingCountry "
        f"FROM Order WHERE Id = '{_sql_escape(order_id)}'"
    )
    if len(verify) != 1 or any(verify[0].get(key) != value for key, value in payload.items()):
        raise LifecycleError(
            "activate", "direct-order billing fields did not read back as written",
            record_id=order_id, failure_class="deterministic",
        )


# ---------------------------------------------------------------------------
# Step 5 (derived) -- poll for activation-generated BillingSchedule + Asset.
# ---------------------------------------------------------------------------
def poll_billing_schedules(
    client: SfRestClient,
    order_id: str,
    expected_count: int = 1,
    timeout: int = 180,
    success_statuses: Optional[set[str]] = None,
) -> list[str]:
    """Wait for activation to auto-generate BillingSchedule(s) for the order.

    Correlate by BillingSchedule.ReferenceEntityId = orderId. Treat Status
    'Error' as terminal failure; only terminal success statuses unblock the
    invoice step. Multi-line orders can produce several schedules, so wait for
    the expected count instead of returning on the first row.
    """
    statuses = success_statuses if success_statuses is not None else _BILLING_SCHEDULE_SUCCESS
    log.debug("poll_billing_schedules watching statuses: %s", sorted(statuses))
    deadline = time.monotonic() + timeout
    soql = (
        "SELECT Id, Status FROM BillingSchedule "
        f"WHERE ReferenceEntityId = '{order_id}'"
    )
    expected_count = max(1, expected_count)
    while time.monotonic() < deadline:
        rows = client.query(soql)
        if rows:
            errored = [r["Id"] for r in rows if r.get("Status") == "Error"]
            if errored:
                raise LifecycleError(
                    "billing_schedule",
                    f"BillingSchedule in Error for order {order_id}: {errored}",
                    record_id=errored[0],
                )
            ready = [
                r["Id"] for r in rows
                if r.get("Status") in statuses
            ]
            if len(ready) >= expected_count:
                log.info(
                    "order %s generated %d/%d ready billing schedule(s)",
                    order_id, len(ready), expected_count,
                )
                return ready
        time.sleep(_POLL_INTERVAL)
    raise LifecycleError(
        "billing_schedule",
        f"fewer than {expected_count} ready BillingSchedule(s) for order "
        f"{order_id} within {timeout}s (watching statuses: {sorted(statuses)})",
        record_id=order_id,
    )


def poll_assets(
    client: SfRestClient,
    order_id: str,
    timeout: int = 180,
    category_enum: str = "Initial Sale",
    stable_ticks: int = 2,
) -> AssetPollResult:
    """Wait for activation-generated Asset(s) attributable to ``order_id``.

    Asset has no direct order FK, but the data model exposes a deterministic
    one-hop linkage via AssetActionSource (CONTRACTS.md "Asset attribution"):

        Order -> OrderItem
              -> AssetActionSource.ReferenceEntityItemId
              -> AssetAction.AssetId
              -> Asset

    We query AssetActionSource rows whose ``ReferenceEntityItemId`` points at
    one of this order's OrderItems, filtered to ``category_enum`` (default
    ``'Initial Sale'``) so amendments/renewals/cancellations on the same
    OrderItem never bleed into an activation poll.

    Why this beats the prior account+product+created-date heuristic:

      * Bundles: a one-line input like QB-COMPLETE expands server-side into N
        component OrderItems with different Product2Ids. The old SOQL was keyed
        on the input line's Product2Id, so it never saw the component assets.
        Live (262 scratch org, 2026-06): one order produced 5 assets; the old
        poll captured 1. The AAS path returns all 5.
      * Concurrency: the old SOQL also matched peer scenarios' assets in the
        same account+product+time window, and a process-global claim registry
        papered over duplicate ids at the cost of greedy over-attribution
        (peers timed out with empty asset_ids). The AAS path is per-order, so
        siblings on the same account+product never collide.
      * Replay/clock-skew: drops the client-side ``since_iso`` window entirely.

    Exit condition: ``expected_count`` is not derivable at call time -- bundles
    decouple OrderItem count from asset count, and ``count_order_items`` would
    over-count for any future scenario with non-asset-producing component
    OrderItems. Instead, the poll converges when the AAS-returned sorted ID set
    is identical to the previous tick's set for ``stable_ticks`` consecutive
    observations (default 2 = three identical observations total). The extra
    tick protects against a staggered wave that briefly appears stable before
    the final AAS rows land.
    Live timing measured on a 262 scratch org (2026-06-23): Asset created
    01:28:44, AAS created 01:28:45 (1s lag, simple case); same-second for the
    bundle case -- both well within one tick.

    LMA invariant: every Revenue Cloud activation produces LMA assets, so
    AssetActionSource is the complete picture -- no non-LMA escape hatch to
    worry about. An empty poll result means either the AAS write hasn't
    landed yet (handled by the stable-count loop) or activation itself
    didn't produce assets (an upstream contract violation, surfaced by the
    timeout warning).

    Failure mode: assets are best-effort relative to the billing gate, so
    the poll soft-fails on timeout (warn + return ``[]`` rather than raise).
    ``run_usage`` raises hard downstream if it can't pair a usage line,
    which is the right place for an empty-pool error to surface.
    """
    if stable_ticks < 1:
        raise LifecycleError(
            "activate",
            f"stable_ticks must be >= 1, got {stable_ticks}",
        )
    if category_enum not in _VALID_CATEGORY_ENUMS:
        raise LifecycleError(
            "activate",
            f"invalid category_enum: {category_enum!r}; "
            f"must be one of {sorted(_VALID_CATEGORY_ENUMS)}",
        )
    soql = (
        "SELECT AssetAction.AssetId FROM AssetActionSource "
        f"WHERE ReferenceEntityItemId IN ("
        f"SELECT Id FROM OrderItem WHERE OrderId = '{order_id}'"
        f") AND AssetAction.CategoryEnum = '{category_enum}'"
    )
    deadline = time.monotonic() + timeout
    prev_ids: list[str] = []
    last_ids: list[str] = []
    stable_count = 0
    while time.monotonic() < deadline:
        rows = client.query(soql)
        last_ids = sorted(
            r["AssetAction"]["AssetId"]
            for r in rows
            if r.get("AssetAction") and r["AssetAction"].get("AssetId")
        )
        if last_ids and last_ids == prev_ids:
            stable_count += 1
            if stable_count >= stable_ticks:
                log.info(
                    "order %s assets: %d asset(s) attributed via AssetActionSource",
                    order_id, len(last_ids),
                )
                return AssetPollResult(last_ids, "converged")
        else:
            stable_count = 0
        prev_ids = last_ids
        time.sleep(_POLL_INTERVAL)
    if not last_ids:
        log.warning(
            "no AssetActionSource rows for order %s within %ds -- AAS write "
            "may be delayed, or activation produced no assets (continuing)",
            order_id, timeout,
        )
        return AssetPollResult([], "timeout_empty")
    log.warning(
        "order %s asset count never stabilized within %ds; returning %d "
        "asset(s) from last poll (may be incomplete)",
        order_id, timeout, len(last_ids),
    )
    return AssetPollResult(last_ids, "timeout_partial")


# ---------------------------------------------------------------------------
# Step 5b -- Usage consumption. Write TransactionJournal rows against the
# activated asset(s). Idempotent via deterministic ``UniqueIdentifier``.
# ---------------------------------------------------------------------------
_TJ_CHUNK = 200  # sObject Collections max records per call.


def count_order_items(client: SfRestClient, order_id: str) -> int:
    """Return the number of OrderItem rows on ``order_id``.

    ``createOrderFromQuote`` materializes one OrderItem per (bundle-expanded)
    QuoteLineItem, so this is the source of truth for "how many billing
    schedules and assets should activation produce" -- a bundle places as one
    input line but expands into many OrderItems server-side, and the input-line
    count under-counts the real downstream fan-out. Callers use this to set
    ``expected_count`` for the BillingSchedule and Asset polls.

    ``client.query`` strips the response's ``totalSize`` and only returns
    ``records``, so we use ``COUNT(Id) total`` to surface the count inside a
    record. Falls back to ``1`` if the query returns nothing -- activation
    against an empty Order is already a deterministic failure downstream.
    """
    rows = client.query(
        f"SELECT COUNT(Id) total FROM OrderItem WHERE OrderId = '{order_id}'"
    )
    if not rows:
        return 1
    return int(rows[0].get("total") or rows[0].get("expr0") or 1)


def fetch_assets_product_ids(
    client: SfRestClient, asset_ids: list[str]
) -> dict[str, str]:
    """Map ``Asset.Id -> Product2Id`` for the given assets.

    ``poll_assets`` returns ids ordered by id, not by quote-line order, so the
    usage step pairs assets to lines by ``Product2Id`` rather than by index.
    """
    if not asset_ids:
        return {}
    in_list = ", ".join(f"'{i}'" for i in asset_ids)
    rows = client.query(
        f"SELECT Id, Product2Id FROM Asset WHERE Id IN ({in_list})"
    )
    return {r["Id"]: r["Product2Id"] for r in rows if r.get("Product2Id")}


def _draw_float(rng: random.Random, lo: float, hi: float) -> float:
    if lo == hi:
        return lo
    return rng.uniform(lo, hi)


def _draw_int(rng: random.Random, lo: int, hi: int) -> int:
    if lo == hi:
        return lo
    return rng.randint(lo, hi)


def _spread_dates(now: datetime, count: int, days_back: int) -> list[date]:
    """Spread ``count`` ActivityDates evenly across the last ``days_back`` days.

    ``days_back == 0`` keeps every row on ``now.date()``. Otherwise the spread
    is deterministic given ``count`` and ``days_back`` -- last row is ``now``,
    first row is ``now - days_back``, intermediates linearly spaced -- so a
    retry under the same scheme produces the same dates.
    """
    today = now.date()
    if days_back <= 0 or count <= 1:
        return [today] * count
    step = days_back / (count - 1)
    return [today - timedelta(days=int(round(step * (count - 1 - i)))) for i in range(count)]


def create_usage_journals(
    client: SfRestClient,
    asset_id: str,
    account_id: str,
    line: LineItem,
    run_id: str,
    *,
    now: Optional[datetime] = None,
) -> list[str]:
    """Write TransactionJournal consumption rows for one asset/line.

    Emits ``records_per_line`` rows **per resolved usage target** (one resource
    binding => one set of rows; QB-DB resolves to two targets so we write two
    sets). Tags every row with a deterministic
    ``UniqueIdentifier = txn-harness-<run_id>-<asset_id>-<target_idx>-<row_idx>``
    so retries are idempotent: we pre-query existing identifiers and skip
    creates that already landed, returning ``existing_ids | new_ids`` so the
    manifest converges on the full id set across attempts.

    Posts via sObject Collections with ``allOrNone: true`` per chunk -- a bad
    chunk aborts cleanly and the retry path reuses the same identifiers.
    """
    spec = line.usage
    if spec is None or not spec.targets:
        return []
    if now is None:
        now = datetime.now(timezone.utc)
    rng = random.Random(f"{run_id}:{asset_id}")

    # Build the full expected (UniqueIdentifier, payload) set.
    expected: list[tuple[str, dict]] = []
    for t_idx, target in enumerate(spec.targets):
        n_rows = _draw_int(rng, *spec.records_per_line)
        dates = _spread_dates(now, n_rows, spec.days_back)
        for r_idx in range(n_rows):
            uid = f"txn-harness-{run_id}-{asset_id}-{t_idx}-{r_idx}"
            qty = _draw_float(rng, *spec.quantity)
            day_iso = dates[r_idx].isoformat()
            payload = {
                "attributes": {"type": "TransactionJournal"},
                "ReferenceRecordId": asset_id,
                "AccountId": account_id,
                "UsageResourceId": target.resource_id,
                "QuantityUnitOfMeasureId": target.uom_id,
                "Quantity": qty,
                "ActivityDate": day_iso,
                "StartDate": day_iso,
                "EndDate": day_iso,
                "UsageType": "UsageManagement",
                "Status": "Pending",
                "UniqueIdentifier": uid,
            }
            expected.append((uid, payload))

    if not expected:
        return []

    # Pre-flight: which UniqueIdentifiers already exist? Idempotent retry.
    expected_uids = [uid for uid, _ in expected]
    existing_by_uid: dict[str, str] = {}
    for i in range(0, len(expected_uids), _TJ_CHUNK):
        chunk = expected_uids[i:i + _TJ_CHUNK]
        in_list = ", ".join(f"'{u}'" for u in chunk)
        rows = client.query(
            f"SELECT Id, UniqueIdentifier FROM TransactionJournal "
            f"WHERE UniqueIdentifier IN ({in_list})"
        )
        for r in rows:
            existing_by_uid[r["UniqueIdentifier"]] = r["Id"]

    to_create = [p for uid, p in expected if uid not in existing_by_uid]
    new_ids: list[str] = []
    path = f"/services/data/v{client.api_version}/composite/sobjects"
    for i in range(0, len(to_create), _TJ_CHUNK):
        chunk = to_create[i:i + _TJ_CHUNK]
        result = client.post(path, {"allOrNone": True, "records": chunk})
        if not isinstance(result, list):
            raise LifecycleError(
                "usage",
                f"sObject Collections returned unexpected shape: {result!r}",
            )
        failures: list[dict] = []
        for entry in result:
            if entry.get("success"):
                new_ids.append(entry["id"])
            else:
                failures.append(entry)
        if failures:
            raise LifecycleError(
                "usage",
                f"TransactionJournal create failures ({len(failures)}/{len(chunk)}): "
                f"{failures[:3]}",
            )

    existing_ids = list(existing_by_uid.values())
    if existing_ids:
        log.info(
            "usage: reused %d existing TJ id(s) for asset %s",
            len(existing_ids), asset_id,
        )
    log.info(
        "usage: wrote %d new TJ row(s) for asset %s across %d target(s)",
        len(new_ids), asset_id, len(spec.targets),
    )
    return existing_ids + new_ids


# Invoice/BillingSchedule terminal-state sets (CONTRACTS.md picklists).
_INVOICE_FAIL = {"Error", "Split Error"}
_INVOICE_DRAFT_OK = {"Draft", "Split Draft"}
_INVOICE_POSTED_OK = {"Posted", "Split Posted"}


# ---------------------------------------------------------------------------
# Step 6a -- Generate invoice (Draft). Async, ~10-15s lag, NO statusURL.
# Correlate via InvoiceLine.BillingScheduleId; tag while still mutable.
# ---------------------------------------------------------------------------
def generate_invoice(
    client: SfRestClient,
    billing_schedule_ids: list[str],
    run_id: str,
    timeout: int = 180,
    *,
    already_submitted: bool = False,
    on_submitted: Callable[[], None] | None = None,
    retry: bool = True,
) -> tuple[str, str]:
    """Generate a Draft invoice from billing schedule(s); return (id, number).

    ``retry`` is passed to the POST; ``False`` sends it once (no idempotency key).

    CONTRACTS.md: generate is async and returns only
    ``{requestIdentifier, success, errors}`` -- no statusURL, no tracker. The
    invoice row appears ~10-15s later. Correlate deterministically via
    ``InvoiceLine.BillingScheduleId`` (the ids we passed in), NOT by
    ReferenceEntityId (null as-generated) or CorrelationIdentifier (not
    persisted).

    All schedules in one generate call land on a single Invoice (single-invoice
    per generate; see CONTRACTS.md). Poll via ``IN (…)`` across every schedule
    we submitted -- a bundle activates into one BillingSchedule per component
    and some slots can have ``TotalAmount = 0`` with no resulting InvoiceLine,
    so any one schedule is not a safe anchor.
    """
    if not billing_schedule_ids:
        raise LifecycleError("invoice", "no billing schedule ids to invoice")

    # Retry-safe: ``generate`` carries no idempotency key (only ``correlationId``,
    # which is not persisted), so a POST that commits before a transient poll
    # failure would otherwise be re-POSTed on the next stage retry and produce a
    # SECOND Draft for the same schedules. Two guards:
    #   1. ``already_submitted`` -- manifest records that the POST fired; on retry
    #      skip straight to polling even if InvoiceLines haven't appeared yet.
    #   2. Pre-query the schedule back-link as a fallback for legacy manifests
    #      that don't carry the flag.
    if not already_submitted and _query_invoice_for_schedules(client, billing_schedule_ids) is None:
        body = {
            "billingScheduleIds": billing_schedule_ids,
            "action": "Draft",
            "invoiceDate": _iso_today(),
            "targetDate": _iso_today(),
            "correlationId": run_id,
        }
        result = client.post(
            f"/services/data/v{client.api_version}/commerce/invoicing/invoices/collection/actions/generate",
            body,
            retry=retry,
        )
        if not result or not result.get("success"):
            errs = result.get("errors") if isinstance(result, dict) else result
            raise LifecycleError("invoice", f"generate failed: {errs}")
        if on_submitted is not None:
            on_submitted()

    # Poll for the generated invoice via the billing schedule back-link across
    # all submitted schedules -- the first one to surface an InvoiceLine wins.
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        inv = _query_invoice_for_schedules(client, billing_schedule_ids)
        if inv is not None:
            invoice_id = inv["InvoiceId"]
            status = (inv.get("Invoice") or {}).get("Status")
            number = (inv.get("Invoice") or {}).get("InvoiceNumber")
            if status in _INVOICE_FAIL:
                raise LifecycleError(
                    "invoice", f"generated invoice in {status}", record_id=invoice_id
                )
            if status in _INVOICE_DRAFT_OK:
                log.info("invoice %s generated (status=%s)", invoice_id, status)
                return invoice_id, number
        time.sleep(_POLL_INTERVAL)
    raise LifecycleError(
        "invoice",
        f"no invoice for {len(billing_schedule_ids)} billing schedule(s) within {timeout}s",
        record_id=billing_schedule_ids[0],
    )


def _query_invoice_for_schedules(
    client: SfRestClient, billing_schedule_ids: list[str]
) -> Optional[dict]:
    """Return the first ``InvoiceLine`` row carrying an ``InvoiceId`` for these
    schedules (with ``Invoice.Status``/``InvoiceNumber``), or ``None`` if none
    exists yet. Shared by :func:`generate_invoice`'s pre-POST idempotency check
    and its post-POST poll so both read the same back-link.
    """
    in_list = ", ".join(f"'{i}'" for i in billing_schedule_ids)
    soql = (
        "SELECT InvoiceId, Invoice.Status, Invoice.InvoiceNumber "
        f"FROM InvoiceLine WHERE BillingScheduleId IN ({in_list})"
    )
    rows = [r for r in client.query(soql) if r.get("InvoiceId")]
    return rows[0] if rows else None


def tag_invoice(client: SfRestClient, invoice_id: str, run_id: str) -> None:
    """Stamp run_id on the (Draft) invoice via Description.

    Description is PATCH-writable on both Draft and Posted invoices and survives
    posting, so the run_id pseudo-tag enables bulk cleanup by
    ``Description LIKE 'DEMO-%'``. The order FK (ReferenceEntityId) is NOT
    settable on Draft invoices (verified: "Can't change this field's value on
    Draft invoices") -- use ``link_invoice_to_order`` after posting for that.
    """
    client.patch(_sobject_path(client, "Invoice", invoice_id), {"Description": run_id})
    log.info("invoice %s tagged (%s)", invoice_id, run_id)


def link_invoice_to_order(client: SfRestClient, invoice_id: str, order_id: str) -> None:
    """Set Invoice.ReferenceEntityId -> Order so poll-by-orderId reads naturally.

    Optional/cosmetic: correlation already works via InvoiceLine.BillingScheduleId.
    ReferenceEntityId is only writable once the invoice is Posted (Draft rejects
    it), so call this AFTER post_invoice.
    """
    client.patch(
        _sobject_path(client, "Invoice", invoice_id),
        {"ReferenceEntityId": order_id},
    )
    log.info("invoice %s linked to order %s", invoice_id, order_id)


# ---------------------------------------------------------------------------
# Step 6b -- Post invoice. Returns statusURL -> AsyncOperationTracker.
# ---------------------------------------------------------------------------
def post_invoice(
    client: SfRestClient,
    invoice_id: str,
    run_id: str,
    timeout: int = 180,
) -> Optional[str]:
    """Post a Draft invoice and confirm completion; return the InvoiceNumber.

    CONTRACTS.md: post returns a ``statusURL`` to an AsyncOperationTracker
    (unlike generate). We poll that tracker to Completed; if no statusURL comes
    back, fall back to polling Invoice.Status = Posted. The human-readable
    InvoiceNumber is assigned at post time (null while Draft), so we read it
    back once posting completes.
    """
    body = {"invoiceIds": [invoice_id], "correlationId": run_id}
    result = client.post(
        f"/services/data/v{client.api_version}/commerce/invoicing/invoices/collection/actions/post",
        body,
    )
    if not result or not result.get("success"):
        errs = result.get("errors") if isinstance(result, dict) else result
        raise LifecycleError("post", f"post failed: {errs}", record_id=invoice_id)

    status_url = result.get("statusURL") if isinstance(result, dict) else None
    deadline = time.monotonic() + timeout
    if status_url:
        _await_async_tracker(
            client, status_url, deadline, step="post", record_id=invoice_id
        )
        number = _query_invoice_number(client, invoice_id)
        log.info("invoice %s posted (tracker Completed, %s)", invoice_id, number)
        return number
    # Fallback: poll the invoice status directly.
    soql = f"SELECT Status, InvoiceNumber FROM Invoice WHERE Id = '{invoice_id}'"
    while time.monotonic() < deadline:
        rows = client.query(soql)
        status = rows[0].get("Status") if rows else None
        if status in _INVOICE_POSTED_OK:
            number = rows[0].get("InvoiceNumber")
            log.info("invoice %s posted (status=%s, %s)", invoice_id, status, number)
            return number
        if status in _INVOICE_FAIL:
            raise LifecycleError(
                "post", f"invoice in {status} after post", record_id=invoice_id
            )
        time.sleep(_POLL_INTERVAL)
    raise LifecycleError(
        "post", f"post did not complete within {timeout}s", record_id=invoice_id
    )


def _query_invoice_number(client: SfRestClient, invoice_id: str) -> Optional[str]:
    rows = client.query(f"SELECT InvoiceNumber FROM Invoice WHERE Id = '{invoice_id}'")
    return rows[0].get("InvoiceNumber") if rows else None


def _await_async_tracker(
    client: SfRestClient,
    status_url: str,
    deadline: float,
    *,
    step: str,
    record_id: Optional[str] = None,
) -> None:
    """Poll an ``AsyncOperationTracker`` URL to ``Completed``.

    Shared by :func:`post_invoice` and :func:`ingest_invoice`; both endpoints
    return a ``statusURL`` pointing at the same tracker shape per CONTRACTS.md.
    Raises ``LifecycleError`` on a failed end status (the tracker's ``Failure`` and
    ``CompletedWithFailures``, or ``Failed``/``Error``) or on timeout.
    """
    while time.monotonic() < deadline:
        tracker = client.get(status_url)
        tstatus = tracker.get("Status") if isinstance(tracker, dict) else None
        if tstatus == "Completed":
            return
        if tstatus in ("CompletedWithFailures", "Failure", "Failed", "Error"):
            raise LifecycleError(
                step, f"{step} tracker {tstatus}", record_id=record_id
            )
        time.sleep(_POLL_INTERVAL)
    raise LifecycleError(
        step, f"{step} did not complete within tracker deadline", record_id=record_id
    )


# ---------------------------------------------------------------------------
# Step 7 -- Settlement: credit memo + payment applied to a Posted invoice.
# Live-verified contract: docs/contracts-billing-settlement.md.
#
# Application level (Billing Settings -> Credit, Payment and Refund
# Application Level) decides where an application lands: Line Level writes
# CreditMemoLineInvoiceLine / PaymentLineInvoiceLine and a payment must be
# applied to an InvoiceLine id; Header Level writes CreditMemoInvApplication /
# PaymentLineInvoice and a payment is applied to the Invoice id. The level is
# read once per org (Metadata API BillingSettings) and recorded on the manifest.
# ---------------------------------------------------------------------------
LEVEL_LINE = "line"
LEVEL_HEADER = "header"

_CREDIT_MEMO_FAIL = {"Error", "Canceled", "Voided"}
_CREDIT_MEMO_DONE = {"Posted"}

_level_cache: dict[str, tuple[str, str]] = {}
_level_lock = threading.Lock()


def parse_settings_application_level(xml_text: str) -> Optional[str]:
    """Map a ``readMetadata`` BillingSettings response to ``line``/``header``.

    ``enableTransactionsApplicationToInvoices`` is the Metadata API name of the
    Credit, Payment and Refund Application Level setting. ``false`` was read on
    an org the payment-apply error confirms is at Line Level (2026-11-25, 264),
    ``true`` on one it confirms is at Header Level (2026-11-28, 264).
    Returns ``None`` when the element is absent.
    """
    import re

    m = re.search(
        r"<(?:\w+:)?enableTransactionsApplicationToInvoices>\s*(true|false)\s*<",
        xml_text or "",
    )
    if not m:
        return None
    return LEVEL_HEADER if m.group(1) == "true" else LEVEL_LINE


def _read_settings_application_level(client: SfRestClient) -> Optional[str]:
    """Read BillingSettings through the client's own transport.

    ``SfRestClient.read_billing_settings_xml`` uses the Metadata SOAP API on the
    ``requests`` transport and ``sf project retrieve start`` on the ``cli``
    transport, so nothing from our process carries a token there.
    """
    xml_text = client.read_billing_settings_xml()
    if xml_text is None:
        log.warning("BillingSettings could not be read; falling back")
        return None
    return parse_settings_application_level(xml_text)


def invoice_level_evidence(client: SfRestClient, invoice_id: str) -> tuple[Optional[str], str]:
    """The application level THIS invoice shows, with its source, else ``(None, "")``.

    ``Invoice.SettlementLevel`` stays null until something is applied to the
    invoice, then reads ``InvoiceLine`` or ``Invoice``; failing that, the
    junction of any application row already on the invoice.
    """
    header = fetch_invoice_header(client, invoice_id)
    level = {"InvoiceLine": LEVEL_LINE, "Invoice": LEVEL_HEADER}.get(
        header.get("SettlementLevel") or ""
    )
    if level:
        return level, "Invoice.SettlementLevel"
    apps = read_invoice_applications(client, invoice_id)
    if apps["payment_line"] or apps["credit_line"]:
        return LEVEL_LINE, "an application row on the invoice lines"
    if apps["payment_header"] or apps["credit_header"]:
        return LEVEL_HEADER, "an application row on the invoice"
    return None, ""


def read_application_level(
    client: SfRestClient, invoice_id: Optional[str] = None
) -> tuple[str, str]:
    """Return ``(level, source)``: the org's setting, read once per process.

    ``source`` is ``billing_settings`` (Metadata API, cached per org). When
    the settings cannot be read, only evidence on THIS invoice is used
    (:func:`invoice_level_evidence`, source ``invoice_evidence``, never
    cached) -- never another invoice's level, which may predate a change of
    the setting. With no evidence: transient when the settings read failed
    in a way that may clear (5xx, 420/429, network, a CLI retrieve timeout or
    a retrieve error not named as a refusal: retry later), deterministic
    when it was refused (a 4xx, a refusal SOAP fault, or a CLI retrieve
    error named as one, e.g. ``NamedOrgNotFoundError``). Both name the
    remedy that works on a resume: ``cli step ... --application-level``.
    """
    key = client.instance_url
    with _level_lock:
        cached = _level_cache.get(key)
        if cached is not None:
            return cached
        level: Optional[str] = None
        source = ""
        transient = ""
        try:
            level = _read_settings_application_level(client)
            source = "billing_settings"
        except Exception as exc:  # noqa: BLE001 -- fall through to the probe
            log.warning("BillingSettings read failed (%s); falling back", exc)
            if not is_api_refusal(exc):
                transient = str(exc)[:300]
        if level is not None:
            _level_cache[key] = (level, source)
            log.info("application level: %s (from %s)", level, source)
            return level, source
        if invoice_id:
            evidence, where = invoice_level_evidence(client, invoice_id)
            if evidence is not None:
                log.info("application level: %s (from %s of %s)", evidence, where, invoice_id)
                return evidence, "invoice_evidence"
        remedy = (
            "Pin it on the resume: `cli step --manifest <run> --to-stage <target> "
            "--application-level line|header` (a new run can also pin "
            "settlement.application_level)."
        )
        if transient:
            raise SettlementError(
                "settlement",
                f"could not read the Credit, Payment and Refund Application Level: "
                f"BillingSettings read failed ({transient}) and this invoice shows no "
                f"level yet. Retry later, or {remedy[0].lower()}{remedy[1:]}",
                failure_class="transient",
            )
        raise SettlementError(
            "settlement",
            "could not read the Credit, Payment and Refund Application Level "
            "(BillingSettings unreadable and this invoice shows no level yet). "
            f"{remedy}",
        )


# 4xx answers that clear on a retry: by HTTP status, or by the errorCode in
# the JSON body. Structured fields only -- never the raw body or message text.
_RETRYABLE_CLIENT_STATUS = frozenset({420, 429})
_RETRYABLE_ERROR_CODES = frozenset({
    "UNABLE_TO_LOCK_ROW", "REQUEST_LIMIT_EXCEEDED", "QUERY_TIMEOUT",
    "TOO_MANY_CONCURRENT_REQUESTS",
})


def api_error_codes(body: str) -> list[str]:
    """The ``errorCode`` fields of a Connect/REST error body (both shapes)."""
    import json as _json

    from .auth import error_entries

    try:
        data = _json.loads(body or "")
    except (TypeError, ValueError):
        return []
    errors = error_entries(data) + ([data] if isinstance(data, dict) else [])
    return [e["errorCode"] for e in errors
            if isinstance(e.get("errorCode"), str) and e["errorCode"]]


def is_client_error(exc: BaseException) -> bool:
    """HTTP 4xx: the server created nothing (a refusal or a throttle)."""
    from .auth import SfApiError

    return isinstance(exc, SfApiError) and 400 <= exc.status < 500


def is_retryable_client_error(exc: BaseException) -> bool:
    """A 4xx that clears on a retry: 420/429, or a retryable ``errorCode``."""
    return is_client_error(exc) and (
        exc.status in _RETRYABLE_CLIENT_STATUS
        or any(c in _RETRYABLE_ERROR_CODES for c in api_error_codes(exc.body))
    )


def is_api_refusal(exc: BaseException) -> bool:
    """A 4xx the API will answer the same way again (not retryable).

    Classified from the HTTP status and the body's ``errorCode`` fields only
    (:func:`is_retryable_client_error`); a 5xx, a transport failure or a CLI
    failure that never reached the API is not a refusal.
    """
    return is_client_error(exc) and not is_retryable_client_error(exc)


def settlement_failure_class(exc: BaseException) -> str:
    """Retry class of an ``SfApiError`` leaving a settlement step.

    4xx: transient when retryable (nothing was created, so a retry re-sends
    safely), else deterministic. 5xx and ``-1`` (timeout, exhausted retries,
    a CLI retrieve that failed): transient. Any other status is a CLI exit
    code from a call that never reached the API (expired auth, CLI error):
    deterministic.
    """
    from .auth import SfApiError

    if not isinstance(exc, SfApiError):
        return "deterministic"
    if is_client_error(exc):
        return "transient" if is_retryable_client_error(exc) else "deterministic"
    if exc.status >= 500 or exc.status == -1:
        return "transient"
    return "deterministic"


def is_missing_column(exc: BaseException, name: str) -> bool:
    """True when ``exc`` is SOQL's ``INVALID_FIELD`` for column ``name``.

    Classified by the error code and the ``No such column '<name>'`` text, not
    the status, so it reads the same on both transports. The message echoes the
    whole SOQL, so the bare column name is in it whichever column is missing.
    """
    from .auth import SfApiError

    body = exc.body if isinstance(exc, SfApiError) else ""
    return "INVALID_FIELD" in (body or "") and f"No such column '{name}'" in (body or "")


def fetch_invoice_header(client: SfRestClient, invoice_id: str) -> dict:
    """Read the invoice fields settlement needs (currency when multi-currency).

    ``CurrencyIsoCode`` exists only on multi-currency orgs: the query is
    retried without it only when the org says the column does not exist
    (``INVALID_FIELD``). Any other failure raises -- a transient error must
    not be recorded as "no currency".
    """
    from .auth import SfApiError

    base = (
        "Id, Status, BillingAccountId, Balance, TotalAmountWithTax, "
        "NetCreditsApplied, NetPaymentsApplied, SettlementLevel"
    )
    try:
        rows = client.query(
            f"SELECT {base}, CurrencyIsoCode FROM Invoice WHERE Id = '{invoice_id}'"
        )
    except SfApiError as exc:
        if not is_missing_column(exc, "CurrencyIsoCode"):
            raise
        rows = client.query(f"SELECT {base} FROM Invoice WHERE Id = '{invoice_id}'")
    if not rows:
        raise SettlementError("settlement", "invoice not found", record_id=invoice_id)
    return rows[0]


def fetch_invoice_lines_for_settlement(
    client: SfRestClient, invoice_id: str
) -> list[dict]:
    """Charge lines of ``invoice_id`` with balances, ordered by Id."""
    return client.query(
        "SELECT Id, Name, Type, ChargeAmount, TaxAmount, LineAmount, Balance, "
        "Product2.StockKeepingUnit FROM InvoiceLine "
        f"WHERE InvoiceId = '{invoice_id}' AND Type = 'Charge' ORDER BY Id"
    )


def order_invoice_lines(lines: list[dict], preferred_ids: list[str]) -> list[dict]:
    """Order lines by ``preferred_ids`` (record-Id order from the ingest), the rest by Id."""
    pos = {lid: i for i, lid in enumerate(preferred_ids)}
    return sorted(lines, key=lambda r: (pos.get(r["Id"], len(pos)), r["Id"]))


def select_invoice_lines(lines: list[dict], selector: Optional[list[Any]]) -> list[dict]:
    """Pick the lines a credit/payment targets.

    ``None`` -> all lines. Otherwise each selector entry is a 0-based index
    into ``lines`` or a string matched (case-insensitively) against the line
    Name or its Product2 SKU; a string may match several lines. Order follows
    ``lines``; duplicates are dropped. An entry that matches nothing raises.
    """
    if selector is None:
        return list(lines)
    chosen: list[str] = []
    for entry in selector:
        if isinstance(entry, int):
            if entry >= len(lines):
                raise SettlementError(
                    "settlement",
                    f"line index {entry} out of range (invoice has {len(lines)} "
                    f"charge line(s))",
                )
            ids = [lines[entry]["Id"]]
        else:
            needle = entry.strip().lower()
            ids = [
                r["Id"] for r in lines
                if (r.get("Name") or "").lower() == needle
                or ((r.get("Product2") or {}).get("StockKeepingUnit") or "").lower() == needle
            ]
            if not ids:
                raise SettlementError(
                    "settlement", f"no invoice line named or with SKU '{entry}'"
                )
        chosen.extend(i for i in ids if i not in chosen)
    return [r for r in lines if r["Id"] in chosen]


def _money(value: Any, places: int) -> float:
    """Round to the currency's decimal places (``CurrencyType.DecimalPlaces``)."""
    return round(float(value or 0.0), places)


def _floor_amount(value: float, places: int) -> float:
    import math

    factor = 10 ** places
    return math.floor(round(value * factor, 6)) / factor


_decimals_cache: dict[tuple[str, str], int] = {}


def currency_decimal_places(client: SfRestClient, iso_code: Optional[str]) -> int:
    """``CurrencyType.DecimalPlaces`` for ``iso_code``.

    Every settlement amount the harness computes or sends (percent shares,
    per-line caps, Payment.Amount, apply amounts) is rounded to this. A
    single-currency org (no invoice currency) uses its default currency's ISO
    4217 minor units (:func:`single_currency_decimal_places`). A successful
    read is cached per org and code; a failed read is never cached. Only an
    org that says ``CurrencyType`` is not there for this user
    (``INVALID_TYPE``) falls back, with a warning, to the ISO 4217 minor units
    of ``iso_code``; any other failure raises, so a transient error cannot fix
    the rounding of a whole run.
    """
    from .auth import SfApiError

    if not iso_code:
        return single_currency_decimal_places(client)[0]
    key = (client.instance_url, iso_code)
    if key in _decimals_cache:
        return _decimals_cache[key]
    try:
        rows = client.query(
            f"SELECT DecimalPlaces FROM CurrencyType WHERE IsoCode = '{iso_code}' LIMIT 1"
        )
    except SfApiError as exc:
        if "INVALID_TYPE" not in (exc.body or ""):
            raise
        fallback = _ISO_4217_MINOR_UNITS.get(iso_code.upper(), 2)
        log.warning("CurrencyType is not readable (%s); using ISO 4217 %s places",
                    exc, fallback)
        return fallback
    places = _ISO_4217_MINOR_UNITS.get(iso_code.upper(), 2)
    if rows and rows[0].get("DecimalPlaces") is not None:
        places = int(rows[0]["DecimalPlaces"])
    _decimals_cache[key] = places
    return places


# ISO 4217 minor units for the currencies that do not use 2 (source: the ISO
# 4217 list maintained by SIX, "Minor unit" column). Everything else uses 2.
_ISO_4217_MINOR_UNITS = {
    **{c: 0 for c in ("BIF", "CLP", "DJF", "GNF", "ISK", "JPY", "KMF", "KRW", "PYG",
                      "RWF", "UGX", "UYI", "VND", "VUV", "XAF", "XOF", "XPF")},
    **{c: 3 for c in ("BHD", "IQD", "JOD", "KWD", "LYD", "OMR", "TND")},
}
_org_currency_cache: dict[str, str] = {}


def org_default_currency(client: SfRestClient) -> Optional[str]:
    """``Organization.DefaultCurrencyIsoCode`` (cached per org once read).

    The field exists on single-currency orgs only; a multi-currency org
    answers ``INVALID_FIELD`` (measured 2026-11-25), and ``None`` is returned
    (its invoices carry ``CurrencyIsoCode``, so this is not reached there).
    Any other failure raises.
    """
    from .auth import SfApiError

    key = client.instance_url
    if key not in _org_currency_cache:
        try:
            rows = client.query("SELECT DefaultCurrencyIsoCode FROM Organization LIMIT 1")
        except SfApiError as exc:
            if not is_missing_column(exc, "DefaultCurrencyIsoCode"):
                raise
            log.warning("Organization has no DefaultCurrencyIsoCode (multi-currency org)")
            return None
        code = rows[0].get("DefaultCurrencyIsoCode") if rows else None
        if not code:
            return None
        _org_currency_cache[key] = code
    return _org_currency_cache[key]


def single_currency_decimal_places(client: SfRestClient) -> tuple[int, Optional[str]]:
    """Decimal places on a single-currency org (invoices carry no currency).

    The org's ``DefaultCurrencyIsoCode`` mapped through ISO 4217 minor units
    (JPY 0, KWD 3, most others 2). Returns ``(places, iso_code)``.
    """
    code = org_default_currency(client)
    return _ISO_4217_MINOR_UNITS.get((code or "").upper(), 2), code


def line_tax_strategy(line: dict, strategy: str) -> str:
    """The credit tax strategy to send for one line.

    ``auto`` picks ``Calculate`` for a line that carries tax and ``Ignore`` for
    one that does not: ``Calculate`` is refused on a line with no tax line
    ("To calculate tax, the invoice line must have a tax line."), and
    ``CopyFromInvoiceLine`` copied the line's whole tax onto a partial credit
    (both measured 2026-11-25, 264). Any other value is sent as given.
    """
    if strategy != "auto":
        return strategy
    return "Calculate" if float(line.get("TaxAmount") or 0.0) > 0 else "Ignore"


def credit_capacity(line: dict, strategy: str, places: int) -> float:
    """Pre-tax amount creditable on a line without leaving an unapplied memo.

    ``amountToCredit`` is the pre-tax charge and may not exceed the line's
    charge amount; the memo then adds tax by strategy, and whatever of the memo
    exceeds the line balance stays unapplied on it (measured). So:

    * ``Ignore`` -- no tax added: up to the balance.
    * ``Calculate`` -- tax added in proportion: the balance's pre-tax share
      (``Balance * ChargeAmount / LineAmount``), rounded down to the
      currency's smallest unit (``places``).
    * ``CopyFromInvoiceLine`` -- the line's whole ``TaxAmount`` is added: the
      balance less that tax.

    Every case is also capped at ``ChargeAmount``.
    """
    balance = _money(line.get("Balance"), places)
    charge = _money(line.get("ChargeAmount"), places)
    tax = _money(line.get("TaxAmount"), places)
    line_amount = _money(line.get("LineAmount"), places) or _money(charge + tax, places)
    effective = line_tax_strategy(line, strategy)
    if effective == "Calculate" and line_amount > 0:
        cap = _floor_amount(balance * charge / line_amount, places)
    elif effective == "CopyFromInvoiceLine" and tax > 0:
        cap = _money(balance - tax, places)
    else:
        cap = balance
    return max(0.0, min(cap, charge)) if charge > 0 else max(0.0, cap)


def credit_with_tax(line: dict, amount: float, strategy: str, places: int) -> float:
    """The memo amount (tax included) that a pre-tax credit of ``amount`` on
    ``line`` makes, rounded UP to the minor unit (a safe upper bound)."""
    import math

    if amount <= 0:
        return 0.0
    charge = _money(line.get("ChargeAmount"), places)
    tax = _money(line.get("TaxAmount"), places)
    line_amount = _money(line.get("LineAmount"), places) or _money(charge + tax, places)
    effective = line_tax_strategy(line, strategy)
    if effective == "Calculate" and charge > 0 and line_amount > 0:
        factor = 10 ** places
        return math.ceil(round(amount * line_amount / charge * factor, 6)) / factor
    if effective == "CopyFromInvoiceLine":
        return _money(amount + tax, places)
    return _money(amount, places)


def allocate_credit(
    amount: float, lines: list[dict], strategy: str, places: int, invoice_open: float
) -> list[tuple[str, float]]:
    """Spread a pre-tax credit over ``lines`` in order, each up to its
    :func:`credit_capacity`, and the whole memo (tax included, per
    :func:`credit_with_tax`) up to the invoice's own Balance
    (``invoice_open``): the lines' balances can add up to more than it.

    Per line the invoice budget left is turned into its pre-tax share with
    the same per-strategy rule the capacity uses (Calculate: in proportion;
    CopyFromInvoiceLine: less the line's tax; Ignore: as is), rounded down.
    """
    remaining = _money(amount, places)
    budget = _money(invoice_open, places)
    out: list[tuple[str, float]] = []
    for line in lines:
        if remaining <= 0 or budget <= 0:
            break
        within = credit_capacity({**line, "Balance": budget}, strategy, places)
        take = _money(min(remaining, credit_capacity(line, strategy, places), within), places)
        if take > 0:
            out.append((line["Id"], take))
            remaining = _money(remaining - take, places)
            budget = _money(budget - credit_with_tax(line, take, strategy, places), places)
    return out


def allocate(
    amount: float, lines: list[dict], capacity, places: int
) -> list[tuple[str, float]]:
    """Spread ``amount`` over ``lines`` in order, each up to ``capacity(line)``.

    Returns ``[(line_id, amount), ...]`` for the lines that receive something.
    The total is ``min(amount, sum of capacities)``.
    """
    remaining = _money(amount, places)
    out: list[tuple[str, float]] = []
    for line in lines:
        if remaining <= 0:
            break
        take = _money(min(remaining, capacity(line)), places)
        if take > 0:
            out.append((line["Id"], take))
            remaining = _money(remaining - take, places)
    return out


def describe_response(result: Any) -> str:
    """A settlement response for an error message, without raw output.

    A body the transport could not decode arrives as ``{"_raw": text}``
    (``SfRestClient._decode``); its text is never shown, only its length --
    the rule ``auth._run_sf`` applies to sf output. JSON ``errors`` are shown.
    """
    if result is None:
        return "an empty response"
    if isinstance(result, dict):
        if "_raw" in result:
            return f"a non-JSON response ({len(str(result['_raw']))} characters, not shown)"
        errors = result.get("errors")
        if errors:
            return f"errors {errors}"
        return f"a response without the expected fields (keys: {sorted(result)})"
    if isinstance(result, list):
        return f"errors {result}"
    return f"a {type(result).__name__} response (not shown)"


def credit_tag(run_id: str) -> str:
    """Description stamped on the harness's credit memo (one per run)."""
    return f"{run_id} credit"


def payment_tag(run_id: str) -> str:
    """GatewayRefNumber stamped on the harness's payment (retry correlation)."""
    return f"{run_id}-PAY"


def build_credit_payload(
    allocations: list[tuple[str, float]],
    run_id: str,
    line_strategies: Optional[dict[str, str]] = None,
    effective_date: Optional[str] = None,
) -> dict:
    """Body for ``POST .../invoices/{id}/actions/credit`` (live-verified shape).

    ``line_strategies`` maps line id -> tax strategy (see
    :func:`line_tax_strategy`); each line carries its own ``taxStrategy`` and
    the top-level one (required) is the first line's.
    """
    if not allocations:
        raise SettlementError("credit", "nothing to credit (no open balance on the chosen lines)")
    strategies = line_strategies or {}
    lines = [
        {
            "invoiceLineId": line_id,
            "amountToCredit": amt,
            "taxStrategy": strategies.get(line_id, "Ignore"),
        }
        for line_id, amt in allocations
    ]
    return {
        "type": "POSTED",
        "taxStrategy": lines[0]["taxStrategy"],
        "effectiveDate": effective_date or _iso_today(),
        "description": credit_tag(run_id),
        "invoiceLines": lines,
    }


def find_credit_memos(client: SfRestClient, invoice_id: str, run_id: str) -> list[dict]:
    """Every memo on ``invoice_id`` carrying this run's tag (newest first).

    A run sends one credit, so more than one row means the invoice was
    credited twice; callers fail on it.
    """
    return client.query(
        "SELECT Id, Status, Balance, TotalAmountWithTax FROM CreditMemo "
        f"WHERE ReferenceEntityId = '{invoice_id}' "
        f"AND Description = '{credit_tag(run_id)}' ORDER BY CreatedDate DESC"
    )


CANNOT_SETTLE = "This run cannot settle; start a new run."


def get_credit_memo(client: SfRestClient, memo_id: str) -> Optional[dict]:
    """The credit memo with ``memo_id`` (by Id, not by tag), or ``None``."""
    rows = client.query(
        "SELECT Id, Status, Balance, TotalAmountWithTax FROM CreditMemo "
        f"WHERE Id = '{memo_id}'"
    )
    return rows[0] if rows else None


def find_credit_memo(client: SfRestClient, invoice_id: str, run_id: str) -> Optional[dict]:
    """This run's credit memo, or ``None``; two memos under the tag raise."""
    rows = find_credit_memos(client, invoice_id, run_id)
    if len(rows) > 1:
        raise SettlementError(
            "credit",
            f"{len(rows)} credit memos carry this run's tag '{credit_tag(run_id)}' "
            f"({', '.join(r['Id'] for r in rows)}): the invoice was credited more than "
            f"once. {CANNOT_SETTLE}",
            record_id=invoice_id,
        )
    return rows[0] if rows else None


def api_error_text(body: str) -> str:
    """A server error body for people (``auth.render_error_body``): JSON
    error codes and messages; any non-JSON body by its length only."""
    from .auth import render_error_body

    return render_error_body(body)


def submit_credit(client: SfRestClient, invoice_id: str, body: dict) -> dict:
    """POST the credit action once. Async: success + requestIdentifier, empty statusURL.

    Sent without transport retries: the action has no idempotency key, so a
    5xx after the server committed would credit twice. Any ``SfApiError``
    propagates; the caller classifies it (a 4xx created nothing).
    """
    result = client.post(
        f"/services/data/v{client.api_version}/commerce/invoicing/invoices/"
        f"{invoice_id}/actions/credit",
        body,
        retry=False,
    )
    if not isinstance(result, dict) or not result.get("success"):
        # A 2xx is never a refusal: the action may have been accepted. The
        # caller keeps credit_submitted and looks for the memo by its tag.
        raise SettlementError(
            "credit", f"credit answered 2xx without success: {describe_response(result)}",
            record_id=invoice_id,
        )
    return result


def poll_credit_memo(
    client: SfRestClient, invoice_id: str, run_id: str, timeout: int = 180
) -> dict:
    """Wait for the credit memo to reach Posted; return its row.

    The memo appears Pending right after the POST and turns Posted (applied)
    a few seconds later. Error/Canceled/Voided fail for good: the run sends
    one credit and never another.
    """
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        memo = find_credit_memo(client, invoice_id, run_id)
        if memo is not None:
            status = memo.get("Status")
            if status in _CREDIT_MEMO_DONE:
                return memo
            if status in _CREDIT_MEMO_FAIL:
                raise SettlementError(
                    "credit", f"credit memo in {status}. {CANNOT_SETTLE}", record_id=memo["Id"]
                )
        time.sleep(_POLL_INTERVAL)
    raise SettlementError(
        "credit", f"credit memo not Posted within {timeout}s", record_id=invoice_id
    )


def _unreversed(rows: list[dict], flag: str, what: str) -> list[dict]:
    """``rows`` when none was reversed; otherwise fail the stage.

    Unapplying or voiding keeps the original ``Applied`` row, flags it
    (``UnappliedStatus`` on the line junctions, ``HasBeenUnapplied`` on the
    header ones = ``Yes``) and adds an ``Unapplied`` row. The settlement stages
    do not compute amounts across a reversal (``cli unapply`` takes only a
    finished settlement, which no step can advance), so
    any such row means the amounts they read back can no longer be trusted.
    """
    for r in rows:
        if r.get("Type") != "Applied" or r.get(flag) == "Yes":
            raise SettlementError(
                what,
                f"an application was reversed (row {r.get('Id')}: "
                f"Type {r.get('Type')}, {flag} {r.get(flag)}). {CANNOT_SETTLE}",
            )
    return rows


def read_credit_applications(
    client: SfRestClient, memo_ids: list[str], invoice_id: str
) -> dict:
    """Application rows for ``memo_ids`` on ``invoice_id``, at both levels.

    Returns ``{"line": [...], "header": [...]}`` of ``{"Id", "Amount"}`` rows.
    Applications of the same memo to any other invoice are not counted. Every
    row is read (any ``Type``); a reversed one fails (:func:`_unreversed`).
    """
    if not memo_ids:
        return {LEVEL_LINE: [], LEVEL_HEADER: []}
    in_list = ", ".join(f"'{i}'" for i in memo_ids)
    line_rows = client.query(
        "SELECT Id, Amount, InvoiceLineId, Type, UnappliedStatus FROM CreditMemoLineInvoiceLine "
        f"WHERE CreditMemoLine.CreditMemoId IN ({in_list}) "
        f"AND InvoiceLine.InvoiceId = '{invoice_id}'"
    )
    header_rows = client.query(
        "SELECT Id, Amount, InvoiceId, Type, HasBeenUnapplied FROM CreditMemoInvApplication "
        f"WHERE CreditMemoId IN ({in_list}) AND InvoiceId = '{invoice_id}'"
    )
    return {
        LEVEL_LINE: _unreversed(line_rows, "UnappliedStatus", "credit"),
        LEVEL_HEADER: _unreversed(header_rows, "HasBeenUnapplied", "credit"),
    }



# ---------------------------------------------------------------------------
# Unapply, at Line Level and at Header Level. Measured live on
# 264 (docs/contracts-billing-settlement.md, "Unapply" and "Header Level"):
# each call is synchronous, takes no amount (an unapply is always whole), keeps
# the original row (Type Applied, Amount unchanged, its unapplied flag Yes) and
# adds a positive Type Unapplied row pointing at it. A second unapply of the
# same row is refused with HTTP 400 and writes nothing.
# ---------------------------------------------------------------------------
# (kind, level) -> (object, source field, unapplied flag, field naming the reversed row)
UNAPPLY_OBJECTS = {
    ("payment", LEVEL_LINE): ("PaymentLineInvoiceLine", "PaymentId", "UnappliedStatus",
                              "RelatedPaymentLineInvcLineId"),
    ("credit", LEVEL_LINE): ("CreditMemoLineInvoiceLine", "CreditMemoLineId", "UnappliedStatus",
                             "RelatedCrMemoLineInvcLineId"),
    ("payment", LEVEL_HEADER): ("PaymentLineInvoice", "PaymentId", "HasBeenUnapplied",
                                "AssociatedPaymentLineId"),
    ("credit", LEVEL_HEADER): ("CreditMemoInvApplication", "CreditMemoId", "HasBeenUnapplied",
                               "AssociatedLineId"),
}


def read_applications(client: SfRestClient, kind: str, row_ids: list[str]) -> list[dict]:
    """The application rows ``row_ids`` of ``kind`` (payment|credit), at either level.

    Each row comes back with ``_level`` (``line``/``header``) and ``_unapplied``
    (its level's unapplied flag is ``Yes``) added.
    """
    if not row_ids:
        return []
    in_list = ", ".join(f"'{i}'" for i in row_ids)
    out: list[dict] = []
    for level in (LEVEL_LINE, LEVEL_HEADER):
        obj, source, flag, _related = UNAPPLY_OBJECTS[(kind, level)]
        for row in client.query(
            f"SELECT Id, Amount, Type, {flag}, {source} FROM {obj} WHERE Id IN ({in_list})"
        ):
            out.append({**row, "_level": level, "_unapplied": row.get(flag) == "Yes"})
    return out


def find_unapplied_row(client: SfRestClient, kind: str, row_id: str,
                       level: str = LEVEL_LINE) -> Optional[str]:
    """The Type Unapplied row that reverses ``row_id``, if any (its pointer field)."""
    obj, _source, _flag, related = UNAPPLY_OBJECTS[(kind, level)]
    rows = client.query(
        f"SELECT Id FROM {obj} WHERE {related} = '{row_id}' AND Type = 'Unapplied'"
    )
    return rows[0]["Id"] if rows else None


def unapply_payment_line(client: SfRestClient, payment_id: str, row_id: str) -> str:
    """Unapply one PaymentLineInvoiceLine or PaymentLineInvoice (the same endpoint at
    both levels); return the new Unapplied row's Id."""
    result = client.post(
        f"/services/data/v{client.api_version}/commerce/billing/payments/{payment_id}"
        f"/paymentlines/{row_id}/actions/unapply",
        {"comments": "unapplied by the transaction data harness"},
        retry=False,
    )
    new_id = result.get("id") if isinstance(result, dict) else None
    if not new_id:
        raise SettlementError(
            "unapply", f"payment line unapply returned no row id: {result}", record_id=row_id
        )
    return new_id


def unapply_credit_line(client: SfRestClient, row_id: str) -> str:
    """Unapply one CreditMemoLineInvoiceLine; return the new Unapplied row's Id."""
    result = client.post(
        f"/services/data/v{client.api_version}/commerce/invoicing/"
        f"credit-memo-line-invoice-line/{row_id}/actions/unapply",
        {},
        retry=False,
    )
    ok = isinstance(result, dict) and result.get("success")
    new_id = result.get("creditMemoLineInvoiceLineId") if ok else None
    if not new_id:
        raise SettlementError(
            "unapply", f"credit memo line unapply failed: {result}", record_id=row_id
        )
    return new_id


def unapply_credit_header(client: SfRestClient, row_id: str) -> str:
    """Unapply one CreditMemoInvApplication; return the new Unapplied row's Id."""
    result = client.post(
        f"/services/data/v{client.api_version}/commerce/invoicing/"
        f"credit-memo-inv-applications/{row_id}/actions/unapply",
        {},
        retry=False,
    )
    ok = isinstance(result, dict) and result.get("success")
    new_id = result.get("id") if ok else None
    if not new_id:
        raise SettlementError(
            "unapply", f"credit memo unapply failed: {result}", record_id=row_id
        )
    return new_id


# Rule-based application: one call applies an account's open
# payments and credits to its invoices by the rules in Billing Settings.
# Measured 2026-11-26 (264, Line Level): see contracts-billing-settlement.md
# -> Rule-based application.

_ACCOUNT_ID_RE = re.compile(r"001[A-Za-z0-9]{12}(?:[A-Za-z0-9]{3})?")

# (kind, object, account filter, source field, invoice field) for each
# application object; a dotted field is read through its relationship.
_ACCOUNT_APPLICATIONS = (
    ("payment", "PaymentLineInvoiceLine", "Payment.AccountId", "PaymentId",
     "InvoiceLine.InvoiceId"),
    ("credit", "CreditMemoLineInvoiceLine", "CreditMemoLine.CreditMemo.BillingAccountId",
     "CreditMemoLine.CreditMemoId", "InvoiceLine.InvoiceId"),
    ("payment", "PaymentLineInvoice", "Payment.AccountId", "PaymentId", "InvoiceId"),
    ("credit", "CreditMemoInvApplication", "CreditMemo.BillingAccountId", "CreditMemoId",
     "InvoiceId"),
)


def _dotted(row: dict, path: str) -> Any:
    for part in path.split("."):
        row = row.get(part) if isinstance(row, dict) else None
    return row


def resolve_account_id(client: SfRestClient, account: str) -> str:
    """The Id of the Account named ``account``, or of the Account Id ``account``."""
    by_id = bool(_ACCOUNT_ID_RE.fullmatch(account))
    if by_id:
        rows = client.query(f"SELECT Id FROM Account WHERE Id = '{account}'")
    else:
        escaped = _sql_escape(account)
        rows = client.query(f"SELECT Id FROM Account WHERE Name = '{escaped}'")
    if by_id and not rows:
        raise SettlementError("apply-rules", f"Account {account} was not found or is "
                              "not readable in this org")
    if len(rows) != 1:
        found = "no account" if not rows else f"{len(rows)} accounts"
        raise SettlementError("apply-rules", f"{found} found for {account!r}; "
                              "pass the Account Id")
    return rows[0]["Id"]


def read_account_applications(client: SfRestClient, account_id: str) -> list[dict]:
    """Every application row of the account's payments and credit memos, line and header.

    Read whatever the payment's or memo's balance, so a row written on any of
    them shows. Each row comes back as ``{"id", "object", "kind", "source_id",
    "invoice_id", "amount", "type"}``.
    """
    out: list[dict] = []
    for kind, obj, account_field, source, invoice in _ACCOUNT_APPLICATIONS:
        rows = client.query(f"SELECT Id, Amount, Type, {source}, {invoice} FROM {obj} "
                            f"WHERE {account_field} = '{account_id}'")
        for row in rows:
            out.append({"id": row["Id"], "object": obj, "kind": kind,
                        "source_id": _dotted(row, source),
                        "invoice_id": _dotted(row, invoice),
                        "amount": row.get("Amount"), "type": row.get("Type")})
    return out


def apply_rules(client: SfRestClient, account_id: str,
                target_date: Optional[str] = None) -> dict:
    """Call the rule-based application once (no transport retry); return its response.

    Refuses (``SettlementError``) a response that is not the measured shape:
    ``isSuccess`` a boolean, ``appliedRules`` absent, null or a list of
    strings, ``rulesApplicationSummary`` absent, null or an object whose
    application counts are absent, null or integers (on success: an object with
    both counts as integers, as every measured success had), ``errors`` absent,
    null or a list.
    """
    body = {"accountId": account_id}
    if target_date:
        body["targetDate"] = target_date
    result = client.post(
        f"/services/data/v{client.api_version}/revenue/billing/transactions/actions/apply",
        body, retry=False,
    )
    if not isinstance(result, dict) or "_raw" in result:
        raise SettlementError("apply-rules",
                              f"rules application answered {describe_response(result)}")
    rules = result.get("appliedRules")
    summary = result.get("rulesApplicationSummary")
    if (not isinstance(result.get("isSuccess"), bool)
            or not (rules is None or (isinstance(rules, list)
                                      and all(isinstance(r, str) for r in rules)))
            or not (summary is None or isinstance(summary, dict))
            or (isinstance(summary, dict) and any(
                (c := summary.get(k)) is not None and (not isinstance(c, int) or isinstance(c, bool))
                for k in ("totalPaymentApplications", "totalCreditMemoApplications")))
            or (result.get("isSuccess") is True and not (
                isinstance(summary, dict) and all(
                    isinstance(summary.get(k), int)
                    for k in ("totalPaymentApplications", "totalCreditMemoApplications"))))
            or not (result.get("errors") is None or isinstance(result.get("errors"), list))):
        raise SettlementError(
            "apply-rules", "rules application answered an unexpected shape "
            f"(isSuccess {result.get('isSuccess')!r}, appliedRules {type(rules).__name__}, "
            f"rulesApplicationSummary {type(summary).__name__}; "
            f"errors {result.get('errors')})")
    return result


# Standalone credit memo: generate a Draft memo for an account (no
# order or invoice behind it), post it, apply it to an invoice. Measured
# 2026-11-28 (264, Line Level): see contracts-billing-settlement.md ->
# Standalone credit memo. Each call is sent once (no transport retry).

def first_invoice_product(client: SfRestClient, invoice_id: str) -> Optional[str]:
    """The Product2Id of the invoice's first Charge line that has one, or None."""
    rows = client.query(
        "SELECT Product2Id FROM InvoiceLine "
        f"WHERE InvoiceId = '{invoice_id}' AND Type = 'Charge' AND Product2Id != null "
        "ORDER BY Id LIMIT 1"
    )
    return rows[0]["Product2Id"] if rows else None


def generate_credit_memo(client: SfRestClient, account_id: str, product_id: str,
                         amount: float, description: str,
                         currency: Optional[str] = None) -> None:
    """POST the standalone credit memo generate action for one Draft charge line.

    Async: the measured answer is ``success`` and a ``requestIdentifier``, no
    memo id; find the memo by its ``description`` (:func:`find_tagged_credit_memo`).
    """
    body: dict[str, Any] = {
        "billingAccountId": account_id,
        "type": "Draft",
        "description": description,
        "taxStrategy": "Ignore",
        "charges": [{"chargeAmount": amount, "productId": product_id}],
    }
    if currency:
        body["currencyIsoCode"] = currency
    result = client.post(
        f"/services/data/v{client.api_version}/commerce/invoicing/credit-memos/actions/generate",
        body, retry=False,
    )
    if not isinstance(result, dict) or not result.get("success"):
        raise SettlementError("credit-memo",
                              f"generate answered {describe_response(result)}")


def find_tagged_credit_memo(client: SfRestClient, account_id: str,
                            description: str) -> Optional[dict]:
    """The account's credit memo carrying ``description``, or None; two raise."""
    rows = client.query(
        "SELECT Id, Status, Balance, TotalAmountWithTax FROM CreditMemo "
        f"WHERE BillingAccountId = '{account_id}' "
        f"AND Description = '{_sql_escape(description)}'"
    )
    if len(rows) > 1:
        raise SettlementError("credit-memo", f"{len(rows)} credit memos carry "
                              f"{description!r}: {', '.join(r['Id'] for r in rows)}")
    return rows[0] if rows else None


def wait_credit_memo(client: SfRestClient, find: Callable[[], Optional[dict]],
                     status: str, timeout: int = 180) -> dict:
    """Poll ``find()`` until the memo is in ``status``; Error, Canceled or Voided fail."""
    deadline = time.monotonic() + timeout
    memo = None
    while True:
        memo = find()
        if memo is not None and memo.get("Status") == status:
            return memo
        if memo is not None and memo.get("Status") in _CREDIT_MEMO_FAIL:
            raise SettlementError("credit-memo", f"credit memo in {memo['Status']}",
                                  record_id=memo["Id"])
        if time.monotonic() >= deadline:
            break
        time.sleep(_POLL_INTERVAL)
    seen = f"it is {memo['Status']}" if memo else "it did not appear"
    raise SettlementError("credit-memo", f"credit memo not {status} within {timeout}s "
                          f"({seen})", record_id=memo["Id"] if memo else None)


def post_credit_memo(client: SfRestClient, memo_id: str) -> None:
    """POST the Draft memo to Posted (async: ``success`` and a tracker ``statusURL``)."""
    result = client.post(
        f"/services/data/v{client.api_version}/commerce/invoicing/credit/collection/actions/post",
        {"creditMemoIds": [memo_id]}, retry=False,
    )
    if not isinstance(result, dict) or not result.get("success"):
        raise SettlementError("credit-memo", f"post answered {describe_response(result)}",
                              record_id=memo_id)


def apply_credit_memo(client: SfRestClient, memo_id: str, invoice_id: str,
                      amount: float) -> list[dict]:
    """Apply ``amount`` of the memo to the invoice (by its id); return the results.

    Synchronous. At Line Level the platform wrote a ``CreditMemoLineInvoiceLine``
    and answered ``applyCreditResults`` of ``{appliedToId: <invoice line>, id:
    <row>, success}``. Any result without ``success`` raises.
    """
    result = client.post(
        f"/services/data/v{client.api_version}/commerce/invoicing/credit-memos/"
        f"{memo_id}/actions/apply",
        {"applications": [{"appliedToId": invoice_id, "amount": amount}]}, retry=False,
    )
    results = result.get("applyCreditResults") if isinstance(result, dict) else None
    if (not isinstance(results, list) or not results
            or not all(isinstance(r, dict) and r.get("success") for r in results)):
        raise SettlementError("credit-memo", f"apply answered {describe_response(result)}",
                              record_id=memo_id)
    return results


# Invoice write-off: the platform writes off a Posted invoice's open
# balance with a credit memo it creates, posts and applies. Measured 2026-11-28
# (264, Line Level): see contracts-billing-settlement.md -> Invoice write-off.
# The call is sent once (no transport retry).

def write_off_invoice(client: SfRestClient, invoice_id: str, reason_code: str,
                      reason: str) -> None:
    """POST the write-off action for one invoice.

    Async: the measured answer is HTTP 201 with ``result: [{invoiceId, success,
    requestIdentifier, errors}]``. A refused invoice answers ``success`` false with
    ``errors.errorMessage`` (nothing is written); that raises with the message. The
    ``reason`` becomes the memo's ``Description``; ``reasonCode`` must be a value of
    the Credit Memo Reason Code picklist.
    """
    result = client.post(
        f"/services/data/v{client.api_version}/commerce/invoicing/invoices/actions/write-off",
        {"invoices": [{"invoiceId": invoice_id, "reasonCode": reason_code,
                       "reason": reason}]},
        retry=False,
    )
    items = result.get("result") if isinstance(result, dict) else None
    item = items[0] if isinstance(items, list) and len(items) == 1 else None
    if isinstance(item, dict) and item.get("success"):
        return
    errors = item.get("errors") if isinstance(item, dict) else None
    message = errors.get("errorMessage") if isinstance(errors, dict) else None
    raise SettlementError("write-off", f"refused: {message}" if message
                          else f"answered {describe_response(result)}", record_id=invoice_id)


def wait_write_off(client: SfRestClient, invoice_id: str,
                   find: Callable[[], Optional[dict]], timeout: int = 180) -> dict:
    """Poll until the memo ``find()`` returns is Posted with Balance 0 and the
    invoice's ``WriteOffStatus`` is Completed; return the memo.

    Measured order: WriteOffStatus InProgress and the memo Pending, then the memo
    Posted, then the invoice Completed with the memo applied (about 4 s). A Failed
    write-off or a failed memo raises.
    """
    deadline = time.monotonic() + timeout
    memo = status = None
    while True:
        memo = find()
        rows = client.query(f"SELECT WriteOffStatus FROM Invoice WHERE Id = '{invoice_id}'")
        status = rows[0].get("WriteOffStatus") if rows else None
        if status == "Failed":
            raise SettlementError("write-off", "WriteOffStatus Failed", record_id=invoice_id)
        if memo is not None and memo.get("Status") in _CREDIT_MEMO_FAIL:
            raise SettlementError("write-off", f"credit memo in {memo['Status']}",
                                  record_id=memo["Id"])
        if (memo is not None and memo.get("Status") == "Posted"
                and not memo.get("Balance") and status == "Completed"):
            return memo
        if time.monotonic() >= deadline:
            break
        time.sleep(_POLL_INTERVAL)
    seen = (f"credit memo {memo['Status']} with Balance {memo.get('Balance')}" if memo
            else "no credit memo")
    raise SettlementError("write-off", f"not written off within {timeout}s ({seen}, "
                          f"WriteOffStatus {status})",
                          record_id=memo["Id"] if memo else invoice_id)


# Refunds without a payment gateway. Measured 2026-11-28 (264, Line
# Level): see contracts-billing-settlement.md -> Refunds without a gateway. The
# gateway routes (RLM_RefundController's ConnectApi.Payments.refund, and the
# unreferenced-refunds process action, which needs a SavedPaymentMethod) refuse a
# payment or account with no gateway, so the harness records an External refund and
# applies it. Every call is sent once (no transport retry).

def create_refund(client: SfRestClient, account_id: str, amount: float, tag: str,
                  currency: Optional[str] = None, payment_id: Optional[str] = None) -> str:
    """Insert a Processed, External Refund; return its id.

    Referenced (``PaymentId`` set, required for that type) or NonReferenced. The
    platform sets ``Balance`` to ``Amount`` and leaves it until a row applies it.
    ``tag`` goes in ``GatewayRefNumber`` so a lost answer can be looked up.
    """
    body: dict[str, Any] = {
        "AccountId": account_id,
        "Amount": amount,
        "Type": "Referenced" if payment_id else "NonReferenced",
        "ProcessingMode": "External",
        "Status": "Processed",
        "GatewayRefNumber": tag,
        "Comments": f"Transaction Data Harness refund ({tag})",
        "EffectiveDate": f"{_iso_today()}T00:00:00.000Z",
    }
    if payment_id:
        body["PaymentId"] = payment_id
    if currency:
        body["CurrencyIsoCode"] = currency
    result = client.post(_sobject_path(client, "Refund"), body, retry=False)
    if not isinstance(result, dict) or not result.get("success") or not result.get("id"):
        raise SettlementError("refund", f"refund create answered without an id: "
                              f"{describe_response(result)}")
    return result["id"]


def fetch_with_currency(client: SfRestClient, obj: str, fields: str,
                        record_id: str) -> Optional[dict]:
    """One record's ``fields`` plus ``CurrencyIsoCode`` when the org has it, or None.

    As :func:`fetch_invoice_header`: retried without the currency only when the
    org says the column does not exist.
    """
    from .auth import SfApiError

    try:
        rows = client.query(f"SELECT {fields}, CurrencyIsoCode FROM {obj} "
                            f"WHERE Id = '{record_id}'")
    except SfApiError as exc:
        if not is_missing_column(exc, "CurrencyIsoCode"):
            raise
        rows = client.query(f"SELECT {fields} FROM {obj} WHERE Id = '{record_id}'")
    return rows[0] if rows else None


def apply_refund_to_payment(client: SfRestClient, refund_id: str, payment_id: str,
                            amount: float) -> str:
    """Apply ``amount`` of the refund to the payment; return the RefundLinePayment id.

    Synchronous; measured answer ``{appliedDate, id}``. A refusal (more than the
    payment's or the refund's balance, a refund not Processed) raises with the
    platform's message.
    """
    from .auth import SfApiError

    try:
        result = client.post(
            f"/services/data/v{client.api_version}/commerce/billing/refunds/"
            f"{refund_id}/actions/apply",
            {"appliedToId": payment_id, "amount": amount,
             "comments": "Transaction Data Harness refund"},
            retry=False,
        )
    except SfApiError as exc:
        if not is_api_refusal(exc):
            raise
        raise SettlementError("refund", f"apply refused: {exc.detail}",
                              record_id=refund_id) from exc
    if not isinstance(result, dict) or not result.get("id"):
        raise SettlementError("refund", f"apply answered {describe_response(result)}",
                              record_id=refund_id)
    return result["id"]


def refundable_memo_lines(client: SfRestClient, memo_id: str) -> list[dict]:
    """The memo's lines with a balance above 0, in Id order."""
    return client.query(
        f"SELECT Id, Balance FROM CreditMemoLine WHERE CreditMemoId = '{memo_id}' "
        "AND Balance > 0 ORDER BY Id"
    )


def apply_refund_to_memo_line(client: SfRestClient, refund_id: str, line_id: str,
                              amount: float, currency: Optional[str] = None) -> str:
    """Insert a CreditMemoLineRefund (Applied) for ``amount``; return its id.

    The Line Level row (measured); the platform refuses more than the line's or the
    refund's balance, a memo not Posted, a refund not Processed, and a Referenced
    refund (those apply to payments only).
    """
    body: dict[str, Any] = {
        "CreditMemoLineId": line_id, "RefundId": refund_id, "Amount": amount,
        "Type": "Applied", "UnappliedStatus": "No",
        "AppliedDateTime": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z"),
    }
    if currency:
        body["CurrencyIsoCode"] = currency
    result = client.post(_sobject_path(client, "CreditMemoLineRefund"), body, retry=False)
    if not isinstance(result, dict) or not result.get("success") or not result.get("id"):
        raise SettlementError("refund", f"credit memo line refund answered "
                              f"{describe_response(result)}", record_id=refund_id)
    return result["id"]


# Invoice scheduler runs and payment schedules. Measured 2026-11-28
# (264, Line Level): see contracts-billing-settlement.md -> Invoice scheduler runs
# and Payment schedules. A scheduler can't be deleted, so the harness creates one
# only for an account that has a billing schedule to invoice. Every write is sent
# once (no transport retry).

INVOICE_RUN_DONE = ("Completed", "Failed", "Stopped", "Canceled")


def invoice_run_candidates(client: SfRestClient, account_id: str,
                           target_date: str) -> list[dict]:
    """The account's billing schedules a run up to ``target_date`` may invoice.

    Ready for invoicing, a next billing date on or before the target date, a period
    amount above 0, and no line on a Draft invoice: a run skipped the 0 ones and one
    whose period a Draft invoice held (measured).
    """
    return client.query(
        "SELECT Id, BillingScheduleNumber, NextBillingDate, BillingPeriodAmount "
        f"FROM BillingSchedule WHERE BillingAccountId = '{account_id}' "
        f"AND Status = 'ReadyForInvoicing' AND NextBillingDate <= {target_date} "
        "AND BillingPeriodAmount > 0 AND Id NOT IN (SELECT BillingScheduleId FROM "
        "InvoiceLine WHERE Invoice.Status = 'Draft') ORDER BY BillingScheduleNumber"
    )


def start_invoice_run(client: SfRestClient, name: str, account_id: str, target_date: str,
                      invoice_date: str, posted: bool) -> str:
    """Create an Active, Once invoice scheduler that starts now, for one account.

    The only filter is ``BillingSchedule.BillingAccount`` equal to the account. The
    platform sets the start to the next minute in the user's time zone; the
    scheduler goes Inactive after its run. Return the BillingBatchScheduler id.
    """
    from .auth import SfApiError

    body = {
        "schedulerName": name,
        "status": "Active",
        "invoiceStatus": "Posted" if posted else "Draft",
        "frequencyCadence": "Once",
        "frequencyCadenceOptions": {"shouldStartRunImmediately": True},
        "targetDate": target_date,
        "invoiceDate": invoice_date,
        "filterCriteria": [{
            "objectName": "BillingSchedule", "fieldName": "BillingAccount",
            "operation": "Equals", "value": account_id, "criteriaSequence": 1,
        }],
    }
    try:
        result = client.post(
            f"/services/data/v{client.api_version}/commerce/invoicing/invoice-schedulers",
            body, retry=False)
    except SfApiError as exc:
        if not is_api_refusal(exc):
            raise
        raise SettlementError("invoice-run", f"scheduler create refused: {exc.detail}") from exc
    scheduler = result.get("billingBatchScheduler") if isinstance(result, dict) else None
    if not isinstance(scheduler, dict) or not scheduler.get("id"):
        raise SettlementError("invoice-run", f"scheduler create answered "
                              f"{describe_response(result)}")
    return scheduler["id"]


def wait_invoice_run(client: SfRestClient, scheduler_id: str, timeout: int = 300) -> dict:
    """Poll the scheduler's InvoiceBatchRun until it is done; return it.

    The run appears when it starts (measured within about a minute) and was
    Completed within seconds. A run not done in time raises.
    """
    soql = ("SELECT Id, Status, StatusSubtype, TotalFilteredBillingSchedules, "
            "TotalBillingSchedulesFailed, TotalInvoicesGenerated, TotalInvoicesFailed, "
            "TotalPostedInvoices, TotalDraftInvoices FROM InvoiceBatchRun "
            f"WHERE BillingBatchSchedulerId = '{scheduler_id}' ORDER BY CreatedDate")
    deadline = time.monotonic() + timeout
    run = None
    while True:
        rows = client.query(soql)
        run = rows[-1] if rows else None
        if run is not None and run.get("Status") in INVOICE_RUN_DONE:
            return run
        if time.monotonic() >= deadline:
            break
        time.sleep(_POLL_INTERVAL)
    seen = f"run {run['Id']} {run.get('Status')}" if run else "no run yet"
    raise SettlementError("invoice-run", f"the run was not done within {timeout}s ({seen})",
                          record_id=scheduler_id)


def read_run_invoices(client: SfRestClient, run_id: str) -> list[dict]:
    """The invoices an invoice batch run made, in Id order."""
    return client.query(
        "SELECT Id, Status, BillingAccountId, TotalAmountWithTax, Balance FROM Invoice "
        f"WHERE InvoiceBatchRunId = '{run_id}' ORDER BY Id"
    )


def read_invoice_payment_schedules(client: SfRestClient, invoice: dict) -> list[dict]:
    """The invoice's Draft or Open payment schedules: the one it names
    (``PaymentScheduleId``, the automatic schedule) or one whose
    ``ReferenceEntityId`` is the invoice (a hand-made schedule)."""
    named = invoice.get("PaymentScheduleId")
    where = f"ReferenceEntityId = '{invoice['Id']}'"
    if named:
        where = f"(Id = '{named}' OR {where})"
    return client.query(
        "SELECT Id, Status, TotalRequestedAmount FROM PaymentSchedule "
        f"WHERE {where} AND Status IN ('Draft', 'Open') ORDER BY Id"
    )


def create_payment_schedule(client: SfRestClient, invoice_id: str, account_id: str,
                            amount: float, tag: str, currency: Optional[str] = None) -> str:
    """Insert a Draft PaymentSchedule for the invoice; return its id.

    Refused (measured) when the invoice already has a Draft or Open schedule, or for
    more than the invoice balance.
    """
    body: dict[str, Any] = {
        "ReferenceEntityId": invoice_id, "TotalRequestedAmount": amount, "Status": "Draft",
        "DefaultPaymentAccountId": account_id,
        "Comments": f"Transaction Data Harness payment schedule ({tag})",
    }
    if currency:
        body["CurrencyIsoCode"] = currency
    result = client.post(_sobject_path(client, "PaymentSchedule"), body, retry=False)
    if not isinstance(result, dict) or not result.get("success") or not result.get("id"):
        raise SettlementError("payment-schedule", f"payment schedule create answered "
                              f"{describe_response(result)}", record_id=invoice_id)
    return result["id"]


def create_payment_schedule_item(client: SfRestClient, schedule_id: str, amount: float,
                                 target_date: str, tag: str,
                                 currency: Optional[str] = None) -> str:
    """Insert one Draft PaymentScheduleItem; return its id.

    It stays Draft: Ready for Processing needs an Open schedule and a saved payment
    method, which needs a payment gateway (measured).
    """
    body: dict[str, Any] = {
        "PaymentScheduleId": schedule_id, "RequestedAmount": amount,
        "TargetPaymentProcessingDate": target_date, "Status": "Draft",
        "Comments": f"Transaction Data Harness payment schedule item ({tag})",
    }
    if currency:
        body["CurrencyIsoCode"] = currency
    result = client.post(_sobject_path(client, "PaymentScheduleItem"), body, retry=False)
    if not isinstance(result, dict) or not result.get("success") or not result.get("id"):
        raise SettlementError("payment-schedule", f"payment schedule item create answered "
                              f"{describe_response(result)}", record_id=schedule_id)
    return result["id"]


def build_payment_record(
    account_id: str,
    amount: float,
    run_id: str,
    currency: Optional[str] = None,
    *,
    places: int,
) -> dict:
    """Payment sObject body: an External, Processed Sale (no gateway needed).

    ``Amount`` is rounded to the currency's decimal places (``places``).
    """
    body = {
        "AccountId": account_id,
        "Amount": _money(amount, places),
        "Status": "Processed",
        "Type": "Sale",
        "ProcessingMode": "External",
        "GatewayRefNumber": payment_tag(run_id),
        "Comments": f"Transaction Data Harness payment ({run_id})",
        "EffectiveDate": f"{_iso_today()}T00:00:00.000Z",
    }
    if currency:
        body["CurrencyIsoCode"] = currency
    return body


def find_payment(client: SfRestClient, account_id: str, run_id: str) -> Optional[str]:
    """This run's payment (``GatewayRefNumber`` tag), or ``None``.

    A run creates one payment; two under the tag fail, naming the later
    one(s) so the operator can cancel them.
    """
    rows = client.query(
        f"SELECT Id FROM Payment WHERE AccountId = '{account_id}' "
        f"AND GatewayRefNumber = '{payment_tag(run_id)}' ORDER BY CreatedDate"
    )
    if len(rows) > 1:
        stray = ", ".join(r["Id"] for r in rows[1:])
        raise SettlementError(
            "payment",
            f"{len(rows)} payments carry this run's tag '{payment_tag(run_id)}' "
            f"(first {rows[0]['Id']}; stray {stray}: cancel it in the org). {CANNOT_SETTLE}",
        )
    return rows[0]["Id"] if rows else None


def create_payment(client: SfRestClient, body: dict) -> str:
    """Insert the Payment record once (no transport retry).

    Any ``SfApiError`` propagates; the caller classifies it. A 2xx without
    an id raises ``SettlementError`` (outcome unknown).
    """
    result = client.post(_sobject_path(client, "Payment"), body, retry=False)
    if not isinstance(result, dict) or not result.get("success") or not result.get("id"):
        raise SettlementError(
            "payment", f"payment create answered without an id: {describe_response(result)}"
        )
    log.info("payment %s created (%s)", result["id"], body.get("Amount"))
    return result["id"]


def build_payment_apply_payload(
    applied_to_id: str,
    amount: float,
    run_id: str,
    account_id: Optional[str] = None,
    *,
    places: int,
) -> dict:
    """Body for ``POST .../payments/{id}/actions/apply`` (live-verified shape).

    ``appliedToId`` is an InvoiceLine id at Line Level and the Invoice id at
    Header Level; the action refuses the wrong one. ``amount`` is rounded to
    the currency's decimal places (``places``).
    """
    body = {
        "appliedToId": applied_to_id,
        "amount": _money(amount, places),
        "effectiveDate": f"{_iso_today()}T00:00:00.000Z",
        "comments": f"Transaction Data Harness ({run_id})",
    }
    if account_id:
        body["associatedAccountId"] = account_id
    return body


def apply_payment(client: SfRestClient, payment_id: str, body: dict) -> str:
    """Apply a payment once; synchronous. Returns the application record id.

    No transport retry: a 5xx after the apply committed would apply twice.
    The caller re-reads what is applied and applies only the remainder. A
    refusal (HTTP 4xx, either transport) becomes a ``LifecycleError``; ``INVALID_FIELD`` (an
    Invoice id at Line Level, or an InvoiceLine id at Header Level) is
    reported as a likely wrong application level.
    """
    from .auth import SfApiError

    try:
        result = client.post(
            f"/services/data/v{client.api_version}/commerce/billing/payments/"
            f"{payment_id}/actions/apply",
            body,
            retry=False,
        )
    except SfApiError as exc:
        if not is_api_refusal(exc):
            raise
        detail = exc.detail
        if "INVALID_FIELD" in (exc.body or "") and "appliedToId" in (exc.body or ""):
            raise SettlementError(
                "payment",
                f"apply refused ({detail}). The recorded application level is "
                "likely wrong for this org; it cannot change once the payment is "
                "planned: start a new run with settlement.application_level pinned "
                f"to the other level. {_partly_applied(payment_id)}",
                record_id=payment_id,
            ) from exc
        raise SettlementError(
            "payment",
            f"apply refused: {detail}. {_partly_applied(payment_id)}",
            record_id=payment_id,
        ) from exc
    if not isinstance(result, dict) or not result.get("id"):
        # A 2xx that may have committed: not a refusal. The caller turns it
        # into the rerun message (a rerun re-reads what was applied).
        raise UnknownApplyOutcome(
            "payment", f"apply returned no id: {describe_response(result)}", record_id=payment_id
        )
    return result["id"]


def _partly_applied(payment_id: str) -> str:
    return (
        f"Payment {payment_id} may be partly applied (earlier lines may have applied): "
        "check its applications in the org, then apply the rest, or unapply them and "
        "cancel the payment, before posting more invoices on this account (the next "
        "posted invoice may absorb it)."
    )


class UnknownApplyOutcome(SettlementError):
    """An apply answered 2xx without an id: it may have committed."""


def read_payment_applications(
    client: SfRestClient, payment_ids: list[str], invoice_id: str
) -> dict:
    """Application rows for ``payment_ids`` on ``invoice_id``, at both levels.

    An over-payment's rest can be applied to another invoice (the account's
    next one posted); those rows are not this scenario's and are not counted.
    Every row is read (any ``Type``); a reversed one fails (:func:`_unreversed`).
    """
    if not payment_ids:
        return {LEVEL_LINE: [], LEVEL_HEADER: []}
    in_list = ", ".join(f"'{i}'" for i in payment_ids)
    line_rows = client.query(
        "SELECT Id, Amount, InvoiceLineId, Type, UnappliedStatus FROM PaymentLineInvoiceLine "
        f"WHERE PaymentId IN ({in_list}) AND InvoiceLine.InvoiceId = '{invoice_id}'"
    )
    header_rows = client.query(
        "SELECT Id, Amount, InvoiceId, Type, HasBeenUnapplied FROM PaymentLineInvoice "
        f"WHERE PaymentId IN ({in_list}) AND InvoiceId = '{invoice_id}'"
    )
    return {
        LEVEL_LINE: _unreversed(line_rows, "UnappliedStatus", "payment"),
        LEVEL_HEADER: _unreversed(header_rows, "HasBeenUnapplied", "payment"),
    }


def read_invoice_applications(client: SfRestClient, invoice_id: str) -> dict:
    """Every applied credit/payment row on ``invoice_id`` (both levels).

    Used for the settlement baseline: rows present before the harness applied
    anything were applied by the platform (e.g. at post).
    """
    return {
        "payment_line": client.query(
            "SELECT Id, Amount, PaymentId FROM PaymentLineInvoiceLine "
            f"WHERE InvoiceLine.InvoiceId = '{invoice_id}' AND Type = 'Applied'"
        ),
        "payment_header": client.query(
            "SELECT Id, Amount, PaymentId FROM PaymentLineInvoice "
            f"WHERE InvoiceId = '{invoice_id}' AND Type = 'Applied'"
        ),
        "credit_line": client.query(
            "SELECT Id, Amount, CreditMemoLine.CreditMemoId FROM CreditMemoLineInvoiceLine "
            f"WHERE InvoiceLine.InvoiceId = '{invoice_id}' AND Type = 'Applied'"
        ),
        "credit_header": client.query(
            "SELECT Id, Amount, CreditMemoId FROM CreditMemoInvApplication "
            f"WHERE InvoiceId = '{invoice_id}' AND Type = 'Applied'"
        ),
    }


# ---------------------------------------------------------------------------
# Step 6c -- Ingest invoice via the Composite Graph ingest API.
# Bypasses Order/Quote/BillingSchedule entirely; used by the
# ``invoice_ingestion`` handler for standalone-billing demos.
# ---------------------------------------------------------------------------
def ingest_invoice(
    client: SfRestClient,
    account: Account,
    lines: list[ResolvedInvoiceLine],
    run_id: str,
    *,
    status: str = "Draft",
    invoice_spec: Optional[ResolvedInvoiceOverrides] = None,
    tax_treatment_id: Optional[str] = None,
    taxable_tax_treatment_id: Optional[str] = None,
    timeout: int = 180,
) -> tuple[str, Optional[str], list[str]]:
    """POST a Composite-Graph-shaped Invoice to the ingest endpoint.

    Returns ``(invoice_id, invoice_number, invoice_line_ids)``. ``status`` is
    ``"Draft"`` or ``"Posted"``. The dev guide (R262/v67.0) caps the action
    body at one invoice per request; concurrency lives in the harness's
    thread pool.

    Tax model:

    * Non-taxable lines (default) carry the org's non-taxable
      ``TaxTreatment`` id (``tax_treatment_id``) and no ``InvoiceLineTax``
      graph record. ``shouldCalculateTax`` stays ``false`` on the request
      header.
    * Taxable lines (``ResolvedInvoiceLine.taxable=True``) carry the org's
      taxable ``TaxTreatment`` id (``taxable_tax_treatment_id``) and an
      ``InvoiceLineTax`` graph record built from
      ``ResolvedInvoiceLine.tax``. The handler resolves both ids before
      calling here.
    * Mixed payloads (some taxable, some not) are allowed; per-line
      stamping ensures each InvoiceLine matches its tax treatment.

    ``tax_treatment_id`` is the org's non-taxable ``TaxTreatment`` (resolved
    via :func:`discovery.resolve_non_taxable_tax_treatment`). When provided,
    every non-taxable InvoiceLine graph record stamps ``taxTreatmentId``.
    Posted ingest requires it -- without a stamp the action resolves the
    org's default taxable policy and rejects with INVALID_API_INPUT.
    Stamping on Draft too means the Draft -> Posted resume path
    (``actions/post`` on the saved Draft id) inherits the same id and the
    post succeeds; an unstamped Draft that later gets posted would have the
    default taxable policy applied silently by ``actions/post`` (verified
    live 2026-06-25 on a 262 scratch org).

    ``taxable_tax_treatment_id`` mirrors that for taxable lines: every line
    with ``taxable=True`` and an ``InvoiceLineTax`` record stamps this id.
    The handler raises before calling here if any taxable line is present
    on Posted target without a treatment to stamp.

    ``uniqueIdentifier`` is set to ``run_id`` so duplicate calls with the same
    run won't double-create. After the action returns ``statusURL``, polls the
    AsyncOperationTracker via :func:`_await_async_tracker` and then reads the
    persisted Invoice row back by ``UniqueIdentifier`` to recover the assigned
    id, number, and line ids.

    ``invoice_spec`` carries the scenario's ``invoice:`` overrides
    (``invoice_date``, ``due_date``, ``posted_date``, ``currency``,
    ``description``, ``tax_calculation_status``). ``None`` means all platform
    defaults; ``posted_date`` is defaulted to today on Posted status when the
    override is omitted.
    """
    if status not in ("Draft", "Posted"):
        raise LifecycleError(
            "ingest_invoice", f"invalid status '{status}' (must be Draft|Posted)"
        )
    if not lines:
        raise LifecycleError("ingest_invoice", "no invoice lines to ingest")

    spec = invoice_spec or ResolvedInvoiceOverrides()

    # Tax invariant -- the harness never sets ``shouldCalculateTax: true``.
    # Tax-on Posted ingestion ships explicit ``InvoiceLineTax`` graph records;
    # the "platform estimates the tax" path (``shouldCalculateTax: true``) is
    # not used.
    if spec.should_calculate_tax:
        raise LifecycleError(
            "ingest_invoice",
            "ingest_invoice does not support shouldCalculateTax=true "
            "(harness ships explicit InvoiceLineTax records instead)",
        )
    has_taxable_lines = any(l.taxable for l in lines)
    has_non_taxable_lines = any(not l.taxable for l in lines)
    if status == "Posted" and has_non_taxable_lines and not tax_treatment_id:
        raise LifecycleError(
            "ingest_invoice",
            "Posted ingestion requires an active non-taxable TaxTreatment "
            "in the org. Create one in Setup -> Tax Treatments with "
            "IsTaxable=false and Status=Active (or via 'sf data create "
            "record --sobject TaxTreatment --values \"Name=... IsTaxable=false "
            "Status=Active TaxCode=NONE\"'), then re-run.",
        )
    if status == "Posted" and has_taxable_lines and not taxable_tax_treatment_id:
        # Belt-and-braces. The handler resolves the taxable id during resolve()
        # and raises with seed instructions there; we re-check here so a caller
        # that builds payloads directly cannot silently ship taxable lines
        # without a treatment stamp.
        raise LifecycleError(
            "ingest_invoice",
            "tax-on Posted ingestion requires an active taxable TaxTreatment "
            "in the org. Create one in Setup -> Tax Treatments with "
            "IsTaxable=true and Status=Active (or via 'sf data create "
            "record --sobject TaxTreatment --values \"Name=Default Tax Policy "
            "IsTaxable=true Status=Active TaxCode=TX-SALES\"'), then re-run.",
        )
    # Dev guide gates we surface eagerly instead of letting the org reject:
    #   * Posted + taxable line MUST have InvoiceLineTax
    #   * Posted + non-taxable line MUST NOT have InvoiceLineTax
    # (Both invariants quoted in 262 connect_requests_graph_record_input.htm.md.)
    for i, ln in enumerate(lines):
        if status == "Posted" and ln.taxable and ln.tax is None:
            raise LifecycleError(
                "ingest_invoice",
                f"invoice_lines[{i}]: Posted+taxable line missing resolved "
                f"InvoiceLineTax record -- handler should have raised earlier",
            )
        if ln.tax is not None and not ln.taxable:
            raise LifecycleError(
                "ingest_invoice",
                f"invoice_lines[{i}]: tax record set on non-taxable line "
                f"(dev guide forbids InvoiceLineTax on nontaxable lines)",
            )

    # Invoice graph record. The ingest action expects the typed graph shape
    # (record: {attributes: {type, method, ...}, ...fields}), NOT the generic
    # Composite Graph subrequest shape ({url, method, body}). Per the dev guide
    # at docs/salesforce/262/dev-guide/articles/connect_requests_invoice_ingestion_input.htm.md
    # ``BillToContactId`` is Required by the ingest API. The dev guide marks
    # it Required in the Invoice graph record table and a live POST without it
    # returns INVALID_API_INPUT (verified 2026-06-25 on a 262 scratch org).
    if not account.bill_to_contact_id:
        raise LifecycleError(
            "ingest_invoice",
            f"account '{account.name}' ({account.id}) has no Contact -- "
            "ingestion requires BillToContactId; create a Contact on the "
            "account or pin a different one in the scenario",
        )
    invoice_fields: dict[str, Any] = {
        "uniqueIdentifier": run_id,
        "billingAccountId": account.id,
        "billToContactId": account.bill_to_contact_id,
        "status": status,
        "invoiceDate": (spec.invoice_date or date.today()).isoformat(),
    }
    if spec.due_date is not None:
        invoice_fields["dueDate"] = spec.due_date.isoformat()
    if status == "Posted":
        invoice_fields["postedDate"] = (spec.posted_date or date.today()).isoformat()
        # The dev guide marks ``invoiceNumber`` Optional, but the live ingest
        # API rejects Posted payloads that omit it (verified 2026-06-25 on
        # a 262 scratch org: INVALID_API_INPUT "You must specify an invoice
        # number for all posted invoices."). Default to the ``run_id`` so the
        # number is deterministic and idempotency-safe; a scenario can
        # override later via ``invoice.number`` once that knob lands.
        invoice_fields["invoiceNumber"] = run_id
    # Multi-currency orgs require ``currencyIsoCode`` on every ingest call.
    # Prefer the scenario override; fall back to the account's discovered
    # ``CurrencyIsoCode``; emit nothing on single-currency orgs (the field is
    # rejected with INVALID_FIELD if sent).
    currency = spec.currency or account.currency_iso_code
    if currency is not None:
        invoice_fields["currencyIsoCode"] = currency
    if spec.description is not None:
        invoice_fields["description"] = spec.description

    invoice_record = {
        "referenceId": "refInvoice",
        "record": {
            "attributes": {"type": "Invoice", "method": "POST"},
            **invoice_fields,
        },
    }

    # InvoiceLine.billingAddressId / shippingAddressId are both Required by the
    # ingest API (verified live 2026-06-25 on a 262 scratch org: a payload
    # without them returns INVALID_API_INPUT "The BillingAddressId field of
    # the InvoiceLine record is required"). We materialise the account's
    # billing + shipping addresses as ``InvoiceAddressGroup`` graph records
    # and reference them via ``@{ref...}.id``. The dev guide marks
    # street/city/state/postalCode/country as Required on the address
    # record; a partial Account address surfaces here rather than at the org.
    if account.billing_address is None or not account.billing_address.is_complete:
        raise LifecycleError(
            "ingest_invoice",
            f"account '{account.name}' ({account.id}) has no complete "
            "BillingAddress (street/city/state/postalCode/country); "
            "InvoiceLine.billingAddressId is required by the ingest API",
        )
    if account.shipping_address is None or not account.shipping_address.is_complete:
        raise LifecycleError(
            "ingest_invoice",
            f"account '{account.name}' ({account.id}) has no complete "
            "ShippingAddress (street/city/state/postalCode/country); "
            "InvoiceLine.shippingAddressId is required by the ingest API",
        )

    def _address_record(ref: str, addr: PostalAddress) -> dict[str, Any]:
        return {
            "referenceId": ref,
            "record": {
                "attributes": {"type": "InvoiceAddressGroup", "method": "POST"},
                "invoiceId": "@{refInvoice.id}",
                "street": addr.street,
                "city": addr.city,
                "state": addr.state,
                "postalCode": addr.postal_code,
                "country": addr.country,
            },
        }

    billing_address_record = _address_record("refBillingAddress", account.billing_address)
    shipping_address_record = _address_record("refShippingAddress", account.shipping_address)

    # ``invoiceLineStartDate`` / ``invoiceLineEndDate`` are both Required by
    # the ingest API (dev guide R262/v67.0; live verified). Scenarios that
    # don't pin per-line dates inherit the invoice's invoiceDate for both
    # bounds -- a zero-duration "today" line carries clean defaults and the
    # caller can still override per line.
    invoice_date = spec.invoice_date or date.today()

    line_graph_records: list[dict[str, Any]] = []
    tax_graph_records: list[dict[str, Any]] = []
    for idx, line in enumerate(lines, start=1):
        unit_price = float(line.unit_price)
        quantity = float(line.quantity)
        charge_amount = (
            float(line.charge_amount)
            if line.charge_amount is not None
            else unit_price * quantity
        )
        # The InvoiceLine has no ``taxable`` field of its own. The
        # taxable/non-taxable distinction is encoded by the stamped
        # ``taxTreatmentId`` (taxable vs non-taxable ``TaxTreatment``) plus
        # the presence or absence of a related ``InvoiceLineTax`` record.
        line_fields: dict[str, Any] = {
            "invoiceId": "@{refInvoice.id}",
            "name": line.name,
            "quantity": quantity,
            "unitPrice": unit_price,
            "chargeAmount": charge_amount,
            "billingAddressId": "@{refBillingAddress.id}",
            "shippingAddressId": "@{refShippingAddress.id}",
        }
        if line.taxable:
            if taxable_tax_treatment_id is not None:
                line_fields["taxTreatmentId"] = taxable_tax_treatment_id
        elif tax_treatment_id is not None:
            line_fields["taxTreatmentId"] = tax_treatment_id
        if line.product is not None:
            line_fields["product2Id"] = line.product.id
        line_start = line.line_start_date or invoice_date
        line_end = line.line_end_date or line_start
        line_fields["invoiceLineStartDate"] = line_start.isoformat()
        line_fields["invoiceLineEndDate"] = line_end.isoformat()
        if line.description is not None:
            line_fields["description"] = line.description
        line_ref = f"refInvoiceLine{idx}"
        line_graph_records.append({
            "referenceId": line_ref,
            "record": {
                "attributes": {"type": "InvoiceLine", "method": "POST"},
                **line_fields,
            },
        })

        if line.tax is not None:
            # Required fields per dev guide Table 3 (Tax Record). The dev
            # guide is explicit that the InvoiceLineTax graph record must
            # NOT carry taxCalculationStatus=Pending; on Posted ingestion
            # the invoice header is already taxCalculationStatus=Posted, so
            # we simply omit the field from the line-tax record.
            #
            # ``taxTransactionNumber`` / ``taxDocumentNumber`` are Required by
            # the dev guide; the handler leaves them None when the scenario
            # doesn't pin them, and we stamp ``{run_id}-tx{idx}`` /
            # ``{run_id}-doc`` defaults here where the real per-scenario
            # ``run_id`` is in scope (the handler's resolve() runs at
            # batch-prep time and sees the "-" ContextVar default).
            tx_number = (
                line.tax.transaction_number
                if line.tax.transaction_number is not None
                else f"{run_id}-tx{idx}"
            )
            doc_number = (
                line.tax.document_number
                if line.tax.document_number is not None
                else f"{run_id}-doc"
            )
            tax_fields: dict[str, Any] = {
                "taxTransactionNumber": tx_number,
                "taxAmount": line.tax.amount,
                "taxRate": line.tax.rate,
                "taxName": line.tax.name,
                "taxCode": line.tax.code,
                "taxEffectiveDate": line.tax.effective_date.isoformat(),
                "invoiceLineId": f"@{{{line_ref}.id}}",
                "taxDocumentNumber": doc_number,
                "taxExemptAmount": line.tax.exempt_amount,
            }
            if line.tax.description is not None:
                tax_fields["description"] = line.tax.description
            tax_graph_records.append({
                "referenceId": f"refInvoiceLineTax{idx}",
                "record": {
                    "attributes": {"type": "InvoiceLineTax", "method": "POST"},
                    **tax_fields,
                },
            })

    # ``taxCalculationStatus`` rules verified live (262 scratch org, 2026-06):
    #   * Draft invoices accept ``Pending`` (the harness default).
    #   * Posted invoices REJECT ``Pending`` / ``Estimated`` with
    #     INVALID_API_INPUT "You can't specify a posted invoice with the
    #     taxCalculationStatus as estimated. Specify posted as the
    #     taxCalculationStatus." -- default to ``Posted`` for that path,
    #     keep the scenario override as an escape hatch.
    tax_calc_status = spec.tax_calculation_status or (
        "Posted" if status == "Posted" else "Pending"
    )

    body = {
        "invoices": [
            {
                "shouldCalculateTax": False,  # Current tax invariant
                "taxCalculationStatus": tax_calc_status,
                "correlationId": run_id,
                "graph": {
                    "graphId": "invoiceGraph",
                    "records": [
                        invoice_record,
                        billing_address_record,
                        shipping_address_record,
                        *line_graph_records,
                        *tax_graph_records,
                    ],
                },
            }
        ],
    }

    result = client.post(
        f"/services/data/v{client.api_version}/commerce/invoicing/invoices/collection/actions/ingest",
        body,
    )

    # Response shape per dev guide: {"invoices":[{"invoiceId","requestIdentifier",
    # "statusURL","success","errors":[...]}]}. Single-invoice contract means we
    # read index 0.
    invoices = (
        result.get("invoices") if isinstance(result, dict) else None
    ) or []
    if not invoices:
        raise LifecycleError("ingest_invoice", f"empty ingest response: {result}")
    row = invoices[0]
    if not row.get("success"):
        errs = row.get("errors") or row
        raise LifecycleError("ingest_invoice", f"ingest failed: {errs}")

    status_url = row.get("statusURL")
    deadline = time.monotonic() + timeout
    if status_url:
        _await_async_tracker(
            client, status_url, deadline, step="ingest_invoice", record_id=row.get("invoiceId")
        )

    # Recover the persisted invoice + lines by uniqueIdentifier. The action
    # response's invoiceId is the canonical id but reading back gives us
    # InvoiceNumber + the assigned InvoiceLine ids without trusting the
    # action's optional id field.
    invoice_id = row.get("invoiceId")
    if not invoice_id:
        # Fallback: query by UniqueIdentifier (the run_id idempotency key).
        rows = client.query(
            "SELECT Id, InvoiceNumber FROM Invoice "
            f"WHERE UniqueIdentifier = '{run_id}' LIMIT 1"
        )
        if not rows:
            raise LifecycleError(
                "ingest_invoice",
                f"ingest returned no invoiceId and no Invoice with UniqueIdentifier={run_id}",
            )
        invoice_id = rows[0]["Id"]
        invoice_number = rows[0].get("InvoiceNumber")
    else:
        invoice_number = _query_invoice_number(client, invoice_id)

    line_rows = client.query(
        f"SELECT Id FROM InvoiceLine WHERE InvoiceId = '{invoice_id}' ORDER BY Id"
    )
    invoice_line_ids = [r["Id"] for r in line_rows]
    log.info(
        "invoice %s ingested (status=%s, %d line(s), number=%s)",
        invoice_id,
        status,
        len(invoice_line_ids),
        invoice_number,
    )
    return invoice_id, invoice_number, invoice_line_ids
