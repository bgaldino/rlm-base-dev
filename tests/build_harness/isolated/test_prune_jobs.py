import fcntl
import hashlib
import json
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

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


def test_symlinked_home_allows_verification_prune_without_crossing_receipt_links(monkeypatch, tmp_path):
    real_home = tmp_path / "real-home"
    verification = real_home / ".rlm-builds" / "verification"
    receipt_dir = verification / "verify-test_123"
    (receipt_dir / ".readback").mkdir(parents=True, mode=0o700)
    verification.chmod(0o700)
    verification.parent.chmod(0o700)
    receipt_dir.chmod(0o700)
    receipt = receipt_dir / ".readback/features.json"
    receipt.write_text('{"status":"passed"}')
    old = (datetime.now(timezone.utc) - timedelta(days=45)).timestamp()
    os.utime(receipt, (old, old))
    outside = tmp_path / "outside"
    outside.mkdir(mode=0o700)
    (outside / ".readback").mkdir()
    (outside / ".readback/features.json").write_text('{"status":"passed"}')
    (verification / "verify-test_234").symlink_to(outside, target_is_directory=True)
    home_link = tmp_path / "home-link"
    home_link.symlink_to(real_home, target_is_directory=True)
    monkeypatch.setattr(prune_jobs.Path, "home", lambda: home_link)

    result = prune_jobs.prune_jobs(verification=True, older_than_days=30, apply=True)

    assert result["removed"] == ["verify-test_123"]
    assert outside.exists()
    assert (outside / ".readback/features.json").exists()


def test_symlinked_home_allows_forced_prune_after_fingerprint_confirmation(monkeypatch, tmp_path):
    real_home = tmp_path / "real-home"
    root = real_home / ".rlm-builds" / "runs"
    root.mkdir(parents=True, mode=0o700)
    (root.parent).chmod(0o700)
    root.chmod(0o700)
    directory = _job(root, "a")
    home_link = tmp_path / "home-link"
    home_link.symlink_to(real_home, target_is_directory=True)
    monkeypatch.setattr(prune_jobs.Path, "home", lambda: home_link)

    preview = prune_jobs.prune_jobs(force=True)
    result = prune_jobs.prune_jobs(force=True, apply=True, confirm=preview["confirmation"])

    assert result["removed"] == [directory.name]
    assert not directory.exists()


def test_symlinked_builds_registry_is_still_rejected(monkeypatch, tmp_path):
    home = tmp_path / "home"
    home.mkdir()
    outside = tmp_path / "outside-builds"
    outside.mkdir(mode=0o700)
    (home / ".rlm-builds").symlink_to(outside, target_is_directory=True)
    monkeypatch.setattr(prune_jobs.Path, "home", lambda: home)

    with pytest.raises(ValueError, match="Unsafe verification receipt root"):
        prune_jobs.prune_jobs(verification=True)

    assert outside.exists()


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

    def fake_prune_jobs(**kwargs):
        called.update(kwargs)
        apply = kwargs["apply"]
        return {"eligible": ["run-a"], "removed": ["run-a"] if apply else [], "apply": apply}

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


def test_force_previews_all_ages_and_applies_only_selected_jobs(monkeypatch, tmp_path, capsys):
    root = _root(monkeypatch, tmp_path)
    batch = root / "batch"
    batch.mkdir(mode=0o700)
    first = _job(root, "a", disposed_days=0)
    second = _unstarted_job(batch, "b", created_days=0)
    other = _job(root, "c", status="failed", disposed_days=3)
    nested = str(second.relative_to(root))
    args = ["prune", "--force", "--format", "json"]
    assert cli.main(args) == 0
    preview = json.loads(capsys.readouterr().out)["result"]
    assert preview["force"] and preview["older_than_days"] == 0
    assert set(preview["eligible"]) == {first.name, nested, other.name}
    assert preview["removed"] == [] and all(p.exists() for p in (first, second, other))

    selected = [*args, "--job", str(first), "--job", nested]
    assert cli.main([*selected, "--apply"]) == 20
    refused = json.loads(capsys.readouterr().out)["error"]
    assert refused["type"] == "confirmation_required" and first.exists()
    assert cli.main([*selected, "--apply", "--confirm", preview["confirmation"]]) == 20
    capsys.readouterr()
    assert first.exists() and second.exists()
    assert cli.main(selected) == 0
    token = json.loads(capsys.readouterr().out)["result"]["confirmation"]
    assert cli.main([*selected, "--apply", "--confirm", token]) == 0
    result = json.loads(capsys.readouterr().out)["result"]
    assert set(result["removed"]) == {first.name, nested}
    assert not first.exists() and not second.exists() and other.exists()


def test_force_respects_explicit_age_and_valid_timestamps(monkeypatch, tmp_path):
    root = _root(monkeypatch, tmp_path)
    recent = _job(root, "a", disposed_days=1)
    older = _job(root, "b", disposed_days=5)
    invalid = _job(root, "c") / "live.json"
    invalid.write_text(json.dumps({**json.loads(invalid.read_text()), "disposed_at": "unknown"}))
    token = prune_jobs.prune_jobs(force=True, older_than_days=2)["confirmation"]
    assert prune_jobs.prune_jobs(force=True, older_than_days=2, apply=True, confirm=token)["removed"] == [older.name]
    assert recent.exists() and invalid.exists()
    with pytest.raises(ValueError):
        prune_jobs.prune_jobs(force=True, older_than_days=-1)


def _retained_job(root, suffix, status):
    job = _job(root, suffix, status=status, verified=False, disposed_days=0)
    path = job / "live.json"
    state = json.loads(path.read_text())
    state.pop("disposed_at")
    state.update(context="test", owner="owned", retained=True)
    path.write_text(json.dumps(state))
    return job


def test_force_discards_paused_unresolved_and_orphaned_jobs_after_confirmation(monkeypatch, tmp_path):
    root = _root(monkeypatch, tmp_path)
    paused = _retained_job(root, "a", "paused")
    uncertain = _retained_job(root, "b", "recoverable")
    orphan = _unstarted_job(root, "c", submission="submitted")
    (orphan / "work").mkdir()
    claims = root.parent / "pending-signups"
    claims.mkdir(mode=0o700)
    claim = claims / f"{uncertain.name}.json"
    claim.write_text(json.dumps({"directory": str(uncertain), "owner": "owned"}))
    removed = []

    class Worker:
        def __init__(self, context):
            assert context == "test"

        def idle_worker(self, job, owner):
            return "idle" if job["run_id"] == paused.name else None

        def remove(self, job, owner, *, idle_id):
            assert idle_id == "idle"
            removed.append(job["run_id"])

    monkeypatch.setattr(prune_jobs, "Docker", Worker)
    preview = prune_jobs.prune_jobs(force=True)
    assert preview["warning"] and preview["eligible"] == [paused.name, uncertain.name, orphan.name]
    assert preview["jobs"][0]["release_worker"] and preview["jobs"][1]["release_reservation"]
    with pytest.raises(ValueError, match="confirmation"):
        prune_jobs.prune_jobs(force=True, apply=True)
    assert not removed and claim.exists() and paused.exists()
    result = prune_jobs.prune_jobs(force=True, apply=True, confirm=preview["confirmation"])
    assert result["removed"] == preview["eligible"]
    assert removed == [paused.name] and not claim.exists()


def test_force_protects_locked_jobs_active_workers_and_unknown_docker_state(monkeypatch, tmp_path):
    root = _root(monkeypatch, tmp_path)
    busy = _retained_job(root, "a", "recoverable")
    offline = _retained_job(root, "b", "paused")
    locked = _job(root, "c")

    class Worker:
        def __init__(self, context):
            pass

        def idle_worker(self, job, owner):
            if job["run_id"] == busy.name:
                raise BlockingIOError
            raise prune_jobs.DockerError("unavailable")

    monkeypatch.setattr(prune_jobs, "Docker", Worker)
    with (locked / "job.json").open("rb") as handle:
        fcntl.flock(handle, fcntl.LOCK_EX)
        token = prune_jobs.prune_jobs(force=True)["confirmation"]
        result = prune_jobs.prune_jobs(force=True, apply=True, confirm=token)
    assert not result["removed"]
    assert {row["job_key"] for row in result["skipped"]} == {busy.name, offline.name, locked.name}


@pytest.mark.parametrize("options", [{}, {"apply": True}, {"force": True}, {"force": True, "apply": True}])
def test_confirmation_requires_force_apply_and_current_token(monkeypatch, tmp_path, options):
    job = _job(_root(monkeypatch, tmp_path), "a")
    with pytest.raises(ValueError, match="confirm"):
        prune_jobs.prune_jobs(confirm="wrong", **options)
    assert job.exists()


@pytest.mark.parametrize("lock", ["job.json", ".submission.lock", ".reconnect.lock"])
def test_force_rechecks_locks_during_apply_and_reports_partial_cleanup(monkeypatch, tmp_path, lock):
    root = _root(monkeypatch, tmp_path)
    first = _retained_job(root, "a", "paused")
    second = _job(root, "b")
    # Another process starts using the second job after eligibility was checked,
    # while the first worker is being removed. No sleeps or thread races needed.
    with (second / lock).open("ab") as handle:
        class Worker:
            def __init__(self, context):
                assert context == "test"

            def idle_worker(self, job, owner):
                assert job["run_id"] == first.name
                return "idle"

            def remove(self, job, owner, *, idle_id):
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)

        monkeypatch.setattr(prune_jobs, "Docker", Worker)
        preview = prune_jobs.prune_jobs(force=True)
        result = prune_jobs.prune_jobs(force=True, apply=True, confirm=preview["confirmation"])
        assert result["eligible"] == [first.name, second.name]
        assert result["removed"] == [first.name]
        assert result["skipped"] == [{"job_key": second.name, "reason": "changed_or_cleanup_failed"}]
        assert not first.exists() and second.exists()


def test_force_confirmation_expires_on_receipt_change(monkeypatch, tmp_path):
    job = _job(_root(monkeypatch, tmp_path), "a")
    preview = prune_jobs.prune_jobs(force=True)
    state = job / "live.json"
    state.write_text(json.dumps({**json.loads(state.read_text()), "status": "failed"}))
    with pytest.raises(ValueError, match="confirmation"):
        prune_jobs.prune_jobs(force=True, apply=True, confirm=preview["confirmation"])
    assert job.exists()


def test_invalid_selection_rejects_entire_request_before_deletion(monkeypatch, tmp_path):
    root = _root(monkeypatch, tmp_path)
    job = _job(root, "a")
    outside = _job(tmp_path, "b")
    link = root / outside.name
    link.symlink_to(outside, target_is_directory=True)
    for selection in ([], [job, outside], [job, link], [job, root], [job, Path("../other")]):
        with pytest.raises(ValueError, match="exact private job"):
            prune_jobs.prune_jobs(force=True, jobs=selection, apply=True)
    assert job.exists() and outside.exists() and link.is_symlink()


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


def test_force_interactive_warning_and_confirmation(monkeypatch, tmp_path, capsys):
    from io import StringIO

    job = _unstarted_job(_root(monkeypatch, tmp_path), "c", created_days=0)
    token = prune_jobs.prune_jobs(force=True)["confirmation"]
    for answer, expected in [("no", 20), (token, 0)]:
        terminal = StringIO(answer + "\n")
        monkeypatch.setattr(terminal, "isatty", lambda: True)
        monkeypatch.setattr(cli.sys, "stdin", terminal)
        assert cli.main(["prune", "--force", "--apply"]) == expected
        warning = capsys.readouterr().err
        assert "permanently" in warning and job.name in warning and "confirmation token" in warning
        assert job.exists() == (expected != 0)


@pytest.mark.parametrize("marker", ["no_creation", "signup_rejected_remote"])
def test_released_rejected_signup_is_prunable_after_claim_settles(monkeypatch, tmp_path, marker):
    job = _job(_root(monkeypatch, tmp_path), "b", status="failed", verified=False)
    path = job / "live.json"
    state = json.loads(path.read_text())
    state.update(host_create=True, dispatched=False, signup_started_at="before disposal")
    path.write_text(json.dumps(state))
    assert prune_jobs.prune_jobs()["eligible"] == []
    state[marker] = True
    path.write_text(json.dumps(state))
    assert prune_jobs.prune_jobs()["eligible"] == [job.name]


@pytest.mark.parametrize("failure", ["unreachable", "error"])
def test_force_never_offers_a_job_whose_worker_state_is_unknown(monkeypatch, tmp_path, failure):
    root = _root(monkeypatch, tmp_path)
    job = _retained_job(root, "a", "recoverable")

    from scripts.build_harness.isolated import live_docker

    def run(args, **kwargs):
        if failure == "unreachable":
            raise OSError("Cannot connect to the Docker daemon")
        return SimpleNamespace(stdout="", stderr="Error response from daemon", returncode=1)

    class Unknown(live_docker.Docker):
        def __init__(self, context):
            assert context == "test"
            self.executable, self.endpoint = "/usr/local/bin/docker", "unix:///tmp/docker.sock"

    monkeypatch.setattr(live_docker.subprocess, "run", run)
    monkeypatch.setattr(prune_jobs, "Docker", Unknown)
    preview = prune_jobs.prune_jobs(force=True)
    assert job.name not in preview["eligible"]
    assert {"job_key": job.name, "reason": "worker_inactivity_unverified"} in preview["skipped"]
    assert job.exists()


def test_force_treats_a_clean_no_such_container_answer_as_absent(monkeypatch, tmp_path):
    # Accepted limitation: on a context repointed at another engine, or for a
    # renamed worker, the name lookup misses a worker that still exists.
    root = _root(monkeypatch, tmp_path)
    job = _retained_job(root, "a", "recoverable")

    from scripts.build_harness.isolated import live_docker

    class Absent(live_docker.Docker):
        def __init__(self, context):
            assert context == "test"

        def _inspect(self, name):
            return None

    monkeypatch.setattr(prune_jobs, "Docker", Absent)
    preview = prune_jobs.prune_jobs(force=True)
    assert preview["jobs"][0]["release_worker"] is False
    result = prune_jobs.prune_jobs(force=True, apply=True, confirm=preview["confirmation"])
    assert result["removed"] == [job.name] and not job.exists()


@pytest.mark.parametrize("idle", [False, True])
def test_force_finds_a_disconnected_worker_by_its_name(monkeypatch, tmp_path, idle):
    # A disconnected job: dispatched, start marker taken, no exit code yet.
    root = _root(monkeypatch, tmp_path)
    job = _retained_job(root, "a", "recoverable")
    path = job / "live.json"
    state = json.loads(path.read_text())
    state.pop("exit_code")
    container = "c" * 64
    # An older record's engine and container ids are ignored.
    state.update(version=3, daemon_id="engine-b", container_id="d" * 64, attempt=1, exclusive_start=True)
    path.write_text(json.dumps(state))
    (job / "work/.harness").mkdir(parents=True)
    (job / "work/.harness/attempt-1.started").write_text("2026-01-01T00:00:00Z\n")

    from scripts.build_harness.isolated import live_docker

    removed = []
    name = "rlm-build-" + job.name[4:]
    info = {"Id": container, "State": {"Status": "running"}, "Config": {"Labels": {
        "org.rlm-base.isolated.owner": "owned", "org.rlm-base.isolated.run-id": job.name}}}

    class Named(live_docker.Docker):
        def __init__(self, context):
            assert context == "test"

        def _inspect(self, looked_up):
            assert looked_up in (name, container)
            return info if container not in removed else None

        def _run(self, *args, **kwargs):
            assert args[:2] == ("top", container)
            return "PID COMMAND\n1 tini\n2 sleep" + ("" if idle else "\n3 bash\n4 python3")

        def _remove_id(self, container_id):
            removed.append(container_id)

    monkeypatch.setattr(prune_jobs, "Docker", Named)
    preview = prune_jobs.prune_jobs(force=True)
    if not idle:
        # A running build is never offered, and its folder stays.
        assert job.name not in preview["eligible"]
        assert {"job_key": job.name, "reason": "active_or_unsafe"} in preview["skipped"]
        assert job.exists()
        return
    assert preview["jobs"][0]["release_worker"] is True
    result = prune_jobs.prune_jobs(force=True, apply=True, confirm=preview["confirmation"])
    assert result["removed"] == [job.name] and removed == [container]
