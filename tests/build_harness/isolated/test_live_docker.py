from __future__ import annotations

import json
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

from scripts.build_harness.isolated import live_docker


OWNER = "owner-test"
RUN = "run-" + "a" * 32
IMAGE_ID = "sha256:" + "b" * 64


def completed(stdout="", returncode=0):
    return SimpleNamespace(stdout=stdout, stderr="private detail", returncode=returncode)


def docker(monkeypatch, handler):
    monkeypatch.setattr(live_docker.shutil, "which", lambda _: "/usr/local/bin/docker")
    monkeypatch.setattr(live_docker.Path, "resolve", lambda self, *args, **kwargs: Path(str(self)))
    def with_context(args, **kwargs):
        if args[1:3] == ["context", "inspect"]:
            return completed(json.dumps("unix:///tmp/docker.sock"))
        return handler(args, **kwargs)
    monkeypatch.setattr(live_docker.subprocess, "run", with_context)
    return live_docker.Docker("colima-builds")


def test_context_is_pinned_to_local_unix_socket(monkeypatch):
    calls = []

    def run(args, **kwargs):
        calls.append(args)
        return completed(json.dumps("unix:///tmp/docker.sock"))

    instance = docker(monkeypatch, run)
    assert instance.endpoint == "unix:///tmp/docker.sock"
    with pytest.raises(live_docker.DockerError):
        live_docker.Docker("bad;context")


def test_context_rejects_remote_or_malformed_endpoint(monkeypatch):
    monkeypatch.setattr(live_docker.shutil, "which", lambda _: "/usr/local/bin/docker")
    monkeypatch.setattr(live_docker.Path, "resolve", lambda self, *args, **kwargs: Path(str(self)))
    monkeypatch.setattr(live_docker.subprocess, "run", lambda *_args, **_kwargs: completed(json.dumps("tcp://host:2375")))
    with pytest.raises(live_docker.DockerError, match="Unix socket"):
        live_docker.Docker("remote")


def test_image_requires_pinned_rlm_image(monkeypatch):
    config = {"User": "rlm", "Entrypoint": ["/usr/bin/tini", "--", "/usr/local/bin/rlm-entrypoint"],
              "Env": ["RLM_STATE_DIR=/home/rlm/.rlm-state"]}
    info = [{"Id": IMAGE_ID, "Config": config}]
    instance = docker(monkeypatch, lambda *_args, **_kwargs: completed(json.dumps(info)))
    assert instance.image(IMAGE_ID) == IMAGE_ID
    with pytest.raises(live_docker.DockerError, match="Pin"):
        instance.image("rlm-worker:latest")


def test_capacity_and_occupied_are_read_only(monkeypatch):
    responses = iter([completed(json.dumps({"NCPU": 4, "MemTotal": 10 * 1024**3})), completed("one\ntwo\n"), completed("two\n")])
    instance = docker(monkeypatch, lambda *_args, **_kwargs: next(responses))
    assert instance.capacity() == (4, 10240)
    assert instance.occupied() == 2


def test_start_uses_only_expected_mounts_and_resource_limits(monkeypatch, tmp_path):
    (tmp_path / "work").mkdir()
    (tmp_path / "scenario.json").write_text("{}")
    calls = []
    inspect_count = 0

    def run(args, **kwargs):
        nonlocal inspect_count
        calls.append(args)
        if "container" in args and "inspect" in args:
            inspect_count += 1
            if inspect_count == 1:
                value = completed("", 1)
                value.stderr = "Error: No such container"
                return value
            return completed(json.dumps([{"Id": "c" * 64, "Config": {"Labels": {
                "org.rlm-base.parallel.owner": OWNER, "org.rlm-base.parallel.run-id": RUN}},
                "State": {"Running": True}}]))
        return completed("container-id")

    instance = docker(monkeypatch, run)
    job = {"run_id": RUN}
    assert instance.start(tmp_path, job, IMAGE_ID, OWNER) == "c" * 64
    args = calls[1]
    assert "org.rlm-base.isolated.owner=" + OWNER in args
    assert "org.rlm-base.isolated.run-id=" + RUN in args
    assert args[args.index("--cap-drop") + 1] == "ALL"
    assert args[args.index("--security-opt") + 1] == "no-new-privileges"
    assert "--cpus" in args and args[args.index("--cpus") + 1] == "2"
    assert "--memory" in args and args[args.index("--memory") + 1] == "4g"
    assert "--shm-size" in args and args[args.index("--shm-size") + 1] == "1g"
    assert sum(1 for x in args if x == "--mount") == 2
    assert not any("volume" in x for x in args)
    assert "--detach" in args
    # A killed worker must not leave its writable layer (and ~/.rlm-env) behind,
    # and temporary data plans with an access token must live in memory only.
    assert "--rm" in args
    tmpfs = [args[i + 1] for i, x in enumerate(args) if x == "--tmpfs"]
    assert any(t.startswith("/tmp:") for t in tmpfs)
    assert any(t.startswith("/home/rlm/.rlm-state:") for t in tmpfs)


def test_worker_sf_and_remove_fail_closed_on_owner_mismatch(monkeypatch):
    info = [{"Config": {"Labels": {"org.rlm-base.parallel.owner": "someone-else",
                                   "org.rlm-base.parallel.run-id": RUN}}, "State": {"Running": True}}]
    instance = docker(monkeypatch, lambda *_args, **_kwargs: completed(json.dumps(info)))
    job = {"run_id": RUN}
    with pytest.raises(live_docker.DockerError, match="ownership"):
        instance.worker_sf(job, OWNER)
    with pytest.raises(live_docker.DockerError, match="ownership"):
        instance.remove(job, OWNER)


def test_exec_does_not_include_host_environment_or_leak_errors(monkeypatch):
    info = [{"Config": {"Labels": {"org.rlm-base.parallel.owner": OWNER,
                                   "org.rlm-base.parallel.run-id": RUN}}, "State": {"Running": True}}]
    calls = []

    def run(args, **kwargs):
        calls.append((args, kwargs))
        if "inspect" in args:
            return completed(json.dumps(info))
        return completed("secret", 1)

    instance = docker(monkeypatch, run)
    with pytest.raises(live_docker.DockerError) as error:
        instance.exec({"run_id": RUN}, OWNER, ["true"], "payload")
    assert "private detail" not in str(error.value)
    assert calls[-1][1]["env"] == {}
    assert calls[-1][1]["input"] == "payload"
    assert calls[-1][1]["timeout"] == 60
    with pytest.raises(live_docker.DockerError):
        instance.exec({"run_id": RUN}, OWNER, ["true"], timeout=600)
    assert calls[-1][1]["timeout"] == 600


def test_launch_marks_attempt_and_uses_resume_for_later_attempt(monkeypatch):
    info = [{"Config": {"Labels": {"org.rlm-base.parallel.owner": OWNER,
                                   "org.rlm-base.parallel.run-id": RUN}}, "State": {"Running": True}}]
    calls = []

    def run(args, **kwargs):
        calls.append(args)
        return completed(json.dumps(info)) if "inspect" in args else completed()

    instance = docker(monkeypatch, run)
    # Command-only schedules can live in the checkpoint without a job default.
    instance.launch({"run_id": RUN, "scenario_id": "Dev-A"}, OWNER, 2, no_stop_after_step=True)
    args = calls[-1]
    assert "-d" in args
    assert args[-4:] == ["resume", "2", "clear", ""]
    assert ".harness/attempt-$attempt.console" in args[args.index("-c") + 1]


def test_metrics_parses_cgroup_v2_values(monkeypatch):
    info = [{"Config": {"Labels": {"org.rlm-base.parallel.owner": OWNER,
                                   "org.rlm-base.parallel.run-id": RUN}}, "State": {"Running": True}}]
    raw = "1048576\n2097152\noom 0\noom_kill 2\nusage_usec 5000000\nuser_usec 4000000\nsystem_usec 1000000\n"
    instance = docker(monkeypatch, lambda args, **kwargs: completed(json.dumps(info)) if "inspect" in args else completed(raw))
    assert instance.metrics({"run_id": RUN}, OWNER) == {"ram_mib": 1, "peak_mib": 2, "oom_kills": 2, "cpu_seconds": 5.0}


@pytest.mark.parametrize("label", ["org.rlm-base.isolated", "org.rlm-base.parallel"])
def test_dispose_by_exact_id_for_both_label_families(monkeypatch, label):
    instance = docker(monkeypatch, lambda *_args, **_kwargs: completed())
    info = {"Id": "owned-id", "Config": {"Labels": {label + ".owner": OWNER, label + ".run-id": RUN}}}
    calls = []
    monkeypatch.setattr(instance, "_inspect", lambda name: None if name == "owned-id" else info)
    monkeypatch.setattr(instance, "_run", lambda *args: calls.append(args))
    instance.remove({"run_id": RUN}, OWNER)
    assert calls == [("rm", "--force", "owned-id")]


def test_worker_cannot_overwrite_a_cleanup_claim(monkeypatch, tmp_path):
    # Run the actual worker shell with a local stand-in for its private env.
    # Simulate cleanup winning immediately after the shell's existence check.
    worker = object.__new__(live_docker.Docker)
    monkeypatch.setattr(worker, "_owned", lambda *args, **kwargs: (RUN, "worker"))
    commands = []
    monkeypatch.setattr(worker, "_run", lambda *args, **kwargs: commands.append(args))
    worker.launch({"run_id": RUN, "scenario_id": "small"}, OWNER, 1)
    command = list(commands[0][commands[0].index("bash"):])
    (tmp_path / ".rlm-env").write_text("fixture")
    command[2] = command[2].replace("/home/rlm/.rlm-env", ".rlm-env").replace(
        "start_time=$(date", 'echo cancelled > "$started"\nstart_time=$(date'
    )
    result = subprocess.run(command, cwd=tmp_path, capture_output=True)
    assert result.returncode == 1
    assert (tmp_path / ".harness/attempt-1.started").read_text().strip() == "cancelled"
    assert not (tmp_path / ".harness/attempt-1.console").exists()


def test_prune_distinguishes_an_idle_service_from_a_detached_build(monkeypatch):
    worker = docker(monkeypatch, lambda *a, **kw: completed())
    job = {"run_id": RUN}
    info = {"Id": "verified-id", "Config": {"Labels": {
        "org.rlm-base.isolated.owner": OWNER, "org.rlm-base.isolated.run-id": RUN}},
        "State": {"Status": "running"}}
    monkeypatch.setattr(worker, "_inspect", lambda name: info)
    monkeypatch.setattr(worker, "_run", lambda *args: "PID COMMAND\n1 tini\n2 sleep")
    assert worker.idle_worker(job, OWNER) == "verified-id"
    monkeypatch.setattr(worker, "_run", lambda *args: "PID COMMAND\n1 tini\n2 sleep\n3 bash\n4 python3")
    with pytest.raises(BlockingIOError):
        worker.idle_worker(job, OWNER)
    with pytest.raises(live_docker.DockerError):
        worker.idle_worker(job, "different")
    info["State"]["Status"] = "exited"
    assert worker.idle_worker(job, OWNER) == "verified-id"


def test_forced_removal_checks_exact_idle_container_again(monkeypatch):
    worker = docker(monkeypatch, lambda *a, **kw: completed())
    removed = []
    monkeypatch.setattr(worker, "_remove_id", removed.append)
    monkeypatch.setattr(worker, "idle_worker", lambda job, owner, record=None: "original")
    with pytest.raises(live_docker.DockerError, match="changed"):
        worker.remove({"run_id": RUN}, OWNER, idle_id="different")
    assert not removed
    worker.remove({"run_id": RUN}, OWNER, idle_id="original")
    assert removed == ["original"]


def _engine_worker(monkeypatch, engine, info):
    worker = docker(monkeypatch, lambda *a, **kw: completed())
    removed = []
    monkeypatch.setattr(worker, "_run", lambda *args, **kwargs: engine if args[0] == "info" else "")
    monkeypatch.setattr(worker, "_inspect", lambda name: info)
    monkeypatch.setattr(worker, "_remove_id", removed.append)
    return worker, removed


def test_missing_worker_on_a_repointed_context_is_unknown_not_absent(monkeypatch):
    # The context name matches, but it now reaches another engine with no such container.
    record = {"version": 3, "daemon_id": "engine-a", "container_id": "c" * 64}
    worker, removed = _engine_worker(monkeypatch, "engine-b", None)
    with pytest.raises(live_docker.DockerError, match="different engine"):
        worker.idle_worker({"run_id": RUN}, OWNER, record=record)
    with pytest.raises(live_docker.DockerError, match="different engine"):
        worker.remove({"run_id": RUN}, OWNER, record=record)
    assert not removed
    # On the engine that launched it, a missing worker really is gone.
    worker, removed = _engine_worker(monkeypatch, "engine-a", None)
    assert worker.idle_worker({"run_id": RUN}, OWNER, record=record) is None
    worker.remove({"run_id": RUN}, OWNER, record=record)
    assert not removed


def test_unrecorded_or_replaced_worker_is_unknown(monkeypatch):
    labels = {"org.rlm-base.isolated.owner": OWNER, "org.rlm-base.isolated.run-id": RUN}
    other = {"Id": "d" * 64, "Config": {"Labels": labels}, "State": {"Status": "exited"}}
    worker, removed = _engine_worker(monkeypatch, "engine-a", other)
    with pytest.raises(live_docker.DockerError, match="differs"):
        worker.remove({"run_id": RUN}, OWNER, record={"version": 3, "daemon_id": "engine-a",
                                                      "container_id": "c" * 64})
    assert not removed
    # A state written before engine IDs were recorded cannot prove absence.
    worker, _ = _engine_worker(monkeypatch, "engine-a", None)
    with pytest.raises(live_docker.DockerError, match="Cannot tie"):
        worker.idle_worker({"run_id": RUN}, OWNER, record={"version": 2})
    # A current state with no engine never reached container start.
    assert worker.idle_worker({"run_id": RUN}, OWNER, record={"version": 3}) is None


def test_engine_id_must_be_reported(monkeypatch):
    worker, _ = _engine_worker(monkeypatch, "", None)
    with pytest.raises(live_docker.DockerError, match="engine ID"):
        worker.engine_id()


def test_renamed_worker_is_found_by_its_recorded_container_id(monkeypatch):
    # The worker was renamed after launch. Its original name is free on the same engine.
    labels = {"org.rlm-base.isolated.owner": OWNER, "org.rlm-base.isolated.run-id": RUN}
    container = "c" * 64
    info = {"Id": container, "Config": {"Labels": labels}, "State": {"Status": "exited"}}
    record = {"version": 3, "daemon_id": "engine-a", "container_id": container}
    worker, removed = _engine_worker(monkeypatch, "engine-a", None)
    looked_up = []

    def inspect(name):
        looked_up.append(name)
        return info if name == container else None

    monkeypatch.setattr(worker, "_inspect", inspect)
    assert worker.idle_worker({"run_id": RUN}, OWNER, record=record) == container
    assert looked_up[0] == container
    # Cleanup must remove the kept worker, not report it gone.
    worker.remove({"run_id": RUN}, OWNER, record=record)
    assert removed == [container]
    # Without a recorded ID the name is still the lookup.
    looked_up.clear()
    assert worker.idle_worker({"run_id": RUN}, OWNER, record={"version": 3}) is None
    assert looked_up == ["rlm-build-" + RUN[4:]]
