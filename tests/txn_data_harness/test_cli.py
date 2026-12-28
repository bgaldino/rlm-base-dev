"""Tests for the composable Transaction Data Harness CLI."""

from __future__ import annotations

import json

import pytest

from scripts.txn_data_harness import cli
from scripts.txn_data_harness.manifests import write_manifest
from scripts.txn_data_harness.models import Manifest


GENERATE_OPTIONS = {  # every option of the generator, each away from its default
    "--api-version": "67.0", "--transport": "cli", "--config": "config.yaml", "--count": "7",
    "--target-stage": "order_draft", "--account": "A b", "--product": "P-1", "--with-opportunity": None,
    "--opportunity-stage": "Won", "--concurrency": "9", "--poll-timeout": "11", "--max-retries": "0",
    "--no-probe": None, "--keep-probes": None, "--verbose": None,
}


@pytest.mark.parametrize("command, dry_run", [
    (["plan"], True), (["run"], False), (["run", "--dry-run"], True)])
def test_plan_and_run_hand_every_option_to_the_generator(monkeypatch, command, dry_run) -> None:
    calls = []
    monkeypatch.setattr("scripts.txn_data_harness.cli.generate.main", lambda args: calls.append(args) or 0)
    given = [part for name, value in GENERATE_OPTIONS.items()
             for part in ([name] if value is None else [name, value])]

    assert cli.main([*command, "--target-org", "sf-alias"]) == 0
    assert cli.main([*command, "--target-org", "sf-alias", *given]) == 0
    assert cli.main([*command, "--target-org=sf-alias", "--account=-x"]) == 0

    plain, full, dashed = map(vars, calls)
    assert plain["target_org"] == full["target_org"] == "sf-alias"
    assert plain["dry_run"] is full["dry_run"] is dry_run
    for name, value in GENERATE_OPTIONS.items():
        key = name[2:].replace("-", "_")
        assert str(full[key]) == (value or ("1" if key == "verbose" else "True")), name
        assert full[key] != plain[key], name
    assert set(full) == {n[2:].replace("-", "_") for n in GENERATE_OPTIONS} | {
        "command", "func", "target_org", "dry_run", "_target_org_given"}
    assert dashed["account"] == "-x"  # a value that starts with a dash gets through


def test_inspect_manifest_path_prints_summary(tmp_path, capsys) -> None:
    path = write_manifest(
        Manifest(run_id="DEMO-1", account_name="Infinitech", reached_stage="quote_placed"),
        manifest_dir=tmp_path,
    )

    exit_code = cli.main(["inspect", "--manifest", str(path), "--json"])

    assert exit_code == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["run_id"] == "DEMO-1"
    assert payload["account"] == "Infinitech"
    assert payload["reached_stage"] == "quote_placed"


def test_inspect_latest_uses_newest_manifest(tmp_path, monkeypatch, capsys) -> None:
    old = write_manifest(Manifest(run_id="DEMO-OLD"), manifest_dir=tmp_path)
    new = write_manifest(Manifest(run_id="DEMO-NEW"), manifest_dir=tmp_path)
    monkeypatch.setattr("scripts.txn_data_harness.cli.list_manifests", lambda: [new, old])

    exit_code = cli.main(["inspect", "--latest", "--json"])

    assert exit_code == 0
    assert json.loads(capsys.readouterr().out)["run_id"] == "DEMO-NEW"


def test_inspect_default_prints_human_summary(tmp_path, capsys) -> None:
    path = write_manifest(
        Manifest(run_id="DEMO-1", account_name="Infinitech", reached_stage="quote_placed"),
        manifest_dir=tmp_path,
    )

    exit_code = cli.main(["inspect", "--manifest", str(path)])

    assert exit_code == 0
    out = capsys.readouterr().out
    assert "Run: DEMO-1" in out
    assert "Reached stage: quote_placed" in out


def test_inspect_default_surfaces_order_link_warning(tmp_path, capsys) -> None:
    path = write_manifest(
        Manifest(
            run_id="DEMO-1",
            account_name="Infinitech",
            reached_stage="invoice_posted",
            invoice_order_link_status="failed",
            invoice_order_link_error="[post] request timed out",
        ),
        manifest_dir=tmp_path,
    )

    exit_code = cli.main(["inspect", "--manifest", str(path)])

    assert exit_code == 0
    out = capsys.readouterr().out
    assert "Invoice order link: failed" in out
    assert "request timed out" in out


def test_step_reports_missing_account_without_org_calls(tmp_path, monkeypatch, capsys) -> None:
    path = write_manifest(Manifest(run_id="DEMO-1", reached_stage="quote_placed"), manifest_dir=tmp_path)
    monkeypatch.setattr(
        "scripts.txn_data_harness.cli.SfRestClient.from_alias",
        lambda *_args, **_kwargs: object(),
    )

    exit_code = cli.main([
        "step",
        "--target-org", "sf-alias",
        "--manifest", str(path),
        "--to-stage", "order_draft",
    ])

    assert exit_code == 1
    assert "requires --account" in capsys.readouterr().err


@pytest.mark.parametrize("flag", ["--count", "--concurrency", "--max-retries", "--target-stage"])
def test_step_rejects_run_only_flags(flag) -> None:
    argv = [
        "step",
        "--target-org", "sf-alias",
        "--manifest", "DEMO-1",
        "--to-stage", "invoice_posted",
        flag, "1",
    ]

    with pytest.raises(SystemExit) as exc:
        cli.parse_args(argv)

    assert exc.value.code == 2


def _rate_stubs(monkeypatch, problems):
    """Stub the org check and `sf apex run` for `cli rate`; returns what each was called with."""
    seen = {"checks": [], "apex": []}

    def check(org, flow):
        seen["checks"].append((org, flow))
        return list(problems)

    def run(command, **kwargs):
        seen["apex"].append(command)
        return type("Proc", (), {"returncode": 0, "stdout": "started\n", "stderr": ""})()

    monkeypatch.setattr(cli, "usage_tools_problems", check)
    monkeypatch.setattr(cli.subprocess, "run", run)
    return seen


def test_rate_checks_the_org_then_starts_the_flow(monkeypatch, capsys) -> None:
    seen = _rate_stubs(monkeypatch, [])

    exit_code = cli.main(["rate", "--target-org", "sf-alias"])

    assert exit_code == 0
    assert seen["checks"] == [("sf-alias", "RLM_OrchestrateUsageManagement")]
    assert len(seen["apex"]) == 1 and seen["apex"][0][:3] == ["sf", "apex", "run"]


def test_rate_checks_for_the_flow_it_was_given(monkeypatch) -> None:
    seen = _rate_stubs(monkeypatch, [])

    assert cli.main(["rate", "--target-org", "sf-alias", "--flow-name", "My_Flow"]) == 0
    assert seen["checks"] == [("sf-alias", "My_Flow")]


def test_rate_stops_before_any_apex_when_the_org_lacks_what_it_calls(monkeypatch, capsys) -> None:
    seen = _rate_stubs(monkeypatch, ["this org has no Apex class X, which this command calls."])

    exit_code = cli.main(["rate", "--target-org", "sf-alias"])

    captured = capsys.readouterr()
    assert exit_code == 1
    assert seen["apex"] == []
    assert "ERROR: rate: this org has no Apex class X" in captured.err
    assert "Nothing was started." in captured.err
    assert "Kicking off" not in captured.out


def test_rate_carries_on_when_the_org_could_not_be_read(monkeypatch, capsys) -> None:
    commands = []

    def run(command, **kwargs):
        commands.append(command[:3])
        failed = command[:3] == ["sf", "data", "query"]
        return type("Proc", (), {
            "returncode": 1 if failed else 0,
            "stdout": json.dumps({"status": 1, "message": "no auth"}) if failed else "started\n",
            "stderr": "",
        })()

    monkeypatch.setattr(cli.subprocess, "run", run)

    exit_code = cli.main(["rate", "--target-org", "sf-alias"])

    captured = capsys.readouterr()
    assert exit_code == 0
    assert commands == [["sf", "data", "query"], ["sf", "data", "query"], ["sf", "apex", "run"]]
    assert captured.err.count("could not check") == 2 and "no auth" in captured.err
    assert "Nothing was started." not in captured.err


def test_rate_stops_on_what_the_real_check_does_not_find(monkeypatch, capsys) -> None:
    commands = []

    def run(command, **kwargs):
        commands.append(command[:3])
        return type("Proc", (), {
            "returncode": 0,
            "stdout": json.dumps({"status": 0, "result": {"records": [], "totalSize": 0}}),
            "stderr": "",
        })()

    monkeypatch.setattr(cli.subprocess, "run", run)

    exit_code = cli.main(["rate", "--target-org", "sf-alias"])

    captured = capsys.readouterr()
    assert exit_code == 1
    assert commands == [["sf", "data", "query"], ["sf", "data", "query"]]
    assert "ERROR: rate: no Apex class RLM_UsageOrchestrationController was found" in captured.err
    assert "ERROR: rate: no flow RLM_OrchestrateUsageManagement was found" in captured.err
    assert "Nothing was started." in captured.err
    assert "Kicking off" not in captured.out


def test_rate_refuses_a_bad_flow_name_before_it_reads_the_org(monkeypatch, capsys) -> None:
    seen = _rate_stubs(monkeypatch, [])

    assert cli.main(["rate", "--target-org", "sf-alias", "--flow-name", "bad name"]) == 2
    assert seen["checks"] == [] and seen["apex"] == []
