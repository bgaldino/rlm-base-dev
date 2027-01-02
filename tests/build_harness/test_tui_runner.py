"""Tests for scripts.build_harness.tui.runner."""

from __future__ import annotations

from pathlib import Path
from threading import Event
from types import SimpleNamespace
from typing import Any, Dict, List

import pytest
import yaml

from scripts.build_harness.harness.execution import PreflightFailure
from scripts.build_harness.tui import runner
from scripts.build_harness.tui.state import BuildConfig, RunEvent, RunEventKind


def _emit_collector(events: List[RunEvent]):
    def _emit(event: RunEvent) -> None:
        events.append(event)

    return _emit


def _build_config(*, overrides: Dict[str, bool]) -> BuildConfig:
    return BuildConfig(
        org_shape="ent",
        org_alias="ent-tui-a3f9",
        days=30,
        flag_overrides=overrides,
        dev_hub="selected-hub",
    )


def test_run_build_materializes_workspace_with_overrides(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(runner, "ROOT", tmp_path)
    base_cci = {"project": {"custom": {"commerce": True, "approvals": True}}, "flows": {"prepare_rlm_org": {"steps": {}}}, "orgs": {"scratch": {"ent": {"config_file": "orgs/ent.json", "days": 30}}}}
    monkeypatch.setattr(runner, "load_cci", lambda _: base_cci)
    monkeypatch.setattr(runner, "load_prepare_steps", lambda _: [])

    observed: Dict[str, Any] = {"project_root": None, "custom": None, "commands": []}

    def _run_command(*args, **kwargs):
        observed["commands"].append(list(args[0]))
        observed["project_root"] = kwargs.get("cwd")
        return {"duration_seconds": 0.01, "exit_code": 0, "failure_signature": ""}

    def _cleanup(project_root: Path):
        payload = yaml.safe_load((project_root / "cumulusci.yml").read_text(encoding="utf-8"))
        observed["custom"] = payload["project"]["custom"]
        return None

    monkeypatch.setattr(runner, "_run_command", _run_command)
    monkeypatch.setattr(runner, "cleanup_scenario_project_root", _cleanup)

    events: List[RunEvent] = []
    config = _build_config(
        overrides={"commerce": False},
    )
    code = runner.run_build(config=config, stop_event=Event(), emit=_emit_collector(events))

    assert code == 0
    assert observed["project_root"] is not None
    assert observed["custom"] == {"commerce": False, "approvals": True}
    assert observed["commands"][:2] == [
        ["cci", "org", "scratch", "ent", "ent-tui-a3f9", "--days", "30", "--devhub", "selected-hub"],
        ["cci", "org", "info", "ent-tui-a3f9"],
    ]


def test_run_build_cleans_up_workspace_on_success(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(runner, "ROOT", tmp_path)
    monkeypatch.setattr(runner, "load_cci", lambda _: {"project": {"custom": {}}, "flows": {"prepare_rlm_org": {"steps": {}}}, "orgs": {"scratch": {"ent": {"config_file": "orgs/ent.json", "days": 30}}}})
    monkeypatch.setattr(
        runner,
        "load_prepare_steps",
        lambda _: [SimpleNamespace(step_number=1, target_type="task", target_name="demo", when=None)],
    )

    cleanup_calls = {"count": 0}

    def _cleanup(project_root: Path):
        cleanup_calls["count"] += 1
        return None

    monkeypatch.setattr(runner, "cleanup_scenario_project_root", _cleanup)
    monkeypatch.setattr(runner, "evaluate_when", lambda *_args, **_kwargs: True)
    monkeypatch.setattr(
        runner,
        "_run_command",
        lambda *_args, **_kwargs: {"duration_seconds": 0.01, "exit_code": 0, "failure_signature": ""},
    )

    events: List[RunEvent] = []
    config = _build_config(overrides={})
    code = runner.run_build(config=config, stop_event=Event(), emit=_emit_collector(events))

    assert code == 0
    assert cleanup_calls["count"] == 1
    step_started_numbers = [
        int(event.payload.get("step_number", -1))
        for event in events
        if event.kind.value == "step_started"
    ]
    assert step_started_numbers[:2] == [0, 1]


def test_run_build_cleans_up_workspace_on_failure(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(runner, "ROOT", tmp_path)
    monkeypatch.setattr(runner, "load_cci", lambda _: {"project": {"custom": {}}, "flows": {"prepare_rlm_org": {"steps": {}}}, "orgs": {"scratch": {"ent": {"config_file": "orgs/ent.json", "days": 30}}}})
    monkeypatch.setattr(runner, "load_prepare_steps", lambda _: [])

    cleanup_calls = {"count": 0}

    def _cleanup(project_root: Path):
        cleanup_calls["count"] += 1
        return None

    monkeypatch.setattr(runner, "cleanup_scenario_project_root", _cleanup)
    monkeypatch.setattr(
        runner,
        "_run_command",
        lambda *_args, **_kwargs: {
            "duration_seconds": 0.02,
            "exit_code": 42,
            "failure_signature": "synthetic failure",
        },
    )

    events: List[RunEvent] = []
    config = _build_config(overrides={})
    code = runner.run_build(config=config, stop_event=Event(), emit=_emit_collector(events))

    assert code == 42
    assert cleanup_calls["count"] == 1
    assert any(event.kind.value == "run_failed" for event in events)


def test_run_build_fails_when_org_materialization_fails(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(runner, "ROOT", tmp_path)
    monkeypatch.setattr(
        runner,
        "load_cci",
        lambda _: {
            "project": {"custom": {}},
            "flows": {"prepare_rlm_org": {"steps": {}}},
            "orgs": {"scratch": {"ent": {"config_file": "orgs/ent.json", "days": 30}}},
        },
    )
    monkeypatch.setattr(runner, "load_prepare_steps", lambda _: [])
    monkeypatch.setattr(runner, "cleanup_scenario_project_root", lambda _root: None)

    call_state = {"count": 0}

    def _run_command(*_args, **_kwargs):
        call_state["count"] += 1
        if call_state["count"] == 1:
            return {"duration_seconds": 0.02, "exit_code": 0, "failure_signature": ""}
        return {"duration_seconds": 0.02, "exit_code": 9, "failure_signature": "materialize failed"}

    monkeypatch.setattr(runner, "_run_command", _run_command)

    events: List[RunEvent] = []
    config = _build_config(overrides={})
    code = runner.run_build(config=config, stop_event=Event(), emit=_emit_collector(events))

    assert code == 9
    assert any(
        event.kind.value == "run_failed"
        and event.payload.get("message") == "Scratch org materialization failed."
        for event in events
    )
    assert any(
        event.kind.value == "step_failed" and int(event.payload.get("step_number", -1)) == 0
        for event in events
    )


def test_run_build_emits_cancelled_when_stopped_during_org_create(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(runner, "ROOT", tmp_path)
    monkeypatch.setattr(
        runner,
        "load_cci",
        lambda _: {
            "project": {"custom": {}},
            "flows": {"prepare_rlm_org": {"steps": {}}},
            "orgs": {"scratch": {"ent": {"config_file": "orgs/ent.json", "days": 30}}},
        },
    )
    monkeypatch.setattr(runner, "load_prepare_steps", lambda _: [])
    monkeypatch.setattr(runner, "cleanup_scenario_project_root", lambda _root: None)

    stop_event = Event()
    stop_event.set()
    monkeypatch.setattr(
        runner,
        "_run_command",
        lambda *_args, **_kwargs: {
            "duration_seconds": 0.02,
            "exit_code": 130,
            "failure_signature": "terminated",
        },
    )

    events: List[RunEvent] = []
    config = _build_config(overrides={})
    code = runner.run_build(config=config, stop_event=stop_event, emit=_emit_collector(events))

    assert code == 130
    assert any(event.kind.value == "run_cancelled" for event in events)
    assert not any(event.kind.value == "run_failed" for event in events)


def test_run_build_emits_cancelled_when_stopped_during_materialization(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(runner, "ROOT", tmp_path)
    monkeypatch.setattr(
        runner,
        "load_cci",
        lambda _: {
            "project": {"custom": {}},
            "flows": {"prepare_rlm_org": {"steps": {}}},
            "orgs": {"scratch": {"ent": {"config_file": "orgs/ent.json", "days": 30}}},
        },
    )
    monkeypatch.setattr(runner, "load_prepare_steps", lambda _: [])
    monkeypatch.setattr(runner, "cleanup_scenario_project_root", lambda _root: None)

    call_state = {"count": 0}
    stop_event = Event()

    def _run_command(*_args, **_kwargs):
        call_state["count"] += 1
        if call_state["count"] == 1:
            stop_event.set()
            return {"duration_seconds": 0.02, "exit_code": 0, "failure_signature": ""}
        return {"duration_seconds": 0.02, "exit_code": 130, "failure_signature": "terminated"}

    monkeypatch.setattr(runner, "_run_command", _run_command)

    events: List[RunEvent] = []
    config = _build_config(overrides={})
    code = runner.run_build(config=config, stop_event=stop_event, emit=_emit_collector(events))

    assert code == 130
    assert any(event.kind.value == "run_cancelled" for event in events)
    assert not any(
        event.kind.value == "run_failed"
        and event.payload.get("message") == "Scratch org materialization failed."
        for event in events
    )


def test_extract_flag_groups_and_comments_parses_group_headers_and_inline_comments(tmp_path, monkeypatch) -> None:
    cci_file = tmp_path / "cumulusci.yml"
    cci_file.write_text(
        "\n".join(
            [
                "project:",
                "  custom:",
                "    # Core Flags",
                "    commerce: true  # Controls commerce steps",
                "    billing: false",
                "    # Experimental",
                "    trial_feature: true # Experimental trial behavior",
            ]
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(runner, "CCI_FILE", cci_file)

    groups, comments = runner._extract_flag_groups_and_comments(
        {"commerce": True, "billing": False, "trial_feature": True}
    )

    assert groups == [
        ("Core Flags", ["commerce", "billing"]),
        ("Experimental", ["trial_feature"]),
    ]
    assert comments["commerce"] == "Controls commerce steps"
    assert comments["trial_feature"] == "Experimental trial behavior"


def test_extract_flag_groups_and_comments_includes_unseen_bool_flags(tmp_path, monkeypatch) -> None:
    cci_file = tmp_path / "cumulusci.yml"
    cci_file.write_text(
        "\n".join(
            [
                "project:",
                "  custom:",
                "    # Core",
                "    commerce: true",
            ]
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(runner, "CCI_FILE", cci_file)

    groups, comments = runner._extract_flag_groups_and_comments(
        {"commerce": True, "billing": False}
    )

    assert groups == [("Core", ["commerce"]), ("Other Flags", ["billing"])]
    assert comments == {}


def test_run_command_clears_failure_signature_on_success(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(
        runner,
        "run_command_stream",
        lambda *_args, **_kwargs: {
            "duration_seconds": 0.01,
            "exit_code": 0,
            "failure_signature": "stale failure",
        },
    )
    events: List[RunEvent] = []
    result = runner._run_command(
        ["cci", "task", "run", "demo"],
        stop_event=Event(),
        emit=_emit_collector(events),
        phase="prepare_step",
        step_number=1,
        step_label="task:demo",
        cwd=tmp_path,
    )

    assert result["exit_code"] == 0
    assert result["failure_signature"] == ""
    finished_event = next(event for event in events if event.kind.value == "command_finished")
    assert finished_event.payload["failure_signature"] == ""


@pytest.mark.parametrize("warning", ["", "THE STEP DID NOT STOP"])
def test_run_command_passes_on_a_stop_that_was_not_clean(tmp_path, monkeypatch, warning) -> None:
    stopped = {"duration_seconds": 1, "exit_code": -9, "failure_signature": "", "stop_warning": warning}
    monkeypatch.setattr(runner, "run_command_stream", lambda *_args, **_kwargs: stopped)
    events: List[RunEvent] = []
    runner._run_command(
        ["cci"], stop_event=Event(), emit=_emit_collector(events), phase="p", step_number=1, step_label="x", cwd=tmp_path
    )
    told = [event.payload["message"] for event in events if event.kind.value == "stop_warning"]
    assert told == ([warning] if warning else [])


def test_create_workspace_dir_uses_unique_suffixes(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(runner.os, "getpid", lambda: 12345)
    values = iter([111, 112])
    monkeypatch.setattr(runner.time, "time_ns", lambda: next(values))

    first = runner._create_workspace_dir(tmp_path, "ent-tui", "20260505T120000Z")
    second = runner._create_workspace_dir(tmp_path, "ent-tui", "20260505T120000Z")

    assert first != second
    assert first.exists()
    assert second.exists()


def _robot_workspace_build(
    tmp_path, monkeypatch, *, step_exit: int, create_exit: int = 0, cancel: bool = False
):
    """Run run_build with the real workspace prepare/cleanup and a fake Robot step."""
    (tmp_path / "robot" / "rlm-base" / "tests").mkdir(parents=True)
    monkeypatch.setattr(runner, "ROOT", tmp_path)
    monkeypatch.setattr(runner, "load_cci", lambda _: {"project": {"custom": {}}, "flows": {"prepare_rlm_org": {"steps": {}}}, "orgs": {"scratch": {"ent": {"config_file": "orgs/ent.json", "days": 30}}}})
    monkeypatch.setattr(
        runner,
        "load_prepare_steps",
        lambda _: [SimpleNamespace(step_number=1, target_type="task", target_name="robot_step", when=None)],
    )
    monkeypatch.setattr(runner, "evaluate_when", lambda *_args, **_kwargs: True)
    stop_event = Event()

    def _run_command(command, *_args, **kwargs):
        command = list(command)
        if command[:3] == ["cci", "org", "scratch"]:
            return {"duration_seconds": 0.01, "exit_code": create_exit, "failure_signature": ""}
        if "robot_step" in command:
            results = Path(kwargs["cwd"]) / "robot" / "rlm-base" / "results"
            results.mkdir(parents=True, exist_ok=True)
            (results / "output.xml").write_text("<robot/>\n", encoding="utf-8")
            if cancel:
                stop_event.set()
            return {"duration_seconds": 0.01, "exit_code": step_exit, "failure_signature": "robot failed"}
        return {"duration_seconds": 0.01, "exit_code": 0, "failure_signature": ""}

    monkeypatch.setattr(runner, "_run_command", _run_command)
    events: List[RunEvent] = []
    code = runner.run_build(config=_build_config(overrides={}), stop_event=stop_event, emit=_emit_collector(events))
    return code, tmp_path / ".harness" / "tui-runs"


def _assert_robot_output_kept(tui_runs: Path) -> None:
    workspaces = list(tui_runs.iterdir())
    assert len(workspaces) == 1
    # The kept folder is findable by the org alias the run log records.
    assert "-ent-tui-a3f9-" in workspaces[0].name
    assert sorted(path.name for path in workspaces[0].iterdir()) == ["robot_results"]
    kept = workspaces[0] / "robot_results" / "output.xml"
    assert kept.read_text(encoding="utf-8") == "<robot/>\n"


def test_run_build_success_removes_workspace_and_robot_results(tmp_path, monkeypatch) -> None:
    code, tui_runs = _robot_workspace_build(tmp_path, monkeypatch, step_exit=0)

    assert code == 0
    assert list(tui_runs.iterdir()) == [], "a successful build must not leave its workspace"


def test_run_build_failure_keeps_robot_output(tmp_path, monkeypatch) -> None:
    code, tui_runs = _robot_workspace_build(tmp_path, monkeypatch, step_exit=7)

    assert code == 7
    _assert_robot_output_kept(tui_runs)


def test_run_build_cancel_keeps_robot_output(tmp_path, monkeypatch) -> None:
    code, tui_runs = _robot_workspace_build(tmp_path, monkeypatch, step_exit=1, cancel=True)

    assert code == 130
    _assert_robot_output_kept(tui_runs)


def test_run_build_failure_without_robot_output_removes_workspace(tmp_path, monkeypatch) -> None:
    code, tui_runs = _robot_workspace_build(tmp_path, monkeypatch, step_exit=0, create_exit=5)

    assert code == 5
    assert list(tui_runs.iterdir()) == []


def test_run_build_fails_loudly_when_cci_ignores_the_overrides(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(runner, "ROOT", tmp_path)
    base_cci = {"project": {"custom": {"large_stx": False}}, "flows": {"prepare_rlm_org": {"steps": {}}}, "orgs": {"scratch": {"ent": {"config_file": "orgs/ent.json", "days": 30}}}}
    monkeypatch.setattr(runner, "load_cci", lambda _: base_cci)
    monkeypatch.setattr(runner, "load_prepare_steps", lambda _: [])
    monkeypatch.setattr(runner, "verify_project_flags", lambda _root, _flags: PreflightFailure("CCI read large_stx=False", "deterministic"))
    commands: List[Any] = []
    monkeypatch.setattr(
        runner,
        "_run_command",
        lambda *args, **kwargs: commands.append(args[0]) or {"duration_seconds": 0, "exit_code": 0, "failure_signature": ""},
    )
    monkeypatch.setattr(runner, "cleanup_scenario_project_root", lambda _root: None)

    events: List[RunEvent] = []
    code = runner.run_build(
        config=_build_config(overrides={"large_stx": True}), stop_event=Event(), emit=_emit_collector(events)
    )
    assert code == 20
    assert commands == []
    failed = [e for e in events if e.kind.name == "RUN_FAILED"]
    assert failed and "large_stx=False" in failed[0].payload["message"]


def _flag_rules_build(tmp_path, monkeypatch, custom: Dict[str, Any]):
    monkeypatch.setattr(runner, "ROOT", tmp_path)
    base_cci = {"project": {"custom": custom}, "flows": {"prepare_rlm_org": {"steps": {}}}, "orgs": {"scratch": {"ent": {"config_file": "orgs/ent.json", "days": 30}}}}
    monkeypatch.setattr(runner, "load_cci", lambda _: base_cci)
    monkeypatch.setattr(runner, "load_prepare_steps", lambda _: [])
    monkeypatch.setattr(runner, "cleanup_scenario_project_root", lambda _root: None)
    commands: List[Any] = []
    monkeypatch.setattr(
        runner,
        "_run_command",
        lambda *args, **kwargs: commands.append(args[0]) or {"duration_seconds": 0, "exit_code": 0, "failure_signature": ""},
    )
    events: List[RunEvent] = []
    code = runner.run_build(config=_build_config(overrides={}), stop_event=Event(), emit=_emit_collector(events))
    return code, commands, events


def test_run_build_stops_before_the_org_when_flags_contradict(tmp_path, monkeypatch) -> None:
    code, commands, events = _flag_rules_build(tmp_path, monkeypatch, {"tso": True})
    assert (code, commands) == (20, [])
    failed = [e for e in events if e.kind.name == "RUN_FAILED"]
    assert len(failed) == 1 and "tso-needs-billing" in failed[0].payload["message"]


@pytest.mark.parametrize("key, value", [("options", {"a": 1}), ("ignore_failure", True), ("ui_options", {"a": {}})])
def test_run_build_refuses_a_step_setting_it_would_drop(tmp_path, monkeypatch, key, value) -> None:
    monkeypatch.setattr(runner, "ROOT", tmp_path)
    base_cci = {"project": {"custom": {}}, "flows": {"prepare_rlm_org": {"steps": {1: {"task": "one", key: value}}}}, "orgs": {"scratch": {"ent": {"config_file": "orgs/ent.json", "days": 30}}}}
    monkeypatch.setattr(runner, "load_cci", lambda _: base_cci)
    monkeypatch.setattr(runner, "_run_command", lambda *_args, **_kwargs: pytest.fail("ran a command"))

    events: List[RunEvent] = []
    code = runner.run_build(config=_build_config(overrides={}), stop_event=Event(), emit=_emit_collector(events))
    assert code == 20
    assert [e.kind.name for e in events] == ["RUN_FAILED"]
    assert events[0].payload["message"].startswith(f"Configuration error: prepare_rlm_org step 1 (one) sets {key}.")
    # No workspace either.
    assert list(tmp_path.iterdir()) == []


def test_run_build_shows_flag_warnings_and_goes_on(tmp_path, monkeypatch) -> None:
    code, commands, events = _flag_rules_build(tmp_path, monkeypatch, {"clm_data": True})
    assert code == 0 and commands
    lines = [e.payload["line"] for e in events if e.kind.name == "COMMAND_OUTPUT"]
    assert any("clm-data-needs-clm" in line for line in lines)


def test_run_build_reports_an_override_it_cannot_read(tmp_path, monkeypatch) -> None:
    code, commands, events = _flag_rules_build(tmp_path, monkeypatch, {"flag_rules_allow": True})
    assert (code, commands) == (20, [])
    failed = [e for e in events if e.kind.name == "RUN_FAILED"]
    assert len(failed) == 1 and "comma-separated list" in failed[0].payload["message"]


@pytest.mark.parametrize("printed, displayed, recorded", [
    ("org_id  00D000000000001AAA", "00D000000000002AAA", "00D000000000001AAA"),
    ("no such row", "00D000000000002AAA", "00D000000000002AAA"),
    ("no such row", None, ""),
])
def test_the_id_of_the_org_that_was_signed_up_is_reported(tmp_path, monkeypatch, printed, displayed, recorded) -> None:
    """CumulusCI's own record of the signup first: the alias may be given to another org at any time."""
    monkeypatch.setattr(runner, "ROOT", tmp_path)
    monkeypatch.setattr(runner, "load_cci", lambda _: {
        "project": {"name": "a-project", "custom": {}}, "flows": {"prepare_rlm_org": {"steps": {}}},
        "orgs": {"scratch": {"ent": {"config_file": "orgs/ent.json", "days": 30}}}})
    monkeypatch.setattr(runner, "load_prepare_steps", lambda _: [])
    monkeypatch.setattr(runner, "cleanup_scenario_project_root", lambda _root: None)
    asked: List[str] = []
    monkeypatch.setattr(runner, "display_org_id", lambda _root, alias: asked.append(alias) or displayed)

    def _run_command(command, *, emit, **_kwargs):
        emit(RunEvent(kind=RunEventKind.COMMAND_OUTPUT, payload={"line": printed}))
        return {"duration_seconds": 0.01, "exit_code": 0, "failure_signature": ""}

    monkeypatch.setattr(runner, "_run_command", _run_command)
    events: List[RunEvent] = []
    runner.run_build(config=_build_config(overrides={}), stop_event=Event(), emit=_emit_collector(events))
    assert [(event.payload["org_id"], event.payload["sf_alias"]) for event in events if "org_id" in event.payload] == [
        (recorded, "a-project__ent-tui-a3f9")]
    assert asked == ([] if printed.startswith("org_id") else ["a-project__ent-tui-a3f9"])
