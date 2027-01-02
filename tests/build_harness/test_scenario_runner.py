"""Scenario orchestration and policy tests using isolated files and stubbed commands.

Covers ``summarize_policy``, the stamp environment and start-dirty sampling, and
``run_single_scenario`` with ``run_command`` and the org probes faked.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

from scripts.build_harness.harness.execution import PreflightFailure, run_command
from scripts.build_harness.harness.io import write_json
from scripts.build_harness.harness.config import Step
from scripts.build_harness.harness import org_identity, scenario_runner
from scripts.build_harness.harness.scenario_runner import summarize_policy
from tests.build_harness.conftest import STUB_ORG_ID


class TestSummarizePolicy:
    """Policy dicts flow into agent_summary.md and must have stable keys."""

    REQUIRED_KEYS = {"recommended_action", "operator_message", "confidence"}

    def test_success_returns_none_action(self) -> None:
        policy = summarize_policy(status="success", can_resume=False, failure_class="none", failed_step=None, retry_count=0)
        assert policy["recommended_action"] == "none"
        assert policy["confidence"] == "high"

    def test_transient_failure_with_resume_recommends_resume(self) -> None:
        policy = summarize_policy(status="failed", can_resume=True, failure_class="transient", failed_step=5, retry_count=0)
        assert policy["recommended_action"] == "resume"
        assert "step 5" in policy["operator_message"]

    def test_unknown_failure_with_resume_recommends_resume(self) -> None:
        policy = summarize_policy(status="failed", can_resume=True, failure_class="unknown", failed_step=3, retry_count=1)
        assert policy["recommended_action"] == "resume"

    def test_transient_with_too_many_retries_falls_through(self) -> None:
        policy = summarize_policy(status="failed", can_resume=True, failure_class="transient", failed_step=5, retry_count=2)
        assert policy["recommended_action"] == "resume"
        assert policy["confidence"] == "low"

    def test_deterministic_failure_requires_manual_fix(self) -> None:
        policy = summarize_policy(status="failed", can_resume=True, failure_class="deterministic", failed_step=5, retry_count=0)
        assert policy["recommended_action"] == "manual_fix_required"
        assert policy["confidence"] == "high"

    def test_no_resume_no_deterministic_recommends_rerun_full(self) -> None:
        policy = summarize_policy(status="failed", can_resume=False, failure_class="unknown", failed_step=5, retry_count=3)
        assert policy["recommended_action"] == "rerun_full"

    @pytest.mark.parametrize("status,can_resume,failure_class", [
        ("success", False, "none"),
        ("failed", True, "transient"),
        ("failed", True, "deterministic"),
        ("failed", False, "unknown"),
        ("resume_blocked", False, "deterministic"),
    ])
    def test_all_branches_return_required_keys(self, status: str, can_resume: bool, failure_class: str) -> None:
        policy = summarize_policy(status=status, can_resume=can_resume, failure_class=failure_class, failed_step=1, retry_count=0)
        assert set(policy.keys()) == self.REQUIRED_KEYS


class TestWriteJson:
    """``write_json`` persists scenario progress to disk."""

    def test_writes_valid_json(self, tmp_path) -> None:
        path = tmp_path / "checkpoint.json"
        payload = {"scenario_id": "base", "last_successful_step": 5}
        write_json(path, payload)
        loaded = json.loads(path.read_text())
        assert loaded == payload

    def test_overwrites_existing_checkpoint(self, tmp_path) -> None:
        path = tmp_path / "checkpoint.json"
        write_json(path, {"step": 1})
        write_json(path, {"step": 2})
        loaded = json.loads(path.read_text())
        assert loaded["step"] == 2


def _base_scenario() -> dict:
    return {
        "scenario_id": "ent-default",
        "org_shape": "ent",
        "days": 1,
        "flag_overrides": {},
    }


@pytest.mark.parametrize("requested_id, registered_id, displayed_id, expected_status", [
    ("00D000000000000AAA", "00D000000000000AAA", "00D000000000000AAA", "success"),
    ("00D000000000000", "00D000000000000AAA", "00D000000000000AAA", "success"),
    ("00D000000000000AAA", "00D000000000000", "00D000000000000", "success"),
    ("00D000000000000AAA", None, "00D000000000000AAA", "failed"),
    ("00D000000000000AAA", "00D000000000000AAA", "00D000000000000AAB", "failed"),
    ("00D000000000000", "00D000000000000AAA", "00D000000000000AAB", "failed"),
    ("00D000000000000", "00D000000000001", "00D000000000000AAA", "failed"),
    ("00D000000000000", "00D000000000000", "TOKEN-CANARY", "failed"),
])
def test_adoption_checks_cci_scratch_registration_and_sf_identity_before_build(
    tmp_path, monkeypatch, requested_id, registered_id, displayed_id, expected_status,
) -> None:
    run_dir = tmp_path / "runs" / "run-adopt"
    run_dir.mkdir(parents=True)
    project_root = run_dir / "scenarios" / "ent-default" / "cci_project"
    monkeypatch.setattr(scenario_runner, "compose_flags", lambda _d, _o: {"demo": True})
    monkeypatch.setattr(scenario_runner, "prepare_scenario_project_root", lambda **_k: project_root)
    monkeypatch.setattr(scenario_runner, "cleanup_scenario_project_root", lambda _r: None)
    monkeypatch.setattr(scenario_runner, "write_build_provenance", lambda **_k: None)
    monkeypatch.setattr(scenario_runner, "verify_project_flags", lambda *_a: None)
    monkeypatch.setattr(scenario_runner, "evaluate_when", lambda *_a, **_k: True)

    identity_calls = []

    def _subprocess_run(command, **_kwargs):
        identity_calls.append(command)
        if command[1:2] == ["-c"]:
            payload = {"registered_scratch": registered_id is not None, "org_id": registered_id}
        else:
            payload = {"result": {"id": displayed_id}}
        return subprocess.CompletedProcess(command, 0, stdout=json.dumps(payload), stderr="")

    monkeypatch.setattr(org_identity.subprocess, "run", _subprocess_run)
    commands = []

    def _run_command(_root, command, *_a, **_kw):
        commands.append(list(command))
        return {"duration_seconds": 0.1, "exit_code": 0, "failure_signature": "", "failure_class": "none", "tail": []}

    monkeypatch.setattr(scenario_runner, "run_command", _run_command)
    result = scenario_runner.run_single_scenario(
        root=tmp_path, scenario=_base_scenario(), run_dir=run_dir,
        prepare_steps=[Step(step_number=1, target_type="task", target_name="first", when=None)],
        default_flags={"demo": True}, base_cci={"project": {"name": "rlm-base"}},
        skip_validate=True, keep_orgs=False, is_resume=False, adopt_scratch_id=requested_id,
    )

    assert result["status"] == expected_status
    assert len(identity_calls) == 2
    assert not any(command[:3] in (["cci", "org", "scratch"], ["cci", "org", "info"]) for command in commands)
    if expected_status == "failed":
        assert commands == []
        assert result["failed_target"] == "org_adoption:identity_check"
        assert "TOKEN-CANARY" not in json.dumps(result)
        assert "TOKEN-CANARY" not in (project_root.parent / "step_results.jsonl").read_text()
    else:
        assert commands == [["cci", "task", "run", "first", "--org", result["org_alias"]]]
        scenario_dir = run_dir / "scenarios" / "ent-default"
        marker = json.loads((scenario_dir / "signup-complete.json").read_text())
        checkpoint = json.loads((scenario_dir / "checkpoint.json").read_text())
        assert marker["adopted_org_id"] == checkpoint["adopted_org_id"] == requested_id


@pytest.mark.parametrize("is_resume, probe_error, status, can_resume", [
    (True, subprocess.TimeoutExpired("sf", 45), "resume_blocked", True),
    (True, OSError("sf missing"), "resume_blocked", True),
    (False, subprocess.TimeoutExpired("sf", 45), "failed", False),
])
def test_adoption_probe_that_cannot_run_blocks_resume_instead_of_failing(
    tmp_path, monkeypatch, is_resume, probe_error, status, can_resume,
) -> None:
    run_dir = tmp_path / "runs" / "run-adopt"
    scenario_dir = run_dir / "scenarios" / "ent-default"
    scenario_dir.mkdir(parents=True)
    project_root = scenario_dir / "cci_project"
    monkeypatch.setattr(scenario_runner, "compose_flags", lambda _d, _o: {"demo": True})
    monkeypatch.setattr(scenario_runner, "prepare_scenario_project_root", lambda **_k: project_root)
    monkeypatch.setattr(scenario_runner, "cleanup_scenario_project_root", lambda _r: None)
    monkeypatch.setattr(scenario_runner, "write_build_provenance", lambda **_k: None)
    monkeypatch.setattr(scenario_runner, "verify_project_flags", lambda *_a: None)
    monkeypatch.setattr(scenario_runner, "evaluate_when", lambda *_a, **_k: True)

    def _raise(*_a, **_k):
        raise probe_error

    monkeypatch.setattr(org_identity.subprocess, "run", _raise)
    result = scenario_runner.run_single_scenario(
        root=tmp_path, scenario=_base_scenario(), run_dir=run_dir,
        prepare_steps=[Step(step_number=1, target_type="task", target_name="first", when=None)],
        default_flags={"demo": True}, base_cci={"project": {"name": "rlm-base"}},
        skip_validate=True, keep_orgs=True, is_resume=is_resume, resume_from_step=1 if is_resume else None,
        existing_alias="harness-ent-default-1" if is_resume else None, adopt_scratch_id="00D000000000000AAA",
    )
    assert result["status"] == status
    assert result["can_resume"] is can_resume
    assert result["failed_target"] == "org_adoption:identity_check"


def test_adoption_confirmed_mismatch_stays_failed_on_resume(tmp_path, monkeypatch) -> None:
    def _run(command, **_kwargs):
        payload = {"registered_scratch": True, "org_id": "00D000000000000AAA"} if command[1:2] == ["-c"] \
            else {"result": {"id": "00D000000000000AAB"}}
        return subprocess.CompletedProcess(command, 0, stdout=json.dumps(payload), stderr="")

    monkeypatch.setattr(org_identity.subprocess, "run", _run)
    error, inconclusive = org_identity.check_adopted_org(tmp_path, "a", "sf-a", "00D000000000000AAA")
    assert error and not inconclusive


def test_cci_identity_check_imports_inside_try() -> None:
    script = org_identity._CCI_CHECK
    assert script.index("try:") < script.index("from cumulusci")


def test_run_single_scenario_materializes_org_before_prepare(tmp_path, monkeypatch) -> None:
    run_dir = tmp_path / "runs" / "run-1"
    run_dir.mkdir(parents=True)
    scenario_dir = run_dir / "scenarios" / "ent-default"
    project_root = scenario_dir / "cci_project"

    monkeypatch.setattr(scenario_runner, "compose_flags", lambda _defaults, _overrides: {"demo": True})
    monkeypatch.setattr(
        scenario_runner,
        "prepare_scenario_project_root",
        lambda **_kwargs: project_root,
    )
    monkeypatch.setattr(scenario_runner, "cleanup_scenario_project_root", lambda _root: None)
    monkeypatch.setattr(scenario_runner, "write_build_provenance", lambda **_kwargs: None)
    monkeypatch.setattr(scenario_runner, "evaluate_when", lambda *_args, **_kwargs: True)

    commands = []

    def _run_command(_root, command, *_args, **_kwargs):
        commands.append(list(command))
        return {
            "duration_seconds": 0.1,
            "exit_code": 0,
            "failure_signature": "",
            "failure_class": "none",
            "tail": [],
        }

    monkeypatch.setattr(scenario_runner, "run_command", _run_command)

    result = scenario_runner.run_single_scenario(
        root=tmp_path,
        scenario=_base_scenario(),
        run_dir=run_dir,
        prepare_steps=[Step(step_number=1, target_type="flow", target_name="prepare_core", when=None)],
        default_flags={"demo": True},
        base_cci={},
        skip_validate=True,
        keep_orgs=True,
        is_resume=False,
    )

    assert result["status"] == "success"
    assert commands[:3] == [
        ["cci", "org", "scratch", "ent", "harness-ent-default-1", "--days", "1"],
        ["cci", "org", "info", "harness-ent-default-1"],
        ["cci", "flow", "run", "prepare_core", "--org", "harness-ent-default-1"],
    ]

    step_results_path = run_dir / "scenarios" / "ent-default" / "step_results.jsonl"
    rows = [json.loads(line) for line in step_results_path.read_text(encoding="utf-8").splitlines()]
    assert rows[0]["phase"] == "org_create"
    assert rows[1]["phase"] == "org_materialize"
    assert rows[2]["phase"] == "prepare_step"
    assert json.loads((scenario_dir / "signup-complete.json").read_text()) == {
        "run_id": run_dir.name, "scenario_id": "ent-default", "org_alias": "harness-ent-default-1",
        "org_id": STUB_ORG_ID,
    }


def test_run_single_scenario_returns_deterministic_failure_for_materialize_error(tmp_path, monkeypatch) -> None:
    run_dir = tmp_path / "runs" / "run-2"
    run_dir.mkdir(parents=True)
    scenario_dir = run_dir / "scenarios" / "ent-default"
    project_root = scenario_dir / "cci_project"

    monkeypatch.setattr(scenario_runner, "compose_flags", lambda _defaults, _overrides: {"demo": True})
    monkeypatch.setattr(
        scenario_runner,
        "prepare_scenario_project_root",
        lambda **_kwargs: project_root,
    )
    monkeypatch.setattr(scenario_runner, "cleanup_scenario_project_root", lambda _root: None)

    call_count = {"n": 0}

    def _run_command(_root, _command, *_args, **_kwargs):
        call_count["n"] += 1
        if call_count["n"] == 1:
            return {
                "duration_seconds": 0.1,
                "exit_code": 0,
                "failure_signature": "",
                "failure_class": "none",
                "tail": [],
            }
        return {
            "duration_seconds": 0.1,
            "exit_code": 2,
            "failure_signature": "materialize failed",
            "failure_class": "unknown",
            "tail": [],
        }

    monkeypatch.setattr(scenario_runner, "run_command", _run_command)

    result = scenario_runner.run_single_scenario(
        root=tmp_path,
        scenario=_base_scenario(),
        run_dir=run_dir,
        prepare_steps=[],
        default_flags={"demo": True},
        base_cci={},
        skip_validate=True,
        keep_orgs=True,
        is_resume=False,
    )

    assert result["status"] == "failed"
    assert result["failure_phase"] == "org_materialize"
    assert result["failure_class"] == "deterministic"
    assert result["failed_target"] == "org_materialize:org_info"
    assert not (scenario_dir / "signup-complete.json").exists()


@pytest.mark.parametrize("failing_step", ["org_info", "stamp_git_commit"])
def test_no_file_of_a_run_holds_the_org_password(tmp_path, monkeypatch, failing_step) -> None:
    """A step that fails on the password row puts it into the signature, and the stamp's tail is kept too.

    The commands really run, through the real run_command. The value is invented.
    """
    run_dir = tmp_path / "runs" / "run-password"
    run_dir.mkdir(parents=True)
    script = tmp_path / "command.py"
    script.write_text(
        "import sys\n"
        "print('  \\x1b[1mpassword\\x1b[0m    Inv3nted#Value!42abc  ')\n"
        "sys.exit(int(sys.argv[1]))\n",
        encoding="utf-8",
    )
    real_run_command = scenario_runner.run_command

    def _run_command(root, command, log_path, **kwargs):
        name = "org_info" if command[:3] == ["cci", "org", "info"] else command[3]
        kwargs["cwd"] = tmp_path
        return real_run_command(root, [sys.executable, str(script), str(int(name == failing_step))], log_path, **kwargs)

    monkeypatch.setattr(scenario_runner, "run_command", _run_command)
    monkeypatch.setattr(scenario_runner, "probe_org", lambda *_args, **_kwargs: {"state": "present", "detail": ""})
    monkeypatch.setattr(scenario_runner, "prepare_scenario_project_root", lambda **_kwargs: tmp_path / "project")
    monkeypatch.setattr(scenario_runner, "cleanup_scenario_project_root", lambda _root: None)

    result = scenario_runner.run_single_scenario(
        root=tmp_path,
        scenario=_base_scenario(),
        run_dir=run_dir,
        prepare_steps=[Step(step_number=1, target_type="flow", target_name="stamp_git_commit", when=None)],
        default_flags={"demo": True},
        base_cci={},
        skip_validate=True,
        keep_orgs=True,
        is_resume=False,
    )

    assert result["status"] == "failed"
    assert result["failure_signature"].endswith("<redacted>")
    files = {path.name: path.read_text(encoding="utf-8") for path in run_dir.rglob("*") if path.is_file()}
    assert "<redacted>" in files["scenario.log"]
    rows = [json.loads(line) for line in files["step_results.jsonl"].splitlines()]
    assert rows[-1]["failure_signature"].endswith("<redacted>")
    if failing_step == "stamp_git_commit":
        assert rows[-1]["tail"][-1].endswith("<redacted>")
    assert not [name for name, text in files.items() if "Inv3nted" in text]


def test_run_single_scenario_uses_failed_step_retry_count_for_policy(tmp_path, monkeypatch) -> None:
    run_dir = tmp_path / "runs" / "run-3"
    run_dir.mkdir(parents=True)
    scenario_dir = run_dir / "scenarios" / "ent-default"
    project_root = scenario_dir / "cci_project"

    monkeypatch.setattr(scenario_runner, "compose_flags", lambda _defaults, _overrides: {"demo": True})
    monkeypatch.setattr(
        scenario_runner,
        "prepare_scenario_project_root",
        lambda **_kwargs: project_root,
    )
    monkeypatch.setattr(scenario_runner, "cleanup_scenario_project_root", lambda _root: None)
    monkeypatch.setattr(scenario_runner, "write_build_provenance", lambda **_kwargs: None)
    monkeypatch.setattr(scenario_runner, "evaluate_when", lambda *_args, **_kwargs: True)
    monkeypatch.setattr(scenario_runner, "probe_org", lambda *_args, **_kwargs: {"state": "present", "detail": ""})

    steps = [
        Step(step_number=1, target_type="task", target_name="first", when=None),
        Step(step_number=2, target_type="task", target_name="second", when=None),
    ]

    calls = {"step1_attempt": 0}

    def _run_command(_root, command, *_args, **_kwargs):
        if command[:3] == ["cci", "org", "scratch"] or command[:3] == ["cci", "org", "info"]:
            return {
                "duration_seconds": 0.1,
                "exit_code": 0,
                "failure_signature": "",
                "failure_class": "none",
                "tail": [],
            }
        if command[:3] == ["cci", "task", "run"] and len(command) >= 4 and command[3] == "first":
            calls["step1_attempt"] += 1
            if calls["step1_attempt"] < 3:
                return {
                    "duration_seconds": 0.1,
                    "exit_code": 1,
                    "failure_signature": "temporary",
                    "failure_class": "transient",
                    "tail": [],
                }
            return {
                "duration_seconds": 0.1,
                "exit_code": 0,
                "failure_signature": "",
                "failure_class": "none",
                "tail": [],
            }
        return {
            "duration_seconds": 0.1,
            "exit_code": 2,
            "failure_signature": "fresh failure",
            "failure_class": "unknown",
            "tail": [],
        }

    monkeypatch.setattr(scenario_runner, "run_command", _run_command)
    monkeypatch.setattr(scenario_runner.time, "sleep", lambda _seconds: None)

    result = scenario_runner.run_single_scenario(
        root=tmp_path,
        scenario=_base_scenario(),
        run_dir=run_dir,
        prepare_steps=steps,
        default_flags={"demo": True},
        base_cci={},
        skip_validate=True,
        keep_orgs=True,
        is_resume=False,
    )

    assert result["status"] == "failed"
    assert result["retry_count"] == 0
    assert result["total_retry_count"] == 2
    assert result["policy"]["recommended_action"] == "resume"
    assert result["policy"]["confidence"] == "medium"


def test_run_single_scenario_accumulates_duration_across_retries(tmp_path, monkeypatch) -> None:
    run_dir = tmp_path / "runs" / "run-4"
    run_dir.mkdir(parents=True)
    scenario_dir = run_dir / "scenarios" / "ent-default"
    project_root = scenario_dir / "cci_project"

    monkeypatch.setattr(scenario_runner, "compose_flags", lambda _defaults, _overrides: {"demo": True})
    monkeypatch.setattr(
        scenario_runner,
        "prepare_scenario_project_root",
        lambda **_kwargs: project_root,
    )
    monkeypatch.setattr(scenario_runner, "cleanup_scenario_project_root", lambda _root: None)
    monkeypatch.setattr(scenario_runner, "write_build_provenance", lambda **_kwargs: None)
    monkeypatch.setattr(scenario_runner, "evaluate_when", lambda *_args, **_kwargs: True)
    monkeypatch.setattr(scenario_runner.time, "sleep", lambda _seconds: None)

    attempt_count = {"prepare": 0}

    def _run_command(_root, command, *_args, **_kwargs):
        if command[:3] == ["cci", "org", "scratch"] or command[:3] == ["cci", "org", "info"]:
            return {
                "duration_seconds": 0.1,
                "exit_code": 0,
                "failure_signature": "",
                "failure_class": "none",
                "tail": [],
            }
        attempt_count["prepare"] += 1
        if attempt_count["prepare"] == 1:
            return {
                "duration_seconds": 2.5,
                "exit_code": 1,
                "failure_signature": "transient",
                "failure_class": "transient",
                "tail": [],
            }
        return {
            "duration_seconds": 3.0,
            "exit_code": 0,
            "failure_signature": "",
            "failure_class": "none",
            "tail": [],
        }

    monkeypatch.setattr(scenario_runner, "run_command", _run_command)

    result = scenario_runner.run_single_scenario(
        root=tmp_path,
        scenario=_base_scenario(),
        run_dir=run_dir,
        prepare_steps=[Step(step_number=1, target_type="task", target_name="prepare_core", when=None)],
        default_flags={"demo": True},
        base_cci={},
        skip_validate=True,
        keep_orgs=True,
        is_resume=False,
    )

    assert result["status"] == "success"
    step_results_path = run_dir / "scenarios" / "ent-default" / "step_results.jsonl"
    rows = [json.loads(line) for line in step_results_path.read_text(encoding="utf-8").splitlines()]
    prepare_row = next(row for row in rows if row["phase"] == "prepare_step")
    assert prepare_row["status"] == "success"
    assert prepare_row["duration_seconds"] == pytest.approx(5.5)


def _resume_blocked_result(tmp_path, monkeypatch, probe):
    run_dir = tmp_path / "runs" / "run-9"
    run_dir.mkdir(parents=True)
    project_root = run_dir / "scenarios" / "ent-default" / "cci_project"
    seen = []
    monkeypatch.setattr(scenario_runner, "compose_flags", lambda _d, _o: {"demo": True})
    monkeypatch.setattr(scenario_runner, "prepare_scenario_project_root", lambda **_k: project_root)
    monkeypatch.setattr(scenario_runner, "cleanup_scenario_project_root", lambda _r: None)
    monkeypatch.setattr(scenario_runner, "write_build_provenance", lambda **_k: None)

    def _probe(_root, sf_alias, **kwargs):
        seen.append(sf_alias)
        assert kwargs.get("authenticate", True) is True  # resume must not skip the query
        return probe

    monkeypatch.setattr(scenario_runner, "probe_org", _probe)
    result = scenario_runner.run_single_scenario(
        root=tmp_path,
        scenario=_base_scenario(),
        run_dir=run_dir,
        prepare_steps=[Step(step_number=1, target_type="task", target_name="first", when=None)],
        default_flags={"demo": True},
        base_cci={"project": {"name": "proj"}},
        skip_validate=True,
        keep_orgs=True,
        is_resume=True,
        resume_from_step=1,
        existing_alias="demo-org",
    )
    return result, seen


@pytest.mark.parametrize(
    "probe,target,failure_class",
    [
        ({"state": "missing", "detail": "gone"}, "org_missing", "deterministic"),
        ({"state": "timeout", "detail": "slow"}, "org_probe_timeout", "transient"),
        ({"state": "error", "detail": "boom"}, "org_probe_failed", "unknown"),
    ],
)
def test_resume_reports_probe_outcome_distinctly(tmp_path, monkeypatch, probe, target, failure_class) -> None:
    result, seen = _resume_blocked_result(tmp_path, monkeypatch, probe)
    assert seen == ["proj__demo-org"]
    assert result["status"] == "resume_blocked"
    assert result["failed_target"] == target
    assert result["failure_class"] == failure_class
    if target != "org_missing":
        assert "does not exist" not in result["failure_signature"]
        assert "sf org list --all" in result["failure_signature"]
        assert result["can_resume"] is True
        assert result["policy"]["recommended_action"] == "resume"
    else:
        assert result["can_resume"] is False
        assert result["policy"]["recommended_action"] != "resume"


@pytest.mark.parametrize(
    "state,expected",
    [("missing", False), ("timeout", True), ("error", True), ("present", True)],
)
def test_end_of_run_can_resume_follows_probe_state(tmp_path, monkeypatch, state, expected) -> None:
    run_dir = tmp_path / "runs" / "run-11"
    run_dir.mkdir(parents=True)
    project_root = run_dir / "scenarios" / "ent-default" / "cci_project"
    monkeypatch.setattr(scenario_runner, "compose_flags", lambda _d, _o: {"demo": True})
    monkeypatch.setattr(scenario_runner, "prepare_scenario_project_root", lambda **_k: project_root)
    monkeypatch.setattr(scenario_runner, "cleanup_scenario_project_root", lambda _r: None)
    monkeypatch.setattr(scenario_runner, "write_build_provenance", lambda **_k: None)
    monkeypatch.setattr(scenario_runner, "evaluate_when", lambda *_a, **_k: True)
    monkeypatch.setattr(scenario_runner.time, "sleep", lambda _s: None)
    probe_kwargs = []

    def _probe(*_a, **kwargs):
        probe_kwargs.append(kwargs)
        return {"state": state, "detail": ""}

    monkeypatch.setattr(scenario_runner, "probe_org", _probe)

    def _run_command(_root, command, *_a, **_k):
        failed = command[:3] == ["cci", "task", "run"]
        return {
            "duration_seconds": 0.1,
            "exit_code": 2 if failed else 0,
            "failure_signature": "boom" if failed else "",
            "failure_class": "deterministic" if failed else "none",
            "tail": [],
        }

    monkeypatch.setattr(scenario_runner, "run_command", _run_command)
    result = scenario_runner.run_single_scenario(
        root=tmp_path,
        scenario=_base_scenario(),
        run_dir=run_dir,
        prepare_steps=[Step(step_number=1, target_type="task", target_name="first", when=None)],
        default_flags={"demo": True},
        base_cci={},
        skip_validate=True,
        keep_orgs=True,
        is_resume=False,
    )
    assert result["status"] == "failed"
    # Only `missing` decides can_resume here, so the authenticated query is skipped.
    assert probe_kwargs == [{"authenticate": False}]
    assert result["can_resume"] is expected


def _preflight_failure(tmp_path, monkeypatch, *, is_resume, failure_class="deterministic"):
    run_dir = tmp_path / "runs" / "run-10"
    run_dir.mkdir(parents=True)
    project_root = run_dir / "scenarios" / "ent-default" / "cci_project"
    monkeypatch.setattr(scenario_runner, "compose_flags", lambda _d, _o: {"large_stx": True})
    monkeypatch.setattr(scenario_runner, "prepare_scenario_project_root", lambda **_k: project_root)
    monkeypatch.setattr(scenario_runner, "cleanup_scenario_project_root", lambda _r: None)
    monkeypatch.setattr(scenario_runner, "write_build_provenance", lambda **_k: None)
    monkeypatch.setattr(scenario_runner, "verify_project_flags", lambda _root, _flags: PreflightFailure("CCI read large_stx=False", failure_class))
    # Neither a CCI command nor the org probe may run when the flags do not reach CCI.
    monkeypatch.setattr(scenario_runner, "run_command", lambda *_a, **_k: pytest.fail("CCI command ran"))
    monkeypatch.setattr(scenario_runner, "probe_org", lambda *_a, **_k: pytest.fail("org probe ran"))
    return scenario_runner.run_single_scenario(
        root=tmp_path,
        scenario=_base_scenario(),
        run_dir=run_dir,
        prepare_steps=[Step(step_number=1, target_type="task", target_name="first", when=None)],
        default_flags={"large_stx": False},
        base_cci={},
        skip_validate=False,
        keep_orgs=True,
        is_resume=is_resume,
        resume_from_step=3 if is_resume else None,
        existing_alias="demo-org" if is_resume else None,
    )


def _read_step_results(tmp_path):
    path = tmp_path / "runs" / "run-10" / "scenarios" / "ent-default" / "step_results.jsonl"
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def test_run_single_scenario_fails_loudly_when_cci_ignores_the_overrides(tmp_path, monkeypatch) -> None:
    result = _preflight_failure(tmp_path, monkeypatch, is_resume=False)
    assert result["status"] == "failed"
    assert result["failed_target"] == "project_root_flags"
    assert result["failure_class"] == "deterministic"
    assert "large_stx=False" in result["failure_signature"]
    assert result["can_resume"] is False
    rows = _read_step_results(tmp_path)
    assert len(rows) == 1
    assert rows[0]["phase"] == "preflight" and rows[0]["target_name"] == "project_root_flags"
    assert rows[0]["status"] == "failed" and rows[0]["failure_class"] == "deterministic"


def test_preflight_failure_class_comes_from_the_check(tmp_path, monkeypatch) -> None:
    result = _preflight_failure(tmp_path, monkeypatch, is_resume=False, failure_class="transient")
    assert result["failure_class"] == "transient"
    assert result["can_resume"] is False
    assert _read_step_results(tmp_path)[0]["failure_class"] == "transient"


def test_resume_is_blocked_when_cci_ignores_the_overrides(tmp_path, monkeypatch) -> None:
    result = _preflight_failure(tmp_path, monkeypatch, is_resume=True)
    assert result["status"] == "resume_blocked"
    assert result["failed_step"] == 3
    assert result["failed_target"] == "project_root_flags"
    assert result["can_resume"] is False
    assert result["policy"]["recommended_action"] != "resume"


def test_resume_stays_recommended_after_a_transient_preflight_failure(tmp_path, monkeypatch) -> None:
    result = _preflight_failure(tmp_path, monkeypatch, is_resume=True, failure_class="transient")
    assert result["status"] == "resume_blocked"
    assert result["can_resume"] is True
    assert result["policy"]["recommended_action"] == "resume"


@pytest.mark.parametrize("failure_class", ["unknown", "deterministic"])
def test_resume_is_not_recommended_after_a_non_transient_preflight_failure(tmp_path, monkeypatch, failure_class) -> None:
    # `unknown` would otherwise make summarize_policy recommend resume at retry_count 0
    # on every attempt, and an agent following the policy would loop on exit 30.
    result = _preflight_failure(tmp_path, monkeypatch, is_resume=True, failure_class=failure_class)
    assert result["can_resume"] is False
    assert result["policy"]["recommended_action"] != "resume"


def test_a_fresh_run_never_offers_resume_after_a_preflight_failure(tmp_path, monkeypatch) -> None:
    result = _preflight_failure(tmp_path, monkeypatch, is_resume=False, failure_class="transient")
    assert result["status"] == "failed"
    assert result["can_resume"] is False


def _rerun_preflight(tmp_path, *, is_resume=True):
    return scenario_runner.run_single_scenario(
        root=tmp_path,
        scenario=_base_scenario(),
        run_dir=tmp_path / "runs" / "run-10",
        prepare_steps=[Step(step_number=1, target_type="task", target_name="first", when=None)],
        default_flags={"large_stx": False},
        base_cci={},
        skip_validate=False,
        keep_orgs=True,
        is_resume=is_resume,
        resume_from_step=3 if is_resume else None,
        existing_alias="demo-org" if is_resume else None,
    )


def test_a_persistent_transient_preflight_failure_becomes_a_manual_fix(tmp_path, monkeypatch) -> None:
    # Each attempt appends a preflight row; the policy's retry limit is 2.
    first = _preflight_failure(tmp_path, monkeypatch, is_resume=True, failure_class="transient")
    assert first["retry_count"] == 0 and first["policy"]["recommended_action"] == "resume"
    second = _rerun_preflight(tmp_path)
    assert second["retry_count"] == 1 and second["can_resume"] is True
    third = _rerun_preflight(tmp_path)
    assert third["retry_count"] == 2
    assert third["can_resume"] is False
    assert third["failure_class"] == "deterministic"
    assert "timed out on 3 consecutive attempts" in third["failure_signature"]
    assert third["policy"]["recommended_action"] == "manual_fix_required"
    # The log keeps the observed class.
    assert _read_step_results(tmp_path)[-1]["failure_class"] == "transient"


def test_a_single_transient_preflight_failure_on_a_fresh_run_is_a_rerun(tmp_path, monkeypatch) -> None:
    result = _preflight_failure(tmp_path, monkeypatch, is_resume=False, failure_class="transient")
    assert result["failure_class"] == "transient"
    assert result["policy"]["recommended_action"] == "rerun_full"


def test_a_step_row_resets_the_transient_preflight_count(tmp_path, monkeypatch) -> None:
    _preflight_failure(tmp_path, monkeypatch, is_resume=True, failure_class="transient")
    _rerun_preflight(tmp_path)
    log = tmp_path / "runs" / "run-10" / "scenarios" / "ent-default" / "step_results.jsonl"
    with log.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps({"phase": "prepare", "target_name": "first", "status": "success"}) + "\n")
    third = _rerun_preflight(tmp_path)
    assert third["retry_count"] == 0 and third["can_resume"] is True


def test_the_preflight_count_skips_a_truncated_or_non_object_line(tmp_path, monkeypatch) -> None:
    _preflight_failure(tmp_path, monkeypatch, is_resume=True, failure_class="transient")
    log = tmp_path / "runs" / "run-10" / "scenarios" / "ent-default" / "step_results.jsonl"
    with log.open("a", encoding="utf-8") as handle:
        handle.write("[1, 2]\n")
        handle.write('{"phase": "preflight", "target_na\n')
    result = _rerun_preflight(tmp_path)
    assert result["status"] == "resume_blocked"
    assert result["retry_count"] == 1


def test_a_validate_setup_row_between_transient_rows_resets_the_count(tmp_path, monkeypatch) -> None:
    _preflight_failure(tmp_path, monkeypatch, is_resume=True, failure_class="transient")
    _rerun_preflight(tmp_path)
    log = tmp_path / "runs" / "run-10" / "scenarios" / "ent-default" / "step_results.jsonl"
    with log.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps({"phase": "preflight", "target_name": "validate_setup", "status": "success"}) + "\n")
    result = _rerun_preflight(tmp_path)
    assert result["retry_count"] == 0 and result["can_resume"] is True


def test_a_pass_after_a_failure_writes_a_row_that_resets_the_count(tmp_path, monkeypatch) -> None:
    _preflight_failure(tmp_path, monkeypatch, is_resume=True, failure_class="transient")
    _rerun_preflight(tmp_path)
    monkeypatch.setattr(scenario_runner, "verify_project_flags", lambda _root, _flags: None)
    monkeypatch.setattr(scenario_runner, "probe_org", lambda *_a, **_k: {"state": "missing", "detail": "gone"})
    _rerun_preflight(tmp_path)  # preflight passes; the resume then stops at the org probe
    rows = [r for r in _read_step_results(tmp_path) if r.get("target_name") == "project_root_flags"]
    assert rows[-1]["status"] == "success"
    monkeypatch.setattr(
        scenario_runner, "verify_project_flags", lambda _root, _flags: PreflightFailure("cci timed out", "transient")
    )
    result = _rerun_preflight(tmp_path)
    assert result["retry_count"] == 0 and result["can_resume"] is True


def test_an_exhausted_budget_is_terminal_when_not_resuming(tmp_path, monkeypatch) -> None:
    # Calls run_single_scenario(is_resume=False) directly; cmd_run always uses a new run directory.
    _preflight_failure(tmp_path, monkeypatch, is_resume=True, failure_class="transient")
    _rerun_preflight(tmp_path)
    _rerun_preflight(tmp_path)
    result = _rerun_preflight(tmp_path, is_resume=False)
    assert result["status"] == "failed"
    assert result["failure_class"] == "deterministic"
    assert result["policy"]["recommended_action"] == "manual_fix_required"


def test_the_preflight_count_survives_bytes_that_are_not_utf8(tmp_path, monkeypatch) -> None:
    _preflight_failure(tmp_path, monkeypatch, is_resume=True, failure_class="transient")
    log = tmp_path / "runs" / "run-10" / "scenarios" / "ent-default" / "step_results.jsonl"
    with log.open("ab") as handle:
        handle.write(b'\xff\xfe{"broken\n')
    result = _rerun_preflight(tmp_path)
    assert result["status"] == "resume_blocked"
    assert result["retry_count"] == 1


def test_repeated_passes_after_a_failure_write_exactly_one_success_row(tmp_path, monkeypatch) -> None:
    _preflight_failure(tmp_path, monkeypatch, is_resume=True, failure_class="transient")
    monkeypatch.setattr(scenario_runner, "verify_project_flags", lambda _root, _flags: None)
    monkeypatch.setattr(scenario_runner, "probe_org", lambda *_a, **_k: {"state": "missing", "detail": "gone"})
    _rerun_preflight(tmp_path)
    _rerun_preflight(tmp_path)
    statuses = [r["status"] for r in _read_step_results(tmp_path) if r.get("target_name") == "project_root_flags"]
    assert statuses == ["failed", "success"]


def _flag_rules_run(tmp_path, monkeypatch, flags, *, is_resume=False):
    run_dir = tmp_path / "runs" / "run-10"
    run_dir.mkdir(parents=True)
    project_root = run_dir / "scenarios" / "ent-default" / "cci_project"
    monkeypatch.setattr(scenario_runner, "prepare_scenario_project_root", lambda **_k: project_root)
    monkeypatch.setattr(scenario_runner, "cleanup_scenario_project_root", lambda _r: None)
    monkeypatch.setattr(scenario_runner, "write_build_provenance", lambda **_k: None)
    monkeypatch.setattr(scenario_runner, "probe_org", lambda *_a, **_k: pytest.fail("org probe ran"))
    commands = []

    def _run_command(_root, command, *_args, **_kwargs):
        commands.append(list(command))
        return {"duration_seconds": 0.1, "exit_code": 0, "failure_signature": "", "failure_class": "none", "tail": []}

    monkeypatch.setattr(scenario_runner, "run_command", _run_command)
    result = scenario_runner.run_single_scenario(
        root=tmp_path,
        scenario={**_base_scenario(), "flag_overrides": flags},
        run_dir=run_dir,
        prepare_steps=[],
        default_flags={},
        base_cci={},
        skip_validate=False,
        keep_orgs=True,
        is_resume=is_resume,
        resume_from_step=3 if is_resume else None,
        existing_alias="demo-org" if is_resume else None,
    )
    return result, commands, run_dir / "scenarios" / "ent-default"


@pytest.mark.parametrize("is_resume", [False, True])
def test_contradicting_flags_stop_the_scenario_before_any_command(tmp_path, monkeypatch, is_resume) -> None:
    result, commands, scenario_dir = _flag_rules_run(tmp_path, monkeypatch, {"tso": True}, is_resume=is_resume)
    assert commands == []
    assert result["status"] == ("resume_blocked" if is_resume else "failed")
    assert result["failed_step"] == (3 if is_resume else 0)
    assert result["failed_target"] == "flag_rules" and result["can_resume"] is False
    assert result["policy"]["recommended_action"] == "manual_fix_required"
    assert "tso-needs-billing" in result["failure_signature"]
    assert "\n" not in result["failure_signature"], "the reports print it as inline code"
    rows = _read_step_results(tmp_path)
    assert [(row["phase"], row["target_name"], row["status"]) for row in rows] == [("preflight", "flag_rules", "failed")]
    assert "tso-needs-billing" in (scenario_dir / "scenario.log").read_text(encoding="utf-8")


def test_an_override_that_cannot_be_read_fails_its_scenario_only(tmp_path, monkeypatch) -> None:
    """A result, not an exception: that would end a run of several scenarios without its reports."""
    result, commands, _ = _flag_rules_run(tmp_path, monkeypatch, {"flag_rules_allow": True})
    assert commands == []
    assert (result["status"], result["failed_target"]) == ("failed", "flag_rules")
    assert "comma-separated list" in result["failure_signature"]


def test_an_allowed_rule_and_a_warning_are_logged_and_the_build_goes_on(tmp_path, monkeypatch) -> None:
    flags = {"tso": True, "clm_data": True, "flag_rules_allow": "tso-needs-billing"}
    result, commands, scenario_dir = _flag_rules_run(tmp_path, monkeypatch, flags)
    assert result["status"] == "success"
    # Without Playwright the build goes on, on the Robot fallback, so the preflight does not require it.
    assert commands[0] == ["cci", "task", "run", "validate_setup", "-o", "require_ui", "false"]
    log = (scenario_dir / "scenario.log").read_text(encoding="utf-8")
    assert "ALLOWED tso-needs-billing" in log and "WARNING clm-data-needs-clm" in log


@pytest.mark.parametrize("schedule,manual,skip_first", [
    ("cli", None, False),
    ("cli", "current", False),
    ("scenario", "current", True),
    ("scenario", 2, False),
    ("scenario", 4, False),
])
def test_pause_preserves_org_and_future_target_on_resume(tmp_path, monkeypatch, schedule, manual, skip_first) -> None:
    run_dir = tmp_path / "runs" / "run-pause"
    run_dir.mkdir(parents=True)
    scenario_dir = run_dir / "scenarios" / "ent-default"
    project_root = scenario_dir / "cci_project"
    commands = []
    monkeypatch.setattr(scenario_runner, "compose_flags", lambda *_: {"demo": True})
    monkeypatch.setattr(scenario_runner, "prepare_scenario_project_root", lambda **_: project_root)
    monkeypatch.setattr(scenario_runner, "cleanup_scenario_project_root", lambda _: pytest.fail("paused workspace cleaned"))
    monkeypatch.setattr(scenario_runner, "write_build_provenance", lambda **_: None)
    monkeypatch.setattr(scenario_runner, "verify_project_flags", lambda *_: None)
    monkeypatch.setattr(scenario_runner, "evaluate_when", lambda *_a, **_k: True)
    monkeypatch.setattr(scenario_runner, "run_command", lambda _r, cmd, *_a, **_k: (
        commands.append(list(cmd)) or {"duration_seconds": 0.1, "exit_code": 0, "failure_signature": "", "failure_class": "none", "tail": []}
    ))

    steps = [Step(2, "task", "first", None), Step(4, "task", "second", None), Step(9, "task", "last", None)]
    scenario = _base_scenario()
    if schedule == "scenario":
        scenario["stop_after_step"] = 4
    if manual is not None:
        scenario_dir.mkdir(parents=True)
        write_json(scenario_dir / "stop-request.json", {
            "run_id": run_dir.name, "scenario_id": scenario["scenario_id"], "attempt": 7, "after_step": manual,
        })
    if skip_first:
        steps[0] = Step(2, "task", "first", "disabled")
        monkeypatch.setattr(scenario_runner, "evaluate_when", lambda when, **_: when != "disabled")
    config = dict(root=tmp_path, scenario=scenario, run_dir=run_dir, prepare_steps=steps,
                  default_flags={"demo": True}, base_cci={}, skip_validate=True)
    result = scenario_runner.run_single_scenario(
        **config, keep_orgs=False, is_resume=False, stop_after_step=4 if schedule == "cli" else None, attempt=7,
    )
    early = manual in ("current", 2)
    assert result["status"] == "paused"
    checkpoint = json.loads((scenario_dir / "checkpoint.json").read_text())
    assert checkpoint["paused"] is True
    assert checkpoint["paused_after_step"] == (2 if early else 4)
    assert checkpoint["resume_from_step"] == result["resume_from_step"] == (4 if early else 9)
    assert checkpoint["last_successful_step"] == (0 if skip_first else checkpoint["paused_after_step"])
    assert checkpoint["attempt"] == 7
    assert checkpoint["consumed_stop_after_step"] is (not early)
    assert not (scenario_dir / "stop-request.json").exists()
    assert not any(cmd[1] == "org" and cmd[2] == "scratch_delete" for cmd in commands)

    monkeypatch.setattr(scenario_runner, "cleanup_scenario_project_root", lambda _: None)
    monkeypatch.setattr(scenario_runner, "probe_org", lambda *_a, **_k: {"state": "present", "detail": "", "org_id": STUB_ORG_ID})

    def resume(attempt):
        return scenario_runner.run_single_scenario(
            **config, keep_orgs=True, is_resume=True, resume_from_step=checkpoint["resume_from_step"],
            existing_alias=checkpoint["org_alias"], attempt=attempt,
        )

    if early:
        assert resume(8)["status"] == "paused"
        checkpoint = json.loads((scenario_dir / "checkpoint.json").read_text())
        assert checkpoint["paused_after_step"] == 4
        assert checkpoint["consumed_stop_after_step"] is True
    assert resume(9)["status"] == "success"
    assert [cmd[3] for cmd in commands if cmd[:2] == ["cci", "task"]] == (
        ["second", "last"] if skip_first else ["first", "second", "last"]
    )


def test_bad_stop_target_fails_before_workspace_or_org_creation(tmp_path, monkeypatch) -> None:
    run_dir = tmp_path / "runs" / "run-bad-stop"
    run_dir.mkdir(parents=True)
    monkeypatch.setattr(scenario_runner, "prepare_scenario_project_root", lambda **_: pytest.fail("workspace created"))
    result = scenario_runner.run_single_scenario(
        root=tmp_path, scenario=_base_scenario(), run_dir=run_dir,
        prepare_steps=[Step(2, "task", "first", None)], default_flags={}, base_cci={},
        skip_validate=True, keep_orgs=False, is_resume=False, stop_after_step=3,
    )
    assert result["status"] == "failed"
    assert result["failure_phase"] == "configuration"


def test_final_step_is_not_a_valid_pause_target() -> None:
    from scripts.build_harness.harness.step_control import validate_stop_after_step

    with pytest.raises(ValueError, match="before the final"):
        validate_stop_after_step(9, {2, 4, 9})


def test_consumed_pause_survives_resume_failure_checkpoint(tmp_path, monkeypatch) -> None:
    run_dir = tmp_path / "runs" / "run-consumed"
    run_dir.mkdir(parents=True)
    scenario_dir = run_dir / "scenarios" / "ent-default"
    scenario_dir.mkdir(parents=True)
    project_root = scenario_dir / "cci_project"
    monkeypatch.setattr(scenario_runner, "compose_flags", lambda *_: {"demo": True})
    monkeypatch.setattr(scenario_runner, "prepare_scenario_project_root", lambda **_: project_root)
    monkeypatch.setattr(scenario_runner, "cleanup_scenario_project_root", lambda _: None)
    monkeypatch.setattr(scenario_runner, "write_build_provenance", lambda **_: None)
    monkeypatch.setattr(scenario_runner, "verify_project_flags", lambda *_: None)
    monkeypatch.setattr(scenario_runner, "evaluate_when", lambda *_a, **_k: True)
    monkeypatch.setattr(scenario_runner, "probe_org", lambda *_a, **_k: {"state": "present", "detail": "", "org_id": STUB_ORG_ID})

    def _failed(_root, command, *_a, **_kw):
        return {"duration_seconds": 0.1, "exit_code": 1, "failure_signature": "step failed", "failure_class": "deterministic", "tail": []}

    monkeypatch.setattr(scenario_runner, "run_command", _failed)

    steps = [Step(2, "task", "first", None), Step(4, "task", "second", None), Step(9, "task", "last", None)]
    checkpoint = {"org_alias": "existing", "org_id": STUB_ORG_ID, "last_successful_step": 2, "consumed_stop_after_step": True}
    write_json(scenario_dir / "checkpoint.json", checkpoint)
    failed = scenario_runner.run_single_scenario(
        root=tmp_path, scenario=dict(_base_scenario(), stop_after_step=2), run_dir=run_dir, prepare_steps=steps,
        default_flags={"demo": True}, base_cci={}, skip_validate=True, keep_orgs=True,
        is_resume=True, resume_from_step=4, existing_alias="existing",
    )
    assert failed["status"] == "failed"
    checkpoint = json.loads((scenario_dir / "checkpoint.json").read_text())
    assert checkpoint["consumed_stop_after_step"] is True
    assert checkpoint["last_successful_step"] == 2

    commands = []
    monkeypatch.setattr(scenario_runner, "run_command", lambda _r, cmd, *_a, **_kw: (
        commands.append(list(cmd)) or {"duration_seconds": 0.1, "exit_code": 0, "failure_signature": "", "failure_class": "none", "tail": []}
    ))
    resumed = scenario_runner.run_single_scenario(
        root=tmp_path, scenario=dict(_base_scenario(), stop_after_step=2), run_dir=run_dir, prepare_steps=steps,
        default_flags={"demo": True}, base_cci={}, skip_validate=True, keep_orgs=True,
        is_resume=True, resume_from_step=4, existing_alias="existing",
    )
    assert resumed["status"] == "success"
    assert [cmd[3] for cmd in commands if cmd[:2] == ["cci", "task"]] == ["second", "last"]


_SIGNED_UP_ID = "00D000000000001AAA"
_REUSED_ID = "00D000000000002AAA"


def _identity_harness(tmp_path, monkeypatch, run_name):
    run_dir = tmp_path / "runs" / run_name
    run_dir.mkdir(parents=True)
    scenario_dir = run_dir / "scenarios" / "ent-default"
    commands = []
    monkeypatch.setattr(scenario_runner, "compose_flags", lambda *_: {"demo": True})
    monkeypatch.setattr(scenario_runner, "prepare_scenario_project_root", lambda **_: scenario_dir / "cci_project")
    monkeypatch.setattr(scenario_runner, "cleanup_scenario_project_root", lambda _: None)
    monkeypatch.setattr(scenario_runner, "write_build_provenance", lambda **_: None)
    monkeypatch.setattr(scenario_runner, "evaluate_when", lambda *_a, **_k: True)
    monkeypatch.setattr(scenario_runner, "run_command", lambda _r, cmd, *_a, **_k: (
        commands.append(list(cmd)) or {"duration_seconds": 0.1, "exit_code": 0, "failure_signature": "", "failure_class": "none", "tail": []}
    ))
    config = dict(root=tmp_path, scenario=_base_scenario(), run_dir=run_dir,
                  prepare_steps=[Step(2, "task", "first", None), Step(4, "task", "second", None)],
                  default_flags={"demo": True}, base_cci={}, skip_validate=True)
    return scenario_dir, commands, config


def _pause_after_first_step(monkeypatch, config, signed_up_id=_SIGNED_UP_ID):
    monkeypatch.setattr(scenario_runner, "display_org_id", lambda *_a, **_k: signed_up_id)
    paused = scenario_runner.run_single_scenario(**config, keep_orgs=False, is_resume=False, stop_after_step=2)
    assert paused["status"] == "paused"
    return paused


def _resume(config, paused):
    return scenario_runner.run_single_scenario(
        **config, keep_orgs=False, is_resume=True, resume_from_step=paused["resume_from_step"],
        existing_alias=paused["org_alias"],
    )


def test_pause_records_the_signed_up_org_id(tmp_path, monkeypatch) -> None:
    scenario_dir, _commands, config = _identity_harness(tmp_path, monkeypatch, "run-id-record")
    _pause_after_first_step(monkeypatch, config)
    assert json.loads((scenario_dir / "checkpoint.json").read_text())["org_id"] == _SIGNED_UP_ID
    assert json.loads((scenario_dir / "signup-complete.json").read_text())["org_id"] == _SIGNED_UP_ID


def test_resume_refuses_an_alias_reused_for_another_org(tmp_path, monkeypatch) -> None:
    """The org expired while paused and a fresh scratch org took its alias."""
    scenario_dir, commands, config = _identity_harness(tmp_path, monkeypatch, "run-id-reuse")
    paused = _pause_after_first_step(monkeypatch, config)
    before = (scenario_dir / "checkpoint.json").read_text()
    commands.clear()
    monkeypatch.setattr(scenario_runner, "probe_org", lambda *_a, **_k: {"state": "present", "detail": "", "org_id": _REUSED_ID})
    monkeypatch.setattr(scenario_runner, "display_org_id", lambda *_a, **_k: _REUSED_ID)

    result = _resume(config, paused)

    assert result["status"] == "resume_blocked"
    assert result["failed_target"] == "org_identity_mismatch"
    assert result["can_resume"] is True
    assert _REUSED_ID in result["failure_signature"] and _SIGNED_UP_ID in result["failure_signature"]
    assert commands == []  # no step and no `cci org scratch_delete`
    assert (scenario_dir / "checkpoint.json").read_text() == before


def test_resume_on_the_signed_up_org_runs_and_deletes_it(tmp_path, monkeypatch) -> None:
    _scenario_dir, commands, config = _identity_harness(tmp_path, monkeypatch, "run-id-same")
    paused = _pause_after_first_step(monkeypatch, config)
    commands.clear()
    # 15- and 18-character forms of the same Organization.Id match.
    monkeypatch.setattr(scenario_runner, "probe_org", lambda *_a, **_k: {"state": "present", "detail": "", "org_id": _SIGNED_UP_ID[:15]})
    assert _resume(config, paused)["status"] == "success"
    assert commands == [["cci", "task", "run", "second", "--org", paused["org_alias"]],
                        ["cci", "org", "scratch_delete", paused["org_alias"]]]


@pytest.mark.parametrize("exit_code, tail, status, reason", [
    (0, ["Deleting scratch org"], "success", ""),
    (0, ["Failed to delete scratch org", "Use `cci org remove a` to remove it from your keychain."],
     "failed", "Failed to delete scratch org"),
    (0, ["Skipping org deletion: the scratch org does not exist."], "skipped", "CumulusCI has no record"),
    (1, ["Error: Org a is not a scratch org"], "failed", "Error: Org a is not a scratch org"),
    (127, [], "failed", "Command not found: cci"),
])
def test_only_a_confirmed_delete_is_recorded_as_one(tmp_path, monkeypatch, exit_code, tail, status, reason) -> None:
    """CumulusCI exits with 0 also when it could not delete the org, or did not try."""
    scenario_dir, _commands, config = _identity_harness(tmp_path, monkeypatch, "run-delete-outcome")
    monkeypatch.setattr(scenario_runner, "display_org_id", lambda *_a, **_k: _SIGNED_UP_ID)
    monkeypatch.setattr(scenario_runner, "run_command", lambda _r, cmd, *_a, **_k: {
        "duration_seconds": 0.1, "exit_code": exit_code if cmd[2] == "scratch_delete" else 0,
        "failure_signature": reason if exit_code and cmd[2] == "scratch_delete" else "", "failure_class": "none",
        "tail": tail if cmd[2] == "scratch_delete" else []})
    result = scenario_runner.run_single_scenario(**config, keep_orgs=False, is_resume=False)
    assert result["status"] == "success"  # the build's own result
    assert result["org_deleted"] is (status == "success")
    row = json.loads((scenario_dir / "step_results.jsonl").read_text().splitlines()[-1])
    assert (row["target_name"], row["status"], row["exit_code"]) == ("scratch_delete", status, exit_code)
    assert row["failure_signature"].startswith(reason) and bool(row["failure_signature"]) == bool(reason)


@pytest.mark.parametrize("columns", [22, 27, 80])
def test_a_skipped_delete_is_recognised_at_any_terminal_width(
    tmp_path, monkeypatch, cumulusci_skips_the_delete, columns
) -> None:
    """CumulusCI wraps its log lines, also inside a word, at the width it is given."""
    scenario_dir, _commands, config = _identity_harness(tmp_path, monkeypatch, "run-delete-width")
    monkeypatch.setattr(scenario_runner, "display_org_id", lambda *_a, **_k: _SIGNED_UP_ID)
    (scenario_dir / "cci_project").mkdir(parents=True)
    stand_in = scenario_runner.run_command

    def _run_command(root, cmd, log_path, **kwargs):
        if cmd[2] != "scratch_delete":
            return stand_in(root, cmd, log_path, **kwargs)
        return run_command(root, cumulusci_skips_the_delete, log_path, **kwargs)

    monkeypatch.setattr(scenario_runner, "run_command", _run_command)
    monkeypatch.setenv("COLUMNS", str(columns))
    result = scenario_runner.run_single_scenario(**config, keep_orgs=False, is_resume=False)
    assert result["status"] == "success" and result["org_deleted"] is False
    row = json.loads((scenario_dir / "step_results.jsonl").read_text().splitlines()[-1])
    assert (row["target_name"], row["status"], row["exit_code"]) == ("scratch_delete", "skipped", 0)


def test_scratch_delete_is_skipped_when_the_alias_changes_org_during_resume(tmp_path, monkeypatch) -> None:
    scenario_dir, commands, config = _identity_harness(tmp_path, monkeypatch, "run-id-midway")
    paused = _pause_after_first_step(monkeypatch, config)
    commands.clear()
    monkeypatch.setattr(scenario_runner, "probe_org", lambda *_a, **_k: {"state": "present", "detail": "", "org_id": _SIGNED_UP_ID})
    monkeypatch.setattr(scenario_runner, "display_org_id", lambda *_a, **_k: _REUSED_ID)
    result = _resume(config, paused)
    assert result["status"] == "success" and result["org_deleted"] is False
    assert not any(cmd[:3] == ["cci", "org", "scratch_delete"] for cmd in commands)
    rows = [json.loads(line) for line in (scenario_dir / "step_results.jsonl").read_text().splitlines()]
    assert rows[-1]["target_name"] == "scratch_delete" and rows[-1]["status"] == "skipped"


def test_resume_is_blocked_but_resumable_when_the_org_id_cannot_be_read(tmp_path, monkeypatch) -> None:
    _scenario_dir, commands, config = _identity_harness(tmp_path, monkeypatch, "run-id-unread")
    paused = _pause_after_first_step(monkeypatch, config)
    commands.clear()
    monkeypatch.setattr(scenario_runner, "probe_org", lambda *_a, **_k: {"state": "present", "detail": ""})
    result = _resume(config, paused)
    assert result["status"] == "resume_blocked"
    assert result["failed_target"] == "org_identity_unconfirmed"
    assert result["can_resume"] is True
    assert commands == []


def test_resume_blocks_when_checkpoint_and_marker_record_different_orgs(tmp_path, monkeypatch) -> None:
    scenario_dir, commands, config = _identity_harness(tmp_path, monkeypatch, "run-id-conflict")
    paused = _pause_after_first_step(monkeypatch, config)
    write_json(scenario_dir / "signup-complete.json", {"org_alias": paused["org_alias"], "org_id": _REUSED_ID})
    commands.clear()
    monkeypatch.setattr(scenario_runner, "probe_org", lambda *_a, **_k: {"state": "present", "detail": "", "org_id": _SIGNED_UP_ID})
    result = _resume(config, paused)
    assert result["status"] == "resume_blocked" and result["failed_target"] == "org_identity_conflict"
    assert commands == []


def test_signup_without_a_readable_org_id_runs_no_step_and_deletes_nothing(tmp_path, monkeypatch) -> None:
    scenario_dir, commands, config = _identity_harness(tmp_path, monkeypatch, "run-id-unreadable")
    reads = []
    monkeypatch.setattr(scenario_runner, "display_org_id", lambda *_a, **_k: reads.append(1))
    result = scenario_runner.run_single_scenario(**config, keep_orgs=False, is_resume=False)
    assert result["status"] == "failed" and result["failed_target"] == "org_identity_unrecorded"
    assert result["can_resume"] is False
    assert len(reads) == 1
    assert [cmd[:3] for cmd in commands] == [["cci", "org", "scratch"], ["cci", "org", "info"]]
    assert "org_id" not in json.loads((scenario_dir / "signup-complete.json").read_text())
    assert not (scenario_dir / "checkpoint.json").exists()


def test_signup_stops_on_a_failed_read_rather_than_trusting_a_second_one(tmp_path, monkeypatch) -> None:
    """Between two reads the alias can be pointed at another org; that org must not become the build's."""
    scenario_dir, commands, config = _identity_harness(tmp_path, monkeypatch, "run-id-second-read")
    answers = iter([None, _REUSED_ID])
    monkeypatch.setattr(scenario_runner, "display_org_id", lambda *_a, **_k: next(answers))
    result = scenario_runner.run_single_scenario(**config, keep_orgs=False, is_resume=False)
    assert result["status"] == "failed" and result["failed_target"] == "org_identity_unrecorded"
    assert [cmd[:3] for cmd in commands] == [["cci", "org", "scratch"], ["cci", "org", "info"]]
    assert "org_id" not in json.loads((scenario_dir / "signup-complete.json").read_text())


def _org_info_prints(commands, printed_id):
    """run_command stub whose `cci org info` prints CumulusCI's table, styled as on a terminal."""
    def _run(_root, cmd, *_a, on_line=None, **_k):
        commands.append(list(cmd))
        if cmd[:3] == ["cci", "org", "info"] and on_line is not None:
            for line in ["  Org: a", "  \x1b[1minstance_url\x1b[0m   https://example.invalid",
                         f"  \x1b[1morg_id\x1b[0m         {printed_id}", "  \x1b[1mpassword\x1b[0m       <redacted>"]:
                on_line(line)
        return {"duration_seconds": 0.1, "exit_code": 0, "failure_signature": "", "failure_class": "none", "tail": []}
    return _run


def test_signup_records_the_id_cumulusci_printed_for_the_org_it_created(tmp_path, monkeypatch) -> None:
    scenario_dir, commands, config = _identity_harness(tmp_path, monkeypatch, "run-id-created")
    monkeypatch.setattr(scenario_runner, "run_command", _org_info_prints(commands, _SIGNED_UP_ID))
    # The sf alias already names another org: the creation result, not this read, is recorded.
    monkeypatch.setattr(scenario_runner, "display_org_id", lambda *_a, **_k: _REUSED_ID)
    paused = scenario_runner.run_single_scenario(**config, keep_orgs=False, is_resume=False, stop_after_step=2)
    assert paused["status"] == "paused"
    assert json.loads((scenario_dir / "signup-complete.json").read_text())["org_id"] == _SIGNED_UP_ID
    assert json.loads((scenario_dir / "checkpoint.json").read_text())["org_id"] == _SIGNED_UP_ID


@pytest.mark.parametrize("where", ["checkpoint", "marker"])
def test_resume_refuses_a_non_string_recorded_org_id(tmp_path, monkeypatch, where) -> None:
    """A hand-edited numeric id gets the structured refusal, not a TypeError."""
    scenario_dir, commands, config = _identity_harness(tmp_path, monkeypatch, f"run-id-numeric-{where}")
    scenario_dir.mkdir(parents=True)
    write_json(scenario_dir / "checkpoint.json", {"org_alias": "edited", "last_successful_step": 2,
                                                  "org_id": 123 if where == "checkpoint" else _SIGNED_UP_ID})
    write_json(scenario_dir / "signup-complete.json", {"org_alias": "edited",
                                                       "org_id": 123 if where == "marker" else _SIGNED_UP_ID})
    monkeypatch.setattr(scenario_runner, "probe_org", lambda *_a, **_k: {"state": "present", "detail": "", "org_id": _SIGNED_UP_ID})
    result = scenario_runner.run_single_scenario(
        **config, keep_orgs=False, is_resume=True, resume_from_step=4, existing_alias="edited",
    )
    assert result["status"] == "resume_blocked" and result["failed_target"] == "org_identity_conflict"
    assert result["can_resume"] is False and "not a valid" in result["failure_signature"]
    assert commands == []


def test_resume_of_a_checkpoint_without_an_org_id_is_refused(tmp_path, monkeypatch) -> None:
    """Runs from before ids were recorded must be adopted explicitly, not bound to the alias's org now."""
    scenario_dir, commands, config = _identity_harness(tmp_path, monkeypatch, "run-id-legacy")
    scenario_dir.mkdir(parents=True)
    write_json(scenario_dir / "checkpoint.json", {"org_alias": "legacy", "org_id": None, "last_successful_step": 2})
    write_json(scenario_dir / "signup-complete.json", {"org_alias": "legacy"})
    before = (scenario_dir / "checkpoint.json").read_text()
    monkeypatch.setattr(scenario_runner, "probe_org", lambda *_a, **_k: {"state": "present", "detail": "", "org_id": _SIGNED_UP_ID})
    monkeypatch.setattr(scenario_runner, "display_org_id", lambda *_a, **_k: _SIGNED_UP_ID)
    result = scenario_runner.run_single_scenario(
        **config, keep_orgs=False, is_resume=True, resume_from_step=4, existing_alias="legacy",
    )
    assert result["status"] == "resume_blocked" and result["failed_target"] == "org_identity_unrecorded"
    assert result["can_resume"] is False and "--adopt-scratch-id" in result["failure_signature"]
    assert commands == []
    assert (scenario_dir / "checkpoint.json").read_text() == before


def _binding(results):
    """A check_cci_binding stub answering from `results` in turn, recording each expected id."""
    calls = []

    def _check(_root, alias, expected):
        calls.append((alias, expected))
        return results[min(len(calls), len(results)) - 1]

    return _check, calls


_UNBOUND = ("CumulusCI's registration of `a` names Organization.Id `00D000000000002AAA`, not `x`.", False)


def test_resume_refuses_a_task_when_cci_registration_names_another_org(tmp_path, monkeypatch) -> None:
    """The sf alias still names the signed-up org, but CumulusCI would act on another."""
    scenario_dir, commands, config = _identity_harness(tmp_path, monkeypatch, "run-bind-resume")
    paused = _pause_after_first_step(monkeypatch, config)
    commands.clear()
    monkeypatch.setattr(scenario_runner, "probe_org", lambda *_a, **_k: {"state": "present", "detail": "", "org_id": _SIGNED_UP_ID})
    check, calls = _binding([_UNBOUND])
    monkeypatch.setattr(scenario_runner, "check_cci_binding", check)
    result = _resume(config, paused)
    assert result["status"] == "resume_blocked" and result["failed_target"] == "org_binding_mismatch"
    assert result["can_resume"] is True and result["failed_step"] == 4
    assert calls == [(paused["org_alias"], _SIGNED_UP_ID)]
    assert commands == []  # no step and no `cci org scratch_delete`


def test_cci_registration_is_checked_again_before_each_retry(tmp_path, monkeypatch) -> None:
    scenario_dir, commands, config = _identity_harness(tmp_path, monkeypatch, "run-bind-retry")
    monkeypatch.setattr(scenario_runner.time, "sleep", lambda _s: None)
    monkeypatch.setattr(scenario_runner, "run_command", lambda _r, cmd, *_a, **_k: (
        commands.append(list(cmd)) or {"duration_seconds": 0.1, "exit_code": 1 if cmd[1] == "task" else 0,
                                       "failure_signature": "timeout", "failure_class": "transient", "tail": []}
    ))
    check, calls = _binding([(None, False), ("Could not read CumulusCI's registration.", True)])
    monkeypatch.setattr(scenario_runner, "check_cci_binding", check)
    result = scenario_runner.run_single_scenario(**config, keep_orgs=False, is_resume=False)
    assert result["status"] == "failed" and result["failed_target"] == "org_binding_unconfirmed"
    assert result["can_resume"] is True and result["failure_class"] == "transient"
    assert "Retry 1 of step 2" in result["failure_signature"]
    assert len(calls) == 2
    assert [cmd for cmd in commands if cmd[1] == "task"] == [["cci", "task", "run", "first", "--org", result["org_alias"]]]
    assert not any(cmd[:3] == ["cci", "org", "scratch_delete"] for cmd in commands)
    assert json.loads((scenario_dir / "checkpoint.json").read_text())["failed_step"] == 2
    # The attempt that already ran stays in the receipt, ahead of the refusal row.
    rows = [json.loads(line) for line in (scenario_dir / "step_results.jsonl").read_text().splitlines()]
    step_two = [(row["phase"], row["status"]) for row in rows if row.get("step_number") == 2]
    assert step_two == [("prepare_step", "failed"), ("org_binding", "failed")]
    # The refused retry never ran, so no count or duration is reported for it.
    assert result["retry_count"] == 0 and result["total_retry_count"] == 0
    assert [row["retries_used"] for row in rows if row.get("step_number") == 2] == [0, 0]
    assert [row["duration_seconds"] for row in rows if row.get("phase") == "org_binding"][-1] == 0.0


def test_scratch_delete_is_skipped_when_cci_registration_names_another_org(tmp_path, monkeypatch) -> None:
    scenario_dir, commands, config = _identity_harness(tmp_path, monkeypatch, "run-bind-delete")
    monkeypatch.setattr(scenario_runner, "display_org_id", lambda *_a, **_k: _SIGNED_UP_ID)
    # Bound for both steps; another org by the time of the deletion.
    check, calls = _binding([(None, False), (None, False), _UNBOUND])
    monkeypatch.setattr(scenario_runner, "check_cci_binding", check)
    result = scenario_runner.run_single_scenario(**config, keep_orgs=False, is_resume=False)
    assert result["status"] == "success" and result["org_deleted"] is False
    assert len(calls) == 3
    assert not any(cmd[:3] == ["cci", "org", "scratch_delete"] for cmd in commands)
    rows = [json.loads(line) for line in (scenario_dir / "step_results.jsonl").read_text().splitlines()]
    assert rows[-1]["target_name"] == "scratch_delete" and rows[-1]["status"] == "skipped"


def _run_cci_script_without_cumulusci(real_run, displayed_id):
    """Runs the real CCI probe script where CumulusCI cannot be imported; fakes `sf org display`."""
    def _run(command, **kwargs):
        if command[1:2] == ["-c"]:
            return real_run([sys.executable, "-I", "-S", *command[1:]], **kwargs)
        return subprocess.CompletedProcess(command, 0, stdout=json.dumps({"result": {"id": displayed_id}}), stderr="")
    return _run


def test_check_cci_binding_answers(tmp_path, monkeypatch) -> None:
    def _answer(payload):
        return lambda command, **_k: subprocess.CompletedProcess(command, 0, stdout=json.dumps(payload), stderr="")

    monkeypatch.setattr(org_identity.subprocess, "run", _answer({"live": True, "org_id": _SIGNED_UP_ID[:15]}))
    assert org_identity.check_cci_binding(tmp_path, "a", _SIGNED_UP_ID) == (None, False)
    monkeypatch.setattr(org_identity.subprocess, "run", _answer({"live": True, "org_id": _REUSED_ID}))
    error, inconclusive = org_identity.check_cci_binding(tmp_path, "a", _SIGNED_UP_ID)
    assert error and _REUSED_ID in error and not inconclusive
    monkeypatch.setattr(org_identity.subprocess, "run", _answer({"live": False, "org_id": None}))
    error, inconclusive = org_identity.check_cci_binding(tmp_path, "a", _SIGNED_UP_ID)
    assert error and not inconclusive
    monkeypatch.setattr(org_identity.subprocess, "run", _answer({"unexpected": 1}))
    assert org_identity.check_cci_binding(tmp_path, "a", _SIGNED_UP_ID)[1] is True
    # A live registration that answers without a stored id says nothing about which org it is.
    for stored in (None, "not-an-id"):
        monkeypatch.setattr(org_identity.subprocess, "run", _answer({"live": True, "org_id": stored}))
        error, inconclusive = org_identity.check_cci_binding(tmp_path, "a", _SIGNED_UP_ID)
        assert error and inconclusive


def test_adoption_with_a_registration_that_stores_no_id_is_inconclusive(tmp_path, monkeypatch) -> None:
    def _run(command, **_k):
        payload = ({"registered_scratch": True, "org_id": None} if command[1:2] == ["-c"]
                   else {"result": {"id": _SIGNED_UP_ID}})
        return subprocess.CompletedProcess(command, 0, stdout=json.dumps(payload), stderr="")

    monkeypatch.setattr(org_identity.subprocess, "run", _run)
    error, inconclusive = org_identity.check_adopted_org(tmp_path, "a", "sf-a", _SIGNED_UP_ID)
    assert error and inconclusive


def test_check_cci_binding_import_failure_is_inconclusive(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(org_identity.subprocess, "run", _run_cci_script_without_cumulusci(subprocess.run, _SIGNED_UP_ID))
    error, inconclusive = org_identity.check_cci_binding(tmp_path, "a", _SIGNED_UP_ID)
    assert error and inconclusive


def test_check_cci_binding_probe_exception_of_any_kind_is_inconclusive(tmp_path, monkeypatch) -> None:
    def _raise(*_a, **_k):
        raise RuntimeError("keychain exploded")

    monkeypatch.setattr(org_identity.subprocess, "run", _raise)
    error, inconclusive = org_identity.check_cci_binding(tmp_path, "a", _SIGNED_UP_ID)
    assert error and inconclusive


def test_adoption_probe_import_failure_is_inconclusive_not_a_mismatch(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(org_identity.subprocess, "run", _run_cci_script_without_cumulusci(subprocess.run, "00D000000000000AAA"))
    error, inconclusive = org_identity.check_adopted_org(tmp_path, "a", "sf-a", "00D000000000000AAA")
    assert error and inconclusive


@pytest.mark.parametrize("probe_error", [RuntimeError("keychain"), PermissionError("denied")])
def test_adoption_probe_exception_of_any_kind_is_inconclusive(tmp_path, monkeypatch, probe_error) -> None:
    def _raise(*_a, **_k):
        raise probe_error

    monkeypatch.setattr(org_identity.subprocess, "run", _raise)
    error, inconclusive = org_identity.check_adopted_org(tmp_path, "a", "sf-a", "00D000000000000AAA")
    assert error and inconclusive


def test_adoption_resume_with_a_failed_cci_import_stays_resumable(tmp_path, monkeypatch) -> None:
    run_dir = tmp_path / "runs" / "run-adopt-import"
    scenario_dir = run_dir / "scenarios" / "ent-default"
    project_root = scenario_dir / "cci_project"
    project_root.mkdir(parents=True)
    monkeypatch.setattr(scenario_runner, "compose_flags", lambda _d, _o: {"demo": True})
    monkeypatch.setattr(scenario_runner, "prepare_scenario_project_root", lambda **_k: project_root)
    monkeypatch.setattr(scenario_runner, "cleanup_scenario_project_root", lambda _r: None)
    monkeypatch.setattr(scenario_runner, "write_build_provenance", lambda **_k: None)
    monkeypatch.setattr(scenario_runner, "run_command", lambda *_a, **_k: pytest.fail("a command ran"))
    monkeypatch.setattr(org_identity.subprocess, "run", _run_cci_script_without_cumulusci(subprocess.run, "00D000000000000AAA"))
    result = scenario_runner.run_single_scenario(
        root=tmp_path, scenario=_base_scenario(), run_dir=run_dir,
        prepare_steps=[Step(step_number=1, target_type="task", target_name="first", when=None)],
        default_flags={"demo": True}, base_cci={"project": {"name": "rlm-base"}},
        skip_validate=True, keep_orgs=True, is_resume=True, resume_from_step=1,
        existing_alias="harness-ent-default-1", adopt_scratch_id="00D000000000000AAA",
    )
    assert result["status"] == "resume_blocked" and result["can_resume"] is True
    assert result["failed_target"] == "org_adoption:identity_check"


def test_display_org_id_returns_only_a_valid_org_id(tmp_path, monkeypatch) -> None:
    def _run(displayed):
        return lambda command, **_k: subprocess.CompletedProcess(
            command, 0, stdout=json.dumps({"result": {"id": displayed}}), stderr="")

    monkeypatch.setattr(org_identity.subprocess, "run", _run(_SIGNED_UP_ID))
    assert org_identity.display_org_id(tmp_path, "sf-a") == _SIGNED_UP_ID
    monkeypatch.setattr(org_identity.subprocess, "run", _run("TOKEN-CANARY"))
    assert org_identity.display_org_id(tmp_path, "sf-a") is None


def test_build_stamp_env_uses_only_known_run_manifest_values(tmp_path) -> None:
    run_dir = tmp_path / "run-9"
    run_dir.mkdir()
    (run_dir / "run_manifest.json").write_text(
        json.dumps({"git_sha": "abc", "started_at": "2026-01-01T00:00:00Z"}), encoding="utf-8"
    )
    scenario_dir = run_dir / "scenarios" / "s"

    env = scenario_runner.build_stamp_env(run_dir, "s")

    assert env == {
        "RLM_BUILD_RUN_ID": "run-9",
        "RLM_BUILD_SCENARIO": "s",
        "RLM_BUILD_STARTED_AT": "2026-01-01T00:00:00Z",
        "RLM_BUILD_START_COMMIT": "abc",
        "RLM_BUILD_START_DIRTY": "",
    }


def test_build_stamp_env_blanks_start_values_the_manifest_lacks(tmp_path) -> None:
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    env = scenario_runner.build_stamp_env(run_dir, "s")
    for key in ("RLM_BUILD_STARTED_AT", "RLM_BUILD_START_COMMIT", "RLM_BUILD_START_DIRTY"):
        assert env[key] == ""  # blank overrides a value exported in the parent environment


def test_build_stamp_env_does_not_infer_missing_start_dirty(tmp_path, monkeypatch) -> None:
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    manifest = run_dir / "run_manifest.json"
    manifest.write_text(json.dumps({"git_sha": "abc"}), encoding="utf-8")
    monkeypatch.setattr(scenario_runner, "_start_dirty", lambda _root: pytest.fail("must not resample"))
    env = scenario_runner.build_stamp_env(run_dir, "s")
    assert manifest.read_text(encoding="utf-8") == json.dumps({"git_sha": "abc"})
    assert env["RLM_BUILD_START_DIRTY"] == ""


def test_stamp_retry_does_not_reuse_old_or_previous_attempt_receipts(tmp_path, monkeypatch) -> None:
    run_dir = tmp_path / "runs" / "run-stamp-retry"
    run_dir.mkdir(parents=True)
    scenario_dir = run_dir / "scenarios" / "ent-default"
    scenario_dir.mkdir(parents=True)
    stale = {"commit": "old", "flow": "old"}
    (scenario_dir / "build_stamp.json").write_text(json.dumps(stale), encoding="utf-8")

    monkeypatch.setattr(scenario_runner, "compose_flags", lambda _defaults, _overrides: {"demo": True})
    monkeypatch.setattr(scenario_runner, "prepare_scenario_project_root", lambda **_kwargs: scenario_dir / "cci_project")
    monkeypatch.setattr(scenario_runner, "cleanup_scenario_project_root", lambda _root: None)
    monkeypatch.setattr(scenario_runner, "write_build_provenance", lambda **_kwargs: None)
    monkeypatch.setattr(scenario_runner, "evaluate_when", lambda *_args, **_kwargs: True)
    monkeypatch.setattr(scenario_runner, "probe_org", lambda *_args, **_kwargs: {"state": "present", "detail": ""})
    monkeypatch.setattr(scenario_runner.time, "sleep", lambda _seconds: None)

    stamp_outputs = []
    attempts = 0

    def fake_run_command(_root, command, *_args, **kwargs):
        nonlocal attempts
        if command[:3] == ["cci", "org", "scratch"] or command[:3] == ["cci", "org", "info"]:
            return {"duration_seconds": 0, "exit_code": 0, "failure_signature": "", "failure_class": "none", "tail": []}
        attempts += 1
        output_path = kwargs["env"]["RLM_BUILD_STAMP_OUT"]
        stamp_outputs.append(output_path)
        # The task opens its receipt path exclusively: the runner must not have created it.
        assert not Path(output_path).exists()
        if attempts == 1:
            Path(output_path).write_text(json.dumps({"commit": "first-attempt", "read_back": "match"}), encoding="utf-8")
            return {"duration_seconds": 0, "exit_code": 1, "failure_signature": "temporary", "failure_class": "transient", "tail": []}
        return {"duration_seconds": 0, "exit_code": 1, "failure_signature": "failed before stamp", "failure_class": "unknown", "tail": []}

    monkeypatch.setattr(scenario_runner, "run_command", fake_run_command)
    result = scenario_runner.run_single_scenario(
        root=tmp_path,
        scenario=_base_scenario(),
        run_dir=run_dir,
        prepare_steps=[Step(step_number=1, target_type="flow", target_name="stamp_git_commit", when=None)],
        default_flags={"demo": True},
        base_cci={},
        skip_validate=True,
        keep_orgs=True,
        is_resume=False,
    )

    assert result["status"] == "failed"
    assert len(stamp_outputs) == 2 and stamp_outputs[0] != stamp_outputs[1]
    rows = [json.loads(line) for line in (scenario_dir / "step_results.jsonl").read_text(encoding="utf-8").splitlines()]
    stamp_event = next(row for row in rows if row.get("target_name") == "stamp_git_commit"
                       and row.get("phase") == "prepare_step")
    assert [r["phase"] for r in rows if r.get("target_name") == "stamp_git_commit"].count("stamp_attempt") == 2
    assert "stamp_receipt" not in stamp_event
    assert not Path(stamp_outputs[0]).exists() and not Path(stamp_outputs[1]).exists()
    assert (scenario_dir / "build_stamp.json").read_text(encoding="utf-8") == json.dumps(stale)


def test_build_stamp_env_keeps_corrupt_manifest_and_does_not_sample_dirty(tmp_path, monkeypatch) -> None:
    run_dir = tmp_path / "run-corrupt"
    run_dir.mkdir()
    manifest = run_dir / "run_manifest.json"
    manifest.write_text("{not json", encoding="utf-8")
    monkeypatch.setattr(scenario_runner, "_start_dirty", lambda _root: pytest.fail("must not resample"))

    env = scenario_runner.build_stamp_env(run_dir, "s")

    assert manifest.read_text(encoding="utf-8") == "{not json"
    assert env["RLM_BUILD_START_DIRTY"] == ""


def test_start_dirty_survives_undecodable_git_output(tmp_path, monkeypatch) -> None:
    def boom(*_a, **_k):
        raise UnicodeDecodeError("utf-8", b"\xff", 0, 1, "bad")

    monkeypatch.setattr(scenario_runner.subprocess, "run", boom)
    assert scenario_runner._start_dirty(tmp_path) is None


def _run_stamp_step(tmp_path, monkeypatch, receipt_text):
    """Run one stamp step whose task writes ``receipt_text`` and return its result event."""
    run_dir = tmp_path / "runs" / "run-receipt"
    run_dir.mkdir(parents=True)
    scenario_dir = run_dir / "scenarios" / "ent-default"
    scenario_dir.mkdir(parents=True)
    monkeypatch.setattr(scenario_runner, "compose_flags", lambda _d, _o: {"demo": True})
    monkeypatch.setattr(scenario_runner, "prepare_scenario_project_root", lambda **_k: scenario_dir / "cci_project")
    monkeypatch.setattr(scenario_runner, "cleanup_scenario_project_root", lambda _root: None)
    monkeypatch.setattr(scenario_runner, "write_build_provenance", lambda **_k: None)
    monkeypatch.setattr(scenario_runner, "evaluate_when", lambda *_a, **_k: True)
    monkeypatch.setattr(scenario_runner, "probe_org", lambda *_a, **_k: {"state": "present", "detail": ""})

    def fake_run_command(_root, command, *_args, **kwargs):
        if command[:3] in (["cci", "org", "scratch"], ["cci", "org", "info"]):
            return {"duration_seconds": 0, "exit_code": 0, "failure_signature": "", "failure_class": "none", "tail": []}
        Path(kwargs["env"]["RLM_BUILD_STAMP_OUT"]).write_text(receipt_text, encoding="utf-8")
        return {"duration_seconds": 0, "exit_code": 0, "failure_signature": "", "failure_class": "none", "tail": []}

    monkeypatch.setattr(scenario_runner, "run_command", fake_run_command)
    result = scenario_runner.run_single_scenario(
        root=tmp_path, scenario=_base_scenario(), run_dir=run_dir,
        prepare_steps=[Step(step_number=1, target_type="flow", target_name="stamp_git_commit", when=None)],
        default_flags={"demo": True}, base_cci={}, skip_validate=True, keep_orgs=True, is_resume=False,
    )
    rows = [json.loads(l) for l in (scenario_dir / "step_results.jsonl").read_text(encoding="utf-8").splitlines()]
    done = next(r for r in rows if r.get("phase") == "prepare_step" and r.get("target_name") == "stamp_git_commit")
    return result, done


@pytest.mark.parametrize("receipt_text", [
    "{not json",                                 # malformed
    "[]",                                        # not an object
    json.dumps({"records": []}),                 # no verdict
    json.dumps({"read_back": None}),
    json.dumps({"read_back": ""}),
    json.dumps({"read_back": ["match"]}),
    json.dumps({"read_back": "ok"}),             # not a known verdict
])
def test_an_unreadable_stamp_receipt_fails_the_step_instead_of_recording_success(
        tmp_path, monkeypatch, receipt_text) -> None:
    result, done = _run_stamp_step(tmp_path, monkeypatch, receipt_text)
    assert result["status"] == "failed"
    assert done["status"] == "failed" and done["failure_class"] == "stamp_receipt_unreadable"
    assert "stamp_receipt" not in done


def test_a_stamp_receipt_that_cannot_be_read_fails_the_step(tmp_path, monkeypatch) -> None:
    real_load_json = scenario_runner.load_json

    def boom(path):
        if Path(path).name.startswith("build_stamp_"):
            raise OSError("permission denied")
        return real_load_json(path)

    monkeypatch.setattr(scenario_runner, "load_json", boom)
    result, done = _run_stamp_step(tmp_path, monkeypatch, json.dumps({"read_back": "match"}))
    assert result["status"] == "failed"
    assert done["failure_class"] == "stamp_receipt_unreadable"
    assert done["failure_signature"] == "stamp receipt unreadable: OSError"


def test_the_runner_accepts_exactly_the_verdicts_the_stamp_task_writes() -> None:
    from scripts.build_stamp import org
    from tasks.rlm_stamp_commit import FAILED

    assert scenario_runner._STAMP_VERDICTS == {org.MATCH, org.MISMATCH, org.UNVERIFIED, FAILED}


@pytest.mark.parametrize("verdict", ["match", "mismatch", "unverified", "failed"])
def test_a_stamp_receipt_with_a_known_verdict_reaches_the_result_event(tmp_path, monkeypatch, verdict) -> None:
    receipt = {"read_back": verdict, "records": []}
    _result, done = _run_stamp_step(tmp_path, monkeypatch, json.dumps(receipt))
    assert done["status"] == "success"
    assert done["stamp_receipt"] == receipt


def test_start_dirty_samples_the_tree_by_the_stamp_rule(tmp_path) -> None:
    def git(*args):
        subprocess.run(["git", "-C", str(tmp_path), *args], check=True, capture_output=True)

    built = tmp_path / "unpackaged" / "post_ux" / "built.xml"
    built.parent.mkdir(parents=True)
    built.write_text("x", encoding="utf-8")
    git("init", "-q")
    git("add", ".")
    git("-c", "user.email=t@example.com", "-c", "user.name=t", "commit", "-q", "-m", "x")
    assert scenario_runner._start_dirty(tmp_path) is False
    built.write_text("rebuilt", encoding="utf-8")  # the tracked output a build rewrites
    assert scenario_runner._start_dirty(tmp_path) is False  # build output never counts
    (tmp_path / "edited.txt").write_text("x", encoding="utf-8")
    assert scenario_runner._start_dirty(tmp_path) is True


def test_a_refused_retry_keeps_the_stamp_verdict_and_removes_the_attempt_file(tmp_path, monkeypatch) -> None:
    scenario_dir, _commands, config = _identity_harness(tmp_path, monkeypatch, "run-bind-stamp")
    config["prepare_steps"] = [Step(2, "task", "stamp_git_commit", None)]
    monkeypatch.setattr(scenario_runner.time, "sleep", lambda _s: None)
    outputs = []

    def _stamp(_root, cmd, *_a, **kwargs):
        if "RLM_BUILD_STAMP_OUT" not in (kwargs.get("env") or {}):
            return {"duration_seconds": 0, "exit_code": 0, "failure_signature": "", "failure_class": "none", "tail": []}
        path = kwargs["env"]["RLM_BUILD_STAMP_OUT"]
        outputs.append(path)
        Path(path).write_text(json.dumps({"read_back": "failed", "error": "deploy timed out"}), encoding="utf-8")
        return {"duration_seconds": 0.1, "exit_code": 1, "failure_signature": "timeout",
                "failure_class": "transient", "tail": ["stamp tail"]}

    monkeypatch.setattr(scenario_runner, "run_command", _stamp)
    check, _calls = _binding([(None, False), ("Could not read CumulusCI's registration.", True)])
    monkeypatch.setattr(scenario_runner, "check_cci_binding", check)
    result = scenario_runner.run_single_scenario(**config, keep_orgs=False, is_resume=False)
    assert result["failed_target"] == "org_binding_unconfirmed" and len(outputs) == 1
    rows = [json.loads(line) for line in (scenario_dir / "step_results.jsonl").read_text().splitlines()]
    failed = next(row for row in rows if row.get("phase") == "prepare_step")
    assert failed["stamp_receipt"]["read_back"] == "failed" and failed["tail"] == ["stamp tail"]
    assert not Path(outputs[0]).exists()
