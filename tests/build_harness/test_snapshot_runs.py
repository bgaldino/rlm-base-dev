"""Tests for `harness.py run --snapshot`: an org created from a scratch org snapshot.

The workspace's org shape points at a generated definition naming the snapshot, the
scenario runs prepare_snapshot_org instead of prepare_rlm_org, and resume follows the
run's own record. The last class checks the repair flow in the real cumulusci.yml.
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

import pytest
import yaml

from scripts.build_harness.harness import scenario_runner
from scripts.build_harness.harness.config import (
    BUILD_FLOW,
    CCI_FILE,
    DEFAULT_SCENARIOS_FILE,
    ROOT,
    SNAPSHOT_DEFINITION_FILENAME,
    SNAPSHOT_FLOW,
    Step,
    evaluate_when,
    load_cci,
    load_prepare_steps,
    prepare_scenario_project_root,
    snapshot_scratch_definition,
)
from scripts.build_harness.harness.io import write_json
from scripts.build_harness.harness.reporting import render_report, write_agent_summary
from tests.build_harness.test_harness_cli import harness


def _cci(config_file: str = "orgs/shape_a.json", **shape) -> dict:
    return {
        "project": {"name": "rlm-base", "custom": {}},
        "orgs": {"scratch": {"ent": {"config_file": config_file, "days": 30, **shape}, "dev": {"config_file": "orgs/shape_b.json"}}},
        "flows": {
            BUILD_FLOW: {"steps": {1: {"flow": "prepare_core"}}},
            SNAPSHOT_FLOW: {"steps": {1: {"task": "wait_for_org_readiness"}}},
        },
    }


@pytest.fixture
def repo(tmp_path) -> Path:
    root = tmp_path / "repo"
    (root / "orgs").mkdir(parents=True)
    write_json(
        root / "orgs" / "shape_a.json",
        {
            "orgName": "Org",
            "edition": "enterprise",
            "country": "US",
            "language": "en_US",
            "hasSampleData": False,
            "instance": "USA1000",
            "features": ["CoreCpq"],
            "release": "preview",
            "settings": {"einsteinGptSettings": {"enableEinsteinGptPlatform": True}},
        },
    )
    return root


class TestSnapshotDefinition:
    def test_keeps_settings_and_drops_what_the_snapshot_supplies(self, repo) -> None:
        assert snapshot_scratch_definition(repo, _cci(), "ent", "Snap1") == {
            "orgName": "Org",
            "settings": {"einsteinGptSettings": {"enableEinsteinGptPlatform": True}},
            "snapshot": "Snap1",
        }

    @pytest.mark.parametrize("cci", [{}, {"orgs": {"scratch": {"ent": {"days": 1}}}}])
    def test_shape_without_a_definition_is_refused(self, repo, cci) -> None:
        with pytest.raises(ValueError, match="orgs.scratch.ent has no config_file"):
            snapshot_scratch_definition(repo, cci, "ent", "Snap1")


class TestSnapshotWorkspace:
    def test_only_the_scenario_shape_points_at_the_generated_definition(self, repo, tmp_path) -> None:
        cci = _cci(release="preview")
        project_root = prepare_scenario_project_root(
            repo, tmp_path / "scenario", cci, {"qb": True}, org_shape="ent", snapshot="Snap1"
        )
        shapes = yaml.safe_load((project_root / "cumulusci.yml").read_text())["orgs"]["scratch"]
        assert shapes["ent"] == {"config_file": SNAPSHOT_DEFINITION_FILENAME, "days": 30}
        assert shapes["dev"] == {"config_file": "orgs/shape_b.json"}
        assert json.loads((project_root / SNAPSHOT_DEFINITION_FILENAME).read_text())["snapshot"] == "Snap1"
        # The caller's dict and the repo's own files stay as they were.
        assert cci["orgs"]["scratch"]["ent"]["config_file"] == "orgs/shape_a.json"
        assert not (repo / SNAPSHOT_DEFINITION_FILENAME).exists()

    def test_a_file_of_that_name_in_the_checkout_is_not_overwritten(self, repo, tmp_path) -> None:
        own = repo / SNAPSHOT_DEFINITION_FILENAME
        own.write_text("mine\n")
        project_root = prepare_scenario_project_root(
            repo, tmp_path / "scenario", _cci(), {}, org_shape="ent", snapshot="Snap1"
        )
        written = project_root / SNAPSHOT_DEFINITION_FILENAME
        assert own.read_text() == "mine\n"
        assert not written.is_symlink()
        assert json.loads(written.read_text())["snapshot"] == "Snap1"

    def test_a_normal_run_keeps_the_shape_and_writes_no_definition(self, repo, tmp_path) -> None:
        project_root = prepare_scenario_project_root(repo, tmp_path / "scenario", _cci(), {}, org_shape="ent")
        shapes = yaml.safe_load((project_root / "cumulusci.yml").read_text())["orgs"]["scratch"]
        assert shapes["ent"]["config_file"] == "orgs/shape_a.json"
        assert not (project_root / SNAPSHOT_DEFINITION_FILENAME).exists()


def test_snapshot_flow_without_steps_is_refused() -> None:
    with pytest.raises(ValueError, match="prepare_snapshot_org has no steps"):
        load_prepare_steps({"flows": {}}, SNAPSHOT_FLOW)


@pytest.mark.parametrize("target", ["task", "flow"])
@pytest.mark.parametrize("key, value", [("options", {"a": 1}), ("ignore_failure", True), ("ui_options", {"a": {}})])
def test_snapshot_flow_refuses_a_step_setting_the_runners_would_drop(target, key, value) -> None:
    steps = {1: {"task": "one"}, 2: {target: "two", key: value}}
    with pytest.raises(ValueError, match=rf"prepare_snapshot_org step 2 \(two\) sets {key}\."):
        load_prepare_steps({"flows": {SNAPSHOT_FLOW: {"steps": steps}}}, SNAPSHOT_FLOW)


def _run_args(**overrides) -> argparse.Namespace:
    values = {
        "run_id": "run-snap",
        "scenarios_file": "unused.json",
        "scenario": ["ent-default"],
        "skip_validate": True,
        "keep_orgs": True,
        "prune_older_than": None,
        "snapshot": "Snap1",
        "format": "json",
    }
    return argparse.Namespace(**{**values, **overrides})


@pytest.fixture
def cli(tmp_path, monkeypatch):
    """The CLI with a fake project and a scenario runner that records its arguments."""
    output_root = tmp_path / "runs"
    calls = []

    def _run(**kwargs):
        calls.append(kwargs)
        return {
            "scenario_id": "ent-default",
            "status": "success",
            "org_alias": "a",
            "can_resume": False,
            "failed_step": None,
            "failure_signature": "",
            "snapshot": kwargs.get("snapshot"),
        }

    monkeypatch.setattr(harness, "DEFAULT_OUTPUT_ROOT", output_root)
    monkeypatch.setattr(harness, "load_cci", lambda _path: _cci())
    monkeypatch.setattr(
        harness,
        "load_scenarios_from_file",
        lambda _path: [{"scenario_id": "ent-default", "org_shape": "ent", "flag_overrides": {}}],
    )
    monkeypatch.setattr(harness, "run_single_scenario", _run)
    return argparse.Namespace(root=output_root, calls=calls)


class TestCli:
    def test_the_option_parses_and_defaults_to_none(self) -> None:
        parser = harness.build_parser()
        assert parser.parse_args(["run", "--scenario", "x", "--snapshot", "Snap1"]).snapshot == "Snap1"
        assert parser.parse_args(["run"]).snapshot is None

    def test_spaces_around_the_name_are_dropped(self, cli) -> None:
        assert harness.cmd_run(_run_args(snapshot=" Snap1 ")) == harness.EXIT_SUCCESS
        assert cli.calls[0]["snapshot"] == "Snap1"

    @pytest.mark.parametrize(
        "overrides",
        [{"scenario": None}, {"scenario": ["ent-default", "dev-default"]}, {"snapshot": ""}, {"snapshot": "  "}],
    )
    def test_bad_combinations_are_refused_before_a_run_directory_exists(self, cli, overrides) -> None:
        with pytest.raises(ValueError, match="--snapshot needs"):
            harness.cmd_run(_run_args(**overrides))
        assert not cli.root.exists()
        assert cli.calls == []

    def test_run_uses_the_repair_flow_and_records_the_snapshot(self, cli) -> None:
        assert harness.cmd_run(_run_args()) == harness.EXIT_SUCCESS
        assert cli.calls[0]["snapshot"] == "Snap1"
        assert [step.target_name for step in cli.calls[0]["prepare_steps"]] == ["wait_for_org_readiness"]
        assert json.loads((cli.root / "run-snap" / "run_manifest.json").read_text())["snapshot"] == "Snap1"

    def test_run_without_a_snapshot_still_builds(self, cli) -> None:
        assert harness.cmd_run(_run_args(snapshot=None)) == harness.EXIT_SUCCESS
        assert cli.calls[0]["snapshot"] is None
        assert [step.target_name for step in cli.calls[0]["prepare_steps"]] == ["prepare_core"]

    @pytest.mark.parametrize("snapshot,target", [("Snap1", "wait_for_org_readiness"), (None, "prepare_core")])
    def test_resume_follows_the_flow_the_run_started_with(self, cli, snapshot, target) -> None:
        harness.cmd_run(_run_args(snapshot=snapshot))
        scenario_dir = cli.root / "run-snap" / "scenarios" / "ent-default"
        scenario_dir.mkdir(parents=True)
        write_json(scenario_dir / "checkpoint.json", {"failed_step": 1, "org_alias": "a", "org_shape": "ent"})
        args = argparse.Namespace(
            run_id="run-snap", scenario="ent-default", scenarios_file="unused.json", keep_orgs=True, format="json"
        )
        assert harness.cmd_resume(args) == harness.EXIT_SUCCESS
        assert cli.calls[1]["snapshot"] == snapshot
        assert cli.calls[1]["resume_from_step"] == 1
        assert [step.target_name for step in cli.calls[1]["prepare_steps"]] == [target]


def test_scenario_creates_the_org_from_the_snapshot_and_reports_it(repo, tmp_path, monkeypatch) -> None:
    run_dir = tmp_path / "runs" / "run-1"
    run_dir.mkdir(parents=True)
    write_json(run_dir / "run_manifest.json", {"snapshot": "Snap1"})
    commands = []

    def _run_command(_root, command, *_args, cwd=None, **_kwargs):
        if command[:3] == ["cci", "org", "scratch"]:
            shape = yaml.safe_load((cwd / "cumulusci.yml").read_text())["orgs"]["scratch"][command[3]]
            commands.append(json.loads((cwd / shape["config_file"]).read_text())["snapshot"])
        else:
            commands.append(" ".join(command))
        return {"duration_seconds": 0.1, "exit_code": 0, "failure_signature": "", "failure_class": "none", "tail": []}

    monkeypatch.setattr(scenario_runner, "run_command", _run_command)
    result = scenario_runner.run_single_scenario(
        root=repo,
        scenario={"scenario_id": "ent-default", "org_shape": "ent", "days": 1},
        run_dir=run_dir,
        prepare_steps=[Step(1, "task", "wait_for_org_readiness", None)],
        default_flags={},
        base_cci=_cci(),
        skip_validate=True,
        keep_orgs=True,
        is_resume=False,
        snapshot="Snap1",
    )
    alias = result["org_alias"]
    assert commands == ["Snap1", f"cci org info {alias}", f"cci task run wait_for_org_readiness --org {alias}"]
    assert "does not verify a full build" in result["policy"]["operator_message"]
    assert "from snapshot `Snap1`" in render_report(run_dir, {"scenario_results": [result]})
    write_agent_summary(run_dir, {"run_id": "run-1", "status": "success", "scenario_results": [result]})
    assert "- snapshot: `Snap1`" in (run_dir / "agent_summary.md").read_text()
    scenario_dir = run_dir / "scenarios" / "ent-default"
    assert json.loads((scenario_dir / "scenario_manifest.json").read_text())["snapshot"] == "Snap1"
    assert '"snapshot": "Snap1"' in (scenario_dir / "build_provenance.json").read_text()


class TestRepairFlow:
    """The real cumulusci.yml: the repair flow covers what a snapshot loses."""

    @pytest.fixture
    def cci(self) -> dict:
        return load_cci(CCI_FILE)

    def test_order(self, cci) -> None:
        names = [step.target_name for step in load_prepare_steps(cci, SNAPSHOT_FLOW)]
        # The wait judges the refreshes and the index build, so it has to come last.
        assert names[-1] == "wait_for_snapshot_org_readiness"
        assert names.index("refresh_all_decision_tables") < names.index("rebuild_search_index")
        assert {"prepare_agents", "deploy_scheduled_flows", "refresh_dt_qualification"} <= set(names)
        # The full-build stamp overwrites Latest; the snapshot's own stamp must be history-only so
        # Latest keeps naming the commit the snapshot's org was built from.
        assert "stamp_git_commit" not in names
        assert "stamp_snapshot_org" in names
        stamp_step = cci["flows"]["stamp_snapshot_org"]["steps"][1]
        assert stamp_step["options"]["history_only"] is True

    @pytest.mark.parametrize("flow", [SNAPSHOT_FLOW, BUILD_FLOW])
    def test_no_step_sets_options(self, cci, flow) -> None:
        with_options = [n for n, s in cci["flows"][flow]["steps"].items() if "options" in s]
        assert not with_options, (
            f"{flow} steps {with_options} set options. The harness and the TUI run each step as its own "
            "`cci task|flow run <name>` command and refuse step options: put the task in a flow that sets them."
        )

    def test_recycle_bin_purge_is_skipped_on_a_persistent_org(self, cci) -> None:
        # CumulusCI ignores `when` on a flow step, so the guard on this flow's own step is the only one.
        [step] = cci["flows"]["purge_recycle_bin"]["steps"].values()
        assert step["task"] == "empty_recycle_bin"
        for scratch in (True, False):
            assert evaluate_when(step["when"], {}, "org", org_is_scratch=scratch) is scratch

    def test_a_wrapper_flow_is_not_one_the_harness_runs_itself(self, cci) -> None:
        # purge_recycle_bin sets the option on its own step and the build runs the flow by name.
        # Read as a list of top-level steps, that option would be lost, so the loader refuses it.
        with pytest.raises(ValueError, match=r"purge_recycle_bin step 1 \(empty_recycle_bin\) sets options"):
            load_prepare_steps(cci, "purge_recycle_bin")
        for flow in (BUILD_FLOW, SNAPSHOT_FLOW):
            assert load_prepare_steps(cci, flow)

    def test_every_flow_the_harness_can_load_is_accepted(self, cci) -> None:
        # Nothing else names a flow: run and resume pick one of these two, and the TUI takes the loader's default.
        scenarios = json.loads(DEFAULT_SCENARIOS_FILE.read_text(encoding="utf-8"))["scenarios"]
        assert not [s["scenario_id"] for s in scenarios if any("flow" in key.lower() for key in s)], (
            "A scenario now names a flow: load that flow here too."
        )
        assert [harness._flow_for(None), harness._flow_for("Snap1")] == [BUILD_FLOW, SNAPSHOT_FLOW]
        for steps in (load_prepare_steps(cci), load_prepare_steps(cci, BUILD_FLOW), load_prepare_steps(cci, SNAPSHOT_FLOW)):
            assert steps

    def test_guards(self, cci) -> None:
        when = {step.target_name: step.when for step in load_prepare_steps(cci, SNAPSHOT_FLOW)}
        for task in ("fix_scratch_org_identity", "set_scratch_org_password", "deploy_scheduled_flows"):
            assert when[task] == "org_config.scratch"
        assert when["deploy_post_large_stx_settings"] == "project_config.project__custom__large_stx"
        # The same condition as the build's own wait (today none: every build deploys the class it reads).
        build_when = {step.target_name: step.when for step in load_prepare_steps(cci)}
        assert when["wait_for_snapshot_org_readiness"] == build_when["wait_for_org_readiness"]
        for always in ("prepare_agents", "refresh_all_decision_tables", "refresh_dt_qualification", "rebuild_search_index"):
            assert when[always] is None

    def test_the_wait_covers_every_activated_table(self, cci) -> None:
        # The tables the build activates and refreshes nowhere else are the ones a snapshot
        # run can lose without anything failing.
        assert cci["tasks"]["wait_for_snapshot_org_readiness"]["options"] == {"refresh_flow": SNAPSHOT_FLOW}
        refreshed = set()
        for flow in (SNAPSHOT_FLOW, "refresh_all_decision_tables"):
            for step in cci["flows"][flow]["steps"].values():
                refreshed.update((cci["tasks"].get(step.get("task"), {}).get("options") or {}).get("developerNames", []))
        assert set(cci["tasks"]["activate_decision_tables"]["options"]["developer_names"]) <= refreshed

    def test_every_active_scheduled_flow_is_redeployed(self, cci) -> None:
        command = cci["tasks"]["deploy_scheduled_flows"]["options"]["command"]
        redeployed = set(re.findall(r"--source-dir (\S+)", command))
        scheduled = set()
        for folder in ("force-app", "unpackaged"):
            for path in (ROOT / folder).rglob("*.flow-meta.xml"):
                text = path.read_text(encoding="utf-8")
                if "<triggerType>Scheduled</triggerType>" in text and "<status>Active</status>" in text:
                    scheduled.add(str(path.relative_to(ROOT)))
        assert scheduled, "found no Active scheduled flow; the search is broken"
        assert redeployed == scheduled
