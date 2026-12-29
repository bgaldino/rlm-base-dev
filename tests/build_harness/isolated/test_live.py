"""Exercise admission, concurrency, interrupted handoffs and ownership without Salesforce."""

from datetime import datetime, timezone
import json
from pathlib import Path
import threading

import pytest

from scripts.build_harness.isolated import live
from scripts.build_harness.isolated.readiness import check_tables
from scripts.build_harness.isolated.__main__ import main


@pytest.fixture
def batch(tmp_path, monkeypatch):
    homes = tmp_path / "home"
    homes.mkdir()
    monkeypatch.setenv("HOME", str(homes))
    paths = []
    jobs = {}
    for n in (1, 2):
        path = tmp_path / f"run-{n:032x}"
        path.mkdir(mode=0o700)
        (path / "job.json").write_text("{}")
        (path / "source").mkdir()
        (path / "source/cumulusci.yml").write_text("tasks: {}")
        jobs[path] = dict(run_id=path.name, dev_hub=f"hub-{n}", sf_alias=f"alias-{n}",
                          scenario_id="small", org_alias=f"cci-{n}", days=7, effective_flags={}, org_shape="dev")
        paths.append(path)

    class Fake:
        launches = []
        removed = []
        verified = []
        barrier = None
        limit = 2
        fail_import = False
        fail_cleanup = False
        fail_auth = False
        code = 0

        def __init__(self, *args):
            self.worker = ["dummy"]

        def image(self, image):
            return "pinned"

        def capacity(self):
            return 4, 10000

        def occupied(self):
            return 0

        def preflight(self, hub):
            return {"active": self.limit, "daily": self.limit, "hub_id": "same-hub"}

        def ensure_free(self, alias):
            pass

        def authorize(self, hub, hub_id):
            if self.fail_auth:
                raise RuntimeError("SENSITIVE")

        def start(self, directory, job, image, owner):
            assert image == "pinned" and (directory / "work").is_dir()

        def worker_sf(self, job, owner):
            return ["dummy"]

        def launch(self, job, owner, attempt):
            self.launches.append(attempt)
            if self.barrier:
                self.barrier.wait(5)
            root = tmp_path / job["run_id"] / "work/.harness"
            scenario = root / "runs" / job["run_id"] / "scenarios/small"
            scenario.mkdir(parents=True, exist_ok=True)
            (scenario / "checkpoint.json").write_text("{}")
            (root / f"attempt-{attempt}.exit").write_text(str(self.code))

        def metrics(self, job, owner):
            return dict(peak_mib=50, ram_mib=42, cpu_seconds=10, oom_kills=0)

        def identify(self, job, hub):
            return {"org_id": job["sf_alias"]}

        def handoff(self, job, identity, alias, *, recover):
            if self.fail_import:
                raise RuntimeError("SENSITIVE")
            assert identity["org_id"] == alias

        def verify(self, alias, identity):
            assert alias == identity["org_id"]
            self.verified.append(alias)

        def remove(self, job, owner):
            if self.fail_cleanup:
                raise RuntimeError("SENSITIVE")
            self.removed.append(job["sf_alias"])

    monkeypatch.setattr(live, "Salesforce", Fake)
    monkeypatch.setattr(live, "Docker", Fake)
    monkeypatch.setattr(live, "host_sf", lambda: ["fake"])
    monkeypatch.setattr(live, "validate_job", jobs.__getitem__)
    monkeypatch.setattr(live, "read_back", lambda *args: {"tables": 5})
    monkeypatch.setattr(live, "check_hub_compatibility", lambda *args, **kwargs: {"verified": True})
    monkeypatch.setattr(live, "stage_features", lambda *args: {})
    monkeypatch.setattr(live, "verify_features", lambda *args: {"verified": True})
    monkeypatch.setattr(live, "confirmed_rejection", lambda *args: None)
    return paths, Fake


def run(paths, action="run", **kw):
    return live.coordinate(paths, action=action, context="local", image="image", **kw)


def test_parallel_and_cleanup(batch):
    paths, fake = batch
    fake.barrier = threading.Barrier(2)
    assert [r["status"] for r in run(paths)] == ["passed"] * 2
    assert sorted(fake.removed) == ["alias-1", "alias-2"]
    for path in paths:
        assert (path / "work/.harness/attempt-1.exit").exists()
        assert not (path / "work/cumulusci.yml").exists()
        assert (path / "source/cumulusci.yml").exists()
    with pytest.raises(ValueError, match="already used"):
        run(paths)


def test_aggregate_hub_limits_and_job_locks(batch):
    paths, fake = batch
    fake.limit = 1
    with pytest.raises(ValueError, match="capacity"):
        run(paths)
    with pytest.raises(ValueError, match="in use"):
        run(paths[:1] * 2)
    assert not fake.launches


def test_failed_handoff_recover_never_creates_again(batch, capsys):
    paths, fake = batch
    fake.fail_import = True
    assert run(paths[:1])[0]["status"] == "recoverable"
    assert not fake.removed
    assert "SENSITIVE" not in (paths[0] / "live.json").read_text() + capsys.readouterr().err
    with pytest.raises(ValueError):
        run(paths[:1], "cleanup")
    fake.fail_import = False
    assert run(paths[:1], "recover")[0]["status"] == "passed"
    assert fake.launches == [1]


def test_failed_build_keeps_worker_and_uses_resume(batch):
    paths, fake = batch
    fake.code = 10
    assert run(paths[:1])[0]["status"] == "failed"
    assert not fake.removed
    fake.code = 0
    assert run(paths[:1], "resume")[0]["status"] == "passed"
    assert fake.launches == [1, 2]


def test_recover_cleanup_without_creation(batch):
    paths, fake = batch
    fake.fail_cleanup = True
    assert run(paths[:1])[0]["status"] == "cleanup_failed"
    fake.fail_cleanup = False
    assert run(paths[:1], "recover")[0]["status"] == "passed"
    assert fake.launches == [1]


def test_no_org_on_auth_failure(batch):
    paths, fake = batch
    fake.fail_auth = True
    assert run(paths[:1])[0]["status"] == "failed"
    assert fake.removed == ["alias-1"] and not fake.launches


def test_run_requires_explicit_creation_opt_in():
    with pytest.raises(SystemExit):
        main(["run", "job", "--image", "image", "--context", "docker"])


def test_strict_table_comparison():
    row = dict(DeveloperName="Table", Status="Active", RefreshStatus="Completed",
               RefreshFailureReason="", LastSyncDate=None, LastIncrementalSyncDate="2026-01-02T12:00:00Z")
    start = datetime(2026, 1, 1, tzinfo=timezone.utc)
    assert check_tables(["Table"], [row], start)
    assert not check_tables(["Table"], [dict(row, RefreshStatus="InProgress")], start)
    for change in [dict(RefreshStatus="CompletedWithWarnings"), dict(RefreshFailureReason="failed"),
                   dict(LastIncrementalSyncDate=None), dict(DeveloperName="Wrong")]:
        with pytest.raises(ValueError):
            check_tables(["Table"], [dict(row, **change)], start)


def test_stop_admission_if_failure_retains_only_slot(batch):
    paths, fake = batch
    fake.fail_import = True
    result = run(paths, workers=1)
    assert [r["status"] for r in result] == ["recoverable", "not_started"]
    assert not (paths[1] / "live.json").exists()
    assert fake.launches == [1]


def test_timeout_detaches_and_recovery_collects_original_result(batch, monkeypatch):
    paths, fake = batch
    original = fake.launch

    def incomplete(self, job, owner, attempt):
        original(self, job, owner, attempt)
        (paths[0] / "work/.harness/attempt-1.exit").unlink()

    monkeypatch.setattr(fake, "launch", incomplete)
    result = run(paths[:1], timeout=1)
    assert result[0]["reason"] == "monitor.TimeoutError"
    assert fake.removed == []
    (paths[0] / "work/.harness/attempt-1.exit").write_text("0")
    assert run(paths[:1], "recover")[0]["status"] == "passed"
    assert fake.launches == [1]


def test_preflight_failure_is_cleaned_without_scratch_handoff(batch, monkeypatch):
    paths, fake = batch
    original = fake.launch
    fake.code = 10

    def fail_before_login(self, job, owner, attempt):
        original(self, job, owner, attempt)
        scenario = paths[0] / "work/.harness/runs" / job["run_id"] / "scenarios/small"
        (scenario / "step_results.jsonl").write_text(json.dumps({
            "phase": "preflight", "step_number": 0, "status": "failed", "target_name": "validate_setup"
        }) + "\n")

    monkeypatch.setattr(fake, "launch", fail_before_login)
    monkeypatch.setattr(fake, "identify", lambda *args: pytest.fail("no org exists"))
    result = run(paths[:1])[0]
    assert result["status"] == "failed" and result["reason"] == "preflight"
    assert fake.removed == ["alias-1"]


def test_identity_mismatch_or_wrong_context_cannot_resume(batch):
    paths, fake = batch
    fake.code = 10
    run(paths[:1])
    with pytest.raises(ValueError, match="mismatch"):
        live.coordinate(paths[:1], action="resume", context="somewhere-else")
    (paths[0] / "job.json").write_text('{"changes":true}')
    with pytest.raises(ValueError, match="mismatch"):
        run(paths[:1], "resume")
    assert fake.launches == [1]


def test_readiness_failure_does_not_cleanup_or_rerun(batch, monkeypatch):
    paths, fake = batch

    def fail(*args):
        raise ValueError("SENSITIVE")

    monkeypatch.setattr(live, "read_back", fail)
    result = run(paths[:1])[0]
    assert result["reason"] == "readiness.ValueError" and result["status"] == "recoverable"
    assert not fake.removed
    with pytest.raises(ValueError, match="Resume requires"):
        run(paths[:1], "resume")
    monkeypatch.setattr(live, "read_back", lambda *args: {"tables": 2})
    assert run(paths[:1], "recover")[0]["status"] == "passed"
    assert fake.launches == [1]


def test_failed_job_can_resume_while_sibling_still_running(batch, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor

    paths, fake = batch
    entered, finish = threading.Event(), threading.Event()
    original = fake.launch

    def launch(self, job, owner, attempt):
        if job["sf_alias"] == "alias-2":
            entered.set()
            assert finish.wait(10)
        self.code = 10 if job["sf_alias"] == "alias-1" and attempt == 1 else 0
        original(self, job, owner, attempt)

    monkeypatch.setattr(fake, "launch", launch)
    with ThreadPoolExecutor() as pool:
        group = pool.submit(run, paths)
        try:
            assert entered.wait(5)
            with pytest.raises(ValueError, match="in use"):
                run(paths[1:], "recover")
            for _ in range(100):
                try:
                    result = run(paths[:1], "resume")
                    break
                except ValueError as exc:
                    if "in use" not in str(exc):
                        raise
                    finish.wait(0.02)
            else:
                pytest.fail("Failed worker stayed locked by its sibling")
            assert result[0]["status"] == "passed" and not group.done()
        finally:
            finish.set()
        assert [r["status"] for r in group.result()] == ["failed", "passed"]
    assert sorted(fake.launches) == [1, 1, 2]


def test_independent_run_accounts_for_other_signup(batch, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor

    paths, fake = batch
    entered, finish = threading.Event(), threading.Event()
    original = fake.launch

    def launch(self, job, owner, attempt):
        if job["sf_alias"] == "alias-1":
            entered.set()
            assert finish.wait(10)
        original(self, job, owner, attempt)

    monkeypatch.setattr(fake, "launch", launch)
    fake.limit = 1
    with ThreadPoolExecutor() as pool:
        other = pool.submit(run, paths[:1])
        try:
            assert entered.wait(5)
            with pytest.raises(ValueError, match="capacity"):
                run(paths[1:])
            assert not (paths[1] / "live.json").exists()
            fake.limit = 2
            assert run(paths[1:])[0]["status"] == "passed"
            assert not other.done()
        finally:
            finish.set()
        assert other.result()[0]["status"] == "passed"


def test_preflight_rejects_batch_before_launch(batch, monkeypatch):
    paths, fake = batch

    def check(host, directory, job, *, allow_unverified):
        if directory == paths[1] and not allow_unverified:
            raise ValueError("Instance unverified")
        return {"verified": False}

    monkeypatch.setattr(live, "check_hub_compatibility", check)
    with pytest.raises(ValueError, match="Instance unverified"):
        run(paths)
    assert not fake.launches and not any((p / "work").exists() for p in paths)
    assert run(paths[1:], allow_unverified=True)[0]["status"] == "passed"


def test_signup_rejection_disposes_only_owned_worker(batch, monkeypatch):
    paths, fake = batch
    fake.code = 10
    monkeypatch.setattr(live, "confirmed_rejection", lambda *args: "invalid_signup_option")
    monkeypatch.setattr(fake, "identify", lambda *args: pytest.fail("cannot import rejected signup"))
    result = run(paths[:1])[0]
    assert result["reason"] == "invalid_signup_option" and result["disposed_at"]
    assert fake.removed == ["alias-1"] and not fake.verified
    assert [p.name for p in (paths[0] / "work").iterdir()] == [".harness"]


def test_feature_verification_retains_worker_and_recovers_without_relaunch(batch, monkeypatch):
    paths, fake = batch
    staged = []
    monkeypatch.setattr(live, "stage_features", lambda d, j: staged.append(d))

    def mismatch(*args):
        assert staged == paths[:1]
        raise ValueError("private raw CLI data")

    monkeypatch.setattr(live, "verify_features", mismatch)
    result = run(paths[:1], verify_rlm=True)[0]
    assert result["reason"] == "feature_checks.ValueError"
    assert not fake.removed and "private raw" not in (paths[0] / "live.json").read_text()
    monkeypatch.setattr(live, "verify_features", lambda *args: {"verified": True})
    result = run(paths[:1], "recover")[0]
    assert result["status"] == "passed" and result["features"]["verified"]
    assert fake.launches == [1]


def test_detach_does_not_free_a_pending_signup(batch, monkeypatch):
    paths, fake = batch
    fake.limit = 1
    original = fake.launch

    def incomplete(self, job, owner, attempt):
        original(self, job, owner, attempt)
        (paths[0] / "work/.harness/attempt-1.exit").unlink()

    monkeypatch.setattr(fake, "launch", incomplete)
    assert run(paths[:1], timeout=1)[0]["status"] == "recoverable"
    with pytest.raises(ValueError, match="capacity"):
        run(paths[1:])
    # Only an attached monitor can confirm the creation boundary. An
    # ambiguous timeout alone must not free the slot.
    (paths[0] / "work/.harness/attempt-1.exit").write_text("0")
    assert run(paths[:1], "recover")[0]["status"] == "passed"
    monkeypatch.setattr(fake, "launch", original)
    assert run(paths[1:])[0]["status"] == "passed"


def test_check_is_repeatable_and_does_not_consume_a_job(batch, monkeypatch):
    paths, fake = batch
    monkeypatch.setattr(live, "stage_features", lambda *a: pytest.fail("check cannot stage"))
    for _ in range(2):
        assert [r["status"] for r in run(paths, "check")] == ["ready", "ready"]
    assert not fake.launches
    assert all(not (p / "work").exists() and not (p / "live.json").exists() for p in paths)
    assert not list((Path.home() / ".rlm-builds/pending-signups").glob("*.json"))


def test_reservations_roll_back_on_partial_failure(batch, monkeypatch):
    paths, fake = batch
    original = live.reserve

    def fail_last(base, directory, job, state):
        if directory == paths[-1]:
            raise ValueError("duplicate")
        original(base, directory, job, state)

    monkeypatch.setattr(live, "reserve", fail_last)
    with pytest.raises(ValueError, match="duplicate"):
        run(paths)
    assert not fake.launches
    assert not list((Path.home() / ".rlm-builds/pending-signups").glob("*.json"))


@pytest.mark.parametrize("kind", ["matching", "wrong_alias", "malformed", "legacy", "symlink"])
def test_signup_signal_must_match_job_and_never_depends_on_step_log(batch, monkeypatch, kind):
    paths, fake = batch
    original = fake.launch

    def launch(self, job, owner, attempt):
        original(self, job, owner, attempt)
        root = paths[0] / "work/.harness/runs" / job["run_id"] / "scenarios/small"
        marker = root / "signup-complete.json"
        data = {key: job[key] for key in ("run_id", "scenario_id", "org_alias")}
        if kind == "legacy":
            row = dict(step_number=0, phase="org_materialize", target_name="org_info", status="success")
            (root / "step_results.jsonl").write_text(json.dumps(row) + "\n")
            return
        if kind == "wrong_alias":
            data["org_alias"] = "other"
        if kind == "symlink":
            marker.symlink_to(root / "other")
        marker.write_text("{" if kind == "malformed" else json.dumps(data))

    monkeypatch.setattr(fake, "launch", launch)
    assert run(paths[:1])[0]["status"] == "passed"
    state = json.loads((paths[0] / "live.json").read_text())
    assert ("signup_completed_at" in state) == (kind == "matching")


def test_restart_same_unused_job_reclaims_pre_dispatch_reservation(batch):
    paths, fake = batch
    from scripts.build_harness.isolated.admission import reserve
    base = Path.home() / ".rlm-builds"
    base.mkdir()
    fake.limit = 1
    reserve(base, paths[0], {"run_id": paths[0].name}, {"hub_id": "same-hub", "owner": "old"})
    assert run(paths[:1])[0]["status"] == "passed"
    assert fake.launches == [1]
    assert not list((base / "pending-signups").glob("*.json"))


def test_pending_quota_waits_for_monitor_and_hub_limits(batch):
    paths, fake = batch
    from scripts.build_harness.isolated.admission import pending_hubs, reserve
    base = Path.home() / ".rlm-builds"
    base.mkdir()
    job = {"run_id": paths[0].name}
    state = dict(hub_id="one", owner="test", dispatched=True,
                 capacity_at_admission={"active": 2, "daily": 3})
    reserve(base, paths[0], job, state)
    live.write_state(paths[0], state)
    limits = {"hub": {"hub_id": "one", "active": 1, "daily": 2}}
    assert pending_hubs(base, limits)["one"] == 1
    live.write_state(paths[0], dict(state, signup_completed_at="now"))
    stale = {"hub": {"hub_id": "one", "active": 2, "daily": 3}}
    assert pending_hubs(base, stale)["one"] == 1
    assert pending_hubs(base, limits)["one"] == 0
