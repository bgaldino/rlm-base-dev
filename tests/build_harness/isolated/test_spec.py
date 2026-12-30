import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
import yaml

from scripts.build_harness.isolated import spec
from scripts.build_harness.isolated.__main__ import main, parse_flags


def prepare(checkout, **kwargs):
    return spec.prepare_job(
        checkout, checkout.parent / "jobs", scenario_id="small", dev_hub="hub-one", **kwargs
    )


def test_private_scenario_precedence_and_cli(checkout, capsys):
    path = checkout / "cumulusci.yml"
    original = path.read_bytes()
    args = ["prepare", "--source", str(checkout), "--jobs-dir", str(checkout.parent / "jobs"),
            "--dev-hub", "hub-two", "--scenario", "small", "--flag", "analytics=true",
            "--flag", "label=custom", "--days", "12"]
    assert main(args) == 0
    summary = json.loads(capsys.readouterr().out)
    folder = Path(summary["job_dir"])
    assert folder.stat().st_mode & 0o077 == 0
    job = spec.validate_job(folder)
    assert job["days"] == 12 and job["dev_hub"] == "hub-two"
    assert job["scenario_overrides"] == {"analytics": False}
    assert job["effective_flags"] == {
        "pricing": True, "analytics": True, "data": True, "label": "custom",
    }
    assert yaml.safe_load((folder / "effective-flags.yml").read_text()) == job["effective_flags"]
    scenario, = json.loads((folder / "scenario.json").read_text())["scenarios"]
    assert scenario["flag_overrides"] == job["job_overrides"]
    assert scenario["days"] == 12
    assert job["sf_alias"] == "sandbox__" + job["org_alias"]
    assert len(job["org_alias"]) == 60 and job["org_alias"].endswith(folder.name[-12:])
    assert path.read_bytes() == original
    assert spec.validate_job(prepare(checkout))["days"] == 7


@pytest.mark.parametrize("flag,reason", [
    ({"missing": True}, "Unknown"), ({"data": False}, "pricing-needs-data"),
    ({"analytics": 1}, "Wrong type"), ({"label": False}, "Wrong type"),
])
def test_invalid_settings_publish_nothing(checkout, flag, reason):
    with pytest.raises(ValueError, match=reason):
        prepare(checkout, overrides=flag)
    assert not list((checkout.parent / "jobs").iterdir())


def test_never_stage_in_source(checkout):
    with pytest.raises(ValueError, match="outside"):
        spec.prepare_job(checkout, checkout / "jobs", scenario_id="small", dev_hub="hub")
    assert not (checkout / "jobs").exists()
    for days in (0, 31):
        with pytest.raises(ValueError, match="Lifetime"):
            spec.resolve_scenario(checkout, "small", {}, days, "run-001")
    with pytest.raises(ValueError, match="Expected one"):
        spec.resolve_scenario(checkout, "other", {}, 7, "run-001")
    with pytest.raises(ValueError, match="duplicates"):
        parse_flags(["data=true", "data=false"])


@pytest.mark.parametrize("name", ["scenario.json", "effective-flags.yml", "source/cumulusci.yml"])
def test_reject_changed_snapshot_before_docker(checkout, name):
    folder = prepare(checkout)
    (folder / name).write_text("{}")
    with pytest.raises(ValueError, match="changed"):
        spec.validate_job(folder)


def test_concurrent_captures_survive_moved_branch_and_removed_worktree(checkout, git):
    linked = checkout.parent / "linked"
    git(checkout, "worktree", "add", "-b", "pricing", str(linked))
    assert (linked / ".git").is_file()
    first = git(checkout, "rev-parse", "pricing")
    local = linked / "pricing.txt"
    local.write_text("staged")
    git(linked, "add", "pricing.txt")
    local.write_text("at submission")
    index = git(linked, "ls-files", "--stage")
    with ThreadPoolExecutor(max_workers=2) as pool:
        committed = pool.submit(prepare, checkout, ref="pricing")
        edited = pool.submit(prepare, linked, include_local=True)
        clean_job, dirty_job = committed.result(), edited.result()
    assert git(linked, "ls-files", "--stage") == index
    assert local.read_text() == "at submission"
    local.write_text("after submission")
    git(linked, "commit", "-am", "advance pricing")
    git(checkout, "worktree", "remove", str(linked))
    assert git(checkout, "rev-parse", "pricing") != first
    a, b = spec.validate_job(clean_job), spec.validate_job(dirty_job)
    assert a["source"]["commit"] == b["source"]["commit"] == first
    assert a["source"]["branch"] == b["source"]["branch"] == "pricing"
    assert a["org_alias"] != b["org_alias"]
    assert not (clean_job / "source/pricing.txt").exists()
    assert (dirty_job / "source/pricing.txt").read_text() == "at submission"


def test_refuse_late_private_file(checkout):
    folder = prepare(checkout)
    (folder / "source/.env.local").write_text("fixture")
    with pytest.raises(ValueError, match="Private or generated"):
        spec.validate_job(folder)


@pytest.mark.parametrize("control", ["config", "objects/info/alternates", "hooks/pre-commit"])
def test_reject_changed_git_execution_controls(checkout, control):
    folder = prepare(checkout)
    path = folder / "source/.git" / control
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("changed control\n")

    with pytest.raises(ValueError, match="Git controls changed"):
        spec.validate_job(folder)


def test_old_revision_without_harness_is_rejected(checkout):
    (checkout / "scripts/build_harness/scenarios.json").unlink()
    with pytest.raises(ValueError, match="scenarios.json"):
        prepare(checkout, include_local=True)
    assert not list((checkout.parent / "jobs").iterdir())


def test_shape_override_is_independent_of_profile_flags(checkout):
    cci = checkout / "cumulusci.yml"
    cci.write_text(cci.read_text().replace("scratch: {dev: {}}", "scratch: {dev: {}, dev-r1: {}}"))
    path = prepare(checkout, shape="dev-r1", include_local=True)
    job = spec.validate_job(path)
    assert job["org_shape"] == "dev-r1" and job["scenario_id"] == "small"
    assert job["effective_flags"]["analytics"] is False
    assert job["planned_steps"] == 1
    with pytest.raises(ValueError, match="Unknown scratch org shape"):
        prepare(checkout, shape="unknown")


def test_cli_full_source_and_changed_list_do_not_change_a_prepared_job(checkout, git, capsys):
    (checkout / "docs").mkdir()
    (checkout / "docs/example.md").write_text("example")
    git(checkout, "add", "docs")
    git(checkout, "commit", "-qm", "docs")
    args = ["prepare", "--source", str(checkout), "--jobs-dir", str(checkout.parent / "jobs"),
            "--dev-hub", "hub", "--scenario", "small"]
    source_list = checkout.parent / "list"
    source_list.write_text("docs\n")
    assert main(args + ["--exclude-file", str(source_list)]) == 0
    slim = Path(json.loads(capsys.readouterr().out)["job_dir"])
    source_list.write_text("other\n")
    assert spec.validate_job(slim)["source"]["excluded_directories"] == ["docs"]
    assert not (slim / "source/docs").exists()
    assert main(args + ["--full-source"]) == 0
    full = Path(json.loads(capsys.readouterr().out)["job_dir"])
    assert spec.validate_job(full)["source"]["excluded_directories"] == []
    assert (full / "source/docs/example.md").is_file()


def test_host_alias_preserves_worker_identity(checkout):
    directory = prepare(checkout, host_alias="billing-test")
    job = spec.validate_job(directory)
    assert job["sf_alias"] == "billing-test"
    assert job["worker_sf_alias"] == "sandbox__" + job["org_alias"]
    job["worker_sf_alias"] = "build-hub"
    (directory / "job.json").write_text(json.dumps(job))
    with pytest.raises(ValueError, match="Worker alias"):
        spec.validate_job(directory)


@pytest.mark.parametrize("alias", ["", "--help", "two words", "user@example.org", "a" * 61])
def test_host_alias_rejected_before_snapshot(checkout, alias):
    with pytest.raises(ValueError, match="letters"):
        prepare(checkout, host_alias=alias)
    assert not (checkout.parent / "jobs").exists()


def test_old_revision_uses_frozen_runner_without_changing_source_or_scenarios(checkout):
    directory = prepare(checkout)
    job = spec.validate_job(directory)
    assert "runner_digest" in job
    spec.materialize_work(directory, job)
    for root in ("source", "work"):
        assert (directory / root / "cumulusci.yml").read_bytes() == (checkout / "cumulusci.yml").read_bytes()
        profile = "scripts/build_harness/scenarios.json"
        assert (directory / root / profile).read_bytes() == (checkout / profile).read_bytes()
    hook = "scripts/build_harness/isolated/host_adoption.py"
    assert not (directory / "source" / hook).exists()
    assert (directory / "work" / hook).is_file()
    assert spec.validate_job(directory) == job
    (directory / "runner/harness.py").write_text("edited")
    with pytest.raises(ValueError, match="runner changed"):
        spec.validate_job(directory)


def test_scenario_id_limits_match_worker_and_status(checkout):
    from scripts.build_harness.isolated import launcher

    profiles = checkout / "scripts/build_harness/scenarios.json"
    chosen = "2Dev-" + "a" * 95
    profiles.write_text(profiles.read_text().replace('"small"', json.dumps(chosen)))
    folder = spec.prepare_job(checkout, checkout.parent / "jobs", scenario_id=chosen,
                              dev_hub="hub-one", include_local=True)
    assert launcher.status(folder)["status"] == "prepared"
    with pytest.raises(ValueError, match="100 characters"):
        spec.resolve_scenario(checkout, chosen + "x", {}, 7, folder.name)


def test_unrelated_repository_above_jobs_dir_does_not_block_prepare(checkout, tmp_path):
    home = tmp_path / "dotfiles-home"
    (home / ".git").mkdir(parents=True)
    folder = spec.prepare_job(checkout, home / "runs", scenario_id="small", dev_hub="hub")
    assert spec.validate_job(folder)["dev_hub"] == "hub"


def test_prepare_makes_every_builds_base_folder_private(checkout, tmp_path, monkeypatch):
    base = tmp_path / "home" / ".rlm-builds"
    monkeypatch.setattr(spec, "builds_base", lambda: base)
    (tmp_path / "home").mkdir(mode=0o755)
    spec.prepare_job(checkout, base / "runs", scenario_id="small", dev_hub="hub")
    for folder in (base, base / "runs"):
        assert folder.stat().st_mode & 0o777 == 0o700


def test_jobs_dir_inside_a_worktree_of_the_source_is_refused(checkout, tmp_path):
    import subprocess
    other = tmp_path / "other-worktree"
    subprocess.run(["git", "-C", str(checkout), "worktree", "add", "-q", "--detach", str(other)], check=True)
    with pytest.raises(ValueError, match="outside"):
        spec.prepare_job(checkout, other / "jobs", scenario_id="small", dev_hub="hub")
