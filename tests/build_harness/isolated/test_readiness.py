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
        "step_number": 1, "target_name": "wait_for_org_readiness", "status": "success",
    }) + "\n")
    return job, path


PLAN = {1: "wait_for_org_readiness"}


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
    result = readiness.read_back(worker, tmp_path, job, "owner", {"username": "test@example.invalid"}, PLAN)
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
        readiness.read_back(worker, tmp_path, job, "owner", {"username": "unrelated@example.invalid"}, PLAN)
    assert not worker.catalog_checked and not worker.queries


TWO_STEPS = {1: "deploy", 2: "wait_for_org_readiness"}


@pytest.mark.parametrize("rows, ok", [
    ([(1, "success"), (2, "success")], True),
    ([(1, "skipped"), (2, "failed"), (2, "success")], True),
    # Each ends on a successful readiness row, so a last-row check would pass them.
    ([(1, "success"), (1, "success"), (2, "success")], False),
    ([(2, "success")], False),
    ([(2, "success"), (1, "success"), (2, "success")], False),
])
def test_release_uses_the_receipt_step_rule(tmp_path, built, monkeypatch, rows, ok):
    """Release must reject every result sequence the separate verify command rejects."""
    job, scenario = built
    (scenario / "step_results.jsonl").write_text("".join(
        json.dumps(dict(step_number=n, target_name=TWO_STEPS[n], status=s)) + "\n" for n, s in rows))
    monkeypatch.setattr(readiness.time, "sleep", lambda duration: None)
    # No plan passed: read_back reads it from the captured source, as verify does.
    monkeypatch.setattr(readiness.spec, "step_names", lambda root: (
        TWO_STEPS if root == tmp_path / "source" else pytest.fail("wrong source")))
    worker = Worker()
    identity = {"username": "test@example.invalid"}
    if ok:
        assert readiness.read_back(worker, tmp_path, job, "owner", identity)["index"] == "ready"
    else:
        with pytest.raises(ValueError, match="out of order|Incomplete"):
            readiness.read_back(worker, tmp_path, job, "owner", identity)
        assert not worker.catalog_checked and not worker.queries
    _assert_verify_agrees(scenario, ok)


def _assert_verify_agrees(scenario, ok):
    text = (scenario / "step_results.jsonl").read_text()
    try:
        readiness.step_outcomes(text, TWO_STEPS)
    except ValueError:
        verified = False
    else:
        verified = True
    assert verified is ok


@pytest.mark.parametrize("target", ["org_binding_unconfirmed", "org_binding_mismatch"])
@pytest.mark.parametrize("resumed", [True, False])
def test_release_skips_a_refused_org_binding_row(tmp_path, built, monkeypatch, target, resumed):
    """A refused binding check records the real step under a refusal target; a resume must still release."""
    job, scenario = built
    rows = [dict(step_number=1, target_name="deploy", status="success"),
            dict(phase="org_binding", step_number=2, target_type="org", target_name=target, status="failed")]
    if resumed:
        rows.append(dict(step_number=2, target_name="wait_for_org_readiness", status="success"))
    (scenario / "step_results.jsonl").write_text("".join(json.dumps(row) + "\n" for row in rows))
    monkeypatch.setattr(readiness.time, "sleep", lambda duration: None)
    worker = Worker()
    identity = {"username": "test@example.invalid"}
    if resumed:
        assert readiness.read_back(worker, tmp_path, job, "owner", identity, TWO_STEPS)["index"] == "ready"
    else:
        with pytest.raises(ValueError, match="Incomplete"):
            readiness.read_back(worker, tmp_path, job, "owner", identity, TWO_STEPS)
        assert not worker.catalog_checked and not worker.queries
    _assert_verify_agrees(scenario, resumed)


def test_a_stamp_attempt_marker_does_not_hide_or_replace_the_steps_result():
    marker = {"phase": "stamp_attempt", "step_number": 2, "target_name": "wait_for_org_readiness", "attempt": 0}
    done = [{"phase": "prepare_step", "step_number": n, "target_name": name, "status": "success"}
            for n, name in TWO_STEPS.items()]
    text = lambda rows: "\n".join(json.dumps(row) for row in rows)
    # The marker precedes the step's own row, as the runner writes it.
    assert set(readiness.step_outcomes(text([done[0], marker, done[1]]), TWO_STEPS)) == {1, 2}
    # It never stands in for the result: a step with only its marker is incomplete.
    with pytest.raises(ValueError, match="Incomplete"):
        readiness.step_outcomes(text([done[0], marker]), TWO_STEPS)
