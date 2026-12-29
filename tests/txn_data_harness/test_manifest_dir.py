"""Where the harness keeps its run manifests: the one output-root rule (scripts/_output_root.py).

MANIFEST_DIR is fixed when the manifests module is imported, so each case runs a fresh
interpreter from a chosen folder. Inside the repository it is scripts/txn_data_harness/out as
it always was; elsewhere the same relative path sits under the current folder, never under
the install folder.
"""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
# Every child process starts with this guard, so no test here can reach an org or the `sf`
# program whatever the machine's sign-in is: building the org client, resolving a sign-in or
# starting any program records a mark in the file named by RLM_TEST_SENTINEL and ends the child.
# A test that must stop at the folder check then asserts the mark is absent.
GUARD = """
import os, subprocess
_mark = os.environ["RLM_TEST_SENTINEL"]
def _stop(what, code):
    with open(_mark, "a", encoding="utf-8") as fh:
        fh.write(what + "\\n")
    raise SystemExit(code)
subprocess.Popen = lambda *a, **k: _stop("spawn", 98)
from scripts.txn_data_harness import auth
auth.resolve_auth = lambda *a, **k: _stop("sign-in", 97)
auth.SfRestClient.__init__ = lambda *a, **k: _stop("client", 97)
auth.SfRestClient.from_alias = classmethod(lambda *a, **k: _stop("client", 97))
"""
BOOT = GUARD + """
import runpy, sys
module = sys.argv[1]
sys.argv = [module] + sys.argv[2:]
runpy.run_module(module, run_name="__main__", alter_sys=True)
"""
CODE = GUARD + "from scripts.txn_data_harness.manifests import MANIFEST_DIR; print(MANIFEST_DIR)"


def _env(**extra: str) -> dict:
    env = {k: v for k, v in os.environ.items() if k != "RLM_OUTPUT_ROOT"}
    env["PYTHONPATH"] = str(REPO_ROOT)
    env.update(extra)
    return env


def _exec(argv: list[str], cwd: Path, env: dict) -> subprocess.CompletedProcess:
    """Run a guarded child with an empty PATH and no Salesforce variables. The returned result
    has `.reached_org`: True when the child tried to build the client, sign in or start a program."""
    with tempfile.TemporaryDirectory() as empty:
        mark = Path(empty, "mark")
        env = {k: v for k, v in env.items() if not k.startswith(("SF_", "SFDX_"))}
        env.update(PATH=empty, RLM_TEST_SENTINEL=str(mark))
        run = subprocess.run([sys.executable, *argv], cwd=cwd, env=env,
                             capture_output=True, text=True)
        run.reached_org = mark.exists()
        return run


def _manifest_dir(cwd: Path, **extra: str) -> str:
    run = _exec(["-c", CODE], cwd, _env(**extra))
    assert run.returncode == 0, run.stderr
    return run.stdout.strip()


def test_outside_the_repo_it_sits_under_the_current_folder(tmp_path: Path) -> None:
    here = tmp_path.resolve()
    assert _manifest_dir(here) == str(here / "scripts" / "txn_data_harness" / "out")


def test_inside_the_repo_it_is_unchanged() -> None:
    want = str(REPO_ROOT / "scripts" / "txn_data_harness" / "out")
    assert _manifest_dir(REPO_ROOT) == want
    assert _manifest_dir(REPO_ROOT / "scripts") == want


def test_output_root_override(tmp_path: Path) -> None:
    custom = tmp_path.resolve() / "chosen"
    assert _manifest_dir(tmp_path, RLM_OUTPUT_ROOT=str(custom)) == str(
        custom / "scripts" / "txn_data_harness" / "out")


def _run(args: list[str], cwd: Path, **extra: str) -> subprocess.CompletedProcess:
    return _exec(["-c", BOOT, *args], cwd, _env(**extra))


def _errors(run: subprocess.CompletedProcess) -> list[str]:
    """The lines on stderr, without the one that names the org."""
    return [ln for ln in run.stderr.splitlines() if ln.strip() and ln != "Org: x"]


def _one_line_stop(run: subprocess.CompletedProcess) -> None:
    assert not run.reached_org, "the client was built or a program started before the folder check"
    lines = _errors(run)
    assert run.returncode != 0, run.stdout
    assert len(lines) == 1 and "Traceback" not in run.stderr, run.stderr


def test_uncreatable_output_root_stops_every_entry_point_in_one_line(tmp_path: Path) -> None:
    blocker = tmp_path / "file"
    blocker.write_text("x", encoding="utf-8")
    bad = str(blocker / "sub")
    for args in (["scripts.txn_data_harness.cli", "prune", "--older-than", "1d"],
                 ["scripts.txn_data_harness.cli", "inspect", "--latest"],
                 ["scripts.txn_data_harness.cli", "plan", "--target-org", "x"]):
        run = _run(args, tmp_path, RLM_OUTPUT_ROOT=bad)
        if "usage:" in run.stderr:  # an argument spelled wrongly would hide the check
            raise AssertionError(run.stderr)
        _one_line_stop(run)
        assert bad in run.stderr, run.stderr


def test_deleted_current_folder_stops_in_one_line(tmp_path: Path) -> None:
    gone = tmp_path / "gone"
    gone.mkdir()
    code = GUARD + ("import os, shutil, sys; os.chdir(sys.argv[1]); shutil.rmtree(sys.argv[1]); "
            "from scripts.txn_data_harness.cli import main; "
            "sys.exit(main(['prune', '--older-than', '1d']))")
    run = _exec(["-c", code, str(gone)], tmp_path, _env())
    # The folder is gone before the import, so the rule cannot read it.
    _one_line_stop(run)
    assert "current folder" in run.stderr, run.stderr


def test_plugin_cache_copy_stops_in_one_line(tmp_path: Path) -> None:
    import shutil
    copy = tmp_path / "plugins" / "cache" / "m" / "p" / "v1"
    scripts = REPO_ROOT / "scripts"
    package = scripts / "txn_data_harness"
    # The CLI and its shared helpers are enough to exercise a plugin install.
    # Avoid traversing unrelated tools, their environments and runtime output.
    files = [scripts / name for name in ("_output_root.py", "usage_tools_check.py",
                                        "sf_errors.py", "soql_literal.py")]
    files.extend(package.glob("*.py"))
    files.extend((package / "handlers").glob("*.py"))
    for source in files:
        target = copy / "scripts" / source.relative_to(scripts)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, target)
    run = _run(["scripts.txn_data_harness.cli", "prune", "--older-than", "1d"], copy,
               PYTHONPATH=str(copy))
    _one_line_stop(run)
    assert "RLM_OUTPUT_ROOT" in run.stderr, run.stderr
    assert not (copy / "scripts" / "txn_data_harness" / "out").exists()


def test_unusable_dir_cannot_be_pruned(tmp_path: Path) -> None:
    code = GUARD + ("import datetime as dt; from scripts.txn_data_harness import manifests as m; "
            "m.prune_old_runs(dt.timedelta(days=1), dry_run=False)")
    (tmp_path / "f").write_text("x", encoding="utf-8")
    run = _exec(["-c", code], tmp_path,
                _env(RLM_OUTPUT_ROOT=str(tmp_path / "f" / "x")))
    assert run.returncode != 0 and "cannot choose a folder" in run.stderr, run.stderr


# -- the folder must be proven writable before any org call --------------------------------
# Only commands that start NEW runs write here. `step` and `unapply` save back to the manifest
# file they were given and check that file instead: test_resume_writes_back.py.

CLI = "scripts.txn_data_harness.cli"
WRITERS = {  # command line -> exit code of "could not run, nothing written"
    "run": ([CLI, "run", "--target-org", "x"], 4),
    "q2c": ([CLI, "quote-to-cash", "--target-org", "x"], 4),
}


def _assert_refused(run: subprocess.CompletedProcess, code: int) -> None:
    assert run.returncode == code, (run.returncode, run.stdout, run.stderr)
    assert not run.reached_org, "the client was built or a program started before the folder check"
    lines = _errors(run)
    assert len(lines) == 1 and "Traceback" not in run.stderr, run.stderr
    assert "run files" in run.stderr, run.stderr


def test_file_named_scripts_stops_every_writer_before_any_org_call(tmp_path: Path) -> None:
    (tmp_path / "scripts").write_text("x", encoding="utf-8")
    for name, (args, code) in WRITERS.items():
        _assert_refused(_run(args, tmp_path), code)


def test_file_in_the_middle_of_the_path_stops_every_writer(tmp_path: Path) -> None:
    (tmp_path / "scripts").mkdir()
    (tmp_path / "scripts" / "txn_data_harness").write_text("x", encoding="utf-8")
    for name, (args, code) in WRITERS.items():
        _assert_refused(_run(args, tmp_path), code)


def test_folder_that_is_a_file_stops_every_writer(tmp_path: Path) -> None:
    out = tmp_path / "scripts" / "txn_data_harness" / "out"
    out.parent.mkdir(parents=True)
    out.write_text("x", encoding="utf-8")
    for name, (args, code) in WRITERS.items():
        _assert_refused(_run(args, tmp_path), code)


def test_read_only_parent_stops_every_writer(tmp_path: Path) -> None:
    if os.geteuid() == 0:
        import pytest
        pytest.skip("root can write anywhere")
    work = tmp_path / "work"
    work.mkdir()
    work.chmod(0o500)
    try:
        for name, (args, code) in WRITERS.items():
            _assert_refused(_run(args, work), code)
    finally:
        work.chmod(0o700)


def test_writer_creates_the_folder_when_it_can(tmp_path: Path) -> None:
    run = _run([CLI, "run", "--target-org", "x"], tmp_path)  # the folder is made first, then the stand-in client stops it
    assert (tmp_path / "scripts" / "txn_data_harness" / "out").is_dir(), run.stderr
    assert run.reached_org and run.returncode == 97, (run.returncode, run.stderr)  # stopped by the stub, not an org


def test_dry_run_writes_nothing(tmp_path: Path) -> None:
    (tmp_path / "scripts").write_text("x", encoding="utf-8")
    run = _run([CLI, "run", "--target-org", "x", "--dry-run"], tmp_path)
    assert "run files" not in run.stderr or run.returncode != 0
    assert (tmp_path / "scripts").is_file()


def _json_stdout(run: subprocess.CompletedProcess) -> dict:
    import json
    return json.loads(run.stdout)


def test_verify_json_uses_its_could_not_run_contract(tmp_path: Path) -> None:
    blocker = tmp_path / "f"
    blocker.write_text("x", encoding="utf-8")
    run = _run([CLI, "verify", "--target-org", "x", "--latest", "--json"], tmp_path,
               RLM_OUTPUT_ROOT=str(blocker / "sub"))
    assert run.returncode == 2, (run.stdout, run.stderr)
    body = _json_stdout(run)
    assert body["ok"] is False and "run files" in body["error"]


def test_verify_with_ids_does_not_need_the_folder(tmp_path: Path) -> None:
    (tmp_path / "scripts").write_text("x", encoding="utf-8")
    run = _run([CLI, "verify", "--target-org", "x", "--invoice-ids", "3ttAAAAAAAAAAAAAAA", "--json"],
               tmp_path)
    assert "run files" not in run.stdout + run.stderr, run.stderr


def test_commands_that_never_touch_manifests_do_not_need_the_folder(tmp_path: Path) -> None:
    blocker = tmp_path / "f"
    blocker.write_text("x", encoding="utf-8")
    run = _run([CLI, "credit-memo", "--target-org", "x", "--invoice", "3ttAAAAAAAAAAAAAAA"], tmp_path,
               RLM_OUTPUT_ROOT=str(blocker / "sub"))
    assert "run files" not in run.stderr, run.stderr
