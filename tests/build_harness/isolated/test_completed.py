"""Completed job checks must not trust a successful worker exit or a reused alias."""
import hashlib
import json
from types import SimpleNamespace

import pytest

from scripts.build_harness.isolated import completed, live, live_auth, spec
from scripts.build_harness.isolated.__main__ import main


@pytest.fixture
def released(tmp_path, monkeypatch):
    root = tmp_path / ("run-" + "a" * 32)
    root.mkdir(mode=0o700)
    org_id = "00D123456789012AAA"
    hub_id = "00D987654321098AAA"
    username = "scratch@example.invalid"
    job = dict(run_id=root.name, scenario_id="tiny", days=1, org_shape="ent", org_alias="cci",
               sf_alias="demo", dev_hub="hub", effective_flags={"test": True})
    raw = json.dumps(job)
    (root / "job.json").write_text(raw)
    identity = dict(org_id=org_id, username=username, expiration="2027-01-01")
    state = dict(run_id=root.name, job_digest=hashlib.sha256(raw.encode()).hexdigest(),
                 host_alias="demo", status="passed", host_verified=True, verified=True,
                 host_create=True, exit_code=0, disposed_at="now", hub_id=hub_id,
                 identity=identity, readiness=dict(index="ready", scratch=True))
    live.write_state(root, state)
    evidence = root / "work/.harness/runs" / root.name / "scenarios/tiny"
    evidence.mkdir(parents=True)
    (evidence / "scenario_manifest.json").write_text(raw)
    steps = evidence / "step_results.jsonl"
    steps.write_text(json.dumps(dict(step_number=1, target_name="final", status="success")) + "\n")
    monkeypatch.setattr(spec, "validate_job", lambda p: job)
    monkeypatch.setattr(spec, "step_names", lambda p: {1: "final"})
    monkeypatch.setattr(live, "host_sf", lambda: ["host"])
    monkeypatch.setattr(live_auth, "_one_org", lambda host, alias: hub_id if alias == "hub" else org_id)
    monkeypatch.setattr(live_auth.Salesforce, "verify", lambda self, alias, identity: None)
    record = dict(ScratchOrg=org_id[:15], SignupUsername=username, DurationDays=1,
                  ExpirationDate=identity["expiration"], Status="Active")
    monkeypatch.setattr(live_auth, "_scratch_record", lambda *args: record)
    calls = []

    def run(host, args, **kw):
        calls.append(args)
        record["Status"] = "Deleted"
        return {"status": 0}

    monkeypatch.setattr(live_auth, "_run", run)
    return SimpleNamespace(root=root, state=state, record=record, calls=calls, steps=steps)


def test_preview_then_target_verified_username_and_read_back_once(released):
    r = released
    assert completed.delete_org(r.root)["status"] == "would_delete"
    assert not r.calls
    assert completed.delete_org(r.root, "demo")["status"] == "deleted"
    assert completed.delete_org(r.root, "demo")["status"] == "deleted"
    assert len(r.calls) == 1 and r.calls[0][4] == r.record["SignupUsername"]
    assert json.loads((r.root / "live.json").read_text())["org_deleted_at"]


@pytest.mark.parametrize("patch", [
    dict(disposed_at=None), dict(retained=True), dict(host_verified=False), dict(host_create=False),
    dict(reconciled=True), dict(job_digest="edited"), dict(host_alias="another"), dict(status="running"),
])
def test_refuse_unverified_or_active_org(released, patch):
    live.write_state(released.root, dict(released.state, **patch))
    with pytest.raises(ValueError):
        completed.delete_org(released.root, "demo")
    assert not released.calls


def test_mismatched_registration_or_confirmation_never_deletes(released):
    with pytest.raises(ValueError):
        completed.delete_org(released.root, "other")
    released.record.update(ScratchOrg="00D000000000000")
    with pytest.raises(ValueError):
        completed.delete_org(released.root, "demo")
    assert not released.calls


def test_success_response_is_insufficient_without_hub_readback(released, monkeypatch):
    monkeypatch.setattr(live_auth, "_run", lambda *args, **kw: {"status": 0})
    monkeypatch.setattr(completed.time, "sleep", lambda _: None)
    with pytest.raises(ValueError, match="unconfirmed"):
        completed.delete_org(released.root, "demo")
    assert "org_deleted_at" not in json.loads((released.root / "live.json").read_text())


def test_verify_checks_executed_flags_steps_and_host_status(released, capsys, monkeypatch):
    args = ["verify", str(released.root), "--format", "json"]
    assert main(args) == 0
    assert json.loads(capsys.readouterr().out)["result"][0]["feature_checks"] == "not_requested"
    released.steps.write_text("")
    assert main(args) == 10
    assert json.loads(capsys.readouterr().out)["error"]["job_key"] == released.root.name
    assert not released.calls


def test_username_lookup_must_name_the_verified_org(released, monkeypatch):
    org_id = released.state["identity"]["org_id"]
    monkeypatch.setattr(live_auth, "_one_org", lambda host, alias: (
        released.state["hub_id"] if alias == "hub" else "00D000000000000AAA" if alias == released.record["SignupUsername"] else org_id))
    with pytest.raises(ValueError, match="username no longer matches"):
        completed.delete_org(released.root, "demo")
    with pytest.raises(ValueError, match="username no longer matches"):
        completed.delete_org(released.root)
    assert not released.calls


@pytest.mark.parametrize("rows, ok", [
    ([(1, "success"), (2, "success")], True),
    ([(1, "success"), (2, "failed"), (2, "success")], True),
    ([(1, "skipped"), (2, "success")], True),
    ([(1, "success"), (1, "success"), (2, "success")], False),
    ([(2, "success"), (1, "success")], False),
    ([(1, "failed"), (2, "success")], False),
    ([(1, "success"), (2, "success"), (2, "failed")], False),
    ([(1, "success"), (2, "skipped")], False),
    ([(1, "success"), (2, "running")], False),
])
def test_receipt_requires_each_step_once_in_order(released, monkeypatch, capsys, rows, ok):
    names = {1: "first", 2: "final"}
    monkeypatch.setattr(spec, "step_names", lambda p: names)
    released.steps.write_text("".join(
        json.dumps(dict(step_number=n, target_name=names[n], status=s)) + "\n" for n, s in rows))
    assert main(["verify", str(released.root), "--format", "json"]) == (0 if ok else 10)
    capsys.readouterr()


@pytest.mark.parametrize("target", ["org_binding_unconfirmed", "org_binding_mismatch"])
@pytest.mark.parametrize("resumed, ok", [(True, True), (False, False)])
def test_refused_org_binding_row_does_not_block_a_resumed_receipt(
        released, monkeypatch, capsys, target, resumed, ok):
    """A step refused before it ran is recorded under a refusal target; its own row must still follow."""
    names = {1: "first", 2: "final"}
    monkeypatch.setattr(spec, "step_names", lambda p: names)
    rows = [dict(step_number=1, target_name="first", status="success"),
            dict(phase="org_binding", step_number=2, target_type="org", target_name=target, status="failed")]
    if resumed:
        rows.append(dict(step_number=2, target_name="final", status="success"))
    released.steps.write_text("".join(json.dumps(row) + "\n" for row in rows))
    assert main(["verify", str(released.root), "--format", "json"]) == (0 if ok else 10)
    capsys.readouterr()
