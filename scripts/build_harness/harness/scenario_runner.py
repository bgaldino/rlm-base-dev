from __future__ import annotations

import json
import subprocess
import time
import uuid
from contextlib import suppress
from pathlib import Path
from typing import Any, Dict, List, Optional

from scripts.build_harness.harness.config import (
    Step,
    alias_for_scenario,
    cleanup_scenario_project_root,
    compose_flags,
    evaluate_when,
    prepare_scenario_project_root,
)
from scripts.build_harness.harness.execution import probe_org, run_command, sf_alias_for, verify_project_flags
from scripts.build_harness.harness.io import append_jsonl, load_json, now_utc, write_json
from scripts.build_harness.harness.provenance import write_build_provenance
from tasks import flag_rules


_PREFLIGHT_RETRY_LIMIT = 2
# The verdicts a stamp receipt may hold; any other ``read_back`` makes the receipt unreadable.
_STAMP_VERDICTS = frozenset({"match", "mismatch", "unverified", "failed"})


def _start_dirty(root: Path) -> Optional[bool]:
    """Whether the tree had changes at run start, by the build stamp's own rule.

    Build output (``unpackaged/post_ux/``) never counts. ``None`` when git cannot say.
    """
    from scripts.build_stamp.collect import dirty_paths

    try:
        result = subprocess.run(
            ["git", "-C", str(root), "status", "--porcelain", "-z"],
            capture_output=True, text=True, timeout=30,
        )
    except (OSError, subprocess.SubprocessError, ValueError):  # ValueError: undecodable output
        return None
    if result.returncode != 0:
        return None
    try:
        return bool(dirty_paths(result.stdout))
    except Exception:  # noqa: BLE001 - optional stamping never stops a build (e.g. undecodable names)
        return None


def build_stamp_env(run_dir: Path, scenario_id: str) -> Dict[str, str]:
    """The run context the build stamp records (read by ``scripts.build_stamp``).

    Start state comes only from the run manifest. Missing start_dirty means unknown.
    """
    manifest_path = run_dir / "run_manifest.json"
    manifest: Dict[str, Any] = {}
    if manifest_path.exists():
        try:
            loaded = load_json(manifest_path)
            if isinstance(loaded, dict):
                manifest = loaded
        except (OSError, ValueError):
            pass
    env = {
        "RLM_BUILD_RUN_ID": run_dir.name,
        "RLM_BUILD_SCENARIO": scenario_id,
    }
    # Empty, not absent: a start value exported in the parent environment is not this run's.
    env["RLM_BUILD_STARTED_AT"] = str(manifest["started_at"]) if manifest.get("started_at") else ""
    env["RLM_BUILD_START_COMMIT"] = str(manifest["git_sha"]) if manifest.get("git_sha") else ""
    if "start_dirty" in manifest:
        env["RLM_BUILD_START_DIRTY"] = "true" if manifest["start_dirty"] else "false"
    else:
        env["RLM_BUILD_START_DIRTY"] = ""
    return env


def _read_step_rows(step_results_path: Path) -> List[Dict[str, Any]]:
    """Rows of the step log, skipping lines that are unparsable or not objects.

    A last line cut off when the harness was killed mid-append, or bytes that are not
    UTF-8, must not make the preflight failure path raise or hide a spent retry budget.
    """
    try:
        text = step_results_path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return []
    rows: List[Dict[str, Any]] = []
    for line in text.splitlines():
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if isinstance(row, dict):
            rows.append(row)
    return rows


def _is_flags_row(row: Dict[str, Any]) -> bool:
    return row.get("phase") == "preflight" and row.get("target_name") == "project_root_flags"


def _trailing_transient_preflight_failures(step_results_path: Path) -> int:
    """Consecutive transient `project_root_flags` failures at the end of the step log.

    Any other row after them ends the run of failures: a step row, another preflight
    check, or the `success` row written when a later attempt passes this check.
    """
    count = 0
    for row in reversed(_read_step_rows(step_results_path)):
        if _is_flags_row(row) and row.get("failure_class") == "transient":
            count += 1
        else:
            break
    return count


def summarize_policy(
    status: str,
    can_resume: bool,
    failure_class: str,
    failed_step: Optional[int],
    retry_count: int,
    snapshot: Optional[str] = None,
) -> Dict[str, Any]:
    if status == "success":
        return {
            "recommended_action": "none",
            "operator_message": (
                "Build completed successfully."
                if snapshot is None
                else f"Org created from snapshot `{snapshot}` and repaired. "
                "This does not verify a full build."
            ),
            "confidence": "high",
        }
    if can_resume and failure_class in ("transient", "unknown") and retry_count < 2:
        return {
            "recommended_action": "resume",
            "operator_message": f"Run `python scripts/build_harness/harness.py resume --run-id <run_id> --scenario <scenario_id>` to continue from step {failed_step}.",
            "confidence": "medium",
        }
    if failure_class == "deterministic":
        return {
            "recommended_action": "manual_fix_required",
            "operator_message": "Failure appears deterministic; apply a config/code fix before rerun.",
            "confidence": "high",
        }
    if can_resume:
        return {
            "recommended_action": "resume",
            "operator_message": f"Resume is available from step {failed_step}.",
            "confidence": "low",
        }
    return {
        "recommended_action": "rerun_full",
        "operator_message": "Resume is blocked; re-run full scenario after addressing blocker.",
        "confidence": "medium",
    }


def run_single_scenario(
    root: Path,
    scenario: Dict[str, Any],
    run_dir: Path,
    prepare_steps: List[Step],
    default_flags: Dict[str, Any],
    base_cci: Dict[str, Any],
    skip_validate: bool,
    keep_orgs: bool,
    is_resume: bool,
    stream_output: bool = True,
    resume_from_step: Optional[int] = None,
    existing_alias: Optional[str] = None,
    snapshot: Optional[str] = None,
) -> Dict[str, Any]:
    scenario_id = scenario["scenario_id"]
    scenario_dir = run_dir / "scenarios" / scenario_id
    scenario_dir.mkdir(parents=True, exist_ok=True)

    log_path = scenario_dir / "scenario.log"
    checkpoint_path = scenario_dir / "checkpoint.json"
    step_results_path = scenario_dir / "step_results.jsonl"
    metadata_path = scenario_dir / "scenario_manifest.json"

    flags = compose_flags(default_flags, scenario.get("flag_overrides", {}))
    project_root = prepare_scenario_project_root(
        root=root,
        scenario_dir=scenario_dir,
        base_cci=base_cci,
        effective_flags=flags,
        org_shape=scenario["org_shape"],
        snapshot=snapshot,
    )
    org_alias = existing_alias or alias_for_scenario(scenario, run_dir.name)
    org_shape = scenario["org_shape"]
    project_name = str((base_cci.get("project") or {}).get("name") or "rlm-base")
    days = int(scenario.get("days", 1))

    write_json(
        metadata_path,
        {
            "scenario_id": scenario_id,
            "org_shape": org_shape,
            "snapshot": snapshot,
            "org_alias": org_alias,
            "sf_alias": sf_alias_for(project_name, org_alias),
            "days": days,
            "flag_overrides": scenario.get("flag_overrides", {}),
            "effective_flags": flags,
            "started_at": now_utc(),
            "mode": "resume" if is_resume else "run",
        },
    )

    retry_budget = 2
    scenario_status = "success"
    cleanup_workspace = True
    first_failed_step: Optional[int] = None
    first_failed_target: Optional[str] = None
    last_failure_class = "none"
    last_failure_signature = ""
    total_retries = 0
    failed_step_retries = 0

    def record_event(event: Dict[str, Any]) -> None:
        base = {"scenario_id": scenario_id, "org_alias": org_alias, "recorded_at": now_utc()}
        base.update(event)
        append_jsonl(step_results_path, base)

    def build_failure_result(
        *,
        status: str,
        failed_step: Optional[int],
        failed_target: Optional[str],
        failure_phase: str,
        failure_signature: str,
        failure_class: str,
        retry_count: int,
        can_resume: bool,
        total_retry_count: Optional[int] = None,
    ) -> Dict[str, Any]:
        if total_retry_count is None:
            total_retry_count = retry_count
        return {
            "scenario_id": scenario_id,
            "status": status,
            "failed_step": failed_step,
            "failed_target": failed_target,
            "failure_phase": failure_phase,
            "failure_signature": failure_signature,
            "failure_class": failure_class,
            "retry_count": retry_count,
            "total_retry_count": total_retry_count,
            "can_resume": can_resume,
            "org_alias": org_alias,
            "snapshot": snapshot,
            "policy": summarize_policy(
                status=status,
                can_resume=can_resume,
                failure_class=failure_class,
                failed_step=failed_step,
                retry_count=retry_count,
            ),
        }

    try:
        flags_error = verify_project_flags(project_root, flags)
        if flags_error is not None:
            cleanup_workspace = False
            # Consecutive earlier transient preflight failures, so a persistent timeout
            # stops being treated as worth a retry once the limit is spent.
            prior_preflight_attempts = _trailing_transient_preflight_failures(step_results_path)
            flags_failure_class = flags_error.failure_class
            flags_message = flags_error.message
            exhausted = flags_failure_class == "transient" and prior_preflight_attempts >= _PREFLIGHT_RETRY_LIMIT
            if exhausted:
                flags_message += f" The `cci` command timed out on {prior_preflight_attempts + 1} consecutive attempts."
            record_event(
                {
                    "phase": "preflight",
                    "step_number": 0,
                    "target_type": "preflight",
                    "target_name": "project_root_flags",
                    "status": "failed",
                    "duration_seconds": 0.0,
                    "exit_code": 1,
                    "failure_signature": flags_message,
                    "failure_class": flags_failure_class,
                    "retries_used": 0,
                }
            )
            return build_failure_result(
                status="resume_blocked" if is_resume else "failed",
                failed_step=resume_from_step if is_resume else 0,
                failed_target="project_root_flags",
                failure_phase="preflight",
                failure_signature=flags_message,
                # The log keeps the observed class (transient); once the retry limit is spent
                # the result is terminal, so the policy asks for a manual fix instead of
                # falling through to `rerun_full`.
                failure_class="deterministic" if exhausted else flags_failure_class,
                retry_count=prior_preflight_attempts,
                # On resume the checkpoint and org are untouched, so only a transient failure
                # (a cci timeout) keeps resume recommended, and only until the policy's retry
                # limit counted from the earlier preflight rows. Anything else would make the
                # policy recommend resume forever.
                can_resume=is_resume and flags_failure_class == "transient" and not exhausted,
            )

        flags_rows = [row for row in _read_step_rows(step_results_path) if _is_flags_row(row)]
        if flags_rows and flags_rows[-1].get("status") == "failed":
            # The last attempt at this check failed; record that this one passed, so the
            # count of consecutive failures resets. Later passes add no further rows.
            record_event(
                {
                    "phase": "preflight",
                    "step_number": 0,
                    "target_type": "preflight",
                    "target_name": "project_root_flags",
                    "status": "success",
                    "duration_seconds": 0.0,
                    "exit_code": 0,
                    "failure_signature": "",
                    "failure_class": "none",
                    "retries_used": 0,
                }
            )

        rules_result = flag_rules.check(flags)
        rules_report = flag_rules.report(rules_result)
        if rules_report:
            with log_path.open("a", encoding="utf-8") as handle:
                handle.write(rules_report + "\n")
            if stream_output:
                for line in rules_report.splitlines():
                    print(f"[{scenario_id}] {line}")
        if rules_result.failed:
            cleanup_workspace = False
            # One line: the reports print a signature as inline code.
            rules_signature = " | ".join(rules_report.splitlines())
            record_event(
                {
                    "phase": "preflight",
                    "step_number": 0,
                    "target_type": "preflight",
                    "target_name": "flag_rules",
                    "status": "failed",
                    "duration_seconds": 0.0,
                    "exit_code": 1,
                    "failure_signature": rules_signature,
                    "failure_class": "deterministic",
                    "retries_used": 0,
                }
            )
            return build_failure_result(
                status="resume_blocked" if is_resume else "failed",
                failed_step=resume_from_step if is_resume else 0,
                failed_target="flag_rules",
                failure_phase="preflight",
                failure_signature=rules_signature,
                failure_class="deterministic",
                retry_count=0,
                can_resume=False,
            )

        if not skip_validate and not is_resume:
            validate_result = run_command(
                root,
                ["cci", "task", "run", "validate_setup"],
                log_path,
                print_prefix=f"[{scenario_id}] ",
                cwd=project_root,
                emit_output=stream_output,
            )
            record_event(
                {
                    "phase": "preflight",
                    "step_number": 0,
                    "target_type": "task",
                    "target_name": "validate_setup",
                    "status": "success" if validate_result["exit_code"] == 0 else "failed",
                    "duration_seconds": validate_result["duration_seconds"],
                    "exit_code": validate_result["exit_code"],
                    "failure_signature": validate_result["failure_signature"],
                    "failure_class": validate_result["failure_class"],
                    "retries_used": 0,
                }
            )
            if validate_result["exit_code"] != 0:
                cleanup_workspace = False
                return build_failure_result(
                    status="failed",
                    failed_step=0,
                    failed_target="validate_setup",
                    failure_phase="preflight",
                    failure_signature=validate_result["failure_signature"],
                    failure_class=validate_result["failure_class"],
                    retry_count=0,
                    can_resume=False,
                )

        if not is_resume:
            create_cmd = ["cci", "org", "scratch", org_shape, org_alias, "--days", str(days)]
            create_result = run_command(
                root,
                create_cmd,
                log_path,
                print_prefix=f"[{scenario_id}] ",
                cwd=project_root,
                emit_output=stream_output,
            )
            record_event(
                {
                    "phase": "org_create",
                    "step_number": 0,
                    "target_type": "org",
                    "target_name": org_shape,
                    "status": "success" if create_result["exit_code"] == 0 else "failed",
                    "duration_seconds": create_result["duration_seconds"],
                    "exit_code": create_result["exit_code"],
                    "failure_signature": create_result["failure_signature"],
                    "failure_class": create_result["failure_class"],
                    "retries_used": 0,
                }
            )
            if create_result["exit_code"] != 0:
                cleanup_workspace = False
                return build_failure_result(
                    status="failed",
                    failed_step=0,
                    failed_target=f"org_create:{org_shape}",
                    failure_phase="org_create",
                    failure_signature=create_result["failure_signature"],
                    failure_class=create_result["failure_class"],
                    retry_count=0,
                    can_resume=False,
                )
            materialize_cmd = ["cci", "org", "info", org_alias]
            materialize_result = run_command(
                root,
                materialize_cmd,
                log_path,
                print_prefix=f"[{scenario_id}] ",
                cwd=project_root,
                emit_output=stream_output,
            )
            record_event(
                {
                    "phase": "org_materialize",
                    "step_number": 0,
                    "target_type": "org",
                    "target_name": "org_info",
                    "status": "success" if materialize_result["exit_code"] == 0 else "failed",
                    "duration_seconds": materialize_result["duration_seconds"],
                    "exit_code": materialize_result["exit_code"],
                    "failure_signature": materialize_result["failure_signature"],
                    "failure_class": materialize_result["failure_class"],
                    "retries_used": 0,
                }
            )
            if materialize_result["exit_code"] != 0:
                cleanup_workspace = False
                return build_failure_result(
                    status="failed",
                    failed_step=0,
                    failed_target="org_materialize:org_info",
                    failure_phase="org_materialize",
                    failure_signature=materialize_result["failure_signature"],
                    failure_class="deterministic",
                    retry_count=0,
                    can_resume=False,
                )
        else:
            probe = probe_org(root, sf_alias_for(project_name, org_alias))
            if probe["state"] != "present":
                cleanup_workspace = False
                if probe["state"] == "missing":
                    target = "org_missing"
                    signature = f"Org alias `{org_alias}` does not exist. {probe['detail']}".strip()
                    failure_class = "deterministic"
                else:
                    target = "org_probe_timeout" if probe["state"] == "timeout" else "org_probe_failed"
                    signature = (
                        f"Could not confirm org alias `{org_alias}` exists (the org may be present): "
                        f"{probe['detail']} Re-run resume; if this repeats, check `sf org list --all`."
                    )
                    failure_class = "transient" if probe["state"] == "timeout" else "unknown"
                return build_failure_result(
                    status="resume_blocked",
                    failed_step=resume_from_step,
                    failed_target=target,
                    failure_phase="resume",
                    failure_signature=signature,
                    failure_class=failure_class,
                    retry_count=0,
                    # An unconfirmed org may still exist: keep resume recommended.
                    can_resume=probe["state"] != "missing",
                )

        stamp_env = build_stamp_env(run_dir, scenario_id)
        last_completed_step = 0
        for step in prepare_steps:
            if resume_from_step and step.step_number < resume_from_step:
                continue
            if not evaluate_when(step.when, flags=flags, org_name=org_shape):
                record_event(
                    {
                        "phase": "prepare_step",
                        "step_number": step.step_number,
                        "target_type": step.target_type,
                        "target_name": step.target_name,
                        "status": "skipped",
                        "duration_seconds": 0,
                        "exit_code": 0,
                        "failure_signature": "",
                        "failure_class": "none",
                        "retries_used": 0,
                        "when": step.when,
                    }
                )
                continue

            base_cmd = ["cci", step.target_type, "run", step.target_name, "--org", org_alias]
            attempt = 0
            step_completed = False
            latest_result: Dict[str, Any] = {}
            latest_stamp_receipt: Optional[Dict[str, Any]] = None
            attempt_receipt_paths: List[Path] = []
            total_attempt_duration = 0.0
            while attempt <= retry_budget:
                latest_stamp_receipt = None
                receipt_path: Optional[Path] = None
                attempt_env = dict(stamp_env)
                if step.target_name == "stamp_git_commit":
                    # The task writes its receipt to a path the runner never touches first (the
                    # task refuses to overwrite). The report reads events only: an attempt event
                    # with no result event after it is an interrupted attempt.
                    receipt_path = scenario_dir / f"build_stamp_{uuid.uuid4().hex}.json"
                    attempt_env["RLM_BUILD_STAMP_OUT"] = str(receipt_path)
                    attempt_receipt_paths.append(receipt_path)
                    record_event({
                        "phase": "stamp_attempt", "step_number": step.step_number,
                        "target_type": step.target_type, "target_name": step.target_name,
                        "attempt": attempt,
                    })
                latest_result = run_command(
                    root, base_cmd, log_path, print_prefix=f"[{scenario_id}] ",
                    cwd=project_root, emit_output=stream_output, env=attempt_env,
                )
                if receipt_path is not None and receipt_path.exists():
                    # Read once. A receipt that exists but cannot be read, or holds no known verdict,
                    # fails the step: success is never recorded without the verdict the task saved.
                    try:
                        receipt = load_json(receipt_path)
                        verdict = receipt.get("read_back") if isinstance(receipt, dict) else None
                        if not isinstance(verdict, str) or verdict not in _STAMP_VERDICTS:
                            raise ValueError("no read_back verdict")
                        latest_stamp_receipt = receipt
                    except (OSError, ValueError) as exc:
                        latest_result = dict(
                            latest_result, exit_code=1, failure_class="stamp_receipt_unreadable",
                            failure_signature=f"stamp receipt unreadable: {type(exc).__name__}",
                        )
                total_attempt_duration += float(latest_result.get("duration_seconds") or 0.0)
                failure_class = latest_result["failure_class"]
                if latest_result["exit_code"] == 0:
                    step_completed = True
                    break
                if failure_class != "transient" or attempt == retry_budget:
                    break
                backoff = 30 if attempt == 0 else 90
                total_retries += 1
                if stream_output:
                    print(f"[{scenario_id}] transient failure at step {step.step_number}, retrying in {backoff}s...", flush=True)
                time.sleep(backoff)
                attempt += 1

            event_payload = {
                "phase": "prepare_step",
                "step_number": step.step_number,
                "target_type": step.target_type,
                "target_name": step.target_name,
                "status": "success" if step_completed else "failed",
                "duration_seconds": total_attempt_duration,
                "exit_code": latest_result.get("exit_code", 1),
                "failure_signature": latest_result.get("failure_signature", ""),
                "failure_class": latest_result.get("failure_class", "unknown"),
                "retries_used": attempt,
                "when": step.when,
            }
            if step.target_name == "stamp_git_commit":
                event_payload["tail"] = latest_result.get("tail", [])
                if latest_stamp_receipt is not None:
                    event_payload["stamp_receipt"] = latest_stamp_receipt
            record_event(event_payload)
            for stale_receipt in attempt_receipt_paths:
                with suppress(OSError):
                    stale_receipt.unlink(missing_ok=True)

            if step_completed:
                last_completed_step = step.step_number
                write_json(
                    checkpoint_path,
                    {
                        "scenario_id": scenario_id,
                        "org_alias": org_alias,
                        "org_shape": org_shape,
                        "effective_flags": flags,
                        "last_successful_step": step.step_number,
                        "last_successful_target": f"{step.target_type}:{step.target_name}",
                        "updated_at": now_utc(),
                    },
                )
                continue

            scenario_status = "failed"
            first_failed_step = step.step_number
            first_failed_target = f"{step.target_type}:{step.target_name}"
            last_failure_class = latest_result.get("failure_class", "unknown")
            last_failure_signature = latest_result.get("failure_signature", "")
            failed_step_retries = attempt
            write_json(
                checkpoint_path,
                {
                    "scenario_id": scenario_id,
                    "org_alias": org_alias,
                    "org_shape": org_shape,
                    "effective_flags": flags,
                    "last_successful_step": last_completed_step,
                    "failed_step": step.step_number,
                    "failed_target": first_failed_target,
                    "failure_signature": last_failure_signature,
                    "updated_at": now_utc(),
                },
            )
            break

        deleted_org = False
        if scenario_status == "success" and not keep_orgs:
            delete_result = run_command(
                root,
                ["cci", "org", "scratch_delete", org_alias],
                log_path,
                print_prefix=f"[{scenario_id}] ",
                cwd=project_root,
                emit_output=stream_output,
            )
            deleted_org = delete_result["exit_code"] == 0
            record_event(
                {
                    "phase": "cleanup",
                    "step_number": 999,
                    "target_type": "org",
                    "target_name": "scratch_delete",
                    "status": "success" if delete_result["exit_code"] == 0 else "failed",
                    "duration_seconds": delete_result["duration_seconds"],
                    "exit_code": delete_result["exit_code"],
                    "failure_signature": delete_result["failure_signature"],
                    "failure_class": delete_result["failure_class"],
                    "retries_used": 0,
                }
            )

        can_resume = (
            scenario_status == "failed"
            # Only `missing` matters here, and the authenticated query never gives it.
            and probe_org(root, sf_alias_for(project_name, org_alias), authenticate=False)["state"] != "missing"
        )
        policy = summarize_policy(
            status=scenario_status,
            can_resume=can_resume,
            failure_class=last_failure_class,
            failed_step=first_failed_step,
            retry_count=failed_step_retries,
            snapshot=snapshot,
        )
        if scenario_status != "success":
            cleanup_workspace = False
        return {
            "scenario_id": scenario_id,
            "status": scenario_status,
            "failed_step": first_failed_step,
            "failed_target": first_failed_target,
            "failure_phase": "prepare_step" if scenario_status == "failed" else "none",
            "failure_signature": last_failure_signature,
            "failure_class": last_failure_class if scenario_status == "failed" else "none",
            "retry_count": failed_step_retries,
            "total_retry_count": total_retries,
            "can_resume": can_resume,
            "org_alias": org_alias,
            "snapshot": snapshot,
            "org_deleted": deleted_org,
            "policy": policy,
        }
    finally:
        # Always write provenance so early-exit paths (validate_setup failure,
        # org_create failure, org_materialize failure, resume_blocked) also
        # produce a provenance.json for the reporting layer.
        try:
            write_build_provenance(
                run_dir=run_dir,
                scenario_dir=scenario_dir,
                scenario_id=scenario_id,
                org_alias=org_alias,
                org_shape=org_shape,
                effective_flags=flags,
            )
        except Exception as exc:  # never let provenance failure mask the real result
            try:
                with log_path.open("a", encoding="utf-8") as handle:
                    handle.write(
                        f"\n[{scenario_id}] WARNING build provenance write failed: "
                        f"{type(exc).__name__}: {exc}\n"
                    )
            except OSError:
                pass
        if cleanup_workspace:
            cleanup_error = cleanup_scenario_project_root(project_root)
            if cleanup_error:
                with log_path.open("a", encoding="utf-8") as handle:
                    handle.write(f"\n[{scenario_id}] WARNING workspace cleanup failed: {cleanup_error}\n")
                record_event(
                    {
                        "phase": "workspace_cleanup",
                        "step_number": 1000,
                        "target_type": "workspace",
                        "target_name": "remove_cci_project",
                        "status": "failed",
                        "duration_seconds": 0,
                        "exit_code": 1,
                        "failure_signature": cleanup_error,
                        "failure_class": "deterministic",
                        "retries_used": 0,
                    }
                )
