"""Commands of the Transaction Data Harness: create demo quotes, orders and invoices, carry them on, check them.

Org access: writes.
Which org: --target-org, an sf CLI alias or username (not a CCI alias), on every command but inspect,
report and prune, which only touch the run files on this machine.
plan and verify only read the org. --dry-run on any other command that takes an org writes nothing: `run`
then reads the org and prints its plan, as `plan` does, and the others print what they were asked to do and
call nothing. prune deletes run files, and only with --confirm.

Exit codes:
  0  done
  1  a scenario, a step or a check failed, run or step could not save a run file, or step or rate refused the
     work or had a request to the org fail
  2  bad options, no sf CLI, no sign-in to the org, a missing Python package, a run file that cannot be read,
     or verify, unapply or a command for one account, invoice, payment or credit memo refused the work or got
     no answer to its first request to the org (an expired session)
  3  run, plan, quote-to-cash: the org lacks an account, a product or a setting that the run needs, or did not
     answer the reads for them (an expired session)
  4  run, plan, quote-to-cash: a config that cannot be used, or no folder for the run files
"""

from __future__ import annotations

import argparse
import html
import importlib.util
import json
import os
import re
import subprocess
import sys
import tempfile
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Optional

try:
    import requests
except ImportError:  # main() names it before a command needs it
    requests = None

from . import generate, lifecycle
from .auth import SfApiError, SfCliError, SfRestClient, resolve_auth
from .cli_args import OneOrg, add_connection_args, add_generate_args, add_resume_args
from .config import (
    ConfigError,
    check_settlement_stage,
    load_scenarios,
    settlement_from_dict,
)
from .discovery import DiscoveryError, discover, resolve_account, resolve_product
from .failure import classify_exception
from .lifecycle import LifecycleError, SettlementError
from .manifests import (
    MANIFEST_DIR,
    ManifestReadError,
    list_manifests,
    manifest_dir_problem,
    load_manifest,
    manifest_path,
    parse_retention,
    prune_old_runs,
    resolve_manifest_path,
    save_problem,
    summarize_manifest,
    write_manifest,
)
from .handlers import SCENARIO_HANDLERS
from .models import STAGES_QUOTE, STAGES_SETTLEMENT, LineItem
from .report import build_batch_report, render_markdown
from .runner import draw_lines
from .steps import StepContext, execute_step
from . import verify as billing_verify

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # scripts/, for the shared helper
from usage_tools_check import usage_tools_problems  # noqa: E402


def _cmd_run(args: argparse.Namespace) -> int:
    """``run``, and ``plan``, which is ``run`` with ``dry_run`` set."""
    return generate.main(args)


def _cmd_inspect(args: argparse.Namespace) -> int:
    if args.latest:
        manifests = list_manifests()
        if not manifests:
            print("No manifests found.", file=sys.stderr)
            return 2
        manifest = load_manifest(str(manifests[0]))
    else:
        manifest = load_manifest(args.manifest)
    summary = summarize_manifest(manifest)
    if args.json:
        print(json.dumps(summary, indent=2))
    else:
        print(_format_inspect_text(summary))
    return 0


def _format_inspect_text(summary: dict) -> str:
    """Render a compact human-readable manifest summary."""
    ids = summary.get("ids") or {}
    lines = [
        f"Run: {summary.get('run_id')}",
        f"Kind: {summary.get('kind')}",
        f"Account: {summary.get('account')}",
        f"Reached stage: {summary.get('reached_stage') or '(none)'}",
        f"Attempts: {summary.get('attempts')}",
    ]
    if summary.get("error"):
        lines.append(f"Error: {summary.get('error')}")
    if summary.get("invoice_number"):
        lines.append(f"Invoice number: {summary.get('invoice_number')}")
    reversed_rows = (summary.get("settlement") or {}).get("unapplied_row_ids") or []
    if reversed_rows:
        lines.append(f"Unapplied rows recorded by cli unapply: {len(reversed_rows)}")
    link = summary.get("invoice_order_link") or {}
    if link.get("status") == "failed":
        detail = f": {link.get('error')}" if link.get("error") else ""
        lines.append(f"Invoice order link: failed{detail}")
    for label, value in ids.items():
        if value:
            lines.append(f"{label}: {value}")
    lines.append(f"Manifest: {summary.get('path')}")
    return "\n".join(lines)


def _lines_from_manifest(client: SfRestClient, manifest, currency=None) -> list[LineItem]:
    """Rebuild ``LineItem``s from a manifest, including any resolved usage spec.

    ``LineItem.to_manifest_record`` writes the resolved usage targets (with
    UsageResource + UoM ids) so we don't need a second discovery pass for the
    common case of resuming an ``activate`` run to ``usage``.
    """
    lines: list[LineItem] = []
    for rec in manifest.lines:
        sku = rec.get("sku")
        if not sku and not rec.get("product_id"):
            continue
        lines.append(
            LineItem.from_manifest_record(rec, resolve_product(
                client, sku, selling_model=rec.get("selling_model"),
                currency=rec.get("currency", currency),
                pricebook_entry_id=rec.get("pricebook_entry_id"),
                product_id=rec.get("product_id")))
        )
    return lines


_FLOW_NAME_RE = re.compile(r"^[A-Za-z0-9_]+$")


def _cmd_rate(args: argparse.Namespace) -> int:
    """Kick off the org-wide usage rating/billing orchestration.

    Invokes ``RLM_UsageOrchestrationController.startOrchestration(<flow>)``
    via anonymous Apex (``sf apex run``). The job is asynchronous, runs ~15
    minutes, and rates every usage product in the org -- run it ONCE per batch
    of generated usage data, not per scenario.

    Before any Apex is sent, two reads check that the org holds the class and the
    flow (``scripts/usage_tools_check.py``). If a read does not find one (it is not
    there, or the running user cannot see it) the command says which and returns 1
    without starting anything. A read that fails, a flow
    with no active version, or a namespaced flow name (``ns__Flow``) the read does
    not find is reported and does not stop the command.
    """
    flow = args.flow_name
    if not _FLOW_NAME_RE.match(flow):
        print(
            f"ERROR: --flow-name must match [A-Za-z0-9_]+ (got {flow!r})",
            file=sys.stderr,
        )
        return 2
    problems = usage_tools_problems(args.target_org, flow)
    if problems:
        for problem in problems:
            print(f"ERROR: rate: {problem}", file=sys.stderr)
        print("Nothing was started.", file=sys.stderr)
        return 1
    snippet = f"RLM_UsageOrchestrationController.startOrchestration('{flow}');\n"
    with tempfile.NamedTemporaryFile(
        "w", suffix=".apex", delete=False, encoding="utf-8"
    ) as tmp:
        tmp.write(snippet)
        tmp_path = tmp.name
    try:
        print(
            f"Kicking off usage orchestration flow '{flow}' against org "
            f"'{args.target_org}'. The job is async and rates ALL usage products in "
            f"the org (~15 minutes). Monitor progress in Setup -> Monitor "
            f"Workflow Services."
        )
        proc = subprocess.run(
            ["sf", "apex", "run", "--target-org", args.target_org, "--file", tmp_path],
            capture_output=True, text=True,
        )
    finally:
        Path(tmp_path).unlink(missing_ok=True)
    if proc.stdout:
        print(proc.stdout, end="")
    if proc.returncode != 0:
        print(proc.stderr, file=sys.stderr, end="")
        resolve_auth(args.target_org)  # raises when nobody is signed in: main() then ends with 2
        return 1
    return 0


def _cmd_step(args: argparse.Namespace, stage_policy=None) -> int:
    manifest = load_manifest(args.manifest)
    # Before any org call: an unsaved stage repeats. Skipped when nothing would run even to the
    # requested stage (the account's cap only lowers it), since then nothing is saved.
    handler_now = SCENARIO_HANDLERS.get(manifest.kind)
    try:
        nothing_left = handler_now is not None and not handler_now.remaining_steps(
            manifest.reached_stage, args.to_stage, args.with_opportunity)
    except ValueError:
        nothing_left = False  # reported below, after the usual checks
    problem = None if nothing_left else save_problem(manifest)
    if problem:
        print(f"ERROR: {problem}", file=sys.stderr)
        return 1
    client = SfRestClient.from_alias(
        args.target_org, api_version=args.api_version, transport=args.transport
    )
    account = _resolve_step_account(client, args, manifest)
    ctx = discover(
        client,
        account_name=account.name,
        sku=args.product,
        opportunity_stage=args.opportunity_stage,
    )

    # Look up the handler by the manifest's persisted kind. Reject an unknown
    # kind loudly -- a manifest carrying a kind no registered handler knows
    # about is almost certainly a config typo or a future-format manifest
    # from a newer harness; quietly defaulting to PST would run the wrong
    # lifecycle against the wrong stage graph.
    if manifest.kind not in SCENARIO_HANDLERS:
        raise LifecycleError(
            "step",
            f"manifest kind '{manifest.kind}' has no registered handler "
            f"(known: {', '.join(sorted(SCENARIO_HANDLERS))})",
        )
    handler = SCENARIO_HANDLERS[manifest.kind]

    # The normal CLI path always uses the handler's conservative stage cap.
    # A caller may supply a process-local policy only for an isolated
    # diagnostic; it must explicitly validate the manifest and resolved
    # Account before returning a stage.
    try:
        target = (
            stage_policy(args.to_stage, account, manifest, client)
            if stage_policy is not None
            else handler.effective_stage(args.to_stage, account)
        )
    except Exception as exc:  # noqa: BLE001 -- diagnostic policies must refuse cleanly
        print(f"ERROR: step refused: {exc}", file=sys.stderr)
        return 1
    # Resume math is the handler's job -- it owns the kind's step graph.
    # PST's :func:`runner.remaining_steps` rejects an out-of-domain
    # ``reached_stage`` via ``STAGES.index`` (raises ValueError); the
    # ingestion handler's :meth:`remaining_steps` raises ValueError on
    # the same mismatch. Either way a cross-kind mistake fails loudly
    # before we touch the org.
    steps = handler.remaining_steps(
        manifest.reached_stage, target, args.with_opportunity
    )
    # --config is checked before anything else, so it is never ignored -- not
    # even on a manifest that already reached the target.
    settlement = _settlement_for_step(args, manifest, client)
    if getattr(args, "application_level", None):
        if args.to_stage != "payment_applied":
            raise LifecycleError(
                "step", "--application-level applies only to --to-stage payment_applied "
                "(the level decides where the payment is applied)",
            )
        if not steps:
            raise LifecycleError(
                "step", f"--application-level: manifest {manifest.run_id} already reached "
                f"{manifest.reached_stage}; nothing would run with it",
            )
    if not steps:
        # Nothing runs, so nothing changes: an earlier error stays. Only a
        # step that runs and succeeds clears error / failure_class.
        print(json.dumps(summarize_manifest(manifest), indent=2))
        return 0

    step_ctx = _build_step_context(
        args, handler, client, ctx, account, manifest, settlement=settlement
    )

    try:
        for step in steps:
            # Handlers may expose public stage names that map to different
            # internal step ids in STEP_REGISTRY (for example order_draft ->
            # order_from_quote/order_direct on PST kinds). The full batch runner
            # does this translation before dispatch; mirror it here for resume.
            internal_step = (
                handler._internal_step(step)
                if hasattr(handler, "_internal_step")
                else step
            )
            manifest = execute_step(internal_step, step_ctx, manifest)
            # The write that records the stage reached also clears an earlier
            # failure (one write: a kill cannot leave a stale error behind).
            manifest.error = None
            manifest.failure_class = None
            write_manifest(manifest)
    except Exception as exc:  # noqa: BLE001 -- record any failure, then re-raise
        # SfApiError (a 5xx, or a refusal outside a settlement call) and
        # transport errors land here as well as LifecycleError.
        manifest.error = (
            str(exc) if isinstance(exc, LifecycleError) else f"{type(exc).__name__}: {exc}"
        )
        manifest.failure_class = classify_exception(exc)
        try:
            write_manifest(manifest)
        except OSError as unsaved:
            raise LifecycleError(
                "step", f"{_error_message(exc)}. The run file could not be saved ({unsaved}), "
                "so the org may hold records that it does not name") from exc
        if isinstance(exc, (SfCliError, OSError)):  # failed work (1), not a missing sign-in (2)
            raise LifecycleError("step", _error_message(exc)) from exc
        raise
    print(json.dumps(summarize_manifest(manifest), indent=2))
    return 0


def _resolve_step_account(client: SfRestClient, args: argparse.Namespace, manifest):
    """The account a ``cli step`` resume runs against.

    The manifest's ``account_id`` is used when it has one (looked up by Id, so
    a rename or a duplicate name cannot redirect a resume). ``--account``
    must then name that account: names are not unique, so it is accepted when
    the manifest's Id is among the accounts with that name; otherwise it is
    refused before anything is written.
    """
    from .discovery import account_ids_named

    if args.account and manifest.account_id:
        ids = account_ids_named(client, args.account)
        if manifest.account_id not in ids:
            raise LifecycleError(
                "step",
                f"--account '{args.account}' resolves to {', '.join(ids) or 'no account'}, "
                f"but manifest {manifest.run_id} belongs to account {manifest.account_id} "
                f"('{manifest.account_name}'); omit --account to use the manifest's",
            )
    elif args.account:
        return resolve_account(client, args.account)
    if manifest.account_id:
        return resolve_account(
            client, manifest.account_name or manifest.account_id,
            account_id=manifest.account_id,
        )
    if not manifest.account_name:
        raise DiscoveryError(
            "step requires --account when the manifest has no account_name"
        )
    return resolve_account(client, manifest.account_name)


_UNSET = object()


def _build_step_context(
    args: argparse.Namespace,
    handler,
    client: SfRestClient,
    ctx,
    account,
    manifest,
    settlement=_UNSET,
) -> StepContext:
    """Build the per-kind StepContext for a ``cli step`` invocation.

    PST resumes need the LineItem set: either rebuilt from the manifest (if
    a prior stage already serialized lines) or freshly drawn from a config
    file passed via ``--config``. Ingestion resumes don't need lines from
    config -- the InvoiceLine records persist on the Invoice itself, so
    ``ingest_invoice`` is already done by the time we hit ``promote_to_posted``
    and the remaining step (post the existing Draft) only needs the invoice id.
    """
    if settlement is _UNSET:
        settlement = _settlement_for_step(args, manifest, client)
    if handler.kind == "invoice_ingestion":
        return StepContext(
            client=client,
            org_context=ctx,
            run_id=manifest.run_id,
            account=account,
            lines=[],
            with_opportunity=False,
            poll_timeout=args.poll_timeout,
            checkpoint=write_manifest,
            target_stage=args.to_stage,
            invoice_lines=[],
            invoice_spec=None,
            settlement=settlement,
            application_level_override=getattr(args, "application_level", None),
        )

    # Persisted selection wins; do not run unrelated default discovery first.
    lines = _lines_from_manifest(client, manifest, account.currency_iso_code)
    if not lines:
        try:
            specs = load_scenarios(args)
            resolved = [handler.resolve(client, ctx, s) for s in specs]
            lines = draw_lines(resolved[0].options) if resolved else []
        except ConfigError:
            # A settlement stage has read its block already; a file with only that block has no lines.
            if args.config and args.to_stage not in STAGES_SETTLEMENT:
                raise
            lines = []
    if lines:
        from dataclasses import replace
        currencies = {line.product.currency_iso_code for line in lines}
        if len(currencies) > 1:
            raise ConfigError("Manifest lines must use the same currency")
        account = replace(account, currency_iso_code=lines[0].product.currency_iso_code)
    if not lines and args.to_stage not in {"invoice_draft", "invoice_posted", *STAGES_SETTLEMENT}:
        raise LifecycleError(
            "step", "no manifest lines or config product lines to use"
        )
    return StepContext(
        client=client,
        org_context=ctx,
        run_id=manifest.run_id,
        account=account,
        lines=lines,
        with_opportunity=args.with_opportunity,
        poll_timeout=args.poll_timeout,
        checkpoint=write_manifest,
        target_stage=args.to_stage,
        settlement=settlement,
        application_level_override=getattr(args, "application_level", None),
    )


def _settlement_for_step(args: argparse.Namespace, manifest, client=None):
    """Settlement options for a ``cli step`` resume.

    Only a settlement target (``credit_applied`` / ``payment_applied``) reads
    them. The block is fixed once recorded on the manifest (the first
    settlement step records it): the recorded block is used, and a
    ``--config`` that differs from it is refused, naming the keys (changed
    options = a new run). ``--config`` supplies the block only when the
    manifest has none; it is evaluated against ``--to-stage``, not the file's
    own ``target_stage``. A settlement target with no options at all fails
    here, before any org write.
    """
    to_stage = getattr(args, "to_stage", None)
    if to_stage not in STAGES_SETTLEMENT:
        return None
    config = getattr(args, "config", None)
    if manifest.settlement is not None:
        recorded = settlement_from_dict(manifest.settlement)
        if config:
            wanted = _config_settlement(args, manifest, client)
            diffs = _settlement_diff(recorded.to_dict() if recorded else {},
                                     wanted.to_dict())
            if diffs:
                raise SettlementError(
                    "step",
                    f"--config's settlement block differs from the one recorded on "
                    f"manifest {manifest.run_id} in {', '.join(diffs)}. The recorded "
                    "block is fixed: drop --config to resume with it, or start a new "
                    "run for different options",
                )
        if (
            to_stage == "payment_applied"
            and (recorded is None or recorded.payment is None)
            and manifest.reached_stage != "payment_applied"
        ):
            # Refuse before any step runs: the credit stage would otherwise
            # write first and the payment stage refuse only afterwards.
            raise SettlementError(
                "step",
                f"--to-stage payment_applied: manifest {manifest.run_id}'s recorded "
                "settlement block has no 'payment' and is fixed; stop at "
                "credit_applied, or start a new run whose block has 'payment'",
            )
        return None
    if not config:
        raise SettlementError(
            "step",
            f"--to-stage {to_stage} needs settlement options: the manifest has none; pass "
            f"--config with a scenario of kind '{manifest.kind}' for account "
            f"'{manifest.account_name}' with a 'settlement:' block",
        )
    return _config_settlement(args, manifest, client)


def _config_settlement(args: argparse.Namespace, manifest, client):
    """The one ``settlement:`` block ``--config`` holds for this manifest."""
    from .discovery import account_ids_named

    ids_by_name: dict[str, list[str]] = {}

    def same_account(name: str) -> bool:
        if not manifest.account_name or name == manifest.account_name:
            return True
        if client is None or not manifest.account_id:
            return False
        if name not in ids_by_name:
            ids_by_name[name] = account_ids_named(client, name)
        return manifest.account_id in ids_by_name[name]

    matches = []
    for spec in load_scenarios(args, settlement_stage=args.to_stage):
        settlement = getattr(spec, "settlement", None)
        if settlement is None or spec.kind != manifest.kind:
            continue
        if spec.account and not same_account(spec.account):
            continue
        if settlement not in matches:
            matches.append(settlement)
    if len(matches) == 1:
        # The --to-stage check runs on the matching scenario only.
        check_settlement_stage(matches[0], args.to_stage, "--config")
        return matches[0]
    if len(matches) > 1:
        raise SettlementError(
            "step",
            f"--config has {len(matches)} different settlement blocks for kind "
            f"'{manifest.kind}' / account '{manifest.account_name}'; pass a config "
            "with one matching scenario",
        )
    raise SettlementError(
        "step",
        f"--config has no scenario of kind '{manifest.kind}' for account "
        f"'{manifest.account_name}' ({manifest.account_id}) with a 'settlement:' block",
    )


def _settlement_diff(a, b, prefix: str = "") -> list[str]:
    """Dotted keys whose values differ between two settlement dicts."""
    keys = []
    for key in sorted(set(a or {}) | set(b or {})):
        va, vb = (a or {}).get(key), (b or {}).get(key)
        name = f"{prefix}{key}"
        if isinstance(va, dict) and isinstance(vb, dict):
            keys.extend(_settlement_diff(va, vb, f"{name}."))
        elif va != vb:
            keys.append(name)
    return keys


def _cmd_report(args: argparse.Namespace) -> int:
    """Rebuild and print a batch report from manifests already on disk.

    A batch's manifests are either the bare ``<base_run_id>`` (single-scenario
    run) or ``<base_run_id>-NNN`` (fan-out). Match those exactly rather than any
    stem sharing the prefix, so sibling batches whose ids share a leading string
    don't bleed together. The ``-report`` file is excluded so re-reporting is
    idempotent.
    """
    base = args.base_run_id
    paths = [
        p for p in list_manifests()
        if (p.stem == base or p.stem.startswith(f"{base}-"))
        and not p.stem.endswith("-report")
    ]
    if not paths:
        print(f"No manifests found for base run id '{base}'.", file=sys.stderr)
        return 2
    manifests = [load_manifest(str(p)) for p in paths]
    report = build_batch_report(manifests, base_run_id=base)
    if args.markdown:
        print(render_markdown(report))
    else:
        print(json.dumps(report, indent=2, sort_keys=True))
    return 0


def _verify_ids(args: argparse.Namespace) -> tuple[list[str], list[str], list[str],
                                                  list[str]]:
    """Collect invoice, payment, credit memo and payment schedule ids from manifests
    and/or explicit flags."""
    invoice_ids = billing_verify.split_ids(args.invoice_ids, "--invoice-ids")
    payment_ids = billing_verify.split_ids(args.payment_ids, "--payment-ids")
    memo_ids = billing_verify.split_ids(args.credit_memo_ids, "--credit-memo-ids")
    schedule_ids = billing_verify.split_ids(args.payment_schedule_ids,
                                            "--payment-schedule-ids")
    paths = [resolve_manifest_path(m) for m in (args.manifest or [])]
    if args.latest:
        manifests = list_manifests()
        if not manifests:
            raise billing_verify.VerifyError("No manifests found.")
        paths.append(manifests[0])
    empty = []
    for path in paths:
        inv, pay = billing_verify.ids_from_manifest(path)
        if not inv and not pay:
            empty.append(str(path))
        invoice_ids += [i for i in inv if i not in invoice_ids]
        payment_ids += [p for p in pay if p not in payment_ids]
    if not invoice_ids and not payment_ids and not memo_ids and not schedule_ids:
        if empty:
            raise billing_verify.VerifyError(
                f"manifest {', '.join(empty)} names no invoice or payment id; "
                f"pass --invoice-ids instead"
            )
        raise billing_verify.VerifyError(
            "verify needs --manifest, --latest, --invoice-ids, --payment-ids, "
            "--credit-memo-ids or --payment-schedule-ids"
        )
    for path in empty:
        print(f"WARNING: manifest {path} names no invoice or payment id", file=sys.stderr)
    return invoice_ids, payment_ids, memo_ids, schedule_ids


def _cmd_verify(args: argparse.Namespace) -> int:
    """Read-only billing checks.

    Exit 0 when nothing fails, 1 when any check fails, 2 when the input or a
    Salesforce request is bad, or the ``sf`` CLI cannot run (no report). With
    ``--json`` an error prints ``{"ok": false, "error": ...}`` on stdout too.
    """
    try:
        invoice_ids, payment_ids, memo_ids, schedule_ids = _verify_ids(args)
        client = SfRestClient.from_alias(
            args.target_org, api_version=args.api_version, transport=args.transport
        )
        records = billing_verify.fetch_records(client, invoice_ids, payment_ids, memo_ids,
                                               schedule_ids)
        report = billing_verify.run_checks(records, args.expect_level)
    except Exception as exc:  # noqa: BLE001 - read-only command: any error is exit 2
        # Exit 1 means a check failed, so no error may reach main() (which maps
        # ValueError to 1) or escape as a traceback.
        message = _error_message(exc)
        print(f"ERROR: {message}", file=sys.stderr)
        if args.json:
            _emit(json.dumps({"ok": False, "error": message}, indent=2))
        return 2
    _emit(json.dumps(report, indent=2) if args.json else billing_verify.render_text(report))
    return 0 if report["ok"] else 1


_REQUEST_ERRORS = (requests.RequestException,) if requests else ()


def _error_message(exc: Exception) -> str:
    """The one-line reason a command could not run or report."""
    if isinstance(exc, (billing_verify.VerifyError, LifecycleError, ManifestReadError)):
        return str(exc)
    if isinstance(exc, (SfApiError, SfCliError, *_REQUEST_ERRORS)):
        # RequestException: the --api-version latest lookup.
        return f"Salesforce request failed: {exc}"
    if isinstance(exc, FileNotFoundError) and exc.filename == "sf":
        return "the sf CLI was not found on PATH"
    if isinstance(exc, PermissionError) and exc.filename == "sf":
        return "the sf CLI on PATH cannot be started: permission denied"
    if isinstance(exc, OSError):
        return f"could not run a command or read a file: {exc}"
    return f"unexpected {type(exc).__name__}: {exc}"


def _say_unsaved(exc: Exception) -> None:
    """After a run that a file error stopped: its records may be in the org and in no run file."""
    if isinstance(exc, OSError) and not isinstance(exc, _REQUEST_ERRORS) and exc.filename != "sf":
        print("If that was a run file being saved, the org may hold records that no run file names.",
              file=sys.stderr)


QUOTE_TO_CASH_CONFIG = (
    Path(__file__).resolve().parent / "scenarios" / "sales_txn_quote" / "20-quote-to-cash.yaml"
)
QUOTE_TO_CASH_STAGE = "payment_applied"


def _cmd_quote_to_cash(args: argparse.Namespace) -> int:
    """Run a quote through to an applied payment, then verify the balances.

    Exit 0 when every scenario reached ``payment_applied`` with its own credit
    memo and payment (as its settlement block asks) and the verifier checked at
    least one balance and failed none; 1 when a scenario fell short (a request
    refused mid-run included), created no credit memo or payment, a check
    failed or nothing was checked; 4 for a config that cannot be read or has a
    scenario not targeting ``payment_applied`` (refused before any write); 2
    when the run raised an error (no ``sf``) or the verify could not report;
    otherwise the generator's own code (2 auth, 3 discovery, 4 config) when the
    run never started. It writes records; the harness cleanup procedure leaves invoices behind.
    Deleting an invoice outside Draft or Canceled requires the Salesforce
    ``Delete Invoice and Invoice Lines`` permission.
    """
    run = parse_args(["run", f"--target-org={args.target_org}", "--concurrency", "1"])
    for option in ("api_version", "transport", "config", "poll_timeout", "verbose"):
        setattr(run, option, getattr(args, option))
    try:
        specs = load_scenarios(run)
    except Exception as exc:  # noqa: BLE001 - any config error is a refusal (4), never a verdict
        print(f"ERROR: bad config:\n  {exc}", file=sys.stderr)
        return 4
    off_target = sorted({s.target_stage for s in specs} - {QUOTE_TO_CASH_STAGE})
    if off_target:
        print(f"ERROR: quote-to-cash: every scenario in {args.config} must target "
              f"{QUOTE_TO_CASH_STAGE}, not {', '.join(off_target)}; nothing was written",
              file=sys.stderr)
        return 4
    batch: list = []
    try:
        code = generate.main(run, on_batch=lambda result, manifests: batch.extend(manifests))
    except Exception as exc:  # noqa: BLE001 - exit 1 means short or failed, never an error
        print(f"ERROR: quote-to-cash run: {_error_message(exc)}", file=sys.stderr)
        _say_unsaved(exc)
        return 2
    if not batch:
        print(f"ERROR: quote-to-cash: the run did not start (exit {code})", file=sys.stderr)
        return code or 2
    for m in batch:
        for warning in m.settlement_warnings:
            print(f"WARNING: {m.run_id}: {warning}")
    short = [m for m in batch if m.error or m.reached_stage != QUOTE_TO_CASH_STAGE]
    for m in short:
        reason = f": {m.error}" if m.error else ""
        print(f"FAIL: {m.run_id} reached {m.reached_stage or '(none)'}, "
              f"not {QUOTE_TO_CASH_STAGE}{reason}")
    if short or code:
        print(f"QUOTE-TO-CASH: fail ({len(short)} of {len(batch)} scenario(s) short)")
        return 1
    # A stage can advance without writing (no open balance left, e.g. when an
    # earlier payment settled the invoice at post): that proves nothing here.
    unsettled = []
    for m in batch:
        spec = settlement_from_dict(m.settlement) if m.settlement else None
        missing = [what for what, part, ids in (
            ("credit memo", spec and spec.credit, m.credit_memo_ids),
            ("payment", spec and spec.payment, m.payment_ids),
        ) if part and not ids]
        if missing:
            unsettled.append(m)
            print(f"FAIL: {m.run_id} created no {' or '.join(missing)} "
                  "(see its warnings)")
    if unsettled:
        print(f"QUOTE-TO-CASH: fail ({len(unsettled)} of {len(batch)} scenario(s) "
              "settled without this run's own records)")
        return 1
    invoice_ids: list[str] = []
    payment_ids: list[str] = []
    try:
        for m in batch:
            inv, pay = billing_verify.ids_from_manifest(manifest_path(m.run_id))
            invoice_ids += [i for i in inv if i not in invoice_ids]
            payment_ids += [p for p in pay if p not in payment_ids]
        client = SfRestClient.from_alias(
            args.target_org, api_version=args.api_version, transport=args.transport
        )
        records = billing_verify.fetch_records(client, invoice_ids, payment_ids)
        report = billing_verify.run_checks(records)
    except Exception as exc:  # noqa: BLE001 - verify could not report: exit 2
        runs = ", ".join(m.run_id for m in batch)
        print(f"ERROR: quote-to-cash verify: {_error_message(exc)} (run(s) {runs} passed "
              "the stage checks; verify them again rather than starting a new run)",
              file=sys.stderr)
        return 2
    print(billing_verify.render_text(report))
    if not report["ok"]:
        print("QUOTE-TO-CASH: fail (a check failed)")
        return 1
    if not report["checked"]:
        print("QUOTE-TO-CASH: fail (no balance was checked)")
        return 1
    runs = ", ".join(m.run_id for m in batch)
    print(f"QUOTE-TO-CASH: pass ({len(batch)} scenario(s) at {QUOTE_TO_CASH_STAGE}: {runs})")
    return 0


UNAPPLY_KINDS = ("payment", "credit")


def _cmd_unapply(args: argparse.Namespace) -> int:
    """Unapply this run's own applications: the payment's, then the credit's.

    Only a finished settlement is reversed: no error on the manifest, and
    ``payment_applied`` reached or ``credit_applied`` with a settlement block that
    has no payment (so no
    ``cli step`` can advance it afterwards, and every application it made is
    recorded). Reads each recorded application row first, at either level; only
    an Applied row is unapplied (measured at Line and Header Level). A row already
    unapplied is not sent again (the platform refuses a second unapply); its
    Unapplied row is looked up and recorded instead. Exit 0 when every selected
    application is unapplied and recorded; 1 when one could not be (a failed
    read or write on one row included) or nothing was recorded to unapply; 2 when
    the manifest cannot be read, the settlement is not finished, or the org
    cannot be read before any unapply.
    """
    try:
        manifest = load_manifest(args.manifest)
        unfinished = _unfinished_settlement(manifest)
    except Exception as exc:  # noqa: BLE001 - an unreadable manifest is an input error
        print(f"ERROR: unapply: {_error_message(exc)}", file=sys.stderr)
        return 2
    if unfinished:
        print(f"ERROR: unapply: manifest {manifest.run_id} {unfinished}; only a finished "
              "settlement is reversed", file=sys.stderr)
        return 2
    problem = save_problem(manifest)
    if problem:
        print(f"ERROR: unapply: {problem}", file=sys.stderr)
        return 2
    kinds = UNAPPLY_KINDS if args.only is None else (args.only,)
    if not any(_application_ids(manifest, kind) for kind in kinds):
        print(f"FAIL: {manifest.run_id} recorded no {' or '.join(kinds)} application "
              "to unapply")
        print(f"UNAPPLY: fail ({manifest.run_id})")
        return 1
    try:
        client = SfRestClient.from_alias(
            args.target_org, api_version=args.api_version, transport=args.transport
        )
        rows = {kind: {r["Id"]: r for r in lifecycle.read_applications(
            client, kind, _application_ids(manifest, kind))} for kind in kinds}
    except Exception as exc:  # noqa: BLE001 - nothing was written yet
        print(f"ERROR: unapply: {_error_message(exc)}", file=sys.stderr)
        return 2
    failures = sent = 0
    for kind in kinds:
        for row_id in _application_ids(manifest, kind):
            row = rows[kind].get(row_id)
            try:
                if row is None or row.get("Type") != "Applied":
                    raise SettlementError(
                        "unapply", f"{kind} application {row_id} is not an Applied "
                        "row the org returns", record_id=row_id)
                level = row["_level"]
                if row["_unapplied"]:
                    new_id = lifecycle.find_unapplied_row(client, kind, row_id, level)
                    note = "already unapplied"
                    if not new_id:
                        raise SettlementError(
                            "unapply", f"{kind} application {row_id} is flagged unapplied "
                            "but no Unapplied row names it (not the measured shape)",
                            record_id=row_id)
                else:
                    if kind == "payment":  # one endpoint at both levels
                        new_id = lifecycle.unapply_payment_line(client, row["PaymentId"], row_id)
                    elif level == lifecycle.LEVEL_LINE:
                        new_id = lifecycle.unapply_credit_line(client, row_id)
                    else:
                        new_id = lifecycle.unapply_credit_header(client, row_id)
                    note = "unapplied"
                    sent += 1
                if new_id not in manifest.unapplied_row_ids:
                    manifest.unapplied_row_ids.append(new_id)
                    try:
                        write_manifest(manifest)
                    except Exception as exc:
                        # Not recorded: drop it so a later row's write does not
                        # save it either; the rerun looks it up.
                        manifest.unapplied_row_ids.remove(new_id)
                        raise SettlementError(
                            "unapply", f"{note} in the org (Unapplied row {new_id}), but "
                            f"the manifest write failed ({type(exc).__name__}: {exc}); "
                            "rerun to record it", record_id=row_id) from None
            except Exception as exc:  # noqa: BLE001 - report and go on to the next row
                failures += 1
                print(f"FAIL: {kind} {row_id}: {_error_message(exc)}")
                continue
            print(f"{note.upper()}: {kind} {row_id} ({row.get('Amount')}) -> "
                  f"Unapplied row {new_id}")
    if sent:
        print(f"NOTE: {sent} application(s) unapplied; what they held is open again on "
              "the payment or credit memo, and posting the account's next invoice may "
              "apply it there (measured)")
    print(f"UNAPPLY: {'fail' if failures else 'done'} ({manifest.run_id})")
    return 1 if failures else 0


def _unfinished_settlement(manifest) -> Optional[str]:
    """Why the run's settlement is not finished, or None."""
    if manifest.error:
        return (f"records an error ({manifest.error}), so it may hold applications it "
                "never recorded")
    if manifest.reached_stage == "payment_applied":
        return None
    block = settlement_from_dict(manifest.settlement) if manifest.settlement else None
    if manifest.reached_stage == "credit_applied" and block and block.payment is None:
        return None
    return (f"reached {manifest.reached_stage or 'no stage'}, not the end of its "
            "settlement; step it on first")


def _application_ids(manifest, kind: str) -> list[str]:
    return list(manifest.payment_application_ids if kind == "payment"
                else manifest.credit_application_ids)


def _cmd_apply_rules(args: argparse.Namespace) -> int:
    """Apply an account's open payments and credits by the Billing Settings rules.

    Reads every application row on the account's payments and credit memos,
    sends the rule-based application once for the whole account, reads them
    again, lists each new row, then runs the ``cli verify`` checks on the
    invoices and payments the new rows touch. Exit 0 when the platform reports
    success with no errors and either nothing was applied or the checks passed
    with at least one balance checked; 1 when the platform reports failure or errors, a check fails,
    nothing could be checked, or it counts more applications of a kind than new
    rows of that kind were found; 2 when the account or the org cannot be read, or
    the call, its response or a later read fails.
    """
    try:
        client = SfRestClient.from_alias(
            args.target_org, api_version=args.api_version, transport=args.transport
        )
        account_id = lifecycle.resolve_account_id(client, args.account)
        before = {r["id"] for r in lifecycle.read_account_applications(client, account_id)}
    except Exception as exc:  # noqa: BLE001 - nothing was written yet
        print(f"ERROR: apply-rules: {_error_message(exc)}", file=sys.stderr)
        return 2
    try:
        result = lifecycle.apply_rules(client, account_id, args.target_date)
    except Exception as exc:  # noqa: BLE001 - exit 1 is a verdict, never an error
        print(f"ERROR: apply-rules: {_error_message(exc)}; read the account's payments "
              "and credit memos before calling again", file=sys.stderr)
        return 2
    # The platform's answer first, so it shows even if the read below fails.
    summary = result.get("rulesApplicationSummary") or {}
    rules = ", ".join(result.get("appliedRules") or []) or "none"
    _emit(f"RULES: {rules}; isSuccess {result.get('isSuccess')}; "
          f"{json.dumps(summary, sort_keys=True)}")
    if summary.get("areAllInvoicesConsidered") is False:
        _emit("WARNING: the platform did not consider every invoice "
              "(areAllInvoicesConsidered false)")
    try:
        new = [r for r in lifecycle.read_account_applications(client, account_id)
               if r["id"] not in before]
    except Exception as exc:  # noqa: BLE001 - the call already ran
        print(f"ERROR: apply-rules: the call returned (RULES line above), but its "
              f"applications could not be read: {_error_message(exc)}; read the "
              "account's payments and credit memos before calling again", file=sys.stderr)
        return 2
    for r in new:
        _emit(f"APPLIED: {r['kind']} {r['source_id']} {r['amount']} -> invoice "
              f"{r['invoice_id']} ({r['object']} {r['id']}, {r['type']})")
    label = f"account {account_id}"
    if result.get("isSuccess") is not True or result.get("errors"):
        messages = [html.unescape(str(e.get("message") or e.get("errorCode") or json.dumps(e)))
                    if isinstance(e, dict) else str(e)
                    for e in result.get("errors") or []]
        _emit(f"FAIL: the platform reported "
              f"{'failure' if result.get('isSuccess') is not True else 'errors'}: "
              f"{'; '.join(messages) or 'no error message'}")
        _emit(f"APPLY-RULES: fail ({label})")
        return 1
    # Any applied payment or credit memo writes at least one row of its kind on
    # the account, so fewer new rows than the count means one went unseen.
    unseen = []
    for kind, key in (("payment", "totalPaymentApplications"),
                      ("credit", "totalCreditMemoApplications")):
        count = summary.get(key)
        found = sum(1 for r in new if r["kind"] == kind)
        if isinstance(count, int) and found < count:
            unseen.append(f"{count} {kind} application(s) but {found} new {kind} row(s)")
    if unseen:
        _emit(f"FAIL: the response counts {' and '.join(unseen)} on the account's "
              "payments and credit memos; an application went unseen")
        _emit(f"APPLY-RULES: fail ({label})")
        return 1
    if not new:
        _emit(f"APPLY-RULES: pass ({label}: nothing applied)")
        return 0
    invoice_ids = list(dict.fromkeys(r["invoice_id"] for r in new if r["invoice_id"]))
    payment_ids = list(dict.fromkeys(r["source_id"] for r in new
                                     if r["kind"] == "payment" and r["source_id"]))
    # A row that names neither a readable invoice nor (for a payment) its
    # payment reaches no check at all.
    unchecked = [r for r in new if not r["invoice_id"]
                 and not (r["kind"] == "payment" and r["source_id"])]
    for r in unchecked:
        _emit(f"SKIP: {r['kind']} {r['source_id']} ({r['object']} {r['id']}) names no "
              "readable invoice; not checked")
    if not invoice_ids and not payment_ids:
        _emit(f"APPLY-RULES: fail ({label}: no balance was checked; the new rows name no "
              "readable invoice or payment)")
        return 1
    try:
        records = billing_verify.fetch_records(client, invoice_ids, payment_ids)
        report = billing_verify.run_checks(records)
    except Exception as exc:  # noqa: BLE001 - verify could not report
        print(f"ERROR: apply-rules verify: {_error_message(exc)} (the call applied "
              f"{len(new)} row(s), listed above)", file=sys.stderr)
        return 2
    _emit(billing_verify.render_text(report))
    skipped = report["skipped"] + len(unchecked)
    if not report["ok"] or not report["checked"]:
        reason = "a check failed" if not report["ok"] else "no balance was checked"
        _emit(f"APPLY-RULES: fail ({label}: {reason})")
        return 1
    _emit(f"APPLY-RULES: pass ({label}: {len(new)} application row(s) made; "
          f"{report['checked']} balance(s) checked, {skipped} skipped)")
    return 0


def _cmd_credit_memo(args: argparse.Namespace) -> int:
    """Generate a standalone Draft credit memo, post it, apply it to an invoice, verify.

    The memo is for the invoice's account and currency, one charge line on
    ``--product`` (default: the invoice's first Charge line's product), tax
    ignored. Exit 0 when the memo was generated, posted and applied and the
    verify checks passed with at least one balance checked; 1 when a step after
    the generate failed or a check failed or nothing was checked (the memo, if
    found, is named: it stays on the account with its balance); 2 when nothing
    was written (bad input, the invoice is not Posted, the amount is not
    between 0 and its balance, the org cannot be read), when the generate call
    failed (a lost answer may still have made the memo: look for its printed
    description before running again), or when the verify could not report.
    """
    try:
        ids = billing_verify.split_ids([args.invoice], "--invoice")
        if len(ids) != 1:
            raise billing_verify.VerifyError("--invoice takes one invoice id")
        invoice_id = ids[0]
        client = SfRestClient.from_alias(
            args.target_org, api_version=args.api_version, transport=args.transport
        )
        invoice = lifecycle.fetch_invoice_header(client, invoice_id)
        if invoice.get("Status") != "Posted":
            raise SettlementError("credit-memo", f"invoice {invoice_id} is "
                                  f"{invoice.get('Status')}, not Posted")
        currency = invoice.get("CurrencyIsoCode")
        amount = round(args.amount, lifecycle.currency_decimal_places(client, currency))
        balance = invoice.get("Balance") or 0
        if not 0 < amount <= balance:
            raise SettlementError("credit-memo", f"amount {amount} must be above 0 and at "
                                  f"most the invoice balance {balance}")
        product = args.product or lifecycle.first_invoice_product(client, invoice_id)
        if not product:
            raise SettlementError("credit-memo", "the invoice has no Charge line with a "
                                  "product; pass --product")
        account_id = invoice["BillingAccountId"]
    except Exception as exc:  # noqa: BLE001 - nothing was written yet
        print(f"ERROR: credit-memo: {_error_message(exc)}", file=sys.stderr)
        return 2
    tag = f"CM-{datetime.now(timezone.utc):%Y%m%dT%H%M%S%fZ} standalone credit"
    try:
        lifecycle.generate_credit_memo(client, account_id, product, amount, tag, currency)
    except Exception as exc:  # noqa: BLE001 - exit 1 is a verdict, never an error
        print(f"ERROR: credit-memo: generate: {_error_message(exc)}; before running again, "
              f"look on account {account_id} for a credit memo described {tag!r}",
              file=sys.stderr)
        return 2
    _emit(f"GENERATED: {tag!r} for account {account_id}, {amount} on product {product}")
    memo_id = None
    try:
        find = lambda: lifecycle.find_tagged_credit_memo(client, account_id, tag)  # noqa: E731
        memo_id = lifecycle.wait_credit_memo(client, find, "Draft")["Id"]
        _emit(f"DRAFT: credit memo {memo_id}")
        lifecycle.post_credit_memo(client, memo_id)
        lifecycle.wait_credit_memo(client, find, "Posted")
        _emit(f"POSTED: credit memo {memo_id}")
        for r in lifecycle.apply_credit_memo(client, memo_id, invoice_id, amount):
            _emit(f"APPLIED: credit memo {memo_id} -> {r.get('appliedToId')} (row {r.get('id')})")
    except Exception as exc:  # noqa: BLE001 - the memo exists; report it and stop
        where = f"credit memo {memo_id}" if memo_id else f"the memo described {tag!r}"
        _emit(f"FAIL: {_error_message(exc)}; {where} stays on the account with its balance")
        _emit(f"CREDIT-MEMO: fail (invoice {invoice_id})")
        return 1
    try:
        records = billing_verify.fetch_records(client, [invoice_id], None, [memo_id])
        report = billing_verify.run_checks(records)
    except Exception as exc:  # noqa: BLE001 - verify could not report
        print(f"ERROR: credit-memo verify: {_error_message(exc)} (credit memo {memo_id} "
              "was applied; verify it again)", file=sys.stderr)
        return 2
    _emit(billing_verify.render_text(report))
    if not report["ok"] or not report["checked"]:
        reason = "a check failed" if not report["ok"] else "no balance was checked"
        _emit(f"CREDIT-MEMO: fail (invoice {invoice_id}: {reason})")
        return 1
    _emit(f"CREDIT-MEMO: pass (credit memo {memo_id} applied to invoice {invoice_id})")
    return 0


def _cmd_write_off(args: argparse.Namespace) -> int:
    """Write off a Posted invoice's open balance, wait for the write-off memo, verify.

    The platform creates the credit memo, posts it and applies it to the invoice's
    open lines; the harness finds it by its description (the reason it sent). Exit
    0 when the invoice is written off and the ``invoice_write_off`` check passed
    with nothing failing; 1 when the write-off did not complete in time, failed, or
    a check failed or the write-off check did not run; 2 when nothing was written
    (bad input, the invoice is not Posted or has no open balance, the platform
    refused it), when the call failed with no answer (look for the printed
    description before running again), or when the verify could not report.
    """
    try:
        ids = billing_verify.split_ids([args.invoice], "--invoice")
        if len(ids) != 1:
            raise billing_verify.VerifyError("--invoice takes one invoice id")
        invoice_id = ids[0]
        client = SfRestClient.from_alias(
            args.target_org, api_version=args.api_version, transport=args.transport
        )
        invoice = lifecycle.fetch_invoice_header(client, invoice_id)
        if invoice.get("Status") != "Posted":
            raise SettlementError("write-off", f"invoice {invoice_id} is "
                                  f"{invoice.get('Status')}, not Posted")
        balance = invoice.get("Balance") or 0
        if balance <= 0:
            raise SettlementError("write-off", f"invoice {invoice_id} has balance "
                                  f"{balance}; there is nothing to write off")
        account_id = invoice["BillingAccountId"]
    except Exception as exc:  # noqa: BLE001 - nothing was written yet
        print(f"ERROR: write-off: {_error_message(exc)}", file=sys.stderr)
        return 2
    tag = f"WO-{datetime.now(timezone.utc):%Y%m%dT%H%M%S%fZ} {args.reason}"
    try:
        lifecycle.write_off_invoice(client, invoice_id, args.reason_code, tag)
    except SettlementError as exc:  # the platform answered and wrote nothing
        print(f"ERROR: write-off: {_error_message(exc)}", file=sys.stderr)
        return 2
    except Exception as exc:  # noqa: BLE001 - no answer: it may have been written off
        print(f"ERROR: write-off: {_error_message(exc)}; before running again, look on "
              f"account {account_id} for a credit memo described {tag!r}", file=sys.stderr)
        return 2
    _emit(f"REQUESTED: write-off of invoice {invoice_id} (balance {balance}), reason code "
          f"{args.reason_code!r}, described {tag!r}")
    try:
        find = lambda: lifecycle.find_tagged_credit_memo(client, account_id, tag)  # noqa: E731
        memo = lifecycle.wait_write_off(client, invoice_id, find)
    except Exception as exc:  # noqa: BLE001 - the request was accepted; report and stop
        _emit(f"FAIL: {_error_message(exc)}; look on account {account_id} for a credit "
              f"memo described {tag!r}")
        _emit(f"WRITE-OFF: fail (invoice {invoice_id})")
        return 1
    memo_id = memo["Id"]
    _emit(f"WRITTEN OFF: credit memo {memo_id} ({memo.get('TotalAmountWithTax')}) applied "
          f"to invoice {invoice_id}")
    try:
        records = billing_verify.fetch_records(client, [invoice_id], None, [memo_id])
        report = billing_verify.run_checks(records)
    except Exception as exc:  # noqa: BLE001 - verify could not report
        print(f"ERROR: write-off verify: {_error_message(exc)} (invoice {invoice_id} was "
              "written off; verify it again)", file=sys.stderr)
        return 2
    _emit(billing_verify.render_text(report))
    checked = any(r["check"] == "invoice_write_off" and r["status"] == "pass"
                  for r in report["checks"])
    if not report["ok"] or not checked:
        reason = "a check failed" if not report["ok"] else "the write-off check did not run"
        _emit(f"WRITE-OFF: fail (invoice {invoice_id}: {reason})")
        return 1
    _emit(f"WRITE-OFF: pass (invoice {invoice_id} written off by credit memo {memo_id})")
    return 0


def _refund_source(client: SfRestClient, args: argparse.Namespace) -> dict:
    """Read and check what ``cli refund`` refunds; nothing is written.

    Returns ``{kind, id, account_id, currency, balance, amount, lines}``; ``lines``
    (credit memo only) are ``(line id, amount)`` allocations in Id order.
    """
    flag = "--payment" if args.payment else "--credit-memo"
    ids = billing_verify.split_ids([args.payment or args.credit_memo], flag)
    if len(ids) != 1:
        raise billing_verify.VerifyError(f"{flag} takes one id")
    if args.payment:
        kind, obj, status_ok, account_field = "payment", "Payment", "Processed", "AccountId"
    else:
        kind, obj, status_ok, account_field = ("credit memo", "CreditMemo", "Posted",
                                               "BillingAccountId")
    row = lifecycle.fetch_with_currency(client, obj, f"Id, Status, Balance, {account_field}",
                                        ids[0])
    if row is None:
        raise SettlementError("refund", f"{kind} {ids[0]} not found or not readable")
    if row.get("Status") != status_ok:
        raise SettlementError("refund", f"{kind} {row['Id']} is {row.get('Status')}, "
                              f"not {status_ok}")
    currency = row.get("CurrencyIsoCode")
    places = lifecycle.currency_decimal_places(client, currency)
    balance = row.get("Balance") or 0
    amount = round(args.amount if args.amount is not None else balance, places)
    if not 0 < amount <= balance:
        raise SettlementError("refund", f"amount {amount} must be above 0 and at most the "
                              f"{kind} balance {balance}")
    source = {"kind": kind, "id": row["Id"], "account_id": row[account_field],
              "currency": currency, "balance": balance, "amount": amount, "lines": []}
    if kind == "credit memo":
        level, _ = lifecycle.read_application_level(client)
        if level != lifecycle.LEVEL_LINE:
            raise SettlementError("refund", "a credit memo refund is measured at Line Level "
                                  "only; this org is at Header Level")
        left = amount
        for line in lifecycle.refundable_memo_lines(client, row["Id"]):
            take = round(min(left, line["Balance"]), places)
            if take > 0:
                source["lines"].append((line["Id"], take))
                left = round(left - take, places)
        if left > 0:
            raise SettlementError("refund", f"the memo's lines hold less than {amount}")
    return source


def _cmd_refund(args: argparse.Namespace) -> int:
    """Refund a payment's or a credit memo's open balance without a gateway, verify.

    Records a Processed, External refund (Referenced to the payment, or NonReferenced
    for a credit memo) tagged ``RF-<time>`` in ``GatewayRefNumber``, applies it (the
    refund apply action on the payment; ``CreditMemoLineRefund`` rows on the memo's
    lines in Id order), then runs the verify checks. Exit 0 when it was applied and
    the payment or memo balance and the refund balance checks passed with nothing
    failing; 1 when the apply failed (the refund is named and keeps its balance) or a
    check failed or did not run; 2 when nothing was written (bad input, a refused
    create, a record not Processed or Posted, an amount not above 0 and up to the
    balance, a Header Level org for a memo), when the create had no answer (look for
    the printed tag first), or when the verify could not report.
    """
    try:
        client = SfRestClient.from_alias(
            args.target_org, api_version=args.api_version, transport=args.transport
        )
        src = _refund_source(client, args)
    except Exception as exc:  # noqa: BLE001 - nothing was written yet
        print(f"ERROR: refund: {_error_message(exc)}", file=sys.stderr)
        return 2
    kind, sid, amount = src["kind"], src["id"], src["amount"]
    tag = f"RF-{datetime.now(timezone.utc):%Y%m%dT%H%M%S%fZ}"
    try:
        refund_id = lifecycle.create_refund(
            client, src["account_id"], amount, tag, src["currency"],
            payment_id=sid if kind == "payment" else None)
    except SfApiError as exc:
        if lifecycle.is_api_refusal(exc):
            print(f"ERROR: refund: create refused: {_error_message(exc)}", file=sys.stderr)
        else:
            print(f"ERROR: refund: create: {_error_message(exc)}; before running again, "
                  f"look for a refund with GatewayRefNumber {tag!r}", file=sys.stderr)
        return 2
    except Exception as exc:  # noqa: BLE001 - no answer: it may exist
        print(f"ERROR: refund: create: {_error_message(exc)}; before running again, look "
              f"for a refund with GatewayRefNumber {tag!r}", file=sys.stderr)
        return 2
    _emit(f"REFUND: {refund_id} ({'Referenced' if kind == 'payment' else 'NonReferenced'}, "
          f"External, {amount}) tagged {tag!r}")
    try:
        if kind == "payment":
            row = lifecycle.apply_refund_to_payment(client, refund_id, sid, amount)
            _emit(f"APPLIED: refund {refund_id} -> payment {sid} ({amount}, row {row})")
        else:
            for line_id, part in src["lines"]:
                row = lifecycle.apply_refund_to_memo_line(client, refund_id, line_id, part,
                                                          src["currency"])
                _emit(f"APPLIED: refund {refund_id} -> credit memo line {line_id} "
                      f"({part}, row {row})")
    except Exception as exc:  # noqa: BLE001 - the refund exists; report it and stop
        _emit(f"FAIL: {_error_message(exc)}; refund {refund_id} keeps its open balance "
              "(apply it, or set its Status Canceled while nothing is applied)")
        _emit(f"REFUND: fail ({kind} {sid})")
        return 1
    try:
        records = billing_verify.fetch_records(
            client, [], [sid] if kind == "payment" else None,
            [sid] if kind == "credit memo" else None)
        report = billing_verify.run_checks(records)
    except Exception as exc:  # noqa: BLE001 - verify could not report
        print(f"ERROR: refund verify: {_error_message(exc)} (refund {refund_id} was "
              "applied; verify it again)", file=sys.stderr)
        return 2
    _emit(billing_verify.render_text(report))
    wanted = {("payment_balance" if kind == "payment" else "credit_memo_balance", sid),
              ("refund_balance", refund_id)}
    passed = {(r["check"], r["subject"]) for r in report["checks"] if r["status"] == "pass"}
    if not report["ok"] or not wanted <= passed:
        reason = ("a check failed" if not report["ok"]
                  else f"the {kind} or refund balance check did not run")
        _emit(f"REFUND: fail ({kind} {sid}: {reason})")
        return 1
    _emit(f"REFUND: pass ({amount} refunded from {kind} {sid} by refund {refund_id})")
    return 0


def _invoice_run_problems(run: dict, invoices: list[dict], account_id: str,
                          status: str) -> list[str]:
    """What is wrong with a finished invoice run scoped to one account, or nothing."""
    problems = []
    if run.get("Status") != "Completed":
        problems.append(f"run {run['Id']} is {run.get('Status')} "
                        f"({run.get('StatusSubtype')}), not Completed")
    for field in ("TotalBillingSchedulesFailed", "TotalInvoicesFailed"):
        if run.get(field):
            problems.append(f"{field} {run[field]}")
    if (run.get("TotalInvoicesGenerated") or 0) != len(invoices):
        problems.append(f"TotalInvoicesGenerated {run.get('TotalInvoicesGenerated')} but "
                        f"{len(invoices)} invoice(s) name the run")
    count_field = "TotalPostedInvoices" if status == "Posted" else "TotalDraftInvoices"
    if (run.get(count_field) or 0) != len(invoices):
        problems.append(f"{count_field} {run.get(count_field)} but {len(invoices)} "
                        "invoice(s) name the run")
    for inv in invoices:
        if inv.get("BillingAccountId") != account_id:
            problems.append(f"invoice {inv['Id']} is for account {inv.get('BillingAccountId')}"
                            f", outside the scope {account_id}")
        if inv.get("Status") != status:
            problems.append(f"invoice {inv['Id']} is {inv.get('Status')}, not {status}")
    return problems


def _cmd_invoice_run(args: argparse.Namespace) -> int:
    """Run an invoice scheduler now for one account's billing schedules, then verify.

    Lists what the run may pick up first and writes nothing when that is empty (a
    scheduler can't be deleted). Otherwise creates an Active, Once scheduler that
    starts now, filtered to the account, named ``TDH IR-<time>``, waits for its
    invoice batch run, lists the invoices it made and checks the run against them
    (Completed, no failures, counts match, every invoice the account's and in the
    asked status). Posted invoices then get the ``cli verify`` checks. Exit 0 when
    all passed (a run that invoiced nothing included); 1 when the run did not finish
    in time or a check failed; 2 when nothing was written (bad input, nothing to
    invoice, the create refused) or the create had no answer (look for the printed
    name before running again), or the verify could not report.
    """
    status = "Posted" if args.post else "Draft"
    target = args.target_date or date.today().isoformat()
    try:
        client = SfRestClient.from_alias(
            args.target_org, api_version=args.api_version, transport=args.transport
        )
        account_id = lifecycle.resolve_account_id(client, args.account)
        candidates = lifecycle.invoice_run_candidates(client, account_id, target)
    except Exception as exc:  # noqa: BLE001 - nothing was written yet
        print(f"ERROR: invoice-run: {_error_message(exc)}", file=sys.stderr)
        return 2
    for bs in candidates:
        _emit(f"CANDIDATE: billing schedule {bs['Id']} ({bs.get('BillingScheduleNumber')}), "
              f"next billing date {bs.get('NextBillingDate')}, period amount "
              f"{bs.get('BillingPeriodAmount')}")
    if not candidates:
        print(f"ERROR: invoice-run: account {account_id} has no billing schedule ready for "
              f"invoicing on or before {target} (period amount above 0, not on a Draft "
              "invoice); no scheduler was created", file=sys.stderr)
        return 2
    name = f"TDH IR-{datetime.now(timezone.utc):%Y%m%dT%H%M%S%fZ}"
    try:
        scheduler_id = lifecycle.start_invoice_run(client, name, account_id, target,
                                                   date.today().isoformat(), args.post)
    except SettlementError as exc:  # the platform answered and wrote nothing
        print(f"ERROR: invoice-run: {_error_message(exc)}", file=sys.stderr)
        return 2
    except Exception as exc:  # noqa: BLE001 - no answer: it may exist and run
        print(f"ERROR: invoice-run: create: {_error_message(exc)}; before running again, "
              f"look for a billing batch scheduler named {name!r}", file=sys.stderr)
        return 2
    _emit(f"SCHEDULER: {scheduler_id} {name!r} (Once, starts now, {status} invoices, "
          f"target date {target}, account {account_id})")
    label = f"account {account_id}"
    try:
        run = lifecycle.wait_invoice_run(client, scheduler_id, args.timeout)
        invoices = lifecycle.read_run_invoices(client, run["Id"])
    except Exception as exc:  # noqa: BLE001 - the scheduler exists; report and stop
        _emit(f"FAIL: {_error_message(exc)}; scheduler {scheduler_id} may still run")
        _emit(f"INVOICE-RUN: fail ({label})")
        return 1
    _emit(f"RUN: {run['Id']} {run.get('Status')}; {run.get('TotalFilteredBillingSchedules')} "
          f"billing schedule(s) picked, {run.get('TotalInvoicesGenerated')} invoice(s)")
    for inv in invoices:
        _emit(f"INVOICE: {inv['Id']} {inv.get('Status')}, {inv.get('TotalAmountWithTax')} "
              f"(balance {inv.get('Balance')})")
    problems = _invoice_run_problems(run, invoices, account_id, status)
    if problems:
        for problem in problems:
            _emit(f"FAIL: {problem}")
        _emit(f"INVOICE-RUN: fail ({label})")
        return 1
    if not invoices:
        _emit(f"INVOICE-RUN: pass ({label}: run {run['Id']} invoiced nothing)")
        return 0
    if not args.post:
        _emit(f"INVOICE-RUN: pass ({label}: {len(invoices)} Draft invoice(s) from run "
              f"{run['Id']}; Draft invoices are not balance-checked)")
        return 0
    try:
        records = billing_verify.fetch_records(client, [i["Id"] for i in invoices])
        report = billing_verify.run_checks(records)
    except Exception as exc:  # noqa: BLE001 - verify could not report
        print(f"ERROR: invoice-run verify: {_error_message(exc)} (run {run['Id']} made the "
              "invoices listed above; verify them again)", file=sys.stderr)
        return 2
    _emit(billing_verify.render_text(report))
    if not report["ok"] or not report["checked"]:
        reason = "a check failed" if not report["ok"] else "no balance was checked"
        _emit(f"INVOICE-RUN: fail ({label}: {reason})")
        return 1
    _emit(f"INVOICE-RUN: pass ({label}: {len(invoices)} Posted invoice(s) from run "
          f"{run['Id']})")
    return 0


def _cmd_payment_schedule(args: argparse.Namespace) -> int:
    """Give a Posted invoice a payment schedule, then verify it.

    When the invoice already has a Draft or Open schedule (the platform makes one at
    post when automatic creation is on), that one is reported and checked, and
    nothing is written: a second is refused. Otherwise inserts a Draft schedule for
    ``--amount`` (default: the open balance) with one Draft item due on ``--date``
    (default: the invoice's due date), tagged ``PS-<time>``. Exit 0 when the
    ``payment_schedule`` check passed; 1 when the item create failed (the schedule is
    named) or the check failed or skipped; 2 when nothing was written (bad input, the
    invoice not Posted or with no balance, an amount out of range, the create
    refused or unanswered), or the verify could not report.
    """
    tag = f"PS-{datetime.now(timezone.utc):%Y%m%dT%H%M%S%fZ}"
    schedule_id = None
    try:
        ids = billing_verify.split_ids([args.invoice], "--invoice")
        if len(ids) != 1:
            raise billing_verify.VerifyError("--invoice takes one invoice id")
        client = SfRestClient.from_alias(
            args.target_org, api_version=args.api_version, transport=args.transport
        )
        invoice = lifecycle.fetch_with_currency(
            client, "Invoice", "Id, Status, Balance, BillingAccountId, DueDate, "
            "PaymentScheduleId", ids[0])
        if invoice is None:
            raise SettlementError("payment-schedule", f"invoice {ids[0]} not found or "
                                  "not readable")
        if invoice.get("Status") != "Posted":
            raise SettlementError("payment-schedule", f"invoice {invoice['Id']} is "
                                  f"{invoice.get('Status')}, not Posted")
        existing = lifecycle.read_invoice_payment_schedules(client, invoice)
        if existing:
            schedule_id = existing[0]["Id"]
            _emit(f"EXISTING: payment schedule {schedule_id} ({existing[0].get('Status')}, "
                  f"{existing[0].get('TotalRequestedAmount')}); an invoice takes one Draft "
                  "or Open schedule, so nothing was created")
            if args.amount is not None or args.date:
                _emit("WARNING: --amount and --date apply only to a new schedule")
        else:
            currency = invoice.get("CurrencyIsoCode")
            places = lifecycle.currency_decimal_places(client, currency)
            balance = invoice.get("Balance") or 0
            amount = round(args.amount if args.amount is not None else balance, places)
            if not 0 < amount <= balance:
                raise SettlementError("payment-schedule", f"amount {amount} must be above 0 "
                                      f"and at most the invoice balance {balance}")
            due = args.date or invoice.get("DueDate") or date.today().isoformat()
    except Exception as exc:  # noqa: BLE001 - nothing was written yet
        print(f"ERROR: payment-schedule: {_error_message(exc)}", file=sys.stderr)
        return 2
    if schedule_id is None:
        try:
            schedule_id = lifecycle.create_payment_schedule(
                client, invoice["Id"], invoice["BillingAccountId"], amount, tag, currency)
        except SfApiError as exc:
            if lifecycle.is_api_refusal(exc):
                print(f"ERROR: payment-schedule: create refused: {_error_message(exc)}",
                      file=sys.stderr)
            else:
                print(f"ERROR: payment-schedule: create: {_error_message(exc)}; before "
                      f"running again, look for a payment schedule commented {tag!r}",
                      file=sys.stderr)
            return 2
        except Exception as exc:  # noqa: BLE001 - no answer: it may exist
            print(f"ERROR: payment-schedule: create: {_error_message(exc)}; before running "
                  f"again, look for a payment schedule commented {tag!r}", file=sys.stderr)
            return 2
        _emit(f"SCHEDULE: {schedule_id} (Draft, {amount}) for invoice {invoice['Id']}, "
              f"tagged {tag!r}")
        try:
            item_id = lifecycle.create_payment_schedule_item(client, schedule_id, amount,
                                                             due, tag, currency)
        except Exception as exc:  # noqa: BLE001 - the schedule exists; report it and stop
            _emit(f"FAIL: {_error_message(exc)}; payment schedule {schedule_id} has no item "
                  "(add one, or set the schedule Canceled)")
            _emit(f"PAYMENT-SCHEDULE: fail (invoice {invoice['Id']})")
            return 1
        _emit(f"ITEM: {item_id} (Draft, {amount}, target date {due})")
    try:
        records = billing_verify.fetch_records(client, [], payment_schedule_ids=[schedule_id])
        report = billing_verify.run_checks(records)
    except Exception as exc:  # noqa: BLE001 - verify could not report
        print(f"ERROR: payment-schedule verify: {_error_message(exc)} (payment schedule "
              f"{schedule_id}; verify it again)", file=sys.stderr)
        return 2
    _emit(billing_verify.render_text(report))
    passed = any(r["check"] == "payment_schedule" and r["subject"] == schedule_id
                 and r["status"] == "pass" for r in report["checks"])
    if not report["ok"] or not passed:
        reason = "a check failed" if not report["ok"] else "the schedule check did not run"
        _emit(f"PAYMENT-SCHEDULE: fail (invoice {invoice['Id']}: {reason})")
        return 1
    _emit(f"PAYMENT-SCHEDULE: pass (payment schedule {schedule_id} for invoice "
          f"{invoice['Id']})")
    return 0


def _positive_amount(value: str) -> float:
    """argparse type: a finite number above 0."""
    import math

    try:
        amount = float(value)
    except ValueError:
        amount = math.nan
    if not math.isfinite(amount) or amount <= 0:
        raise argparse.ArgumentTypeError(f"not an amount above 0: {value!r}")
    return amount


def _target_date(value: str) -> str:
    """argparse type: an ISO date (YYYY-MM-DD)."""
    from datetime import date

    try:
        return date.fromisoformat(value).isoformat()
    except ValueError:
        raise argparse.ArgumentTypeError(f"not a date (YYYY-MM-DD): {value!r}") from None


def _emit(text: str) -> None:
    """Print to stdout; a reader that closed the pipe (``| head -1``) is not an error.

    The exit code stays the one already computed. stdout is pointed at /dev/null so
    the interpreter's final flush does not raise again.
    """
    try:
        print(text)
        sys.stdout.flush()
    except BrokenPipeError:
        try:
            devnull = os.open(os.devnull, os.O_WRONLY)
            os.dup2(devnull, sys.stdout.fileno())
        except (OSError, ValueError):  # no real file descriptor (captured stdout)
            pass


def _cmd_prune(args: argparse.Namespace) -> int:
    """Delete manifest files older than a retention window (dry-run by default)."""
    retention = parse_retention(args.older_than)
    removed = prune_old_runs(retention, dry_run=not args.confirm)
    verb = "Removed" if args.confirm else "Would remove"
    print(f"{verb} {len(removed)} manifest(s) older than {args.older_than} "
          f"from {MANIFEST_DIR}:")
    for path in removed:
        print(f"  {path.name}")
    if not args.confirm and removed:
        print("\n(dry run — pass --confirm to delete)")
    return 0


def _json_usage_errors(parsers: list[argparse.ArgumentParser], as_json: bool) -> None:
    """For ``verify --json``, also print an argparse usage error as the JSON error object.

    Installed on the top-level parser (unrecognized or extra arguments) and the
    ``verify`` subparser (missing ``--target-org``, a bad choice), so every usage error of
    a ``verify`` command line that contains the exact token ``--json`` prints one
    ``{"ok": false, "error": "usage: ..."}`` object on stdout. argparse still prints
    usage and the error on stderr and exits 2; the first error exits, so there is
    never a second object. ``verify`` refuses abbreviated options, so ``--json`` is
    the only spelling that sets JSON output.
    """
    for parser in parsers:
        original = parser.error

        def error(message: str, _original=original):
            if as_json:
                _emit(json.dumps({"ok": False, "error": f"usage: {message}"}, indent=2))
            _original(message)

        parser.error = error  # type: ignore[method-assign]


# The commands that write to the org, but for ``run``, with what each one does there. The one
# --dry-run they share is added in parse_args and answered in main by _preview.
_WRITES = {
    "rate": "start the usage rating flow; it rates every usage product in the org",
    "step": "create or change records, stage by stage, from where the run stands to --to-stage",
    "quote-to-cash": "create a quote and carry it to an order and a Posted invoice (left by cleanup instructions) "
                     "deleted), a credit memo and an applied payment",
    "unapply": "unapply the payment and credit applications that the run recorded",
    "apply-rules": "apply the account's open payments and credits by the Billing Settings rules",
    "credit-memo": "create and post a credit memo and apply it to the invoice",
    "write-off": "write off the invoice's open balance",
    "refund": "create a refund of the open balance, or of --amount, and apply it",
    "invoice-run": "create an invoice scheduler that starts at once (which cannot be deleted) and "
                   "invoice the account's billing schedules",
    "payment-schedule": "create a Draft payment schedule with one item, unless the invoice has one",
}


def _preview(args: argparse.Namespace) -> int:
    """The answer to ``--dry-run`` of every command in ``_WRITES``: it calls nothing."""
    print(f"DRY RUN of {args.command}: the org was not read, nothing was checked and nothing "
          "was written.")
    print(f"Org: {args.target_org}")
    print(f"Would: {_WRITES[args.command]}")
    print("Options:")
    for name, value in vars(args).items():
        if name in {"command", "func", "dry_run", "target_org", "verbose",
                    "_target_org_given"} or value is None or value is False:
            continue
        print(f"  --{name.replace('_', '-')}" + ("" if value is True else f" {value}"))
    print("The same command without --dry-run does it.")
    return 0


def _renamed_option(tokens: list[str]) -> Optional[str]:
    """One line for a command line that still uses an option's old name, or None.

    Read here and not declared as an option: argparse would take a declared ``--org...``
    as a second name for the org.
    """
    if "--" in tokens:
        tokens = tokens[:tokens.index("--")]
    names = {token.split("=", 1)[0] for token in tokens}
    if names & {"-h", "--help"}:
        return None
    if "--org" in names:
        no_org = tokens[0] if tokens[0] in {"inspect", "report", "prune"} else None
        return ("--org is now --target-org <sf alias or username>"
                + (f"; {no_org} takes no org" if no_org else ""))
    if tokens[:1] == ["prune"] and "--yes" in names:
        return "prune --yes is now prune --confirm"
    return None


def parse_args(argv: Optional[list[str]] = None) -> argparse.Namespace:
    tokens = list(sys.argv[1:] if argv is None else argv)
    parser = argparse.ArgumentParser(
        prog="python -m scripts.txn_data_harness.cli",
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    sub = parser.add_subparsers(dest="command", required=True)

    plan = sub.add_parser("plan", help="Resolve config/discovery and print the plan.")
    add_generate_args(plan, plan_command=True)
    plan.set_defaults(func=_cmd_run, dry_run=True)

    run = sub.add_parser("run", help="Create records up to a stage (writes).")
    add_generate_args(run, run_command=True)
    run.add_argument("--dry-run", action="store_true",
                     help="Read the org and print the plan, as `plan` does; no writes.")
    run.set_defaults(func=_cmd_run)

    inspect = sub.add_parser("inspect", help="Inspect a manifest by id/path.")
    group = inspect.add_mutually_exclusive_group(required=True)
    group.add_argument("--manifest", help="Run id or manifest path.")
    group.add_argument("--latest", action="store_true", help="Inspect the newest manifest.")
    inspect.add_argument("--json", action="store_true", help="Print machine-readable JSON.")
    inspect.set_defaults(func=_cmd_inspect)

    rate = sub.add_parser(
        "rate",
        help="Kick off org-wide usage rating/billing orchestration (~15 min, one-shot).",
    )
    rate.add_argument("--target-org", action=OneOrg, required=True,
                      help="Target org: sf CLI alias or username.")
    rate.add_argument("--flow-name", default="RLM_OrchestrateUsageManagement",
                      help="Autolaunched flow API name (default: RLM_OrchestrateUsageManagement).")
    rate.set_defaults(func=_cmd_rate)

    step = sub.add_parser("step", help="Run steps from a manifest to a target stage.")
    add_connection_args(step)
    add_resume_args(step)
    step.add_argument("--manifest", required=True, help="Run id or manifest path.")
    step.add_argument("--to-stage", required=True, choices=STAGES_QUOTE,
                      help="Run remaining steps through this stage.")
    step.add_argument("--application-level", choices=["line", "header"],
                      help="--to-stage payment_applied only: set the "
                           "application level when it could not be read or was read "
                           "wrong. A value equal to the recorded level is ignored; a "
                           "different one is refused once the payment is planned, and "
                           "the flag is refused when the manifest already reached "
                           "--to-stage.")
    step.set_defaults(func=_cmd_step)

    report = sub.add_parser("report", help="Rebuild a batch report from on-disk manifests.")
    report.add_argument("base_run_id", help="Batch base run id (e.g. DEMO-...).")
    report.add_argument("--markdown", action="store_true",
                        help="Print markdown instead of JSON.")
    report.set_defaults(func=_cmd_report)

    verify = sub.add_parser(
        "verify",
        allow_abbrev=False,
        help="Read-only billing checks on invoices, payments and credit memos "
             "(exit 1 on a failed check, 2 on bad input).",
    )
    add_connection_args(verify)
    verify.add_argument("--manifest", action="append",
                        help="Run id or manifest path (repeatable); reads its "
                             "invoice_id(s) and payment_id(s) (the settlement "
                             "stage payment_applied writes payment_ids).")
    verify.add_argument("--latest", action="store_true",
                        help="Add the ids of the newest manifest only.")
    verify.add_argument("--invoice-ids", action="append",
                        help="Invoice ids, comma- or space-separated (repeatable).")
    verify.add_argument("--payment-ids", action="append",
                        help="Extra payment ids to check, such as one with no "
                             "applications (repeatable).")
    verify.add_argument("--credit-memo-ids", action="append",
                        help="Extra credit memo ids to check, such as one with no "
                             "applications (repeatable).")
    verify.add_argument("--payment-schedule-ids", action="append",
                        help="Payment schedule ids to check against their items "
                             "(repeatable).")
    verify.add_argument("--expect-level", choices=["auto", "line", "header"],
                        default="auto",
                        help="Application level to expect (default: detect from the "
                             "records).")
    verify.add_argument("--json", action="store_true", help="Print machine-readable JSON.")
    verify.set_defaults(func=_cmd_verify)
    # The top-level parser has no options but -h, so its first token is the command.
    _json_usage_errors([parser, verify], tokens[:1] == ["verify"] and "--json" in tokens)

    q2c = sub.add_parser(
        "quote-to-cash",
        help="Run a quote to an applied payment on one account, then verify the "
             "balances (writes records; exit 1 on a short stage or failed check).",
    )
    add_connection_args(q2c)
    q2c.add_argument("--config", type=Path, default=QUOTE_TO_CASH_CONFIG,
                     help="Scenario config whose scenarios target payment_applied "
                          "(default: scenarios/sales_txn_quote/20-quote-to-cash.yaml).")
    q2c.add_argument("--poll-timeout", type=int, default=180,
                     help="Async poll timeout in seconds (default: 180).")
    q2c.add_argument("-v", "--verbose", action="count", default=0,
                     help="-v for INFO, -vv for DEBUG.")
    q2c.set_defaults(func=_cmd_quote_to_cash)

    unapply = sub.add_parser(
        "unapply",
        help="Unapply a run's own payment and credit applications (Line or Header Level) "
             "(exit 1 when one could not be unapplied).",
    )
    add_connection_args(unapply)
    unapply.add_argument("--manifest", required=True, help="Run id or manifest path.")
    unapply.add_argument("--only", choices=UNAPPLY_KINDS,
                         help="Unapply only the payment's or only the credit's "
                              "applications (default: both, payment first).")
    unapply.set_defaults(func=_cmd_unapply)

    apply_rules = sub.add_parser(
        "apply-rules",
        help="Apply an account's open payments and credits by the Billing Settings "
             "rules, then verify what was applied (writes; exit 1 on a failed check).",
    )
    add_connection_args(apply_rules)
    apply_rules.add_argument("--account", required=True,
                             help="Account name, or Account Id when the name is not "
                                  "unique.")
    apply_rules.add_argument("--target-date", type=_target_date,
                             help="Consider only invoices posted on or after this date "
                                  "(YYYY-MM-DD). Without it, one measured evening's "
                                  "calls considered only invoices posted that UTC "
                                  "day.")
    apply_rules.set_defaults(func=_cmd_apply_rules)

    credit_memo = sub.add_parser(
        "credit-memo",
        help="Generate a standalone Draft credit memo for a Posted invoice's account, "
             "post it, apply it to the invoice, then verify (writes; exit 1 on a "
             "failed step or check).",
    )
    add_connection_args(credit_memo)
    credit_memo.add_argument("--invoice", required=True, help="Posted Invoice Id.")
    credit_memo.add_argument("--amount", required=True, type=_positive_amount,
                             help="Credit amount, at most the invoice balance (tax "
                                  "ignored).")
    credit_memo.add_argument("--product",
                             help="Product2 Id of the memo line (default: the invoice's "
                                  "first Charge line's product).")
    credit_memo.set_defaults(func=_cmd_credit_memo)

    write_off = sub.add_parser(
        "write-off",
        help="Write off a Posted invoice's open balance (the platform creates and applies "
             "a credit memo), then verify (writes; exit 1 on a failed step or check).",
    )
    add_connection_args(write_off)
    write_off.add_argument("--invoice", required=True, help="Posted Invoice Id.")
    write_off.add_argument("--reason-code", default="Bad Debt",
                           help="A value of the Credit Memo Reason Code picklist "
                                "(default: Bad Debt, as RLM_WriteOffInvoices sends).")
    write_off.add_argument("--reason", default="written off by the transaction data harness",
                           help="Reason text; the memo's Description is a WO-<time> tag "
                                "and this text.")
    write_off.set_defaults(func=_cmd_write_off)

    refund = sub.add_parser(
        "refund",
        help="Refund a payment's or a Posted credit memo's open balance without a payment "
             "gateway (an External refund, applied), then verify (writes; exit 1 on a "
             "failed step or check).",
    )
    add_connection_args(refund)
    source = refund.add_mutually_exclusive_group(required=True)
    source.add_argument("--payment", help="Processed Payment Id (a referenced refund).")
    source.add_argument("--credit-memo", help="Posted CreditMemo Id (an unreferenced "
                                              "refund; Line Level only).")
    refund.add_argument("--amount", type=_positive_amount,
                        help="Refund amount, at most the open balance (default: all of it).")
    refund.set_defaults(func=_cmd_refund)

    invoice_run = sub.add_parser(
        "invoice-run",
        help="Run an invoice scheduler now for one account's billing schedules (an "
             "Active, Once scheduler filtered to the account), then verify the invoices "
             "it made (writes; schedulers can't be deleted; exit 1 on a failed check).",
    )
    add_connection_args(invoice_run)
    invoice_run.add_argument("--account", required=True,
                             help="Account name, or Account Id when the name is not "
                                  "unique.")
    invoice_run.add_argument("--target-date", type=_target_date,
                             help="Invoice billing schedules whose next billing date is on "
                                  "or before this date (YYYY-MM-DD; default: today).")
    invoice_run.add_argument("--post", action="store_true",
                             help="Make Posted invoices (default: Draft).")
    invoice_run.add_argument("--timeout", type=int, default=300,
                             help="Seconds to wait for the run (default: 300).")
    invoice_run.set_defaults(func=_cmd_invoice_run)

    payment_schedule = sub.add_parser(
        "payment-schedule",
        help="Give a Posted invoice a Draft payment schedule and item (or report the one "
             "it has), then verify it (writes; exit 1 on a failed step or check).",
    )
    add_connection_args(payment_schedule)
    payment_schedule.add_argument("--invoice", required=True, help="Posted Invoice Id.")
    payment_schedule.add_argument("--amount", type=_positive_amount,
                                  help="Requested amount, at most the open balance "
                                       "(default: all of it).")
    payment_schedule.add_argument("--date", type=_target_date,
                                  help="The item's target payment processing date "
                                       "(YYYY-MM-DD; default: the invoice's due date).")
    payment_schedule.set_defaults(func=_cmd_payment_schedule)

    prune = sub.add_parser("prune", help="Delete old manifests by retention age.")
    prune.add_argument("--older-than", required=True,
                       help="Retention window, e.g. 7d / 24h / 30m.")
    prune.add_argument("--confirm", action="store_true",
                       help="Actually delete (default is a dry run).")
    prune.set_defaults(func=_cmd_prune)

    for name in _WRITES:
        sub.choices[name].add_argument(
            "--dry-run", action="store_true",
            help="Print what this command was asked to do and stop: the org is not read, "
                 "nothing is checked or written.")

    old = _renamed_option(tokens)
    if old:
        print(f"ERROR: {old}", file=sys.stderr)
        if tokens[0] == "verify" and "--json" in tokens:
            _emit(json.dumps({"ok": False, "error": f"usage: {old}"}, indent=2))
        raise SystemExit(2)
    return parser.parse_args(argv)


# command -> exit code for "the run-file folder is unusable, nothing was written": the commands
# that start NEW runs under the output root. ``run`` is absent: generate.main checks it itself
# (exit 4, like a bad config). ``step`` and ``unapply`` save back to the manifest file they were
# given, so they check that file instead (manifests.save_problem), after loading it.
_MANIFEST_WRITERS = {"quote-to-cash": 4}


def _missing_package(args: argparse.Namespace) -> Optional[str]:
    """The pip name of a package that this command needs and Python does not find."""
    needs = []
    if getattr(args, "target_org", None) and args.command != "rate":  # rate only starts sf
        needs.append(("requests", "requests"))
    if getattr(args, "config", None):
        needs.append(("yaml", "pyyaml"))
    return next((pip for module, pip in needs if importlib.util.find_spec(module) is None), None)


def main(argv: Optional[list[str]] = None) -> int:
    args = parse_args(argv)
    org = getattr(args, "target_org", None)
    if org:
        print(f"Org: {org}", file=sys.stderr)
    if args.command in _WRITES and args.dry_run:
        return _preview(args)
    missing = _missing_package(args)
    if missing:
        message = f"the Python package {missing} is missing; install it with: python -m pip install {missing}"
        print(f"ERROR: {message}", file=sys.stderr)
        if getattr(args, "json", False):
            _emit(json.dumps({"ok": False, "error": message}, indent=2))
        return 2
    # Commands that start new runs prove the folder is usable before any org call, with
    # the exit code each one already uses for "refused, nothing written". Commands that only
    # read manifests (inspect, report, verify) or never touch them (billing actions) are not
    # blocked on writability: a manifest read that cannot find the folder raises the same
    # one-line ValueError, which each command already reports through its own error path.
    refused = _MANIFEST_WRITERS.get(args.command)
    if refused is not None:
        problem = manifest_dir_problem(create=True)
        if problem:
            print(f"ERROR: {problem}", file=sys.stderr)
            return refused
    try:
        return args.func(args)
    except (ManifestReadError, SfCliError) as exc:
        print(f"ERROR: {_error_message(exc)}", file=sys.stderr)
        return 2
    except (ConfigError, DiscoveryError, LifecycleError, ValueError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1 if org else 2  # without an org nothing can fail but the input
    except (SfApiError, *_REQUEST_ERRORS) as exc:
        print(f"ERROR: {_error_message(exc)}", file=sys.stderr)
        return 1
    except OSError as exc:  # after _REQUEST_ERRORS, which are OSErrors too
        print(f"ERROR: {_error_message(exc)}", file=sys.stderr)
        if exc.filename == "sf":
            return 2
        if args.command == "run":
            _say_unsaved(exc)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
