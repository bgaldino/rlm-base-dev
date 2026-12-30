"""Contracts shared by the isolated CLI, TUI and standalone read-back."""
import json

import pytest

from scripts.build_harness.isolated import __main__ as cli
from scripts.build_harness.isolated import core_checks, features, launcher, live, live_auth, verification


def test_profiles_freeze_checks_across_changes(tmp_path, monkeypatch):
    assert set(verification.resolve("comprehensive")["checks"]) == set(verification.CHECKS)
    path = tmp_path / "profiles.yml"
    monkeypatch.setattr(verification, "PROFILES", path)
    path.write_text("enhanced: [estimated_tax]\n")
    selected = verification.resolve()
    path.write_text("enhanced: [billing_ui]\n")
    assert verification.resolve() != selected
    assert verification.validate(selected)["checks"] == ["estimated_tax"]
    for invalid in ("{}", "enhanced: []", "enhanced: [unknown]", "enhanced: [billing_ui, billing_ui]",
                    "enhanced: [billing_ui]\ncustom: [billing_ui]", "enhanced: {command: example}"):
        path.write_text(invalid)
        with pytest.raises(ValueError):
            verification.profiles()


@pytest.mark.parametrize("action,options,profile", [
    ("check", [], None), ("check", ["--verify"], "enhanced"),
    ("run", ["--verify", "--verify-profile", "portals"], "portals"),
    ("run", ["--detach", "--verify-check", "estimated_tax", "--verify-check", "billing_ui"], "custom"),
])
def test_cli_freezes_before_dispatch(monkeypatch, action, options, profile):
    received = {}
    def dispatch(jobs, **kwargs):
        received.update(kwargs)
        assert jobs[0].name == "job"
        return [{"status": "ready"}]
    monkeypatch.setattr(live, "coordinate", dispatch)
    monkeypatch.setattr(launcher, "submit", dispatch)
    args = [action, "--context", "local", "--image", "img"]
    if action == "run":
        args.append("--allow-create")
    assert cli.main([*args, *options, "job"]) == 0
    selected = received["verification"]
    assert (selected and selected["profile"]) == profile
    if profile == "custom":
        assert selected["checks"] == ["estimated_tax", "billing_ui"]


@pytest.mark.parametrize("opts", [
    ["--verify-check", "unknown"], ["--verify-profile", "missing"],
    ["--verify-check", "billing_ui", "--verify-profile", "portals"],
])
def test_invalid_selection_rejected_before_submission(opts, monkeypatch, capsys):
    monkeypatch.setattr(launcher, "submit", lambda *a, **kw: pytest.fail("submitted"))
    assert cli.main(["run", "--allow-create", "--detach", "--context", "local", "--image", "img",
                     "--format", "json", "job", *opts]) == 20
    assert json.loads(capsys.readouterr().out)["error"]["type"] == "validation"


def test_only_selected_probes_and_receipt_binding(tmp_path, monkeypatch):
    job = {"sf_alias": "test", "effective_flags": {"large_stx": True, "tax": False, "quote_est_tax": False, "qb": True, "mfg": False, "refresh": False}}
    selection = verification.resolve(checks=["estimated_tax"])
    plan = features.stage_features(tmp_path, job, selection)
    assert not plan["records"]["checks"]
    monkeypatch.setattr(features, "_one_org", lambda *args: "test")
    objects = []
    def describe(host, args, **kwargs):
        assert args[:2] == ["sobject", "describe"]
        objects.append(args[3])
        return {"result": {"fields": [{"name": "Id"}]}}
    monkeypatch.setattr(features, "_run", describe)
    monkeypatch.setattr(core_checks, "_query", lambda *a, **kw: pytest.fail("unselected probe"))
    result = features.verify_features(tmp_path, job, [], {"org_id": "test"}, selection)
    assert objects == ["Quote", "QuoteLineItem"]
    assert list(result["features"]) == ["estimated_tax"]
    assert result["verification"] == selection
    with pytest.raises(ValueError, match="differ"):
        features.verify_features(tmp_path, job, [], {}, verification.plan("changed", ["estimated_tax"]))


@pytest.mark.parametrize("mismatch", [False, True])
def test_existing_org_verification(tmp_path, monkeypatch, capsys, mismatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    path = tmp_path / "scenario_manifest.json"
    path.write_text(json.dumps({"effective_flags": {"tax": True, "quote_est_tax": False, "qb": True, "mfg": False, "refresh": False}}))
    monkeypatch.setattr(live, "host_sf", lambda: ["sf"])
    monkeypatch.setattr(live_auth, "_display", lambda *a: dict(id="org", username="test", accessToken="sensitive-token-canary"))
    monkeypatch.setattr(features, "_one_org", lambda *a: "other" if mismatch else "org")
    monkeypatch.setattr(features, "_schema", lambda *a: set())
    args = ["verify-org", "--flags", str(path), "--target-org", "test", "--verify-check", "estimated_tax",
            "--format", "json"]
    assert cli.main(args) == (10 if mismatch else 0)
    output = capsys.readouterr().out
    assert "sensitive-token-canary" not in output
    result = json.loads(output)
    assert result["ok"] is not mismatch
    receipt, = tmp_path.rglob("features.json")
    assert str(receipt) == (result["error"]["results"] if mismatch else result["result"])["receipt"]
    assert not list(tmp_path.rglob("*-expected.json"))
    assert not list(tmp_path.rglob(".pending-*"))
    assert "sensitive-token-canary" not in receipt.read_text()
    assert json.loads(receipt.read_text())["status"] == ("failed" if mismatch else "passed")
    path.write_text("tax: 'false'")
    assert cli.main(args) == 20


def test_conditional_grant_skip_is_explicit(tmp_path, monkeypatch):
    flags = dict(tax=True, quote_est_tax=False, prm=True, prm_exp_bundle=True, tso=False,
                 qb=True, mfg=False, refresh=False)
    selection = verification.resolve(checks=["prm_partner_grants"])
    job = {"sf_alias": "test", "effective_flags": flags}
    features.stage_features(tmp_path, job, selection)
    monkeypatch.setattr(features, "_one_org", lambda *a: "test")
    receipt = features.verify_features(tmp_path, job, [], {"org_id": "test"}, selection)
    assert receipt["features"]["prm_partner_grants"]["status"] == "skipped"
    assert not (tmp_path / ".readback/grants-expected.json").exists()
    del flags["tax"]
    with pytest.raises(ValueError, match="boolean effective flags for tax"):
        features.stage_features(tmp_path, job, selection)


def test_new_check_is_discovered_and_composes_without_dispatch_changes(tmp_path, monkeypatch, capsys):
    from scripts.build_harness.isolated.check import Check
    from scripts.build_harness.tui.isolated_dashboard import _verification_details

    def expect(flags):
        assert flags == {"example_flag": True}
        return {"enabled": flags["example_flag"]}

    def observe(context, spec):
        assert context.alias == "example"
        return {"enabled": spec["enabled"], "observed": True}

    check = Check("Example marker", ("example_flag",), expect, observe)
    monkeypatch.setitem(verification.CHECKS, "example", check)
    path = tmp_path / "profiles.yml"
    path.write_text("enhanced: [estimated_tax]\nteam: [example, estimated_tax]\n")
    monkeypatch.setattr(verification, "PROFILES", path)
    plan = verification.resolve("team")
    assert "Example marker" in _verification_details(plan)
    assert cli.main(["verification-profiles", "--format", "json"]) == 0
    assert json.loads(capsys.readouterr().out)["result"]["checks"]["example"]["flags"] == ["example_flag"]
    job = dict(sf_alias="example", effective_flags=dict(example_flag=True, quote_est_tax=False, tax=True, qb=True, mfg=False, refresh=False))
    features.stage_features(tmp_path, job, plan)
    monkeypatch.setattr(features, "_one_org", lambda *a: "org")
    monkeypatch.setattr(features, "_schema", lambda *a: set())
    result = features.verify_features(tmp_path, job, [], {"org_id": "org"}, plan)
    assert result["features"]["example"]["observed"]
    assert result["features"]["estimated_tax"]["enabled"] is False
    with pytest.raises(ValueError, match="Duplicate"):
        verification._catalog({"example": check}, {"example": check})


def test_prune_verification_requires_completed_old_private_receipts(tmp_path, monkeypatch, capsys):
    import os
    import time

    monkeypatch.setenv("HOME", str(tmp_path))
    root = tmp_path / ".rlm-builds/verification"
    root.parent.mkdir(mode=0o700)
    root.mkdir(mode=0o700)
    for name in ("verify-old12345", "verify-new12345", ".pending-abcdefgh", "verify-bad12345"):
        folder = root / name
        folder.mkdir(mode=0o700, parents=True)
        receipt = folder / ".readback/features.json"
        receipt.parent.mkdir()
        receipt.write_text("{}" if "bad" in name else '{"status":"passed"}')
        if "new" not in name:
            old = time.time() - 31 * 86400
            os.utime(receipt, (old, old))
    (root / "verify-link1234").symlink_to(root / "verify-old12345")
    args = ["prune", "--verification", "--format", "json"]
    assert cli.main(args) == 0
    assert json.loads(capsys.readouterr().out)["result"]["eligible"] == ["verify-old12345"]
    assert (root / "verify-old12345").exists()
    assert cli.main([*args, "--apply"]) == 0
    assert json.loads(capsys.readouterr().out)["result"]["removed"] == ["verify-old12345"]
    assert len(list(root.iterdir())) == 4
    assert cli.main([*args, "--force"]) == 20
    assert cli.main([*args, "--older-than-days", "0"]) == 20


@pytest.mark.parametrize("extra,enabled", [(dict(qb=True, mfg=False, refresh=False), True),
                                           (dict(qb=False, mfg=True, refresh=False), True),
                                           (dict(qb=False, mfg=False, refresh=False), False),
                                           (dict(qb=True, mfg=False, refresh=True), False)])
def test_estimated_tax_follows_the_tax_policy_gate(extra, enabled):
    from scripts.build_harness.isolated.core_checks import CHECKS
    check = CHECKS["estimated_tax"]
    flags = dict(quote_est_tax=True, tax=True, **extra)
    spec = check.expect({name: flags[name] for name in check.flags})
    assert spec["enabled"] is enabled
    assert bool(spec["gate_reason"]) is (not enabled)
    partner = CHECKS["prm_partner_grants"].expect(
        dict(flags, prm=True, prm_exp_bundle=True, tso=True))
    assert partner["enabled"] is enabled
