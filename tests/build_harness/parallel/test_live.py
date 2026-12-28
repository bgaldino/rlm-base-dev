"""Exercise admission, concurrency, interrupted handoffs and ownership without Salesforce."""

from datetime import datetime, timezone
import json
from pathlib import Path
import threading

import pytest

from scripts.build_harness.parallel import live
from scripts.build_harness.parallel.readiness import check_tables
from scripts.build_harness.parallel.__main__ import main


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
                          scenario_id="small", days=7, effective_flags={}, org_shape="dev")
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
            pass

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
