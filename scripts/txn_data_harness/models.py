"""Shared execution models for the Transaction Data Harness.

Config parsing models stay in ``config.py`` because they represent unresolved
user intent. The models here represent resolved execution state that can be
shared by the CLI, runner, step registry, manifest store, and AI-facing tools.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Optional

from .config import (
    InvoiceIngestionScenarioSpec,
    InvoiceLineSpec,
    InvoiceOverrides,
    ScenarioSpec,
)
from .discovery import Account, InvoiceLineProduct, Product
from .term import EndDateOverride, Term

# Settlement stages run after ``invoice_posted`` on every kind: a credit memo
# applied to the posted invoice, then a payment applied to it. Credits come
# first so an ``exact`` payment settles what is left after the credit. Both are
# driven by the scenario's ``settlement:`` block. ``credit_applied`` without a
# ``credit`` part advances without writing anything (a payment-only scenario
# passes through it); ``payment_applied`` refuses to advance without a
# ``payment`` part. Live-verified contract:
# ``docs/contracts-billing-settlement.md``.
STAGES_SETTLEMENT = ["credit_applied", "payment_applied"]

STAGES_QUOTE = [
    "opportunity_created", "quote_placed", "order_draft",
    "order_activated", "usage_upload", "invoice_draft", "invoice_posted",
    *STAGES_SETTLEMENT,
]

STAGES_ORDER = [
    "order_draft", "order_activated",
    "usage_upload", "invoice_draft", "invoice_posted",
    *STAGES_SETTLEMENT,
]

STAGES_INGESTION = ["invoice_draft", "invoice_posted", *STAGES_SETTLEMENT]

# Every public stage any kind can reach, in lifecycle order. The CLI's
# ``--target-stage`` / ``--to-stage`` choices; config validation narrows it
# per kind.
ALL_STAGES = list(STAGES_QUOTE)

# Stages at which the invoice is Posted (``invoice_posted`` and everything
# after it). Ingestion posts in the ingest call when the target is any of these.
POSTED_STAGES = frozenset({"invoice_posted", *STAGES_SETTLEMENT})

# Backward-compatible alias for callers that still import the quote-path stage list
# as STAGES.
STAGES = STAGES_QUOTE

# Re-export Term + EndDateOverride so external callers can import the value
# objects from ``models`` without needing to know about the neutral term module.
__all__ = [
    "STAGES",
    "STAGES_QUOTE",
    "STAGES_ORDER",
    "STAGES_INGESTION",
    "STAGES_SETTLEMENT",
    "ALL_STAGES",
    "POSTED_STAGES",
    "IMPLEMENTED_MAX_STAGE",
    "EndDateOverride",
    "Manifest",
    "LineItem",
    "ResolvedInvoiceIngestionSpec",
    "ResolvedInvoiceLine",
    "ResolvedInvoiceOverrides",
    "ResolvedOption",
    "ResolvedSpec",
    "PlannedRow",
    "ResolvedUsageSpec",
    "ResolvedUsageTarget",
    "Term",
]

# Full lifecycle implemented by the harness.
IMPLEMENTED_MAX_STAGE = "payment_applied"


@dataclass
class ResolvedUsageTarget:
    """One (UsageResource, UoM) the harness will write journals for.

    Multi-resource products (e.g. QB-DB grants UR-DATASTORAGE and UR-CPUTIME)
    resolve to one target per binding, each carrying its own UoM id so the per-
    resource defaults aren't collapsed onto a single class.
    """

    resource_id: str
    resource_code: str
    uom_id: str
    uom_code: Optional[str] = None


@dataclass
class ResolvedUsageSpec:
    """A ``UsageSpec`` bound to concrete UsageResource/UoM ids.

    The numeric ranges + ``days_back`` survive resolution unchanged; sampling
    happens per-row inside ``lifecycle.create_usage_journals`` so the same spec
    instance round-trips across retries.
    """

    quantity: tuple[float, float]
    records_per_line: tuple[int, int]
    days_back: int
    targets: list[ResolvedUsageTarget] = field(default_factory=list)


@dataclass
class Manifest:
    """Source-of-truth record of everything a scenario created, by stage.

    Written even on partial failure so cleanup can find orphans. ``run_id`` is
    the durable tag stamped on records and passed as invoice correlationId.

    ``kind`` is the scenario-handler discriminator that survived the resolve
    step; ``cli step`` / inspect / report tooling switches on it. Required on
    every manifest -- :func:`scripts.txn_data_harness.manifests.load_manifest`
    rejects a JSON payload that doesn't carry one.
    """

    run_id: str
    kind: str = "sales_txn_quote"
    account_id: Optional[str] = None
    account_name: Optional[str] = None
    opportunity_id: Optional[str] = None
    # Concrete inputs for the optional Opportunity head. Stage/date are saved
    # before the create call so a resumed manifest cannot silently pick a new
    # open stage or move CloseDate as the calendar advances.
    opportunity_stage: Optional[str] = None
    opportunity_close_date: Optional[str] = None  # ISO date
    quote_id: Optional[str] = None
    order_id: Optional[str] = None
    order_number: Optional[str] = None
    billing_schedule_ids: list[str] = field(default_factory=list)
    asset_ids: list[str] = field(default_factory=list)
    # TransactionJournal ids written by the ``usage`` stage. Tagged with
    # deterministic ``UniqueIdentifier``s so retries dedupe by query.
    usage_journal_ids: list[str] = field(default_factory=list)
    invoice_id: Optional[str] = None
    invoice_number: Optional[str] = None
    # InvoiceLine ids assigned by the ingest API. Populated only by
    # ``run_ingest_invoice`` (``kind: invoice_ingestion``); empty on PST runs
    # where InvoiceLines are produced by ``generate_invoice`` and never
    # surfaced individually on the manifest.
    invoice_line_ids: list[str] = field(default_factory=list)
    # PST-only optional convenience link from Posted Invoice back to Order.
    # "linked" means ReferenceEntityId was patched; "failed" means the invoice
    # posted but the non-blocking patch did not complete; "skipped" means no
    # order id was available.
    # Set to True once the generate POST has been submitted; on retry the
    # lifecycle polls for the invoice rather than re-POSTing (the async endpoint
    # has no idempotency key, so a re-POST during the visibility window would
    # produce a duplicate Draft).
    invoice_generate_submitted: bool = False
    invoice_order_link_status: Optional[str] = None
    invoice_order_link_error: Optional[str] = None
    # ``Invoice.CreationMode`` of the manifest's invoice. ``External`` marks
    # an ingested invoice (kind: invoice_ingestion); the PST path produces
    # invoices with ``Salesforce`` mode. Left ``None`` on manifests that
    # haven't reached the invoice stage.
    creation_mode: Optional[str] = None
    # The line StartDate placed on this quote (ISO; drawn from the scenario's
    # start_date range, or None when defaulted to today).
    start_date: Optional[str] = None
    # The lines actually placed on the quote (sku/quantity/discount per line).
    lines: list[dict] = field(default_factory=list)
    reached_stage: Optional[str] = None
    # Convergence status from poll_assets: "converged", "timeout_empty", or
    # "timeout_partial". None when the scenario hasn't reached activate.
    asset_poll_status: Optional[str] = None
    error: Optional[str] = None
    # Stable source row in a frozen plan, when this manifest was plan-driven.
    planned_row_key: Optional[str] = None
    # Canonical frozen-plan digest binds resumed manifests to the exact file.
    plan_hash: Optional[str] = None
    allocation_original_account_id: Optional[str] = None
    allocation_replacement_account_id: Optional[str] = None
    allocation_reason: Optional[str] = None
    allocation_pinned: Optional[bool] = None
    # None means an older manifest cannot prove whether quote conversion was
    # attempted; False is a known not-submitted state; True means intent was
    # checkpointed and a resume may reconcile but must not submit again.
    order_conversion_submitted: Optional[bool] = None
    # Number of attempts spent on this scenario (1 = succeeded or failed on the
    # first try; >1 means transient failures were retried). See runner.py.
    attempts: int = 1
    # The classification of the final ``error`` (transient/deterministic/unknown)
    # as decided by failure.classify_exception; None when the scenario succeeded.
    failure_class: Optional[str] = None

    # -- settlement (credit_applied / payment_applied) -----------------------
    # The scenario's ``settlement:`` block as a dict, recorded whole when the
    # first settlement step starts (``payment`` included on a run that stops at
    # ``credit_applied``) and fixed from then on: ``cli step`` resumes with it and refuses a
    # ``--config`` that differs. ``None`` until a settlement step starts.
    settlement: Optional[dict] = None
    # "line" (Credit, Payment and Refund Application Level = Line Level) or
    # "header". Read once per org; a resume reuses the recorded value.
    application_level: Optional[str] = None
    # Where the level came from: "billing_settings" (Metadata API read),
    # "invoice_evidence" (this invoice's SettlementLevel or application rows,
    # when the settings could not be read), "config" (pinned by
    # settlement.application_level), or "override" (cli step).
    application_level_source: Optional[str] = None
    # Invoice balances read at the start of the first settlement stage, before
    # the harness applied anything. Non-zero ``net_payments_applied`` /
    # ``net_credits_applied`` here were applied by the platform at post (an
    # account's unapplied payment and credit balances settle a newly posted
    # invoice when Billing Settings turn that on). The ``foreign_*`` lists
    # hold those application record ids.
    settlement_baseline: Optional[dict] = None
    # CreditMemo ids created by credit_applied, and the application records
    # (CreditMemoLineInvoiceLine at Line Level, CreditMemoInvApplication at
    # Header Level) read back for them.
    credit_memo_ids: list[str] = field(default_factory=list)
    credit_application_ids: list[str] = field(default_factory=list)
    # Set (and checkpointed) just before the run's one credit POST: the action
    # has no idempotency key, so a retry polls for the memo by its tag instead
    # of POSTing again. Any 4xx (nothing was created) clears it.
    credit_submitted: bool = False
    # Invoice.NetCreditsApplied read just before the credit POST; the
    # double-credit check compares the gain since then with the memo's amount.
    credit_baseline: Optional[float] = None
    credit_amount_requested: Optional[float] = None
    credit_amount_applied: Optional[float] = None
    # Payment ids created by payment_applied, and the application records
    # (PaymentLineInvoiceLine / PaymentLineInvoice) read back for them.
    payment_ids: list[str] = field(default_factory=list)
    # Set (and checkpointed) just before the run's one Payment insert, as for
    # the credit: a retry looks the payment up by its tag instead of
    # inserting again. Only a 4xx (nothing created) clears it.
    payment_submitted: bool = False
    payment_application_ids: list[str] = field(default_factory=list)
    # Payment.Amount, the amount the stage meant to apply (open balance capped
    # at the payment), and the amount the application records add up to.
    payment_amount: Optional[float] = None
    payment_apply_target: Optional[float] = None
    payment_amount_applied: Optional[float] = None
    # "partial", "exact" or "over", decided against the open balance.
    payment_mode: Optional[str] = None
    # Invoice.Balance read after the last settlement stage that ran.
    invoice_balance: Optional[float] = None
    # Non-fatal surprises during settlement (application rows in the junction
    # for the other level, a credit capped at the open balance, ...).
    settlement_warnings: list[str] = field(default_factory=list)
    # `cli unapply`: the Type Unapplied rows it recorded, one per
    # application of this run that it reversed or found already reversed. The originals stay in
    # credit_application_ids / payment_application_ids, flagged unapplied.
    unapplied_row_ids: list[str] = field(default_factory=list)
    # The resolved file this manifest was loaded from (set by load_manifest, never saved):
    # write_manifest saves back to it. None for a new run. An init field, so a
    # dataclasses.replace() copy keeps it; to_dict/from_dict never carry it.
    source_path: Optional[Path] = field(default=None, repr=False, compare=False)

    def to_dict(self) -> dict:
        data = dict(self.__dict__)
        data.pop("source_path", None)
        return data

    @classmethod
    def from_dict(cls, data: dict) -> "Manifest":
        known = {f.name for f in cls.__dataclass_fields__.values()} - {"source_path"}
        return cls(**{k: v for k, v in data.items() if k in known})


@dataclass
class LineItem:
    """One resolved quote line to place."""

    product: Product
    quantity: int = 1
    discount_percent: Optional[float] = None
    period_boundary: Optional[str] = None
    billing_frequency: Optional[str] = None
    # When set, run_usage emits TransactionJournals against the activated
    # asset for each target resource.
    usage: Optional[ResolvedUsageSpec] = None
    # Subscription term for TermDefined lines. ``None`` for Evergreen/OneTime
    # (the lifecycle never writes SubscriptionTerm there). The runner promotes
    # bare-int config (``Term(N, None)``) to the bound PSM's unit before this
    # field is read by ``lifecycle.place_sales_transaction``.
    term: Optional[Term] = None
    # Explicit EndDate override resolved against this line's StartDate inside
    # the lifecycle. ``None`` => let the platform derive EndDate from the
    # SubscriptionTerm fields (default Branch A path). Only valid on
    # TermDefined lines; the runner enforces this at resolve time.
    end_date: Optional[EndDateOverride] = None
    # The resolved EndDate ISO string, stamped by lifecycle.place_sales_transaction
    # once the override is computed. Persisted on the manifest so retries across
    # a date boundary never re-resolve against a shifted date.today().
    resolved_end_date: Optional[str] = None

    def to_manifest_record(self) -> dict:
        rec: dict = {
            "sku": self.product.sku,
            "product_id": self.product.id,
            "pricebook_entry_id": self.product.pricebook_entry_id,
            "currency": self.product.currency_iso_code,
            "selling_model": self.product.selling_model_name,
            "quantity": self.quantity,
            "discount_percent": self.discount_percent,
        }
        if self.period_boundary is not None:
            rec["period_boundary"] = self.period_boundary
        if self.billing_frequency is not None:
            rec["billing_frequency"] = self.billing_frequency
        if self.term is not None:
            rec["term"] = {"count": self.term.count, "unit": self.term.unit}
        if self.end_date is not None:
            rec["end_date"] = self.end_date.to_dict()
        if self.resolved_end_date is not None:
            rec["resolved_end_date"] = self.resolved_end_date
        if self.usage is not None:
            rec["usage"] = {
                "quantity": list(self.usage.quantity),
                "records_per_line": list(self.usage.records_per_line),
                "days_back": self.usage.days_back,
                "targets": [
                    {
                        "resource_id": t.resource_id,
                        "resource_code": t.resource_code,
                        "uom_id": t.uom_id,
                        "uom_code": t.uom_code,
                    }
                    for t in self.usage.targets
                ],
            }
        return rec

    @classmethod
    def from_manifest_record(cls, record: dict, product: Product) -> "LineItem":
        usage = None
        usage_raw = record.get("usage")
        if usage_raw:
            qlo, qhi = usage_raw["quantity"]
            rlo, rhi = usage_raw["records_per_line"]
            usage = ResolvedUsageSpec(
                quantity=(float(qlo), float(qhi)),
                records_per_line=(int(rlo), int(rhi)),
                days_back=int(usage_raw.get("days_back", 0)),
                targets=[
                    ResolvedUsageTarget(
                        resource_id=t["resource_id"],
                        resource_code=t["resource_code"],
                        uom_id=t["uom_id"],
                        uom_code=t.get("uom_code"),
                    )
                    for t in usage_raw.get("targets", [])
                ],
            )
        term_raw = record.get("term")
        term = (
            Term(count=int(term_raw["count"]), unit=term_raw.get("unit"))
            if term_raw is not None
            else None
        )
        end_date_raw = record.get("end_date")
        end_date = (
            EndDateOverride.from_dict(end_date_raw) if end_date_raw is not None else None
        )
        return cls(
            product=product,
            quantity=int(record.get("quantity", 1)),
            discount_percent=record.get("discount_percent"),
            period_boundary=record.get("period_boundary"),
            billing_frequency=record.get("billing_frequency"),
            usage=usage,
            term=term,
            end_date=end_date,
            resolved_end_date=record.get("resolved_end_date"),
        )


@dataclass
class ResolvedOption:
    """A config ``ProductOption`` bound to a concrete org Product."""

    product: Product
    quantity: tuple[int, int]
    discount: Optional[tuple[float, float]]
    period_boundary: Optional[str] = None
    billing_frequency: Optional[str] = None
    usage: Optional[ResolvedUsageSpec] = None
    # Author-supplied term override carried through to per-line draws. The
    # runner reconciles this against the resolved PSM's PricingTermUnit and
    # populates ``LineItem.term`` for the lifecycle layer.
    term: Optional[Term] = None
    # Resolved EndDate override (line- or scenario-level) carried through to
    # per-line draws. Resolved against the drawn StartDate inside the
    # lifecycle so a scenario-level override co-terms every line on the quote.
    end_date: Optional[EndDateOverride] = None


@dataclass
class ResolvedSpec:
    """A scenario spec bound to concrete org records, ready to fan out."""

    spec: ScenarioSpec
    account: Account
    options: list[ResolvedOption]
    effective_stage: str

    @property
    def start_date_range(self) -> Optional[tuple[date, date]]:
        return self.spec.start_date


@dataclass
class PlannedRow:
    """Frozen per-transaction inputs supplied by the plan runner."""

    row_key: str
    resolved: ResolvedSpec | "ResolvedInvoiceIngestionSpec"
    lines: Optional[list[LineItem]] = None
    start_date: Optional[date] = None
    scenario_index: int = 0
    row_index: int = 0
    original_account_id: Optional[str] = None
    allocation_reason: Optional[str] = None
    pinned: bool = False
    replacement_reason: Optional[str] = None


@dataclass
class ResolvedInvoiceLineTax:
    """Fully-resolved ``InvoiceLineTax`` record for one Posted-with-tax line.

    Every field maps 1:1 to the dev-guide-Required ``InvoiceLineTax`` graph
    record fields (R262/v67.0, Table 3). The handler resolves a
    :class:`LineTaxSpec` (merged over the scenario's
    :class:`ScenarioTaxDefaults`) into this concrete record before the
    lifecycle ships the payload. Required fields are non-Optional here:
    the resolver raises before we get to ingest_invoice if anything is
    missing, so lifecycle.py can rely on the values.
    """

    amount: float
    rate: float
    name: str
    code: str
    effective_date: date
    # ``transaction_number`` / ``document_number`` are Required by the dev guide
    # but the harness deliberately leaves them None at resolve time when the
    # scenario doesn't pin them: per-run defaults derived from ``run_id`` land
    # later in ``lifecycle.ingest_invoice``, where the real run id is in scope
    # (the handler's ``resolve()`` runs at batch-prep time before each worker
    # thread sets its run-id ContextVar, so it can't see the per-scenario id).
    transaction_number: Optional[str] = None
    document_number: Optional[str] = None
    exempt_amount: float = 0.0
    description: Optional[str] = None


@dataclass
class ResolvedInvoiceLine:
    """One InvoiceLine on an ingested invoice, with optional Product2 binding.

    Mirrors :class:`scripts.txn_data_harness.config.InvoiceLineSpec` but with
    the SKU resolved (or not) to a concrete ``InvoiceLineProduct`` so the
    handler can attach ``product2Id`` on the composite-graph payload. A None
    ``product`` means the line is description-only -- the ingestion API
    accepts unproducted lines and the handler must not invent a fake id.

    ``taxable`` flips the line on for Posted-with-tax ingestion. When True,
    ``tax`` holds the fully-resolved ``InvoiceLineTax`` record the handler
    will emit alongside this line, and the lifecycle stamps the org's
    taxable ``TaxTreatment`` id on the InvoiceLine.
    """

    name: str
    quantity: float
    unit_price: float
    product: Optional[InvoiceLineProduct] = None
    sku: Optional[str] = None
    charge_amount: Optional[float] = None
    line_start_date: Optional[date] = None
    line_end_date: Optional[date] = None
    taxable: bool = False
    description: Optional[str] = None
    tax: Optional[ResolvedInvoiceLineTax] = None


@dataclass
class ResolvedInvoiceOverrides:
    """Invoice-header overrides resolved against the run's clock + currency.

    Mirrors :class:`scripts.txn_data_harness.config.InvoiceOverrides` after
    date normalisation. The handler folds these into the composite-graph
    Invoice header; unset fields fall back to platform defaults.

    ``should_calculate_tax`` stays False -- the harness ships explicit
    ``InvoiceLineTax`` graph records on tax-on Posted ingestion rather
    than asking the platform to estimate the tax.
    """

    invoice_date: Optional[date] = None
    due_date: Optional[date] = None
    posted_date: Optional[date] = None
    currency: Optional[str] = None
    description: Optional[str] = None
    should_calculate_tax: bool = False
    tax_calculation_status: Optional[str] = None


@dataclass
class ResolvedInvoiceIngestionSpec:
    """An invoice-ingestion spec bound to a concrete Account + lines.

    PST's :class:`ResolvedSpec` carries a product *pool* the runner draws a
    random subset from per transaction; ingestion has no such pool -- every
    line on the scenario ships on every invoice it generates. The handler
    issues exactly ``spec.count`` ingest calls, each with the same resolved
    line list.

    ``effective_stage`` mirrors :class:`ResolvedSpec` for protocol parity:
    the dispatcher reads it to decide Draft vs Posted. Ingestion has no
    billing-readiness cap (the API accepts pipeline-only accounts), so the
    handler's ``effective_stage`` always returns ``spec.target_stage``
    unchanged.
    """

    spec: InvoiceIngestionScenarioSpec
    account: Account
    invoice_lines: list[ResolvedInvoiceLine]
    invoice_overrides: Optional[ResolvedInvoiceOverrides]
    effective_stage: str
    # Taxable ``TaxTreatment`` id stamped on every ``taxable: true`` line on
    # the resolved spec. Auto-discovered via
    # :func:`discovery.resolve_taxable_tax_treatment` (or pinned by
    # ``invoice.taxable_tax_treatment_name``). ``None`` when no tax-on lines
    # are present.
    taxable_tax_treatment_id: Optional[str] = None

    @property
    def start_date_range(self):
        # Protocol parity with ResolvedSpec.start_date_range. Ingestion lines
        # carry per-line start/end dates rather than a quote-level StartDate
        # range, so the batch driver's draw_start_date branch is a no-op here.
        return None
