"""Offline integration test for the isolated harness. Requires a local RLM image."""

import argparse
import hashlib
import json
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from scripts.build_harness.isolated import WORKER_LABEL  # noqa: E402
from scripts.build_harness.isolated.__main__ import smoke  # noqa: E402
from scripts.build_harness.isolated.spec import prepare_job  # noqa: E402


def host_fingerprints() -> dict[str, str]:
    """Hash the original files at paths the worker writes, without following links."""
    files = [ROOT / "cumulusci.yml"]
    paths = [ROOT / "unpackaged/pre/2_settings", ROOT / "unpackaged/post_ux",
             ROOT / "robot/rlm-base/results", *(ROOT / "datasets/sfdmu").rglob("reports")]
    for folder in paths:
        if folder.is_dir() and not folder.is_symlink():
            files.extend(folder.rglob("*"))
    result = {}
    for path in files:
        if path.is_file() and not path.is_symlink():
            with path.open("rb") as handle:
                result[str(path.relative_to(ROOT))] = hashlib.file_digest(handle, "sha256").hexdigest()
    return result


def check_timeout(job: Path, image: str) -> None:
    from scripts.build_harness.isolated.worker import WorkerError, run_worker

    try:
        run_worker(job, image, timeout=1)
    except WorkerError as exc:
        if "Worker timed out" not in str(exc):
            raise
    else:
        raise RuntimeError("Timeout fixture unexpectedly completed")
    if json.loads((job / "report.json").read_text())["status"] != "failed":
        raise RuntimeError("Timeout did not produce a failure report")
    check_cleanup(job)


def check_cleanup(job: Path) -> None:
    label = f"label={WORKER_LABEL}.run-id={job.name}"
    for command in (["container", "ls", "--all"], ["volume", "ls"]):
        remaining = subprocess.check_output(
            ["docker", *command, "--filter", label, "--quiet"], text=True, timeout=30,
        )
        if remaining.strip():
            raise RuntimeError(f"Worker left {command[0]} resources for {job.name}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--image", required=True, help="Installed Docker image tag or digest")
    parser.add_argument("--ref", default="HEAD", help="Local committed revision to test")
    parser.add_argument("--workers", choices=(1, 2), type=int, default=2)
    parser.add_argument("--scratch-parent", type=Path, default=Path.home(),
                        help="Docker-shared directory outside Git checkouts")
    parser.add_argument("--check-timeout", action="store_true",
                        help="Interrupt the first worker, verify cleanup, then retry normally")
    args = parser.parse_args()
    before = host_fingerprints()
    profiles = ("ent-default", "ent-lightweight")[:args.workers]
    with tempfile.TemporaryDirectory(dir=args.scratch_parent, prefix=".rlm-smoke-") as temp:
        jobs = [
            prepare_job(ROOT, Path(temp), ref=args.ref, scenario_id=profile,
                        dev_hub=f"offline-{n}", overrides={"analytics": n == 0})
            for n, profile in enumerate(profiles)
        ]
        try:
            if args.check_timeout:
                check_timeout(jobs[0], args.image)
            results = smoke(jobs, args.image)
            for idx, (job, result) in enumerate(zip(jobs, results)):
                proof = result["proof"]
                config = proof["configuration"]
                if config["nested_flag_decisions"]["analytics"] != (idx == 0):
                    raise RuntimeError("Worker loaded another scenario's nested analytics guard")
                for engine in ("selenium", "playwright"):
                    if proof["browsers"][engine + "_storage_marker"] != f"{job.name}-{engine}":
                        raise RuntimeError("Worker saw a foreign browser marker")
                if json.loads((job / "report.json").read_text()) != result:
                    raise RuntimeError("Saved worker report differs from the probe result")
                if result["run_id"] != job.name:
                    raise RuntimeError("Worker returned another job's report")
            overlap = min(r["finished_at"] for r in results) - max(r["started_at"] for r in results)
            if overlap <= 0:
                raise RuntimeError("Probe intervals did not overlap")
            if len({r["image_id"] for r in results}) != 1:
                raise RuntimeError("Image tag changed during the test")
            if host_fingerprints() != before:
                raise RuntimeError("Original checkout files changed during the test. Check for concurrent edits.")
        finally:
            for job in jobs:
                check_cleanup(job)
        print(json.dumps({"shared_seconds": overlap if len(jobs) > 1 else None,
                          "unchanged_host_files": len(before), "timeout_checked": args.check_timeout,
                          "reports": results}, indent=2))


if __name__ == "__main__":
    main()
