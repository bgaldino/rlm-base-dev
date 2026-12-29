"""Continue one no-BillingAccount sales manifest in a confirmed scratch org.

The normal harness deliberately caps sales scenarios before activation when an
Account has no BillingAccount row. This diagnostic is an explicit, temporary
stage-policy override for one existing manifest and one of three transitions.
It delegates execution, checkpointing, and read-back polling to ``cli step``.
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
import subprocess
import sys
from pathlib import Path
from typing import Optional

from . import cli
from .auth import SfRestClient
from .manifests import load_manifest

_PREVIOUS_STAGE = {
    "order_activated": "order_draft",
    "invoice_draft": "order_activated",
    "invoice_posted": "invoice_draft",
}
_SALES_KINDS = {"sales_txn_quote", "sales_txn_order"}


def _json_result(command: list[str]) -> Optional[dict]:
    """Return a CLI JSON result without printing possible auth fields."""
    try:
        proc = subprocess.run(
            command,
            capture_output=True,
            text=True,
            check=False,
        )
    except OSError as exc:
        print(f"ERROR: could not run sf CLI: {exc}", file=sys.stderr)
        return None
    if proc.returncode:
        print("ERROR: sf CLI could not confirm the target org", file=sys.stderr)
        return None
    try:
        result = json.loads(proc.stdout).get("result")
    except (json.JSONDecodeError, AttributeError):
        print("ERROR: sf CLI returned invalid JSON", file=sys.stderr)
        return None
    return result if isinstance(result, dict) else None


def _confirmed_scratch(target_org: str) -> Optional[tuple[str, str]]:
    """Match display/list identity and the Dev Hub ActiveScratchOrg record."""
    display = _json_result([
        "sf", "org", "display", "--target-org", target_org, "--json",
    ])
    listing = _json_result([
        "sf", "org", "list", "--all", "--skip-connection-status", "--json",
    ])
    if not display or not listing:
        print("ERROR: could not verify scratch-org identity", file=sys.stderr)
        return None
    org_id = display.get("id") or display.get("orgId")
    scratch_orgs = listing.get("scratchOrgs")
    if not org_id or not isinstance(scratch_orgs, list):
        print("ERROR: sf CLI did not return the expected scratch-org list", file=sys.stderr)
        return None
    now = datetime.now(timezone.utc)
    for entry in scratch_orgs:
        if not isinstance(entry, dict) or entry.get("orgId") != org_id:
            continue
        status = str(entry.get("status") or "").lower()
        expiration = entry.get("expirationDate")
        try:
            expires_at = datetime.fromisoformat(str(expiration).replace("Z", "+00:00"))
        except (TypeError, ValueError):
            break
        if expires_at.tzinfo is None:
            expires_at = expires_at.replace(tzinfo=timezone.utc)
        dev_hub_username = entry.get("devHubUsername")
        if status == "active" and expires_at > now and dev_hub_username:
            active = _json_result([
                "sf", "data", "query", "--target-org", str(dev_hub_username),
                "--query",
                "SELECT ScratchOrg, ExpirationDate FROM ActiveScratchOrg "
                f"WHERE ScratchOrg = '{str(org_id)[:15]}'",
                "--json",
            ])
            records = active.get("records") if active else None
            if isinstance(records, list) and len(records) == 1:
                row = records[0]
                try:
                    active_expires = datetime.fromisoformat(
                        str(row.get("ExpirationDate")).replace("Z", "+00:00")
                    )
                except (TypeError, ValueError):
                    break
                if active_expires.tzinfo is None:
                    active_expires = active_expires.replace(tzinfo=timezone.utc)
                if row.get("ScratchOrg") == str(org_id)[:15] and active_expires > now:
                    return str(org_id), str(dev_hub_username)
        break
    print("ERROR: target is not registered as an active, unexpired scratch org", file=sys.stderr)
    return None


def _preflight_transition(client, manifest, account, to_stage: str) -> None:
    """Read back the prior stage's records and require ownership by this run."""
    order_rows = client.query(
        "SELECT Id, AccountId, Status FROM Order "
        f"WHERE Id = '{manifest.order_id}' LIMIT 1"
    )
    if len(order_rows) != 1 or order_rows[0].get("AccountId") != manifest.account_id:
        raise ValueError("Order is missing or belongs to a different Account")
    expected_order_status = "Draft" if to_stage == "order_activated" else "Activated"
    if order_rows[0].get("Status") != expected_order_status:
        raise ValueError(
            f"Order status must be {expected_order_status} before {to_stage}"
        )
    if to_stage == "order_activated":
        return
    if not manifest.billing_schedule_ids:
        raise ValueError("manifest has no BillingSchedule ids from activation")
    ids = ", ".join(f"'{value}'" for value in manifest.billing_schedule_ids)
    schedules = client.query(
        "SELECT Id, ReferenceEntityId, Status FROM BillingSchedule "
        f"WHERE Id IN ({ids})"
    )
    if (
        {row.get("Id") for row in schedules} != set(manifest.billing_schedule_ids)
        or any(row.get("ReferenceEntityId") != manifest.order_id for row in schedules)
        or any(row.get("Status") not in {"ReadyForInvoicing", "CompletelyBilled"}
               for row in schedules)
    ):
        raise ValueError("manifest schedules are missing, not owned by this Order, or not ready")
    if manifest.asset_poll_status != "converged":
        raise ValueError("manifest asset poll did not converge")
    if to_stage == "invoice_posted":
        invoice_rows = client.query(
            "SELECT Id, Status FROM Invoice "
            f"WHERE Id = '{manifest.invoice_id}' LIMIT 1"
        ) if manifest.invoice_id else []
        if len(invoice_rows) != 1 or invoice_rows[0].get("Status") != "Draft":
            raise ValueError("manifest Draft invoice is missing or not Draft")
        lines = client.query(
            "SELECT Id, InvoiceId, BillingScheduleId FROM InvoiceLine "
            f"WHERE InvoiceId = '{manifest.invoice_id}'"
        )
        if not lines or any(
            row.get("BillingScheduleId") not in set(manifest.billing_schedule_ids)
            for row in lines
        ):
            raise ValueError("Draft invoice lines do not link to this Order's schedules")


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description=(
            "Continue one no-BillingAccount sales manifest in a scratch org. "
            "Run cli plan first, then create the order_draft manifest normally."
        )
    )
    parser.add_argument("--target-org", required=True, help="sf alias or username")
    parser.add_argument("--manifest", required=True, help="Exact order_draft manifest path")
    parser.add_argument(
        "--to-stage", required=True, choices=sorted(_PREVIOUS_STAGE),
        help="One explicit transition: order_activated, invoice_draft, or invoice_posted",
    )
    parser.add_argument("--poll-timeout", type=int, default=300)
    args = parser.parse_args(argv)

    manifest_path = Path(args.manifest)
    if not manifest_path.is_file():
        parser.error(f"manifest does not exist: {manifest_path}")
    scratch_identity = _confirmed_scratch(args.target_org)
    if not scratch_identity:
        return 2
    scratch_org_id, _dev_hub_username = scratch_identity

    manifest = load_manifest(str(manifest_path))
    expected_stage = _PREVIOUS_STAGE[args.to_stage]
    if manifest.kind not in _SALES_KINDS:
        parser.error("only sales_txn_quote and sales_txn_order manifests are supported")
    if manifest.reached_stage != expected_stage or not manifest.order_id:
        parser.error(
            f"manifest must have order_id and reached_stage={expected_stage!r} "
            f"for transition to {args.to_stage!r}"
        )
    if not manifest.account_id:
        parser.error("manifest must identify its Account by id")

    try:
        client = SfRestClient.from_alias(args.target_org)
        org_rows = client.query("SELECT Id FROM Organization LIMIT 1")
        if len(org_rows) != 1 or org_rows[0].get("Id") != scratch_org_id:
            print("ERROR: Organization id did not match the verified scratch org", file=sys.stderr)
            return 2
        from .discovery import resolve_account
        account = resolve_account(client, manifest.account_name or manifest.account_id,
                                  account_id=manifest.account_id)
        if account.is_billing_ready:
            print("ERROR: target Account has a BillingAccount row", file=sys.stderr)
            return 2
        _preflight_transition(client, manifest, account, args.to_stage)
    except Exception as exc:  # noqa: BLE001 - fail closed before any write
        print(f"ERROR: diagnostic preflight failed: {exc}", file=sys.stderr)
        return 2

    def allow_one_transition(target_stage, resolved_account, current_manifest, step_client):
        if (
            target_stage != args.to_stage
            or current_manifest.run_id != manifest.run_id
            or current_manifest.order_id != manifest.order_id
            or current_manifest.account_id != manifest.account_id
            or current_manifest.quote_id != manifest.quote_id
            or current_manifest.reached_stage != expected_stage
            or resolved_account.id != manifest.account_id
            or resolved_account.is_billing_ready
            or step_client.alias != args.target_org
        ):
            raise ValueError("diagnostic stage policy refused the transition")
        org_rows = step_client.query("SELECT Id FROM Organization LIMIT 1")
        if len(org_rows) != 1 or org_rows[0].get("Id") != scratch_org_id:
            raise ValueError("diagnostic org identity changed after preflight")
        return target_stage

    parsed = cli.parse_args([
        "step", "--target-org", args.target_org,
        "--manifest", str(manifest_path), "--to-stage", args.to_stage,
        "--poll-timeout", str(args.poll_timeout),
    ])
    return cli._cmd_step(parsed, stage_policy=allow_one_transition)


if __name__ == "__main__":
    raise SystemExit(main())
