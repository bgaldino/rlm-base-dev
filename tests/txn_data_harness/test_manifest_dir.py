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
