from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

from scripts.build_harness.parallel.auth_pipe import HandoffError, transfer


FAKE_CLI = r'''import json, pathlib, sys
state = pathlib.Path(sys.argv[1])
mode = sys.argv[2]
args = sys.argv[3:]
with (state / "calls").open("a", encoding="utf-8") as out:
    out.write(mode + "\n")
if mode == "export":
    if "--target-org" not in args or args[args.index("--target-org") + 1] != "source-alias":
        raise SystemExit(9)
    if (state / "export-fail").exists():
        print("private export detail", file=sys.stderr)
        raise SystemExit(4)
    if (state / "malformed").exists():
        print("not json")
    elif (state / "missing").exists():
        print(json.dumps({"status": 0, "result": {}}))
    elif (state / "bad-status").exists():
        print(json.dumps({"status": 1, "result": {"sfdxAuthUrl": "force://simulator::fixture-00D123456789012@offline.invalid"}}))
    elif (state / "empty-refresh").exists():
        print(json.dumps({"status": 0, "result": {"sfdxAuthUrl": "force://simulator::@offline.invalid"}}))
    elif (state / "bad-url").exists():
        print(json.dumps({"status": 0, "result": {"sfdxAuthUrl": "https://offline.invalid"}}))
    else:
        print(json.dumps({"status": 0, "result": {"sfdxAuthUrl": "force://simulator::fixture-00D123456789012@offline.invalid"}}))
else:
    if "--sfdx-url-stdin" not in args or "--alias" not in args or args[args.index("--alias") + 1] != "destination-alias":
        raise SystemExit(8)
    if not sys.stdin.readline().startswith("force://simulator::fixture-"):
        raise SystemExit(7)
    if (state / "import-fail").exists():
        print("private import detail", file=sys.stderr)
        raise SystemExit(5)
    print(json.dumps({"status": 0, "result": {"username": "offline@example.invalid"}}))
'''


def _commands(tmp_path: Path) -> tuple[list[str], list[str], Path]:
    script = tmp_path / "fake_cli.py"
    script.write_text(FAKE_CLI, encoding="utf-8")
    state = tmp_path / "state"
    state.mkdir()
    prefix = [sys.executable, "-I", str(script), str(state)]
    return [*prefix, "export"], [*prefix, "import"], state


def test_transfer_pipes_auth_url_between_fake_clis(tmp_path):
    source, destination, state = _commands(tmp_path)

    assert transfer(source, destination, "source-alias", "destination-alias") is None
    assert (state / "calls").read_text(encoding="utf-8").splitlines() == ["export", "import"]


@pytest.mark.parametrize("marker, message", [
    ("missing", "valid auth URL"), ("bad-url", "valid auth URL"), ("empty-refresh", "valid auth URL"),
    ("bad-status", "malformed output"), ("malformed", "malformed output"), ("export-fail", "export failed"),
])
def test_export_errors_do_not_attempt_import(tmp_path, marker, message):
    source, destination, state = _commands(tmp_path)
    (state / marker).touch()

    with pytest.raises(HandoffError, match=message):
        transfer(source, destination, "source-alias", "destination-alias")
    assert (state / "calls").read_text(encoding="utf-8").splitlines() == ["export"]


def test_import_failure_is_sanitized(tmp_path):
    source, destination, state = _commands(tmp_path)
    (state / "import-fail").touch()

    with pytest.raises(HandoffError, match="Authentication import failed") as error:
        transfer(source, destination, "source-alias", "destination-alias")
    assert "private import detail" not in str(error.value)
    assert (state / "calls").read_text(encoding="utf-8").splitlines() == ["export", "import"]


def test_timeout_suppresses_private_output(monkeypatch, tmp_path):
    source, destination, state = _commands(tmp_path)

    def timeout(command, **kwargs):
        raise subprocess.TimeoutExpired(command, kwargs["timeout"], output="sensitive", stderr="private")

    monkeypatch.setattr(subprocess, "run", timeout)
    with pytest.raises(HandoffError, match="timed out") as error:
        transfer(source, destination, "source-alias", "destination-alias")
    assert "sensitive" not in str(error.value) and "private" not in str(error.value)
    assert not (state / "calls").exists()
