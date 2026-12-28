"""Exercise the same synthetic identity contract in both directions."""

import json
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from scripts.build_harness.parallel import _fake_sf, auth
from scripts.build_harness.parallel.__main__ import main


@pytest.fixture
def inputs(tmp_path):
    job = {
        "run_id": "run-" + "a" * 32, "org_alias": "ent-aaa", "sf_alias": "rlm-base__ent-aaa",
        "dev_hub": "offline", "org_shape": "ent", "days": 7, "effective_flags": {},
    }
    cci = {"flows": {"prepare_rlm_org": {"steps": {
        1: {"flow": "prepare_core"},
    }}, "prepare_core": {"steps": {
        1: {"task": "fix_scratch_org_identity", "when": "org_config.scratch"},
        2: {"task": "set_scratch_org_password", "when": "org_config.scratch"},
    }}}}
    auth._init_registry(tmp_path / "host", auth._hub_id(job["dev_hub"]))
    return tmp_path, job, cci


@pytest.mark.parametrize("mode", auth.MODES)
@pytest.mark.parametrize("fault", ["none", "interrupted"])
def test_disposable_worker_and_renewed_host_session(inputs, mode, fault, monkeypatch):
    trial = auth.Trial(*inputs, mode, fault)
    original = auth.subprocess.run
    monkeypatch.setenv("FAKE_HOST_AUTH", "secret-sentinel")

    def safe_run(command, **options):
        assert command[:3] == [sys.executable, "-I", str(Path(_fake_sf.__file__).resolve())]
        assert "FAKE_HOST_AUTH" not in options["env"]
        assert "force://" not in " ".join(command)
        return original(command, **options)

    monkeypatch.setattr(auth.subprocess, "run", safe_run)
    assert _fake_sf.read(trial.worker)["authorized_hubs"] == ([trial.hub] if mode == "worker" else [])
    result = trial.run()
    assert result["status"] == "passed" and result["live_verified"] is False
    assert result["create_count"] == result["import_count"] == 1
    assert not trial.worker.exists()
    assert result["events"][-2:] == ["worker-disposed", "renewed-after-disposal"]
    if fault == "interrupted":
        assert "reconciled-existing-login" in result["events"]
    events = result["events"]
    assert (events.index("destination-checked") < events.index("step-one-eligible")) == (mode == "host")
    host = _fake_sf.read(trial.host)
    assert host["defaults"] == trial.defaults
    assert host["aliases"][trial.host_alias]["id"] == result["org_id"]
    assert host["aliases"][trial.host_alias]["session"] == 2
    with pytest.raises(ValueError, match="already finished"):
        trial.run()
    assert result["create_count"] == 1


@pytest.mark.parametrize("mode", auth.MODES)
@pytest.mark.parametrize("fault,reason", [
    ("alias-conflict", "alias-conflict"), ("unauthorized-hub", "unauthorized-hub"),
    ("missing-export", "missing-export"), ("wrong-hub", "hub-record-mismatch"),
    ("wrong-org", "identity-mismatch"), ("not-scratch", "scratch-gate-failed"),
    ("failed-refresh", "query-failed"), ("changed-default", "defaults-changed"),
])
def test_failures_preserve_recoverable_fixture(inputs, mode, fault, reason):
    trial = auth.Trial(*inputs, mode, fault)
    result = trial.run()
    assert result["status"] == "failed" and result["reason"] == reason
    assert result["worker_preserved"] and trial.worker.exists()
    assert result["create_count"] == (0 if fault in ("alias-conflict", "unauthorized-hub") else 1)
    if fault in ("alias-conflict", "unauthorized-hub", "wrong-hub", "missing-export"):
        assert result["import_count"] == 0
    if fault == "not-scratch" or (mode == "host" and fault == "wrong-org"):
        assert "step-one-eligible" not in result["events"]
    if fault == "alias-conflict":
        assert _fake_sf.read(trial.host)["aliases"][trial.host_alias.upper()] == {"id": "other"}


def test_two_worker_imports_share_one_host_without_lost_updates(inputs):
    root, job, cci = inputs
    other = dict(job, run_id="run-" + "b" * 32, sf_alias="rlm-base__ent-bbb", org_alias="ent-bbb")
    trials = [auth.Trial(root, spec, cci, "worker") for spec in (job, other)]
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda t: t.run(), trials))
    assert all(r["status"] == "passed" for r in results)
    saved = _fake_sf.read(root / "host")["aliases"]
    assert {key: entry["id"] for key, entry in saved.items()} == {
        t.host_alias: t.identity for t in trials
    }


@pytest.mark.parametrize("fault,exit_code", [("interrupted", 0), ("missing-export", 1)])
def test_rehearsal_cli_has_no_live_switch_or_persisted_secrets(inputs, monkeypatch, capsys, fault, exit_code):
    root, job, cci = inputs
    monkeypatch.setattr(auth, "validate_job", lambda directory: job)
    monkeypatch.setattr(auth, "load_cci", lambda path: cci)
    assert main(["auth-smoke", str(root), "--fault", fault]) == exit_code
    output = capsys.readouterr()
    report = json.loads(output.out)
    lab = root / report["directory"]
    assert json.loads((lab / "report.json").read_text()) == report
    assert len({r["org_id"] for r in report["trials"]}) == 2
    assert len({r["host_alias"] for r in report["trials"]}) == 2
    assert len({r["hub_id"] for r in report["trials"]}) == 1
    persisted = output.out + output.err + "".join(p.read_text() for p in lab.rglob("*") if p.is_file())
    for secret in ("force://", "sfdxAuthUrl", "frontdoor.jsp", "fixture-only", "fixture-00D"):
        assert secret not in persisted
    with pytest.raises(SystemExit):
        main(["auth-smoke", str(root), "--live"])


def test_pending_worker_reserves_host_alias_before_second_creation(inputs):
    root, job, cci = inputs
    first = auth.Trial(root, job, cci, "worker")
    first._provision()
    # A second run identifier with the same short alias suffix.
    second_job = dict(job, run_id="run-" + "c" * 20 + job["run_id"][-12:])
    other = auth.Trial(root, second_job, cci, "worker")
    result = other.run()
    assert result["reason"] == "alias-conflict"
    assert result["create_count"] == 0
    assert first.worker.exists()


def test_other_hub_is_not_a_fallback(inputs):
    root, job, cci = inputs
    trial = auth.Trial(root, dict(job, dev_hub="other"), cci, "host")
    result = trial.run()
    assert result["reason"] == "unauthorized-hub"
    assert result["create_count"] == 0
