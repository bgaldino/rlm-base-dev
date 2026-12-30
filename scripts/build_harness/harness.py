#!/usr/bin/env python3
"""Local build profiling harness for prepare_rlm_org.

This runner is intentionally both human-friendly and AI-agent friendly:
- Stable subcommands: run / resume / report / prune / profiles
- Deterministic exit codes for automation
- Structured machine-readable outputs per run
- Checkpoint-based resume from last successful top-level prepare_rlm_org step
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

# Bootstrap: make the repo root importable so the absolute imports below
# resolve when the CLI is invoked as a script (`python scripts/build_harness/
# harness.py ...`). Script invocation only adds the script's own directory to
# sys.path, not the repo root, so we add it here.
_REPO_ROOT = Path(__file__).resolve().parents[2]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from scripts.build_harness.harness.config import (
    BUILD_FLOW,
    CCI_FILE,
    DEFAULT_OUTPUT_ROOT,
    DEFAULT_SCENARIOS_FILE,
    ROOT,
    SNAPSHOT_FLOW,
    compose_flags,
    load_cci,
    load_default_flags,
    load_prepare_steps,
    load_scenarios as extract_scenarios,
    select_scenarios,
)
from scripts.build_harness.harness.execution import make_run_id, raise_on_stop_signals
from scripts.build_harness.harness.io import (
    ensure_dir,
    load_json,
    now_utc,
    parse_retention,
    prune_old_runs,
    write_json,
)
from scripts.build_harness.harness.provenance import write_all_build_provenance
from scripts.build_harness.harness.reporting import (
    render_report,
    write_agent_summary,
    write_analysis_artifacts,
)
from scripts.build_harness.harness.org_identity import matching_org_ids
from scripts.build_harness.harness.scenario_runner import _start_dirty, run_single_scenario
from scripts.build_harness.harness.step_control import resolve_stop_target, resume_boundary
from scripts.build_harness.tui.dotenv_local import apply_to_environ

EXIT_SUCCESS = 0
EXIT_BUILD_FAILED = 10
EXIT_CONFIG_ERROR = 20
EXIT_RESUME_BLOCKED = 30
EXIT_BUILD_PAUSED = 4


def _prepare_steps_signature(steps: List[Any]) -> List[Dict[str, Any]]:
    """Serialize top-level prepare steps for resume-safety drift checks."""
    return [
        {
            "step_number": int(step.step_number),
            "target_type": str(step.target_type),
            "target_name": str(step.target_name),
            "when": step.when,
        }
        for step in steps
    ]


def _resolve_run_dir(run_id: str, *, must_exist: bool = False) -> Optional[Path]:
    """Resolve a run-id path safely under DEFAULT_OUTPUT_ROOT."""
    run_id_clean = run_id.strip()
    if not run_id_clean:
        return None
    if "/" in run_id_clean or os.sep in run_id_clean:
        return None
    output_root = DEFAULT_OUTPUT_ROOT.resolve()
    run_dir = (output_root / run_id_clean).resolve()
    if not run_dir.is_relative_to(output_root):
        return None
    if must_exist and not run_dir.exists():
        return None
    return run_dir


def load_scenarios_from_file(path: Path) -> List[Dict[str, Any]]:
    return extract_scenarios(load_json(path))


def _render_pruned_runs(removed: List[Path], *, quiet: bool = False) -> None:
    if quiet:
        return
    if not removed:
        print("[harness] prune requested; no run directories were removed.")
        return
    print(f"[harness] pruned {len(removed)} run directories:")
    for item in removed:
        print(f"  - {item.name}")


def _maybe_prune_runs(raw_retention: Optional[str], *, quiet: bool = False) -> None:
    if not raw_retention:
        return
    retention = parse_retention(raw_retention)
    removed = prune_old_runs(DEFAULT_OUTPUT_ROOT, retention)
    _render_pruned_runs(removed, quiet=quiet)


def _attach_analysis_artifacts(summary: Dict[str, Any], analysis: Dict[str, Any]) -> None:
    summary["analysis_artifacts"] = {
        "compatibility_summary": "compatibility_summary.json",
        "dependency_summary": "dependency_summary.json",
        "optimization_recommendations": "optimization_recommendations.json",
    }
    summary["optimization_recommendations"] = analysis.get("optimization_recommendations", {})


def _flow_for(snapshot: Optional[str]) -> str:
    return BUILD_FLOW if snapshot is None else SNAPSHOT_FLOW


def _overall_status(results: List[Dict[str, Any]]) -> str:
    statuses = {result.get("status") for result in results}
    if statuses - {"success", "paused"}:
        return "failed"
    return "paused" if "paused" in statuses else "success"


def _exit_code_for(status: str) -> int:
    return {"success": EXIT_SUCCESS, "paused": EXIT_BUILD_PAUSED,
            "resume_blocked": EXIT_RESUME_BLOCKED}.get(status, EXIT_BUILD_FAILED)


def cmd_run(args: argparse.Namespace) -> int:
    json_output = args.format == "json"
    adopt_scratch_id = getattr(args, "adopt_scratch_id", None)
    if adopt_scratch_id is not None:
        adopt_scratch_id = adopt_scratch_id.strip()
        if not adopt_scratch_id:
            raise ValueError("--adopt-scratch-id needs an Organization.Id")
        if not matching_org_ids(adopt_scratch_id):
            raise ValueError("--adopt-scratch-id must be a 15- or 18-character Salesforce Organization.Id beginning with 00D")
        if not args.keep_orgs:
            raise ValueError("--adopt-scratch-id requires --keep-orgs; adopted orgs are never deleted")
        if len(args.scenario or []) != 1:
            raise ValueError("--adopt-scratch-id requires exactly one --scenario")
        if args.snapshot is not None:
            raise ValueError("--adopt-scratch-id cannot be combined with --snapshot")
    if args.snapshot is not None:
        args.snapshot = args.snapshot.strip()
        if not args.snapshot:
            raise ValueError("--snapshot needs a snapshot name")
        # A snapshot is one built org of one shape, so it cannot stand in for a matrix.
        if len(args.scenario or []) != 1:
            raise ValueError("--snapshot needs exactly one --scenario, matching the org the snapshot was taken from")
    _maybe_prune_runs(args.prune_older_than, quiet=json_output)

    # Before the run folder exists, so that an error here leaves the run id free for a retry.
    cci = load_cci(CCI_FILE)
    default_flags = load_default_flags(cci)
    steps = load_prepare_steps(cci, _flow_for(args.snapshot))
    all_scenarios = load_scenarios_from_file(Path(args.scenarios_file))
    selected = select_scenarios(all_scenarios, args.scenario)
    valid_steps = {step.step_number for step in steps}
    stop_after_step = getattr(args, "stop_after_step", None)
    no_stop_after_step = getattr(args, "no_stop_after_step", False)
    for scenario in selected:
        resolve_stop_target(scenario.get("stop_after_step"), valid_steps, override=stop_after_step, clear=no_stop_after_step)

    run_id = args.run_id or make_run_id()
    if not args.run_id:
        suffix = 2
        while _resolve_run_dir(run_id, must_exist=True) is not None:
            run_id = f"{make_run_id()}-{suffix}"
            suffix += 1
    run_dir = _resolve_run_dir(run_id)
    if run_dir is None:
        print(f"Invalid run id: {run_id}", file=sys.stderr)
        return EXIT_CONFIG_ERROR
    if run_dir.exists():
        print(
            f"Run directory already exists for run id '{run_id}'. "
            "Choose a new --run-id or omit it to auto-generate one.",
            file=sys.stderr,
        )
        return EXIT_CONFIG_ERROR
    ensure_dir(run_dir)
    ensure_dir(run_dir / "scenarios")

    scenarios_file = Path(args.scenarios_file)
    run_manifest = {
        "run_id": run_id,
        "started_at": now_utc(),
        "command": "run",
        "scenarios_file": str(scenarios_file.relative_to(ROOT)) if scenarios_file.is_absolute() and scenarios_file.is_relative_to(ROOT) else str(scenarios_file),
        "selected_scenarios": [item["scenario_id"] for item in selected],
        "snapshot": args.snapshot,
        "adopted_org_id": adopt_scratch_id,
        "git_sha": subprocess.run(["git", "rev-parse", "HEAD"], cwd=str(ROOT), capture_output=True, text=True).stdout.strip(),
        "prepare_steps_signature": _prepare_steps_signature(steps),
    }
    # Sampled here, before any org is created, so the stamp records the tree as the run began.
    start_dirty = _start_dirty(ROOT)
    if start_dirty is not None:
        run_manifest["start_dirty"] = start_dirty
    write_json(run_dir / "run_manifest.json", run_manifest)

    scenario_results: List[Dict[str, Any]] = []

    for scenario in selected:
        result = run_single_scenario(
            root=ROOT,
            scenario=scenario,
            run_dir=run_dir,
            prepare_steps=steps,
            default_flags=default_flags,
            base_cci=cci,
            skip_validate=args.skip_validate,
            keep_orgs=args.keep_orgs,
            is_resume=False,
            stream_output=not json_output,
            snapshot=args.snapshot,
            adopt_scratch_id=adopt_scratch_id,
            stop_after_step=stop_after_step,
            no_stop_after_step=no_stop_after_step,
        )
        scenario_results.append(result)

    overall_status = _overall_status(scenario_results)
    summary = {
        "run_id": run_id,
        "started_at": run_manifest["started_at"],
        "finished_at": now_utc(),
        "status": overall_status,
        "scenario_results": scenario_results,
    }
    analysis = write_analysis_artifacts(run_dir, summary)
    _attach_analysis_artifacts(summary, analysis)
    write_json(run_dir / "run_summary.json", summary)
    write_agent_summary(run_dir, summary)
    (run_dir / "report.md").write_text(render_report(run_dir, summary), encoding="utf-8")

    if args.format == "json":
        print(json.dumps(summary, indent=2, sort_keys=True))
    else:
        print(render_report(run_dir, summary))

    return _exit_code_for(overall_status)


def cmd_resume(args: argparse.Namespace) -> int:
    json_output = args.format == "json"
    run_dir = _resolve_run_dir(args.run_id, must_exist=True)
    if run_dir is None:
        print(f"Run id not found: {args.run_id}", file=sys.stderr)
        return EXIT_RESUME_BLOCKED

    # The run's own record says whether it started from a snapshot, and so which flow
    # its step numbers belong to.
    run_manifest_path = run_dir / "run_manifest.json"
    run_manifest = load_json(run_manifest_path) if run_manifest_path.exists() else {}
    snapshot = run_manifest.get("snapshot")

    cci = load_cci(CCI_FILE)
    default_flags = load_default_flags(cci)
    steps = load_prepare_steps(cci, _flow_for(snapshot))
    all_scenarios = load_scenarios_from_file(Path(args.scenarios_file))
    selected = select_scenarios(all_scenarios, [args.scenario])
    scenario = selected[0]
    scenario_dir = run_dir / "scenarios" / args.scenario
    checkpoint_path = scenario_dir / "checkpoint.json"
    if not checkpoint_path.exists():
        print(f"Checkpoint not found for scenario {args.scenario}", file=sys.stderr)
        return EXIT_RESUME_BLOCKED

    checkpoint = load_json(checkpoint_path)
    resume_from = resume_boundary(checkpoint)
    org_alias = checkpoint.get("org_alias")
    if not org_alias:
        print("Checkpoint missing org alias", file=sys.stderr)
        return EXIT_RESUME_BLOCKED

    checkpoint_shape = checkpoint.get("org_shape")
    scenario_shape = scenario.get("org_shape")
    if checkpoint_shape and scenario_shape and checkpoint_shape != scenario_shape:
        print(
            "Resume blocked: scenario org shape changed since checkpoint. "
            "Run full scenario instead.",
            file=sys.stderr,
        )
        return EXIT_RESUME_BLOCKED

    scenario_manifest_path = scenario_dir / "scenario_manifest.json"
    recorded_ids = [checkpoint.get("adopted_org_id")]
    if run_manifest_path.exists():
        recorded_ids.append(run_manifest.get("adopted_org_id"))
    if scenario_manifest_path.exists():
        scenario_manifest = load_json(scenario_manifest_path)
        recorded_ids.append(scenario_manifest.get("adopted_org_id"))
        manifest_shape = scenario_manifest.get("org_shape")
        if manifest_shape and scenario_shape and manifest_shape != scenario_shape:
            print(
                "Resume blocked: scenario org shape changed since original run manifest. "
                "Run full scenario instead.",
                file=sys.stderr,
            )
            return EXIT_RESUME_BLOCKED

    # Missing or conflicting evidence of adoption must never put an existing org
    # on the ordinary scratch-delete path. Older regular runs have no IDs at all.
    adopt_scratch_id = None
    if any(value is not None for value in recorded_ids):
        if not matching_org_ids(*recorded_ids):
            print("Resume blocked: adopted org identity differs between the checkpoint and manifests.", file=sys.stderr)
            return EXIT_RESUME_BLOCKED
        adopt_scratch_id = max(recorded_ids, key=len)

    recorded_signature = run_manifest.get("prepare_steps_signature")
    if recorded_signature is not None and _prepare_steps_signature(steps) != recorded_signature:
        print(
            f"Resume blocked: {_flow_for(snapshot)} step signature changed since run start. "
            "Run full scenario instead.",
            file=sys.stderr,
        )
        return EXIT_RESUME_BLOCKED

    # Resume safety: block when scenario flags differ from checkpoint flags.
    effective_from_checkpoint = checkpoint.get("effective_flags")
    effective_current = compose_flags(default_flags, scenario.get("flag_overrides", {}))
    if effective_from_checkpoint is not None and effective_current != effective_from_checkpoint:
        print(
            "Resume blocked: scenario flags changed since checkpoint. "
            "Run full scenario instead.",
            file=sys.stderr,
        )
        return EXIT_RESUME_BLOCKED

    # Validate the stop target as cmd_run does, before anything is written: a typo in
    # --stop-after-step must not turn a resumable run into a rewritten, failed summary.
    try:
        resolve_stop_target(
            scenario.get("stop_after_step"), {step.step_number for step in steps},
            override=getattr(args, "stop_after_step", None),
            clear=getattr(args, "no_stop_after_step", False),
            checkpoint=checkpoint, resume_from=resume_from,
        )
    except ValueError as exc:
        print(f"Invalid stop target: {exc}", file=sys.stderr)
        return EXIT_CONFIG_ERROR

    result = run_single_scenario(
        root=ROOT,
        scenario=scenario,
        run_dir=run_dir,
        prepare_steps=steps,
        default_flags=default_flags,
        base_cci=cci,
        skip_validate=True,
        keep_orgs=args.keep_orgs or adopt_scratch_id is not None,
        is_resume=True,
        resume_from_step=resume_from,
        existing_alias=org_alias,
        stream_output=not json_output,
        snapshot=snapshot,
        adopt_scratch_id=adopt_scratch_id,
        stop_after_step=getattr(args, "stop_after_step", None),
        no_stop_after_step=getattr(args, "no_stop_after_step", False),
    )

    summary_path = run_dir / "run_summary.json"
    summary = load_json(summary_path) if summary_path.exists() else {"run_id": args.run_id, "scenario_results": []}
    if "started_at" not in summary:
        manifest_path = run_dir / "run_manifest.json"
        if manifest_path.exists():
            manifest = load_json(manifest_path)
            summary["started_at"] = manifest.get("started_at", now_utc())
        else:
            summary["started_at"] = now_utc()
    replaced = False
    for idx, item in enumerate(summary["scenario_results"]):
        if item.get("scenario_id") == args.scenario:
            summary["scenario_results"][idx] = result
            replaced = True
            break
    if not replaced:
        summary["scenario_results"].append(result)

    summary["finished_at"] = now_utc()
    summary["status"] = _overall_status(summary["scenario_results"])
    analysis = write_analysis_artifacts(run_dir, summary)
    _attach_analysis_artifacts(summary, analysis)
    write_json(summary_path, summary)
    write_agent_summary(run_dir, summary)
    (run_dir / "report.md").write_text(render_report(run_dir, summary), encoding="utf-8")

    if args.format == "json":
        print(json.dumps(result, indent=2, sort_keys=True))
    else:
        print(render_report(run_dir, summary))

    return _exit_code_for(result["status"])


def cmd_report(args: argparse.Namespace) -> int:
    json_output = args.format == "json"
    _maybe_prune_runs(args.prune_older_than, quiet=json_output)
    run_dir = _resolve_run_dir(args.run_id, must_exist=True)
    if run_dir is None:
        print(f"run_summary.json not found for run_id {args.run_id}", file=sys.stderr)
        return EXIT_CONFIG_ERROR
    summary_path = run_dir / "run_summary.json"
    if not summary_path.exists():
        print(f"run_summary.json not found for run_id {args.run_id}", file=sys.stderr)
        return EXIT_CONFIG_ERROR
    summary = load_json(summary_path)
    write_all_build_provenance(run_dir, summary)
    analysis = write_analysis_artifacts(run_dir, summary)
    _attach_analysis_artifacts(summary, analysis)
    write_json(summary_path, summary)
    report = render_report(run_dir, summary)
    write_agent_summary(run_dir, summary)
    (run_dir / "report.md").write_text(report, encoding="utf-8")
    if args.format == "json":
        print(json.dumps(summary, indent=2, sort_keys=True))
    else:
        print(report)
    return EXIT_SUCCESS


def cmd_prune(args: argparse.Namespace) -> int:
    retention = parse_retention(args.prune_older_than)
    removed = prune_old_runs(DEFAULT_OUTPUT_ROOT, retention)
    _render_pruned_runs(removed, quiet=args.format == "json")
    payload = {
        "output_root": str(DEFAULT_OUTPUT_ROOT),
        "retention": args.prune_older_than,
        "removed_count": len(removed),
        "removed": [item.name for item in removed],
    }
    if args.format == "json":
        print(json.dumps(payload, indent=2, sort_keys=True))
    return EXIT_SUCCESS


def _tested_text(scenario: Dict[str, Any]) -> str:
    tested = scenario.get("tested")
    if not tested:
        return "not tested"
    if isinstance(tested, dict):
        return ", ".join(f"{key.replace('_', ' ')} {value}" for key, value in tested.items())
    return str(tested)


def cmd_profiles(args: argparse.Namespace) -> int:
    """List the profiles, or print one profile's flags as project.custom lines."""
    scenarios = load_scenarios_from_file(Path(args.scenarios_file))
    profiles = {item["scenario_id"]: item for item in scenarios if not item.get("in_matrix", True)}
    if args.show:
        if args.show not in profiles:
            raise ValueError(f"Unknown profile {args.show!r}. Profiles: {', '.join(profiles) or 'none'}")
        profile = profiles[args.show]
        print(f"# {args.show}: org shape {profile['org_shape']}. Set these under project.custom in cumulusci.yml.")
        if profile.get("notes"):
            print(f"# {profile['notes']}")
        for name, value in profile.get("flag_overrides", {}).items():
            print(f"    {name}: {json.dumps(value)}")
        return EXIT_SUCCESS
    for name, profile in profiles.items():
        flags = ", ".join(f"{key} {json.dumps(value)}" for key, value in profile.get("flag_overrides", {}).items())
        print(name)
        print(f"  shape:  {profile['org_shape']}")
        print(f"  flags:  {flags or 'the defaults'}")
        print(f"  tested: {_tested_text(profile)}")
        print(f"  notes:  {profile.get('notes', '')}")
    if not profiles:
        print("No profiles in the scenarios file.")
    return EXIT_SUCCESS


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Build profiling harness for dev/ent org shapes.")
    sub = parser.add_subparsers(dest="command", required=True)

    run = sub.add_parser("run", help="Run scenarios from manifest.")
    run.add_argument("--run-id", help="Optional run id. Defaults to timestamped id.")
    run.add_argument(
        "--scenarios-file",
        default=str(DEFAULT_SCENARIOS_FILE),
        help="Path to scenario manifest JSON.",
    )
    run.add_argument(
        "--scenario",
        action="append",
        help="Scenario id to run (can pass multiple). Defaults to every scenario except the profiles.",
    )
    run.add_argument(
        "--snapshot",
        help=(
            "Create the org from this scratch org snapshot and run prepare_snapshot_org instead of "
            "prepare_rlm_org. Needs exactly one --scenario, with the shape and flags the snapshot was "
            "built with. Does not verify a full build."
        ),
    )
    run.add_argument("--skip-validate", action="store_true", help="Skip validate_setup preflight.")
    run.add_argument("--keep-orgs", action="store_true", help="Keep orgs after success (default is delete on success).")
    run.add_argument(
        "--adopt-scratch-id", metavar="ORG_ID",
        help=(
            "Use an already provisioned and CCI-registered scratch org with this Organization.Id (00D…); "
            "requires one --scenario and --keep-orgs. The CCI registration must be a plain scratch org "
            "(created, not expired, sf alias matching) with no config_file; a registration that names "
            "one is refused."
        ),
    )
    run.add_argument(
        "--prune-older-than",
        help="Optional retention window for pruning old .harness/runs dirs (e.g. 7d, 24h).",
    )
    run.add_argument("--format", choices=("markdown", "json"), default="markdown")
    run.set_defaults(func=cmd_run)

    resume = sub.add_parser("resume", help="Resume a failed scenario from checkpoint.")
    resume.add_argument("--run-id", required=True, help="Existing run id.")
    resume.add_argument("--scenario", required=True, help="Scenario id to resume.")
    resume.add_argument(
        "--scenarios-file",
        default=str(DEFAULT_SCENARIOS_FILE),
        help="Path to scenario manifest JSON.",
    )
    resume.add_argument("--keep-orgs", action="store_true", help="Keep org after successful resume.")
    for command in (run, resume):
        stop = command.add_mutually_exclusive_group()
        stop.add_argument("--stop-after-step", type=int, help="Pause after this top-level step.")
        stop.add_argument("--no-stop-after-step", action="store_true", help="Clear any configured stop.")
    resume.add_argument("--format", choices=("markdown", "json"), default="markdown")
    resume.set_defaults(func=cmd_resume)

    report = sub.add_parser("report", help="Render report for a completed run id.")
    report.add_argument("--run-id", required=True, help="Existing run id.")
    report.add_argument(
        "--prune-older-than",
        help="Optional retention window for pruning old .harness/runs dirs (e.g. 7d, 24h).",
    )
    report.add_argument("--format", choices=("markdown", "json"), default="markdown")
    report.set_defaults(func=cmd_report)

    prune = sub.add_parser("prune", help="Delete old run directories under .harness/runs.")
    prune.add_argument(
        "--prune-older-than",
        default="7d",
        help="Retention window (default: 7d). Use values like 7d, 24h, 30m.",
    )
    prune.add_argument("--format", choices=("markdown", "json"), default="markdown")
    prune.set_defaults(func=cmd_prune)

    profiles = sub.add_parser("profiles", help="List the profiles: scenarios built only when named.")
    profiles.add_argument("--show", metavar="ID", help="Print one profile's flags as lines for project.custom.")
    profiles.add_argument(
        "--scenarios-file",
        default=str(DEFAULT_SCENARIOS_FILE),
        help="Path to scenario manifest JSON.",
    )
    profiles.set_defaults(func=cmd_profiles)

    return parser


def main(argv: Optional[Iterable[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    # The workstation overrides in .env.local (the Chrome for Testing pair) reach
    # every build step, as they do under direnv and ./tui-cci; exported values win.
    for warning in apply_to_environ(ROOT / ".env.local"):
        print(f"[harness] {warning}", file=sys.stderr)
    try:
        return int(args.func(args))
    except FileNotFoundError as exc:
        print(f"Missing file: {exc}", file=sys.stderr)
        return EXIT_CONFIG_ERROR
    except ValueError as exc:
        print(f"Configuration error: {exc}", file=sys.stderr)
        return EXIT_CONFIG_ERROR


if __name__ == "__main__":
    raise_on_stop_signals()
    sys.exit(main())
