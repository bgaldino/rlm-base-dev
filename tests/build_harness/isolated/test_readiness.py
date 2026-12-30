"""Readiness is a separate gate from a successful harness exit."""

import json

import pytest

from scripts.build_harness.isolated import readiness


@pytest.fixture
def built(tmp_path):
    job = dict(run_id="run-" + "1" * 32, scenario_id="dev-default", org_shape="dev-r1",
               org_alias="dev", sf_alias="rlm-base__dev", days=7, effective_flags={"docgen": False})
    root = tmp_path / "work/.harness"
    path = root / "runs" / job["run_id"] / "scenarios" / job["scenario_id"]
    path.mkdir(parents=True)
    (root / "attempt-1.started").write_text("2026-01-01T01:00:00Z\n")
    (path / "scenario_manifest.json").write_text(json.dumps(job))
    (path / "step_results.jsonl").write_text(json.dumps({
        "target_name": "wait_for_org_readiness", "status": "success",
    }) + "\n")
    return job, path


class Worker:
    def __init__(self):
        self.queries = 0
        self.catalog_checked = False

    def exec(self, job, owner, command, data=None, timeout=60):
        assert owner == "owner"
        if data:
            compile(data, "<worker-readiness>", "exec")
            assert command[-1].endswith("scenario_manifest.json")
            return json.dumps({"tables": ["One"], "username": "test@example.invalid"})
        if command[0] == "sf":
            assert command[command.index("--target-org") + 1] == "rlm-base__dev"
            assert "IN ('One')" in command[command.index("-q") + 1]
            self.queries += 1
            row = dict(DeveloperName="One", Status="Active", RefreshFailureReason=None,
                       RefreshStatus="InProgress" if self.queries == 1 else "Completed",
                       LastSyncDate="2026-01-01T02:00:00Z", LastIncrementalSyncDate=None)
            return json.dumps({"result": {"records": [row]}})
        assert "check_search_index_readiness" in command[2] and "strict true" in command[2]
        assert command[-1] == job["org_alias"]
        self.catalog_checked = True
        return ""


def test_readback_waits_for_tables_then_checks_index(tmp_path, built, monkeypatch):
    job, directory = built
    with (directory / "step_results.jsonl").open("a") as log:
        log.write(json.dumps(dict(phase="stop_control", step_number=37, status="rejected",
                                  target_name="stop_request")) + "\n")
    job.update(worker_sf_alias=job["sf_alias"], sf_alias="portal-test")
    worker = Worker()
    monkeypatch.setattr(readiness.time, "sleep", lambda duration: None)
    result = readiness.read_back(worker, tmp_path, job, "owner", {"username": "test@example.invalid"})
    assert result == {"tables": 1, "index": "ready", "scratch": True}
    assert worker.catalog_checked and worker.queries == 2


@pytest.mark.parametrize("failure", ["flags", "last_step", "different_user", "symlink"])
def test_invalid_results_block_worker_cleanup(tmp_path, built, failure):
    job, scenario = built
    worker = Worker()
    if failure == "flags":
        job["effective_flags"]["docgen"] = True
    elif failure == "last_step":
        (scenario / "step_results.jsonl").write_text(json.dumps({"target_name": "deploy"}))
    elif failure == "symlink":
        path = scenario / "scenario_manifest.json"
        path.rename(tmp_path / "outside")
        path.symlink_to(tmp_path / "outside")
    with pytest.raises(ValueError):
        readiness.read_back(worker, tmp_path, job, "owner", {"username": "unrelated@example.invalid"})
    assert not worker.catalog_checked and not worker.queries
