"""What every command does with its options: the org, old names, --dry-run and the exit codes.

Each start is a real process. The only program it finds is a stand-in ``sf`` that records its
calls and answers as if nobody were signed in, so no test reaches an org.
"""

from __future__ import annotations

import errno
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

import txn_harness as cli
from txn_data_harness.manifests import write_manifest
from txn_data_harness.models import Manifest

REPO = Path(__file__).resolve().parents[2]
INVOICE = ["--invoice", "3tt000000000001"]
# Each command that takes an org, with what else it has to be given. RUN is a run file.
COMMANDS = {
    "plan": [], "run": [], "rate": [], "quote-to-cash": [],
    "step": ["--manifest", "RUN", "--to-stage", "order_draft"],
    "unapply": ["--manifest", "RUN"],
    "verify": ["--invoice-ids", INVOICE[1]],
    "apply-rules": ["--account", "Acme"],
    "credit-memo": [*INVOICE, "--amount", "25"],
    "write-off": INVOICE,
    "refund": ["--payment", "0aQ000000000001"],
    "invoice-run": ["--account", "Acme"],
    "payment-schedule": INVOICE,
}
NO_ORG = {"inspect": ["--latest"], "report": ["DEMO-1"], "prune": ["--older-than", "7d"]}
SF = """#!/bin/sh
echo "$@" >> "$SF_CALLS"
echo '{"status": 1, "name": "NamedOrgNotFoundError", "message": "No authorization information found for x."}'
exit 1
"""


@pytest.fixture
def start(tmp_path):
    """Start the harness in an empty folder: ``start(*arguments, sf=True, without=())``.

    With ``old="cli"`` or ``old="generate"``: the command as it was before the move, from the clone's root."""
    programs, work, calls = tmp_path / "bin", tmp_path / "work", tmp_path / "calls"
    for folder in (programs, work, tmp_path / "blocked"):
        folder.mkdir()
    (programs / "sf").write_text(SF)
    (programs / "sf").chmod(0o755)
    run_file = write_manifest(Manifest(run_id="DEMO-1", account_name="Acme", reached_stage="payment_applied",
                                       payment_application_ids=["0b1"]), manifest_dir=tmp_path)
    draft = write_manifest(Manifest(run_id="DEMO-2", account_name="Acme", reached_stage="quote_placed"),
                           manifest_dir=tmp_path)

    def go(*arguments, sf=True, without=(), old=None):
        calls.write_text("")
        code = "import sys, runpy\n"
        if without:  # the package is not installed
            code += ("class Gone:\n    def find_spec(self, name, path=None, target=None):\n"
                     f"        if name in {tuple(without)!r}: raise ModuleNotFoundError(name)\n"
                     "import importlib.util as u; real = u.find_spec\n"
                     f"u.find_spec = lambda name, *a: None if name in {tuple(without)!r} else real(name, *a)\n"
                     "sys.meta_path.insert(0, Gone())\n")
        code += f"sys.argv[0] = {cli.__file__!r}; runpy.run_path({cli.__file__!r}, run_name='__main__')"
        file = str(draft if "step" in arguments else run_file)
        done = subprocess.run(
            [sys.executable, *(["-m", f"scripts.txn_data_harness.{old}"] if old else ["-c", code]),
             *[file if a == "RUN" else a for a in arguments]],
            cwd=REPO if old else work, capture_output=True, text=True, timeout=60,
            env={"PATH": str(programs if sf else tmp_path / "blocked"), "HOME": str(work),
                 "SF_CALLS": str(calls), "PYTHONDONTWRITEBYTECODE": "1"})
        done.calls = calls.read_text().splitlines()
        done.left = [p for p in work.rglob("*") if p.is_file()]
        assert "Traceback" not in done.stderr, done.stderr
        return done

    return go


@pytest.mark.parametrize("arguments", [[], ["--help"], ["--target-org", "x"], ["--org", "x", "--dry-run"]])
@pytest.mark.parametrize("old", ["cli", "generate"])
def test_an_old_command_names_the_new_one_and_does_nothing(start, old, arguments) -> None:
    done = start(*(["run"] if old == "cli" and arguments else []), *arguments, old=old)
    assert (done.returncode, done.stdout, done.calls, done.left) == (2, "", [], [])
    [line] = done.stderr.splitlines()
    named = Path(cli.__file__).resolve().relative_to(REPO).as_posix()
    assert f"`python {named} {'<command>' if old == 'cli' else 'run'}`" in line


def test_the_old_folder_holds_two_files_that_import_nothing_and_no_package() -> None:
    """An ``__init__.py`` there would be found in place of the harness by a program with scripts/ first on its path."""
    import ast
    old = {p.name: ast.parse(p.read_text()) for p in (REPO / "scripts" / "txn_data_harness").glob("*.py")}
    assert set(old) == {"cli.py", "generate.py"}
    assert not [n for tree in old.values() for n in ast.walk(tree) if isinstance(n, (ast.Import, ast.ImportFrom))]


def test_the_table_above_holds_every_command() -> None:
    with pytest.raises(SystemExit):
        cli.parse_args(["no-such-command"])
    import argparse
    seen = {}
    real = argparse.ArgumentParser.parse_args
    try:
        argparse.ArgumentParser.parse_args = lambda self, argv=None: seen.update(p=self)
        cli.parse_args(["plan"])
    finally:
        argparse.ArgumentParser.parse_args = real
    sub = next(a for a in seen["p"]._actions if isinstance(a, argparse._SubParsersAction)).choices
    assert set(sub) == set(COMMANDS) | set(NO_ORG)
    options = {name: {o for a in p._actions for o in a.option_strings} for name, p in sub.items()}
    assert {n for n, given in options.items() if "--target-org" in given} == set(COMMANDS)
    assert {n for n, given in options.items() if "--dry-run" in given} == set(cli._WRITES) | {"run"}
    assert set(cli._WRITES) == set(COMMANDS) - {"plan", "run", "verify"}
    assert not [o for given in options.values() for o in given if o.lstrip("-").startswith("org")]


# -- an option's old name ----------------------------------------------------------------------

@pytest.mark.parametrize("org", [["--org", "x"], ["--org=x"]])
@pytest.mark.parametrize("command", [*COMMANDS, *NO_ORG])
def test_the_old_org_option_names_the_new_one_in_one_line(start, command, org) -> None:
    done = start(command, *org, *(COMMANDS.get(command) or NO_ORG.get(command) or []))
    assert done.returncode == 2 and done.stdout == "" and done.calls == []
    [line] = done.stderr.splitlines()
    assert line.startswith("ERROR: --org is now --target-org <sf alias or username>")
    assert ("takes no org" in line) is (command in NO_ORG)


def test_the_old_prune_option_names_the_new_one_in_one_line(start) -> None:
    done = start("prune", "--older-than", "7d", "--yes")
    assert (done.returncode, done.stdout) == (2, "")
    assert done.stderr.splitlines() == ["ERROR: prune --yes is now prune --confirm"]


def test_an_old_name_keeps_the_json_of_verify(start) -> None:
    done = start("verify", "--org", "x", "--latest", "--json")
    assert done.returncode == 2 and len(done.stderr.splitlines()) == 1
    body = json.loads(done.stdout)
    assert body["ok"] is False and "--target-org" in body["error"]


def test_an_old_name_that_is_a_value_or_asks_for_help_is_left_alone(start) -> None:
    note = start("write-off", *INVOICE, "--target-org", "x", "--reason=--org", "--dry-run")
    assert note.returncode == 0 and "--reason --org" in note.stdout
    help_text = start("run", "--org", "x", "--help")
    assert help_text.returncode == 0 and "--target-org" in help_text.stdout


# -- one named org -------------------------------------------------------------------------------

@pytest.mark.parametrize("command", COMMANDS)
@pytest.mark.parametrize("org, says", [
    ([], "--target-org"), (["--target-org", "x", "--target-org", "y"], "more than once"),
    (["--target-org", " "], "blank"), (["--target-org="], "blank")])
def test_an_org_is_named_once_and_not_blank(start, command, org, says) -> None:
    done = start(command, *org, *COMMANDS[command])
    assert done.returncode == 2 and done.calls == [] and done.left == []
    assert says in done.stderr and "--target-org" in done.stderr


# -- --dry-run -------------------------------------------------------------------------------------

@pytest.mark.parametrize("command", cli._WRITES)
def test_dry_run_calls_nothing_writes_nothing_and_says_so(start, command) -> None:
    for sf in (True, False):  # it needs neither sf nor a Python package
        done = start(command, "--target-org", "x", *COMMANDS[command], "--dry-run",
                     sf=sf, without=() if sf else ("requests", "yaml"))
        assert done.returncode == 0, done.stderr
        assert done.calls == [] and done.left == []
        assert done.stderr == "Org: x\n"
        first, org, would, *rest = done.stdout.splitlines()
        assert first == (f"DRY RUN of {command}: the org was not read, nothing was checked and "
                         "nothing was written.")
        assert org == "Org: x" and would == f"Would: {cli._WRITES[command]}"
        for value in COMMANDS[command]:
            if not value.startswith("--") and value != "RUN":
                assert any(value in line for line in rest), (value, rest)


# -- exit codes ------------------------------------------------------------------------------------

@pytest.mark.parametrize("command", COMMANDS)
def test_no_sf_and_no_sign_in_end_with_2(start, command) -> None:
    signed_out = start(command, "--target-org", "x", *COMMANDS[command])
    assert signed_out.returncode == 2, (signed_out.stdout, signed_out.stderr)
    assert signed_out.calls and "No authorization information" in signed_out.stderr
    assert signed_out.stderr.startswith("Org: x\n")
    no_sf = start(command, "--target-org", "x", *COMMANDS[command], sf=False)
    assert no_sf.returncode == 2 and "sf CLI was not found" in no_sf.stderr, no_sf.stderr


@pytest.mark.parametrize("content", [None, "{not json", "[1]", "{}", '{"kind": "sales_txn_quote", "nope": 1}',
                                     '{"kind": "sales_transaction"}',
                                     '{"kind": ["a"], "run_id": "q"}',
                                     '{"kind": "sales_txn_quote", "run_id": "q", "lines": 5}',
                                     '{"kind": "sales_txn_quote", "run_id": "q", "lines": [5]}',
                                     '{"kind": "sales_txn_quote", "run_id": "q", "settlement": "zz"}'])
@pytest.mark.parametrize("command", ["inspect", "step", "unapply"])
def test_a_run_file_that_cannot_be_read_ends_with_2_before_the_org(start, tmp_path, command, content) -> None:
    file = tmp_path / "run.json"
    if content is not None:
        file.write_text(content)
    arguments = {"inspect": [], "step": ["--target-org", "x", "--to-stage", "order_draft"],
                 "unapply": ["--target-org", "x"]}[command]
    done = start(command, *arguments, "--manifest", str(file))
    assert done.returncode == 2 and done.calls == [], (done.stdout, done.stderr)
    errors = [line for line in done.stderr.splitlines() if line != "Org: x"]
    assert len(errors) == 1 and errors[0].startswith("ERROR: ") and "anifest" in errors[0]


@pytest.mark.parametrize("arguments", [["inspect", "--latest"], ["report", "DEMO-9"],
                                       ["prune", "--older-than", "soon"]])
def test_nothing_to_read_or_a_bad_age_ends_with_2(start, arguments) -> None:
    done = start(*arguments)
    assert done.returncode == 2 and len(done.stderr.splitlines()) == 1


@pytest.mark.parametrize("command", COMMANDS)
def test_an_sf_that_cannot_be_started_ends_with_2(start, tmp_path, command) -> None:
    (tmp_path / "bin" / "sf").chmod(0o644)
    done = start(command, "--target-org", "x", *COMMANDS[command])
    assert done.returncode == 2 and "sf CLI on PATH cannot be started" in done.stderr, done.stderr


@pytest.mark.parametrize("content", [None, b"\xff\xfe\x00", b"defaults: {target_stage: [x]}", b"scenarios: [{target_stage: [x]}]",
                                     b"scenarios: [{kind: [x]}]", b"{"])
@pytest.mark.parametrize("command", ["plan", "run"])
def test_a_config_that_cannot_be_used_ends_with_4(monkeypatch, tmp_path, capsys, command, content) -> None:
    config = tmp_path / "config"
    config.mkdir() if content is None else config.write_bytes(content)
    monkeypatch.setattr(cli.generate.SfRestClient, "from_alias", lambda *a, **k: object())
    monkeypatch.setattr(cli.generate, "discover", lambda *a, **k: object())
    monkeypatch.setattr(cli.generate, "manifest_dir_problem", lambda create: None)
    monkeypatch.setattr(cli, "manifest_dir_problem", lambda create: None)
    assert cli.main([command, "--target-org", "x", "--config", str(config)]) == 4
    assert "ERROR: bad config:" in capsys.readouterr().err


def test_step_refuses_a_config_that_cannot_be_used_in_one_line(monkeypatch, tmp_path, capsys) -> None:
    file = write_manifest(Manifest(run_id="DEMO-4", account_name="Acme", reached_stage="invoice_posted"),
                          manifest_dir=tmp_path)
    account = type("A", (), {"name": "Acme", "is_billing_ready": True})
    monkeypatch.setattr(cli.SfRestClient, "from_alias", lambda *a, **k: object())
    monkeypatch.setattr(cli, "_resolve_step_account", lambda *a: account)
    monkeypatch.setattr(cli, "discover", lambda *a, **k: object())
    config = tmp_path / "config.yaml"
    config.write_text("scenarios: [{kind: [x]}]")
    for bad in (tmp_path, config):
        assert cli.main(["step", "--target-org", "x", "--manifest", str(file),
                         "--to-stage", "credit_applied", "--config", str(bad)]) == 1
        assert "ERROR: the config cannot be used" in capsys.readouterr().err


@pytest.mark.parametrize("stage", ["invoice_draft", "invoice_posted"])
def test_step_sends_nothing_when_its_config_cannot_be_used(monkeypatch, tmp_path, capsys, stage) -> None:
    file = write_manifest(Manifest(run_id="DEMO-5", account_name="Acme", reached_stage="order_activated"),
                          manifest_dir=tmp_path)
    account = type("A", (), {"name": "Acme", "is_billing_ready": True, "currency_iso_code": "USD"})
    monkeypatch.setattr(cli.SfRestClient, "from_alias", lambda *a, **k: object())
    monkeypatch.setattr(cli, "_resolve_step_account", lambda *a: account)
    monkeypatch.setattr(cli, "discover", lambda *a, **k: object())
    monkeypatch.setattr(cli, "execute_step", lambda *a: pytest.fail("a step was sent"))
    config = tmp_path / "config.yaml"
    for content, reason in (("scenarios: [{kind: [x]}]", "the config cannot be used"), ("[1]", "must be a mapping"),
                            ("scenarios: {a: 1}", "non-empty list"), ("defaults: [1]", "must be a mapping"),
                            ("scenarios: [{target_stage: zzz}]", "zzz"), ("scenarios: [abc]", "a mapping"),
                            ("scenarios: [", "could not parse config"), (None, "config file not found")):
        config.write_text(content) if content else config.unlink()
        assert cli.main(["step", "--target-org", "x", "--manifest", str(file),
                         "--to-stage", stage, "--config", str(config)]) == 1
        assert reason in capsys.readouterr().err


@pytest.mark.parametrize("code", [errno.EACCES, errno.ENOSPC])
def test_a_run_file_that_cannot_be_saved_is_failed_work(monkeypatch, tmp_path, capsys, code) -> None:
    def full(*_, **__):
        raise OSError(code, os.strerror(code), "run.json.tmp")

    file = write_manifest(Manifest(run_id="DEMO-6", account_name="Acme", reached_stage="order_activated"),
                          manifest_dir=tmp_path)
    account = type("A", (), {"name": "Acme", "is_billing_ready": True, "currency_iso_code": "USD"})
    monkeypatch.setattr(cli.SfRestClient, "from_alias", lambda *a, **k: object())
    monkeypatch.setattr(cli, "_resolve_step_account", lambda *a: account)
    monkeypatch.setattr(cli, "discover", lambda *a, **k: object())
    monkeypatch.setattr(cli, "_build_step_context", lambda *a, **k: object())
    monkeypatch.setattr(cli, "execute_step", lambda step, ctx, manifest: manifest)
    monkeypatch.setattr(cli, "write_manifest", full)
    assert cli.main(["step", "--target-org", "x", "--manifest", str(file), "--to-stage", "invoice_draft"]) == 1
    assert "the org may hold records that it does not name" in capsys.readouterr().err
    monkeypatch.setattr(cli.generate, "main", full)
    monkeypatch.setattr(cli, "manifest_dir_problem", lambda create: None)
    for command, ends in (("run", 1), ("quote-to-cash", 2)):
        assert cli.main([command, "--target-org", "x"]) == ends
        assert "the org may hold records that no run file names" in capsys.readouterr().err


def test_unapply_refuses_a_settlement_it_cannot_read(start, tmp_path) -> None:
    file = tmp_path / "run.json"
    file.write_text('{"kind": "sales_txn_quote", "run_id": "q", "reached_stage": "credit_applied",'
                    ' "settlement": {"x": 1}}')
    done = start("unapply", "--target-org", "x", "--manifest", str(file))
    assert done.returncode == 2 and done.calls == [] and "unknown settlement field" in done.stderr


def test_prune_deletes_only_with_confirm(monkeypatch, capsys) -> None:
    asked = []
    monkeypatch.setattr(cli, "prune_old_runs", lambda age, dry_run: asked.append(dry_run) or [])
    assert cli.main(["prune", "--older-than", "7d"]) == 0
    assert cli.main(["prune", "--older-than", "7d", "--confirm"]) == 0
    assert asked == [True, False]


@pytest.mark.parametrize("argv, live", [(["plan"], 0), (["run", "--dry-run"], 0), (["run"], 1)])
def test_only_run_without_dry_run_goes_on_to_the_live_run(monkeypatch, argv, live) -> None:
    class Started(Exception):
        pass

    runs = []

    def run_batch(*_, **__):
        runs.append(1)
        raise Started

    monkeypatch.setattr(cli.generate.SfRestClient, "from_alias", lambda *a, **k: object())
    monkeypatch.setattr(cli.generate, "discover", lambda *a, **k: object())
    monkeypatch.setattr(cli.generate, "load_scenarios", lambda args: [])
    monkeypatch.setattr(cli.generate, "_print_plan", lambda *a: None)
    monkeypatch.setattr(cli.generate, "manifest_dir_problem", lambda create: None)
    monkeypatch.setattr(cli, "manifest_dir_problem", lambda create: None)
    monkeypatch.setattr(cli.generate, "run_batch", run_batch)
    try:
        assert cli.main([*argv, "--target-org", "x"]) == 0
    except Started:
        pass
    assert len(runs) == live


def test_a_preview_shows_an_option_that_is_zero(start) -> None:
    done = start("invoice-run", "--target-org", "x", "--account", "Acme", "--timeout", "0", "--dry-run")
    assert "  --timeout 0" in done.stdout.splitlines()


@pytest.mark.parametrize("step", ["discover", "resolve"])
def test_a_refused_read_before_a_run_ends_with_3(monkeypatch, capsys, step) -> None:
    def refuse(*_, **__):
        raise cli.SfApiError(500, "down", "GET", "/query")

    monkeypatch.setattr(cli.generate.SfRestClient, "from_alias", lambda *a, **k: object())
    monkeypatch.setattr(cli.generate, "discover", refuse if step == "discover" else lambda *a, **k: object())
    monkeypatch.setattr(cli.SCENARIO_HANDLERS["sales_txn_quote"], "resolve", refuse)
    assert cli.main(["plan", "--target-org", "x"]) == 3
    assert ("discovery failed" if step == "discover" else "could not resolve") in capsys.readouterr().err


def test_help_needs_no_package_and_a_run_names_the_one_that_is_missing(start) -> None:
    gone = ("requests", "yaml")
    shown = start("--help", without=gone)
    assert shown.returncode == 0 and "Exit codes:" in shown.stdout
    for command in [*COMMANDS, *NO_ORG]:
        assert start(command, "--help", without=gone).returncode == 0
    for command, without, name in (("run", ("requests",), "requests"), ("verify", ("requests",), "requests"),
                                   ("quote-to-cash", ("yaml",), "pyyaml")):
        done = start(command, "--target-org", "x", *COMMANDS[command], without=without)
        assert done.returncode == 2 and done.calls == [] and done.left == []
        assert done.stderr.splitlines()[1:] == [
            f"ERROR: the Python package {name} is missing; install it with: python -m pip install {name}"]
    done = start("verify", "--target-org", "x", "--latest", "--json", without=("requests",))
    assert done.returncode == 2 and json.loads(done.stdout)["ok"] is False


def test_a_missing_program_in_the_middle_of_a_step_is_failed_work(monkeypatch, tmp_path, capsys) -> None:
    file = write_manifest(Manifest(run_id="DEMO-3", account_name="Acme", reached_stage="quote_placed"),
                          manifest_dir=tmp_path)
    monkeypatch.setattr(cli.SfRestClient, "from_alias", lambda *a, **k: object())
    monkeypatch.setattr(cli, "_resolve_step_account", lambda *a: type("A", (), {"name": "Acme", "is_billing_ready": True}))
    monkeypatch.setattr(cli, "discover", lambda *a, **k: object())
    monkeypatch.setattr(cli, "_settlement_for_step", lambda *a: None)
    monkeypatch.setattr(cli, "_build_step_context", lambda *a, **k: object())

    def gone(*_):
        raise FileNotFoundError(2, "No such file or directory", "sf")

    monkeypatch.setattr(cli, "execute_step", gone)
    assert cli.main(["step", "--target-org", "x", "--manifest", str(file), "--to-stage", "order_draft"]) == 1
    assert "sf CLI was not found" in capsys.readouterr().err
    assert "FileNotFoundError" in json.loads(file.read_text())["error"]
