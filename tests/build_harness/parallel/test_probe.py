from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import pytest


PROBE_PATH = Path(__file__).resolve().parents[3] / "scripts" / "build_harness" / "parallel" / "probe.py"
SPEC = importlib.util.spec_from_file_location("parallel_probe", PROBE_PATH)
assert SPEC and SPEC.loader
probe = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = probe
SPEC.loader.exec_module(probe)


def test_mount_requires_real_git_directory_and_matching_repo(tmp_path, monkeypatch):
    (tmp_path / ".git").mkdir()
    monkeypatch.setenv("RLM_REPO", str(tmp_path))
    monkeypatch.setattr(probe, "_run", lambda *_a, **_k: "abc123")

    result = probe._check_mount(tmp_path)

    assert result["work_git_directory"] is True
    assert result["rlm_repo_is_work"] is True
    assert result["head"] == "abc123"


def test_mount_rejects_worktree_git_file(tmp_path, monkeypatch):
    (tmp_path / ".git").write_text("gitdir: ../.git/worktrees/worker\n")
    monkeypatch.setenv("RLM_REPO", str(tmp_path))

    with pytest.raises(RuntimeError, match="real .git directory"):
        probe._check_mount(tmp_path)


def test_private_auth_links_must_live_in_state_volume(tmp_path, monkeypatch):
    home = tmp_path / "home"
    work = tmp_path / "work"
    state = home / ".rlm-state"
    work.mkdir()
    state.mkdir(parents=True)
    for name in probe.PRIVATE_AUTH_DIRS:
        target = state / name
        target.mkdir()
        (home / name).symlink_to(target, target_is_directory=True)
    monkeypatch.setattr(probe.Path, "home", lambda: home)

    assert probe._check_private_auth_links(work) == {name: True for name in probe.PRIVATE_AUTH_DIRS}

    (home / ".sf").unlink()
    (home / ".sf").symlink_to(work, target_is_directory=True)
    with pytest.raises(RuntimeError, match="does not resolve inside the private state volume"):
        probe._check_private_auth_links(work)


def test_output_markers_are_written_back_in_separate_private_paths(tmp_path):
    for relative in ("unpackaged/pre/2_settings", "unpackaged/post_ux"):
        (tmp_path / relative).mkdir(parents=True)

    project = tmp_path / "scenario/cci_project"
    results = project.parent / "robot_results"
    results.mkdir(parents=True)
    link = project / "robot/rlm-base/results"
    link.parent.mkdir(parents=True)
    link.symlink_to(results)
    plan = tmp_path / "datasets/sfdmu/fixture/export.json"
    plan.parent.mkdir(parents=True)
    plan.write_text("{}")
    proof = probe._write_separation_markers(tmp_path, "run-example", project)
    foreign = results / ".parallel-probe-another.txt"
    foreign.write_text("other")
    with pytest.raises(RuntimeError, match="already exists"):
        probe._write_separation_markers(tmp_path, "run-example", project)
    assert foreign.read_text() == "other"

    assert proof["output_paths_distinct"] is True
    assert proof["markers_inside_work"] is True
    assert proof["ux_directory_private_and_writable"] is True
    assert not list(tmp_path.rglob(".parallel-probe-run-example.txt"))
    assert not (tmp_path / "unpackaged/post_ux/.parallel-probe-run-example.txt").exists()


def test_sfdmu_version_floor_is_enforced(monkeypatch):
    monkeypatch.setattr(probe, "_cci_python", lambda: "/venv/bin/python")
    outputs = iter(["sf CLI 2.162.7", "4.11.0", "v26.15.0", "Chromium 144.0", "ChromeDriver 144.0", "sfdmu 5.8.0\nother plugin 1.0.0"])
    monkeypatch.setattr(probe, "_run", lambda *_a, **_k: next(outputs))

    assert probe._versions()["sfdmu"] == "5.8.0"

    monkeypatch.setattr(probe, "_run", lambda *args, **_k: "sfdmu 5.6.3" if args[0][1] == "plugins" else "ver")
    with pytest.raises(RuntimeError, match="below the required 5.6.4 floor"):
        probe._versions()


def test_scenario_workspace_uses_repo_helpers_and_checks_nested_flags(tmp_path, monkeypatch):
    repo = tmp_path / "work"
    (repo / ".git").mkdir(parents=True)
    (repo / "tasks").mkdir()
    (repo / "tasks" / "task.py").write_text("# task\n")
    (repo / "cumulusci.yml").write_text(
        "project:\n  name: probe\n  custom:\n    example: false\n"
        "flows:\n  prepare_rlm_org:\n    steps:\n      1:\n        flow: nested\n"
        "  nested:\n    steps:\n      1:\n        task: check\n        when: project_config.project__custom__example\n"
        "tasks:\n  check:\n    class_path: tasks.task.Task\n"
        "orgs:\n  scratch:\n    dev:\n      config_file: orgs/dev.json\n"
    )
    (repo / "orgs").mkdir()
    (repo / "orgs" / "dev.json").write_text('{"orgName":"Probe"}\n')
    job = {
        "run_id": "run-one",
        "scenario_id": "one",
        "org_shape": "dev",
        "effective_flags": {"example": True},
    }
    scenario_doc = {"scenarios": [{"scenario_id": "one", "org_shape": "dev"}]}
    monkeypatch.setattr(sys, "path", sys.path.copy())
    # CCI project info is read-only; keep this unit test fully offline.
    from scripts.build_harness.harness import execution

    monkeypatch.setattr(execution, "verify_project_flags", lambda *_a, **_k: None)

    project_root, proof = probe._materialize(repo, job, scenario_doc)

    assert project_root.is_dir()
    assert (project_root / "tasks").resolve() == (repo / "tasks").resolve()
    assert proof["task_paths_resolve_to_work"] is True
    assert proof["top_level_steps"] == 1
    assert proof["nested_flag_decisions"] == {"example": True}
    assert proof["nested_task_conditions"] == 1
    assert proof["cci_flags_verified"] is True


def test_browser_probe_uses_two_local_workers_and_separate_markers(tmp_path, monkeypatch):
    monkeypatch.setenv("RLM_SETUP_UI_PYTHON", sys.executable)
    monkeypatch.setattr(probe, "_cci_python", lambda: str(tmp_path / "bin" / "python"))
    cci_bin = tmp_path / "bin"
    cci_bin.mkdir()
    (cci_bin / "python").write_text("#!/bin/sh\n")
    calls = []

    class FakeServer:
        server_port = 43127

        def __init__(self, *_args):
            pass

        def serve_forever(self):
            pass

        def shutdown(self):
            pass

        def server_close(self):
            pass

    monkeypatch.setattr(probe, "ThreadingHTTPServer", FakeServer)

    def worker(python, code, args, timeout=90):
        calls.append((python, args, timeout))
        if len(args) == 3:
            Path(args[1]).mkdir()
        return {"ok": True, "marker": "selenium" if len(calls) == 1 else "playwright"}

    monkeypatch.setattr(probe, "_browser_worker", worker)
    result = probe._browser_smoke(tmp_path, "run-test")

    assert result["selenium_profile_isolated"] is True
    assert result["playwright_context_isolated"] is True
    assert result["selenium_storage_marker"] != result["playwright_storage_marker"]
    assert len(calls) == 2
    assert all("127.0.0.1" in args[0] for _python, args, _timeout in calls)
    assert calls[0][1][2] == "run-test-selenium"
    assert calls[1][1][1] == "run-test-playwright"


def test_main_prints_json_failure_without_auth_details(monkeypatch, capsys, tmp_path):
    monkeypatch.setattr(probe, "run_probe", lambda *_a, **_k: (_ for _ in ()).throw(RuntimeError("bad local config")))

    assert probe.main([str(tmp_path / "job.json"), str(tmp_path / "scenario.json")]) == 1
    result = json.loads(capsys.readouterr().out.strip())
    assert result == {"status": "failed", "error": "bad local config"}
