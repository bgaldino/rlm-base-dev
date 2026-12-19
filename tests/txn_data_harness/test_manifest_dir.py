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
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
CODE = "from scripts.txn_data_harness.manifests import MANIFEST_DIR; print(MANIFEST_DIR)"


def _manifest_dir(cwd: Path, **extra: str) -> str:
    env = {k: v for k, v in os.environ.items() if k != "RLM_OUTPUT_ROOT"}
    env["PYTHONPATH"] = str(REPO_ROOT)
    env.update(extra)
    run = subprocess.run([sys.executable, "-c", CODE], cwd=cwd, env=env,
                         capture_output=True, text=True)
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
    env = {k: v for k, v in os.environ.items() if k != "RLM_OUTPUT_ROOT"}
    env["PYTHONPATH"] = str(REPO_ROOT)
    env.update(extra)
    return subprocess.run([sys.executable, "-m", *args], cwd=cwd, env=env,
                          capture_output=True, text=True)


def _one_line_stop(run: subprocess.CompletedProcess) -> None:
    lines = [ln for ln in run.stderr.splitlines() if ln.strip()]
    assert run.returncode != 0, run.stdout
    assert len(lines) == 1 and "Traceback" not in run.stderr, run.stderr


def test_uncreatable_output_root_stops_every_entry_point_in_one_line(tmp_path: Path) -> None:
    blocker = tmp_path / "file"
    blocker.write_text("x", encoding="utf-8")
    bad = str(blocker / "sub")
    for args in (["scripts.txn_data_harness.cli", "prune", "--older-than", "1d"],
                 ["scripts.txn_data_harness.cli", "inspect", "--latest"],
                 ["scripts.txn_data_harness.generate", "--org", "x", "--dry-run"]):
        run = _run(args, tmp_path, RLM_OUTPUT_ROOT=bad)
        if "usage:" in run.stderr:  # an argument spelled wrongly would hide the check
            raise AssertionError(run.stderr)
        _one_line_stop(run)
        assert bad in run.stderr, run.stderr


def test_deleted_current_folder_stops_in_one_line(tmp_path: Path) -> None:
    gone = tmp_path / "gone"
    gone.mkdir()
    code = ("import os, shutil, sys; os.chdir(sys.argv[1]); shutil.rmtree(sys.argv[1]); "
            "from scripts.txn_data_harness.cli import main; "
            "sys.exit(main(['prune', '--older-than', '1d']))")
    env = {k: v for k, v in os.environ.items() if k != "RLM_OUTPUT_ROOT"}
    env["PYTHONPATH"] = str(REPO_ROOT)
    run = subprocess.run([sys.executable, "-c", code, str(gone)], cwd=tmp_path, env=env,
                         capture_output=True, text=True)
    # The folder is gone before the import, so the rule cannot read it.
    _one_line_stop(run)
    assert "current folder" in run.stderr, run.stderr


def test_plugin_cache_copy_stops_in_one_line(tmp_path: Path) -> None:
    import shutil
    copy = tmp_path / "plugins" / "cache" / "m" / "p" / "v1"
    shutil.copytree(REPO_ROOT / "scripts", copy / "scripts",
                    ignore=shutil.ignore_patterns("__pycache__", "out"))
    run = _run(["scripts.txn_data_harness.cli", "prune", "--older-than", "1d"], copy,
               PYTHONPATH=str(copy))
    _one_line_stop(run)
    assert "RLM_OUTPUT_ROOT" in run.stderr, run.stderr
    assert not (copy / "scripts" / "txn_data_harness" / "out").exists()


def test_unusable_dir_cannot_be_pruned(tmp_path: Path) -> None:
    code = ("import datetime as dt; from scripts.txn_data_harness import manifests as m; "
            "m.prune_old_runs(dt.timedelta(days=1), dry_run=False)")
    env = {k: v for k, v in os.environ.items() if k != "RLM_OUTPUT_ROOT"}
    env.update(PYTHONPATH=str(REPO_ROOT), RLM_OUTPUT_ROOT=str(tmp_path / "f" / "x"))
    (tmp_path / "f").write_text("x", encoding="utf-8")
    run = subprocess.run([sys.executable, "-c", code], cwd=tmp_path, env=env,
                         capture_output=True, text=True)
    assert run.returncode != 0 and "cannot choose a folder" in run.stderr, run.stderr
