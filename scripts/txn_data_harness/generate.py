"""The demo data generator behind ``cli run`` and ``cli plan``.

With ``dry_run`` set (``cli plan``, ``cli run --dry-run``) it resolves auth + discovery and
prints the planned account/product/pricebook plus lifecycle calls without writing records.
Without it, it drives the live harness lifecycle against the target org and writes manifests
for recovery and verification. It is not started by itself: ``cli`` reads the options.
"""

from __future__ import annotations

import argparse
import logging
import sys
from dataclasses import asdict, replace
from datetime import date
from typing import Callable, Optional

from .auth import SfApiError, SfCliError, SfRestClient
from .allocation import (
    allocate_scenarios, resolve_candidate_pools, validate_plan_structure,
)
from .config import (
    ConfigError, load_config_data, load_plan_config, load_scenarios,
    load_scenarios_from_data,
)
from .discovery import DiscoveryError, OrgContext, discover
from .handlers import SCENARIO_HANDLERS
from .manifests import manifest_dir_problem
from .models import (
    IMPLEMENTED_MAX_STAGE,
    POSTED_STAGES,
    STAGES_SETTLEMENT,
    Manifest,
    ResolvedSpec,
)
from .report import build_batch_report, write_batch_report
from .runner import (
    BatchResult, current_run_id, preflight_batch_resume, run_batch, stage_cap_reason,
    read_batch_assignments,
)
from .planning import (
    PlanError,
    check_row_limit,
    compare_rows,
    create_plan,
    expand_rows,
    parse_as_of,
    plan_digest,
    reconcile_plan_rows,
    read_plan,
    validate_replay,
    write_plan,
)

log = logging.getLogger("txn_data_harness")


class _RunIdFilter(logging.Filter):
    """Attach the current scenario's run id to every record as ``run_id``."""

    def filter(self, record: logging.LogRecord) -> bool:
        record.run_id = current_run_id.get()
        return True


def _setup_logging(verbosity: int) -> None:
    level = logging.WARNING
    if verbosity == 1:
        level = logging.INFO
    elif verbosity >= 2:
        level = logging.DEBUG
    # Prefix every line with the emitting scenario's run id so interleaved
    # logs from concurrent workers stay attributable; "-" outside any scenario.
    logging.basicConfig(level=level, format="%(run_id)s | %(message)s")
    for handler in logging.getLogger().handlers:
        handler.addFilter(_RunIdFilter())


def _fmt_qty(qty: tuple[int, int]) -> str:
    lo, hi = qty
    return f"x{lo}" if lo == hi else f"x{lo}–{hi} (random)"


def _fmt_discount(discount: Optional[tuple[float, float]]) -> str:
    if discount is None:
        return ""
    lo, hi = discount
    return f"@ {lo:g}% off" if lo == hi else f"@ {lo:g}–{hi:g}% off (random)"


def _print_pst_spec(r: "ResolvedSpec", index: int, total: int) -> int:
    """Render one PST resolved spec; return its transaction count.

    Reads the kind's stage list from its handler rather than hard-coding
    ``STAGES_QUOTE`` so the same renderer works for the quote and direct-order
    paths.
    """
    handler = SCENARIO_HANDLERS[r.spec.kind]
    stages = handler.STAGES
    starts_with_opp = r.spec.with_opportunity or r.effective_stage == "opportunity_created"
    # Quote-path head is ``quote_placed`` (skip the leading ``opportunity_created``
    # unless the scenario opts into it); direct-order ``STAGES_ORDER`` has no
    # ``opportunity_created`` head, so its first stage (``order_draft``) is the
    # head and must not be skipped -- else the plan output omits the placement
    # step. Drop the leading opp stage only when the list actually has one.
    has_opp_head = stages and stages[0] == "opportunity_created"
    if starts_with_opp and has_opp_head:
        head = "opportunity_created"
    else:
        head = stages[1] if has_opp_head else stages[0]
    if stages.index(head) > stages.index(r.effective_stage):
        head = r.effective_stage
    stages_run = stages[stages.index(head): stages.index(r.effective_stage) + 1]
    billing_profile = getattr(
        r.account, "has_billing_profile", getattr(r.account, "is_billing_ready", False)
    )
    activation_prerequisites = getattr(r.account, "activation_prerequisites_met", False)
    print(f"\n--- Spec {index + 1}/{total}  (x{r.spec.count}) ---")
    print(f"  Kind         : {r.spec.kind}")
    print(f"  Account      : {r.account.name} ({r.account.id})  "
          f"billing_profile={billing_profile}  "
          f"activation_prerequisites={activation_prerequisites}")
    pool = len(r.options)
    if r.spec.selection == "exact":
        print(f"  Product lines: all {pool} entries are placed in declared order")
    elif pool > 1:
        print(f"  Product pool : {pool} products — a random non-empty subset "
              f"is placed per transaction (multi-line)")
    for opt in r.options:
        print(f"    • {opt.product.sku or '(no SKU)'} — {opt.product.name}  "
              f"{opt.product.currency_iso_code or 'org currency'} {opt.product.unit_price} {_fmt_qty(opt.quantity)}  "
              f"{_fmt_discount(opt.discount)}".rstrip()
              + f"  (PBE {opt.product.pricebook_entry_id})")
    rng = r.start_date_range
    if rng is not None:
        lo, hi = rng
        print(f"  Start date   : {lo.isoformat()}"
              + (f" → {hi.isoformat()} (drawn per quote)" if hi != lo else ""))
    if r.effective_stage != r.spec.target_stage:
        reason = stage_cap_reason(
            r.spec.target_stage, r.account, kind=r.spec.kind, effective=r.effective_stage
        )
        print(f"  ⚠  target_stage '{r.spec.target_stage}' capped to "
              f"'{r.effective_stage}' ({reason}).")
    print(f"  Stages       : {' → '.join(stages_run)}")
    _print_settlement(getattr(r.spec, "settlement", None), r.effective_stage)
    return r.spec.count


def _print_invoice_ingestion_spec(r, index: int, total: int) -> int:
    """Render one invoice-ingestion resolved spec; return its transaction count.

    Ingestion specs ship the same line list on every invoice (no per-tx random
    draw), so the listing is flat rather than a pool. ``effective_stage`` is
    always ``target_stage`` for ingestion -- no billing-ready cap applies.
    """
    spec = r.spec
    target = r.effective_stage  # "invoice_draft" (Draft); Posted at/after "invoice_posted"
    status = "Posted" if target in POSTED_STAGES else "Draft"
    print(f"\n--- Spec {index + 1}/{total}  (x{spec.count}) ---")
    print(f"  Kind         : invoice_ingestion ({status})")
    print(f"  Account      : {r.account.name} ({r.account.id})  "
          f"billing_ready={r.account.is_billing_ready}")
    if not r.invoice_lines:
        print("  Invoice lines: (none)")
    for line in r.invoice_lines:
        sku_part = f"{line.sku} — " if line.sku else ""
        bound = (
            f"product2={line.product.id}" if line.product
            else "no Product2 binding (description-only)"
        )
        print(f"    • {sku_part}{line.name}  "
              f"${line.unit_price} x{line.quantity}  "
              f"taxable={line.taxable}  ({bound})")
    if r.invoice_overrides is not None:
        ov = r.invoice_overrides
        bits = []
        if ov.invoice_date:
            bits.append(f"invoice_date={ov.invoice_date.isoformat()}")
        if ov.due_date:
            bits.append(f"due_date={ov.due_date.isoformat()}")
        if ov.posted_date:
            bits.append(f"posted_date={ov.posted_date.isoformat()}")
        if ov.currency:
            bits.append(f"currency={ov.currency}")
        bits.append(f"should_calculate_tax={ov.should_calculate_tax}")
        if ov.tax_calculation_status:
            bits.append(f"tax_calc_status={ov.tax_calculation_status}")
        print(f"  Invoice ov   : {', '.join(bits)}")
    steps = SCENARIO_HANDLERS["invoice_ingestion"].stage_sequence(target, False)
    print(f"  Steps        : {' → '.join(steps)}")
    _print_settlement(getattr(spec, "settlement", None), target)
    return spec.count


def settlement_concurrency_conflicts(resolved: list) -> list[str]:
    """Accounts where a settlement target shares the account with another
    transaction in the batch.

    Posting an invoice through the post action applies the account's open
    payment and credit balances to it (measured), and a settlement payment is
    open between its create and apply calls. Two transactions on one account
    running in parallel can therefore take each other's payment, so such a
    batch must run with ``--concurrency 1``.
    """
    totals: dict[str, int] = {}
    names: dict[str, str] = {}
    settles: set[str] = set()
    for r in resolved:
        acct = r.account.id
        names[acct] = r.account.name
        totals[acct] = totals.get(acct, 0) + r.spec.count
        if r.effective_stage in STAGES_SETTLEMENT:
            settles.add(acct)
    return sorted(names[a] for a in settles if totals[a] > 1)


def planned_settlement_conflicts(rows) -> list[str]:
    totals: dict[str, int] = {}
    names: dict[str, str] = {}
    settles: set[str] = set()
    for row in rows:
        spec = row.resolved
        account_id = spec.account.id
        names[account_id] = spec.account.name
        totals[account_id] = totals.get(account_id, 0) + 1
        if spec.effective_stage in STAGES_SETTLEMENT:
            settles.add(account_id)
    return sorted(names[account_id] for account_id in settles if totals[account_id] > 1)


def _print_settlement(settlement, stage: str) -> None:
    """Render a scenario's ``settlement:`` block (credit/payment options).

    A part the run's ``stage`` does not reach is marked as such.
    """
    if settlement is None:
        return
    later = "; not reached by this run's target"
    print(f"  Settlement   : application_level={settlement.application_level}"
          + (" (read from Billing Settings at run time)"
             if settlement.application_level == "auto" else " (pinned)"))
    lines_of = lambda sel: "all lines" if sel is None else f"lines {sel}"  # noqa: E731
    if settlement.credit is not None:
        c = settlement.credit
        how = (f"{c.amount:g}" if c.amount is not None
               else f"{c.percent:g}% of the creditable pre-tax amount")
        print(f"    • credit   : {how} on {lines_of(c.lines)} "
              f"(tax_strategy={c.tax_strategy})"
              + ("" if stage in STAGES_SETTLEMENT else later))
    if settlement.payment is not None:
        pm = settlement.payment
        if pm.is_exact:
            how = "exact (the open balance)"
        elif pm.amount is not None:
            how = f"{pm.amount:g}"
        else:
            how = f"{pm.percent:g}% of open balance"
        print(f"    • payment  : {how} on {lines_of(pm.lines)}; created after the "
              f"invoice posts, then applied explicitly"
              + ("" if stage == "payment_applied" else later))
        if pm.percent is not None and pm.percent > 100 and stage == "payment_applied":
            print("      ⚠  over-payment: the unapplied rest may settle the "
                  "account's next posted invoice")


def _print_plan(
    args: argparse.Namespace, ctx: OrgContext, resolved: list, pooled_rows=None
) -> None:
    """Human-readable dry-run summary of what a run would do (no writes)."""
    print("\n=== Transaction Data Harness — DRY RUN (no writes) ===")
    print(f"Org              : {args.target_org}  (api v{ctx_api(args)})  transport={args.transport}")
    print(f"Pricebook        : {ctx.pricebook_name} ({ctx.pricebook_id})")
    print(f"Legal entity     : {ctx.legal_entity_name}")
    print(f"Opportunity stage: {ctx.opportunity_stage}")
    print(f"Concurrency      : {max(1, args.concurrency)}")

    total = 0
    for i, r in enumerate(resolved):
        if pooled_rows is not None and getattr(r.spec, "account_allocation", None) is not None:
            print(
                f"Scenario {i + 1}: {r.spec.kind}; target={r.spec.target_stage}; "
                f"{r.spec.count} allocated transaction(s)"
            )
            total += r.spec.count
            continue
        if r.spec.kind == "invoice_ingestion":
            total += _print_invoice_ingestion_spec(r, i, len(resolved))
        else:
            total += _print_pst_spec(r, i, len(resolved))

    print(f"\nWould generate   : {total} transaction(s) total")
    print(f"Billing-ready accounts available: "
          f"{', '.join(a.name for a in ctx.billing_ready_accounts) or '(none)'}")
    print(f"Billable products available     : {len(ctx.products)}")
    print("\n(no records were created — `cli run` with the same options creates them)\n")


def _print_frozen_rows(rows) -> None:
    """Show the exact expanded choices before a frozen batch is dispatched."""
    print("\n=== Frozen transaction rows ===")
    for row in rows:
        resolved = row.resolved
        print(f"{row.row_key}: {resolved.spec.kind}; account={resolved.account.name} "
              f"({resolved.account.id}); stage={resolved.effective_stage}; "
              f"start_date={row.start_date.isoformat() if row.start_date else '(invoice lines)'}")
        if getattr(resolved.spec, "with_opportunity", False) or getattr(
            resolved.spec, "target_stage", None
        ) == "opportunity_created":
            close_date = getattr(resolved.spec, "opportunity_close_date", None)
            print(
                f"  Opportunity: stage={getattr(resolved.spec, 'opportunity_stage', None)}; "
                f"close_date={close_date.isoformat() if close_date else '(unset)'}"
            )
        if row.allocation_reason or row.replacement_reason:
            print(f"  Account allocation: {row.allocation_reason or 'assigned'}; "
                  f"pinned={row.pinned}; {row.replacement_reason or 'no replacement'}")
        if row.lines is not None:
            for index, line in enumerate(row.lines):
                print(f"  [{index}] {line.product.sku or '(no SKU)'} "
                      f"product={line.product.id} pbe={line.product.pricebook_entry_id} "
                      f"qty={line.quantity} discount={line.discount_percent}")
        else:
            for index, line in enumerate(resolved.invoice_lines):
                product_id = line.product.id if line.product else "(description-only)"
                print(f"  [{index}] {line.sku or line.name} product={product_id} "
                      f"qty={line.quantity} unit_price={line.unit_price} taxable={line.taxable}")


def _print_allocation_summary(specs, candidate_pool, rejections, shortfalls=(), allocated_rows=()) -> None:
    for index, spec in enumerate(specs):
        allocation = getattr(spec, "account_allocation", None)
        if allocation is None:
            continue
        candidates = candidate_pool.get(index, [])
        eligible = sum(candidate.eligible for candidate in candidates)
        print(
            f"\nAccount pool {index + 1}: eligible={eligible}/{len(candidates)}, "
            f"distinct={allocation.distinct}, per_account={allocation.per_account}, "
            f"required={list(allocation.include_required) or '(none)'}"
        )
        for rejection in rejections:
            if rejection.scenario_index == index:
                print(f"  Excluded {rejection.account_name}: {rejection.reason}")
        selected = [row for row in allocated_rows if row.scenario_index == index]
        if selected:
            account_counts = {}
            stage_counts = {}
            for row in selected:
                resolved = row.resolved if hasattr(row, "resolved") else row.candidate.resolved
                account = resolved.account
                name = account.name
                account_counts[name] = account_counts.get(name, 0) + 1
                stage = resolved.effective_stage
                stage_counts[stage] = stage_counts.get(stage, 0) + 1
            print("  Assigned: " + ", ".join(
                f"{name}={count}" + (" (pinned)" if any(
                    (row.resolved.account.name if hasattr(row, "resolved") else row.candidate.account.name) == name
                    and row.pinned for row in selected
                ) else "")
                for name, count in account_counts.items()
            ))
            print("  Effective stages: " + ", ".join(
                f"{stage}={count}" for stage, count in sorted(stage_counts.items())
            ))
    for shortfall in shortfalls:
        print(f"  Shortfall scenario {shortfall.scenario_index + 1}: {shortfall.reason}")


def ctx_api(args: argparse.Namespace) -> str:
    return args.api_version if args.api_version != "latest" else "latest"


def main(
    args: argparse.Namespace,
    on_batch: Optional[Callable[[BatchResult, list[Manifest]], None]] = None,
) -> int:
    """Run the generator with the options of ``cli run``; return its exit code.

    ``on_batch``, when given, receives the batch result and every scenario's
    manifest once a live batch has run (never on ``--dry-run`` or on an error
    before the batch starts). ``cli quote-to-cash`` uses it to read the run's
    manifests without parsing this command's output.
    """
    _setup_logging(args.verbose)
    plan_payload = None
    plan_file = getattr(args, "plan_file", None)
    save_plan = getattr(args, "save_plan", None)
    resume_batch = getattr(args, "resume_batch", None)
    policy_override = getattr(args, "on_eligibility_change", None)
    if plan_file is not None and not str(plan_file).strip():
        print("ERROR: bad plan:\n  --plan path is blank", file=sys.stderr)
        return 4
    if resume_batch is not None and (not str(resume_batch).strip() or not plan_file):
        print("ERROR: bad options:\n  --resume-batch needs a non-blank --plan", file=sys.stderr)
        return 4
    if (getattr(args, "seed", None) is not None or getattr(args, "as_of", None) is not None) and not save_plan:
        print("ERROR: bad options:\n  --seed and --as-of require --save-plan", file=sys.stderr)
        return 4
    if policy_override is not None and not plan_file:
        print("ERROR: bad options:\n  --on-eligibility-change requires --plan", file=sys.stderr)
        return 4
    if plan_file:
        forbidden = {
            "config": getattr(args, "config", None),
            "count": getattr(args, "count", None),
            "target_stage": getattr(args, "target_stage", None),
            "account": getattr(args, "account", None),
            "product": getattr(args, "product", None),
            "with_opportunity": getattr(args, "with_opportunity", False),
            "opportunity_stage": getattr(args, "opportunity_stage", None),
            "no_probe": getattr(args, "no_probe", False),
            "keep_probes": getattr(args, "keep_probes", False),
        }
        bool_options = {"with_opportunity", "no_probe", "keep_probes"}
        supplied = [
            name.replace("_", "-") for name, value in forbidden.items()
            if (value is True if name in bool_options else value is not None)
        ]
        if supplied:
            print("ERROR: bad plan:\n  --plan cannot be combined with scenario overrides: "
                  + ", ".join("--" + name for name in supplied), file=sys.stderr)
            return 4
        try:
            plan_payload = read_plan(plan_file)
        except PlanError as exc:
            print(f"ERROR: bad plan:\n  {exc}", file=sys.stderr)
            return 4
        execution = plan_payload.get("execution", {})
        if not isinstance(execution, dict):
            print("ERROR: bad plan:\n  execution settings must be an object", file=sys.stderr)
            return 4
        for option, minimum in (("concurrency", 1), ("poll_timeout", 1), ("max_retries", 0)):
            value = execution.get(option, getattr(args, option))
            if isinstance(value, bool) or not isinstance(value, int) or value < minimum:
                print(f"ERROR: bad plan:\n  execution.{option} must be an integer >= {minimum}", file=sys.stderr)
                return 4
            setattr(args, option, value)
    try:
        if plan_payload is not None:
            plan_as_of = date.fromisoformat(plan_payload["as_of"])
            config_data = {"plan": plan_payload.get("plan", {}),
                           "scenarios": plan_payload["scenarios"]}
        else:
            config_data = load_config_data(args.config) if getattr(args, "config", None) else {}
            anchor = parse_as_of(getattr(args, "as_of", None))
            plan_as_of = load_plan_config(config_data, as_of=anchor).as_of
        if getattr(args, "as_of", None) is not None and plan_payload is None:
            plan_as_of = parse_as_of(args.as_of)
        plan_config_obj = load_plan_config(config_data, as_of=plan_as_of)
        if plan_payload is not None:
            plan_config_obj = replace(
                plan_config_obj, seed=plan_payload["seed"], as_of=plan_as_of
            )
        elif getattr(args, "seed", None) is not None:
            plan_config_obj = replace(plan_config_obj, seed=args.seed)
    except PlanError as exc:
        print(f"ERROR: bad plan:\n  {exc}", file=sys.stderr)
        return 4
    except ConfigError as exc:
        print(f"ERROR: bad config:\n  {exc}", file=sys.stderr)
        return 4
    plan_seed = (
        plan_payload["seed"] if plan_payload is not None else
        getattr(args, "seed", None) if getattr(args, "seed", None) is not None else
        plan_config_obj.seed
    )
    # A live run makes the folder before its first org call; a dry run writes nothing.
    problem = manifest_dir_problem(create=not args.dry_run)
    if problem:
        print(f"ERROR: {problem}", file=sys.stderr)
        return 4  # like a bad config: refused before anything was written

    try:
        client = SfRestClient.from_alias(
            args.target_org, api_version=args.api_version, transport=args.transport
        )
    except SfCliError as exc:
        print(f"ERROR: could not authenticate to org '{args.target_org}':\n  {exc}",
              file=sys.stderr)
        return 2

    if plan_payload is not None:
        try:
            validate_replay(plan_payload, client=client, api_version=client.api_version)
        except PlanError as exc:
            print(f"ERROR: bad plan:\n  {exc}", file=sys.stderr)
            return 4

    try:
        ctx = discover(
            client,
            account_name=args.account,
            sku=args.product,
            opportunity_stage=args.opportunity_stage,
        )
    except (DiscoveryError, SfApiError) as exc:
        print(f"ERROR: discovery failed:\n  {exc}", file=sys.stderr)
        return 3

    # ----- resolve account pools, quotas, and concrete row draws -----
    try:
        specs = (
            load_scenarios_from_data(config_data, as_of=plan_as_of)
            if plan_payload is not None else (
                load_scenarios(args, as_of=plan_as_of)
                if save_plan or config_data.get("plan") or getattr(args, "as_of", None) is not None
                else load_scenarios(args)
            )
        )
        check_row_limit(specs)
        resolved: list = [None] * len(specs)
        pooled = any(getattr(spec, "account_allocation", None) is not None for spec in specs)
        allocated_rows = ()
        candidate_rejections = []
        if pooled:
            candidate_pool, candidate_rejections = resolve_candidate_pools(
                client, ctx, specs,
                lambda candidate_spec, account: SCENARIO_HANDLERS[candidate_spec.kind].resolve(
                    client, ctx, candidate_spec, account_override=account
                ),
            )
            allocation_result = allocate_scenarios(specs, candidate_pool)
            if allocation_result.shortfalls and plan_payload is None:
                for shortfall in allocation_result.shortfalls:
                    print(
                        f"Allocation shortfall for scenario {shortfall.scenario_index + 1}: "
                        f"requested {shortfall.requested}, allocated {shortfall.allocated}: "
                        f"{shortfall.reason}", file=sys.stderr,
                    )
                for rejection in candidate_rejections:
                    print(f"Excluded {rejection.account_name}: {rejection.reason}", file=sys.stderr)
                return 4
            allocated_rows = allocation_result.rows
            for index, spec in enumerate(specs):
                if getattr(spec, "account_allocation", None) is None:
                    resolved[index] = SCENARIO_HANDLERS[spec.kind].resolve(client, ctx, spec)
                elif plan_payload is not None:
                    saved = next(
                        (row for row in plan_payload["rows"]
                         if row.get("scenario_index") == index), None
                    )
                    candidates = candidate_pool.get(index, [])
                    preferred = (
                        next((c for c in candidates if saved and str(c.account.id) == str(saved.get("account_id"))), None)
                        if saved else None
                    )
                    chosen = preferred if preferred and preferred.resolved is not None else next(
                        (candidate for candidate in candidates if candidate.resolved is not None), None
                    )
                    if chosen is None:
                        raise PlanError(f"no account candidate can resolve scenario {index + 1}")
                    resolved[index] = chosen.resolved
            for allocation in allocated_rows:
                if resolved[allocation.scenario_index] is None:
                    resolved[allocation.scenario_index] = allocation.candidate.resolved
        else:
            resolved = [SCENARIO_HANDLERS[spec.kind].resolve(client, ctx, spec) for spec in specs]
    except KeyError as exc:
        print(f"ERROR: unknown scenario kind: {exc}", file=sys.stderr)
        return 4
    except PlanError as exc:
        print(f"ERROR: bad plan:\n  {exc}", file=sys.stderr)
        return 4
    except ConfigError as exc:
        print(f"ERROR: bad config:\n  {exc}", file=sys.stderr)
        return 4
    except (DiscoveryError, SfApiError) as exc:
        print(f"ERROR: could not resolve a scenario's account/product:\n  {exc}",
              file=sys.stderr)
        return 3

    planned_rows = None
    if plan_payload is not None or save_plan or pooled:
        try:
            if plan_payload is not None and plan_payload["plan_version"] == 2:
                mode = policy_override or plan_config_obj.on_eligibility_change
                validate_plan_structure(
                    plan_payload, specs, candidate_pool if pooled else {},
                    eligibility_mode=mode,
                )
                locked_accounts: dict[str, str] = {}
                locked_reasons: dict[str, Optional[str]] = {}
                started_rows: set[str] = set()
                if resume_batch:
                    locked_accounts, locked_reasons = read_batch_assignments(
                        base_run_id=resume_batch, payload_rows=plan_payload["rows"],
                        plan_hash=plan_digest(plan_payload),
                    )
                    started_rows = set(locked_accounts)
                planned_rows = reconcile_plan_rows(
                    plan_payload["rows"], specs, resolved, candidate_pool if pooled else {},
                    seed=plan_seed, as_of=plan_as_of, mode=mode,
                    locked_accounts=locked_accounts, locked_reasons=locked_reasons,
                    started_rows=started_rows,
                )
                if mode == "strict" and not locked_accounts:
                    compare_rows(plan_payload["rows"], planned_rows, plan_version=2)
            else:
                planned_rows = expand_rows(
                    resolved, seed=plan_seed, as_of=plan_as_of,
                    allocated_rows=allocated_rows,
                )
            if plan_payload is not None:
                if plan_payload["plan_version"] == 1:
                    compare_rows(plan_payload["rows"], planned_rows, plan_version=1)
        except PlanError as exc:
            print(f"ERROR: bad plan:\n  {exc}", file=sys.stderr)
            return 4
        except ConfigError as exc:
            print(f"ERROR: bad plan:\n  {exc}", file=sys.stderr)
            return 4

    conflicts = (
        planned_settlement_conflicts(planned_rows)
        if planned_rows is not None else settlement_concurrency_conflicts(resolved)
    )
    serial_note = (
        f"settlement on account(s) {', '.join(conflicts)} with more than one "
        "transaction needs --concurrency 1: posting an invoice applies the "
        "account's open payment balance, so parallel scenarios on one account "
        "can take each other's payment."
    )

    if pooled:
        _print_allocation_summary(
            specs, candidate_pool, candidate_rejections,
            allocated_rows=planned_rows if plan_payload is not None else allocated_rows,
        )

    run_plan_hash = plan_digest(plan_payload) if plan_payload is not None else None
    resume_state = None
    if resume_batch:
        try:
            resume_state = preflight_batch_resume(
                base_run_id=resume_batch, resolved=resolved, planned_rows=planned_rows,
                plan_hash=run_plan_hash, target_org=args.target_org,
            )
        except ConfigError as exc:
            print(f"ERROR: cannot resume batch:\n  {exc}", file=sys.stderr)
            return 4

    if args.dry_run:
        _print_plan(args, ctx, resolved, planned_rows if pooled else None)
        if planned_rows is not None:
            _print_frozen_rows(planned_rows)
        if resume_state is not None:
            print(
                f"\nResume batch {resume_batch}: completed={len(resume_state.completed)}, "
                f"started/partial={len(resume_state.partial)}, pending={len(resume_state.pending)}"
            )
            if resume_state.partial:
                print("Existing partial rows are paused for explicit `cli step` before continuation.")
        if save_plan:
            try:
                payload = create_plan(
                    target_org=args.target_org,
                    client=client,
                    api_version=client.api_version,
                    specs=specs,
                    rows=planned_rows,
                    seed=plan_seed,
                    as_of=plan_as_of,
                    concurrency=args.concurrency,
                    poll_timeout=args.poll_timeout,
                    max_retries=max(0, args.max_retries),
                    plan_config={
                        "seed": plan_seed,
                        "as_of": plan_as_of,
                        "max_transactions": plan_config_obj.max_transactions,
                        "on_eligibility_change": plan_config_obj.on_eligibility_change,
                    },
                )
                path = write_plan(save_plan, payload)
            except PlanError as exc:
                print(f"ERROR: could not save plan:\n  {exc}", file=sys.stderr)
                return 4
            print(f"Saved frozen plan: {path}")
        if conflicts and args.concurrency > 1:
            print(f"\n⚠  This run will be refused: {serial_note}")
        return 0

    if conflicts and args.concurrency > 1:
        print(f"ERROR: bad config:\n  {serial_note}", file=sys.stderr)
        return 4

    if planned_rows is not None:
        _print_frozen_rows(planned_rows)

    # ----- live execution -----
    for r in resolved:
        if r.effective_stage != r.spec.target_stage:
            skus = "/".join(o.product.sku or o.product.name for o in r.options)
            print(f"Note: capping '{r.account.name}/{skus}' target_stage "
                  f"'{r.spec.target_stage}' -> '{r.effective_stage}' "
              f"({stage_cap_reason(r.spec.target_stage, r.account, kind=r.spec.kind, effective=r.effective_stage)}).",
                  file=sys.stderr)

    def on_start(base_run_id: str, total_runs: int, worker_count: int) -> None:
        print(f"Running {total_runs} scenario(s) across {len(resolved)} spec(s), "
              f"concurrency={worker_count}, run base {base_run_id} ...")

    manifests: list[Manifest] = []

    def on_complete(done: int, total_runs: int, m: Manifest, path) -> None:
        manifests.append(m)
        status = "OK" if not m.error else "FAILED"
        retried = f" attempts={m.attempts}" if m.attempts > 1 else ""
        print(f"[{done}/{total_runs}] {m.run_id}: {status} "
              f"reached={m.reached_stage} order={m.order_number or '-'}{retried} "
              f"manifest={path}")

    result = run_batch(
        client, ctx, resolved, concurrency=args.concurrency,
        poll_timeout=args.poll_timeout, on_start=on_start, on_complete=on_complete,
        max_retries=max(0, args.max_retries),
        planned_rows=planned_rows,
        plan_hash=run_plan_hash,
        resume_batch=resume_batch,
        target_org=args.target_org,
        resume_state=resume_state,
    )

    if result.resume_blocked:
        print("\nBatch report unchanged; finish the existing started manifests with `cli step`, "
              "then rerun this continuation.")
        return 1

    report = build_batch_report(manifests, base_run_id=result.base_run_id)
    json_path, _md_path = write_batch_report(report, result.manifest_dir)
    if on_batch is not None:
        on_batch(result, manifests)

    print(f"\nDone: {result.total - result.failures}/{result.total} scenario(s) "
          f"succeeded. Manifests in {result.manifest_dir}/")
    print(f"Batch report: {json_path}")
    return 1 if result.failures else 0


if __name__ == "__main__":
    print("ERROR: scripts.txn_data_harness.generate is no longer a command: use "
          "`python -m scripts.txn_data_harness.cli run`, or `cli plan` in place of --dry-run, "
          "with --target-org in place of --org and the other options as before",
          file=sys.stderr)
    raise SystemExit(2)
