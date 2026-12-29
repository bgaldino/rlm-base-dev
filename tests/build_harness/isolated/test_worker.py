from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

from scripts.build_harness.isolated import worker


IMAGE_ID = "sha256:" + "a" * 64


def _job_dir(root: Path, *, run_id: str = "run-" + "1" * 32) -> Path:
    root.mkdir()
    (root / "job.json").write_text(json.dumps({"run_id": run_id}), encoding="utf-8")
    (root / "scenario.json").write_text(json.dumps({"scenario": "ent-default"}), encoding="utf-8")
    source = root / "source"
    source.mkdir()
    (source / ".git").mkdir()
    (source / "cumulusci.yml").write_text("project: {}\n", encoding="utf-8")
    return root


def _image_info(*, user: str = "rlm", entrypoint=None) -> dict:
    return {
        "Id": IMAGE_ID,
        "Config": {
            "User": user,
            "Entrypoint": entrypoint or ["/usr/bin/tini", "--", "/usr/local/bin/rlm-entrypoint"],
            "Env": ["RLM_STATE_DIR=/home/rlm/.rlm-state"],
        },
    }


def _fake_docker(monkeypatch, *, user: str = "rlm", entrypoint=None):
    calls: list[tuple[str, ...]] = []
    labels: dict[str, str] = {}

    def fake(*args: str, timeout: int = worker._DOCKER_COMMAND_TIMEOUT) -> str:
        calls.append(args)
        if args[:2] == ("image", "inspect"):
            return json.dumps([_image_info(user=user, entrypoint=entrypoint)])
        if args[:2] == ("volume", "inspect"):
            if labels:
                return json.dumps([{"Labels": labels}])
            raise worker.WorkerError("not found")
        if args[:2] == ("container", "inspect"):
            return json.dumps([{"Config": {"Labels": labels}}])
        if args[:2] == ("volume", "create"):
            for index, value in enumerate(args[:-1]):
                if value == "--label":
                    key, label_value = args[index + 1].split("=", 1)
                    labels[key] = label_value
            return args[-1]
        return ""

    monkeypatch.setattr(worker, "_docker", fake)
    return calls, labels


def test_run_worker_runs_isolated_non_root_probe_and_persists_result(tmp_path, monkeypatch):
    job_dir = _job_dir(tmp_path / "job")
    calls, _ = _fake_docker(monkeypatch)
    seen: dict[str, object] = {}

    def run_container(command: list[str], timeout: int) -> str:
        seen["command"] = command
        seen["timeout"] = timeout
        source = next(arg for arg in command if "dst=/input," in arg)
        shared = Path(source.split("src=", 1)[1].split(",dst=", 1)[0])
        assert (shared / "probe.py").read_bytes() == Path(worker.__file__).with_name("probe.py").read_bytes()
        return 'tool output\n{"run_id":"run-' + "1" * 32 + '","status":"passed","steps":3}\n'

    monkeypatch.setattr(worker, "_run_container", run_container)
    result = worker.run_worker(job_dir, "rlm-base:test", timeout=77)

    assert result == {"run_id": "run-" + "1" * 32, "status": "passed", "steps": 3, "image_id": IMAGE_ID}
    assert json.loads((job_dir / "report.json").read_text()) == result
    command = seen["command"]
    assert isinstance(command, list)
    assert "--network" in command and command[command.index("--network") + 1] == "none"
    assert "--user" in command and command[command.index("--user") + 1] == "rlm"
    assert "--init" not in command
    assert "--memory" in command and command[command.index("--memory") + 1] == "850m"
    assert "--cpus" in command and command[command.index("--cpus") + 1] == "1"
    assert "--shm-size" in command and command[command.index("--shm-size") + 1] == "512m"
    assert command[-4:] == [
        IMAGE_ID,
        "bash",
        "-c",
        "exec python3 /input/probe.py /input/job.json /input/scenario.json",
    ]
    mounts = [command[index + 1] for index, value in enumerate(command[:-1]) if value == "--mount"]
    bind_mounts = [mount for mount in mounts if mount.startswith("type=bind,")]
    assert len(bind_mounts) == 2
    input_mount = next(mount for mount in bind_mounts if "dst=/input," in mount)
    assert "readonly" in input_mount
    assert str(job_dir / "job.json") not in input_mount
    assert str(job_dir / "scenario.json") not in input_mount
    assert any(args[:2] == ("volume", "create") for args in calls)
    assert any(args[:2] == ("volume", "rm") for args in calls)


@pytest.mark.parametrize(
    ("user", "entrypoint"),
    [
        ("root", None),
        ("", None),
        ("rlm", ["/bin/sh", "-c"]),
    ],
)
def test_run_worker_rejects_incompatible_image_before_creating_state(tmp_path, monkeypatch, user, entrypoint):
    job_dir = _job_dir(tmp_path / "job")
    calls, _ = _fake_docker(monkeypatch, user=user, entrypoint=entrypoint)

    with pytest.raises(worker.WorkerError, match="image|non-root|entrypoint"):
        worker.run_worker(job_dir, "bad-image")

    assert not any(args[:2] == ("volume", "create") for args in calls)
    assert json.loads((job_dir / "report.json").read_text())["status"] == "failed"


@pytest.mark.parametrize(
    ("run_id", "message"),
    [("run-UPPER", "invalid run_id"), ("run-" + "a" * 31, "invalid run_id")],
)
def test_run_worker_rejects_bad_job_id_and_records_failure(tmp_path, monkeypatch, run_id, message):
    job_dir = _job_dir(tmp_path / "job", run_id=run_id)
    calls, _ = _fake_docker(monkeypatch)

    with pytest.raises(worker.WorkerError, match=message):
        worker.run_worker(job_dir, "rlm-base:test")

    assert not any(args[:2] == ("volume", "create") for args in calls)


@pytest.mark.parametrize(
    "stdout",
    [
        "",
        "not json\n",
        '["not", "an object"]\n',
        '{"run_id":"run-' + "2" * 32 + '","status":"passed"}\n',
        '{"run_id":"run-' + "1" * 32 + '","status":"failed"}\n',
    ],
)
def test_run_worker_fails_closed_on_invalid_probe_output(tmp_path, monkeypatch, stdout):
    job_dir = _job_dir(tmp_path / "job")
    _fake_docker(monkeypatch)
    monkeypatch.setattr(worker, "_run_container", lambda command, timeout: stdout)

    with pytest.raises(worker.WorkerError):
        worker.run_worker(job_dir, "rlm-base:test")

    assert json.loads((job_dir / "report.json").read_text())["status"] == "failed"


def test_run_worker_rejects_non_clone_source(tmp_path, monkeypatch):
    job_dir = _job_dir(tmp_path / "job")
    (job_dir / "source" / ".git").rmdir()
    calls, _ = _fake_docker(monkeypatch)

    with pytest.raises(worker.WorkerError, match="regular clone"):
        worker.run_worker(job_dir, "rlm-base:test")

    assert not any(args[:2] == ("image", "inspect") for args in calls)


def test_run_container_enforces_timeout_and_reports_timeout(monkeypatch):
    class HungProcess:
        pid = 1234
        returncode = None

        def __init__(self):
            self.communicates = 0

        def communicate(self, timeout=None):
            self.communicates += 1
            if self.communicates == 1:
                raise subprocess.TimeoutExpired("docker run", timeout)
            return "", ""

    monkeypatch.setattr(worker.subprocess, "Popen", lambda *args, **kwargs: HungProcess())
    monkeypatch.setattr(worker.os, "killpg", lambda *args: None)

    with pytest.raises(worker.WorkerError, match="timed out after 8 seconds"):
        worker._run_container(["docker", "run"], 8)


@pytest.mark.parametrize("resource", ["volume", "container"])
def test_never_remove_other_workers_resources(monkeypatch, resource):
    monkeypatch.setattr(worker, f"_{resource}_labels", lambda _: {"org.rlm-base.parallel.owner": "another"})
    monkeypatch.setattr(worker, "_docker", lambda *args: pytest.fail("unexpected Docker call"))
    with pytest.raises(worker.WorkerError, match="ownership label mismatch"):
        getattr(worker, f"_cleanup_{resource}")("shared-name", "ours")
