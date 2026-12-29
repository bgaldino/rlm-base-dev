"""Planning and orchestration for Transaction Data Harness runs."""

from __future__ import annotations

import contextvars
import logging
import random
import re
import shlex
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Callable, Optional

from .auth import SfRestClient
from .config import ConfigError, ScenarioSpec
from .config import ProductOption
from .discovery import (
    Account,
    DiscoveryError,
    OrgContext,
    Product,
    attach_usage_bindings,
    resolve_account,
    resolve_opportunity_stage,
    resolve_product,
    resolve_uom_override,
)
from .manifests import ManifestReadError, load_manifest, manifest_path
from .models import (
    IMPLEMENTED_MAX_STAGE,
    STAGES,
    STAGES_ORDER,
    LineItem,
    Manifest,
    PlannedRow,
    ResolvedOption,
    ResolvedSpec,
    ResolvedUsageSpec,
    ResolvedUsageTarget,
)
from .term import EndDateOverride, Term

log = logging.getLogger("txn_data_harness.runner")

# Per-scenario run id, set by each worker thread so concurrent step logs can be
# attributed to the scenario that emitted them.
current_run_id: contextvars.ContextVar[str] = contextvars.ContextVar(
    "txn_data_harness_run_id", default="-"
)

# Scenario-level retry policy. Only "transient" failures (see failure.py) are
# retried, resuming from the last checkpointed stage. Backoff is exponential:
# RETRY_BACKOFF_BASE * 2**attempt, capped at RETRY_BACKOFF_MAX.
DEFAULT_MAX_RETRIES = 2
RETRY_BACKOFF_BASE = 30.0  # seconds; 30s -> 60s -> ...
RETRY_BACKOFF_MAX = 90.0   # cap so a flaky batch can't stall for many minutes


@dataclass
class BatchResult:
    base_run_id: str
    total: int
    failures: int
    manifest_dir: Path
    resume_blocked: bool = False


@dataclass
class BatchResumeState:
    base_run_id: str
    total: int
    pending: list[tuple[str, object, Optional[PlannedRow]]]
    completed: list[tuple[int, Manifest, Path]]
    partial: list[tuple[Manifest, Path, object]]


def _batch_jobs(
    base_run_id: str, resolved: list, planned_rows: Optional[list[PlannedRow]]
) -> list[tuple[str, object, Optional[PlannedRow]]]:
    jobs: list[tuple[str, object, Optional[PlannedRow]]] = []
    if planned_rows is not None:
        single = len(planned_rows) == 1
        for index, planned in enumerate(planned_rows, start=1):
            run_id = base_run_id if single else f"{base_run_id}-{index:03d}"
            jobs.append((run_id, planned.resolved, planned))
    else:
        single = len(resolved) == 1 and resolved[0].spec.count == 1
        for spec in resolved:
            for _ in range(spec.spec.count):
                run_id = base_run_id if single else f"{base_run_id}-{len(jobs) + 1:03d}"
                jobs.append((run_id, spec, None))
    return jobs


def _manifest_has_stage_id(manifest: Manifest) -> bool:
    stage = manifest.reached_stage
    if manifest.kind == "invoice_ingestion":
        return stage is None or manifest.invoice_id is not None
    if stage is None:
        return True
    if stage == "opportunity_created":
        return manifest.opportunity_id is not None
    if stage == "quote_placed":
        return manifest.quote_id is not None
    if stage in {"invoice_draft", "invoice_posted", "credit_applied", "payment_applied"}:
        return manifest.order_id is not None and manifest.invoice_id is not None
    if stage in {"order_draft", "order_activated", "usage_upload"}:
        return manifest.order_id is not None
    return False


def preflight_batch_resume(
    *, base_run_id: str, resolved: list, planned_rows: list[PlannedRow],
    plan_hash: str, target_org: str,
) -> BatchResumeState:
    """Read and validate every existing manifest before any continuation write."""
    if not re.fullmatch(r"DEMO-[A-Za-z0-9T-]+", base_run_id):
        raise ConfigError("--resume-batch must be a harness batch base run id (DEMO-...)")
    jobs = _batch_jobs(base_run_id, resolved, planned_rows)
    expected_paths = {manifest_path(run_id): (index, run_id, spec, planned)
                      for index, (run_id, spec, planned) in enumerate(jobs, start=1)}
    found = [
        path for path in manifest_path(base_run_id).parent.glob(f"{base_run_id}*.json")
        if path.name != f"{base_run_id}-report.json"
    ]
    unexpected = [path for path in found if path not in expected_paths]
    if unexpected:
        raise ConfigError(f"batch has unexpected manifest(s): {', '.join(str(p) for p in unexpected)}")
    if not any(path.exists() for path in expected_paths):
        raise ConfigError(f"batch base {base_run_id} has no manifests; refusing to start as a resume")
    completed: list[tuple[int, Manifest, Path]] = []
    partial: list[tuple[Manifest, Path, object]] = []
    pending: list[tuple[str, object, Optional[PlannedRow]]] = []
    seen_keys: set[str] = set()
    for path, (index, run_id, spec, planned) in expected_paths.items():
        if not path.exists():
            pending.append((run_id, spec, planned))
            continue
        try:
            manifest = load_manifest(str(path))
        except (ManifestReadError, OSError, ValueError) as exc:
            raise ConfigError(f"existing batch manifest is unreadable at {path}: {exc}") from exc
        if manifest.run_id != run_id or manifest.kind != spec.spec.kind:
            raise ConfigError(f"existing manifest {path} has an unexpected run id or kind")
        if (
            manifest.plan_hash != plan_hash
            or manifest.planned_row_key != planned.row_key
            or manifest.account_id != spec.account.id
        ):
            raise ConfigError(f"existing manifest {path} is not bound to this plan row")
        if planned.row_key in seen_keys:
            raise ConfigError(f"duplicate planned row key in batch: {planned.row_key}")
        seen_keys.add(planned.row_key)
        if manifest.allocation_original_account_id != planned.original_account_id:
            raise ConfigError(f"existing manifest {path} has a different original account assignment")
        if not _manifest_has_stage_id(manifest):
            raise ConfigError(f"existing manifest {path} has a reached stage without its durable record ID")
        from .handlers import SCENARIO_HANDLERS
        handler = SCENARIO_HANDLERS[spec.spec.kind]
        remaining = handler.remaining_steps(
            manifest.reached_stage, spec.effective_stage,
            bool(getattr(spec.spec, "with_opportunity", False)),
        )
        if not manifest.error and not remaining:
            completed.append((index, manifest, path))
        else:
            partial.append((manifest, path, spec))
    return BatchResumeState(base_run_id, len(jobs), pending, completed, partial)


def read_batch_assignments(
    *, base_run_id: str, payload_rows: list[dict], plan_hash: str,
) -> tuple[dict[str, str], dict[str, Optional[str]]]:
    """Read manifest-bound account assignments before eligibility reconciliation."""
    if not re.fullmatch(r"DEMO-[A-Za-z0-9T-]+", base_run_id):
        raise ConfigError("--resume-batch must be a harness batch base run id (DEMO-...)")
    total = len(payload_rows)
    single = total == 1
    locked: dict[str, str] = {}
    reasons: dict[str, Optional[str]] = {}
    for index, row in enumerate(payload_rows, start=1):
        run_id = base_run_id if single else f"{base_run_id}-{index:03d}"
        path = manifest_path(run_id)
        if not path.exists():
            continue
        try:
            manifest = load_manifest(str(path))
        except (ManifestReadError, OSError, ValueError) as exc:
            raise ConfigError(f"existing batch manifest is unreadable at {path}: {exc}") from exc
        if (
            manifest.run_id != run_id
            or manifest.plan_hash != plan_hash
            or manifest.planned_row_key != row.get("row_key")
            or manifest.kind != row.get("kind")
        ):
            raise ConfigError(f"existing manifest {path} is not bound to this saved plan row")
        if manifest.allocation_original_account_id != row.get("original_account_id"):
            raise ConfigError(f"existing manifest {path} has a different original account assignment")
        if not isinstance(manifest.account_id, str) or not manifest.account_id:
            raise ConfigError(f"existing manifest {path} has no concrete account assignment")
        if manifest.account_id != row.get("account_id"):
            if manifest.allocation_replacement_account_id != manifest.account_id:
                raise ConfigError(f"existing manifest {path} has an unrecorded account substitution")
        locked[row["row_key"]] = manifest.account_id
        reasons[row["row_key"]] = (
            manifest.allocation_reason
            if manifest.account_id != row.get("original_account_id")
            else None
        )
    return locked, reasons


def effective_stage(
    target_stage: str, account: Account, *, kind: str = "sales_txn_quote",
    stages: Optional[list[str]] = None,
) -> str:
    """Resolve the stage after checking profile and activation prerequisites.

    A BillingAccount/profile preserves the full lifecycle. Without one, either
    sales path can activate only when the Account has a contact and
    complete billing and shipping addresses. Both quote and direct-order paths
    are verified through Posted invoice. Neither no-profile path includes
    settlement.
    """
    stages = stages or (STAGES_ORDER if kind == "sales_txn_order" else STAGES)
    stage = target_stage
    if stages.index(stage) > stages.index(IMPLEMENTED_MAX_STAGE):
        stage = IMPLEMENTED_MAX_STAGE
    has_profile = getattr(
        account, "has_billing_profile", getattr(account, "is_billing_ready", False)
    )
    has_prerequisites = getattr(account, "activation_prerequisites_met", False)
    if has_profile:
        return stage
    if stages.index(stage) <= stages.index("order_draft"):
        return stage
    if stages.index(stage) > stages.index("invoice_posted"):
        raise ConfigError(
            f"target_stage '{target_stage}' requires a BillingAccount profile "
            "for settlement; the no-profile paths are verified only through their supported stages"
        )
    if has_prerequisites:
        return stage
    return "order_draft"


def stage_cap_reason(target_stage: str, account: Account, *, kind: str,
                     effective: Optional[str] = None) -> Optional[str]:
    """Explain why eligibility capped a requested stage, for plan output."""
    actual = effective or effective_stage(target_stage, account, kind=kind)
    has_prerequisites = getattr(account, "activation_prerequisites_met", False)
    if actual == target_stage:
        return None
    if actual == "order_draft":
        if not has_prerequisites:
            missing = []
            if not getattr(account, "bill_to_contact_id", None):
                missing.append("a contact")
            billing_address = getattr(account, "billing_address", None)
            if not billing_address or not billing_address.is_complete:
                missing.append("a complete billing address")
            shipping_address = getattr(account, "shipping_address", None)
            if not shipping_address or not shipping_address.is_complete:
                missing.append("a complete shipping address")
            return "missing " + ", ".join(missing)
    return f"the harness implements through {IMPLEMENTED_MAX_STAGE}"


def _resolve_usage(
    client: SfRestClient, product: Product, opt: ProductOption
) -> Optional[ResolvedUsageSpec]:
    """Bind a ``UsageSpec`` against the product's discovered resource bindings.

    Fails fast when the product has no bindings, when an explicit ``resource``
    code doesn't exist on the product, or when a ``unit_of_measure`` override
    isn't an active unit in the resource's UoM class.
    """
    if opt.usage is None:
        return None
    spec = opt.usage
    if not product.usage_bindings:
        raise DiscoveryError(
            f"product '{product.sku}' has no ProductUsageResource bindings; "
            f"cannot emit usage journals"
        )
    if spec.resource:
        match = next(
            (b for b in product.usage_bindings if b.resource_code == spec.resource),
            None,
        )
        if match is None:
            codes = ", ".join(b.resource_code for b in product.usage_bindings)
            raise DiscoveryError(
                f"product '{product.sku}' has no usage resource '{spec.resource}' "
                f"(available: {codes})"
            )
        bindings = [match]
    else:
        bindings = list(product.usage_bindings)

    targets: list[ResolvedUsageTarget] = []
    for binding in bindings:
        if spec.unit_of_measure:
            uom_id = resolve_uom_override(client, binding, spec.unit_of_measure)
            uom_code = spec.unit_of_measure
        else:
            if not binding.default_uom_id:
                raise DiscoveryError(
                    f"usage resource '{binding.resource_code}' has no "
                    f"DefaultUnitOfMeasureId and no override was provided"
                )
            uom_id = binding.default_uom_id
            uom_code = binding.default_uom_code
        targets.append(ResolvedUsageTarget(
            resource_id=binding.resource_id,
            resource_code=binding.resource_code,
            uom_id=uom_id,
            uom_code=uom_code,
        ))
    return ResolvedUsageSpec(
        quantity=spec.quantity,
        records_per_line=spec.records_per_line,
        days_back=spec.days_back,
        targets=targets,
    )


_DEFAULT_TERM = Term(count=12, unit="Months")


def _resolve_term(opt: ProductOption, spec: ScenarioSpec, product: Product) -> Optional[Term]:
    """Apply the 4-step term fallback + unit-vs-PSM consistency rule.

    Returns ``None`` for non-TermDefined products so the lifecycle skips both
    EndDate and SubscriptionTerm writes. For TermDefined:

    1. line override (``opt.term``)
    2. scenario default (``spec.term``)
    3. product's discovered ``default_term``
    4. ``Term(12, "Months")`` fallback

    After picking, the unit must equal the resolved PSM's ``PricingTermUnit``.
    A bare-int config (``unit=None``) promotes to the PSM unit. An explicit
    unit that disagrees raises ``ConfigError`` -- switching PSMs is never
    implicit; the author must pin a matching ``selling_model:``.
    """
    if not product.needs_end_date:
        # Evergreen / OneTime: reject explicit term config loudly.
        if opt.term is not None:
            raise ConfigError(
                f"product '{product.sku}' selling model is "
                f"{product.selling_model_type}; 'term' is only valid for "
                f"TermDefined products"
            )
        return None

    chosen = opt.term or spec.term or product.default_term or _DEFAULT_TERM
    # Subtle: an explicit end_date override is incoherent without a cadence
    # (the platform still computes PricingTerm/PricingTermCount off the term
    # fields, so the line still needs a SubscriptionTerm). Falling through to
    # _DEFAULT_TERM when end_date is set but neither line/scenario/PSM declares
    # a term would silently force 12-Months -- demand the author be explicit.
    if (opt.end_date is not None or spec.end_date is not None) and not (
        opt.term or spec.term or product.default_term
    ):
        raise ConfigError(
            f"product '{product.sku}' has an end_date override but no term "
            f"is declared on the line, scenario, or selling model; "
            f"end_date requires an accompanying term: (the platform still "
            f"derives PricingTermCount from SubscriptionTerm)"
        )
    psm_unit = product.pricing_term_unit
    if chosen.unit is None:
        # Bare int from config: count override only; unit follows the PSM.
        # If the PSM doesn't declare a unit either (legacy/incomplete
        # metadata), refuse to guess -- a silent ``Months`` fallback would
        # write the wrong SubscriptionTermUnit on a non-monthly PSM and
        # the platform validation error would point miles from the cause.
        if psm_unit is None:
            raise ConfigError(
                f"product '{product.sku}' was given a bare-int term "
                f"({chosen.count}) but the resolved selling model "
                f"'{product.selling_model_name}' has no PricingTermUnit "
                f"on its metadata, so the harness cannot infer the unit. "
                f"Pin it explicitly with term: {{count: {chosen.count}, "
                f"unit: <Months|Annual|Quarterly|Semi-Annual>}}."
            )
        return Term(count=chosen.count, unit=psm_unit)
    if psm_unit is not None and chosen.unit != psm_unit:
        raise ConfigError(
            f"product '{product.sku}' is bound to selling model "
            f"'{product.selling_model_name}' with PricingTermUnit "
            f"'{psm_unit}', but term.unit was '{chosen.unit}'. Pin a matching "
            f"selling_model: in config or change the unit; the harness will "
            f"not implicitly switch PBEs."
        )
    return chosen


def _resolve_end_date(
    opt: ProductOption, spec: ScenarioSpec, product: Product
) -> Optional[EndDateOverride]:
    """Pick the line's EndDate override: line wins over scenario.

    Rejected on non-TermDefined products (Evergreen / OneTime reject EndDate
    at place time, so we fail loud at config-resolve time instead). Returns
    ``None`` when neither line nor scenario sets one -- the platform derives
    EndDate from StartDate + SubscriptionTerm (Branch A, default).
    """
    chosen = opt.end_date or spec.end_date
    if chosen is None:
        return None
    if not product.needs_end_date:
        raise ConfigError(
            f"product '{product.sku}' selling model is "
            f"{product.selling_model_type}; 'end_date' is only valid for "
            f"TermDefined products (Evergreen/OneTime reject EndDate)"
        )
    return chosen


def resolve_spec(
    client: SfRestClient, ctx: OrgContext, spec: ScenarioSpec,
    account_override: Optional[Account] = None,
) -> ResolvedSpec:
    """Bind a spec's account + product pool to org records."""
    # Resolve an active open stage for every Opportunity scenario. This
    # validates explicit pins before writes and freezes the discovered default
    # into the resolved spec so plans and manifests can replay it unchanged.
    # Pooled candidates are preflighted earlier; their selected account comes
    # with a cloned spec carrying the concrete stage, so don't repeat this
    # query for each row.
    if (spec.with_opportunity or spec.target_stage == "opportunity_created"
            or spec.opportunity_stage is not None):
        if account_override is None:
            stage = resolve_opportunity_stage(client, spec.opportunity_stage)
            if stage is None:
                raise DiscoveryError("No active open Opportunity stage is available in this org")
            spec.opportunity_stage = stage
        if spec.opportunity_close_date is None:
            spec.opportunity_close_date = spec.as_of + timedelta(days=30)
    if account_override is not None:
        account = account_override
    elif spec.account:
        account = resolve_account(client, spec.account)
    else:
        account = ctx.default_account()
    products = []
    for opt in spec.products:
        default_product = ctx.default_product() if not opt.sku else None
        sku = opt.sku or default_product.sku
        products.append(resolve_product(
            client, sku, selling_model=opt.selling_model,
            currency=opt.currency or account.currency_iso_code,
            product_id=default_product.id if default_product else None))
    currencies = {p.currency_iso_code for p in products}
    if len(currencies) > 1:
        raise ConfigError("All products in a transaction pool must use the same currency")
    # Carry the selected transaction currency without mutating the discovered
    # Account shared with other scenarios. None preserves single-currency payloads.
    if products:
        account = replace(account, currency_iso_code=products[0].currency_iso_code)
    # Only fetch usage bindings for products that actually opted in.
    usage_products = [
        p for p, opt in zip(products, spec.products) if opt.usage is not None
    ]
    if usage_products:
        attach_usage_bindings(client, usage_products)
    options = [
        ResolvedOption(
            product=product,
            quantity=opt.quantity,
            discount=opt.discount,
            period_boundary=opt.period_boundary,
            billing_frequency=opt.billing_frequency,
            usage=_resolve_usage(client, product, opt),
            term=_resolve_term(opt, spec, product),
            end_date=_resolve_end_date(opt, spec, product),
        )
        for product, opt in zip(products, spec.products)
    ]
    return ResolvedSpec(
        spec=spec,
        account=account,
        options=options,
        effective_stage=effective_stage(
            spec.target_stage, account,
            kind=getattr(spec, "kind", "sales_txn_quote"),
            stages=STAGES_ORDER if getattr(spec, "kind", "sales_txn_quote") == "sales_txn_order" else STAGES,
        ),
    )


def draw_start_date(
    date_range: Optional[tuple[date, date]], rng: Optional[random.Random] = None
) -> Optional[date]:
    """Pick one StartDate from a ``(lo, hi)`` range."""
    if date_range is None:
        return None
    lo, hi = date_range
    span = (hi - lo).days
    source = rng or random
    return lo if span <= 0 else lo + timedelta(days=source.randint(0, span))


def _draw_option_line(
    opt: ResolvedOption, rng: Any
) -> LineItem:
    """Draw one configured option's variable line values."""
    qlo, qhi = opt.quantity
    quantity = rng.randint(qlo, qhi)
    discount = None
    if opt.discount is not None:
        dlo, dhi = opt.discount
        discount = round(rng.uniform(dlo, dhi), 2)
    return LineItem(
        product=opt.product,
        quantity=quantity,
        discount_percent=discount,
        period_boundary=opt.period_boundary,
        billing_frequency=opt.billing_frequency,
        usage=opt.usage,
        term=opt.term,
        end_date=opt.end_date,
    )


def draw_lines(
    options: list[ResolvedOption], rng: Optional[random.Random] = None,
    min_lines: Optional[int] = None, max_lines: Optional[int] = None,
) -> list[LineItem]:
    """Pick a random non-empty subset of the resolved product pool.

    ``rng`` is optional so legacy callers retain module-global random behavior;
    plan expansion can supply an isolated per-row generator for reproducibility.
    """
    source = rng or random
    if min_lines is not None or max_lines is not None:
        low = min_lines if min_lines is not None else 1
        high = max_lines if max_lines is not None else len(options)
        count = source.randint(low, high)
        indices = sorted(source.sample(range(len(options)), count))
        chosen = [options[index] for index in indices]
    else:
        chosen = [opt for opt in options if source.random() < 0.5]
        if not chosen:
            chosen = [source.choice(options)]
    return [_draw_option_line(opt, source) for opt in chosen]


def draw_exact_lines(
    options: list[ResolvedOption], rng: Optional[random.Random] = None
) -> list[LineItem]:
    """Draw every option once, in declaration order, preserving duplicates."""
    if not options:
        raise ConfigError("exact line selection requires at least one product")
    source = rng or random
    return [_draw_option_line(opt, source) for opt in options]


def stage_sequence(target_stage: str, with_opportunity: bool) -> list[str]:
    """Return the ordered steps needed to reach ``target_stage``."""
    stop_at = STAGES.index(target_stage)
    steps: list[str] = []
    if with_opportunity or target_stage == "opportunity_created":
        steps.append("opportunity_created")
    if stop_at == STAGES.index("opportunity_created"):
        return steps
    return steps + STAGES[STAGES.index("quote_placed"): stop_at + 1]


def remaining_steps(reached_stage: Optional[str], target_stage: str,
                    with_opportunity: bool) -> list[str]:
    """Return the steps still needed to reach ``target_stage``.

    When ``reached_stage`` is set (a resumed or retried run), continue from the
    step *after* it. When it is None (a fresh run), fall back to the full
    ``stage_sequence``. Shared by the CLI ``step`` subcommand and the resume
    math on the base handler. Returns ``[]`` when the manifest has already
    reached or passed the target.
    """
    if reached_stage is None:
        return stage_sequence(target_stage, with_opportunity)
    if STAGES.index(reached_stage) >= STAGES.index(target_stage):
        return []
    return STAGES[STAGES.index(reached_stage) + 1: STAGES.index(target_stage) + 1]


def _retry_backoff(attempt: int) -> float:
    """Seconds to wait before retry ``attempt`` (1-based), capped."""
    return min(RETRY_BACKOFF_BASE * (2 ** (attempt - 1)), RETRY_BACKOFF_MAX)


def run_batch(
    client: SfRestClient,
    ctx: OrgContext,
    resolved: list[ResolvedSpec],
    concurrency: int,
    poll_timeout: int,
    on_start: Optional[Callable[[str, int, int], None]] = None,
    on_complete: Optional[Callable[[int, int, Manifest, Path], None]] = None,
    max_retries: int = DEFAULT_MAX_RETRIES,
    planned_rows: Optional[list[PlannedRow]] = None,
    plan_hash: Optional[str] = None,
    resume_batch: Optional[str] = None,
    target_org: Optional[str] = None,
    resume_state: Optional[BatchResumeState] = None,
) -> BatchResult:
    """Run all resolved specs with scenario-level concurrency."""
    base_run_id = resume_batch or ("DEMO-" + datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ"))
    expected_rows = sum(r.spec.count for r in resolved)
    if planned_rows is not None and len(planned_rows) != expected_rows:
        raise ConfigError(
            f"planned row count {len(planned_rows)} does not match "
            f"resolved scenario count {expected_rows}"
        )
    jobs = _batch_jobs(base_run_id, resolved, planned_rows)
    total = len(jobs)
    completed: list[tuple[int, Manifest, Path]] = []
    pending: list[tuple[str, object, Optional[PlannedRow]]] = jobs
    partial: list[tuple[Manifest, Path, object]] = []
    if resume_batch:
        if planned_rows is None or not plan_hash or not target_org:
            raise ConfigError("--resume-batch requires a saved plan with a verified plan hash")
        state = resume_state or preflight_batch_resume(
            base_run_id=resume_batch, resolved=resolved, planned_rows=planned_rows,
            plan_hash=plan_hash, target_org=target_org,
        )
        if state.base_run_id != resume_batch or state.total != total:
            raise ConfigError("resume preflight does not match the requested plan batch")
        completed, pending, partial = state.completed, state.pending, state.partial
        if partial:
            lines = [
                "Batch continuation paused because started rows need their existing manifests stepped first:"
            ]
            for manifest, path, spec in partial:
                if not (
                    manifest.order_id or manifest.quote_id or manifest.invoice_id
                    or manifest.opportunity_id
                ):
                    lines.append(f"  {path}: partial state has no durable record ID; inspect before any write")
                    continue
                lines.append(
                    "  " + " ".join((
                        "python", "-m", "scripts.txn_data_harness.cli", "step",
                        "--target-org", shlex.quote(target_org), "--manifest", shlex.quote(str(path)),
                        "--to-stage", shlex.quote(spec.effective_stage),
                    ))
                )
            if on_start is not None:
                on_start(base_run_id, total, 0)
            print("\n".join(lines))
            return BatchResult(
                base_run_id, total, len(partial), manifest_path(base_run_id).parent,
                resume_blocked=True,
            )
    else:
        collisions = [str(manifest_path(run_id)) for run_id, _, _ in jobs if manifest_path(run_id).exists()]
        if collisions:
            raise ConfigError(
                "fresh batch run ID already has manifests; choose a later run or use "
                "--resume-batch: " + ", ".join(collisions)
            )
    worker_count = max(1, min(concurrency, len(pending))) if pending else 0
    if on_start is not None:
        on_start(base_run_id, total, worker_count)
    if on_complete is not None:
        for done, manifest, path in completed:
            on_complete(done, total, manifest, path)

    if not pending:
        return BatchResult(base_run_id, total, 0, manifest_path(base_run_id).parent)

    def one(run_id: str, r, planned: Optional[PlannedRow]) -> Manifest:
        # Dispatch on the spec's kind so each handler owns its own runner
        # entry-point. PST kinds go through SalesTransactionBaseHandler.run
        # (draws random lines from the resolved option pool, threads
        # start_date through); ingestion goes through
        # InvoiceIngestionHandler.run (no pool, no start_date --
        # ResolvedInvoiceIngestionSpec doesn't carry .options).
        from .handlers import SCENARIO_HANDLERS

        handler = SCENARIO_HANDLERS[r.spec.kind]
        handler_kwargs = dict(
            client=client,
            ctx=ctx,
            run_id=run_id,
            resolved=r,
            poll_timeout=poll_timeout,
            max_retries=max_retries,
        )
        if planned is not None:
            handler_kwargs["planned_row_key"] = planned.row_key
            handler_kwargs["plan_hash"] = plan_hash
            handler_kwargs["allocation_original_account_id"] = planned.original_account_id
            handler_kwargs["allocation_replacement_account_id"] = (
                planned.resolved.account.id
                if planned.original_account_id and planned.original_account_id != planned.resolved.account.id
                else None
            )
            handler_kwargs["allocation_reason"] = planned.replacement_reason or planned.allocation_reason
            handler_kwargs["allocation_pinned"] = planned.pinned
            if isinstance(r, ResolvedSpec):
                handler_kwargs.update(lines=planned.lines, start_date=planned.start_date)
        return handler.run(**handler_kwargs)

    failures = 0
    done = len(completed)
    with ThreadPoolExecutor(max_workers=worker_count) as pool:
        futures = [pool.submit(one, rid, r, planned) for rid, r, planned in pending]
        for fut in as_completed(futures):
            manifest = fut.result()
            done += 1
            path = manifest_path(manifest.run_id)
            if on_complete is not None:
                on_complete(done, total, manifest, path)
            if manifest.error:
                failures += 1

    return BatchResult(
        base_run_id=base_run_id,
        total=total,
        failures=failures,
        manifest_dir=manifest_path(base_run_id).parent,
    )
