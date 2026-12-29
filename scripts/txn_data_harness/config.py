"""Config spec load / validate / merge for the demo data generator.

A run is described by a list of :class:`ScenarioSpec` -- each spec is one
account/product shape repeated ``count`` times. With no config file the tool
synthesizes a single spec from CLI flags + built-in defaults, so it runs against
a fresh org with zero configuration; a ``--config`` file lets one run mix several
shapes (e.g. billable-account ``post`` orders + pipeline-only-account
``quote``-only pipeline data, in any combination of accounts available in the
target org).

Specs here are *un-resolved*: they carry account *names* and product *SKUs*, not
org ids. ``generate.py`` resolves them against discovery so this module stays a
pure parse/validate/merge layer with no org dependency.

Precedence (most specific wins):

    per-scenario field  >  CLI flag  >  config ``defaults``  >  built-in default

CLI flags override the broad ``defaults`` block; an explicit per-scenario value
is the most specific intent and wins over everything. ``--with-opportunity`` is a
store_true flag, so it can only *enable* (never force-disable) -- pin
``with_opportunity: false`` per scenario in config to opt a scenario out.
"""

from __future__ import annotations

import json
import logging
import math
import os
import re
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Any, Optional

from .term import END_DATE_UNITS, VALID_TERM_UNITS, EndDateOverride, Term

log = logging.getLogger("txn_data_harness.config")

# YAML conveniences -> canonical PricingTermUnit. ``Years`` is the only alias
# we accept (per plan); anything else is rejected with a clear error.
_TERM_UNIT_ALIASES = {"Years": "Annual"}

# Defensive upper bound on `term: N`. Real demos won't exceed a handful of
# years; this catches typos like `term: 360` (months mistakenly multiplied).
_MAX_TERM_COUNT = 120

# Default scenario kind. Each lifecycle (sales_txn_quote, invoice_ingestion,
# ...) is dispatched through ``handlers/__init__.py:SCENARIO_HANDLERS[kind]``
# AFTER defaults merge -- the canonical ingestion scenario puts ``kind:`` in
# its ``defaults:`` block, so reading ``raw_row.get("kind")`` would misroute.
_DEFAULT_KIND = "sales_txn_quote"
_VALID_SELECTIONS = {"random", "exact"}
_PUBLIC_CONFIG_KEYS = {
    "kind", "target_stage", "with_opportunity", "opportunity_stage",
    "opportunity_close_date", "account", "accounts",
    "product", "products", "quantity", "count", "discount", "start_date",
    "term", "end_date", "settlement", "selection", "min_lines", "max_lines",
    "invoice_lines", "invoice",
    "tax",
    "selling_model", "currency", "period_boundary", "billing_frequency",
}


@dataclass(frozen=True)
class AccountAllocationSpec:
    """Account pool and per-account quotas for one planned scenario."""

    source: str = "existing"
    include_required: tuple[str, ...] = ()
    allowlist: Optional[tuple[str, ...]] = None
    distinct: int = 1
    per_account: int = 1


@dataclass(frozen=True)
class RunPlanConfig:
    """Deterministic multi-scenario plan controls."""

    seed: int = 0
    as_of: date = field(default_factory=date.today)
    max_transactions: Optional[int] = None
    on_eligibility_change: str = "strict"


def load_plan_config(
    data: Optional[dict[str, Any]] = None, *, as_of: Optional[date] = None
) -> RunPlanConfig:
    """Parse the top-level ``plan`` block, rejecting unsupported controls."""
    if data is None:
        data = {}
    if not isinstance(data, dict):
        raise ConfigError("config must be a mapping")
    raw = data.get("plan", {})
    if not isinstance(raw, dict):
        raise ConfigError("config 'plan' must be a mapping")
    allowed = {"seed", "as_of", "max_transactions", "on_eligibility_change"}
    unknown = sorted(set(raw) - allowed)
    if unknown:
        raise ConfigError(f"config 'plan' has unsupported field(s): {', '.join(unknown)}")
    seed = raw.get("seed", 0)
    if isinstance(seed, bool) or not isinstance(seed, int) or seed < 0:
        raise ConfigError("plan.seed must be a non-negative integer")
    max_transactions = raw.get("max_transactions")
    if max_transactions is not None and (
        isinstance(max_transactions, bool)
        or not isinstance(max_transactions, int)
        or max_transactions < 1
    ):
        raise ConfigError("plan.max_transactions must be a positive integer")
    mode = raw.get("on_eligibility_change", "strict")
    if not isinstance(mode, str) or mode not in {"strict", "automatic"}:
        raise ConfigError("plan.on_eligibility_change must be 'strict' or 'automatic'")
    anchor = as_of or date.today()
    plan_as_of = _parse_date_token(raw.get("as_of", anchor), "plan.as_of", anchor)
    return RunPlanConfig(
        seed=seed, as_of=plan_as_of, max_transactions=max_transactions,
        on_eligibility_change=mode,
    )


def _coerce_account_allocation(value: Any, where: str) -> Optional[AccountAllocationSpec]:
    if value is None:
        return None
    if not isinstance(value, dict):
        raise ConfigError(f"{where}.accounts must be a mapping")
    allowed = {"source", "include_required", "allowlist", "distinct", "per_account"}
    unknown = sorted(set(value) - allowed)
    if unknown:
        raise ConfigError(f"{where}.accounts has unsupported field(s): {', '.join(unknown)}")
    source = value.get("source", "existing")
    if source != "existing":
        raise ConfigError(f"{where}.accounts.source must be 'existing'")

    def names(key: str, *, required: bool) -> Optional[tuple[str, ...]]:
        raw_names = value.get(key)
        if raw_names is None and not required:
            return None
        if not isinstance(raw_names, list) or (required and not raw_names):
            raise ConfigError(f"{where}.accounts.{key} must be a non-empty list of account names")
        result: list[str] = []
        seen: set[str] = set()
        for i, name in enumerate(raw_names):
            if not isinstance(name, str) or not name.strip():
                raise ConfigError(f"{where}.accounts.{key}[{i}] must be a non-empty string")
            normalized = name.strip()
            folded = normalized.casefold()
            if folded in seen:
                raise ConfigError(f"{where}.accounts.{key} contains duplicate account name {normalized!r}")
            seen.add(folded)
            result.append(normalized)
        return tuple(result)

    required = names("include_required", required=False) or ()
    allowlist = names("allowlist", required=False)
    if allowlist is not None and any(name.casefold() not in {n.casefold() for n in allowlist} for name in required):
        raise ConfigError(f"{where}.accounts.include_required must be contained in allowlist")

    def positive_int(key: str, default: int) -> int:
        raw_int = value.get(key, default)
        if isinstance(raw_int, bool) or not isinstance(raw_int, int) or raw_int < 1:
            raise ConfigError(f"{where}.accounts.{key} must be a positive integer")
        return raw_int

    distinct = positive_int("distinct", 1)
    per_account = positive_int("per_account", 1)
    if len(required) > distinct:
        raise ConfigError(f"{where}.accounts.include_required has more names than distinct")
    if allowlist is not None and distinct > len(allowlist):
        raise ConfigError(f"{where}.accounts.distinct exceeds the bounded allowlist size")
    return AccountAllocationSpec(source, required, allowlist, distinct, per_account)


def _public_source_config(merged: dict[str, Any]) -> dict[str, Any]:
    """Return only recognized user-facing fields for a frozen plan snapshot."""
    kind = merged.get("kind") or _DEFAULT_KIND
    ingestion_keys = {
        "kind", "target_stage", "account", "accounts", "count", "settlement", "invoice_lines",
        "invoice", "tax",
    }
    allowed = ingestion_keys if kind == "invoice_ingestion" else _PUBLIC_CONFIG_KEYS
    source = {key: value for key, value in merged.items() if key in allowed}
    if isinstance(source.get("accounts"), dict):
        account_keys = {"source", "include_required", "allowlist", "distinct", "per_account"}
        source["accounts"] = {
            key: value for key, value in source["accounts"].items() if key in account_keys
        }
    if not merged.get("_target_stage_explicit", False):
        source.pop("target_stage", None)
    if isinstance(source.get("products"), list):
        product_keys = {
            "sku", "quantity", "discount", "period_boundary", "billing_frequency",
            "usage", "term", "selling_model", "end_date", "currency",
        }
        source["products"] = [
            {key: value for key, value in row.items() if key in product_keys}
            if isinstance(row, dict) else row
            for row in source["products"]
        ]
    if isinstance(source.get("invoice_lines"), list):
        line_keys = {
            "name", "sku", "quantity", "unit_price", "charge_amount", "taxable",
            "description", "line_start_date", "line_end_date", "tax",
        }
        source["invoice_lines"] = [
            {key: value for key, value in row.items() if key in line_keys}
            if isinstance(row, dict) else row
            for row in source["invoice_lines"]
        ]
        tax_keys = {
            "rate", "amount", "name", "code", "effective_date", "transaction_number",
            "document_number", "exempt_amount", "description",
        }
        for row in source["invoice_lines"]:
            if isinstance(row, dict) and isinstance(row.get("tax"), dict):
                row["tax"] = {key: value for key, value in row["tax"].items()
                              if key in tax_keys}
    if isinstance(source.get("invoice"), dict):
        invoice_keys = {
            "invoice_date", "due_date", "posted_date", "currency", "description",
            "should_calculate_tax", "tax_calculation_status", "taxable_tax_treatment_name",
        }
        source["invoice"] = {key: value for key, value in source["invoice"].items()
                             if key in invoice_keys}
    if isinstance(source.get("tax"), dict):
        tax_keys = {
            "rate", "amount", "name", "code", "effective_date", "transaction_number",
            "document_number", "exempt_amount", "description",
        }
        source["tax"] = {key: value for key, value in source["tax"].items()
                         if key in tax_keys}
    if isinstance(source.get("settlement"), dict):
        settlement = source["settlement"]
        allowed_settlement = {"application_level", "credit", "payment"}
        source["settlement"] = {key: value for key, value in settlement.items()
                                if key in allowed_settlement}
        for part, fields in {
            "credit": {"amount", "percent", "lines", "tax_strategy"},
            "payment": {"amount", "percent", "lines"},
        }.items():
            value = source["settlement"].get(part)
            if isinstance(value, dict):
                source["settlement"][part] = {
                    key: item for key, item in value.items() if key in fields
                }
    return source

# Known scenario kinds. The handler registry is the source of truth; this
# mirror exists so config validation can reject typos without importing the
# handlers package (which transitively pulls auth/discovery).
_VALID_KINDS = {"sales_txn_quote", "sales_txn_order", "invoice_ingestion"}

# Per-kind allowed target stages. Ingestion bypasses the PST chain; both
# Draft and Posted are live-verified provided the org has an active
# non-taxable TaxTreatment (see :func:`discovery.resolve_non_taxable_tax_treatment`).
# Tax-on Posted ingestion (lines with ``taxable: true`` + a ``tax:`` block) is
# supported and ships explicit InvoiceLineTax graph records; only
# ``should_calculate_tax=true`` and malformed tax shapes are rejected at parse
# time (see ``_coerce_invoice_overrides``/``_coerce_invoice_line``).
#
# ``sales_txn_order`` omits ``quote_placed`` (the order path skips the Quote
# step entirely; see :data:`scripts.txn_data_harness.models.STAGES_ORDER`).
# ``sales_txn_order`` also omits ``opportunity_created`` because the R262 Order
# sobject has no ``OpportunityId`` field -- the direct-Order PST graph cannot
# link an Order to an Opportunity. Live-verified via describe on 2026-06-25
# against a 262 scratch org. See docs/contracts-sales-txn-order.md § 2.
#
# ``credit_applied`` / ``payment_applied`` follow ``invoice_posted`` on every
# kind (see :data:`_SETTLEMENT_STAGES`); they need a ``settlement:`` block.
_SETTLEMENT_STAGES = ("credit_applied", "payment_applied")

_KIND_VALID_STAGES: dict[str, set[str]] = {
    "sales_txn_quote": {
        "opportunity_created", "quote_placed", "order_draft",
        "order_activated", "usage_upload", "invoice_draft", "invoice_posted",
        *_SETTLEMENT_STAGES,
    },
    "sales_txn_order": {
        "order_draft", "order_activated", "usage_upload",
        "invoice_draft", "invoice_posted", *_SETTLEMENT_STAGES,
    },
    "invoice_ingestion": {"invoice_draft", "invoice_posted", *_SETTLEMENT_STAGES},
}

# Built-in defaults (lowest precedence). target_stage caps/resolution happen in
# generate.py against the resolved account -- this is just the requested stage.
_BUILTIN_DEFAULTS: dict[str, Any] = {
    "kind": _DEFAULT_KIND,
    "target_stage": "invoice_posted",
    "with_opportunity": False,
    "opportunity_stage": None,
    "account": None,
    "product": None,
    "quantity": 1,
    "count": 1,
    "discount": None,
}

_VALID_STAGES = {
    "opportunity_created", "quote_placed", "order_draft",
    "order_activated", "usage_upload", "invoice_draft", "invoice_posted",
    *_SETTLEMENT_STAGES,
}

# Settlement knobs (``settlement:`` block). ``application_level: auto`` reads
# the org's Credit, Payment and Refund Application Level once per run.
_VALID_APPLICATION_LEVELS = {"auto", "line", "header"}
# Tax strategies the credit action accepts without per-line tax input, plus
# ``auto`` (the default: ``Calculate`` on lines with tax, ``Ignore`` on lines
# without). ``ManualOverride`` needs a ``taxes`` list per line, which the
# harness does not build, so it is refused at parse time.
_VALID_CREDIT_TAX_STRATEGIES = {"auto", "CopyFromInvoiceLine", "Ignore", "Calculate"}
# Upper bound on ``payment.percent``: above 100 is an over-payment; this just
# catches typos like 5000.
_MAX_PAYMENT_PERCENT = 1000.0

# QuoteLineItem picklists (verified live against a Revenue Cloud R262 scratch
# org, API v67.0). Some term products carry a proration policy that requires
# both at place time.
_VALID_PERIOD_BOUNDARIES = {
    "AlignToCalendar", "Anniversary", "DayOfPeriod", "LastDayOfPeriod",
}
_VALID_BILLING_FREQUENCIES = {
    "MilestonePlan", "Monthly", "Quarterly", "Semi-Annual", "Annual",
}


class ConfigError(RuntimeError):
    """The config file is malformed or contains an invalid value."""


@dataclass
class UsageSpec:
    """Opt-in usage-consumption shape for a usage-based product line.

    Carries unresolved user intent: a ``UsageResource.Code`` (or ``None`` to use
    all of the product's bindings), per-row quantity range, journals-per-line
    count range, and an ``ActivityDate`` spread window. Bound to concrete
    resource/UoM ids at ``resolve_spec`` time once discovery has fetched the
    product's usage bindings.

    ``unit_of_measure`` overrides the resource's default UoM by ``UnitCode``;
    it requires an explicit ``resource`` (otherwise it's ambiguous which of a
    product's bindings the override applies to).
    """

    quantity: tuple[float, float]
    records_per_line: tuple[int, int]
    days_back: int = 0
    resource: Optional[str] = None
    unit_of_measure: Optional[str] = None


@dataclass
class ProductOption:
    """One product in a scenario's **pool**, with its own quantity/discount.

    A scenario places a random non-empty subset of its pool as quote lines (so a
    two-entry pool yields one OR both lines per transaction). ``sku`` ``None`` =>
    auto-discover the preferred product. ``quantity`` is an inclusive
    ``(min, max)`` integer range drawn **per line** (a scalar becomes ``(x, x)``);
    ``discount`` is the line-discount **percent**, same ``(min, max)`` shape, or
    ``None`` for no discount.
    """

    sku: Optional[str]
    quantity: tuple[int, int]
    discount: Optional[tuple[float, float]] = None
    # Proration period start (``PeriodBoundary``) + billing cadence
    # (``BillingFrequency`` on a quote line, ``BillingFrequency2`` on an order
    # line). Required at place time for products carrying a
    # proration policy (e.g. QB-LIC-CLOUD); not derivable from the selling model,
    # so set per product. ``None`` => omit from the line.
    period_boundary: Optional[str] = None
    billing_frequency: Optional[str] = None
    # Opt-in usage consumption; ``None`` => no TransactionJournals emitted.
    usage: Optional[UsageSpec] = None
    # Subscription term override. ``None`` => fall back to the scenario default
    # then the resolved PSM's PricingTerm. A bare-int config lands as
    # ``Term(N, None)`` here; the runner promotes ``unit`` from the resolved PSM.
    term: Optional[Term] = None
    # ProductSellingModel.Name pin for SKUs with multiple active PBEs (one per
    # selling model). ``None`` => let ``resolve_product`` fail loudly if the
    # SKU is ambiguous, rather than silently picking one.
    selling_model: Optional[str] = None
    # Explicit EndDate override. ``None`` => let the platform derive EndDate
    # from StartDate + SubscriptionTerm/Unit (the default Branch A behavior).
    # Set => the harness writes EndDate on the line, which the platform honors
    # and prorates PricingTermCount against (~0.27% drift vs derived EndDate
    # in the worst case). Requires a TermDefined product with a `term:` also
    # set -- co-term shorthand is incoherent without a cadence.
    end_date: Optional[EndDateOverride] = None
    # PBE currency pin; None uses the resolved account currency.
    currency: Optional[str] = None


@dataclass
class ScenarioSpec:
    """One un-resolved transaction shape, run ``count`` times.

    ``account`` ``None`` => auto-discover the default billing-ready account.
    ``products`` is the line **pool** (always >= 1 entry); each transaction
    places a random non-empty subset of it (see :class:`ProductOption`).

    ``kind`` is the scenario-handler discriminator (``"sales_txn_quote"`` or
    ``"invoice_ingestion"``). Carried here so downstream code (manifest,
    dispatch, reports) can branch on lifecycle without re-parsing config.
    """

    account: Optional[str]
    products: list[ProductOption]
    target_stage: str
    with_opportunity: bool
    opportunity_stage: Optional[str]
    count: int
    kind: str = "sales_txn_quote"
    opportunity_close_date: Optional[date] = None
    # Inclusive ``(lo, hi)`` range the quote's line StartDate is drawn from, per
    # transaction -- the knob for spreading quotes over time. ``None`` => the
    # lifecycle defaults each line StartDate to today. A single date is drawn once
    # per transaction and applied to all of that quote's lines.
    start_date: Optional[tuple[date, date]] = None
    # Scenario-level subscription term default applied to every line that
    # doesn't pin its own ``term``. ``None`` => fall back to each resolved PSM's
    # declared PricingTerm.
    term: Optional[Term] = None
    # Scenario-level EndDate override applied to every TermDefined line that
    # doesn't pin its own ``end_date``. Co-term shorthand: a scenario can pin
    # one EndDate so all of a quote's lines end on the same calendar anchor.
    end_date: Optional[EndDateOverride] = None
    # Credit/payment options for the settlement stages (credit_applied,
    # payment_applied). ``None`` when the scenario stops at or before
    # ``invoice_posted``.
    settlement: Optional["SettlementSpec"] = None
    # ``random`` preserves the historical behavior: each transaction draws a
    # random non-empty subset of the product pool. ``exact`` places every
    # declared product entry in order, including duplicate SKUs.
    selection: str = "random"
    # Optional line-count bounds. With random selection they constrain the
    # chosen subset size; exact selection must place the whole declared pool
    # inside the requested bounds.
    min_lines: Optional[int] = None
    max_lines: Optional[int] = None
    account_allocation: Optional[AccountAllocationSpec] = None
    # Public configuration snapshot retained for frozen-plan serialization.
    # The parser fills this from an allowlist; internal sentinels are omitted.
    source_config: dict[str, Any] = field(default_factory=dict)
    as_of: date = field(default_factory=date.today)


# Invoice-ingestion config types. They stay separate from PST specs because
# ingestion resolves lines and invoice overrides through a different handler.


@dataclass
class LineTaxSpec:
    """Per-line override block for tax-on Posted ingestion.

    Carries the seven dev-guide-Required ``InvoiceLineTax`` fields plus the
    optional ``description``. Every field is :class:`Optional` so the
    handler can merge per-line overrides over scenario-level defaults
    (:class:`ScenarioTaxDefaults`); the resolved tax record raises a clear
    error if any Required field stays ``None`` after the merge.

    ``rate`` is preferred over ``amount``: when ``rate`` is set the
    handler computes ``amount = chargeAmount * rate``. A literal
    ``amount`` always wins when both are present.

    ``transaction_number`` / ``document_number`` default at resolve time
    to ``run_id`` + per-line suffixes when omitted; that keeps the dev-guide
    Required-field contract while staying idempotent across resume.
    """

    rate: Optional[float] = None
    amount: Optional[float] = None
    name: Optional[str] = None
    code: Optional[str] = None
    effective_date: Optional[date] = None
    transaction_number: Optional[str] = None
    document_number: Optional[str] = None
    exempt_amount: Optional[float] = None
    description: Optional[str] = None


@dataclass
class ScenarioTaxDefaults:
    """Scenario-level tax defaults inherited by every ``taxable: true`` line.

    The harness merges this block with a line's ``tax:`` override (line wins
    per field). ``tax_treatment_name`` pins a specific taxable
    ``TaxTreatment`` (resolved via
    :func:`discovery.resolve_taxable_tax_treatment`); when omitted the
    handler auto-discovers the default taxable treatment on the org.
    """

    rate: Optional[float] = None
    amount: Optional[float] = None
    name: Optional[str] = None
    code: Optional[str] = None
    effective_date: Optional[date] = None
    document_number: Optional[str] = None
    exempt_amount: Optional[float] = None
    tax_treatment_name: Optional[str] = None


@dataclass
class InvoiceLineSpec:
    """One un-resolved line on an ingested invoice (``kind: invoice_ingestion``).

    The ingestion API treats ``productId`` as optional, so ``sku`` is optional:
    a miss at resolve time falls through to a line with the literal ``name``
    and no product reference. ``quantity`` and ``unit_price`` populate the
    request body directly (no PBE lookup). ``charge_amount`` overrides the
    computed ``quantity * unit_price`` when set -- used to model a
    pre-discounted line or a flat-fee charge.

    ``taxable`` flips the line on for Posted-with-tax ingestion. The handler
    emits an ``InvoiceLineTax`` graph record per taxable line and stamps the
    org's taxable ``TaxTreatment`` id on the InvoiceLine. ``tax`` carries
    per-line overrides merged over the scenario's ``tax:`` defaults
    (:class:`ScenarioTaxDefaults`).
    """

    name: str
    sku: Optional[str] = None
    quantity: float = 1.0
    unit_price: float = 0.0
    charge_amount: Optional[float] = None
    line_start_date: Optional[date] = None
    line_end_date: Optional[date] = None
    taxable: bool = False
    description: Optional[str] = None
    tax: Optional[LineTaxSpec] = None


@dataclass
class InvoiceOverrides:
    """Optional invoice-level overrides for the ingestion path.

    Every field is optional. Unset fields fall through to the platform
    default (e.g. ``invoice_date`` -> today; ``due_date`` -> derived from
    the account's payment terms). ``should_calculate_tax`` defaults to
    ``False`` and stays False: the harness ships explicit
    ``InvoiceLineTax`` graph records on tax-on Posted ingestion, so the
    "platform estimates the tax" path (``true``) is not used and is
    rejected at parse time. ``tax_calculation_status`` is informational
    for Draft ingestion ("Pending" is the canonical value); the harness
    auto-sets it to ``Posted`` on Posted ingestion when omitted.

    ``taxable_tax_treatment_name`` pins a specific Active taxable
    ``TaxTreatment``; ``None`` means auto-discover the default one (most
    recently created Active row).
    """

    invoice_date: Optional[date] = None
    due_date: Optional[date] = None
    posted_date: Optional[date] = None
    currency: Optional[str] = None
    description: Optional[str] = None
    should_calculate_tax: bool = False
    tax_calculation_status: Optional[str] = None
    taxable_tax_treatment_name: Optional[str] = None


@dataclass
class InvoiceIngestionScenarioSpec:
    """One un-resolved invoice-ingestion shape, run ``count`` times.

    Distinct config type from :class:`ScenarioSpec` (PST) so the parser can
    refuse PST-only knobs at the type boundary instead of silently dropping
    them. Every line on a scenario emits one InvoiceLine; the per-transaction
    fan-out happens by repeating the scenario ``count`` times, not by drawing
    subsets the way PST does (the API has no concept of "random non-empty
    subset of a product pool" -- one ingest call ships one invoice).

    ``target_stage`` is restricted to ``invoice_draft`` by supported config
    validation until Posted ingestion support lands.
    """

    account: Optional[str]
    invoice_lines: list[InvoiceLineSpec]
    target_stage: str
    count: int
    invoice: Optional[InvoiceOverrides] = None
    tax: Optional[ScenarioTaxDefaults] = None
    kind: str = "invoice_ingestion"
    # PST-shape fields kept for protocol symmetry with :class:`ScenarioSpec`
    # so the handler dispatcher / batch driver can read them uniformly.
    with_opportunity: bool = False
    account_allocation: Optional[AccountAllocationSpec] = None
    settlement: Optional["SettlementSpec"] = None
    source_config: dict[str, Any] = field(default_factory=dict)
    as_of: date = field(default_factory=date.today)


@dataclass
class CreditSpec:
    """``settlement.credit``: credit the posted invoice with a credit memo.

    Exactly one of ``amount`` (currency) or ``percent`` (0-100, of the
    creditable pre-tax amount of the chosen lines when the stage runs: each
    line's capacity per ``tax_strategy``, see ``lifecycle.credit_capacity``)
    is set. ``lines`` picks
    the invoice lines to credit: ``None`` means every charge line; otherwise a
    list of 0-based line indexes and/or line names or SKUs. The amount is the
    pre-tax amount credited; tax is added per ``tax_strategy`` (``auto``:
    ``Calculate`` on lines with tax, ``Ignore`` on lines without). It is spread
    over the chosen lines in order, each capped so the memo (tax included)
    fits the line's open balance: a memo with an unapplied balance would
    settle the account's next posted invoice.
    """

    amount: Optional[float] = None
    percent: Optional[float] = None
    lines: Optional[list[Any]] = None
    tax_strategy: str = "auto"

    def to_dict(self) -> dict:
        return {
            "amount": self.amount,
            "percent": self.percent,
            "lines": self.lines,
            "tax_strategy": self.tax_strategy,
        }


@dataclass
class PaymentSpec:
    """``settlement.payment``: create a processed payment and apply it.

    ``amount: exact`` (the default) pays the open balance of the chosen lines
    when the stage runs. A number pays that much; ``percent`` pays that share
    of the open balance (over 100 is an over-payment). Whatever exceeds the
    open balance stays on the payment as an unapplied balance.
    """

    amount: Optional[float] = None  # None + percent None => exact
    percent: Optional[float] = None
    lines: Optional[list[Any]] = None

    @property
    def is_exact(self) -> bool:
        return self.amount is None and self.percent is None

    def to_dict(self) -> dict:
        return {
            "amount": "exact" if self.is_exact else self.amount,
            "percent": self.percent,
            "lines": self.lines,
        }


@dataclass
class SettlementSpec:
    """``settlement:`` block driving ``credit_applied`` / ``payment_applied``."""

    application_level: str = "auto"
    credit: Optional[CreditSpec] = None
    payment: Optional[PaymentSpec] = None

    def to_dict(self) -> dict:
        # Absent sub-blocks are omitted, not written as None: a None here
        # must never read back as a block (a credit-only manifest resumed to
        # payment_applied would otherwise pay the open balance unasked).
        data: dict = {"application_level": self.application_level}
        if self.credit is not None:
            data["credit"] = self.credit.to_dict()
        if self.payment is not None:
            data["payment"] = self.payment.to_dict()
        return data


def settlement_from_dict(data: Optional[dict]) -> Optional[SettlementSpec]:
    """Rebuild a :class:`SettlementSpec` from ``Manifest.settlement``."""
    if not data:
        return None
    return _coerce_settlement(data, "manifest.settlement")


def _coerce_line_selector(value: Any, where: str) -> Optional[list[Any]]:
    if value is None or value == "all":
        return None
    if isinstance(value, (int, str)) and not isinstance(value, bool):
        value = [value]
    if not isinstance(value, list) or not value:
        raise ConfigError(
            f"{where}: lines must be 'all', a line index, a line name/SKU, or a "
            f"non-empty list of those"
        )
    out: list[Any] = []
    for item in value:
        if isinstance(item, bool) or not isinstance(item, (int, str)):
            raise ConfigError(f"{where}: each lines entry must be an index or a name")
        if isinstance(item, int) and item < 0:
            raise ConfigError(f"{where}: line index must be >= 0 (got {item})")
        if isinstance(item, str) and not item.strip():
            raise ConfigError(f"{where}: line name must not be empty")
        out.append(item)
    return out


def _finite(value: float, where: str, field: str) -> float:
    """Refuse NaN and +/-inf: ``float()`` accepts ``.nan``/``.inf`` (YAML) and
    the strings "nan"/"inf", and NaN slips through every ``<``/``>`` check."""
    if not math.isfinite(value):
        raise ConfigError(f"{where}: {field} must be a finite number (got {value})")
    return value


def _coerce_positive(value: Any, where: str, field: str) -> float:
    if isinstance(value, bool):
        raise ConfigError(f"{where}: {field} must be a number")
    try:
        f = float(value)
    except (TypeError, ValueError) as exc:
        raise ConfigError(f"{where}: {field} must be a number") from exc
    _finite(f, where, field)
    if f <= 0:
        raise ConfigError(f"{where}: {field} must be > 0 (got {f:g})")
    # Not rounded here: the stage rounds to the invoice currency's decimal
    # places (CurrencyType.DecimalPlaces), which only the org knows.
    return f


def _coerce_credit(raw: Any, where: str) -> CreditSpec:
    if not isinstance(raw, dict):
        raise ConfigError(f"{where}: credit must be a mapping")
    unknown = set(raw) - {"amount", "percent", "lines", "tax_strategy"}
    if unknown:
        raise ConfigError(f"{where}: unknown credit field(s): {', '.join(sorted(unknown))}")
    has_amount = raw.get("amount") is not None
    has_percent = raw.get("percent") is not None
    if has_amount == has_percent:
        raise ConfigError(f"{where}: credit needs exactly one of 'amount' or 'percent'")
    amount = _coerce_positive(raw["amount"], where, "amount") if has_amount else None
    percent = _coerce_positive(raw["percent"], where, "percent") if has_percent else None
    if percent is not None and percent > 100:
        raise ConfigError(f"{where}: credit percent must be <= 100 (got {percent:g})")
    tax_strategy = raw.get("tax_strategy") or "auto"
    if tax_strategy not in _VALID_CREDIT_TAX_STRATEGIES:
        raise ConfigError(
            f"{where}: credit tax_strategy '{tax_strategy}' is not supported "
            f"(valid: {', '.join(sorted(_VALID_CREDIT_TAX_STRATEGIES))})"
        )
    return CreditSpec(
        amount=amount,
        percent=percent,
        lines=_coerce_line_selector(raw.get("lines"), f"{where}.lines"),
        tax_strategy=tax_strategy,
    )


def _coerce_payment(raw: Any, where: str) -> PaymentSpec:
    if raw == "exact":
        return PaymentSpec()
    if not isinstance(raw, dict):
        raise ConfigError(f"{where}: payment must be a mapping (or 'exact')")
    unknown = set(raw) - {"amount", "percent", "lines"}
    if unknown:
        raise ConfigError(f"{where}: unknown payment field(s): {', '.join(sorted(unknown))}")
    amount_raw = raw.get("amount")
    percent_raw = raw.get("percent")
    if amount_raw is not None and amount_raw != "exact" and percent_raw is not None:
        raise ConfigError(f"{where}: payment takes 'amount' or 'percent', not both")
    amount = None
    percent = None
    if amount_raw not in (None, "exact"):
        amount = _coerce_positive(amount_raw, where, "amount")
    if percent_raw is not None:
        if amount_raw == "exact":
            raise ConfigError(f"{where}: payment takes 'amount: exact' or 'percent', not both")
        percent = _coerce_positive(percent_raw, where, "percent")
        if percent > _MAX_PAYMENT_PERCENT:
            raise ConfigError(
                f"{where}: payment percent must be <= {_MAX_PAYMENT_PERCENT:g} (got {percent:g})"
            )
    return PaymentSpec(
        amount=amount,
        percent=percent,
        lines=_coerce_line_selector(raw.get("lines"), f"{where}.lines"),
    )


def _coerce_settlement(raw: Any, where: str) -> Optional[SettlementSpec]:
    if raw is None:
        return None
    if not isinstance(raw, dict):
        raise ConfigError(f"{where}: settlement must be a mapping")
    unknown = set(raw) - {"application_level", "credit", "payment"}
    if unknown:
        raise ConfigError(
            f"{where}: unknown settlement field(s): {', '.join(sorted(unknown))}"
        )
    level = raw.get("application_level") or "auto"
    if level not in _VALID_APPLICATION_LEVELS:
        raise ConfigError(
            f"{where}: settlement.application_level '{level}' is not valid "
            f"(valid: {', '.join(sorted(_VALID_APPLICATION_LEVELS))})"
        )
    credit = (
        _coerce_credit(raw["credit"], f"{where}.settlement.credit")
        if raw.get("credit") is not None else None
    )
    # ``payment: null`` (or a bare ``payment:``) is absent, like a missing
    # key; ask for an exact payment with ``payment: exact`` or ``payment: {}``.
    payment = (
        _coerce_payment(raw["payment"], f"{where}.settlement.payment")
        if raw.get("payment") is not None else None
    )
    return SettlementSpec(application_level=level, credit=credit, payment=payment)


def _resolve_settlement(
    merged: dict[str, Any], stage: str, where: str
) -> Optional[SettlementSpec]:
    """Parse ``settlement:`` and check it against ``stage``.

    A block inherited from the config-level ``defaults`` is dropped on a
    scenario that stops before the settlement stages, so one config can share
    settlement defaults across scenarios that stop at different stages. A
    block set on the scenario itself is kept whatever the stage, and a kept
    block is kept whole: the first settlement step records all of it, so a
    run that stops at ``credit_applied`` can be stepped on to
    ``payment_applied``. Only real contradictions are errors (see
    :func:`check_settlement_stage`).

    ``cli step`` evaluates the block against its ``--to-stage`` instead of the
    file's own ``target_stage`` (``merged["_settlement_stage"]``, set by
    :func:`load_scenarios`); a scenario without any block is then skipped
    rather than refused, and the stage check is left to the caller, which
    applies it to the one scenario matching the manifest
    (:func:`check_settlement_stage`) -- an unrelated scenario in the same
    file must not make the resume fail.
    """
    override = merged.get("_settlement_stage")
    if override:
        stage = override
    settlement = _coerce_settlement(merged.get("settlement"), where)
    if override and settlement is None:
        return None
    explicit = "settlement" in merged.get("_explicit_keys", set(merged))
    if not explicit and stage not in _SETTLEMENT_STAGES:
        return None
    if not override:
        check_settlement_stage(settlement, stage, where)
    return settlement


def check_settlement_stage(
    settlement: Optional[SettlementSpec], stage: str, where: str
) -> None:
    """Reject a settlement stage with nothing to do.

    ``credit_applied`` needs a ``credit`` block and ``payment_applied`` a
    ``payment`` block, or the target stage would create nothing. A block whose
    stages lie past the target (a ``payment`` part with target
    ``credit_applied``, or any block with an earlier target such as
    ``--target-stage invoice_posted``) is not a contradiction: those parts
    are simply not reached yet. The manifest records the whole block when
    its first settlement step starts; a run that stopped before the
    settlement stages records nothing, and ``cli step`` then takes the block
    from ``--config``.
    """
    if stage not in _SETTLEMENT_STAGES:
        return
    if settlement is None or (settlement.credit is None and settlement.payment is None):
        raise ConfigError(
            f"{where}: target_stage '{stage}' needs a 'settlement:' block "
            f"with 'credit:' and/or 'payment:'"
        )
    if stage == "credit_applied" and settlement.credit is None:
        raise ConfigError(
            f"{where}: target_stage 'credit_applied' needs 'settlement.credit'"
        )
    if stage == "payment_applied" and settlement.payment is None:
        raise ConfigError(
            f"{where}: target_stage 'payment_applied' needs 'settlement.payment' "
            f"(for a credit only, set target_stage: credit_applied)"
        )


def _load_file(path: str) -> dict:
    if not os.path.exists(path):
        raise ConfigError(f"config file not found: {path}")
    try:
        with open(path, encoding="utf-8") as f:
            text = f.read()
    except (OSError, UnicodeError) as exc:
        raise ConfigError(f"the config cannot be used: could not read config {path}: {exc}") from exc
    # JSON is a YAML subset; PyYAML parses both, but only import it when needed.
    try:
        import yaml
    except ImportError as exc:  # pragma: no cover - yaml is a hard dep in practice
        raise ConfigError(
            "PyYAML is required to read --config files (pip install pyyaml)"
        ) from exc
    try:
        data = yaml.safe_load(text)
    except yaml.YAMLError as exc:
        raise ConfigError(f"could not parse config {path}: {exc}") from exc
    if data is None:
        return {}
    if not isinstance(data, dict):
        raise ConfigError(f"config {path} must be a mapping at the top level")
    return data


def load_config_data(path: Any) -> dict[str, Any]:
    """Load one config mapping for planning and replay without dropping `plan`."""
    try:
        path = os.fspath(path)
    except TypeError as exc:
        raise ConfigError("config path must be a non-empty string or path") from exc
    if not isinstance(path, str) or not path.strip():
        raise ConfigError("config path must be a non-empty string")
    return _load_file(path)


def _cli_overrides(args: Any) -> dict[str, Any]:
    """Pick the CLI flags the user explicitly set (None == not set).

    ``with_opportunity`` is store_true: only a True value is treated as an
    override (a flag can't express "force false").
    """
    overrides: dict[str, Any] = {}
    if getattr(args, "target_stage", None) is not None:
        overrides["target_stage"] = args.target_stage
    if getattr(args, "account", None) is not None:
        overrides["account"] = args.account
    if getattr(args, "product", None) is not None:
        overrides["product"] = args.product
    if getattr(args, "opportunity_stage", None) is not None:
        overrides["opportunity_stage"] = args.opportunity_stage
    if getattr(args, "count", None) is not None:
        overrides["count"] = args.count
    if getattr(args, "with_opportunity", False):
        overrides["with_opportunity"] = True
    return overrides


def _scalar_or_pair(value: Any, where: str, field: str) -> tuple[Any, Any]:
    """Unpack ``v`` or ``[lo, hi]`` into a ``(lo, hi)`` pair of raw values.

    Shared by every numeric-range coercion below. Type-coercion and bound
    validation live in the callers so each can express its own rules
    (int vs float, >=0 vs >=1, percent cap, etc.) with field-specific
    error messages.
    """
    if isinstance(value, (list, tuple)):
        if len(value) != 2:
            raise ConfigError(
                f"{where}: {field} range must have exactly 2 values [min, max]"
            )
        return value[0], value[1]
    return value, value


def _coerce_discount(value: Any, where: str) -> Optional[tuple[float, float]]:
    """Normalize a discount into an inclusive ``(min, max)`` percent range.

    Accepts a scalar (``10`` -> ``(10, 10)``) or a 2-element list/tuple
    (``[5, 25]`` -> ``(5.0, 25.0)``). Returns ``None`` for an unset discount.
    Percents must be within ``0..100`` and ``min <= max``.
    """
    if value is None:
        return None
    lo, hi = _scalar_or_pair(value, where, "discount")
    try:
        lo, hi = float(lo), float(hi)
    except (TypeError, ValueError) as exc:
        raise ConfigError(f"{where}: discount must be number(s)") from exc
    _finite(lo, where, "discount")
    _finite(hi, where, "discount")
    if lo > hi:
        raise ConfigError(f"{where}: discount min ({lo}) > max ({hi})")
    if lo < 0 or hi > 100:
        raise ConfigError(f"{where}: discount percent must be within 0..100")
    return (lo, hi)


def _coerce_term_unit(value: Any, where: str) -> str:
    """Normalize a PricingTermUnit value with the one allowed alias.

    Salesforce picklists are case-sensitive on write; the harness mirrors
    that strictness rather than silently lower/title-casing input.
    """
    if not isinstance(value, str):
        raise ConfigError(f"{where}: term.unit must be a string")
    canon = _TERM_UNIT_ALIASES.get(value, value)
    if canon not in VALID_TERM_UNITS:
        raise ConfigError(
            f"{where}: term.unit must be one of "
            f"{', '.join(sorted(VALID_TERM_UNITS))} (got {value!r}; "
            f"only alias is 'Years' -> 'Annual')"
        )
    return canon


def _coerce_term(value: Any, where: str) -> Optional[Term]:
    """Normalize a ``term`` config into a :class:`Term`.

    Two shapes:

    * Bare positive int (``term: 36``) -> ``Term(36, None)``. The runner
      promotes ``unit`` from the resolved PSM's ``PricingTermUnit`` once the
      PBE is known, since the platform binds the line to a PBE whose model
      already declares a unit.
    * Mapping (``term: {count: 3, unit: Annual}``) -> ``Term(3, "Annual")``.
      The runner enforces ``unit == psm.pricing_term_unit`` post-resolution
      (after ``Years -> Annual`` aliasing) and raises ``ConfigError`` on a
      mismatch; switching PSMs is never implicit.
    """
    if value is None:
        return None
    if isinstance(value, bool):  # Python: True/False are ints. Reject explicitly.
        raise ConfigError(f"{where}: term must be an int or a mapping (got bool)")
    if isinstance(value, int):
        if value < 1:
            raise ConfigError(f"{where}: term must be >= 1 (got {value})")
        if value > _MAX_TERM_COUNT:
            raise ConfigError(
                f"{where}: term must be <= {_MAX_TERM_COUNT} (got {value}); "
                f"typo? remember the unit comes from the selling model"
            )
        return Term(count=value, unit=None)
    if isinstance(value, dict):
        if "count" not in value:
            raise ConfigError(f"{where}: term mapping requires 'count'")
        try:
            count = int(value["count"])
        except (TypeError, ValueError) as exc:
            raise ConfigError(f"{where}: term.count must be an integer") from exc
        if count < 1:
            raise ConfigError(f"{where}: term.count must be >= 1 (got {count})")
        if count > _MAX_TERM_COUNT:
            raise ConfigError(
                f"{where}: term.count must be <= {_MAX_TERM_COUNT} (got {count})"
            )
        unit_raw = value.get("unit")
        unit = _coerce_term_unit(unit_raw, where) if unit_raw is not None else None
        return Term(count=count, unit=unit)
    raise ConfigError(
        f"{where}: term must be an int or a mapping {{count, unit}} "
        f"(got {type(value).__name__})"
    )


# Defensive upper bound on a relative end_date offset. Sized so that no realistic
# multi-year subscription (max term 120 of any unit) gets clipped, but a typo
# like ``"3650d"`` is caught.
_MAX_END_DATE_OFFSET = 365 * 20  # 20 years in days
_MAX_END_DATE_MONTHS = 12 * 20   # 20 years in calendar months


def _parse_relative_end_date(token: str, where: str) -> EndDateOverride:
    """Parse a ``"<int><unit>"`` token into an :class:`EndDateOverride`.

    Units: ``d`` (days), ``mo`` (calendar months), ``q`` (quarters = 3 mo),
    ``y`` (years = 12 mo). The bare ``"m"`` suffix is rejected as ambiguous --
    the user must spell ``"mo"``.
    """
    # Longest suffix first so ``"mo"`` matches before ``"o"`` would.
    for suffix in ("mo", "d", "q", "y"):
        if token.endswith(suffix):
            digits = token[: -len(suffix)]
            break
    else:
        if token.endswith("m"):
            raise ConfigError(
                f"{where}: end_date unit 'm' is ambiguous -- use 'mo' for months "
                f"(got {token!r})"
            )
        raise ConfigError(
            f"{where}: end_date relative offset must end in one of "
            f"{', '.join(sorted(END_DATE_UNITS))} (got {token!r})"
        )
    try:
        count = int(digits)
    except ValueError as exc:
        raise ConfigError(
            f"{where}: end_date offset must be <int><unit> (got {token!r})"
        ) from exc
    if count <= 0:
        raise ConfigError(
            f"{where}: end_date offset must be positive (got {token!r}); "
            f"end_date only supports forward offsets from StartDate"
        )
    if suffix == "d":
        if count > _MAX_END_DATE_OFFSET:
            raise ConfigError(
                f"{where}: end_date offset {count}d exceeds {_MAX_END_DATE_OFFSET}d "
                f"(20 years); typo?"
            )
        return EndDateOverride(days=count)
    months = {"mo": count, "q": count * 3, "y": count * 12}[suffix]
    if months > _MAX_END_DATE_MONTHS:
        raise ConfigError(
            f"{where}: end_date offset {token} exceeds {_MAX_END_DATE_MONTHS} "
            f"months (20 years); typo?"
        )
    return EndDateOverride(months=months)


def _coerce_end_date(value: Any, where: str) -> Optional[EndDateOverride]:
    """Normalize an ``end_date`` config into an :class:`EndDateOverride`.

    Accepts:

      * ``None`` -> ``None`` (platform derives EndDate from StartDate+Term).
      * Absolute ISO date: ``"2027-01-14"`` or a YAML-parsed ``date``.
      * Bare positive int: ``364`` -> 364 days forward from StartDate.
      * Suffixed string: ``"12mo"``, ``"1y"``, ``"3q"``, ``"364d"``.

    Rejected:

      * Negative offsets / zero (forward-only by design).
      * Ambiguous ``"12m"`` (must spell ``"12mo"``).
      * Any other unit suffix.

    The override is resolved against the line's drawn StartDate at lifecycle
    time -- carried unresolved here so a scenario-level ``end_date`` co-terms
    every line on a quote to the same calendar anchor.
    """
    if value is None:
        return None
    if isinstance(value, bool):  # Python: True/False are ints. Reject explicitly.
        raise ConfigError(f"{where}: end_date must not be a bool")
    if isinstance(value, date):  # PyYAML parses bare YYYY-MM-DD as a date.
        return EndDateOverride(absolute=value)
    if isinstance(value, int):
        if value <= 0:
            raise ConfigError(
                f"{where}: end_date offset must be positive (got {value}); "
                f"end_date only supports forward offsets from StartDate"
            )
        if value > _MAX_END_DATE_OFFSET:
            raise ConfigError(
                f"{where}: end_date offset {value} days exceeds "
                f"{_MAX_END_DATE_OFFSET} (20 years); typo?"
            )
        return EndDateOverride(days=value)
    if isinstance(value, str):
        tok = value.strip()
        if not tok:
            raise ConfigError(f"{where}: end_date must not be empty")
        # Absolute ISO date string.
        try:
            return EndDateOverride(absolute=date.fromisoformat(tok))
        except ValueError:
            pass  # not an ISO date -- try the relative-offset path.
        return _parse_relative_end_date(tok, where)
    raise ConfigError(
        f"{where}: end_date must be an ISO date, an int (days), or "
        f"<int><unit> (d/mo/q/y); got {type(value).__name__}"
    )


def _coerce_quantity(value: Any, where: str) -> tuple[int, int]:
    """Normalize a quantity into an inclusive ``(min, max)`` integer range.

    Accepts a scalar (``5`` -> ``(5, 5)``) or a 2-element list/tuple
    (``[1, 10]`` -> ``(1, 10)``). Both bounds must be integers >= 1 and
    ``min <= max``.
    """
    return _coerce_int_range(value, where, "quantity", minimum=1)


def _coerce_float_range(value: Any, where: str, field: str) -> tuple[float, float]:
    """Normalize a numeric range into ``(lo, hi)`` floats. Scalar => ``(x, x)``."""
    lo, hi = _scalar_or_pair(value, where, field)
    try:
        lo, hi = float(lo), float(hi)
    except (TypeError, ValueError) as exc:
        raise ConfigError(f"{where}: {field} must be number(s)") from exc
    _finite(lo, where, field)
    _finite(hi, where, field)
    if lo > hi:
        raise ConfigError(f"{where}: {field} min ({lo}) > max ({hi})")
    if lo < 0:
        raise ConfigError(f"{where}: {field} must be >= 0 (got {lo})")
    return (lo, hi)


def _coerce_int_range(
    value: Any, where: str, field: str, *, minimum: int = 1
) -> tuple[int, int]:
    """Normalize a non-negative int range. Scalar => ``(x, x)``."""
    lo, hi = _scalar_or_pair(value, where, field)

    def as_int(raw: Any, label: str) -> int:
        if isinstance(raw, float) and not raw.is_integer():
            raise ConfigError(f"{where}: {field} {label} must be an integer")
        try:
            return int(raw)
        except (TypeError, ValueError) as exc:
            raise ConfigError(f"{where}: {field} must be integer(s)") from exc

    lo, hi = as_int(lo, "min"), as_int(hi, "max")
    if lo > hi:
        raise ConfigError(f"{where}: {field} min ({lo}) > max ({hi})")
    if lo < minimum:
        raise ConfigError(f"{where}: {field} must be >= {minimum} (got {lo})")
    return (lo, hi)


def _coerce_usage(raw: Any, where: str) -> Optional[UsageSpec]:
    """Build a :class:`UsageSpec` from a product entry's ``usage:`` block."""
    if raw is None:
        return None
    if not isinstance(raw, dict):
        raise ConfigError(f"{where}: 'usage' must be a mapping")
    if "quantity" not in raw:
        raise ConfigError(f"{where}: usage requires 'quantity' (number or [min, max])")
    if "records_per_line" not in raw:
        raise ConfigError(
            f"{where}: usage requires 'records_per_line' (int or [min, max])"
        )

    quantity = _coerce_float_range(raw["quantity"], where, "usage.quantity")
    records = _coerce_int_range(
        raw["records_per_line"], where, "usage.records_per_line", minimum=1
    )
    days_raw = raw.get("days_back", 0)
    try:
        days_back = int(days_raw)
    except (TypeError, ValueError) as exc:
        raise ConfigError(f"{where}: usage.days_back must be an integer") from exc
    if days_back < 0:
        raise ConfigError(f"{where}: usage.days_back must be >= 0 (got {days_back})")

    resource = raw.get("resource")
    if resource is not None and not isinstance(resource, str):
        raise ConfigError(f"{where}: usage.resource must be a string code")
    uom = raw.get("unit_of_measure")
    if uom is not None and not isinstance(uom, str):
        raise ConfigError(f"{where}: usage.unit_of_measure must be a string UnitCode")
    if uom is not None and resource is None:
        raise ConfigError(
            f"{where}: usage.unit_of_measure requires an explicit usage.resource"
        )

    return UsageSpec(
        quantity=quantity,
        records_per_line=records,
        days_back=days_back,
        resource=resource,
        unit_of_measure=uom,
    )


def _parse_date_token(value: Any, where: str, as_of: Optional[date] = None) -> date:
    """Resolve one date token to a concrete ``date``.

    Accepts ``today``, a relative day offset (``+30`` / ``-15`` / ``+30d`` ==
    today +/- N days), or an ISO ``YYYY-MM-DD`` string. Used for both ends of a
    ``start_date`` range and for a ``around:`` anchor.
    """
    if isinstance(value, date):  # PyYAML parses bare YYYY-MM-DD as a date
        return value
    if not isinstance(value, str):
        raise ConfigError(f"{where}: date must be a string (got {value!r})")
    tok = value.strip()
    anchor = as_of or date.today()
    if tok.lower() == "today":
        return anchor
    if tok and tok[0] in "+-":
        digits = tok[1:-1] if tok.lower().endswith("d") else tok[1:]
        try:
            days = int(digits)
        except ValueError as exc:
            raise ConfigError(
                f"{where}: relative date must be +N / -N / +Nd (got {value!r})"
            ) from exc
        from datetime import timedelta
        return anchor + timedelta(days=(-days if tok[0] == "-" else days))
    try:
        return date.fromisoformat(tok)
    except ValueError as exc:
        raise ConfigError(
            f"{where}: date must be ISO YYYY-MM-DD, 'today', or +/-N (got {value!r})"
        ) from exc


def _coerce_start_date(
    value: Any, where: str, as_of: Optional[date] = None
) -> Optional[tuple[date, date]]:
    """Normalize a ``start_date`` spec into an inclusive ``(lo, hi)`` date range.

    A concrete date is drawn uniformly from ``[lo, hi]`` per transaction (so a
    range spreads quotes over time). Accepts:

      * unset / ``None`` -> ``None`` (lifecycle defaults the line StartDate to today)
      * exact: ``"2026-03-15"`` / ``today`` / ``"+30"`` -> ``(d, d)``
      * range list: ``["2026-01-01", "2026-03-31"]`` -> ``(lo, hi)``
      * range map: ``{from: ..., to: ...}`` -> ``(lo, hi)``
      * window map: ``{around: <anchor>, plus_or_minus: N}`` -> ``(anchor-N, anchor+N)``
        (``around`` defaults to today; ``plus_or_minus`` is a day count >= 0)
    """
    if value is None:
        return None
    if isinstance(value, dict):
        if "around" in value or "anchor" in value:
            anchor = _parse_date_token(
                value.get("around", value.get("anchor", "today")), where, as_of)
            pm_raw = value.get("plus_or_minus", value.get("pm", 0))
            try:
                pm = int(pm_raw)
            except (TypeError, ValueError) as exc:
                raise ConfigError(
                    f"{where}: start_date plus_or_minus must be an integer"
                ) from exc
            if pm < 0:
                raise ConfigError(f"{where}: start_date plus_or_minus must be >= 0")
            from datetime import timedelta
            return (anchor - timedelta(days=pm), anchor + timedelta(days=pm))
        if "from" in value or "to" in value:
            lo = _parse_date_token(value["from"], where, as_of) if "from" in value else (as_of or date.today())
            hi = _parse_date_token(value["to"], where, as_of) if "to" in value else lo
        else:
            raise ConfigError(
                f"{where}: start_date map needs 'around'/'anchor' or 'from'/'to'"
            )
    elif isinstance(value, (list, tuple)):
        if len(value) != 2:
            raise ConfigError(
                f"{where}: start_date range must have exactly 2 values [from, to]"
            )
        lo = _parse_date_token(value[0], where, as_of)
        hi = _parse_date_token(value[1], where, as_of)
    else:
        d = _parse_date_token(value, where, as_of)
        return (d, d)
    if lo > hi:
        raise ConfigError(
            f"{where}: start_date range start ({lo}) is after end ({hi})"
        )
    return (lo, hi)


def _coerce_enum(
    value: Any, where: str, field: str, valid: set[str]
) -> Optional[str]:
    """Validate an optional picklist value against ``valid`` (None => omit)."""
    if value is None:
        return None
    if not isinstance(value, str) or value not in valid:
        raise ConfigError(
            f"{where}: {field} must be one of {', '.join(sorted(valid))} (got {value!r})"
        )
    return value


def _coerce_product_currency(value: Any, where: str) -> Optional[str]:
    if value is None:
        return None
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z]{3}", value.strip()):
        raise ConfigError(f"{where}: currency must be a three-letter ISO code")
    return value.strip().upper()


def _coerce_product_option(
    raw: Any,
    where: str,
    default_qty: Any,
    default_discount: Any,
    default_selling_model: Any,
    default_currency: Optional[str] = None,
) -> ProductOption:
    """Build one :class:`ProductOption` from a ``products[]`` entry (a mapping).

    Per-entry ``quantity``/``discount``/``selling_model``/``currency`` win over the
    scenario-level fallbacks, mirroring how a scenario field wins over
    ``defaults``. ``period_boundary``/``billing_frequency`` are per-product only
    (no scenario-level fallback) -- they're product-specific proration knobs.
    """
    if not isinstance(raw, dict) or not raw.get("sku"):
        raise ConfigError(f"{where}: each product needs an 'sku'")
    qty = raw["quantity"] if "quantity" in raw else default_qty
    disc = raw["discount"] if "discount" in raw else default_discount
    selling_model = (
        raw["selling_model"] if "selling_model" in raw else default_selling_model
    )
    if selling_model is not None and not isinstance(selling_model, str):
        raise ConfigError(f"{where}: selling_model must be a string")
    return ProductOption(
        sku=raw["sku"],
        quantity=_coerce_quantity(qty, where),
        discount=_coerce_discount(disc, where),
        period_boundary=_coerce_enum(
            raw.get("period_boundary"), where, "period_boundary",
            _VALID_PERIOD_BOUNDARIES),
        billing_frequency=_coerce_enum(
            raw.get("billing_frequency"), where, "billing_frequency",
            _VALID_BILLING_FREQUENCIES),
        usage=_coerce_usage(raw.get("usage"), where),
        term=_coerce_term(raw.get("term"), where),
        selling_model=selling_model,
        currency=_coerce_product_currency(raw.get("currency", default_currency), where),
        end_date=_coerce_end_date(raw.get("end_date"), where),
    )


def _coerce_count(merged: dict[str, Any], where: str) -> int:
    """Common count parsing shared by every kind's coercer."""
    count = merged.get("count", 1)
    if isinstance(count, bool) or not isinstance(count, int):
        raise ConfigError(f"{where}: count must be an integer")
    if count < 1:
        raise ConfigError(f"{where}: count must be >= 1 (got {count})")
    return count


def _enforce_plan_transaction_limit(specs: list[Any], plan: Optional[RunPlanConfig]) -> list[Any]:
    if plan and plan.max_transactions is not None:
        total = sum(spec.count for spec in specs)
        if total > plan.max_transactions:
            raise ConfigError(
                f"plan.max_transactions is {plan.max_transactions}, but scenarios request {total} transactions"
            )
    return specs


def _coerce_target_stage(merged: dict[str, Any], kind: str, where: str) -> str:
    """Validate ``target_stage`` against the kind-specific allowlist.

    Each kind defines its own valid stage set in :data:`_KIND_VALID_STAGES`.
    ``invoice_ingestion`` defaults to ``invoice_draft`` when the user does not
    pin a stage: Posted ingestion needs a non-taxable TaxTreatment seeded in
    the org, so opting in deliberately is friendlier than silently inheriting
    the global ``invoice_posted`` default.
    """
    valid = _KIND_VALID_STAGES[kind]
    if kind == "invoice_ingestion":
        default_stage = "invoice_draft"
    elif "invoice_posted" in valid:
        default_stage = "invoice_posted"
    else:
        default_stage = next(iter(valid))
    target_stage_explicit = merged.get(
        "_target_stage_explicit", "target_stage" in merged
    )
    stage = merged.get("target_stage") or default_stage
    if (
        kind == "invoice_ingestion"
        and not target_stage_explicit
        and stage == _BUILTIN_DEFAULTS["target_stage"]
    ):
        stage = default_stage
    if stage not in valid:
        raise ConfigError(
            f"{where}: target_stage '{stage}' is not valid for kind '{kind}' "
            f"(valid: {', '.join(sorted(valid))})"
        )
    return stage


def _coerce_sales_transaction_spec(
    merged: dict[str, Any], kind: str, where: str
) -> ScenarioSpec:
    stage = _coerce_target_stage(merged, kind, where)
    count = _coerce_count(merged, where)
    account_allocation = _coerce_account_allocation(merged.get("accounts"), where)
    if account_allocation is not None and merged.get("account") is not None:
        raise ConfigError(f"{where}: use either account or accounts, not both")
    if account_allocation is not None and count != account_allocation.distinct * account_allocation.per_account:
        raise ConfigError(
            f"{where}: count {count} must equal accounts.distinct * accounts.per_account "
            f"({account_allocation.distinct * account_allocation.per_account})"
        )
    selection = merged.get("selection", "random")
    if not isinstance(selection, str) or selection not in _VALID_SELECTIONS:
        raise ConfigError(
            f"{where}: selection must be one of {', '.join(sorted(_VALID_SELECTIONS))} "
            f"(got {selection!r})"
        )
    min_lines = merged.get("min_lines")
    max_lines = merged.get("max_lines")
    for key, value in (("min_lines", min_lines), ("max_lines", max_lines)):
        if value is not None and (
            isinstance(value, bool) or not isinstance(value, int) or value < 1
        ):
            raise ConfigError(f"{where}: {key} must be a positive integer")
    if min_lines is not None and max_lines is not None and min_lines > max_lines:
        raise ConfigError(f"{where}: min_lines cannot exceed max_lines")

    # Reject Opportunity-linked knobs on the direct-Order kind. The R262
    # Order sobject has no ``OpportunityId`` field (live-verified via describe
    # on 2026-06-25 against a 262 scratch org); placing the field on the PST
    # graph returns ``INVALID_FIELD``. Surfacing this at config-parse time
    # avoids a deterministic PST failure 5 stages later. See
    # docs/contracts-sales-txn-order.md § 2.
    if kind == "sales_txn_order":
        if merged.get("with_opportunity"):
            raise ConfigError(
                f"{where}: 'with_opportunity' is not valid for kind "
                f"'sales_txn_order' (R262 Order has no OpportunityId field; "
                f"use kind 'sales_txn_quote' to link a Quote to an Opportunity)"
            )
        if merged.get("opportunity_close_date") is not None:
            raise ConfigError(
                f"{where}: 'opportunity_close_date' is not valid for kind 'sales_txn_order'"
            )
        if merged.get("opportunity_stage") is not None:
            raise ConfigError(
                f"{where}: 'opportunity_stage' is not valid for kind "
                f"'sales_txn_order' (R262 Order has no OpportunityId field; "
                f"the direct-Order PST chain does not create an Opportunity)"
            )

    # Scenario-level quantity/discount are the fallback each product entry
    # inherits unless it sets its own; `product:` is shorthand for a one-entry
    # pool. `products:` is the pool a transaction draws a random subset from.
    default_qty = merged.get("quantity", 1)
    default_discount = merged.get("discount")
    default_currency = _coerce_product_currency(merged.get("currency"), where)
    default_selling_model = merged.get("selling_model")
    if default_selling_model is not None and not isinstance(default_selling_model, str):
        raise ConfigError(f"{where}: selling_model must be a string")
    products_raw = merged.get("products")
    if selection == "exact" and products_raw == []:
        raise ConfigError(f"{where}: selection 'exact' requires at least one product")
    if products_raw:
        if not isinstance(products_raw, list):
            raise ConfigError(f"{where}: 'products' must be a list")
        products = [
            _coerce_product_option(
                p,
                f"{where}.products[{i}]",
                default_qty,
                default_discount,
                default_selling_model,
                default_currency,
            )
            for i, p in enumerate(products_raw)
        ]
    else:
        # No explicit pool: a single (possibly auto-discovered) product line.
        # Scenario-level proration knobs apply to this one line if set.
        products = [
            ProductOption(
                sku=merged.get("product"),
                quantity=_coerce_quantity(default_qty, where),
                discount=_coerce_discount(default_discount, where),
                period_boundary=_coerce_enum(
                    merged.get("period_boundary"), where, "period_boundary",
                    _VALID_PERIOD_BOUNDARIES),
                billing_frequency=_coerce_enum(
                    merged.get("billing_frequency"), where, "billing_frequency",
                    _VALID_BILLING_FREQUENCIES),
                selling_model=default_selling_model,
                currency=default_currency,
            )
        ]

    settlement = _resolve_settlement(merged, stage, where)
    line_count = len(products)
    if min_lines is not None and min_lines > line_count:
        raise ConfigError(
            f"{where}: min_lines {min_lines} exceeds the {line_count} declared product line(s)"
        )
    if max_lines is not None and max_lines > line_count:
        raise ConfigError(
            f"{where}: max_lines {max_lines} exceeds the {line_count} declared product line(s)"
        )
    if selection == "exact" and (
        (min_lines is not None and min_lines > line_count)
        or (max_lines is not None and max_lines < line_count)
    ):
        raise ConfigError(
            f"{where}: exact selection places all {line_count} declared lines, "
            "outside the requested min_lines/max_lines bounds"
        )

    as_of = merged.get("_as_of") or date.today()
    opportunity_stage = merged.get("opportunity_stage")
    if opportunity_stage is not None and (
        not isinstance(opportunity_stage, str) or not opportunity_stage.strip()
    ):
        raise ConfigError(f"{where}: opportunity_stage must be a non-empty string")
    close_date_raw = merged.get("opportunity_close_date")
    opportunity_close_date = (
        _parse_date_token(close_date_raw, f"{where}.opportunity_close_date", as_of)
        if close_date_raw is not None else as_of + timedelta(days=30)
    ) if kind == "sales_txn_quote" else None
    source_config = dict(merged.get("_source_config", {}))
    if opportunity_close_date is not None:
        source_config["opportunity_close_date"] = opportunity_close_date.isoformat()
    return ScenarioSpec(
        account=merged.get("account"),
        products=products,
        target_stage=stage,
        with_opportunity=bool(merged.get("with_opportunity", False)),
        opportunity_stage=opportunity_stage,
        count=count,
        kind=kind,
        opportunity_close_date=opportunity_close_date,
        selection=selection,
        min_lines=min_lines,
        max_lines=max_lines,
        account_allocation=account_allocation,
        start_date=_coerce_start_date(
            merged.get("start_date"), where, merged.get("_as_of")
        ),
        term=_coerce_term(merged.get("term"), where),
        end_date=_coerce_end_date(merged.get("end_date"), where),
        settlement=settlement,
        source_config=source_config,
        as_of=as_of,
    )


def _coerce_invoice_line(
    raw: Any, where: str, as_of: Optional[date] = None
) -> InvoiceLineSpec:
    """Build one :class:`InvoiceLineSpec` from an ``invoice_lines[]`` entry."""
    if not isinstance(raw, dict):
        raise ConfigError(f"{where}: each invoice_line entry must be a mapping")
    name = raw.get("name")
    if not isinstance(name, str) or not name.strip():
        raise ConfigError(f"{where}: invoice line requires a non-empty 'name'")

    quantity = raw.get("quantity", 1.0)
    try:
        quantity_f = float(quantity)
    except (TypeError, ValueError) as exc:
        raise ConfigError(f"{where}: quantity must be a number") from exc
    _finite(quantity_f, where, "quantity")
    if quantity_f <= 0:
        raise ConfigError(f"{where}: quantity must be > 0 (got {quantity_f})")

    unit_price = raw.get("unit_price", 0.0)
    try:
        unit_price_f = float(unit_price)
    except (TypeError, ValueError) as exc:
        raise ConfigError(f"{where}: unit_price must be a number") from exc
    _finite(unit_price_f, where, "unit_price")
    if unit_price_f < 0:
        raise ConfigError(f"{where}: unit_price must be >= 0 (got {unit_price_f})")

    charge_amount = raw.get("charge_amount")
    if charge_amount is not None:
        try:
            charge_amount = float(charge_amount)
        except (TypeError, ValueError) as exc:
            raise ConfigError(f"{where}: charge_amount must be a number") from exc
        _finite(charge_amount, where, "charge_amount")

    sku = raw.get("sku")
    if sku is not None and not isinstance(sku, str):
        raise ConfigError(f"{where}: sku must be a string")

    description = raw.get("description")
    if description is not None and not isinstance(description, str):
        raise ConfigError(f"{where}: description must be a string")

    line_start = raw.get("line_start_date")
    line_end = raw.get("line_end_date")
    if line_start is not None:
        line_start = _parse_date_token(line_start, where, as_of)
    if line_end is not None:
        line_end = _parse_date_token(line_end, where, as_of)
    if line_start and line_end and line_start > line_end:
        raise ConfigError(
            f"{where}: line_start_date ({line_start}) is after "
            f"line_end_date ({line_end})"
        )

    taxable = bool(raw.get("taxable", False))

    tax = _coerce_line_tax(raw.get("tax"), where, as_of)

    return InvoiceLineSpec(
        name=name,
        sku=sku,
        quantity=quantity_f,
        unit_price=unit_price_f,
        charge_amount=charge_amount,
        line_start_date=line_start,
        line_end_date=line_end,
        taxable=taxable,
        description=description,
        tax=tax,
    )


def _coerce_tax_amount(raw: Any, where: str, field: str) -> Optional[float]:
    """Coerce a non-negative tax amount/rate value."""
    if raw is None:
        return None
    try:
        v = float(raw)
    except (TypeError, ValueError) as exc:
        raise ConfigError(f"{where}: {field} must be a number") from exc
    _finite(v, where, field)
    if v < 0:
        raise ConfigError(f"{where}: {field} must be >= 0 (got {v})")
    return v


def _coerce_tax_string(raw: Any, where: str, field: str) -> Optional[str]:
    """Coerce an optional string tax field, refusing empty/whitespace values."""
    if raw is None:
        return None
    if not isinstance(raw, str) or not raw.strip():
        raise ConfigError(f"{where}: {field} must be a non-empty string")
    return raw


def _coerce_line_tax(
    raw: Any, where: str, as_of: Optional[date] = None
) -> Optional[LineTaxSpec]:
    """Parse a per-line ``tax:`` override block into a :class:`LineTaxSpec`."""
    if raw is None:
        return None
    if not isinstance(raw, dict):
        raise ConfigError(f"{where}: 'tax' must be a mapping")
    sub = f"{where}.tax"
    effective_date = raw.get("effective_date")
    if effective_date is not None:
        effective_date = _parse_date_token(effective_date, sub, as_of)
    return LineTaxSpec(
        rate=_coerce_tax_amount(raw.get("rate"), sub, "rate"),
        amount=_coerce_tax_amount(raw.get("amount"), sub, "amount"),
        name=_coerce_tax_string(raw.get("name"), sub, "name"),
        code=_coerce_tax_string(raw.get("code"), sub, "code"),
        effective_date=effective_date,
        transaction_number=_coerce_tax_string(
            raw.get("transaction_number"), sub, "transaction_number"
        ),
        document_number=_coerce_tax_string(
            raw.get("document_number"), sub, "document_number"
        ),
        exempt_amount=_coerce_tax_amount(
            raw.get("exempt_amount"), sub, "exempt_amount"
        ),
        description=_coerce_tax_string(
            raw.get("description"), sub, "description"
        ),
    )


def _coerce_scenario_tax_defaults(
    raw: Any, where: str, as_of: Optional[date] = None
) -> Optional[ScenarioTaxDefaults]:
    """Parse a scenario-level ``tax:`` defaults block."""
    if raw is None:
        return None
    if not isinstance(raw, dict):
        raise ConfigError(f"{where}: 'tax' defaults must be a mapping")
    sub = f"{where}.tax"
    effective_date = raw.get("effective_date")
    if effective_date is not None:
        effective_date = _parse_date_token(effective_date, sub, as_of)
    return ScenarioTaxDefaults(
        rate=_coerce_tax_amount(raw.get("rate"), sub, "rate"),
        amount=_coerce_tax_amount(raw.get("amount"), sub, "amount"),
        name=_coerce_tax_string(raw.get("name"), sub, "name"),
        code=_coerce_tax_string(raw.get("code"), sub, "code"),
        effective_date=effective_date,
        document_number=_coerce_tax_string(
            raw.get("document_number"), sub, "document_number"
        ),
        exempt_amount=_coerce_tax_amount(
            raw.get("exempt_amount"), sub, "exempt_amount"
        ),
        tax_treatment_name=_coerce_tax_string(
            raw.get("tax_treatment_name"), sub, "tax_treatment_name"
        ),
    )


def _coerce_invoice_overrides(
    raw: Any, where: str, as_of: Optional[date] = None
) -> Optional[InvoiceOverrides]:
    """Build :class:`InvoiceOverrides` from a scenario's ``invoice:`` block.

    Tax invariant enforced here: ``should_calculate_tax: true`` is rejected
    loudly. Tax-on Posted ingestion ships explicit ``InvoiceLineTax`` graph
    records (``taxable: true`` on the line + ``tax:`` overrides); the
    "platform estimates the tax" path (``should_calculate_tax: true``) is
    not supported.
    """
    if raw is None:
        return None
    if not isinstance(raw, dict):
        raise ConfigError(f"{where}: 'invoice' overrides must be a mapping")

    def date_or_none(key: str) -> Optional[date]:
        v = raw.get(key)
        return _parse_date_token(v, where, as_of) if v is not None else None

    currency = raw.get("currency")
    if currency is not None and not isinstance(currency, str):
        raise ConfigError(f"{where}: invoice.currency must be a string ISO code")
    description = raw.get("description")
    if description is not None and not isinstance(description, str):
        raise ConfigError(f"{where}: invoice.description must be a string")
    tax_status = raw.get("tax_calculation_status")
    if tax_status is not None and not isinstance(tax_status, str):
        raise ConfigError(
            f"{where}: invoice.tax_calculation_status must be a string"
        )
    taxable_tt_name = raw.get("taxable_tax_treatment_name")
    if taxable_tt_name is not None and (
        not isinstance(taxable_tt_name, str) or not taxable_tt_name.strip()
    ):
        raise ConfigError(
            f"{where}: invoice.taxable_tax_treatment_name must be a non-empty string"
        )

    should_calc = bool(raw.get("should_calculate_tax", False))
    if should_calc:
        raise ConfigError(
            f"{where}: invoice.should_calculate_tax=true is not supported -- "
            f"tax-on Posted ingestion ships explicit InvoiceLineTax graph "
            f"records (set 'taxable: true' on the line + a 'tax:' block)"
        )

    return InvoiceOverrides(
        invoice_date=date_or_none("invoice_date"),
        due_date=date_or_none("due_date"),
        posted_date=date_or_none("posted_date"),
        currency=currency,
        description=description,
        should_calculate_tax=False,
        tax_calculation_status=tax_status,
        taxable_tax_treatment_name=taxable_tt_name,
    )


def _coerce_invoice_ingestion_spec(
    merged: dict[str, Any], kind: str, where: str
) -> InvoiceIngestionScenarioSpec:
    """Parse a ``kind: invoice_ingestion`` scenario.

    The ingestion lifecycle bypasses the PST chain (Opportunity/Quote/Order/
    Activate/Usage). PST-only knobs on a merged spec are rejected loudly so a
    misplaced field doesn't silently disappear (a hard-to-debug failure mode
    if a user pastes a PST scenario over the wrong ``kind``).
    """
    stage = _coerce_target_stage(merged, kind, where)
    count = _coerce_count(merged, where)
    account_allocation = _coerce_account_allocation(merged.get("accounts"), where)
    if account_allocation is not None and merged.get("account") is not None:
        raise ConfigError(f"{where}: use either account or accounts, not both")
    if account_allocation is not None and count != account_allocation.distinct * account_allocation.per_account:
        raise ConfigError(
            f"{where}: count {count} must equal accounts.distinct * accounts.per_account "
            f"({account_allocation.distinct * account_allocation.per_account})"
        )

    # Reject PST-only fields on ingestion specs. Only flag fields the user set
    # *explicitly* on this scenario (or via CLI) -- ``_explicit_keys`` excludes
    # values inherited from the config-level ``defaults`` block, so a mixed
    # config can share PST defaults (e.g. ``defaults: {term: 12}``) with a
    # ``sales_txn_quote`` scenario without breaking an ``invoice_ingestion``
    # one. Also compare against :data:`_BUILTIN_DEFAULTS` so values matching the
    # no-op builtin (e.g. ``quantity: 1``) don't false-positive.
    explicit_keys = merged.get("_explicit_keys", set(merged))
    pst_only = (
        "products", "product", "quantity", "discount",
        "opportunity_stage", "opportunity_close_date", "start_date", "term", "end_date",
        "period_boundary", "billing_frequency", "currency", "selection",
    )
    for key in pst_only:
        if key not in explicit_keys:
            continue
        value = merged[key]
        if key == "opportunity_close_date" and value is not None:
            raise ConfigError(f"{where}: 'opportunity_close_date' is not valid for kind 'invoice_ingestion'")
        if key == "currency":
            # Only null is a no-op; false, zero and empty containers are
            # invalid explicit currency settings, not inherited defaults.
            if value is None:
                continue
        else:
            if value == _BUILTIN_DEFAULTS.get(key):
                continue
            if value in (None, [], {}, False):
                continue
        raise ConfigError(
            f"{where}: '{key}' is not valid for kind 'invoice_ingestion' "
            f"(belongs to kind 'sales_txn_quote')"
        )
    if "with_opportunity" in explicit_keys and merged.get("with_opportunity"):
        raise ConfigError(
            f"{where}: 'with_opportunity' is not valid for kind 'invoice_ingestion' "
            f"(ingestion path has no Opportunity step)"
        )

    lines_raw = merged.get("invoice_lines")
    if not lines_raw:
        raise ConfigError(
            f"{where}: kind 'invoice_ingestion' requires at least one "
            f"'invoice_lines' entry"
        )
    if not isinstance(lines_raw, list):
        raise ConfigError(f"{where}: 'invoice_lines' must be a list")
    invoice_lines = [
        _coerce_invoice_line(ln, f"{where}.invoice_lines[{i}]", merged.get("_as_of"))
        for i, ln in enumerate(lines_raw)
    ]

    as_of = merged.get("_as_of") or date.today()
    overrides = _coerce_invoice_overrides(merged.get("invoice"), where, as_of)
    tax_defaults = _coerce_scenario_tax_defaults(merged.get("tax"), where, as_of)

    # Tax-on ingestion is only meaningful on Posted invoices. The dev guide
    # (Graph Record for Invoice Ingestion, R262/v67.0) is explicit:
    #     * "An invoice with `Posted` status with an invoice line marked as
    #       `taxable` must include an `invoiceLineTax` for that invoice line."
    #     * "An invoice with `Posted` status with an invoice line marked as
    #       `nontaxable` must not include an `invoiceLineTax`..."
    # Drafts use ``taxCalculationStatus = Pending`` and never carry
    # ``InvoiceLineTax`` records, so the harness refuses tax-on lines on Draft
    # rather than silently dropping the user's intent.
    if stage == "invoice_draft":
        for i, ln in enumerate(invoice_lines):
            if ln.taxable:
                raise ConfigError(
                    f"{where}.invoice_lines[{i}]: 'taxable: true' is not "
                    f"allowed when target_stage is 'invoice_draft' "
                    f"(tax-on ingestion only applies to Posted invoices; "
                    f"set target_stage: invoice_posted)"
                )
            if ln.tax is not None:
                raise ConfigError(
                    f"{where}.invoice_lines[{i}]: 'tax:' is not allowed "
                    f"when target_stage is 'invoice_draft' (set "
                    f"target_stage: invoice_posted)"
                )
        if tax_defaults is not None:
            raise ConfigError(
                f"{where}: scenario-level 'tax:' defaults are not allowed when "
                f"target_stage is 'invoice_draft' (set target_stage: invoice_posted)"
            )

    # A per-line ``tax:`` block on a non-taxable line is almost certainly a
    # config typo (the harness will not ship a tax record without ``taxable:
    # true`` to flip the line on). Surface it at parse rather than silently
    # ignoring it.
    for i, ln in enumerate(invoice_lines):
        if ln.tax is not None and not ln.taxable:
            raise ConfigError(
                f"{where}.invoice_lines[{i}]: 'tax:' block requires "
                f"'taxable: true' on the same line (or remove the tax block)"
            )

    settlement = _resolve_settlement(merged, stage, where)

    return InvoiceIngestionScenarioSpec(
        account=merged.get("account"),
        invoice_lines=invoice_lines,
        target_stage=stage,
        count=count,
        invoice=overrides,
        tax=tax_defaults,
        kind=kind,
        account_allocation=account_allocation,
        settlement=settlement,
        source_config=dict(merged.get("_source_config", {})),
        as_of=as_of,
    )


# Per-kind config coercers. Dispatch happens in :func:`_coerce_spec` after
# the kind has been validated against :data:`_VALID_KINDS`. Adding a new
# kind = adding a coercer + registering it here + handlers/__init__.py.
#
# ``sales_txn_order`` shares the PST :class:`ScenarioSpec` dataclass with
# ``sales_txn_quote`` -- account, product pool, term/discount/end_date
# overrides are all identical. Only the stage allowlist differs (no
# ``quote_placed``), enforced by :func:`_coerce_target_stage`.
_KIND_COERCERS: dict[str, Any] = {
    "sales_txn_quote": _coerce_sales_transaction_spec,
    "sales_txn_order": _coerce_sales_transaction_spec,
    "invoice_ingestion": _coerce_invoice_ingestion_spec,
}


def _coerce_spec(merged: dict[str, Any], where: str):
    """Coerce a merged config dict into a kind-specific spec.

    Returns a :class:`ScenarioSpec` for ``kind: sales_txn_quote`` /
    ``kind: sales_txn_order`` and an :class:`InvoiceIngestionScenarioSpec`
    for ``kind: invoice_ingestion``.
    Each kind has its own dataclass so PST-only knobs vs ingestion-only
    knobs can't accidentally mix in one type, and so a misplaced field on
    the wrong kind fails at parse time, not at lifecycle time.
    """
    kind = merged.get("kind") or _DEFAULT_KIND
    if kind not in _VALID_KINDS:
        hint = ""
        if kind == "sales_transaction":
            hint = "; renamed to 'sales_txn_quote' — delete and re-generate"
        elif kind == "transaction":
            hint = "; use 'sales_txn_quote' for the PST chain"
        raise ConfigError(
            f"{where}: invalid kind '{kind}' "
            f"(valid: {', '.join(sorted(_VALID_KINDS))}){hint}"
        )
    return _KIND_COERCERS[kind](merged, kind, where)


def load_scenarios(
    args: Any, settlement_stage: Optional[str] = None, as_of: Optional[date] = None
):
    """The scenarios of the run; ``ConfigError`` for any file they cannot be read from."""
    try:
        return _load_scenarios(args, settlement_stage, as_of=as_of)
    except ConfigError:
        raise
    except Exception as exc:  # noqa: BLE001 - a folder, no permission, a list where a name belongs
        raise ConfigError(f"the config cannot be used: {type(exc).__name__}: {exc}") from exc


def load_scenarios_from_data(
    data: dict[str, Any], args: Any = None, as_of: Optional[date] = None,
    settlement_stage: Optional[str] = None,
):
    """Parse an already-loaded public config mapping, useful for plan replay."""
    class _Args:
        config = None

    return _load_scenarios(args or _Args(), settlement_stage, as_of=as_of, data=data)


def _load_scenarios(
    args: Any, settlement_stage: Optional[str], as_of: Optional[date] = None,
    data: Optional[dict[str, Any]] = None,
):
    """Resolve the run into a list of un-resolved scenario specs.

    No ``--config`` -> one spec from CLI flags + built-ins. With ``--config``,
    each entry under ``scenarios:`` becomes a spec (layered defaults < config
    ``defaults`` < CLI < per-scenario); a config with no ``scenarios:`` yields a
    single spec from the merged defaults, honoring ``volume.scenarios`` as count.

    Return type is a list of kind-specific spec dataclasses
    (:class:`ScenarioSpec` for PST, :class:`InvoiceIngestionScenarioSpec` for
    invoice ingestion). The handler dispatcher reads ``spec.kind`` and routes
    to ``SCENARIO_HANDLERS[kind]``.

    ``settlement_stage`` (``cli step --to-stage``) evaluates every scenario's
    ``settlement:`` block against that stage rather than the file's own
    ``target_stage``.
    """
    cli = _cli_overrides(args)
    config_path = getattr(args, "config", None)
    if data is None and config_path:
        data = _load_file(config_path)
    if data is not None and not isinstance(data, dict):
        raise ConfigError("config must be a mapping at the top level")
    plan_config = load_plan_config(data, as_of=as_of) if data is not None else None
    if as_of is None and plan_config is not None:
        as_of = plan_config.as_of
    extra = {"_settlement_stage": settlement_stage} if settlement_stage else {}
    if as_of is not None:
        extra["_as_of"] = as_of

    if not config_path and data is None:
        merged = {**_BUILTIN_DEFAULTS, **cli}
        merged["_target_stage_explicit"] = "target_stage" in cli
        # No config file: every non-builtin value came from a CLI flag, so the
        # CLI keys are the explicitly-set set (see ``_coerce_invoice_ingestion_spec``).
        merged["_explicit_keys"] = set(cli)
        merged["_source_config"] = _public_source_config(merged)
        return [_coerce_spec({**merged, **extra}, "cli")]

    data = data if data is not None else _load_file(config_path)
    config_defaults = data.get("defaults") or {}
    if not isinstance(config_defaults, dict):
        raise ConfigError("config 'defaults' must be a mapping")
    base = {**_BUILTIN_DEFAULTS, **config_defaults, **cli}

    scenarios = data.get("scenarios")
    if scenarios is None:
        # No explicit scenarios: one merged spec; volume.scenarios sets count
        # unless CLI --count overrode it.
        volume = data.get("volume") or {}
        if "count" not in cli and isinstance(volume, dict) and volume.get("scenarios"):
            base = {**base, "count": volume["scenarios"]}
        base["_target_stage_explicit"] = (
            "target_stage" in cli or "target_stage" in config_defaults
        )
        # No per-scenario block: the explicitly-set set is config defaults + CLI.
        base["_explicit_keys"] = set(config_defaults) | set(cli)
        base["_source_config"] = _public_source_config(base)
        return _enforce_plan_transaction_limit(
            [_coerce_spec({**base, **extra}, "defaults")], plan_config
        )

    if not isinstance(scenarios, list) or not scenarios:
        raise ConfigError("config 'scenarios' must be a non-empty list")
    specs: list = []
    for i, raw in enumerate(scenarios):
        if not isinstance(raw, dict):
            raise ConfigError(f"scenarios[{i}] must be a mapping")
        # Per-scenario fields win over CLI/defaults, EXCEPT account/product which
        # a CLI override should not silently rewrite across a multi-account
        # config; only let CLI override those when the scenario didn't pin them.
        merged = {**base, **raw}
        merged["_target_stage_explicit"] = (
            "target_stage" in raw
            or "target_stage" in cli
            or "target_stage" in config_defaults
        )
        # Fields set *on this scenario* or via CLI -- NOT inherited from the
        # config-level ``defaults`` block. ``_coerce_invoice_ingestion_spec``
        # only rejects a PST-only field when it was set here, so shared PST
        # defaults (e.g. ``defaults: {term: 12}``) don't break a mixed config
        # that also contains an ``invoice_ingestion`` scenario.
        merged["_explicit_keys"] = set(raw) | set(cli)
        merged["_source_config"] = _public_source_config(merged)
        specs.append(_coerce_spec({**merged, **extra}, f"scenarios[{i}]"))
    return _enforce_plan_transaction_limit(specs, plan_config)
