import json
import subprocess
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
import yaml

from scripts.build_harness.isolated import spec
from scripts.build_harness.isolated.__main__ import main, parse_flags, smoke


@pytest.fixture
def checkout(tmp_path):
    source = tmp_path / "checkout"
    source.mkdir()
    (source / "config").mkdir()
    (source / "scripts/build_harness").mkdir(parents=True)
    (source / "cumulusci.yml").write_text(
        """project:
  name: sandbox
  custom: {pricing: true, data: true, analytics: true, label: default}
orgs:
  scratch: {dev: {}}
flows:
  prepare_rlm_org:
    steps:
      1: {task: validate_setup}
"""
    )
    (source / "config/flag_rules.yml").write_text(
        """version: 1
rules:
  - id: pricing-needs-data
    severity: error
    when: {pricing: true}
    needs: {data: true}
    fails_at: load
    basis: measured
    message: Pricing needs data.
"""
    )
    (source / "scripts/build_harness/scenarios.json").write_text(json.dumps({
        "scenarios": [{
            "scenario_id": "small", "org_shape": "dev", "days": 1,
            "org_alias_prefix": "x" * 80, "flag_overrides": {"analytics": False},
        }],
    }))
    (source / "scripts/build_harness/harness").mkdir(parents=True)
    (source / "scripts/build_harness/harness/step_control.py").write_text("# cooperative stop hook fixture\n")
    for args in [
        ["init", "-q"], ["add", "."],
        ["-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid",
         "commit", "-qm", "fixture"],
    ]:
        subprocess.run(["git", "-c", "commit.gpgSign=false", "-c", "core.hooksPath=/dev/null", *args],
                       check=True, cwd=source)
    return source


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


def test_pair_runs_in_parallel_and_rejects_reentry(checkout, monkeypatch):
    from scripts.build_harness.isolated import worker

    jobs = [prepare(checkout), prepare(checkout, days=4)]
    barrier = threading.Barrier(2, timeout=10)

    def fake_worker(folder, image):
        assert image == "local-test"
        with pytest.raises(ValueError, match="already in use"):
            smoke([folder], image)
        barrier.wait()
        return {"run_id": folder.name, "status": "passed"}

    monkeypatch.setattr(worker, "run_worker", fake_worker)
    assert [result["run_id"] for result in smoke(jobs, "local-test")] == [j.name for j in jobs]
    with pytest.raises(ValueError, match="already in use"):
        smoke([jobs[0], jobs[0]], "local-test")


def test_concurrent_captures_survive_moved_branch_and_removed_worktree(checkout):
    def git(*args):
        return subprocess.check_output(
            ["git", "-c", "commit.gpgSign=false", "-c", "core.hooksPath=/dev/null",
             "-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid", *args],
            cwd=checkout, text=True,
        )

    linked = checkout.parent / "linked"
    git("worktree", "add", "-b", "pricing", str(linked))
    assert (linked / ".git").is_file()
    first = git("rev-parse", "pricing").strip()
    local = linked / "pricing.txt"
    local.write_text("staged")
    git("-C", str(linked), "add", "pricing.txt")
    local.write_text("at submission")
    index = git("-C", str(linked), "ls-files", "--stage")
    with ThreadPoolExecutor(max_workers=2) as pool:
        committed = pool.submit(prepare, checkout, ref="pricing")
        edited = pool.submit(prepare, linked, include_local=True)
        clean_job, dirty_job = committed.result(), edited.result()
    assert git("-C", str(linked), "ls-files", "--stage") == index
    assert local.read_text() == "at submission"
    local.write_text("after submission")
    git("-C", str(linked), "commit", "-am", "advance pricing")
    git("worktree", "remove", str(linked))
    assert git("rev-parse", "pricing").strip() != first
    a, b = spec.validate_job(clean_job), spec.validate_job(dirty_job)
    assert a["source"]["commit"] == b["source"]["commit"] == first
    assert a["source"]["branch"] == b["source"]["branch"] == "pricing"
    assert a["org_alias"] != b["org_alias"]
    assert not (clean_job / "source/pricing.txt").exists()
    assert (dirty_job / "source/pricing.txt").read_text() == "at submission"


def test_alias_collision_prevents_both_launches(checkout, monkeypatch):
    from scripts.build_harness.isolated import worker

    monkeypatch.setattr(spec.config, "alias_for_scenario", lambda *_: "same")
    jobs = [prepare(checkout), prepare(checkout)]
    monkeypatch.setattr(worker, "run_worker", lambda *_: pytest.fail("unexpected launch"))
    with pytest.raises(ValueError, match="same Salesforce CLI alias"):
        smoke(jobs, "local-test")


def test_refuse_late_private_file(checkout):
    folder = prepare(checkout)
    (folder / "source/.env.local").write_text("fixture")
    with pytest.raises(ValueError, match="Private or generated"):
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


def test_cli_full_source_and_changed_list_do_not_change_a_prepared_job(checkout, capsys):
    (checkout / "docs").mkdir()
    (checkout / "docs/example.md").write_text("example")
    subprocess.run(["git", "add", "docs"], cwd=checkout, check=True)
    subprocess.run(["git", "-c", "user.name=Test", "-c", "user.email=test@example.invalid",
                    "-c", "commit.gpgSign=false", "commit", "-qm", "docs"], cwd=checkout, check=True)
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
