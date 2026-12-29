import json
from datetime import datetime, timezone

from scripts.build_harness.isolated import rejection


def _fixture(tmp_path):
    run_id, scenario = "run-" + "a" * 32, "unit"
    base = tmp_path / "work/.harness/runs" / run_id / "scenarios" / scenario
    base.mkdir(parents=True)
    rows = [{"step_number": 0, "status": "success", "phase": "preflight"},
            {"step_number": 0, "status": "success", "phase": "org_create"},
            {"step_number": 0, "target_name": "org_info", "status": "failed", "phase": "org_materialize"}]
    (base / "step_results.jsonl").write_text("\n".join(json.dumps(row) for row in rows) + "\n")
    (base / "scenario.log").write_text('{"commandName": "OrgCreateScratch", "code": "INVALID_SIGNUP_OPTION", "cause": "The provided Instance USA1016 doesn\'t exist or is unreachable."}\n')
    job = {"run_id": run_id, "scenario_id": scenario, "sf_alias": "worker__scratch", "dev_hub": "hub"}
    state = {"attempt": 1, "status": "verifying", "exit_code": 10, "dispatched": True,
             "hub_id": "00D000000000001", "launch_time": datetime.now(timezone.utc).isoformat()}
    return job, state


def _responses(monkeypatch, *, hub_rows=None, worker_rows=None):
    def fake(prefix, args, **kwargs):
        if "org" in args and "display" in args:
            return None
        if "org" in args and "list" in args:
            return worker_rows if worker_rows is not None else [{"alias": "build-hub", "orgId": "00D000000000001", "username": "hub-user"}]
        if "alias" in args and "list" in args:
            return [{"alias": "build-hub", "value": "hub-user"}]
    monkeypatch.setattr(rejection, "_one_org", lambda host, hub: "00D000000000001")
    monkeypatch.setattr(rejection, "_query", lambda *a, **kw: hub_rows or [])
    monkeypatch.setattr(rejection, "_run", lambda *a, **kw: {"result": fake(*a, **kw)})


def test_confirmed_rejection_requires_all_independent_evidence(tmp_path, monkeypatch):
    job, state = _fixture(tmp_path)
    _responses(monkeypatch)
    assert rejection.confirmed_rejection(tmp_path, job, state, ["sf"], ["sf-worker"]) == "scratch-signup-rejected"


def test_signup_anywhere_in_skew_window_blocks_rejection(tmp_path, monkeypatch):
    job, state = _fixture(tmp_path)
    _responses(monkeypatch, hub_rows=[{"Id": "a"}])
    assert rejection.confirmed_rejection(tmp_path, job, state, ["sf"], ["sf-worker"]) is None


def test_worker_login_blocks_rejection(tmp_path, monkeypatch):
    job, state = _fixture(tmp_path)
    _responses(monkeypatch, worker_rows=[{"alias": "worker__scratch"}])
    assert rejection.confirmed_rejection(tmp_path, job, state, ["sf"], ["sf-worker"]) is None


def test_non_hub_worker_login_and_mixed_hub_result_fail_closed(tmp_path, monkeypatch):
    job, state = _fixture(tmp_path)
    _responses(monkeypatch, worker_rows=[{"alias": "build-hub", "orgId": "00D000000000002", "username": "hub-user"}])
    assert rejection.confirmed_rejection(tmp_path, job, state, ["sf"], ["sf-worker"]) is None
    _responses(monkeypatch, hub_rows=[{"Id": "unrelated-signup"}])
    assert rejection.confirmed_rejection(tmp_path, job, state, ["sf"], ["sf-worker"]) is None


def test_invalid_field_exact_signal(tmp_path, monkeypatch):
    job, state = _fixture(tmp_path)
    _responses(monkeypatch)
    base = tmp_path / "work/.harness/runs" / job["run_id"] / "scenarios" / job["scenario_id"]
    (base / "scenario.log").write_text('{"commandName": "OrgCreateScratch", "code": "INVALID_FIELD", "cause": "No such column \'Instance\' on sobject of type ScratchOrgInfo"}\n')
    assert rejection.confirmed_rejection(tmp_path, job, state, ["sf"], ["sf-worker"]) == "scratch-signup-rejected"


def test_malformed_or_symlinked_evidence_fails_closed(tmp_path, monkeypatch):
    job, state = _fixture(tmp_path)
    _responses(monkeypatch)
    base = tmp_path / "work/.harness/runs" / job["run_id"] / "scenarios" / job["scenario_id"]
    (base / "step_results.jsonl").write_text("{bad json}\n")
    assert rejection.confirmed_rejection(tmp_path, job, state, ["sf"], ["sf-worker"]) is None
    (base / "step_results.jsonl").unlink()
    elsewhere = tmp_path / "outside.jsonl"
    elsewhere.write_text("{}\n")
    (base / "step_results.jsonl").symlink_to(elsewhere)
    assert rejection.confirmed_rejection(tmp_path, job, state, ["sf"], ["sf-worker"]) is None


def test_non_first_step_or_unrecognized_error_is_ambiguous(tmp_path, monkeypatch):
    job, state = _fixture(tmp_path)
    _responses(monkeypatch)
    base = tmp_path / "work/.harness/runs" / job["run_id"] / "scenarios" / job["scenario_id"]
    (base / "scenario.log").write_text("INVALID_FIELD\n")
    assert rejection.confirmed_rejection(tmp_path, job, state, ["sf"], ["sf-worker"]) is None
    (base / "scenario.log").write_text('{"code": "INVALID_FIELD", "cause": "No such column Instance"}\n')
    (base / "step_results.jsonl").write_text(json.dumps({"status": "success", "phase": "org_materialize"}) + "\n")
    assert rejection.confirmed_rejection(tmp_path, job, state, ["sf"], ["sf-worker"]) is None


def test_uncertain_state_fails_closed(tmp_path, monkeypatch):
    job, state = _fixture(tmp_path)
    state["import_started"] = True
    _responses(monkeypatch)
    assert rejection.confirmed_rejection(tmp_path, job, state, ["sf"], ["sf-worker"]) is None
