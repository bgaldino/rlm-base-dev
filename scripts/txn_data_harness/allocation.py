"""Deterministic account allocation for frozen multi-scenario plans."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping, Optional, Sequence

from .config import ScenarioSpec


@dataclass(frozen=True)
class AllocationCandidate:
    """One account resolved against one scenario's complete transaction shape."""

    account: Any
    resolved: Any = None
    reasons: tuple[str, ...] = ()

    @property
    def eligible(self) -> bool:
        return self.resolved is not None and not self.reasons


@dataclass(frozen=True)
class CandidateRejection:
    scenario_index: int
    account_name: str
    reason: str


@dataclass(frozen=True)
class AllocationShortfall:
    scenario_index: int
    requested: int
    allocated: int
    reason: str


@dataclass(frozen=True)
class AllocatedRow:
    scenario_index: int
    row_index: int
    candidate: AllocationCandidate
    pinned: bool
    allocation_reason: str


@dataclass(frozen=True)
class AllocationResult:
    rows: tuple[AllocatedRow, ...]
    shortfalls: tuple[AllocationShortfall, ...]
    rejections: tuple[CandidateRejection, ...]


def _name_key(name: str) -> str:
    return name.strip().casefold()


def allocate_scenarios(
    specs: Sequence[ScenarioSpec],
    candidate_pool_by_scenario: Mapping[int, Sequence[AllocationCandidate]],
) -> AllocationResult:
    """Allocate each scenario's fixed quota without hiding candidate failures.

    Candidate pools must already be resolved by the regular handler path. This
    function only chooses accounts, preserving required-account order and then
    filling remaining distinct slots by stable account name / ID order.
    """
    rows: list[AllocatedRow] = []
    shortfalls: list[AllocationShortfall] = []
    rejections: list[CandidateRejection] = []
    for scenario_index, spec in enumerate(specs):
        allocation = getattr(spec, "account_allocation", None)
        if allocation is None:
            continue
        pool = list(candidate_pool_by_scenario.get(scenario_index, ()))
        by_id: dict[str, AllocationCandidate] = {}
        by_name: dict[str, list[AllocationCandidate]] = {}
        for candidate in pool:
            raw_id = getattr(candidate.account, "id", None)
            raw_name = getattr(candidate.account, "name", None)
            if not isinstance(raw_id, str) or not raw_id.strip() or not isinstance(raw_name, str) or not raw_name.strip():
                account_name = raw_name if isinstance(raw_name, str) and raw_name else "<unknown>"
                rejections.append(CandidateRejection(scenario_index, account_name or "<unknown>", "candidate is missing account ID or name"))
                continue
            account_id, account_name = raw_id.strip(), raw_name.strip()
            if allocation.allowlist is not None and _name_key(account_name) not in {
                _name_key(name) for name in allocation.allowlist
            }:
                rejections.append(CandidateRejection(scenario_index, account_name, "account is outside the configured allowlist"))
                continue
            if account_id in by_id:
                rejections.append(CandidateRejection(scenario_index, account_name, "duplicate account ID in candidate pool"))
                continue
            by_id[account_id] = candidate
            by_name.setdefault(_name_key(account_name), []).append(candidate)
            if not candidate.eligible:
                reason = "; ".join(candidate.reasons) or "candidate did not resolve"
                rejections.append(CandidateRejection(scenario_index, account_name, reason))

        selected: list[tuple[AllocationCandidate, bool, str]] = []
        used_ids: set[str] = set()
        for required_name in allocation.include_required:
            matches = by_name.get(_name_key(required_name), [])
            eligible_matches = [candidate for candidate in matches if candidate.eligible]
            if len(matches) > 1:
                reason = f"required account name {required_name!r} is ambiguous"
                shortfalls.append(AllocationShortfall(scenario_index, spec.count, len(selected) * allocation.per_account, reason))
                break
            if not eligible_matches:
                rejected = next((r.reason for r in rejections if r.scenario_index == scenario_index and _name_key(r.account_name) == _name_key(required_name)), "account was not found in the existing candidate pool")
                shortfalls.append(AllocationShortfall(scenario_index, spec.count, len(selected) * allocation.per_account, f"required account {required_name!r} is ineligible: {rejected}"))
                break
            candidate = eligible_matches[0]
            account_id = str(candidate.account.id)
            if account_id in used_ids:
                shortfalls.append(AllocationShortfall(scenario_index, spec.count, len(selected) * allocation.per_account, f"required account {required_name!r} duplicates an earlier account"))
                break
            selected.append((candidate, True, "required account pin"))
            used_ids.add(account_id)

        if shortfalls and shortfalls[-1].scenario_index == scenario_index:
            continue

        ambiguous_names = {name for name, matches in by_name.items() if len(matches) > 1}
        for name in ambiguous_names:
            for candidate in by_name[name]:
                rejections.append(CandidateRejection(scenario_index, candidate.account.name, "account name is ambiguous"))
        eligible = sorted(
            (candidate for candidate in by_id.values()
             if candidate.eligible
             and str(candidate.account.id) not in used_ids
             and _name_key(candidate.account.name) not in ambiguous_names),
            key=lambda candidate: (_name_key(candidate.account.name), str(candidate.account.id)),
        )
        needed = allocation.distinct - len(selected)
        selected.extend((candidate, False, "deterministic eligible account allocation") for candidate in eligible[:needed])
        if len(selected) < allocation.distinct:
            reason = f"only {len(selected)} of {allocation.distinct} distinct eligible accounts are available"
            shortfalls.append(AllocationShortfall(scenario_index, spec.count, len(selected) * allocation.per_account, reason))
            continue

        row_index = 0
        for candidate, pinned, reason in selected:
            for _ in range(allocation.per_account):
                rows.append(AllocatedRow(scenario_index, row_index, candidate, pinned, reason))
                row_index += 1
    return AllocationResult(tuple(rows), tuple(shortfalls), tuple(rejections))


def resolve_candidate_pools(
    client: Any,
    ctx: Any,
    specs: Sequence[ScenarioSpec],
    handler_resolver: Any,
    *,
    accounts: Optional[Sequence[Any]] = None,
) -> tuple[dict[int, list[AllocationCandidate]], list[CandidateRejection]]:
    """Resolve each existing account against every pooled scenario.

    ``handler_resolver`` is called as ``handler_resolver(spec_for_account, account)``
    and must use the regular kind-specific resolver with the preloaded account.
    Only config and discovery
    failures become candidate rejection reasons; transport/API failures escape.
    """
    from dataclasses import replace

    from .config import ConfigError
    from .discovery import DiscoveryError, discover_any_accounts, resolve_opportunity_stage

    needs_pool = any(getattr(spec, "account_allocation", None) is not None for spec in specs)
    full_pool = list(accounts) if accounts is not None else None
    pool_cache: dict[Optional[tuple[str, ...]], list[Any]] = {}
    if needs_pool and full_pool is not None:
        pool_cache[None] = full_pool

    pools: dict[int, list[AllocationCandidate]] = {}
    rejections: list[CandidateRejection] = []
    for scenario_index, spec in enumerate(specs):
        allocation = getattr(spec, "account_allocation", None)
        if allocation is None:
            continue
        cache_key = tuple(_name_key(name) for name in allocation.allowlist) if allocation.allowlist is not None else None
        if cache_key not in pool_cache:
            if full_pool is not None:
                allowed_names = {_name_key(name) for name in allocation.allowlist} if allocation.allowlist else None
                pool_cache[cache_key] = [
                    account for account in full_pool
                    if allowed_names is None or _name_key(account.name) in allowed_names
                ]
            else:
                pool_cache[cache_key] = discover_any_accounts(
                    client, limit=None,
                    account_names=list(allocation.allowlist) if allocation.allowlist is not None else None,
                )
        pool_accounts = pool_cache[cache_key]
        names: dict[str, list[Any]] = {}
        for pool_account in pool_accounts:
            pool_name = getattr(pool_account, "name", None)
            if isinstance(pool_name, str) and pool_name.strip():
                names.setdefault(_name_key(pool_name), []).append(pool_account)
        allow_names = (
            {_name_key(name) for name in allocation.allowlist}
            if allocation.allowlist is not None else None
        )
        scenario_pool: list[AllocationCandidate] = []
        opportunity_stage_error = None
        opportunity_stage_value = getattr(spec, "opportunity_stage", None)
        if spec.kind == "sales_txn_quote" and (
            spec.opportunity_stage is not None
            or spec.with_opportunity or spec.target_stage == "opportunity_created"
        ):
            try:
                opportunity_stage_value = resolve_opportunity_stage(client, spec.opportunity_stage)
                if opportunity_stage_value is None:
                    opportunity_stage_error = "no active open Opportunity stage is available"
            except DiscoveryError as exc:
                opportunity_stage_error = str(exc)
        for account in pool_accounts:
            name = getattr(account, "name", None)
            account_id = getattr(account, "id", None)
            label = name.strip() if isinstance(name, str) and name.strip() else "<unknown>"
            if not isinstance(name, str) or not name.strip() or not isinstance(account_id, str) or not account_id.strip():
                rejections.append(CandidateRejection(scenario_index, label, "candidate is missing account ID or name"))
                continue
            normalized_name = _name_key(name)
            if allow_names is not None and normalized_name not in allow_names:
                continue
            if len(names.get(normalized_name, [])) > 1:
                reason = "account name is ambiguous; name-based resolution is unsafe"
                scenario_pool.append(AllocationCandidate(account, None, (reason,)))
                rejections.append(CandidateRejection(scenario_index, name, reason))
                continue
            if opportunity_stage_error:
                scenario_pool.append(AllocationCandidate(account, None, (opportunity_stage_error,)))
                rejections.append(CandidateRejection(scenario_index, name, opportunity_stage_error))
                continue
            if spec.kind == "invoice_ingestion":
                missing = []
                if not getattr(account, "bill_to_contact_id", None):
                    missing.append("a bill-to contact")
                for field_name, label_text in (
                    ("billing_address", "complete billing address"),
                    ("shipping_address", "complete shipping address"),
                ):
                    address = getattr(account, field_name, None)
                    if not address or not getattr(address, "is_complete", False):
                        missing.append(label_text)
                if missing:
                    reason = "invoice ingestion requires " + ", ".join(missing)
                    scenario_pool.append(AllocationCandidate(account, None, (reason,)))
                    rejections.append(CandidateRejection(scenario_index, name, reason))
                    continue
            try:
                overrides = {"account": name}
                if hasattr(spec, "opportunity_stage"):
                    overrides["opportunity_stage"] = opportunity_stage_value
                candidate_spec = replace(spec, **overrides)
                resolved = handler_resolver(candidate_spec, account)
                reasons: list[str] = []
                resolved_account_id = getattr(getattr(resolved, "account", None), "id", None)
                if resolved_account_id != account_id:
                    reasons.append("resolved Account ID differs from the selected existing account")
                effective_stage = getattr(resolved, "effective_stage", spec.target_stage)
                if effective_stage != spec.target_stage:
                    reasons.append(
                        f"requested stage {spec.target_stage!r} is capped to {effective_stage!r}"
                    )
                resolved_account = getattr(resolved, "account", account)
                scenario_pool.append(AllocationCandidate(resolved_account, resolved, tuple(reasons)))
                for reason in reasons:
                    rejections.append(CandidateRejection(scenario_index, name, reason))
            except (ConfigError, DiscoveryError) as exc:
                reason = str(exc)
                scenario_pool.append(AllocationCandidate(account, None, (reason,)))
                rejections.append(CandidateRejection(scenario_index, name, reason))
        for required_name in allocation.include_required:
            if _name_key(required_name) not in names:
                rejections.append(CandidateRejection(scenario_index, required_name, "required account was not found in existing accounts"))
        pools[scenario_index] = scenario_pool
    return pools, rejections


def validate_plan_structure(
    payload: Mapping[str, Any],
    specs: Sequence[ScenarioSpec],
    candidate_pool_by_scenario: Mapping[int, Sequence[AllocationCandidate]],
    *,
    eligibility_mode: Optional[str] = None,
) -> None:
    """Validate frozen row indexes and account quotas before replay assignment.

    The stored plan is untrusted input. This verifies its structural invariants
    before saved accounts or line choices are used to force a replay.
    """
    from .planning import PlanError

    rows = payload.get("rows") if isinstance(payload, Mapping) else None
    if not isinstance(rows, list):
        raise PlanError("plan rows must be a list")
    expected_total = sum(spec.count for spec in specs)
    if len(rows) != expected_total:
        raise PlanError(f"plan has {len(rows)} rows, but parsed scenarios require {expected_total}")
    scenario_count = len(specs)
    plan_settings = payload.get("plan", {}) if isinstance(payload, Mapping) else {}
    eligibility_mode = eligibility_mode or (
        plan_settings.get("on_eligibility_change", "strict")
        if isinstance(plan_settings, Mapping) else "strict"
    )
    if eligibility_mode not in {"strict", "automatic"}:
        raise PlanError("eligibility mode must be 'strict' or 'automatic'")
    seen: set[tuple[int, int]] = set()
    normalized: list[tuple[int, int, Mapping[str, Any]]] = []
    for row in rows:
        if not isinstance(row, dict):
            raise PlanError("plan row must be an object")
        scenario_index, row_index = row.get("scenario_index"), row.get("row_index")
        if (isinstance(scenario_index, bool) or not isinstance(scenario_index, int)
                or scenario_index < 0 or scenario_index >= scenario_count):
            raise PlanError("plan row has an invalid scenario_index")
        if (isinstance(row_index, bool) or not isinstance(row_index, int)
                or row_index < 0 or row_index >= specs[scenario_index].count):
            raise PlanError("plan row has an invalid row_index")
        slot = (scenario_index, row_index)
        if slot in seen:
            raise PlanError("plan has duplicate scenario/row indexes")
        seen.add(slot)
        expected_key = f"scenario-{scenario_index + 1:03d}-row-{row_index + 1:05d}"
        if row.get("row_key") != expected_key:
            raise PlanError(f"plan row key does not match index {expected_key}")
        if row.get("kind") != specs[scenario_index].kind:
            raise PlanError(f"plan row {expected_key} has a different scenario kind")
        normalized.append((scenario_index, row_index, row))
    expected_slots = {
        (scenario_index, row_index)
        for scenario_index, spec in enumerate(specs)
        for row_index in range(spec.count)
    }
    if seen != expected_slots:
        raise PlanError("plan row indexes are missing required scenario slots")
    if [(scenario_index, row_index) for scenario_index, row_index, _ in normalized] != sorted(expected_slots):
        raise PlanError("plan rows are not in scenario/row order")

    for scenario_index, spec in enumerate(specs):
        allocation = getattr(spec, "account_allocation", None)
        scenario_rows = [row for index, _, row in normalized if index == scenario_index]
        if allocation is None:
            continue
        candidates = list(candidate_pool_by_scenario.get(scenario_index, ()))
        eligible_by_id = {
            str(candidate.account.id): candidate
            for candidate in candidates
            if candidate.eligible and isinstance(getattr(candidate.account, "id", None), str)
        }
        by_name: dict[str, list[AllocationCandidate]] = {}
        for candidate in candidates:
            if candidate.eligible and isinstance(getattr(candidate.account, "name", None), str):
                by_name.setdefault(_name_key(candidate.account.name), []).append(candidate)
        for required_name in allocation.include_required:
            matches = by_name.get(_name_key(required_name), [])
            if len(matches) != 1:
                raise PlanError(f"required account {required_name!r} is missing or ambiguous in the current candidate pool")
        account_ids: list[str] = []
        for row in scenario_rows:
            account_id = row.get("account_id")
            original_id = row.get("original_account_id")
            if not isinstance(account_id, str) or not account_id:
                raise PlanError("pooled plan row is missing account_id")
            if not isinstance(original_id, str) or original_id != account_id:
                raise PlanError("initial pooled plan row has a different original_account_id")
            pinned = row.get("allocation_pinned")
            if not isinstance(pinned, bool):
                raise PlanError("pooled plan row allocation_pinned must be boolean")
            candidate = eligible_by_id.get(account_id)
            saved_name = row.get("account_name")
            if candidate is None:
                if pinned:
                    raise PlanError(f"saved account {account_id} is not an eligible candidate")
                if allocation.allowlist is not None and (
                    not isinstance(saved_name, str)
                    or _name_key(saved_name) not in {_name_key(name) for name in allocation.allowlist}
                ):
                    raise PlanError("saved account is outside the configured allowlist")
            elif allocation.allowlist is not None and _name_key(candidate.account.name) not in {
                _name_key(name) for name in allocation.allowlist
            }:
                raise PlanError(f"saved account {candidate.account.name!r} is outside the configured allowlist")
            elif not candidate.eligible and pinned:
                raise PlanError(f"saved account {account_id} is not eligible for its requested scenario")
            if isinstance(saved_name, str) and candidate is not None and _name_key(saved_name) != _name_key(candidate.account.name):
                raise PlanError(f"saved account ID {account_id} now resolves to a different account name")
            account_ids.append(account_id)
        counts: dict[str, int] = {}
        for account_id in account_ids:
            counts[account_id] = counts.get(account_id, 0) + 1
        if len(counts) != allocation.distinct or any(count != allocation.per_account for count in counts.values()):
            raise PlanError(
                f"scenario {scenario_index + 1} account quotas do not match distinct={allocation.distinct}, per_account={allocation.per_account}"
            )
        required_ids = [by_name[_name_key(name)][0].account.id for name in allocation.include_required]
        for required_index, account_id in enumerate(required_ids):
            start = required_index * allocation.per_account
            end = start + allocation.per_account
            group = scenario_rows[start:end]
            if len(group) != allocation.per_account or any(
                row.get("account_id") != account_id or row.get("allocation_pinned") is not True
                for row in group
            ):
                raise PlanError(f"required account {allocation.include_required[required_index]!r} is not pinned in its declared row slots")
        pinned_ids = {account_id for account_id, count in counts.items() if account_id in required_ids}
        for row, account_id in zip(scenario_rows, account_ids):
            if row.get("allocation_pinned") != (account_id in pinned_ids):
                raise PlanError("plan has an undeclared or missing pinned account row")
