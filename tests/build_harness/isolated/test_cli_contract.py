import json

from scripts.build_harness.isolated import __main__ as cli
import pytest


def test_json_success_is_enveloped_and_signup_workers_remain(monkeypatch, capsys):
    seen = {}

    def coordinate(jobs, **options):
        seen.update(options)
        return [{"status": "ready", "run_id": "run-1"}]

    import scripts.build_harness.isolated.live as live
    monkeypatch.setattr(live, "coordinate", coordinate)
    code = cli.main(["check", "job", "--context", "ctx", "--image", "image",
                     "--format", "json", "--signup-workers", "2"])

    assert code == 0
    assert json.loads(capsys.readouterr().out) == {
        "ok": True, "result": [{"status": "ready", "run_id": "run-1"}]
    }
    assert seen["signup_workers"] == 2
    assert "host_create" not in seen


@pytest.mark.parametrize(
    ("result", "code", "kind"),
    [
        ([{"status": "paused"}], 4, "paused"),
        ([{"status": "failed"}], 10, "failed"),
        ([{"status": "cleanup_failed"}], 50, "recovery_needed"),
        ([{"status": "detached"}], 50, "recovery_needed"),
    ],
)
def test_json_result_status_codes(monkeypatch, capsys, result, code, kind):
    import scripts.build_harness.isolated.live as live
    monkeypatch.setattr(live, "coordinate", lambda *args, **kwargs: result)
    actual = cli.main(["run", "job", "--context", "ctx", "--image", "image",
                       "--allow-create", "--format", "json"])

    payload = json.loads(capsys.readouterr().out)
    assert actual == code
    assert payload["ok"] is False
    assert payload["error"]["code"] == code
    assert payload["error"]["type"] == kind


def test_hub_capacity_error_has_stable_redacted_json(monkeypatch, capsys):
    import scripts.build_harness.isolated.live as live

    def fail(*args, **kwargs):
        raise live.HubCapacityError("token=never-print-this")

    monkeypatch.setattr(live, "coordinate", fail)
    code = cli.main(["check", "job", "--context", "ctx", "--image", "image", "--format", "json"])
    output = capsys.readouterr().out
    assert code == 40
    assert "never-print-this" not in output
    error = json.loads(output)["error"]
    assert error["code"] == 40
    assert error["type"] == "hub_full"
    assert error["message"] == "Dev Hub scratch capacity is unavailable."
    assert error["job_key"] == "job"
    assert error["next_command"].startswith("python -m scripts.build_harness.isolated check job ")


def test_resume_blocked_error_uses_code_30(monkeypatch, capsys):
    import scripts.build_harness.isolated.live as live

    def fail(*args, **kwargs):
        raise live.ResumeBlockedError("specific private detail")

    monkeypatch.setattr(live, "coordinate", fail)
    code = cli.main(["resume", "job", "--context", "ctx", "--format", "json"])
    payload = json.loads(capsys.readouterr().out)
    assert code == 30
    assert payload["error"]["type"] == "resume_blocked"
    assert "specific private detail" not in json.dumps(payload)


def test_legacy_success_output_remains_a_list(monkeypatch, capsys):
    import scripts.build_harness.isolated.live as live
    result = [{"status": "ready", "run_id": "run-1"}]
    monkeypatch.setattr(live, "coordinate", lambda *args, **kwargs: result)

    code = cli.main(["check", "job", "--context", "ctx", "--image", "image"])

    assert code == 0
    assert json.loads(capsys.readouterr().out) == result


def test_host_create_and_smoke_commands_are_removed(capsys):
    code = cli.main(["check", "job", "--context", "ctx", "--image", "image", "--host-create"])
    assert code == 20
    assert "unrecognized" in capsys.readouterr().err

    assert cli.main(["smoke", "job", "--image", "image"]) == 20
    assert "invalid choice" in capsys.readouterr().err


def test_validation_json_code_is_20(capsys):
    code = cli.main(["check", "job", "--context", "ctx", "--image", "image", "--format", "json",
                     "--workers", "9"])
    assert code == 20
    assert json.loads(capsys.readouterr().out)["error"]["code"] == 20


def test_mixed_paused_and_failed_is_failed_and_keeps_rows(monkeypatch, capsys):
    import scripts.build_harness.isolated.live as live
    rows = [{"run_id": "run-a", "status": "paused"}, {"run_id": "run-b", "status": "failed"}]
    monkeypatch.setattr(live, "coordinate", lambda *args, **kwargs: rows)
    code = cli.main(["run", "job-a", "job-b", "--context", "ctx", "--image", "image",
                     "--allow-create", "--format", "json"])
    error = json.loads(capsys.readouterr().out)["error"]
    assert code == 10
    assert error["results"] == rows
    assert error["job_key"] == "run-b"
    assert "status job-b" in error["next_command"]


def test_recoverable_result_uses_code_50(monkeypatch, capsys):
    import scripts.build_harness.isolated.live as live
    monkeypatch.setattr(live, "coordinate", lambda *args, **kwargs: [{"run_id": "run-a", "status": "recoverable"}])
    code = cli.main(["recover", "job-a", "--context", "ctx", "--format", "json"])
    error = json.loads(capsys.readouterr().out)["error"]
    assert code == 50
    assert error["type"] == "recovery_needed"
    assert "recover job-a" in error["next_command"]


def test_unresolved_signup_recommends_inspection_before_recovery(monkeypatch, capsys):
    import scripts.build_harness.isolated.live as live
    result = live._result(dict(run_id="run-a", status="recoverable", host_create=True,
                               signup_started_at="2026-01-01T00:00:00Z"))
    monkeypatch.setattr(live, "coordinate", lambda *args, **kwargs: [result])
    code = cli.main(["recover", "job-a", "--context", "ctx", "--format", "json"])
    error = json.loads(capsys.readouterr().out)["error"]
    assert code == 50
    assert "status job-a" in error["next_command"]


def test_status_table_shows_expiration(monkeypatch, capsys):
    import scripts.build_harness.isolated.launcher as launcher
    monkeypatch.setattr(launcher, "statuses", lambda *args: [{
        "run_id": "run-a", "status": "passed", "updated": 0,
        "expiration": "2027-01-04T00:00:00Z", "next_action": "Open the verified org.",
    }])
    code = cli.main(["status", "--format", "table"])
    table = capsys.readouterr().out
    assert code == 0
    assert "EXPIRY" in table
    assert "2027-01-04T00:00:00Z" in table
    assert "run-a" in table


def test_status_wait_for_target_polls_until_match(monkeypatch, capsys):
    import scripts.build_harness.isolated.launcher as launcher
    calls = iter([[{"run_id": "run-a", "status": "running"}],
                  [{"run_id": "run-a", "status": "passed"}]])
    monkeypatch.setattr(launcher, "statuses", lambda *args: next(calls))
    monkeypatch.setattr(cli.time, "sleep", lambda seconds: None)
    code = cli.main(["status", "job-a", "--wait-for", "passed", "--timeout", "2", "--format", "json"])
    payload = json.loads(capsys.readouterr().out)
    assert code == 0
    assert payload["result"][0]["status"] == "passed"


def test_status_wait_timeout_returns_last_rows(monkeypatch, capsys):
    import scripts.build_harness.isolated.launcher as launcher
    monkeypatch.setattr(launcher, "statuses", lambda *args: [{"run_id": "run-a", "status": "running"}])
    now = [0]
    monkeypatch.setattr(cli.time, "monotonic", lambda: now[0])
    monkeypatch.setattr(cli.time, "sleep", lambda seconds: now.__setitem__(0, 2))
    code = cli.main(["status", "job-a", "--wait-for", "terminal", "--timeout", "1", "--format", "json"])
    error = json.loads(capsys.readouterr().out)["error"]
    assert code == 10
    assert error["results"][0]["status"] == "running"


def test_doctor_checks_read_only_components_without_printing_auth(tmp_path, monkeypatch, capsys):
    import scripts.build_harness.isolated.live_docker as live_docker
    from scripts.build_harness.isolated import live
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setattr(live, "host_sf", lambda: ["sf"])
    monkeypatch.setattr(live.Salesforce, "preflight", lambda self, hub: dict(
        hub_id="secret-token-must-not-appear", active=2, daily=4))

    class FakeDocker:
        @staticmethod
        def review_defaults(context, image):
            return context, image

        def occupied(self):
            return 1

        def __init__(self, context):
            assert context == "local"

        def image(self, image):
            assert image == "sha256:" + "a" * 64
            return "sha256:" + "b" * 64

        def capacity(self):
            return 8, 16384

    monkeypatch.setattr(live_docker, "Docker", FakeDocker)
    code = cli.main(["doctor", "--context", "local", "--image", "sha256:" + "a" * 64,
                     "--dev-hub", "hub", "--format", "json"])
    output = capsys.readouterr().out
    assert code == 0
    assert "secret-token-must-not-appear" not in output
    result = json.loads(output)["result"]
    assert (result["worker_slots"], result["worker_occupied"], result["worker_total"]) == (3, 1, 4)
    assert result["image_id"] == "sha256:" + "b" * 64
    assert json.loads(output)["result"]["checks"][1] == {"name": "dev_hub", "status": "connected"}


def test_doctor_fails_closed_for_non_hub_without_leaking_cli_output(tmp_path, monkeypatch, capsys):
    from scripts.build_harness.isolated import live, live_auth
    monkeypatch.setenv("HOME", str(tmp_path))

    def refuse(self, hub):
        raise live_auth.SalesforceError("private auth detail")

    monkeypatch.setattr(live, "host_sf", lambda: ["sf"])
    monkeypatch.setattr(live.Salesforce, "preflight", refuse)
    code = cli.main(["doctor", "--context", "local", "--image", "image", "--dev-hub", "not-hub", "--format", "json"])
    output = capsys.readouterr().out
    assert code == 20
    assert "private auth detail" not in output
    assert json.loads(output)["error"]["type"] == "validation"


def test_mixed_pause_points_at_paused_sibling(monkeypatch, capsys):
    from scripts.build_harness.isolated import live

    rows = [dict(run_id="first", status="passed"), dict(run_id="second", status="paused")]
    monkeypatch.setattr(live, "coordinate", lambda *args, **kwargs: rows)
    code = cli.main(["run", "first", "second", "--allow-create", "--context", "local",
                     "--image", "image", "--format", "json"])
    error = json.loads(capsys.readouterr().out)["error"]
    assert code == 4 and error["job_key"] == "second"
    assert "resume second" in error["next_command"]


def test_verify_reports_each_job_with_a_safe_reason(monkeypatch, capsys):
    from scripts.build_harness.isolated import completed

    def verify(path):
        if path.name == "first":
            raise completed.ReceiptError("Incomplete or unexpected step results")
        raise OSError("private diagnostic")

    monkeypatch.setattr(completed, "verify", verify)
    assert cli.main(["verify", "first", "second", "--format", "json"]) == 10
    error = json.loads(capsys.readouterr().out)["error"]
    assert error["job_key"] == "first"
    assert [row["reason"] for row in error["results"]] == [
        "Incomplete or unexpected step results", "Unreadable or invalid build evidence.",
    ]


def test_malformed_flag_message_omits_the_value(capsys):
    code = cli.main(["prepare", "--dev-hub", "hub", "--scenario", "ent-default",
                     "--flag", "private-value", "--format", "json"])
    assert code == 20
    error = json.loads(capsys.readouterr().out)["error"]
    assert "--flag NAME=VALUE" in error["message"]
    assert "private-value" not in error["message"]
