"""Transfer only synthetic scratch identities across a real offline Docker boundary."""

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from scripts.build_harness.isolated import WORKER_LABEL  # noqa: E402
from scripts.build_harness.isolated import _fake_sf, auth, worker  # noqa: E402
from scripts.build_harness.isolated.auth_pipe import transfer  # noqa: E402


def check_identity(command: list[str], alias: str, expected: str) -> None:
    result = subprocess.run(
        [*command, "data", "query", "--query", "SELECT Id FROM Organization",
         "--target-org", alias, "--json"],
        stdin=subprocess.DEVNULL, capture_output=True, timeout=20, env={},
    )
    if result.returncode or json.loads(result.stdout)["result"]["records"] != [{"Id": expected}]:
        raise RuntimeError("Unexpected simulated scratch identity")


def run(image: str, mode: str, host: Path, endpoint: str) -> dict:
    owner = uuid.uuid4().hex
    container = "rlm-auth-simulation-" + owner
    identity = "00D" + owner[:12]
    host_alias, worker_alias = f"offline-{mode}", "rlm-base__offline"
    host_cli = auth._cli(host)
    docker = shutil.which("docker")
    if not docker:
        raise RuntimeError("Docker is required")
    # The transfer subprocess receives an empty environment. Preserve just the
    # resolved local daemon address, never host credentials or a socket mount.
    prefix = [docker, "--host", endpoint, "exec", "-i", container, "python3", "-I"]
    worker_cli = [*prefix, "/fake_sf.py", "/tmp"]
    try:
        worker._docker(
            "run", "--detach", "--rm", "--pull", "never", "--name", container,
            "--label", f"{WORKER_LABEL}.owner={owner}", "--network", "none",
            "--user", "rlm", "--read-only", "--tmpfs", "/tmp:rw,nosuid,noexec,mode=1777",
            "--log-driver", "none", "--entrypoint", "/usr/bin/tini",
            "--mount", f"type=bind,src={Path(_fake_sf.__file__).resolve()},dst=/fake_sf.py,readonly",
            image, "--", "sleep", "120",
        )
        # Seed only the creator. Neither side can see the other's registry.
        initial = {"id": identity, "exportable": True, "session": 1}
        if mode == "host":
            state = _fake_sf.read(host)
            state["aliases"][host_alias] = initial
            _fake_sf.save(host, state)
        seed = {"aliases": {worker_alias: initial} if mode == "worker" else {}, "deny_refresh": False}
        subprocess.run(
            [*prefix, "-c", "import sys,pathlib; pathlib.Path('/tmp/registry.json').write_text(sys.stdin.read())"],
            input=json.dumps(seed), text=True, check=True, capture_output=True, env={}, timeout=20,
        )
        if mode == "host":
            transfer(host_cli, worker_cli, host_alias, worker_alias, timeout=20)
        else:
            transfer(worker_cli, host_cli, worker_alias, host_alias, timeout=20)
        check_identity(worker_cli, worker_alias, identity)
        check_identity(host_cli, host_alias, identity)
    finally:
        worker._cleanup_container(container, owner)
    if worker._container_labels(container) is not None:
        raise RuntimeError("Worker still exists")
    state = _fake_sf.read(host)
    state["aliases"][host_alias]["session"] = 0
    _fake_sf.save(host, state)
    check_identity(host_cli, host_alias, identity)
    if _fake_sf.read(host)["aliases"][host_alias]["session"] != 2:
        raise RuntimeError("Synthetic host refresh failed")
    return {"mode": mode, "status": "passed", "worker_removed": True, "simulated_refresh": True}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--image", required=True)
    args = parser.parse_args()
    endpoint = os.environ.get("DOCKER_HOST") or worker._docker(
        "context", "inspect", "--format", "{{.Endpoints.docker.Host}}"
    )
    if not endpoint.startswith("unix:///"):
        raise RuntimeError("Only a local Docker socket is supported")
    image = worker._inspect_image(args.image)
    with tempfile.TemporaryDirectory(prefix="rlm-auth-test-") as temp:
        host = Path(temp) / "host"
        auth._init_registry(host, "offline")
        results = [run(image, mode, host, endpoint) for mode in auth.MODES]
    print(json.dumps({"simulation": True, "image_id": image, "trials": results}, indent=2))


if __name__ == "__main__":
    main()
