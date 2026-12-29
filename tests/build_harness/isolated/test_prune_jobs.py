import fcntl
import hashlib
import json
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from scripts.build_harness.isolated import __main__ as cli
from scripts.build_harness.isolated import prune_jobs


def _root(monkeypatch, tmp_path):
    home = tmp_path / "home"
    (home / ".rlm-builds" / "runs").mkdir(parents=True, mode=0o700)
    (home / ".rlm-builds").chmod(0o700)
    (home / ".rlm-builds" / "runs").chmod(0o700)
    monkeypatch.setattr(prune_jobs.Path, "home", lambda: home)
    return home / ".rlm-builds" / "runs"


def _job(root, suffix, *, status="passed", verified=True, disposed_days=45):
    run_id = "run-" + suffix * 32
    directory = root / run_id
    directory.mkdir(mode=0o700)
    created = datetime.now(timezone.utc) - timedelta(days=disposed_days)
    (directory / "job.json").write_text(json.dumps({"run_id": run_id, "sf_alias": "scratch",
                                                    "created_at": created.isoformat()}))
    disposed = datetime.now(timezone.utc) - timedelta(days=disposed_days)
    (directory / "live.json").write_text(json.dumps({
        "run_id": run_id, "host_alias": "scratch", "verified": True,
        "job_digest": hashlib.sha256((directory / "job.json").read_bytes()).hexdigest(),
        "status": status, "dispatched": True, "exit_code": 10 if status == "failed" else 0,
        "host_verified": verified,
        "disposed_at": disposed.isoformat(),
    }))
    return directory


def _unstarted_job(root, suffix, *, submission=None, created_days=45):
    run_id = "run-" + suffix * 32
    directory = root / run_id
    directory.mkdir(mode=0o700)
    created = datetime.now(timezone.utc) - timedelta(days=created_days)
    (directory / "job.json").write_text(json.dumps({"run_id": run_id, "sf_alias": "scratch",
                                                    "created_at": created.isoformat()}))
    if submission:
        (directory / "submission.json").write_text(json.dumps({
            "status": submission, "updated_at": created.isoformat(),
        }))
    return directory


def test_prune_defaults_to_dry_run(monkeypatch, tmp_path):
    root = _root(monkeypatch, tmp_path)
    directory = _job(root, "a")

    result = prune_jobs.prune_jobs()

    assert result["apply"] is False
    assert result["eligible"] == [directory.name]
    assert result["removed"] == []
    assert directory.exists()


def test_apply_removes_only_old_verified_passed_disposed_job(monkeypatch, tmp_path):
    root = _root(monkeypatch, tmp_path)
    eligible = _job(root, "a")
    failed = _job(root, "b", status="failed")
    unverified = _job(root, "c", verified=False)
    recent = _job(root, "d", disposed_days=2)

    result = prune_jobs.prune_jobs(apply=True)

    assert result["removed"] == [eligible.name, failed.name]
    assert not eligible.exists() and not failed.exists()
    assert unverified.exists() and recent.exists()
    assert len(result["skipped"]) == 2


def test_symlinked_job_is_never_followed_or_removed(monkeypatch, tmp_path):
    root = _root(monkeypatch, tmp_path)
    outside = tmp_path / "outside"
    outside.mkdir(mode=0o700)
    (outside / "keep").write_text("safe")
    link = root / ("run-" + "e" * 32)
    link.symlink_to(outside, target_is_directory=True)

    result = prune_jobs.prune_jobs(apply=True)

    assert result["removed"] == []
    assert (outside / "keep").read_text() == "safe"
    assert link.is_symlink()


def test_active_job_lock_is_skipped(monkeypatch, tmp_path):
    root = _root(monkeypatch, tmp_path)
    directory = _job(root, "f")
    with (directory / "job.json").open("rb") as held:
        fcntl.flock(held, fcntl.LOCK_EX | fcntl.LOCK_NB)
        result = prune_jobs.prune_jobs(apply=True)

    assert result["removed"] == []
    assert result["skipped"] == [{"job_key": directory.name, "reason": "active_or_unsafe"}]
    assert directory.exists()


def test_minimum_age_is_conservative(monkeypatch, tmp_path):
    _root(monkeypatch, tmp_path)
    with pytest.raises(ValueError, match="at least 30"):
        prune_jobs.prune_jobs(older_than_days=29)


@pytest.mark.parametrize("submission", [None, "submission_failed", "cancelled"])
def test_prunes_old_never_dispatched_jobs(monkeypatch, tmp_path, submission):
    root = _root(monkeypatch, tmp_path)
    directory = _unstarted_job(root, "3" if submission is None else ("4" if submission == "submission_failed" else "5"),
                               submission=submission)

    result = prune_jobs.prune_jobs(apply=True)

    assert result["removed"] == [directory.name]
    assert not directory.exists()


def test_prunes_verified_released_failure_but_not_unverified_or_resumable(monkeypatch, tmp_path):
    root = _root(monkeypatch, tmp_path)
    released = _job(root, "6", status="failed")
    resumable = _job(root, "7", status="failed")
    state_path = resumable / "live.json"
    state = json.loads(state_path.read_text())
    state.pop("disposed_at")
    state_path.write_text(json.dumps(state))
    unverified = _job(root, "8", status="failed", verified=False)

    result = prune_jobs.prune_jobs(apply=True)

    assert result["removed"] == [released.name]
    assert resumable.exists() and unverified.exists()


def test_pending_signup_claim_prevents_pruning(monkeypatch, tmp_path):
    root = _root(monkeypatch, tmp_path)
    directory = _unstarted_job(root, "9")
    pending = root.parent / "pending-signups"
    pending.mkdir(mode=0o700)
    (pending / f"{directory.name}.json").write_text(json.dumps({"owner": "active"}))

    result = prune_jobs.prune_jobs(apply=True)

    assert result["removed"] == []
    assert result["skipped"] == [{"job_key": directory.name, "reason": "pending_signup_claim"}]


def test_discovers_nested_private_batches_without_following_group_links(monkeypatch, tmp_path):
    root = _root(monkeypatch, tmp_path)
    batch = root / "batch-1"
    batch.mkdir(mode=0o700)
    nested = _unstarted_job(batch, "a")
    outside = tmp_path / "outside-batch"
    outside.mkdir(mode=0o700)
    target = _unstarted_job(outside, "b")
    (root / "linked-batch").symlink_to(outside, target_is_directory=True)

    result = prune_jobs.prune_jobs(apply=True)

    assert result["removed"] == [str(nested.relative_to(root))]
    assert target.exists()


def test_cli_requires_explicit_apply_and_reports_dry_run(monkeypatch, capsys):
    called = {}

    def fake_prune_jobs(*, older_than_days, apply):
        called.update(older_than_days=older_than_days, apply=apply)
        return {"eligible": ["run-a"], "removed": [], "apply": apply}

    monkeypatch.setattr(prune_jobs, "prune_jobs", fake_prune_jobs)
    code = cli.main(["prune", "--format", "json"])
    assert code == 0
    assert called["apply"] is False
    assert json.loads(capsys.readouterr().out) == {
        "ok": True, "result": {"eligible": ["run-a"], "removed": [], "apply": False}
    }

    code = cli.main(["prune", "--apply"])
    assert code == 0
    assert called["apply"] is True
    assert "\"apply\": true" in capsys.readouterr().out


def test_prune_cli_rejects_age_below_minimum(capsys):
    code = cli.main(["prune", "--older-than-days", "29", "--format", "json"])
    assert code == 20
    assert json.loads(capsys.readouterr().out)["error"]["type"] == "validation"


def test_normal_source_and_workspace_links_removed_without_following(monkeypatch, tmp_path):
    job = _job(_root(monkeypatch, tmp_path), "1")
    source = job / "source"
    source.mkdir()
    (source / "sample.txt").touch()
    (source / "sample-link.txt").symlink_to("sample.txt")
    outside = tmp_path / "other-project"
    outside.mkdir()
    (outside / "notes").write_text("keep")
    (job / "work").symlink_to(outside, target_is_directory=True)
    assert prune_jobs.prune_jobs(apply=True)["removed"] == [job.name]
    assert (outside / "notes").read_text() == "keep"


@pytest.mark.parametrize("change", [
    {"run_id": "different"}, {"job_digest": "altered"}, {"verified": False},
    {"retained": True}, {"cleanup_pending": True}, {"host_alias": "other"},
])
def test_unconfirmed_or_wrong_job_receipts_are_never_pruned(monkeypatch, tmp_path, change):
    job = _job(_root(monkeypatch, tmp_path), "2")
    path = job / "live.json"
    path.write_text(json.dumps({**json.loads(path.read_text()), **change}))
    assert not prune_jobs.prune_jobs(apply=True)["removed"]
    assert path.exists()


@pytest.mark.parametrize(("details", "eligible"), [
    ({}, True),
    ({"signup_started_at": "started"}, False),
    ({"signup_started_at": "started", "host_verified": True}, True),
    ({"dispatched": True, "host_verified": True}, False),
    ({"dispatched": True, "host_verified": True, "launch_cancelled": True}, False),
    ({"dispatched": True, "host_verified": True, "exclusive_start": True, "launch_cancelled": True}, True),
])
def test_disposed_setup_failure_needs_proof_of_safe_release(monkeypatch, tmp_path, details, eligible):
    job = _job(_root(monkeypatch, tmp_path), "b", status="failed", verified=False)
    path = job / "live.json"
    state = json.loads(path.read_text())
    for key in ("exit_code", "dispatched", "verified"):
        state.pop(key)
    path.write_text(json.dumps({**state, "host_create": True, **details}))
    result = prune_jobs.prune_jobs(apply=True)
    assert result["removed"] == ([job.name] if eligible else [])
    assert job.exists() != eligible
