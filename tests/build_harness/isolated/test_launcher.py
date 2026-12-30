"""Exercise detached coordination without Docker, a CLI login or any live orgs."""
import asyncio
from contextlib import ExitStack
import json
import os
import time

import pytest
from textual.app import App
from textual.widgets import Button, Static

from scripts.build_harness.isolated import launcher
from scripts.build_harness.tui import isolated_dashboard as ui


@pytest.fixture
def job(tmp_path):
    root = tmp_path / ("run-" + "1" * 32)
    root.mkdir(mode=0o700)
    (root / "job.json").write_text(json.dumps(dict(
        run_id=root.name, sf_alias="rlm__demo", org_alias="demo", scenario_id="ent-default",
        org_shape="ent", planned_steps=37, days=7, dev_hub="test-hub",
        job_overrides={}, scenario_overrides={}, source={"worktree": "/checkout", "commit": "a" * 40})))
    (root / "effective-flags.yml").write_text("tax: true\n")
    return root


def state(job, **extra):
    row = dict(run_id=job.name, host_alias="rlm__demo", context="vm", attempt=1, dispatched=True)
    (job / "live.json").write_text(json.dumps({**row, **extra}))


def test_status_is_private_and_does_not_reveal_credentials(job):
    state(job, status="running", identity={"username": "private"}, reason="secret credential here")
    row = launcher.status(job)
    assert row["stale"] and row["status"] == "detached"
    assert row["actions"] == ["recover"]
    assert "private" not in str(row["reason"]) and "secret credential" not in json.dumps(row)
    assert launcher.statuses([], job.parent)[0]["status"] == "detached"
    job.chmod(0o755)
    assert launcher.statuses([], job.parent) == []
    with pytest.raises(ValueError):
        launcher.status(job)


def test_recover_requires_existing_run_and_completed_cleanup_cannot_resume(job):
    assert launcher.status(job)["actions"] == []
    state(job, status="passed", host_verified=True, disposed_at="now")
    assert launcher.status(job)["actions"] == ["open"]


def test_submission_requires_same_manifest_and_unused_job(job):
    with pytest.raises(RuntimeError, match="refused"):
        launcher.submit([job], reviewed=["changed"], action="run", context="vm")
    state(job, status="running")
    with pytest.raises(RuntimeError, match="refused"):
        launcher.submit([job], action="run", context="vm")
    assert not (job / "submission.json").exists()


def test_coordinator_startup_failure_is_distinct_from_refused_job(job, monkeypatch):
    monkeypatch.setattr(launcher, "MODULE", "nonexistent_fixture_module")
    with pytest.raises(launcher.SubmissionError, match="Coordinator exited"):
        launcher.submit([job], action="run", context="vm")
    assert not (job / "submission.json").exists()


def test_detached_child_acknowledges_then_records_admission_failure(job):
    # Deliberately missing image. The child must fail before any Hub or Docker calls.
    assert launcher.submit([job], action="run", context="vm")[0]["status"] == "submitted"
    until = time.monotonic() + 10
    while time.monotonic() < until and launcher.status(job)["status"] == "queued":
        time.sleep(0.05)
    row = launcher.status(job)
    assert row["status"] == "submission_failed"
    assert row["reason"] == json.loads((job / "submission.json").read_text())["reason"] == "admission.ValueError"
    assert not (job / "live.json").exists()


@pytest.mark.parametrize("action,previous", [("resume", "paused"), ("recover", "recoverable")])
@pytest.mark.parametrize("reject", [False, True])
def test_reconnect_supersedes_previous_terminal_status(job, monkeypatch, action, previous, reject):
    state(job, status=previous, host_verified=True, exit_code=4, updated_at="before")
    checkpoint = job / "work/.harness/runs" / job.name / "scenarios/ent-default/checkpoint.json"
    checkpoint.parent.mkdir(parents=True)
    checkpoint.write_text('{"paused": true}')
    read_fd, ack = os.pipe()
    observations = []

    def coordinate(paths, **options):
        observations.append(os.read(read_fd, 1))
        # A slow sibling of the original batch can still finish and write its receipt.
        launcher._record(job, previous)
        observations.append(launcher.status(job))
        if reject:
            raise ValueError("private error")
        with ExitStack() as stack:
            launcher.live._lock(stack, job / "job.json", "rb")
            state(job, status="running", updated_at="after")
            observations.append(launcher.status(job))
        state(job, status="passed", updated_at="done", disposed_at="now")
        return [{"status": "passed"}]

    monkeypatch.setattr(launcher.live, "coordinate", coordinate)
    try:
        launcher._coordinate(dict(paths=[str(job)], options=dict(action=action),
                                  reviewed=[launcher.digest(job)]), ack)
    finally:
        os.close(read_fd)
    assert observations[0] == b"1"
    assert observations[1]["status"] == "queued"
    assert observations[1]["actions"] == ["open"]
    row = launcher.status(job)
    if reject:
        assert row["status"] == "submission_failed"
        assert action in row["actions"] and "private error" not in str(row)
        state(job, status="failed", updated_at="newer")
        assert launcher.status(job)["status"] == "failed"
    else:
        assert observations[2]["status"] == "running"
        assert row["status"] == "passed"


def test_review_uses_frozen_job_and_requires_consent(job, monkeypatch):
    submitted = []
    checked = []
    plan = {"profile": "custom", "checks": ["billing_portal"]}
    monkeypatch.setattr(ui.spec, "prepare_job", lambda **kw: job)
    monkeypatch.setattr(ui.live, "coordinate", lambda paths, **kw: checked.append(kw) or [{"status": "ready"}])
    monkeypatch.setattr(ui.launcher, "submit", lambda paths, **kw: submitted.append((paths, kw)))

    class Demo(App):
        def on_mount(self):
            self.push_screen(ui.ReviewScreen([dict(source=".")], context="vm", image="sha256:" + "a" * 64,
                                             workers=1, verification=plan))

    async def exercise():
        app = Demo()
        async with app.run_test(size=(110, 34)) as pilot:
            await pilot.pause()
            assert not submitted
            assert checked == [dict(action="check", context="vm", image="sha256:" + "a" * 64, workers=1, verification=plan)]
            details = str(app.screen.query_one("#review-details", Static).content)
            assert "rlm__demo" in details and "custom" in details and "Billing Portal" in details
            assert not app.screen.query_one("#create-jobs", Button).disabled
            await pilot.click("#create-jobs")
            await pilot.pause()
            assert isinstance(app.screen, ui.JobsScreen)
            assert app.screen.query_one("#job-open", Button).disabled
            assert app.screen.query_one("#job-cleanup", Button).disabled
            assert submitted == [([job], dict(action="run", context="vm", image="sha256:" + "a" * 64,
                                               workers=1, verification=plan, reviewed=[launcher.digest(job)]))]

    asyncio.run(exercise())


def test_action_refuses_a_stale_selection(job):
    state(job, status="recoverable")
    selected = launcher.status(job)
    state(job, status="recoverable", attempt=2)
    with pytest.raises(ValueError, match="Job changed"):
        ui._action(selected, "recover")


def test_act_reports_the_cli_outcome_and_refuses_unavailable_actions(job, monkeypatch):
    state(job, status="recoverable")
    row = launcher.status(job)
    assert "recover" in row["actions"]
    monkeypatch.setattr(launcher, "submit", lambda paths, **options: [{"status": "submitted"}])
    assert launcher.act(job, "recover", expected=row)[0] == 0
    monkeypatch.setattr(launcher, "submit", lambda paths, **options: [{"status": "recoverable"}])
    assert launcher.act(job, "recover", expected=row)[0] == 50
    with pytest.raises(ValueError, match="Job changed"):
        launcher.act(job, "resume")
    assert launcher.stop_target("") == "current" and launcher.stop_target("3") == 3


def test_cancel_releases_only_a_queued_reservation(job, monkeypatch):
    monkeypatch.setenv("HOME", str(job.parent))
    base = job.parent / ".rlm-builds"
    base.mkdir()
    claim = dict(owner="owner", context="vm", hub_id="hub")
    with ExitStack() as lease:
        launcher.live._lock(lease, job / "job.json", "rb")
        launcher.admission.reserve(base, job, launcher._read_job(job), claim)
        assert launcher.status(job)["actions"] == ["cancel"]
        with pytest.raises(ValueError, match="context"):
            launcher.cancel(job, context="another")
        assert launcher.cancel(job, context="vm")["status"] == "cancelled"
        assert not launcher.admission.reservation(base, job)
        assert launcher.status(job)["status"] == "cancelled"
        state(job, status="starting")
        with pytest.raises(ValueError, match="already|started"):
            launcher.cancel(job, context="vm")


def test_cancelled_reservation_cannot_start_worker(job):
    base = job.parent / ".rlm-builds"
    base.mkdir()
    build = launcher.live.Build(job, launcher._read_job(job), None, None,
                                {"owner": "abc", "host_alias": "rlm__demo"}, base, None, 10)
    assert build.start() is False
    assert not (job / "live.json").exists()


def test_review_keeps_default_exclusions(job, monkeypatch):
    def prepare(**kwargs):
        assert "exclude_file" not in kwargs
        return job
    monkeypatch.setattr(ui.spec, "prepare_job", prepare)
    monkeypatch.setattr(ui.live, "coordinate", lambda paths, **kw: [{"status": "ready"}])
    with ExitStack() as cleanup:
        paths, _, _ = ui.prepare_review([{"source": "."}], {}, cleanup)
    assert paths == [job]


def test_grouped_jobs_skip_symlinks_and_source_trees(job):
    group = job.parent / "series" / "batch"
    group.mkdir(parents=True)
    moved = job.rename(group / job.name)
    (job.parent / "linked").symlink_to(group, target_is_directory=True)
    assert [row["job_dir"] for row in launcher.statuses(jobs_dir=job.parent)] == [str(moved)]


def test_status_shows_only_current_attempt_stop(job, monkeypatch):
    monkeypatch.setattr(launcher, "_owned", lambda _: True)
    state(job, status="running", stop_after_step=12)
    path = job / "work/.harness/runs" / job.name / "scenarios/ent-default/stop-request.json"
    path.parent.mkdir(parents=True)
    for attempt, target, expected in ((0, 1, 12), (1, "current", "current"), (1, 5, 5), (1, None, None)):
        path.write_text(json.dumps(dict(run_id=job.name, scenario_id="ent-default",
                                        attempt=attempt, after_step=target)))
        assert launcher.status(job)["stop_after_step"] == expected


@pytest.mark.parametrize("contexts,expected", [("default\ncolima-rlm-builds", "colima-rlm-builds"),
                                               ("default\ndesktop-linux", "desktop-linux")])
def test_docker_defaults_only_inspect_local_context_and_pin_tag(monkeypatch, contexts, expected):
    docker = ui.Docker
    pinned = "sha256:" + "1" * 64
    monkeypatch.setattr("shutil.which", lambda _: "/usr/bin/docker")

    def call(executable, *args, **kwargs):
        if args[:2] == ("context", "ls"):
            return contexts
        if args == ("context", "show"):
            return "desktop-linux"
        if args[:3] == ("context", "inspect", expected):
            return '"unix:///var/run/docker.sock"'
        assert args == ("--host", "unix:///var/run/docker.sock", "image", "inspect",
                        "rlm-base:latest", "--format", "{{.Id}}")
        return pinned

    monkeypatch.setattr(docker, "_call", staticmethod(call))
    assert docker.review_defaults("", "") == (expected, pinned)
    assert docker.review_defaults("my-vm", pinned) == ("my-vm", pinned)


def test_docker_defaults_refuse_remote_and_unpinned_results(monkeypatch):
    from scripts.build_harness.isolated.live_docker import DockerError
    monkeypatch.setattr("shutil.which", lambda _: "/usr/bin/docker")
    monkeypatch.setattr(ui.Docker, "_call", staticmethod(lambda *args, **kwargs: '"ssh://remote"'))
    with pytest.raises(DockerError, match="local Unix socket"):
        ui.Docker.review_defaults("remote", "")
    monkeypatch.setattr(ui.Docker, "_call", staticmethod(lambda *args, **kwargs: '"unix:///tmp/docker.sock"'))
    with pytest.raises(DockerError, match="pinned image ID"):
        ui.Docker.review_defaults("vm", "")


def test_detached_hub_full_does_not_offer_worker_recovery(job):
    capacity = dict(active_remaining=2, daily_remaining=0, requested=1, pending=0, limiting=["daily"])
    launcher._record(job, "submission_failed", "hub_full", capacity=capacity)
    result = launcher.status(job)
    assert result["reason"] == "hub_full" and result["capacity"] == capacity
    assert "daily" in result["next_action"] and not result["actions"]


def test_follow_stops_on_detachment_and_observes_queue(job, monkeypatch, capsys):
    from scripts.build_harness.isolated import telemetry

    launcher._record(job, "submitted")
    with ExitStack() as stack:
        launcher.live._lock(stack, job / ".submission.lock", "a")
        assert telemetry._display_status(job, {}) == "queued"
    state(job, status="running")
    monkeypatch.setattr(telemetry.time, "sleep", lambda *a: pytest.fail("follow waited for a dead coordinator"))
    telemetry.logs([job], follow=True)
    telemetry.watch([job], follow=True, steps=False)
    assert "detached" in capsys.readouterr().out


def test_template_signup_timer_only_advances_while_owned(job, monkeypatch):
    state(job, status="starting", host_create=True, dispatched=False)
    timeline = launcher.lifecycle.Timeline(job, 1)
    timeline.enter("admission")
    timeline.enter("signup")
    now = time.time()
    monkeypatch.setattr(time, "time", lambda: now + 1500)
    monkeypatch.setattr(launcher, "_owned", lambda _: True)
    row = launcher.status(job)
    assert row["signup_seconds"] == pytest.approx(1500, abs=1)
    assert "Salesforce" in row["next_action"] and not row["stale"]
    monkeypatch.setattr(launcher, "_owned", lambda _: False)
    row = launcher.status(job)
    assert row["status"] == "detached" and row["signup_seconds"] == 0


def test_original_signup_error_does_not_follow_recovered_build(job, monkeypatch):
    (job / "submission.json").write_text(json.dumps({"reason": "signup.SalesforceError"}))
    state(job, status="running", host_verified=True, reconciled=True)
    monkeypatch.setattr(launcher, "_owned", lambda _: True)
    assert launcher.status(job)["reason"] is None


def test_recoverable_timeout_identifies_only_the_original_signup(job):
    request = "2SR123456789012AAA"
    state(job, status="recoverable", host_create=True, dispatched=False, signup_started_at="2026-01-01T00:00:00Z",
          signup_id=request)
    row = launcher.status(job)
    assert row["actions"] == ["recover_signup"]
    assert f"--job-id {request}" in row["next_action"]
    assert "--continue-signup ORG_ID" in row["next_action"]
    assert "Plain recover releases" in row["next_action"]
    state(job, status="recoverable", host_create=True, dispatched=False, signup_started_at="2026-01-01T00:00:00Z",
          signup_id=request + " secret")
    assert "secret" not in launcher.status(job)["next_action"]


@pytest.mark.parametrize("saved", [{}, {"signup_id": None}, {"signup_id": "not-an-id"}])
def test_recoverable_timeout_without_a_request_id_does_not_offer_continue(job, saved):
    """Recovery refuses --continue-signup without a saved request, so status must not recommend it."""
    state(job, status="recoverable", host_create=True, dispatched=False,
          signup_started_at="2026-01-01T00:00:00Z", **saved)
    row = launcher.status(job)
    assert row["actions"] == ["recover_signup"]
    assert "--continue-signup" not in row["next_action"] and "--job-id" not in row["next_action"]
    assert "plain recover" in row["next_action"] and "Do not retry signup" in row["next_action"]


def test_review_pins_custom_local_tag_before_launch(monkeypatch):
    from scripts.build_harness.isolated.live_docker import Docker, DockerError
    monkeypatch.setattr("shutil.which", lambda _: "/usr/bin/docker")
    calls = []
    def call(*args, **kwargs):
        calls.append(args)
        if "context" in args:
            return '"unix:///var/run/docker.sock"'
        assert args[-5:] == ("image", "inspect", "rlm-base:trial", "--format", "{{.Id}}")
        return "sha256:" + "b" * 64
    monkeypatch.setattr(Docker, "_call", staticmethod(call))
    assert Docker.review_defaults("engine", "rlm-base:trial") == ("engine", "sha256:" + "b" * 64)
    with pytest.raises(DockerError):
        Docker.review_defaults("engine", "--help")
    assert len(calls) == 2


def test_detached_batch_reports_capacity_only_on_limiting_job(job, monkeypatch):
    other = job.parent / ("run-" + "2" * 32)
    other.mkdir(mode=0o700)
    data = dict(launcher._read_job(job), run_id=other.name, sf_alias="other", dev_hub="full-hub")
    (other / "job.json").write_text(json.dumps(data))
    capacity = dict(active_remaining=0, daily_remaining=4, requested=1, pending=0, limiting=["active"])

    def reject(*args, **kwargs):
        raise launcher.live.HubCapacityError("no slots", capacity=capacity, job_key=other.name)

    monkeypatch.setattr(launcher.live, "coordinate", reject)
    read_fd, ack = os.pipe()
    try:
        launcher._coordinate(dict(paths=[str(job), str(other)], options=dict(action="run"),
                                  reviewed=[launcher.digest(job), launcher.digest(other)]), ack)
        assert os.read(read_fd, 1) == b"1"
    finally:
        os.close(read_fd)
    blocked, full = launcher.status(job), launcher.status(other)
    assert full["reason"] == "hub_full" and full["capacity"] == capacity
    assert blocked["reason"] == "batch_blocked" and blocked["capacity"] is None
    assert blocked["blocked_by"] == other.name and other.name in blocked["next_action"]


@pytest.mark.parametrize("worker_code", [10, 20, 30])
def test_detached_result_keeps_the_worker_exit_code(job, monkeypatch, worker_code):
    # A detached resume ends failed. Its record and status keep the worker's own code,
    # so a refusal (20, 30) stays distinct from a failed step (10) after the caller left.
    state(job, status="paused", host_verified=True, exit_code=4, updated_at="before")
    read_fd, ack = os.pipe()

    def coordinate(paths, **options):
        os.read(read_fd, 1)
        state(job, status="failed", host_verified=True, exit_code=worker_code, updated_at="done")
        return [{"run_id": job.name, "status": "failed", "reason": "harness", "exit_code": worker_code}]

    monkeypatch.setattr(launcher.live, "coordinate", coordinate)
    try:
        launcher._coordinate(dict(paths=[str(job)], options=dict(action="resume"),
                                  reviewed=[launcher.digest(job)]), ack)
    finally:
        os.close(read_fd)
    assert json.loads((job / "reconnect.json").read_text())["exit_code"] == worker_code
    row = launcher.status(job)
    assert row["status"] == "failed" and row["exit_code"] == worker_code
    from scripts.build_harness.isolated import __main__ as cli
    assert f"failed (exit {worker_code})" in cli._status_table([row])
