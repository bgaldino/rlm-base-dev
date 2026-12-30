"""Exercise admission, concurrency, interrupted verification and ownership without Salesforce."""

from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import threading

import pytest

from scripts.build_harness.isolated import live
from scripts.build_harness.isolated.readiness import check_tables
from scripts.build_harness.isolated.__main__ import main
from scripts.build_harness.isolated import __main__ as cli


SERVER_NOW = datetime(2026, 12, 29, 12, tzinfo=timezone.utc)
REQUEST = "2SR123456789012AAA"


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
        helper = path / "source/scripts/build_harness/isolated/host_adoption.py"
        helper.parent.mkdir(parents=True)
        helper.touch()
        (path / "source/cumulusci.yml").write_text("tasks: {}")
        jobs[path] = dict(run_id=path.name, dev_hub=f"hub-{n}", sf_alias=f"alias-{n}",
                          scenario_id="small", org_alias=f"cci-{n}", days=7, org_shape="dev",
                          effective_flags={"large_stx": False, "personas": True})
        paths.append(path)

    class Fake:
        launches = []
        removed = []
        verified = []
        barrier = None
        limit = 2
        fail_verification = False
        fail_cleanup = False
        fail_auth = False
        code = 0
        server_now = SERVER_NOW

        def __init__(self, *args):
            self.worker = ["dummy"]

        def image(self, image):
            return "pinned"

        def capacity(self):
            return 4, 10000

        def occupied(self):
            return 0

        def preflight(self, hub):
            return {"active": self.limit, "daily": self.limit, "hub_id": "same-hub",
                    "observed_at": self.server_now.isoformat()}

        def ensure_free(self, alias):
            pass

        def provision_worker(self, job, identity, hub_id):
            if self.fail_auth:
                raise RuntimeError("SENSITIVE")

        def verify_worker_login(self, job, identity, **kwargs):
            if self.fail_verification:
                raise RuntimeError("SENSITIVE")

        def exec(self, job, owner, command, data):
            assert command[0] == "bash" and "CUMULUSCI_KEY" in command[-1]
            assert json.loads(data)["org_id"] == job["sf_alias"]

        def engine_id(self):
            return "engine-a"

        def start(self, directory, job, image, owner):
            assert image == "pinned" and (directory / "work").is_dir()
            return "c" * 64

        def worker_sf(self, job, owner):
            return ["dummy"]

        def launch(self, job, owner, attempt, **options):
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
            return {"org_id": job["sf_alias"], "username": "user" + job["sf_alias"]}

        def verify(self, alias, identity):
            assert alias == identity["org_id"]
            self.verified.append(alias)

        def remove(self, job, owner, *, record):
            # Cleanup ties absence to this launch with the recorded engine and container.
            assert record.get("daemon_id") == "engine-a" or not record.get("container_id")
            if self.fail_cleanup:
                raise RuntimeError("SENSITIVE")
            self.removed.append(job["sf_alias"])

    monkeypatch.setattr(live, "Salesforce", Fake)
    monkeypatch.setattr(live, "Docker", Fake)
    monkeypatch.setattr(live, "host_sf", lambda: ["fake"])
    monkeypatch.setattr(live, "validate_scratch_steps", lambda *_: ["fix_scratch_org_identity", "set_scratch_org_password"])
    monkeypatch.setattr(live, "validate_job", jobs.__getitem__)
    monkeypatch.setattr(live, "read_back", lambda *args: {"tables": 5})
    monkeypatch.setattr(live, "check_hub_compatibility", lambda *args, **kwargs: {"verified": True})
    monkeypatch.setattr(live, "stage_features", lambda *args: {})
    monkeypatch.setattr(live, "verify_features", lambda *args: {"verified": True})
    def create(host, directory, job, hub, *, before_request, on_request_id=None):
        before_request()
        return {"org_id": job["sf_alias"], "username": "user" + job["sf_alias"]}

    monkeypatch.setattr(live, "create_scratch", create)
    monkeypatch.setattr(live, "register_worker_scratch", lambda *args: None)
    return paths, Fake


def run(paths, action="run", **kw):
    return live.coordinate(paths, action=action, context="local", image="image", **kw)


def test_parallel_host_signup_does_not_share_hub_or_import_worker_credentials(batch, monkeypatch):
    paths, fake = batch
    barrier = threading.Barrier(2)
    originals = fake.launch
    provisioned = []
    adopted = []

    def signup(host, directory, job, hub_id, *, before_request, on_request_id=None):
        before_request()
        assert host == ["fake"] and hub_id == "same-hub"
        barrier.wait(timeout=5)  # fails if a registry lock serializes the two signups
        return {"org_id": job["sf_alias"], "username": "user" + job["sf_alias"]}

    def transfer(self, job, identity, hub_id):
        assert identity["org_id"] == job["sf_alias"]
        provisioned.append(job["sf_alias"])

    def adopt(self, job, owner, command, data):
        assert "scripts.build_harness.isolated.host_adoption" in command[-1]
        payload = json.loads(data)
        assert payload["org_id"] == job["sf_alias"] and payload["org_alias"] == job["org_alias"]
        adopted.append(job["sf_alias"])

    def launch(self, job, owner, attempt, *, adopt_scratch_id):
        assert adopt_scratch_id == job["sf_alias"] and adopt_scratch_id in adopted
        originals(self, job, owner, attempt)

    def forbidden(*args, **kwargs):
        pytest.fail("host creation must not share Hub auth or import a worker credential")

    monkeypatch.setattr(live, "create_scratch", signup)
    monkeypatch.setattr(fake, "authorize", forbidden, raising=False)
    monkeypatch.setattr(fake, "handoff", forbidden, raising=False)
    monkeypatch.setattr(fake, "provision_worker", transfer, raising=False)
    monkeypatch.setattr(fake, "verify_worker_login", lambda *a, **kw: None, raising=False)
    monkeypatch.setattr(fake, "exec", adopt, raising=False)
    monkeypatch.setattr(fake, "launch", launch)
    monkeypatch.setattr(fake, "identify", lambda self, job, hub: {
        "org_id": job["sf_alias"], "username": "user" + job["sf_alias"]})
    assert [r["status"] for r in run(paths)] == ["passed", "passed"]
    assert sorted(provisioned) == sorted(adopted) == ["alias-1", "alias-2"]
    for path in paths:
        state = json.loads((path / "live.json").read_text())
        assert state["host_verified"] and state["scratch_adopted"] and "import_started" not in state


def test_host_mode_requires_adoption_support_before_any_signup(batch):
    paths, fake = batch
    (paths[0] / "source/scripts/build_harness/isolated/host_adoption.py").unlink()
    with pytest.raises(ValueError, match="does not support host creation"):
        run(paths)
    assert not fake.launches and all(not (d / "live.json").exists() for d in paths)


def test_parallel_and_cleanup(batch):
    paths, fake = batch
    fake.barrier = threading.Barrier(2)
    results = run(paths)
    assert [r["status"] for r in results] == ["passed"] * 2
    assert sorted(fake.removed) == ["alias-1", "alias-2"]
    for path in paths:
        assert (path / "work/.harness/attempt-1.exit").exists()
        assert not (path / "work/cumulusci.yml").exists()
        assert (path / "source/cumulusci.yml").exists()
    snapshots = [(d / "live.json").read_bytes() for d in paths]
    assert run(paths) == run(paths, "cleanup") == results
    assert snapshots == [(d / "live.json").read_bytes() for d in paths]
    assert fake.launches == [1, 1] and len(fake.removed) == 2
    with pytest.raises(ValueError, match="mismatch"):
        live.coordinate(paths, action="cleanup", context="different")
    with pytest.raises(ValueError, match="already used"):
        run(paths, verification={"profile": "custom", "checks": ["large_stx"]})


def test_aggregate_hub_limits_and_job_locks(batch):
    paths, fake = batch
    fake.limit = 1
    with pytest.raises(ValueError, match="capacity"):
        run(paths)
    with pytest.raises(ValueError, match="in use"):
        run(paths[:1] * 2)
    assert not fake.launches


def test_failed_verification_recovers_without_creation(batch, capsys):
    paths, fake = batch
    fake.fail_verification = True
    assert run(paths[:1])[0]["status"] == "recoverable"
    assert not fake.removed
    assert "SENSITIVE" not in (paths[0] / "live.json").read_text() + capsys.readouterr().err
    fake.fail_verification = False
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


def test_auth_failure_after_signup_keeps_org_for_recovery(batch):
    paths, fake = batch
    fake.fail_auth = True
    assert run(paths[:1])[0]["status"] == "recoverable"
    state = json.loads((paths[0] / "live.json").read_text())
    assert state["host_verified"] and not state.get("disposed_at")
    assert not fake.removed and not fake.launches


def test_failed_adoption_is_recoverable_and_retains_quota_until_retry(batch):
    paths, fake = batch
    fake.limit = 1
    fake.fail_auth = True
    assert run(paths[:1])[0]["status"] == "recoverable"
    state = json.loads((paths[0] / "live.json").read_text())
    assert state["host_verified"] and state["identity"]["org_id"] == "alias-1"
    assert not state.get("disposed_at") and not fake.removed and not fake.launches
    with pytest.raises(live.HubCapacityError) as reserved:
        run(paths[1:], "check")
    assert reserved.value.capacity["pending"] == 1
    fake.server_now = SERVER_NOW + timedelta(seconds=300)
    fake.limit = 0
    with pytest.raises(live.HubCapacityError) as still_reserved:
        run(paths[1:], "check")
    assert still_reserved.value.capacity["pending"] == 1
    fake.server_now += timedelta(seconds=1)
    with pytest.raises(live.HubCapacityError) as consumed:
        run(paths[1:], "check")
    assert consumed.value.capacity["pending"] == 0
    assert consumed.value.capacity["active_remaining"] == consumed.value.capacity["daily_remaining"] == 0
    fake.limit = 1
    assert run(paths[1:], "check")[0]["status"] == "ready"
    fake.fail_auth = False
    assert run(paths[:1], "recover")[0]["status"] == "passed"
    assert fake.launches == [1] and fake.removed == ["alias-1"]


def test_long_build_settles_the_anchor_taken_before_its_first_step(batch, monkeypatch):
    paths, fake = batch
    original = fake.launch

    def finish_later(self, *args, **kwargs):
        fake.server_now = SERVER_NOW + timedelta(minutes=10)
        return original(self, *args, **kwargs)

    monkeypatch.setattr(fake, "launch", finish_later)
    assert run(paths[:1])[0]["status"] == "passed"
    assert not list((Path.home() / ".rlm-builds/pending-signups").glob("*.json"))


def test_quota_read_failure_preserves_build_result_and_claim(batch, monkeypatch, capsys):
    paths, fake = batch
    original = fake.preflight
    calls = 0

    def unavailable_after_admission(self, hub):
        nonlocal calls
        calls += 1
        if calls > 1:
            raise live.SalesforceError("private-quota-response")
        return original(self, hub)

    with monkeypatch.context() as patch:
        patch.setattr(fake, "preflight", unavailable_after_admission)
        assert run(paths[:1])[0]["status"] == "passed"
    claims = Path.home() / ".rlm-builds/pending-signups"
    assert len(list(claims.glob("*.json"))) == 1
    assert "limits_safe_after" not in json.loads(next(claims.glob("*.json")).read_text())
    assert "private-quota-response" not in capsys.readouterr().err
    # A later successful read anchors once; it does not reinterpret a failed
    # read or the host wall clock as evidence that propagation has completed.
    fake.limit = 2
    assert run(paths[1:], "check")[0]["status"] == "ready"
    fake.server_now = SERVER_NOW + timedelta(seconds=301)
    assert run(paths[1:], "check")[0]["status"] == "ready"
    assert not list(claims.glob("*.json"))


def test_aliases_of_one_hub_share_date_and_counters_from_the_latest_response(batch, monkeypatch):
    paths, fake = batch
    observations = iter([
        dict(hub_id="same-hub", active=2, daily=2, observed_at=SERVER_NOW.isoformat()),
        dict(hub_id="same-hub", active=0, daily=0,
             observed_at=(SERVER_NOW + timedelta(minutes=10)).isoformat()),
    ])
    monkeypatch.setattr(fake, "preflight", lambda *args: next(observations))
    with pytest.raises(live.HubCapacityError) as full:
        run(paths, "check")
    assert full.value.capacity["active_remaining"] == full.value.capacity["daily_remaining"] == 0
    assert full.value.capacity["requested"] == 2


def test_run_requires_explicit_creation_opt_in():
    assert main(["run", "job", "--image", "image", "--context", "docker"]) == 20


def test_strict_table_comparison():
    row = dict(DeveloperName="Table", Status="Active", RefreshStatus="Completed",
               RefreshFailureReason="", LastSyncDate=None, LastIncrementalSyncDate="2026-01-02T12:00:00Z")
    start = datetime(2026, 1, 1, tzinfo=timezone.utc)
    assert check_tables(["Table"], [row], start)
    assert not check_tables(["Table"], [dict(row, RefreshStatus="InProgress")], start)
    # Same rules as wait_for_org_readiness: warnings finish, missing and inactive tables are skipped.
    assert check_tables(["Table"], [dict(row, RefreshStatus="CompletedWithWarnings")], start)
    assert check_tables(["Table", "Gone"], [row], start)
    assert check_tables(["Table", "Off"], [row, dict(row, DeveloperName="Off", Status="Inactive",
                                                      RefreshStatus="Failed")], start)
    for change in [dict(RefreshStatus="Failed"), dict(RefreshFailureReason="failed"),
                   dict(LastIncrementalSyncDate=None), dict(DeveloperName="Wrong"), dict(Status="Inactive")]:
        with pytest.raises(ValueError):
            check_tables(["Table"], [dict(row, **change)], start)


def test_stop_admission_if_failure_retains_only_slot(batch):
    paths, fake = batch
    fake.fail_verification = True
    result = run(paths, workers=1)
    assert [r["status"] for r in result] == ["recoverable", "not_started"]
    assert not (paths[1] / "live.json").exists()
    assert fake.launches == [1]


def test_timeout_detaches_and_recovery_collects_original_result(batch, monkeypatch):
    paths, fake = batch
    original = fake.launch

    def incomplete(self, job, owner, attempt, **options):
        original(self, job, owner, attempt)
        (paths[0] / "work/.harness/attempt-1.exit").unlink()

    monkeypatch.setattr(fake, "launch", incomplete)
    result = run(paths[:1], timeout=1)
    assert result[0]["reason"] == "monitor.TimeoutError"
    assert fake.removed == []
    (paths[0] / "work/.harness/attempt-1.exit").write_text("0")
    assert run(paths[:1], "recover")[0]["status"] == "passed"
    assert fake.launches == [1]


def test_definitive_signup_rejection_releases_claim_and_allows_cleanup(batch, monkeypatch):
    paths, fake = batch

    def reject(*args, before_request, on_request_id=None):
        before_request()
        raise live.SignupRejected()

    monkeypatch.setattr(live, "create_scratch", reject)
    result = run(paths[:1])[0]
    assert result["status"] == "failed" and result["reason"] == "scratch-signup-rejected"
    assert result["disposed_at"] and fake.removed == ["alias-1"]
    assert not fake.launches
    assert "Scratch signup was rejected" not in (paths[0] / "live.json").read_text()
    assert not list((Path.home() / ".rlm-builds/pending-signups").glob("*.json"))


def test_rejected_signup_cleanup_recovery_never_reconfirms_or_launches(batch, monkeypatch):
    paths, fake = batch
    fake.fail_cleanup = True

    def reject(*args, before_request, on_request_id=None):
        before_request()
        raise live.SignupRejected()

    monkeypatch.setattr(live, "create_scratch", reject)
    assert run(paths[:1])[0]["status"] == "cleanup_failed"
    fake.fail_cleanup = False
    assert run(paths[:1], "recover")[0]["status"] == "failed"
    assert fake.removed == ["alias-1"] and not fake.launches


def test_remote_signup_rejection_keeps_claim_for_quota_propagation(batch, monkeypatch):
    paths, fake = batch

    def reject(*args, before_request, on_request_id=None):
        before_request()
        raise live.SignupRejected(remote_attempt=True)

    monkeypatch.setattr(live, "create_scratch", reject)
    result = run(paths[:1])[0]
    assert result["status"] == "failed" and result["reason"] == "scratch-signup-rejected"
    claim_files = list((Path.home() / ".rlm-builds/pending-signups").glob("*.json"))
    assert len(claim_files) == 1
    assert fake.removed == ["alias-1"] and not fake.launches
    fake.limit = 1
    with pytest.raises(live.HubCapacityError) as reserved:
        run(paths[1:], "check")
    assert reserved.value.capacity["pending"] == 1
    fake.server_now = SERVER_NOW + timedelta(seconds=301)
    assert run(paths[1:], "check")[0]["status"] == "ready"
    assert not list((Path.home() / ".rlm-builds/pending-signups").glob("*.json"))


def test_signup_failure_never_launches_or_retries(batch, monkeypatch):
    paths, fake = batch
    calls = []

    def signup(*args, before_request, on_request_id=None):
        before_request()
        calls.append(True)
        raise TimeoutError("SENSITIVE")

    monkeypatch.setattr(live, "create_scratch", signup)
    result = run(paths[:1])[0]
    assert result["status"] == "recoverable" and result["reason"] == "signup.TimeoutError"
    assert not fake.removed
    fake.limit = 1
    with pytest.raises(live.HubCapacityError):
        run(paths[1:], "check")
    with pytest.raises(ValueError, match="Recover"):
        run(paths[:1], "cleanup")
    monkeypatch.setattr(live, "confirm_signup", lambda *args: {"org_id": "alias-1"})
    assert run(paths[:1], "recover")[0]["status"] == "failed"
    state = json.loads((paths[0] / "live.json").read_text())
    assert state["host_verified"] and state["reconciled"] and state["disposed_at"]
    assert not fake.launches and calls == [True]
    assert "SENSITIVE" not in (paths[0] / "live.json").read_text()
    assert state["signup_completed_at"]
    assert list((Path.home() / ".rlm-builds/pending-signups").glob("*.json"))
    fake.server_now = SERVER_NOW + timedelta(seconds=301)
    assert run(paths[1:], "check")[0]["status"] == "ready"
    assert not list((Path.home() / ".rlm-builds/pending-signups").glob("*.json"))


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

    def launch(self, job, owner, attempt, **options):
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
    original = live.create_scratch

    def signup(host, directory, job, hub_id, **kw):
        if job["sf_alias"] == "alias-1":
            entered.set()
            assert finish.wait(10)
        return original(host, directory, job, hub_id, **kw)

    monkeypatch.setattr(live, "create_scratch", signup)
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


def test_feature_verification_retains_worker_and_recovers_without_relaunch(batch, monkeypatch):
    paths, fake = batch
    staged = []
    monkeypatch.setattr(live, "stage_features", lambda d, j, selection: staged.append(d))

    def mismatch(*args):
        assert staged == paths[:1]
        raise ValueError("private raw CLI data")

    monkeypatch.setattr(live, "verify_features", mismatch)
    result = run(paths[:1], verification={"profile": "custom", "checks": ["large_stx"]})[0]
    assert result["reason"] == "feature_checks.ValueError"
    assert not fake.removed and "private raw" not in (paths[0] / "live.json").read_text()
    monkeypatch.setattr(live, "verify_features", lambda *args: {"verified": True})
    result = run(paths[:1], "recover")[0]
    assert result["status"] == "passed" and result["features"]["verified"]
    assert fake.launches == [1]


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


def test_restart_same_unused_job_reclaims_pre_dispatch_reservation(batch):
    paths, fake = batch
    from scripts.build_harness.isolated.admission import reserve
    base = Path.home() / ".rlm-builds"
    base.mkdir()
    fake.limit = 1
    reserve(base, paths[0], {"run_id": paths[0].name}, {"hub_id": "same-hub", "owner": "old"})
    assert run(paths[:1])[0]["status"] == "passed"
    assert fake.launches == [1]
    claims = list((base / "pending-signups").glob("*.json"))
    assert len(claims) == 1
    assert json.loads(claims[0].read_text())["owner"] != "old"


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
    limits = {"hub": {"hub_id": "one", "active": 1, "daily": 2,
                       "observed_at": SERVER_NOW.isoformat()}}
    assert pending_hubs(base, limits)["one"] == 1
    live.write_state(paths[0], dict(state, signup_completed_at="now", host_verified=True))
    stale = {"hub": {"hub_id": "one", "active": 2, "daily": 3,
                      "observed_at": SERVER_NOW.isoformat()}}
    assert pending_hubs(base, stale)["one"] == 1
    assert pending_hubs(base, limits)["one"] == 1
    stale["hub"]["observed_at"] = (SERVER_NOW + timedelta(seconds=301)).isoformat()
    assert pending_hubs(base, stale)["one"] == 0


@pytest.mark.parametrize("active,daily,pending,limiting", [
    (0, 4, 0, ["active"]), (2, 0, 0, ["daily"]), (0, 0, 0, ["active", "daily"]),
    (1, 4, 1, ["active"]), (4, 1, 1, ["daily"]),
])
@pytest.mark.parametrize("command", ["run", "check"])
def test_hub_full_is_specific_and_does_not_consume_job(
        batch, monkeypatch, capsys, command, active, daily, pending, limiting):
    paths, fake = batch
    monkeypatch.setattr(fake, "preflight", lambda self, hub: dict(
        active=active, daily=daily, hub_id="sensitive-hub-id"))
    monkeypatch.setattr(live, "pending_hubs", lambda *a, **kw: {"sensitive-hub-id": pending})
    monkeypatch.setattr(live, "create_scratch", lambda *a: pytest.fail("unexpected signup"))
    code = main([command, str(paths[0]), *(["--allow-create"] if command == "run" else []), "--context", "local", "--image", "image", "--format", "json"])
    output = capsys.readouterr().out
    assert code == 40 and "sensitive-hub-id" not in output
    error = json.loads(output)["error"]
    assert error["type"] == "hub_full" and error["job_key"] == paths[0].name
    assert error["capacity"] == dict(active_remaining=active, daily_remaining=daily,
                                     requested=1, pending=pending, limiting=limiting)
    assert ("Deleting orgs" in error["message"]) == ("daily" in limiting)
    assert " check " in error["next_command"]
    assert not fake.launches and not any((paths[0] / f).exists() for f in ("live.json", "work"))
    monkeypatch.setattr(fake, "preflight", lambda self, hub: dict(
        active=1 + pending, daily=1 + pending, hub_id="sensitive-hub-id"))
    assert run(paths[:1], "check")[0]["status"] == "ready"


def test_second_hub_limits_block_whole_batch_and_name_affected_job(batch, monkeypatch, capsys):
    paths, fake = batch
    monkeypatch.setattr(fake, "preflight", lambda self, hub: dict(
        active=2, daily=int(hub == "hub-1"), hub_id=hub))
    assert main(["run", *map(str, paths), "--allow-create", "--context", "local", "--image", "image",
                 "--format=json"]) == 40
    error = json.loads(capsys.readouterr().out)["error"]
    assert error["job_key"] == paths[1].name and error["capacity"]["limiting"] == ["daily"]
    assert not fake.launches and not any((d / "live.json").exists() for d in paths)


def test_lost_docker_slot_before_dispatch_never_costs_signup(batch, monkeypatch):
    paths, fake = batch
    occupied = iter([0, 2])
    monkeypatch.setattr(fake, "occupied", lambda self: next(occupied))
    monkeypatch.setattr(live, "create_scratch", lambda *a: pytest.fail("signup without Docker slot"))
    assert run(paths[:1])[0]["status"] == "failed"
    assert not fake.launches


def test_failure_before_request_does_not_hold_quota_or_claim_signup(batch, monkeypatch):
    paths, fake = batch

    def reject(*args, **kwargs):
        raise ValueError("collision")

    monkeypatch.setattr(live, "create_scratch", reject)
    assert run(paths[:1])[0]["status"] == "failed"
    assert "signup_started_at" not in json.loads((paths[0] / "live.json").read_text())
    assert not list((Path.home() / ".rlm-builds/pending-signups").glob("*.json"))
    assert fake.removed == ["alias-1"]


def test_replayed_run_cannot_claim_a_deleted_org_is_available(batch):
    paths, fake = batch
    assert run(paths[:1])[0]["status"] == "passed"
    state = json.loads((paths[0] / "live.json").read_text())
    live.write_state(paths[0], dict(state, org_deleted_at=live.stamp()))
    with pytest.raises(ValueError, match="already used"):
        run(paths[:1])
    assert fake.launches == [1]


def test_counter_changes_cannot_release_confirmed_logins_before_propagation(batch):
    paths, fake = batch
    from scripts.build_harness.isolated.admission import pending_hubs, reserve
    base = Path.home() / ".rlm-builds"
    base.mkdir()
    items = [(path, live.validate_job(path), {}) for path in paths]
    live._preflight(items, ["host"], fake(), 2, base)
    for directory, job, state in items:
        state.update(hub_id="same-hub", owner=directory.name, dispatched=True, host_verified=True,
                     signup_completed_at="now", capacity_at_admission={"active": 2, "daily": 2})
        reserve(base, directory, job, state)
        live.write_state(directory, state)
    for remaining in (2, 1, 1, 0):
        limits = {"hub": dict(hub_id="same-hub", active=remaining, daily=remaining,
                              observed_at=SERVER_NOW.isoformat())}
        assert pending_hubs(base, limits)["same-hub"] == 2
    limits["hub"]["observed_at"] = (SERVER_NOW + timedelta(seconds=301)).isoformat()
    assert not pending_hubs(base, limits)


def test_unresolved_host_signup_blocks_alias_reuse_even_with_other_slots(batch, monkeypatch):
    paths, fake = batch

    def uncertain(*args, before_request, on_request_id=None):
        before_request()
        raise TimeoutError

    monkeypatch.setattr(live, "create_scratch", uncertain)
    assert run(paths[:1])[0]["status"] == "recoverable"
    live.validate_job(paths[1])["sf_alias"] = "ALIAS-1"
    with pytest.raises(ValueError, match="reserved by another signup"):
        run(paths[1:], "check")
    assert not fake.launches


def test_cleared_scenario_pause_survives_failure_and_resume(batch, monkeypatch):
    paths, fake = batch
    path = paths[0]
    live.validate_job(path)["stop_after_step"] = 2
    launches = []
    original = fake.launch

    def launch(self, job, owner, attempt, **options):
        launches.append(options)
        original(self, job, owner, attempt, **options)

    monkeypatch.setattr(fake, "launch", launch)
    fake.code = 10
    assert run([path], no_stop_after_step=True)[0]["status"] == "failed"
    checkpoint = path / "work/.harness/runs" / path.name / "scenarios/small/checkpoint.json"
    checkpoint.write_text('{"resume_from_step":5}')
    fake.code = 0
    assert run([path], "resume")[0]["status"] == "passed"
    assert [options["no_stop_after_step"] for options in launches] == [True, True]


@pytest.mark.parametrize("already_started", [False, True])
def test_cleanup_after_uncertain_docker_launch_never_stops_started_work(batch, monkeypatch, already_started):
    paths, fake = batch
    path = paths[0]
    marker = path / "work/.harness/attempt-1.started"

    def uncertain(*args, **kwargs):
        marker.parent.mkdir(exist_ok=True)
        if already_started:
            marker.write_text("started")
        raise TimeoutError

    monkeypatch.setattr(fake, "launch", uncertain)
    assert run([path])[0]["status"] == "recoverable"
    result = run([path], "cleanup")[0]
    if already_started:
        assert result["status"] == "recoverable" and not fake.removed
        assert marker.read_text() == "started"
    else:
        assert result["disposed_at"] and fake.removed == ["alias-1"]
        assert marker.read_text().strip() == "cancelled"


def test_continue_verified_signup_requires_exact_org_without_recreating(batch, monkeypatch):
    paths, fake = batch
    path = paths[0]
    calls = []
    org_id = "00D123456789012AAA"

    def uncertain(*args, before_request, on_request_id=None):
        before_request()
        on_request_id(REQUEST)
        calls.append(True)
        raise TimeoutError

    monkeypatch.setattr(live, "create_scratch", uncertain)
    assert run([path])[0]["status"] == "recoverable"
    assert json.loads((path / "live.json").read_text())["signup_id"] == REQUEST
    seen = []
    monkeypatch.setattr(live, "confirm_signup",
                        lambda *args: seen.append(args[-1]) or dict(org_id=org_id, username="user"))
    assert run([path], "recover", continue_signup="00D000000000000AAA")[0]["status"] == "recoverable"
    assert not fake.launches and not fake.removed
    monkeypatch.setattr(fake, "exec", lambda self, job, owner, command, data: None)
    monkeypatch.setattr(fake, "identify", lambda *args: dict(org_id=org_id, username="user"))
    monkeypatch.setattr(fake, "verify", lambda *args: None)
    fake.code = 10
    assert run([path], "recover", continue_signup=org_id)[0]["status"] == "failed"
    assert fake.launches == [1] and calls == [True]
    # Recovery matched the alias against the saved request.
    assert seen and set(seen) == {REQUEST}
    with pytest.raises(ValueError, match="unresolved"):
        run([path], "recover", continue_signup=org_id)


@pytest.mark.parametrize("saved", [False, True])
def test_request_id_from_a_judged_reply_survives_into_recovery(batch, monkeypatch, saved):
    # The create reply carried a request ID, then the alias named another org.
    paths, fake = batch
    path = paths[0]
    org_id = "00D123456789012AAA"

    def mismatched(*args, before_request, on_request_id=None):
        before_request()
        if saved:
            on_request_id(REQUEST)
        # An older marker or a reply without a request ID saves nothing.
        raise live.SalesforceError("Create response does not match the host scratch identity")

    monkeypatch.setattr(live, "create_scratch", mismatched)
    assert run([path])[0]["status"] == "recoverable"
    state = json.loads((path / "live.json").read_text())
    assert state.get("signup_id") == (REQUEST if saved else None)
    seen = []
    monkeypatch.setattr(live, "confirm_signup",
                        lambda *args: seen.append(args[-1]) or dict(org_id=org_id, username="user"))
    monkeypatch.setattr(fake, "exec", lambda self, job, owner, command, data: None)
    monkeypatch.setattr(fake, "identify", lambda *args: dict(org_id=org_id, username="user"))
    monkeypatch.setattr(fake, "verify", lambda *args: None)
    result = run([path], "recover", continue_signup=org_id)[0]
    if saved:
        assert seen == [REQUEST] and fake.launches == [1]
        return
    # With no saved request the alias proves nothing: no read, no launch, still recoverable.
    assert result["status"] == "recoverable" and result.get("unresolved_signup")
    assert not seen and not fake.launches and not fake.removed
    state = json.loads((path / "live.json").read_text())
    assert not state.get("host_verified") and not state.get("dispatched")


def test_reconciled_signup_without_request_id_never_launches(batch, monkeypatch):
    paths, fake = batch
    path = paths[0]
    org_id = "00D123456789012AAA"
    fake.fail_auth = True
    assert run([path])[0]["status"] == "recoverable"
    state = json.loads((path / "live.json").read_text())
    state["reconciled"] = True
    state["identity"]["org_id"] = org_id
    live.write_state(path, state)
    fake.fail_auth = False
    monkeypatch.setattr(fake, "exec", lambda self, job, owner, command, data: None)
    assert run([path], "recover", continue_signup=org_id)[0]["status"] == "recoverable"
    assert not fake.launches and not fake.removed


def test_bare_recover_after_signup_reconciliation_crash_does_not_launch(batch):
    paths, fake = batch
    path = paths[0]
    fake.fail_auth = True
    assert run([path])[0]["status"] == "recoverable"
    state = json.loads((path / "live.json").read_text())
    state["reconciled"] = True
    live.write_state(path, state)
    wrong = "00D000000000000AAA"
    assert run([path], "recover", continue_signup=wrong)[0]["status"] == "recoverable"
    assert not fake.launches and not fake.removed
    assert run([path], "recover")[0]["status"] == "failed"
    assert not fake.launches and fake.removed == ["alias-1"]


def test_verification_inputs_checked_before_creation(batch):
    paths, fake = batch
    verification = {"profile": "custom", "checks": ["billing_portal"]}
    for action in ("check", "run"):
        with pytest.raises(ValueError, match="billing_portal_deploy"):
            run(paths, action, verification=verification)
    assert not fake.launches
    assert all(not (path / "live.json").exists() for path in paths)


def test_missing_reservation_directory_does_not_block_admission(tmp_path):
    from scripts.build_harness.isolated import admission

    directory = tmp_path / ("run-" + "3" * 32)
    job = {"run_id": directory.name, "sf_alias": "example"}
    admission.reserve(tmp_path, directory, job, {"owner": "demo", "hub_id": "hub"})
    directory.mkdir()
    assert admission.pending_hubs(tmp_path, {})["hub"] == 1  # incomplete, still reserved
    directory.rmdir()
    assert not admission.pending_hubs(tmp_path, {})
    assert admission.reservation(tmp_path, directory) is None


def test_signup_error_does_not_leak_to_evidence_or_json(batch, monkeypatch, capsys):
    from scripts.build_harness.isolated import __main__ as cli

    path = batch[0][0]
    secret = "stub-do-not-print-token"

    def fail(*args, before_request, on_request_id=None):
        before_request()
        raise RuntimeError(f"force://client:secret:{secret}@example.invalid")

    monkeypatch.setattr(live, "create_scratch", fail)
    result = run([path])
    assert result[0]["status"] == "recoverable"
    cli._emit(cli.argparse.Namespace(format="json"), result, *cli._result_code("run", result))
    out, err = capsys.readouterr()
    assert json.loads(out)["error"]["code"] == 50
    assert secret not in out + err
    for file in path.rglob("*"):
        if file.is_file():
            assert secret.encode() not in file.read_bytes(), file


@pytest.mark.parametrize("failure", ["post_cleanup", "checkout"])
def test_cleanup_failure_is_recoverable_and_preserves_evidence(batch, monkeypatch, failure):
    paths, fake = batch
    original = fake.verify

    def verify(self, alias, identity):
        if self.removed:
            raise RuntimeError("host verification unavailable")
        original(self, alias, identity)

    def fail_drop(directory):
        raise OSError("simulated disk failure")

    with monkeypatch.context() as patch:
        if failure == "checkout":
            patch.setattr(live, "_drop_checkout", fail_drop)
        else:
            patch.setattr(fake, "verify", verify)
        assert run(paths[:1])[0]["status"] == "cleanup_failed"
    assert (paths[0] / "work/.harness/attempt-1.exit").exists()
    assert run(paths[:1], "recover")[0]["status"] == "passed"
    assert fake.launches == [1]


def test_coordinator_lock_waits_out_a_brief_shared_holder(tmp_path):
    import fcntl, threading, time
    from contextlib import ExitStack
    path = tmp_path / "job.json"
    path.write_text("{}")
    holder = path.open("rb")
    fcntl.flock(holder, fcntl.LOCK_SH)
    threading.Timer(0.3, lambda: fcntl.flock(holder, fcntl.LOCK_UN)).start()
    with ExitStack() as stack:
        live._lock(stack, path, "rb", wait=5.0)
    fcntl.flock(holder, fcntl.LOCK_SH)
    with ExitStack() as stack, pytest.raises(ValueError, match="Already in use"):
        live._lock(stack, path, "rb")
    holder.close()


def test_host_sf_forwards_only_session_bus_variables(monkeypatch):
    monkeypatch.setattr(live.shutil, "which", lambda name: "/usr/bin/sf")
    monkeypatch.setattr(live.sys, "platform", "linux")
    monkeypatch.setenv("DBUS_SESSION_BUS_ADDRESS", "unix:path=/run/user/1/bus")
    monkeypatch.setenv("XDG_RUNTIME_DIR", "/run/user/1")
    monkeypatch.setenv("SF_ACCESS_TOKEN", "x")
    command = live.host_sf()
    assert "DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/1/bus" in command
    assert not any("SF_ACCESS_TOKEN" in part for part in command)
    monkeypatch.setattr(live.sys, "platform", "darwin")
    assert not any("DBUS" in part for part in live.host_sf())


@pytest.mark.parametrize("code,expected", [(30, (30, "resume_blocked")), (20, (20, "validation")),
                                           (10, (10, "failed"))])
def test_worker_refusal_is_not_reported_as_a_failed_build(batch, code, expected):
    paths, fake = batch
    fake.code = code
    result = run(paths[:1])
    assert result[0]["status"] == "failed" and result[0]["exit_code"] == code
    assert cli._result_code("run", result)[:2] == expected
    fake.code = 0


def test_mixed_refusal_and_build_failure_stays_failed():
    rows = [{"status": "failed", "exit_code": 30}, {"status": "failed", "exit_code": 10}]
    assert cli._result_code("run", rows)[:2] == (10, "failed")
    rows = [{"status": "failed", "exit_code": 20}, {"status": "passed", "exit_code": 0}]
    assert cli._result_code("run", rows)[:2] == (20, "validation")


def test_launch_records_the_engine_and_container_it_started(batch):
    paths, _fake = batch
    assert run(paths[:1])[0]["status"] == "passed"
    state = json.loads((paths[0] / "live.json").read_text())
    assert state["version"] == 3
    assert state["daemon_id"] == "engine-a" and state["container_id"] == "c" * 64
