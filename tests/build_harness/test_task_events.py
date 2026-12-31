"""Safe, per-attempt observations from CCI subprocesses with no live org."""

import json
import sys

from scripts.build_harness.harness.config import Step
from scripts.build_harness.harness.execution import run_command
from scripts.build_harness.harness.task_events import TaskEvents, declared_names


CCI = {"flows": {
    "prepare_billing": {"steps": {1: {"flow": "prepare_billing_portal"}}},
    "prepare_billing_portal": {"steps": {
        1: {"task": "deploy_post_billing_portal"},
        2: {"task": "publish_community"},
    }},
    "prepare_prm": {"steps": {1: {"task": "deploy_post_prm"}, 2: {"task": "publish_community"}}},
}}
BILLING = Step(13, "flow", "prepare_billing", None)
PRM = Step(22, "flow", "prepare_prm", None)


def writer(path, attempt=1):
    return TaskEvents(path, "run-abc", "ent-default", attempt, CCI)


def rows(path):
    return [json.loads(line) for line in path.read_text().splitlines()]


def test_nested_publication_skip_and_failure_are_distinct(tmp_path):
    path = tmp_path / "task-events.jsonl"
    events = writer(path)
    events.begin(BILLING, 0)
    events.observe("[12/29/26 03:45:22] Skipping task deploy_post_billing_portal (skipped unless   ")
    events.observe("     project_config.project__custom__billing_portal_deploy)")
    events.observe("                    Running task: publish_community     ")
    events.observe("Beginning task: PublishCommunity")
    events.finish(0)
    events.begin(PRM, 0)
    events.observe("Running task: deploy_post_prm")
    events.observe("Exception in task deploy_post_prm")
    events.observe("Exception in task deploy_post_prm")
    events.finish(1)
    data = rows(path)
    assert [(r["step"], r["task"], r["status"]) for r in data] == [
        (13, "deploy_post_billing_portal", "skipped"),
        (13, "publish_community", "running"),
        (13, "publish_community", "observed"),
        (22, "deploy_post_prm", "running"),
        (22, "deploy_post_prm", "failed"),
    ]
    assert [r["sequence"] for r in data] == [1, 2, 3, 4, 5]
    assert data[0]["event"] == "task_decision"
    assert data[-1]["flow"] == "prepare_prm"
    assert {r["source"] for r in data} == {"cci_log"}
    assert not path.stat().st_mode & 0o077


def test_wrapped_cci_markers_are_scoped_to_one_continuation_and_one_step(tmp_path):
    path = tmp_path / "task-events.jsonl"
    events = writer(path)
    events.begin(BILLING, 0)
    for line in (
        "[12/29/26 03:45:22] Running task:      ",
        "                    deploy_post_billing_portal",
        "Skipping task publish_community   ",
        "       (skipped unless project_config.project__custom__billing)",
        "Skipping task",
        "    deploy_post_billing_portal (skipped",
        "    unless project_config.project__custom__billing_portal_deploy)",
        "Running task:",
        "    deploy_post_prm",  # valid only in another flow
        "Running task:",
        "    unrelated output",
        "    publish_community",
        "Running task:",
        "Running task: publish_community",
        "Exception in task",
        "    prepare_billing.publish_community",
        "Running task:",
    ):
        events.observe(line)
    events.finish(1)
    events.begin(PRM, 0)
    events.observe("    publish_community")
    events.finish(0)
    assert [(r["task"], r["status"]) for r in rows(path)] == [
        ("deploy_post_billing_portal", "running"),
        ("deploy_post_billing_portal", "observed"),
        ("publish_community", "skipped"),
        ("deploy_post_billing_portal", "skipped"),
        ("publish_community", "running"),
        ("publish_community", "failed"),
    ]


def test_stream_observation_accepts_only_referenced_names_and_complete_lines(tmp_path):
    path = tmp_path / "task-events.jsonl"
    events = writer(path)
    events.begin(BILLING, 0)
    code = """
import sys
print('Running task: private_token')
print('Running task: deploy_post_prm')
print('Running task: publish_community@example.org')
print('step 1) task: publish_community')
print('Skipping task publish_community (skipped unless access_token=private_token)')
sys.stdout.write('Running task: publish_')
sys.stdout.flush()
print('community')
"""
    result = run_command(tmp_path, [sys.executable, "-c", code], tmp_path / "scenario.log",
                         emit_output=False, on_line=events.observe)
    events.finish(result["exit_code"])
    assert [r["status"] for r in rows(path)] == ["skipped", "running", "observed"]
    assert "private_token" in (tmp_path / "scenario.log").read_text()
    for value in ("access_token", "private_token", "example.org", "deploy_post_prm"):
        assert value not in path.read_text()


def test_direct_retry_and_resume_after_partial_record(tmp_path):
    path = tmp_path / "task-events.jsonl"
    step = Step(31, "task", "deploy_ux", None)
    events = writer(path)
    for retry in range(2):
        events.begin(step, retry)
        events.observe("Running task: deploy_ux")
        events.finish(1)
    with path.open("a") as handle:
        handle.write('{"sequence":5')
    events = writer(path, attempt=2)
    events.begin(step, 0)
    events.finish(0)
    events.skip(Step(32, "task", "publish_community", "sensitive condition"))
    lines = path.read_text().splitlines()
    assert lines[4] == '{"sequence":5'
    data = [json.loads(line) for line in lines[:4] + lines[5:]]
    assert [r["status"] for r in data] == ["running", "failed", "running", "failed",
                                           "running", "success", "skipped"]
    assert [r["attempt"] for r in data] == [1] * 4 + [2] * 3
    assert [r["retry"] for r in data] == [0, 0, 1, 1, 0, 0, 0]
    assert [r["sequence"] for r in data] == list(range(1, 8))
    assert data[2]["invocation"] > data[0]["invocation"]
    assert data[5]["elapsed_seconds"] >= 0
    assert "sensitive" not in path.read_text()


def test_unsafe_output_cannot_break_command_or_follow_links(tmp_path):
    target = tmp_path / "target"
    target.write_text("untouched")
    path = tmp_path / "task-events.jsonl"
    path.symlink_to(target)
    events = writer(path)
    events.begin(BILLING, 0)
    events.observe("Running task: publish_community")
    events.finish(0)
    assert target.read_text() == "untouched"


def test_names_include_flow_references_but_never_untrusted_values():
    assert declared_names(None) == set()
    assert declared_names({
        "tasks": {"declared": {}, "invalid-name": {}, 43: {}, "x" * 100: {}},
        "flows": {"prepare_rlm_org": {"steps": {1: {"task": "publish_community"},
                                               2: {"flow": "unknown.flow"},
                                               3: {"task": "https://invalid.example"},
                                               4: {"task": "name@example.org"}}},
                  "prepare_snapshot_org": {}},
    }) == {"declared", "prepare_rlm_org", "prepare_snapshot_org", "publish_community"}


def test_nested_failure_path_and_repeated_name_have_distinct_invocations(tmp_path):
    path = tmp_path / "events.jsonl"
    events = writer(path)
    events.begin(BILLING, 0)
    events.observe("Skipping task publish_community (skipped    ")
    events.observe("  unless some_expression)")
    events.observe("Running task: publish_community")
    events.observe("Exception in task prepare_billing_portal.publish_community")
    events.finish(1)
    events.begin(PRM, 0)
    events.observe("Running task: publish_community")
    events.finish(0)
    assert [(r["flow"], r["invocation"], r["status"]) for r in rows(path)] == [
        ("prepare_billing", 1, "skipped"),
        ("prepare_billing", 2, "running"),
        ("prepare_billing", 2, "failed"),
        ("prepare_prm", 1, "running"),
        ("prepare_prm", 1, "observed"),
    ]


def test_scenario_streams_nested_events_and_authoritative_direct_results(tmp_path, monkeypatch):
    from scripts.build_harness.harness import scenario_runner

    direct_calls = 0

    def command(_root, command, *_args, **kwargs):
        nonlocal direct_calls
        if command[1] == "task":
            direct_calls += 1
            if direct_calls == 1:
                return dict(duration_seconds=2.5, exit_code=1, failure_class="transient", failure_signature="", tail=[])
        if command[1] == "flow":
            kwargs["on_line"]("Running task: publish_community")
        return dict(duration_seconds=1, exit_code=0, failure_class="none", failure_signature="", tail=[])

    monkeypatch.setattr(scenario_runner.time, "sleep", lambda seconds: None)
    monkeypatch.setattr(scenario_runner, "run_command", command)
    monkeypatch.setattr(scenario_runner, "verify_project_flags", lambda *_args: None)
    monkeypatch.setattr(scenario_runner, "prepare_scenario_project_root", lambda **kw: tmp_path)
    monkeypatch.setattr(scenario_runner, "cleanup_scenario_project_root", lambda _root: None)
    monkeypatch.setattr(scenario_runner, "write_build_provenance", lambda **kw: None)
    monkeypatch.setattr(scenario_runner, "evaluate_when", lambda condition, **kw: condition is None)
    run = tmp_path / "run-abc"
    result = scenario_runner.run_single_scenario(
        root=tmp_path, run_dir=run, scenario={"scenario_id": "ent-default", "org_shape": "ent"},
        prepare_steps=[BILLING, Step(14, "task", "skipped_step", "condition"),
                       Step(15, "task", "direct", None)],
        default_flags={}, base_cci=CCI, skip_validate=True, keep_orgs=True, is_resume=False,
        attempt=4,
    )
    assert result["status"] == "success"
    data = rows(run / "scenarios/ent-default/task-events.jsonl")
    assert [(r["step"], r["task"], r["status"]) for r in data] == [
        (13, "publish_community", "running"),
        (13, "publish_community", "observed"),
        (14, "skipped_step", "skipped"),
        (15, "direct", "running"),
        (15, "direct", "failed"),
        (15, "direct", "running"),
        (15, "direct", "success"),
    ]
    assert {r["attempt"] for r in data} == {4}
    step = rows(run / "scenarios/ent-default/step_results.jsonl")[-1]
    assert step["retry_seconds"] == 2.5
    assert step["duration_seconds"] == 3.5


def test_colored_log_markers_capture_an_interval_without_claiming_success(tmp_path):
    path = tmp_path / "task-events.jsonl"
    events = writer(path)
    events.begin(BILLING, 0)
    events.observe("\x1b[32mRunning task:\x1b[0m publish_community")
    events.observe("Skipping task: deploy_post_billing_portal")
    events.finish(0)
    _, interval, skip = rows(path)
    assert interval["status"] == "observed" and interval["elapsed_seconds"] >= 0
    assert skip["status"] == "skipped" and skip["reason"] == "explicit_skip"


def test_observer_failure_disables_monitoring_for_remaining_steps(tmp_path, monkeypatch):
    events = writer(tmp_path / "task-events.jsonl")

    def unavailable(*args, **kwargs):
        raise RuntimeError("writer unavailable")

    monkeypatch.setattr(events, "_emit", unavailable)
    events.begin(BILLING, 0)
    events.observe("Running task: publish_community")
    events.finish(0)
    events.begin(PRM, 0)
    assert events.disabled
    assert not events.path.exists()
