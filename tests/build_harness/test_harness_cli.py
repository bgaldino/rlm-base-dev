from __future__ import annotations

import argparse
import importlib.util
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

from scripts.build_harness.harness import org_identity, scenario_runner
from scripts.build_harness.harness.config import Step, load_prepare_steps
from scripts.build_harness.harness.io import load_json, write_json


_HARNESS_CLI_PATH = Path(__file__).resolve().parents[2] / "scripts" / "build_harness" / "harness.py"
_HARNESS_CLI_SPEC = importlib.util.spec_from_file_location("build_harness_cli_module", _HARNESS_CLI_PATH)
assert _HARNESS_CLI_SPEC and _HARNESS_CLI_SPEC.loader
harness = importlib.util.module_from_spec(_HARNESS_CLI_SPEC)
_HARNESS_CLI_SPEC.loader.exec_module(harness)


def _resume_args(run_id: str) -> argparse.Namespace:
    return argparse.Namespace(
        run_id=run_id,
        scenario="ent-default",
        scenarios_file="unused.json",
        keep_orgs=False,
        format="json",
    )


def _run_args(run_id: str | None, fmt: str = "json") -> argparse.Namespace:
    return argparse.Namespace(
        run_id=run_id,
        scenarios_file="unused.json",
        scenario=None,
        skip_validate=True,
        keep_orgs=False,
        prune_older_than=None,
        snapshot=None,
        adopt_scratch_id=None,
        format=fmt,
    )


@pytest.mark.parametrize(
    "changes, message",
    [
        ({"scenario": None, "keep_orgs": True}, "exactly one --scenario"),
        ({"scenario": ["ent-default"], "keep_orgs": False}, "requires --keep-orgs"),
        ({"scenario": ["ent-default"], "keep_orgs": True, "snapshot": "base"}, "cannot be combined"),
        ({"scenario": ["ent-default"], "keep_orgs": True}, "15- or 18-character"),
    ],
)
def test_adoption_cli_rejects_unsafe_or_invalid_contract_before_run_dir(tmp_path, monkeypatch, changes, message) -> None:
    output_root = tmp_path / "runs"
    monkeypatch.setattr(harness, "DEFAULT_OUTPUT_ROOT", output_root)
    args = _run_args("adopt-invalid")
    args.adopt_scratch_id = "00D000000000000AAA"
    for key, value in changes.items():
        setattr(args, key, value)
    if message == "15- or 18-character":
        args.adopt_scratch_id = "not-an-org-id"
    with pytest.raises(ValueError, match=message):
        harness.cmd_run(args)
    assert not (output_root / "adopt-invalid").exists()


def test_parser_exposes_adopt_scratch_id_option() -> None:
    parsed = harness.build_parser().parse_args([
        "run", "--scenario", "ent-default", "--keep-orgs", "--adopt-scratch-id", "00D000000000000AAA",
    ])
    assert parsed.adopt_scratch_id == "00D000000000000AAA"
    assert parsed.scenario == ["ent-default"] and parsed.keep_orgs is True


def _report_args(run_id: str, fmt: str = "json") -> argparse.Namespace:
    return argparse.Namespace(
        run_id=run_id,
        prune_older_than=None,
        format=fmt,
    )


def test_resolve_run_dir_rejects_path_traversal(tmp_path, monkeypatch) -> None:
    output_root = tmp_path / ".harness" / "runs"
    output_root.mkdir(parents=True)
    monkeypatch.setattr(harness, "DEFAULT_OUTPUT_ROOT", output_root)

    assert harness._resolve_run_dir("../escape") is None
    assert harness._resolve_run_dir("/tmp/escape") is None


def test_cmd_run_rejects_existing_run_id_directory(tmp_path, monkeypatch, capsys) -> None:
    output_root = tmp_path / ".harness" / "runs"
    run_dir = output_root / "run-existing"
    run_dir.mkdir(parents=True)
    monkeypatch.setattr(harness, "DEFAULT_OUTPUT_ROOT", output_root)
    # The real scenarios are loaded, so a broken check would go on to create real scratch orgs.
    monkeypatch.setattr(harness, "run_single_scenario", lambda **_kwargs: pytest.fail("reached the scenario"))

    args = _run_args("run-existing")
    args.scenarios_file = str(harness.DEFAULT_SCENARIOS_FILE)
    assert harness.cmd_run(args) == harness.EXIT_CONFIG_ERROR
    assert "already exists" in capsys.readouterr().err


@pytest.mark.parametrize("status, expected_exit", [("paused", 4), ("unexpected", 10)])
def test_cmd_run_pause_exit_and_unknown_status_fails(tmp_path, monkeypatch, status, expected_exit) -> None:
    output_root = tmp_path / "runs"
    monkeypatch.setattr(harness, "DEFAULT_OUTPUT_ROOT", output_root)
    monkeypatch.setattr(harness, "load_cci", lambda _path: {"project": {"name": "rlm-base"}})
    monkeypatch.setattr(harness, "load_default_flags", lambda _cci: {})
    monkeypatch.setattr(harness, "load_prepare_steps", lambda *_a: [])
    monkeypatch.setattr(harness, "load_scenarios_from_file", lambda _path: [{"scenario_id": "ent-default", "org_shape": "ent"}])
    monkeypatch.setattr(harness, "select_scenarios", lambda items, _selected: items)
    monkeypatch.setattr(harness, "run_single_scenario", lambda **_kwargs: {"status": status, "scenario_id": "ent-default"})
    monkeypatch.setattr(harness, "write_analysis_artifacts", lambda *_a, **_k: {})
    monkeypatch.setattr(harness, "write_agent_summary", lambda *_a, **_k: None)
    monkeypatch.setattr(harness, "render_report", lambda *_a, **_k: "report")
    args = _run_args("run-status")
    args.scenario = ["ent-default"]
    assert harness.cmd_run(args) == expected_exit


def test_cmd_resume_blocks_when_checkpoint_flags_drift_from_empty_dict(tmp_path, monkeypatch) -> None:
    output_root = tmp_path / ".harness" / "runs"
    run_dir = output_root / "run-1"
    scenario_dir = run_dir / "scenarios" / "ent-default"
    scenario_dir.mkdir(parents=True)
    write_json(
        scenario_dir / "checkpoint.json",
        {
            "failed_step": 7,
            "last_successful_step": 6,
            "org_alias": "harness-ent-default-1",
            "effective_flags": {},
        },
    )

    monkeypatch.setattr(harness, "DEFAULT_OUTPUT_ROOT", output_root)
    monkeypatch.setattr(harness, "load_cci", lambda _path: {})
    monkeypatch.setattr(harness, "load_default_flags", lambda _cci: {"commerce": True})
    monkeypatch.setattr(harness, "load_prepare_steps", lambda _cci, _flow: [])
    monkeypatch.setattr(harness, "load_scenarios_from_file", lambda _path: [{"scenario_id": "ent-default", "flag_overrides": {}}])
    monkeypatch.setattr(harness, "select_scenarios", lambda items, _selected: items)
    monkeypatch.setattr(harness, "compose_flags", lambda _defaults, _overrides: {"commerce": False})

    exit_code = harness.cmd_resume(_resume_args("run-1"))
    assert exit_code == harness.EXIT_RESUME_BLOCKED


def test_cmd_resume_rejects_invalid_stop_target_without_touching_the_summary(tmp_path, monkeypatch) -> None:
    output_root = tmp_path / ".harness" / "runs"
    run_dir = output_root / "run-stop"
    scenario_dir = run_dir / "scenarios" / "ent-default"
    scenario_dir.mkdir(parents=True)
    write_json(scenario_dir / "checkpoint.json", {
        "failed_step": 2, "last_successful_step": 1, "org_alias": "harness-ent-default-3",
    })
    write_json(run_dir / "run_summary.json", {"run_id": "run-stop", "status": "failed", "scenario_results": []})
    before = (run_dir / "run_summary.json").read_text()

    monkeypatch.setattr(harness, "DEFAULT_OUTPUT_ROOT", output_root)
    monkeypatch.setattr(harness, "load_cci", lambda _path: {})
    monkeypatch.setattr(harness, "load_default_flags", lambda _cci: {})
    monkeypatch.setattr(harness, "load_prepare_steps", lambda _cci, _flow: [
        Step(step_number=n, target_type="task", target_name=f"t{n}", when=None) for n in (1, 2, 3)
    ])
    monkeypatch.setattr(harness, "load_scenarios_from_file", lambda _path: [{"scenario_id": "ent-default", "flag_overrides": {}}])
    monkeypatch.setattr(harness, "select_scenarios", lambda items, _selected: items)
    monkeypatch.setattr(harness, "run_single_scenario", lambda **_k: pytest.fail("must not run"))
    args = _resume_args("run-stop")
    args.stop_after_step = 99
    args.no_stop_after_step = False

    assert harness.cmd_resume(args) == harness.EXIT_CONFIG_ERROR
    assert (run_dir / "run_summary.json").read_text() == before
    assert not (run_dir / "report.md").exists()


def test_cmd_resume_allows_missing_checkpoint_flags(tmp_path, monkeypatch) -> None:
    output_root = tmp_path / ".harness" / "runs"
    run_dir = output_root / "run-2"
    scenario_dir = run_dir / "scenarios" / "ent-default"
    scenario_dir.mkdir(parents=True)
    write_json(
        scenario_dir / "checkpoint.json",
        {
            "failed_step": 4,
            "last_successful_step": 3,
            "org_alias": "harness-ent-default-2",
        },
    )

    monkeypatch.setattr(harness, "DEFAULT_OUTPUT_ROOT", output_root)
    monkeypatch.setattr(harness, "load_cci", lambda _path: {})
    monkeypatch.setattr(harness, "load_default_flags", lambda _cci: {"commerce": True})
    monkeypatch.setattr(harness, "load_prepare_steps", lambda _cci, _flow: [])
    monkeypatch.setattr(harness, "load_scenarios_from_file", lambda _path: [{"scenario_id": "ent-default", "flag_overrides": {}}])
    monkeypatch.setattr(harness, "select_scenarios", lambda items, _selected: items)
    monkeypatch.setattr(harness, "compose_flags", lambda _defaults, _overrides: {"commerce": False})
    monkeypatch.setattr(
        harness,
        "run_single_scenario",
        lambda **_kwargs: {"status": "success", "scenario_id": "ent-default"},
    )
    monkeypatch.setattr(harness, "write_analysis_artifacts", lambda *_args, **_kwargs: {})
    monkeypatch.setattr(harness, "write_agent_summary", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(harness, "render_report", lambda *_args, **_kwargs: "ok")

    exit_code = harness.cmd_resume(_resume_args("run-2"))
    assert exit_code == harness.EXIT_SUCCESS


@pytest.mark.parametrize("sibling, resumed, overall, code", [
    ("paused", "success", "paused", 0),
    ("failed", "paused", "failed", 4),
    ("success", "paused", "paused", 4),
    ("paused", "failed", "failed", 10),
    ("success", "success", "success", 0),
])
def test_resume_reports_whole_matrix_but_exits_for_selected_scenario(
    tmp_path, monkeypatch, sibling, resumed, overall, code,
) -> None:
    run_dir = tmp_path / "run-matrix"
    scenario_dir = run_dir / "scenarios" / "ent-default"
    scenario_dir.mkdir(parents=True)
    write_json(scenario_dir / "checkpoint.json", {"org_alias": "worker-org", "resume_from_step": 2})
    write_json(run_dir / "run_summary.json", {"run_id": run_dir.name, "scenario_results": [
        {"scenario_id": "ent-default", "status": "paused"},
        {"scenario_id": "dev-default", "status": sibling},
    ]})
    monkeypatch.setattr(harness, "DEFAULT_OUTPUT_ROOT", tmp_path)
    monkeypatch.setattr(harness, "load_cci", lambda _path: {})
    monkeypatch.setattr(harness, "load_prepare_steps", lambda *_: [])
    monkeypatch.setattr(harness, "load_scenarios_from_file", lambda _path: [{"scenario_id": "ent-default"}])
    monkeypatch.setattr(harness, "run_single_scenario", lambda **_: {"scenario_id": "ent-default", "status": resumed})
    monkeypatch.setattr(harness, "write_analysis_artifacts", lambda *_: {})
    monkeypatch.setattr(harness, "write_agent_summary", lambda *_: None)
    monkeypatch.setattr(harness, "render_report", lambda *_: "report")
    assert harness.cmd_resume(_resume_args(run_dir.name)) == code
    assert load_json(run_dir / "run_summary.json")["status"] == overall


@pytest.mark.parametrize("checkpoint_id, run_id, scenario_id", [
    (None, "00D000000000000AAA", "00D000000000000AAA"),
    ("00D000000000001", "00D000000000000AAA", "00D000000000000AAA"),
    ("00D000000000000", "00D000000000000AAA", "00D000000000000AAB"),
    ("00D000000000000", None, "00D000000000000"),
])
def test_resume_rejects_drift_in_adopted_id(tmp_path, monkeypatch, checkpoint_id, run_id, scenario_id) -> None:
    run_dir = tmp_path / "run-adopt-drift"
    scenario_dir = run_dir / "scenarios" / "ent-default"
    scenario_dir.mkdir(parents=True)
    checkpoint = {"org_alias": "worker-org", "resume_from_step": 2}
    if checkpoint_id is not None:
        checkpoint["adopted_org_id"] = checkpoint_id
    write_json(scenario_dir / "checkpoint.json", checkpoint)
    write_json(run_dir / "run_manifest.json", {"adopted_org_id": run_id})
    write_json(scenario_dir / "scenario_manifest.json", {"adopted_org_id": scenario_id})
    monkeypatch.setattr(harness, "DEFAULT_OUTPUT_ROOT", tmp_path)
    monkeypatch.setattr(harness, "load_cci", lambda _path: {})
    monkeypatch.setattr(harness, "load_prepare_steps", lambda *_: [])
    monkeypatch.setattr(harness, "load_scenarios_from_file", lambda _path: [{"scenario_id": "ent-default"}])
    monkeypatch.setattr(harness, "run_single_scenario", lambda **_: pytest.fail("attempted resume"))
    assert harness.cmd_resume(_resume_args(run_dir.name)) == harness.EXIT_RESUME_BLOCKED


def test_cmd_resume_preserves_adopted_org_identity_and_never_requests_cleanup(tmp_path, monkeypatch) -> None:
    output_root = tmp_path / "runs"
    run_dir = output_root / "run-adopt-resume"
    scenario_dir = run_dir / "scenarios" / "ent-default"
    scenario_dir.mkdir(parents=True)
    write_json(run_dir / "run_manifest.json", {"adopted_org_id": "00D000000000000AAA"})
    write_json(scenario_dir / "scenario_manifest.json", {"adopted_org_id": "00D000000000000"})
    write_json(scenario_dir / "checkpoint.json", {
        "failed_step": 4, "last_successful_step": 3, "org_alias": "worker-org",
        "org_shape": "ent", "effective_flags": {}, "adopted_org_id": "00D000000000000AAA",
        "consumed_stop_after_step": True,
    })
    monkeypatch.setattr(harness, "DEFAULT_OUTPUT_ROOT", output_root)
    monkeypatch.setattr(harness, "load_cci", lambda _path: {})
    monkeypatch.setattr(harness, "load_default_flags", lambda _cci: {})
    monkeypatch.setattr(harness, "load_prepare_steps", lambda *_a: [])
    monkeypatch.setattr(harness, "load_scenarios_from_file", lambda _path: [{"scenario_id": "ent-default", "org_shape": "ent", "flag_overrides": {}}])
    monkeypatch.setattr(harness, "select_scenarios", lambda items, _selected: items)
    calls = []
    monkeypatch.setattr(harness, "run_single_scenario", lambda **kwargs: calls.append(kwargs) or {"status": "success", "scenario_id": "ent-default"})
    monkeypatch.setattr(harness, "write_analysis_artifacts", lambda *_a, **_k: {})
    monkeypatch.setattr(harness, "write_agent_summary", lambda *_a, **_k: None)
    monkeypatch.setattr(harness, "render_report", lambda *_a, **_k: "report")
    assert harness.cmd_resume(_resume_args("run-adopt-resume")) == harness.EXIT_SUCCESS
    assert calls[0]["keep_orgs"] is True
    assert calls[0]["adopt_scratch_id"] == "00D000000000000AAA"
    assert calls[0]["no_stop_after_step"] is False


def test_cmd_resume_blocks_when_org_shape_drifted_from_checkpoint(tmp_path, monkeypatch) -> None:
    output_root = tmp_path / ".harness" / "runs"
    run_dir = output_root / "run-shape-drift"
    scenario_dir = run_dir / "scenarios" / "ent-default"
    scenario_dir.mkdir(parents=True)
    write_json(
        scenario_dir / "checkpoint.json",
        {
            "failed_step": 4,
            "last_successful_step": 3,
            "org_alias": "harness-ent-default-3",
            "org_shape": "dev",
            "effective_flags": {"commerce": True},
        },
    )

    monkeypatch.setattr(harness, "DEFAULT_OUTPUT_ROOT", output_root)
    monkeypatch.setattr(harness, "load_cci", lambda _path: {})
    monkeypatch.setattr(harness, "load_default_flags", lambda _cci: {"commerce": True})
    monkeypatch.setattr(harness, "load_prepare_steps", lambda _cci, _flow: [])
    monkeypatch.setattr(
        harness,
        "load_scenarios_from_file",
        lambda _path: [{"scenario_id": "ent-default", "org_shape": "ent", "flag_overrides": {}}],
    )
    monkeypatch.setattr(harness, "select_scenarios", lambda items, _selected: items)
    monkeypatch.setattr(harness, "compose_flags", lambda _defaults, _overrides: {"commerce": True})

    exit_code = harness.cmd_resume(_resume_args("run-shape-drift"))
    assert exit_code == harness.EXIT_RESUME_BLOCKED


def test_cmd_resume_blocks_when_prepare_steps_signature_drifted(tmp_path, monkeypatch) -> None:
    output_root = tmp_path / ".harness" / "runs"
    run_dir = output_root / "run-step-drift"
    scenario_dir = run_dir / "scenarios" / "ent-default"
    scenario_dir.mkdir(parents=True)
    write_json(
        scenario_dir / "checkpoint.json",
        {
            "failed_step": 4,
            "last_successful_step": 3,
            "org_alias": "harness-ent-default-4",
            "org_shape": "ent",
            "effective_flags": {"commerce": True},
        },
    )
    write_json(
        run_dir / "run_manifest.json",
        {
            "prepare_steps_signature": [
                {"step_number": 1, "target_type": "flow", "target_name": "prepare_core", "when": None}
            ]
        },
    )

    class _Step:
        def __init__(self, number: int, target_name: str):
            self.step_number = number
            self.target_type = "flow"
            self.target_name = target_name
            self.when = None

    monkeypatch.setattr(harness, "DEFAULT_OUTPUT_ROOT", output_root)
    monkeypatch.setattr(harness, "load_cci", lambda _path: {})
    monkeypatch.setattr(harness, "load_default_flags", lambda _cci: {"commerce": True})
    monkeypatch.setattr(harness, "load_prepare_steps", lambda _cci, _flow: [_Step(1, "prepare_different")])
    monkeypatch.setattr(
        harness,
        "load_scenarios_from_file",
        lambda _path: [{"scenario_id": "ent-default", "org_shape": "ent", "flag_overrides": {}}],
    )
    monkeypatch.setattr(harness, "select_scenarios", lambda items, _selected: items)
    monkeypatch.setattr(harness, "compose_flags", lambda _defaults, _overrides: {"commerce": True})

    exit_code = harness.cmd_resume(_resume_args("run-step-drift"))
    assert exit_code == harness.EXIT_RESUME_BLOCKED


@pytest.mark.parametrize("command", ["run", "resume"])
@pytest.mark.parametrize("key, value", [("options", {"a": 1}), ("ignore_failure", True), ("ui_options", {"a": {}})])
def test_a_step_setting_the_runners_would_drop_stops_before_any_org(tmp_path, monkeypatch, capsys, command, key, value) -> None:
    output_root = tmp_path / "runs"
    if command == "resume":
        # No checkpoint: a resume that got past the step loader would report that instead.
        (output_root / "run-x").mkdir(parents=True)
    cci = {"project": {"custom": {}}, "flows": {"prepare_rlm_org": {"steps": {1: {"task": "one", key: value}}}}}
    monkeypatch.setattr(harness, "DEFAULT_OUTPUT_ROOT", output_root)
    monkeypatch.setattr(harness, "load_cci", lambda _path: cci)
    monkeypatch.setattr(harness, "apply_to_environ", lambda _path: [])
    monkeypatch.setattr(harness, "run_single_scenario", lambda **_kwargs: pytest.fail("reached the scenario"))

    assert harness.main([command, "--run-id", "run-x", "--scenario", "ent-default"]) == harness.EXIT_CONFIG_ERROR
    assert f"Configuration error: prepare_rlm_org step 1 (one) sets {key}." in capsys.readouterr().err


def test_a_configuration_error_leaves_the_run_id_free_for_a_retry(tmp_path, monkeypatch, capsys) -> None:
    broken = {"project": {"custom": {}}, "flows": {"prepare_rlm_org": {"steps": {1: {"task": "one", "options": {}}}}}}
    fixed = {"project": {"custom": {}}, "flows": {"prepare_rlm_org": {"steps": {1: {"task": "one"}}}}}
    output_root = tmp_path / "runs"
    monkeypatch.setattr(harness, "DEFAULT_OUTPUT_ROOT", output_root)
    monkeypatch.setattr(harness, "apply_to_environ", lambda _path: [])
    monkeypatch.setattr(harness, "run_single_scenario", lambda **_kwargs: {"status": "success", "scenario_id": "ent-default"})
    monkeypatch.setattr(harness, "write_analysis_artifacts", lambda *_args, **_kwargs: {})
    monkeypatch.setattr(harness, "write_agent_summary", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(harness, "render_report", lambda *_args, **_kwargs: "ok")
    command = ["run", "--run-id", "run-x", "--scenario"]

    monkeypatch.setattr(harness, "load_cci", lambda _path: broken)
    assert harness.main([*command, "ent-default"]) == harness.EXIT_CONFIG_ERROR
    monkeypatch.setattr(harness, "load_cci", lambda _path: fixed)
    assert harness.main([*command, "no-such-scenario"]) == harness.EXIT_CONFIG_ERROR
    assert not (output_root / "run-x").exists()

    assert harness.main([*command, "ent-default"]) == harness.EXIT_SUCCESS
    assert (output_root / "run-x" / "run_manifest.json").exists()
    capsys.readouterr()


def test_a_run_started_before_the_step_check_still_resumes(tmp_path, monkeypatch) -> None:
    # The signature as older harness versions wrote it: these four keys, for the real build flow.
    steps = load_prepare_steps(harness.load_cci(harness.CCI_FILE))
    signature = [
        {"step_number": s.step_number, "target_type": s.target_type, "target_name": s.target_name, "when": s.when}
        for s in steps
    ]
    run_dir = tmp_path / "runs" / "run-old"
    (run_dir / "scenarios" / "ent-default").mkdir(parents=True)
    write_json(run_dir / "run_manifest.json", {"prepare_steps_signature": signature})
    write_json(
        run_dir / "scenarios" / "ent-default" / "checkpoint.json",
        {"failed_step": 7, "last_successful_step": 6, "org_alias": "old-org"},
    )
    calls = []
    monkeypatch.setattr(harness, "DEFAULT_OUTPUT_ROOT", tmp_path / "runs")
    monkeypatch.setattr(
        harness, "load_scenarios_from_file", lambda _path: [{"scenario_id": "ent-default", "flag_overrides": {}}]
    )
    monkeypatch.setattr(
        harness,
        "run_single_scenario",
        lambda **kwargs: calls.append(kwargs) or {"status": "success", "scenario_id": "ent-default"},
    )
    monkeypatch.setattr(harness, "write_analysis_artifacts", lambda *_args, **_kwargs: {})
    monkeypatch.setattr(harness, "write_agent_summary", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(harness, "render_report", lambda *_args, **_kwargs: "ok")

    assert harness.cmd_resume(_resume_args("run-old")) == harness.EXIT_SUCCESS
    assert [(c["resume_from_step"], c["prepare_steps"]) for c in calls] == [(7, steps)]


def test_cmd_report_rewrites_human_readable_artifacts(tmp_path, monkeypatch) -> None:
    output_root = tmp_path / ".harness" / "runs"
    run_dir = output_root / "run-report"
    run_dir.mkdir(parents=True)
    write_json(
        run_dir / "run_summary.json",
        {"run_id": "run-report", "status": "success", "scenario_results": []},
    )

    captured_summary = {}

    def _write_agent_summary(path, summary):
        captured_summary["path"] = path
        captured_summary["summary"] = summary
        (path / "agent_summary.md").write_text("fresh summary", encoding="utf-8")

    monkeypatch.setattr(harness, "DEFAULT_OUTPUT_ROOT", output_root)
    monkeypatch.setattr(harness, "write_all_build_provenance", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(harness, "write_analysis_artifacts", lambda *_args, **_kwargs: {"optimization_recommendations": {}})
    monkeypatch.setattr(harness, "write_agent_summary", _write_agent_summary)
    monkeypatch.setattr(harness, "render_report", lambda *_args, **_kwargs: "fresh report")

    exit_code = harness.cmd_report(_report_args("run-report"))

    assert exit_code == harness.EXIT_SUCCESS
    assert captured_summary["path"] == run_dir
    assert (run_dir / "report.md").read_text(encoding="utf-8") == "fresh report"
    assert (run_dir / "agent_summary.md").read_text(encoding="utf-8") == "fresh summary"


def test_profiles_lists_only_profiles_and_says_what_is_not_tested(tmp_path, capsys, monkeypatch) -> None:
    monkeypatch.setattr(harness, "apply_to_environ", lambda _path: [])
    path = tmp_path / "scenarios.json"
    tested = {"date": "2026-12-24", "commit": "abc1234", "release": "264"}
    base = {"org_shape": "ent", "notes": "n", "in_matrix": False}
    write_json(path, {"scenarios": [
        {"scenario_id": "in-the-matrix", "org_shape": "ent"},
        {**base, "scenario_id": "one", "flag_overrides": {"ux": False}, "tested": None},
        {**base, "scenario_id": "two", "flag_overrides": {}, "tested": tested},
    ]})
    assert harness.main(["profiles", "--scenarios-file", str(path)]) == harness.EXIT_SUCCESS
    out = capsys.readouterr().out
    assert "in-the-matrix" not in out
    assert "ux false" in out and "tested: not tested" in out
    assert "tested: commit abc1234, date 2026-12-24, release 264" in out


def test_profiles_lists_a_record_of_a_branch_build(tmp_path, capsys, monkeypatch) -> None:
    monkeypatch.setattr(harness, "apply_to_environ", lambda _path: [])
    path = tmp_path / "scenarios.json"
    write_json(path, {"scenarios": [{
        "scenario_id": "one", "org_shape": "ent", "in_matrix": False, "flag_overrides": {},
        "tested": {"release": "264", "date": "2026-12-23", "branch_commit": "0123456789", "pull_request": 7},
    }]})
    assert harness.main(["profiles", "--scenarios-file", str(path)]) == harness.EXIT_SUCCESS
    out = capsys.readouterr().out
    assert "branch commit 0123456789" in out and "pull request 7" in out


def _git(repo, *args, check=False) -> subprocess.CompletedProcess:
    return subprocess.run(["git", *args], cwd=str(repo), capture_output=True, text=True, check=check)


def _tested_record_problem(tested) -> str:
    """What is wrong with the form of a `tested` record, or "". Needs no git history."""
    if {"release", "date"} - set(tested):
        return "needs a release and a date"
    if ("commit" in tested) == ("branch_commit" in tested):
        return "needs a commit (on main) or a branch_commit, not both"
    commit = tested.get("commit", tested.get("branch_commit"))
    if not re.fullmatch(r"[0-9a-f]{9,40}", str(commit)):
        return f"{commit!r} is not a commit SHA of 9 characters or more"
    if "branch_commit" in tested:
        # A squash merge leaves this commit out of main, so the record names the pull request that has it.
        number = tested.get("pull_request")
        return "" if isinstance(number, int) and number > 0 else "branch_commit needs its pull_request number"
    return ""


def _not_on_main(commit, repo) -> str:
    """Why `commit` is not on main, or "". Skips the test when this clone lacks the history to tell.

    The required check always has it: tests/test_pr_gate.py holds its checkout to the full history.
    """
    # In a contributor's clone origin is the fork, whose main can be old; this repository is upstream.
    mains = [ref for ref in ("upstream/main", "origin/main")
             if _git(repo, "rev-parse", "--verify", "--quiet", ref).returncode == 0]
    if not mains:
        pytest.skip("this clone has no upstream/main or origin/main to look for the commit on")
    if any(_git(repo, "merge-base", "--is-ancestor", commit, ref).returncode == 0 for ref in mains):
        return ""
    if _git(repo, "rev-parse", "--is-shallow-repository").stdout.strip() == "true":
        pytest.skip(f"this clone is shallow, so commit {commit} may be on main before its history starts")
    return (
        f"commit {commit} is not on {' or '.join(mains)}. Fetch this repository's main first; if it is still "
        "not there, record a build of a branch as branch_commit and pull_request"
    )


def _tested_records() -> dict:
    scenarios = load_json(harness.DEFAULT_SCENARIOS_FILE)["scenarios"]
    return {item["scenario_id"]: item["tested"] for item in scenarios if item.get("tested")}


def test_every_tested_record_says_what_was_tested() -> None:
    problems = {name: _tested_record_problem(tested) for name, tested in _tested_records().items()}
    assert problems
    assert {name: problem for name, problem in problems.items() if problem} == {}


def test_every_tested_commit_is_on_main() -> None:
    commits = {name: tested["commit"] for name, tested in _tested_records().items() if "commit" in tested}
    problems = {name: _not_on_main(commit, harness.ROOT) for name, commit in commits.items()}
    assert {name: problem for name, problem in problems.items() if problem} == {}


def test_a_tested_record_has_one_of_the_two_forms() -> None:
    def problem(**fields) -> str:
        return _tested_record_problem({"release": "264", "date": "2026-12-23", **fields})

    sha = "0123456789"
    assert problem(commit=sha) == ""
    assert problem(branch_commit=sha, pull_request=7) == ""
    assert "pull_request" in problem(branch_commit=sha)
    for name in ("commit", "branch_commit"):
        assert "not a commit SHA" in problem(**{name: "main", "pull_request": 7})
    assert "not both" in problem(commit=sha, branch_commit=sha, pull_request=7)
    assert "release" in _tested_record_problem({"commit": sha})


def test_a_tested_record_may_not_name_a_branch_commit_as_if_it_were_on_main(tmp_path) -> None:
    def commit(message: str) -> str:
        _git(tmp_path, "commit", "-q", "--allow-empty", "-m", message, check=True)
        return _git(tmp_path, "rev-parse", "HEAD", check=True).stdout.strip()

    def problem(commit: str) -> str:
        try:
            return _not_on_main(commit, tmp_path)
        except pytest.skip.Exception as skipped:  # else a wrong skip would skip this test too, and hide itself
            return f"skipped: {skipped}"

    _git(tmp_path, "init", "-q", check=True)
    old_main = commit("an old main")
    on_main = commit("main")
    on_branch = commit("branch")
    assert problem(on_main).startswith("skipped: this clone has no upstream/main or origin/main")

    _git(tmp_path, "update-ref", "refs/remotes/origin/main", on_main, check=True)
    assert problem(on_main) == ""
    assert "is not on origin/main" in problem(on_branch)
    assert "is not on origin/main" in problem("0" * 40)
    # A fork's clone: origin/main is behind, upstream/main is this repository's.
    _git(tmp_path, "update-ref", "refs/remotes/origin/main", old_main, check=True)
    assert "not on origin/main" in problem(on_main)
    _git(tmp_path, "update-ref", "refs/remotes/upstream/main", on_main, check=True)
    assert problem(on_main) == ""
    assert "not on upstream/main or origin/main" in problem(on_branch)

    # A shallow clone still finds what its history holds, and cannot judge what came before.
    _git(tmp_path, "update-ref", "-d", "refs/remotes/origin/main", check=True)
    (tmp_path / ".git" / "shallow").write_text(on_main + "\n", encoding="utf-8")
    assert problem(on_main) == ""
    assert problem(old_main).startswith("skipped: this clone is shallow")


def test_profiles_show_prints_lines_for_project_custom(capsys, monkeypatch) -> None:
    monkeypatch.setattr(harness, "apply_to_environ", lambda _path: [])
    scenarios = load_json(harness.DEFAULT_SCENARIOS_FILE)["scenarios"]
    profiles = [item for item in scenarios if item.get("in_matrix") is False]
    assert profiles
    for profile in profiles:
        assert harness.main(["profiles", "--show", profile["scenario_id"]]) == harness.EXIT_SUCCESS
        assert yaml.safe_load(capsys.readouterr().out) == profile["flag_overrides"]


def test_profiles_show_refuses_a_matrix_scenario(capsys, monkeypatch) -> None:
    monkeypatch.setattr(harness, "apply_to_environ", lambda _path: [])
    assert harness.main(["profiles", "--show", "ent-default"]) == harness.EXIT_CONFIG_ERROR
    assert "ent-no-brand" in capsys.readouterr().err


_SIGNED_UP_ID = "00D000000000001AAA"
_REUSED_ID = "00D000000000002AAA"

# Stands in for `cci`, for `sf` and for the Python that reads CumulusCI's registration. The file `org` holds
# the id of the org the alias names now; `commands` lists the calls that would act on it.
_STAND_IN = """#!{python}
import json, os, sys
from pathlib import Path
state, name, args = Path({state!r}), os.path.basename(sys.argv[0]), sys.argv[1:]
org_id = (state / "org").read_text()
if name == "sf":
    print(json.dumps({{"status": 0, "result": {{"id": org_id, "records": [{{"Id": org_id}}]}}}}))
elif name == "registration":
    print(json.dumps({{"live": True, "org_id": org_id}}))
elif args[:2] == ["org", "info"]:
    print("org_id  " + org_id)
else:
    with (state / "commands").open("a") as log:
        log.write(" ".join(args[:3 if args[0] == "task" else 2]) + "\\n")
    if args[:3] == ["task", "run", "second"] and not (state / "failed").exists():
        (state / "failed").touch()
        sys.exit(1)
"""


@pytest.mark.parametrize("org_now, exit_code, target, commands", [
    (_SIGNED_UP_ID, harness.EXIT_SUCCESS, None, ["task run second", "org scratch_delete"]),
    (_REUSED_ID, harness.EXIT_RESUME_BLOCKED, "org_identity_mismatch", []),
])
def test_a_failed_build_resumes_only_on_the_org_it_signed_up(
    tmp_path, monkeypatch, org_now, exit_code, target, commands,
) -> None:
    """The org expired after the build failed, and a fresh scratch org took its alias in both registries.

    From the command line down, with stand-in programs: `resume` must run no step on that org and must not delete it."""
    state, programs = tmp_path / "state", tmp_path / "bin"
    state.mkdir()
    programs.mkdir()
    for name in ("cci", "sf", "registration"):
        program = programs / name
        program.write_text(_STAND_IN.format(python=sys.executable, state=str(state)), encoding="utf-8")
        program.chmod(0o755)
    monkeypatch.setenv("PATH", f"{programs}{os.pathsep}/usr/bin{os.pathsep}/bin")
    monkeypatch.setenv("RLM_CCI_PYTHON", str(programs / "registration"))
    # conftest.py stubs both reads for the other tests.
    monkeypatch.setattr(scenario_runner, "display_org_id", org_identity.display_org_id)
    monkeypatch.setattr(scenario_runner, "check_cci_binding", org_identity.check_cci_binding)
    project = tmp_path / "project"
    project.mkdir()
    monkeypatch.setattr(scenario_runner, "prepare_scenario_project_root", lambda **_: project)
    monkeypatch.setattr(scenario_runner, "cleanup_scenario_project_root", lambda _: None)
    monkeypatch.setattr(harness, "DEFAULT_OUTPUT_ROOT", tmp_path / "runs")
    monkeypatch.setattr(harness, "load_cci", lambda _path: {"project": {"name": "demo"}})
    monkeypatch.setattr(harness, "load_default_flags", lambda _cci: {})
    monkeypatch.setattr(harness, "load_prepare_steps", lambda *_a: [
        Step(1, "task", "first", None), Step(2, "task", "second", None),
    ])
    monkeypatch.setattr(harness, "load_scenarios_from_file", lambda _path: [{"scenario_id": "ent-default", "org_shape": "ent"}])

    (state / "org").write_text(_SIGNED_UP_ID)
    run_args = _run_args("run-reused")
    run_args.scenario = ["ent-default"]
    assert harness.cmd_run(run_args) == harness.EXIT_BUILD_FAILED
    checkpoint = tmp_path / "runs" / "run-reused" / "scenarios" / "ent-default" / "checkpoint.json"
    assert load_json(checkpoint)["org_id"] == _SIGNED_UP_ID
    assert (state / "commands").read_text().splitlines() == ["org scratch", "task run first", "task run second"]

    (state / "commands").write_text("")
    (state / "org").write_text(org_now)
    assert harness.cmd_resume(_resume_args("run-reused")) == exit_code
    assert (state / "commands").read_text().splitlines() == commands
    result = load_json(tmp_path / "runs" / "run-reused" / "run_summary.json")["scenario_results"][0]
    assert result["failed_target"] == target
