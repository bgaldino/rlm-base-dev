"""Tests for scripts/build_pde_dev_r1.sh, the wrapper that builds a PDE org through the harness.

Each test runs the real script in a throwaway git repo, with a stub in place of the Python
interpreter, so no harness, CumulusCI or org is involved.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

import pytest

from scripts.build_harness.harness.config import alias_for_scenario

REPO_ROOT = Path(__file__).resolve().parents[2]
SCRIPT = REPO_ROOT / "scripts" / "build_pde_dev_r1.sh"
SCENARIOS = REPO_ROOT / "scripts" / "build_harness" / "scenarios.json"
CHECKPOINT = ".harness/runs/pde-demo/scenarios/pde"
TRACKED = "unpackaged/post_ux/page.xml"

# Records its arguments, leaves the churn a build leaves, and exits as told.
STUB = """#!/usr/bin/env bash
if [[ "$1" == "-c" ]]; then
  if [[ -n "${STUB_IMPORT_RC:-}" ]]; then exit "$STUB_IMPORT_RC"; fi
  exec "$REAL_PYTHON" "$@"
fi
printf '%s\\n' "$@" > "$STUB_ARGS"
if [[ -n "${STUB_STDIN:-}" ]]; then cat > "$STUB_STDIN"; fi
echo built > unpackaged/post_ux/page.xml
echo new > unpackaged/post_ux/new.xml
git add unpackaged/post_ux/page.xml
if [[ -n "${STUB_LOCK:-}" ]]; then touch .git/index.lock; fi
if [[ -n "${STUB_CHECKPOINT:-}" ]]; then
  mkdir -p "$STUB_CHECKPOINT" && echo '{}' > "$STUB_CHECKPOINT/checkpoint.json"
fi
if [[ -n "${STUB_HANG:-}" ]]; then
  # Like the harness: on SIGINT, a moment to clean up, still writing, then exit 130.
  # A second SIGINT cuts that short.
  trap 'trap "echo cut > \"$STUB_STOPPED\"; exit 130" INT; sleep 0.5; echo more > unpackaged/post_ux/late.xml; cat unpackaged/post_ux/page.xml > "$STUB_STOPPED"; exit "${STUB_STOP_RC:-130}"' INT
  # The running step: a child of the harness, which hears a signal only if the whole group gets it.
  "$REAL_PYTHON" -c 'import pathlib, signal, sys, time
def told(*_): pathlib.Path(sys.argv[1] + ".step").touch(); sys.exit()
signal.signal(signal.SIGINT, told)
time.sleep(float(sys.argv[3])); pathlib.Path(sys.argv[2]).touch(); time.sleep(10)' "$STUB_STOPPED" "$STUB_HANG" "$STUB_READY" >/dev/null 2>&1 &
  for _ in $(seq 600); do sleep 0.1; done
fi
exit "${STUB_RC:-0}"
"""


def _git(repo: Path, *args: str) -> str:
    identity = ["-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "commit.gpgsign=false"]
    return subprocess.run(["git", *identity, *args], cwd=repo, check=True, capture_output=True, text=True).stdout


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    root = tmp_path / "repo"
    (root / "scripts").mkdir(parents=True)
    shutil.copy2(SCRIPT, root / "scripts" / SCRIPT.name)
    for name in (TRACKED, "datasets/sfdmu/plan/export.json"):
        (root / name).parent.mkdir(parents=True)
        (root / name).write_text("committed\n", encoding="utf-8")
    (root / ".gitignore").write_text(".harness\n", encoding="utf-8")
    _git(root, "init", "-q")
    _git(root, "add", "-A")
    _git(root, "commit", "-qm", "base")
    return root


def _command(repo: Path, *args: str, **env: str) -> "dict[str, Any]":
    stub = repo.parent / "python-stub"
    stub.write_text(STUB, encoding="utf-8")
    stub.chmod(0o755)
    recorded = repo.parent / "args"
    recorded.unlink(missing_ok=True)
    clean = {k: v for k, v in os.environ.items()
             if k not in {"ORG", "SHAPE", "FLOW", "RUN_ID", "CLEAN_BUILD_ARTIFACTS"}}
    return {
        "args": ["bash", str(repo / "scripts" / SCRIPT.name), *args],
        "cwd": repo.parent,
        "env": {**clean, "PYTHON": str(stub), "REAL_PYTHON": sys.executable, "STUB_ARGS": str(recorded), **env},
        "text": True,
    }


def _run(repo: Path, *args: str, **env: str) -> "tuple[subprocess.CompletedProcess[str], list[str]]":
    result = subprocess.run(**_command(repo, *args, **env), capture_output=True)
    recorded = repo.parent / "args"
    return result, recorded.read_text(encoding="utf-8").splitlines() if recorded.exists() else []


def test_a_build_runs_the_profile_through_the_harness_and_keeps_the_org(repo: Path) -> None:
    result, args = _run(repo, "--skip-validate")
    assert result.returncode == 0, result.stderr
    assert args[:3] == ["-u", "scripts/build_harness/harness.py", "run"]
    assert args[args.index("--scenario") + 1] == "pde"
    assert "stops at step 3" in result.stdout
    assert "--keep-orgs" in args
    assert args[-1] == "--skip-validate"
    assert re.fullmatch(r"pde-\d{14}-\d+", args[args.index("--run-id") + 1])


@pytest.mark.parametrize("shape, profile", [("", "pde"), ("tfid-pde", "pde"), ("dev-r1", "pde-dev-r1")])
def test_the_shape_picks_the_profile(repo: Path, shape: str, profile: str) -> None:
    result, args = _run(repo, SHAPE=shape)
    assert result.returncode == 0, result.stderr
    assert args[args.index("--scenario") + 1] == profile


def test_a_shape_without_a_profile_stops_the_build(repo: Path) -> None:
    result, args = _run(repo, SHAPE="ent")
    assert result.returncode == 20
    assert not args


def test_resume_takes_the_profile_from_the_run(repo: Path) -> None:
    (repo / ".harness/runs/pde-demo/scenarios/pde-dev-r1").mkdir(parents=True)
    _, args = _run(repo, "resume", "pde-demo")
    assert args[args.index("--scenario") + 1] == "pde-dev-r1"


def test_resume_of_an_unknown_run_stops(repo: Path) -> None:
    result, args = _run(repo, "resume", "pde-typo")
    assert result.returncode == 20
    assert "pde-typo" in result.stderr
    assert not args


def test_the_run_id_can_be_set(repo: Path) -> None:
    _, args = _run(repo, RUN_ID="pde-demo")
    assert args[args.index("--run-id") + 1] == "pde-demo"


def test_resume_continues_the_same_run_and_keeps_the_org(repo: Path) -> None:
    (repo / CHECKPOINT).mkdir(parents=True)
    result, args = _run(repo, "resume", "pde-demo", "--scenarios-file", "copy.json")
    assert result.returncode == 0, result.stderr
    assert args == ["-u", "scripts/build_harness/harness.py", "resume", "--run-id", "pde-demo",
                    "--scenario", "pde", "--keep-orgs", "--scenarios-file", "copy.json"]


@pytest.mark.parametrize("args", [("resume",), ("resume", "--scenarios-file", "copy.json")])
def test_resume_needs_a_run_id(repo: Path, args: "tuple[str, ...]") -> None:
    result, recorded = _run(repo, *args)
    assert result.returncode == 20
    assert not recorded


@pytest.mark.parametrize("code", ["0", "2", "10", "20", "30"])
def test_the_harness_exit_code_is_the_scripts_and_churn_is_reverted(repo: Path, code: str) -> None:
    result, _ = _run(repo, STUB_RC=code)
    assert result.returncode == int(code)
    assert _git(repo, "status", "--porcelain") == ""


def test_a_harness_crash_is_a_build_failure(repo: Path) -> None:
    """Exit 1 means "built, but not reverted"; a crash of the harness must not look like it."""
    result, _ = _run(repo, STUB_RC="1")
    assert result.returncode == 10
    assert "SUCCEEDED" not in result.stdout
    assert "scenario_manifest.json" in result.stdout and "scratch_delete" in result.stdout


@pytest.mark.parametrize("stop", ["terminal", "terminal twice", "INT", "TERM", "HUP", "QUIT", "HUP, output closed",
                                  "TERM, SIGINT ignored", "INT, harness exits 10", "TERM, at launch"])
def test_a_stopped_build_ends_the_harness_first_then_reverts(repo: Path, stop: str) -> None:
    """"terminal" is Ctrl-C, sent to the script's process group; the others reach the script alone.

    "HUP, output closed" is a closed terminal: whatever the script prints then fails.
    "TERM, SIGINT ignored" is a build a non-interactive shell started with "&".
    "INT, harness exits 10": the harness reports the stopped step as a failure.
    "TERM, at launch" comes before the script knows the harness's pid; the others wait until it does.
    """
    hanging, stopped = repo.parent / "hanging", repo.parent / "stopped"
    process = subprocess.Popen(
        **_command(repo, RUN_ID="pde-demo", STUB_HANG=str(hanging), STUB_STOPPED=str(stopped),
                   STUB_CHECKPOINT=CHECKPOINT, STUB_STOP_RC="10" if stop.endswith("10") else "130",
                   STUB_READY="0" if stop.endswith("launch") else "1"),
        stdout=subprocess.PIPE,
        # Its own process group, and signals that do not depend on how pytest was started: nohup, for
        # one, ignores SIGHUP.
        start_new_session=True,
        preexec_fn=lambda: (
            signal.signal(signal.SIGINT, signal.SIG_IGN if stop.endswith("ignored") else signal.SIG_DFL),
            signal.signal(signal.SIGHUP, signal.SIG_DFL),
            signal.signal(signal.SIGQUIT, signal.SIG_DFL),
        ),
    )
    deadline = time.monotonic() + 30
    while not hanging.exists() and time.monotonic() < deadline:
        time.sleep(0.05)
    if stop == "HUP, output closed":
        assert process.stdout is not None
        process.stdout.close()
        os.kill(process.pid, signal.SIGHUP)
        process.wait(timeout=30)
        output = None
    else:
        if stop.startswith("terminal"):
            os.killpg(process.pid, signal.SIGINT)
        else:
            os.kill(process.pid, getattr(signal, "SIG" + stop.split(",")[0]))
        if stop == "terminal twice":
            time.sleep(0.2)
            os.killpg(process.pid, signal.SIGINT)
        output, _ = process.communicate(timeout=30)
    assert process.returncode == 130
    # What the harness still wrote while stopping was there to be reverted.
    assert stopped.read_text(encoding="utf-8") == "built\n"
    assert (repo.parent / "stopped.step").exists(), "the signal reached the harness but not its running step"
    assert _git(repo, "status", "--porcelain") == ""
    if output is not None:
        assert "build_pde_dev_r1.sh resume pde-demo" in output
        assert "SUCCEEDED" not in output


def test_a_signal_during_the_revert_does_not_cut_it_short(repo: Path) -> None:
    """An impatient second Ctrl-C, with the terminal's whole process group getting it."""
    tools, reverting = repo.parent / "tools", repo.parent / "reverting"
    tools.mkdir()
    slow = tools / "git"
    slow.write_text(f"""#!/usr/bin/env bash
if [[ "$1" == "restore" ]]; then touch {str(reverting)!r}; sleep 1; fi
exec {shutil.which("git")!r} "$@"
""", encoding="utf-8")
    slow.chmod(0o755)
    process = subprocess.Popen(
        **_command(repo, PATH=f"{tools}{os.pathsep}{os.environ['PATH']}"),
        stdout=subprocess.PIPE,
        start_new_session=True,
        preexec_fn=lambda: signal.signal(signal.SIGINT, signal.SIG_DFL),
    )
    deadline = time.monotonic() + 30
    while not reverting.exists() and time.monotonic() < deadline:
        time.sleep(0.05)
    os.killpg(process.pid, signal.SIGINT)
    output, _ = process.communicate(timeout=30)
    assert process.returncode == 0
    assert "WARNING" not in output
    assert _git(repo, "status", "--porcelain") == ""


@pytest.mark.parametrize("args", [("--help",), ("resume", "-h")])
def test_help_builds_nothing(repo: Path, args: "tuple[str, ...]") -> None:
    (repo / TRACKED).write_text("mine\n", encoding="utf-8")
    result, recorded = _run(repo, *args)
    assert result.returncode == 0
    assert result.stdout.index("stops at step 3") < result.stdout.index("Usage:")
    assert "SUCCEEDED" not in result.stdout
    assert not recorded


@pytest.mark.parametrize("args", [("--run-id", "mine"), ("--run-id=mine",), ("--scenario", "ent-default"),
                                  ("--scenario=ent-default",)])
def test_an_option_the_script_sets_itself_stops_the_build(repo: Path, args: "tuple[str, ...]") -> None:
    result, recorded = _run(repo, *args)
    assert result.returncode == 20
    assert not recorded


def test_the_harness_cannot_read_the_terminal(repo: Path) -> None:
    """It runs in a background process group, which a read from the terminal would suspend."""
    seen = repo.parent / "stdin"
    subprocess.run(**_command(repo, STUB_STDIN=str(seen)), input="typed\n", capture_output=True, check=True)
    assert seen.read_text(encoding="utf-8") == ""


def test_a_failed_revert_is_not_a_success(repo: Path) -> None:
    result, _ = _run(repo, STUB_LOCK="1")
    assert result.returncode == 1
    assert "could not revert" in result.stdout and "SUCCEEDED" not in result.stdout


def test_a_failing_git_status_stops_the_build(repo: Path) -> None:
    (repo / ".git" / "index").write_text("not an index", encoding="utf-8")
    result, args = _run(repo)
    assert result.returncode == 20
    assert "git status failed" in result.stderr
    assert not args


@pytest.mark.parametrize("env", [{"STUB_RC": "10"}, {"STUB_RC": "2", "STUB_CHECKPOINT": CHECKPOINT},
                                 {"STUB_RC": "20", "STUB_CHECKPOINT": CHECKPOINT},
                                 {"STUB_RC": "30", "STUB_CHECKPOINT": CHECKPOINT}])
def test_resume_is_not_suggested_when_it_cannot_help(repo: Path, env: "dict[str, str]") -> None:
    result, _ = _run(repo, RUN_ID="pde-demo", **env)
    assert "resume pde-demo" not in result.stdout


@pytest.mark.parametrize("name", [TRACKED, "datasets/sfdmu/plan/untracked.csv"])
def test_local_edits_under_the_generated_paths_stop_the_build_and_survive(repo: Path, name: str) -> None:
    _git(repo, "config", "status.showUntrackedFiles", "no")
    (repo / name).write_text("mine\n", encoding="utf-8")
    result, args = _run(repo)
    assert result.returncode == 20
    assert not args
    assert (repo / name).read_text(encoding="utf-8") == "mine\n"


def test_cleanup_can_be_turned_off(repo: Path) -> None:
    (repo / TRACKED).write_text("mine\n", encoding="utf-8")
    result, args = _run(repo, CLEAN_BUILD_ARTIFACTS="false")
    assert result.returncode == 0 and args
    assert (repo / TRACKED).read_text(encoding="utf-8") == "built\n"


@pytest.mark.parametrize("name", ["ORG", "FLOW"])
def test_a_variable_the_script_no_longer_reads_stops_the_build(repo: Path, name: str) -> None:
    result, args = _run(repo, **{name: "x"})
    assert result.returncode == 20
    assert name in result.stderr
    assert not args


def test_an_interpreter_that_cannot_run_the_harness_stops_before_the_build(repo: Path) -> None:
    result, args = _run(repo, STUB_IMPORT_RC="1")
    assert result.returncode == 20
    assert "PyYAML" in result.stderr
    assert not args


@pytest.mark.parametrize("profile, shape", [("pde", "tfid-pde"), ("pde-dev-r1", "dev-r1")])
def test_the_profiles_keep_what_the_script_promises(profile: str, shape: str) -> None:
    scenarios = {s["scenario_id"]: s for s in json.loads(SCENARIOS.read_text(encoding="utf-8"))["scenarios"]}
    pde = scenarios[profile]
    assert pde["org_shape"] == shape
    assert pde["days"] == 30
    assert pde["flag_overrides"] == {"pde": True, "billing_ui": False}
    assert pde["in_matrix"] is False


def test_two_builds_started_in_one_second_get_different_orgs() -> None:
    aliases = {alias_for_scenario({"scenario_id": "pde", "org_alias_prefix": "pde"}, f"pde-20260101120000-{pid}")
               for pid in (98, 4321, 54321, 4194303)}
    assert len(aliases) == 4
