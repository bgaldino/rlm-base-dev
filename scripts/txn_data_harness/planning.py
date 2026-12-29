"""Safe, versioned frozen plans for the transaction data harness.

Plan files contain ordinary JSON configuration and concrete row snapshots.
They never contain Python objects, credentials, or data used without replaying
the public config parser and checking the target org again.
"""

from __future__ import annotations

import hashlib
import json
import os
import random
import copy
from datetime import date
from pathlib import Path
from typing import Any

from .models import PlannedRow, ResolvedInvoiceIngestionSpec
from .runner import draw_exact_lines, draw_lines, draw_start_date

PLAN_VERSION = 2
SUPPORTED_PLAN_VERSIONS = frozenset({1, PLAN_VERSION})
MAX_PLAN_ROWS = 500
MAX_PLAN_BYTES = 10 * 1024 * 1024


class PlanError(ValueError):
    """A plan cannot safely be created, read, or replayed."""


def parse_as_of(value: str | None) -> date:
    """Return the supplied ISO date or today's UTC date."""
    if value is None:
        from datetime import datetime, timezone

        return datetime.now(timezone.utc).date()
    try:
        return date.fromisoformat(value)
    except (TypeError, ValueError) as exc:
        raise PlanError("--as-of must be an ISO date (YYYY-MM-DD)") from exc


def _row_rng(seed: int, row_key: str) -> random.Random:
    digest = hashlib.sha256(f"{seed}:{row_key}".encode("utf-8")).digest()
    return random.Random(int.from_bytes(digest[:16], "big"))


def _planned_row(
    item, *, row_key: str, seed: int, as_of: date, scenario_index: int,
    row_index: int, allocation_reason: str | None = None, pinned: bool = False,
    original_account_id: str | None = None, replacement_reason: str | None = None,
) -> PlannedRow:
    rng = _row_rng(seed, row_key)
    lines = None
    start_date = None
    if not isinstance(item, ResolvedInvoiceIngestionSpec):
        if item.spec.selection == "exact":
            lines = draw_exact_lines(item.options, rng)
        else:
            lines = draw_lines(
                item.options, rng, min_lines=item.spec.min_lines,
                max_lines=item.spec.max_lines,
            )
        start_date = draw_start_date(item.start_date_range, rng) or as_of
    return PlannedRow(
        row_key=row_key, resolved=item, lines=lines, start_date=start_date,
        scenario_index=scenario_index, row_index=row_index,
        original_account_id=original_account_id or item.account.id,
        allocation_reason=allocation_reason, pinned=pinned,
        replacement_reason=replacement_reason,
    )


def expand_rows(
    resolved: list, *, seed: int, as_of: date, allocated_rows: list | tuple = ()
) -> list[PlannedRow]:
    """Resolve all per-transaction draws before a worker can start."""
    total = sum(item.spec.count for item in resolved)
    if total > MAX_PLAN_ROWS:
        raise PlanError(
            f"expanded plan has {total} rows; hard maximum is {MAX_PLAN_ROWS}"
        )
    allocated_by_scenario: dict[int, list] = {}
    for allocation in allocated_rows:
        allocated_by_scenario.setdefault(allocation.scenario_index, []).append(allocation)
    rows: list[PlannedRow] = []
    for scenario_index, item in enumerate(resolved, start=1):
        allocated = allocated_by_scenario.get(scenario_index - 1)
        if allocated is not None:
            for choice in sorted(allocated, key=lambda row: row.row_index):
                row_index = choice.row_index
                row_key = f"scenario-{scenario_index:03d}-row-{row_index + 1:05d}"
                candidate = choice.candidate
                rows.append(_planned_row(
                    candidate.resolved, row_key=row_key, seed=seed, as_of=as_of,
                    scenario_index=scenario_index - 1, row_index=row_index,
                    allocation_reason=choice.allocation_reason,
                    pinned=choice.pinned,
                ))
            continue
        for row_index in range(item.spec.count):
            row_key = f"scenario-{scenario_index:03d}-row-{row_index + 1:05d}"
            rows.append(_planned_row(
                item, row_key=row_key, seed=seed, as_of=as_of,
                scenario_index=scenario_index - 1, row_index=row_index,
            ))
    return rows


def check_row_limit(specs: list) -> None:
    """Enforce the hard cap immediately after config expansion."""
    total = sum(spec.count for spec in specs)
    if total > MAX_PLAN_ROWS:
        raise PlanError(
            f"expanded plan has {total} rows; hard maximum is {MAX_PLAN_ROWS}"
        )


def _line_snapshot(line, option_index: int) -> dict[str, Any]:
    return {"option_index": option_index, **line.to_manifest_record()}


def _invoice_line_snapshot(line) -> dict[str, Any]:
    tax = line.tax
    tax_data = None
    if tax is not None:
        tax_data = {
            "amount": tax.amount,
            "rate": tax.rate,
            "name": tax.name,
            "code": tax.code,
            "effective_date": tax.effective_date.isoformat(),
            "transaction_number": tax.transaction_number,
            "document_number": tax.document_number,
            "exempt_amount": tax.exempt_amount,
            "description": tax.description,
        }
    return {
        "name": line.name,
        "sku": line.sku,
        "product_id": line.product.id if line.product else None,
        "quantity": line.quantity,
        "unit_price": line.unit_price,
        "charge_amount": line.charge_amount,
        "line_start_date": line.line_start_date.isoformat() if line.line_start_date else None,
        "line_end_date": line.line_end_date.isoformat() if line.line_end_date else None,
        "taxable": line.taxable,
        "description": line.description,
        "tax": tax_data,
    }


def row_snapshot(row: PlannedRow) -> dict[str, Any]:
    resolved = row.resolved
    snapshot: dict[str, Any] = {
        "row_key": row.row_key,
        "kind": resolved.spec.kind,
        "account_id": resolved.account.id,
        "account_name": resolved.account.name,
        "currency": (
            getattr(resolved.invoice_overrides, "currency", None)
            or resolved.account.currency_iso_code
            or "org-default"
            if isinstance(resolved, ResolvedInvoiceIngestionSpec)
            else (resolved.options[0].product.currency_iso_code if resolved.options else None)
        ),
        "target_stage": resolved.spec.target_stage,
        "effective_stage": resolved.effective_stage,
        "with_opportunity": bool(resolved.spec.with_opportunity),
        "opportunity_stage": getattr(resolved.spec, "opportunity_stage", None),
        "opportunity_close_date": (
            resolved.spec.opportunity_close_date.isoformat()
            if getattr(resolved.spec, "opportunity_close_date", None) else None
        ),
        "scenario_index": row.scenario_index,
        "row_index": row.row_index,
        "original_account_id": row.original_account_id or resolved.account.id,
        "allocation_reason": row.allocation_reason,
        "allocation_pinned": row.pinned,
        "settlement": (
            resolved.spec.settlement.to_dict()
            if resolved.spec.settlement is not None else None
        ),
        "start_date": row.start_date.isoformat() if row.start_date else None,
    }
    if isinstance(resolved, ResolvedInvoiceIngestionSpec):
        snapshot["invoice_lines"] = [_invoice_line_snapshot(x) for x in resolved.invoice_lines]
        for index, line in enumerate(snapshot["invoice_lines"]):
            line["line_key"] = f"{row.row_key}/line-{index + 1:04d}"
        snapshot["invoice_overrides"] = _date_values(resolved.invoice_overrides)
        snapshot["taxable_tax_treatment_id"] = resolved.taxable_tax_treatment_id
    else:
        snapshot["lines"] = [
            _line_snapshot(line, index) for index, line in enumerate(row.lines or [])
        ]
        for index, line in enumerate(snapshot["lines"]):
            line["line_key"] = f"{row.row_key}/line-{index + 1:04d}"
    return snapshot


def _date_values(value: Any) -> Any:
    if value is None:
        return None
    return {
        key: item.isoformat() if isinstance(item, date) else item
        for key, item in vars(value).items()
    }


def _json_value(value: Any) -> Any:
    """Convert only primitive config values to their JSON representation."""
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, tuple):
        return [_json_value(item) for item in value]
    if isinstance(value, list):
        return [_json_value(item) for item in value]
    if isinstance(value, dict):
        return {str(key): _json_value(item) for key, item in value.items()}
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    raise PlanError(f"config snapshot contains unsupported value type {type(value).__name__}")


def _org_identity(client) -> dict[str, str]:
    instance_url = str(getattr(client, "instance_url", "")).rstrip("/").lower()
    if not instance_url:
        raise PlanError("could not determine target org identity from sf CLI")
    try:
        records = client.query("SELECT Id FROM Organization LIMIT 1")
    except Exception as exc:  # noqa: BLE001 -- fail closed on identity lookup
        raise PlanError(f"could not read target org identity: {exc}") from exc
    if len(records) != 1 or not isinstance(records[0].get("Id"), str):
        raise PlanError("could not read target org ID from Organization")
    return {"instance_url": instance_url, "org_id": records[0]["Id"]}


def create_plan(
    *, target_org: str, client, api_version: str, specs: list, rows: list[PlannedRow],
    seed: int, as_of: date, concurrency: int, poll_timeout: int, max_retries: int,
    plan_config: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Build a JSON-only plan from parsed config and concrete choices."""
    return {
        "plan_version": PLAN_VERSION,
        "plan": _json_value(plan_config or {}),
        "seed": seed,
        "as_of": as_of.isoformat(),
        "org": {**_org_identity(client), "target_org": target_org},
        "api_version": str(api_version),
        "execution": {
            "concurrency": int(concurrency),
            "poll_timeout": int(poll_timeout),
            "max_retries": int(max_retries),
        },
        "scenarios": [_json_value(spec.source_config) for spec in specs],
        "rows": [row_snapshot(row) for row in rows],
    }


def write_plan(path: str | Path, payload: dict[str, Any]) -> Path:
    """Create a plan file without replacing existing files or tracked files."""
    target = Path(path).expanduser().resolve()
    if target.exists():
        raise PlanError(f"plan path already exists: {target}")
    if target.suffix.lower() not in {".json", ".yaml", ".yml"}:
        raise PlanError("plan path must end in .json, .yaml, or .yml")
    if target.suffix.lower() != ".json":
        raise PlanError("frozen plans are written as .json files")
    target.parent.mkdir(parents=True, exist_ok=True)
    data = json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=False) + "\n"
    if len(data.encode("utf-8")) > MAX_PLAN_BYTES:
        raise PlanError(f"plan file exceeds {MAX_PLAN_BYTES} bytes")
    try:
        fd = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            stream.write(data)
    except FileExistsError as exc:
        raise PlanError(f"plan path already exists: {target}") from exc
    return target


def read_plan(path: str | Path) -> dict[str, Any]:
    """Read a bounded JSON plan and validate its outer shape/version."""
    target = Path(path).expanduser()
    try:
        if target.stat().st_size > MAX_PLAN_BYTES:
            raise PlanError(f"plan file exceeds {MAX_PLAN_BYTES} bytes")
        payload = json.loads(target.read_text(encoding="utf-8"))
    except PlanError:
        raise
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise PlanError(f"could not read plan: {exc}") from exc
    if not isinstance(payload, dict):
        raise PlanError("plan root must be a JSON object")
    if (not isinstance(payload.get("plan_version"), int)
            or isinstance(payload.get("plan_version"), bool)
            or payload.get("plan_version") not in SUPPORTED_PLAN_VERSIONS):
        raise PlanError(
            f"unsupported plan version {payload.get('plan_version')!r}; "
            f"this harness supports version {PLAN_VERSION}"
        )
    required = {"seed", "as_of", "org", "api_version", "execution", "scenarios", "rows"}
    if not required.issubset(payload):
        raise PlanError(f"plan is missing required fields: {', '.join(sorted(required - set(payload)))}")
    version = payload["plan_version"]
    allowed = required | {"plan_version"} | ({"plan"} if version == 2 else set())
    unknown = set(payload) - allowed
    if unknown:
        raise PlanError(f"plan has unsupported field(s): {', '.join(sorted(unknown))}")
    if version == 2 and not isinstance(payload.get("plan"), dict):
        raise PlanError("version 2 plan requires a plan config object")
    if not isinstance(payload["scenarios"], list) or not payload["scenarios"]:
        raise PlanError("plan scenarios must be a non-empty list")
    if not isinstance(payload["rows"], list) or not payload["rows"]:
        raise PlanError("plan rows must be a non-empty list")
    if any(not isinstance(row, dict) for row in payload["rows"]):
        raise PlanError("plan rows must contain only objects")
    row_keys = [row.get("row_key") for row in payload["rows"]]
    if any(not isinstance(key, str) or not key for key in row_keys) or len(set(row_keys)) != len(row_keys):
        raise PlanError("plan rows must have unique non-empty row_key values")
    if version == 1:
        forbidden_scenario_fields = {"accounts", "opportunity_close_date"}
        for index, scenario in enumerate(payload["scenarios"], start=1):
            if not isinstance(scenario, dict) or forbidden_scenario_fields.intersection(scenario):
                raise PlanError(f"version 1 scenario {index} contains version 2 allocation/date fields")
        legacy_row_keys = {
            "row_key", "kind", "account_id", "target_stage", "effective_stage",
            "with_opportunity", "settlement", "start_date", "lines", "invoice_lines",
            "invoice_overrides", "taxable_tax_treatment_id",
        }
        for index, row in enumerate(payload["rows"], start=1):
            if not isinstance(row, dict) or set(row) - legacy_row_keys:
                raise PlanError(f"version 1 row {index} contains unsupported version 2 fields")
            if not {"row_key", "kind", "account_id", "target_stage", "effective_stage",
                    "with_opportunity", "settlement", "start_date"}.issubset(row):
                raise PlanError(f"version 1 row {index} is missing required legacy fields")
            if row["kind"] == "invoice_ingestion":
                if not {"invoice_lines", "invoice_overrides", "taxable_tax_treatment_id"}.issubset(row):
                    raise PlanError(f"version 1 invoice row {index} is incomplete")
            elif not isinstance(row.get("lines"), list):
                raise PlanError(f"version 1 sales row {index} is missing lines")
    if not isinstance(payload["seed"], int) or isinstance(payload["seed"], bool):
        raise PlanError("plan seed must be an integer")
    if not isinstance(payload["scenarios"], list) or not payload["scenarios"]:
        raise PlanError("plan scenarios must be a non-empty list")
    if not isinstance(payload["rows"], list) or not payload["rows"]:
        raise PlanError("plan rows must be a non-empty list")
    if len(payload["rows"]) > MAX_PLAN_ROWS:
        raise PlanError(f"plan has more than the hard maximum of {MAX_PLAN_ROWS} rows")
    try:
        date.fromisoformat(payload["as_of"])
    except (TypeError, ValueError) as exc:
        raise PlanError("plan as_of must be an ISO date") from exc
    return payload


def validate_replay(payload: dict[str, Any], *, client, api_version: str) -> None:
    """Refuse cross-org or API-version replay before any writes."""
    expected = payload.get("org")
    actual = _org_identity(client)
    if (not isinstance(expected, dict)
            or expected.get("instance_url") != actual["instance_url"]
            or expected.get("org_id") != actual["org_id"]):
        raise PlanError("plan target org identity does not match --target-org")
    if payload.get("api_version") != str(api_version):
        raise PlanError(
            f"plan API version {payload.get('api_version')!r} does not match "
            f"the requested API version {str(api_version)!r}"
        )


def compare_rows(
    payload_rows: list[dict[str, Any]], actual_rows: list[PlannedRow], *, plan_version: int = PLAN_VERSION
) -> None:
    """Fail closed if config, discovery, or concrete row choices drifted."""
    actual = [row_snapshot(row) for row in actual_rows]
    if plan_version == 1:
        if len(payload_rows) != len(actual):
            raise PlanError("plan rows no longer match current config resolution or org discovery")
        common = {
            "row_key", "kind", "account_id", "target_stage", "effective_stage",
            "with_opportunity", "settlement", "start_date",
        }
        sales_keys = common | {"lines"}
        ingestion_keys = common | {
            "invoice_lines", "invoice_overrides", "taxable_tax_treatment_id",
        }
        actual = [
            {key: current.get(key) for key in (ingestion_keys if saved.get("kind") == "invoice_ingestion" else sales_keys)}
            for saved, current in zip(payload_rows, actual)
        ]
    if payload_rows != actual:
        raise PlanError(
            "plan rows no longer match current config resolution or org discovery; "
            "create a new plan after reviewing the changed selections"
        )


def reconcile_plan_rows(
    payload_rows: list[dict[str, Any]],
    specs: list,
    resolved: list,
    candidate_pool_by_scenario: dict[int, list],
    *,
    seed: int,
    as_of: date,
    mode: str,
    locked_accounts: dict[str, str] | None = None,
    locked_reasons: dict[str, str | None] | None = None,
    started_rows: set[str] | None = None,
) -> list[PlannedRow]:
    """Rebuild saved rows, replacing only incompatible unstarted unpinned rows.

    Candidate compatibility ignores only the customer identity. Product/PBE,
    currency, ordered lines, stage, and Opportunity choices must remain equal.
    A row already present in ``locked_accounts`` keeps its manifest assignment
    even if the original candidate becomes eligible again.
    """
    if mode not in {"strict", "automatic"}:
        raise PlanError("eligibility policy must be strict or automatic")
    by_scenario: dict[int, list[dict[str, Any]]] = {}
    for saved in payload_rows:
        scenario_index = saved.get("scenario_index")
        if isinstance(scenario_index, bool) or not isinstance(scenario_index, int):
            raise PlanError("plan row scenario_index must be an integer")
        by_scenario.setdefault(scenario_index, []).append(saved)

    rebuilt: list[PlannedRow] = []
    locked_accounts = locked_accounts or {}
    locked_reasons = locked_reasons or {}
    started_rows = started_rows or set()
    replacement_groups: dict[tuple[int, str], str] = {}
    for saved in payload_rows:
        selected_id = locked_accounts.get(saved["row_key"])
        if selected_id and selected_id != saved["account_id"]:
            if saved.get("allocation_pinned"):
                raise PlanError("a started required-account pin has a replacement assignment")
            group_key = (saved["scenario_index"], saved["original_account_id"])
            prior = replacement_groups.setdefault(group_key, selected_id)
            if prior != selected_id:
                raise PlanError(
                    f"started rows for original Account {group_key[1]} have conflicting replacement assignments"
                )
    for saved in payload_rows:
        group_key = (saved["scenario_index"], saved["original_account_id"])
        replacement = replacement_groups.get(group_key)
        if replacement is not None and saved["row_key"] not in locked_accounts:
            locked_accounts[saved["row_key"]] = replacement
            locked_reasons[saved["row_key"]] = (
                "retained the prior replacement for its original account group"
            )
    for scenario_index, spec in enumerate(specs):
        saved_rows = sorted(by_scenario.get(scenario_index, []), key=lambda row: row["row_index"])
        if getattr(spec, "account_allocation", None) is None:
            base_rows = [
                _planned_row(
                    resolved[scenario_index],
                    row_key=f"scenario-{scenario_index + 1:03d}-row-{row_index + 1:05d}",
                    seed=seed, as_of=as_of, scenario_index=scenario_index,
                    row_index=row_index,
                )
                for row_index in range(spec.count)
            ]
            if len(saved_rows) != len(base_rows):
                raise PlanError(f"scenario {scenario_index + 1} row count changed")
            compare_rows(saved_rows, base_rows, plan_version=PLAN_VERSION)
            rebuilt.extend(base_rows)
            continue

        allocation = spec.account_allocation
        candidates = candidate_pool_by_scenario.get(scenario_index, [])
        by_id = {str(candidate.account.id): candidate for candidate in candidates}
        keep: list[PlannedRow] = []
        replace_rows: list[tuple[dict[str, Any], str]] = []
        proposed: list[tuple[str, str, str]] = []
        counts: dict[str, int] = {}

        def build(saved: dict[str, Any], account_id: str, candidate, *, locked: bool) -> PlannedRow:
            row_index = saved["row_index"]
            row_key = saved["row_key"]
            row = _planned_row(
                copy.deepcopy(candidate.resolved), row_key=row_key, seed=seed, as_of=as_of,
                scenario_index=scenario_index, row_index=row_index,
                allocation_reason=saved["allocation_reason"],
                pinned=saved["allocation_pinned"],
                original_account_id=saved["original_account_id"],
                replacement_reason=locked_reasons.get(row_key),
            )
            actual = row_snapshot(row)
            identity_fields = {"account_id", "account_name"}
            expected = {key: value for key, value in saved.items() if key not in identity_fields}
            got = {key: value for key, value in actual.items() if key not in identity_fields}
            if not locked and got != expected:
                raise PlanError(
                    f"account candidate {candidate.account.name!r} changes frozen product, "
                    "currency, line, Opportunity, or stage choices"
                )
            row.resolved.account = copy.deepcopy(candidate.account)
            if locked:
                row.resolved.effective_stage = saved["effective_stage"]
            return row

        for saved in saved_rows:
            row_key = saved["row_key"]
            selected_id = locked_accounts.get(row_key, saved["account_id"])
            candidate = by_id.get(str(selected_id))
            locked = row_key in started_rows
            assignment_locked = row_key in locked_accounts
            failure_reason = None
            if candidate is not None and candidate.resolved is not None and (candidate.eligible or locked):
                try:
                    row = build(saved, str(selected_id), candidate, locked=locked)
                except PlanError as exc:
                    if locked:
                        raise
                    failure_reason = str(exc)
                else:
                    keep.append(row)
                    counts[str(selected_id)] = counts.get(str(selected_id), 0) + 1
                    continue
            reason = (
                "; ".join(candidate.reasons) if candidate is not None and candidate.reasons
                else failure_reason
                if failure_reason is not None
                else "saved account is missing from the current eligible pool"
            )
            if locked or assignment_locked:
                raise PlanError(
                    f"row {row_key} keeps Account {selected_id}, but its candidate "
                    f"cannot be resolved safely: {reason}"
                )
            if saved.get("allocation_pinned"):
                raise PlanError(
                    f"saved account {selected_id} for {row_key} is no longer eligible: {reason}"
                )
            replace_rows.append((saved, reason))

        selected_accounts = set(counts)
        if any(count > allocation.per_account for count in counts.values()):
            raise PlanError(f"saved rows exceed per_account quota in scenario {scenario_index + 1}")
        for saved, reason in replace_rows:
            selected = None
            for candidate in sorted(
                (item for item in candidates if item.eligible and item.resolved is not None),
                key=lambda item: (item.account.name.casefold(), str(item.account.id)),
            ):
                account_id = str(candidate.account.id)
                if allocation.allowlist is not None and candidate.account.name.casefold() not in {
                    name.casefold() for name in allocation.allowlist
                }:
                    continue
                if account_id not in selected_accounts and len(selected_accounts) >= allocation.distinct:
                    continue
                if counts.get(account_id, 0) >= allocation.per_account:
                    continue
                try:
                    trial = build(saved, account_id, candidate, locked=False)
                except PlanError:
                    continue
                selected = trial
                selected_accounts.add(account_id)
                counts[account_id] = counts.get(account_id, 0) + 1
                break
            if selected is None:
                raise PlanError(
                    f"automatic eligibility replacement cannot preserve quotas for {saved['row_key']}"
                )
            selected.replacement_reason = (
                f"Account {saved['account_id']} became ineligible ({reason}); "
                f"reassigned to {selected.resolved.account.name}"
            )
            if mode == "strict":
                proposed.append((saved["row_key"], str(saved["account_id"]), str(selected.resolved.account.id)))
            rebuilt.append(selected)
        rebuilt.extend(keep)
        if len(counts) != allocation.distinct or any(
            count != allocation.per_account for count in counts.values()
        ):
            raise PlanError(
                f"replay assignments do not preserve distinct/per_account quotas "
                f"in scenario {scenario_index + 1}"
            )
        if len(keep) + len(replace_rows) != spec.count:
            raise PlanError(f"replay assignments do not preserve row count in scenario {scenario_index + 1}")
        if mode == "strict" and proposed:
            changes = ", ".join(f"{row_key}: {old} → {new}" for row_key, old, new in proposed)
            raise PlanError(f"strict replay is paused; proposed eligible replacements: {changes}")

    return sorted(rebuilt, key=lambda row: (row.scenario_index, row.row_index))


def plan_digest(payload: dict[str, Any]) -> str:
    """Canonical identity for a frozen plan, stable across JSON formatting."""
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()
