"""Image startup wiring that a worker relies on, run offline against a temporary home."""
import os
import stat
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]


def test_rlm_env_with_the_cci_key_is_owner_only(tmp_path):
    home = tmp_path / "home"
    home.mkdir()
    env_file = home / ".rlm-env"
    # An older startup left a world-readable file. Rewriting it must not keep that mode.
    env_file.write_text("stale\n")
    env_file.chmod(0o644)
    env = {"PATH": os.environ["PATH"], "HOME": str(home), "RLM_STATE_DIR": str(tmp_path / "state"),
           "RLM_BAKED_REPO": str(tmp_path)}
    subprocess.run(["bash", "-c", f'umask 022; . "{ROOT}/docker/setup-state.sh"'],
                   env=env, check=True, capture_output=True)
    assert stat.S_IMODE(env_file.stat().st_mode) == 0o600
    assert "CUMULUSCI_KEY=" in env_file.read_text()
    assert not (home / ".rlm-env.tmp").exists()
