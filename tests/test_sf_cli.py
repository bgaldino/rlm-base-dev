"""sf --json failures are reported from the JSON message, not from a stderr update notice (todo 504).

Offline: `subprocess.run` is stubbed, no org, no CLI. Run: python tests/test_sf_cli.py
"""
import importlib.util
import json
import subprocess
import sys
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / "scripts"))

import sf_errors  # noqa: E402
from tasks import rlm_sfdmu  # noqa: E402,F401  (tasks import scripts.sf_errors)

WARNING = "›   Warning: @salesforce/cli update available from 2.158.5 to 2.160.0."
REAL = "No such column 'Bogus__c' on entity 'Account'"
ENVELOPE = json.dumps({"status": 1, "name": "INVALID_FIELD", "message": REAL})


def done(stdout="", stderr=WARNING, rc=1):
    return subprocess.CompletedProcess([], rc, stdout, stderr)


def check_helper(mod):
    """JSON message first, component failures appended, notices never the cause."""
    problems = []
    deploy = json.dumps({"status": 1, "message": "Deploy failed.", "result": {"details": {"componentFailures": [
        {"fullName": "A", "problem": "x"}, {"fullName": "B", "problem": "y"}]}}})
    one = json.dumps({"status": 1, "result": {"details": {"componentFailures": {"fullName": "P", "problem": "bad"}}}})
    cases = [
        ("json message beside a warning-only stderr", done(ENVELOPE), REAL),
        ("component failures list", done(deploy), "Deploy failed.; A: x; B: y"),
        ("component failure dict", done(one), "P: bad"),
        ("JSON error on stderr", done("", ENVELOPE), REAL),
        ("notice before the JSON object", done("Warning: x\n" + ENVELOPE), REAL),
        ("non-JSON stdout, warning-only stderr", done("plain failure"), "plain failure"),
        ("real stderr is kept", done("", WARNING + "\nENOENT: sf not found"), "ENOENT: sf not found"),
        ("nothing at all", done("", ""), "exit 1 with no error text"),
        ("only a notice", done("", WARNING), "exit 1 with no error text"),
        ("bytes streams", done(ENVELOPE.encode(), WARNING.encode()), REAL),
    ]
    for label, result, want in cases:
        got = mod.sf_error_detail(result)
        if got != want:
            problems.append(f"{label}: expected {want!r}, got {got!r}")
    if mod.sf_error_text(ENVELOPE, WARNING, 1) != REAL:
        problems.append("sf_error_text does not read the JSON message")
    if len(mod.sf_error_detail(done("x" * 5000), limit=50)) != 50:
        problems.append("limit is not applied")
    return problems


def check_message_never_returns_stdout(mod):
    """sf_error_message is for credential-bearing commands: raw stdout is never returned."""
    token = "00DAB0000000001!AQEAQ.secret"
    problems = []
    for label, result, want in [
        ("failure message", done(ENVELOPE), REAL),
        ("stderr when stdout is not a failure payload", done(f"partial {token}", "boom"), "boom"),
        ("a success payload is not a message", done(json.dumps({"status": 0, "result": {"accessToken": token}}), WARNING),
         "exit 1 with no error text"),
    ]:
        got = mod.sf_error_message(result)
        if got != want or token in got:
            problems.append(f"{label}: expected {want!r}, got {got!r}")
    return problems


def check_tasks_share_the_helper():
    """CCI tasks use the one helper in scripts/sf_errors.py; no second copy exists."""
    problems = []
    if (REPO / "tasks" / "sf_cli.py").exists():
        problems.append("tasks/sf_cli.py is a second copy; import scripts.sf_errors")
    import tasks.rlm_sfdmu as sfdmu
    import scripts.sf_errors as shared
    if sfdmu.sf_error_detail.__module__ != shared.__name__:
        problems.append("rlm_sfdmu does not use scripts.sf_errors.sf_error_detail")
    return problems


def check_no_success_payload_echo():
    """A token in a success payload never reaches the failure detail."""
    token = "00DAB0000000001!AQEAQ.secret"
    success = json.dumps({"status": 0, "result": {"accessToken": token, "username": "u@x.com"}}, indent=2)
    cases = [
        ("status 0 payload on stdout", done(success, WARNING, 1)),
        ("leading text plus status 0 payload", done("Warning: x\n" + success, "", 1)),
        ("warning-only stderr, status 0 payload", done(success, WARNING, 1)),
        ("status 0 payload on stderr", done("", success, 1)),
        ("payload without message or failures", done(json.dumps({"status": 1, "result": {"accessToken": token}}), "", 1)),
        ("non-JSON text with a token field", done(f'accessToken: {token}', "", 1)),
        ("truncated JSON with a token field", done('{"result": {"accessToken": "' + token + '"', "", 1)),
    ]
    problems = []
    for label, result in cases:
        got = sf_errors.sf_error_detail(result)
        if token in got or "accessToken" in got and "<redacted>" not in got:
            problems.append(f"{label}: leaked {got!r}")
        if sf_errors.sf_error_text(result.stdout, result.stderr, 1) != got:
            problems.append(f"{label}: sf_error_text differs")
    if sf_errors.sf_error_detail(done(success, WARNING, 1)) != "exit 1 with no error text":
        problems.append("success payload did not fall through to the exit code")
    return problems


def load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def check_sites():
    """Each fixed site reports the JSON message when stderr holds only the update notice."""
    problems = []

    def expect(label, fn):
        try:
            fn()
        except BaseException as exc:  # noqa: BLE001
            text = str(exc)
            if REAL not in text or "update available" in text:
                problems.append(f"{label}: reported {text!r}")
        else:
            problems.append(f"{label}: did not fail")

    run = mock.patch.object(subprocess, "run", lambda *a, **k: done(ENVELOPE))
    # Text before the JSON makes json.loads raise: this reaches each site's JSONDecodeError branch,
    # which the old `(err or out)` code answered with the update notice.
    run_notice = mock.patch.object(subprocess, "run", lambda *a, **k: done("Warning: x\n" + ENVELOPE))

    import sync_appmenu_from_user as sync
    with run:
        expect("sync_appmenu _get_running_user_id", sync._get_running_user_id)
        expect("sync_appmenu _run_sf_query", lambda: sync._run_sf_query("SELECT Id FROM User"))

    import sf_token
    with run:
        expect("sf_token _run_json", lambda: sf_token._run_json(["org", "display"], "a", 5))

    import qb_usage
    with run_notice, mock.patch("builtins.print") as printed:
        qb_usage.sf_query("o", "SELECT 1")
        shown = " ".join(str(c.args[0]) for c in printed.call_args_list)
        if REAL not in shown or "update available" in shown:
            problems.append(f"qb_usage sf_query: printed {shown!r}")

    import tasks.rlm_sfdmu as sfdmu
    with run:
        expect("rlm_sfdmu sf_query_records", lambda: sfdmu.sf_query_records("o", "SELECT 1"))

    import build_quote_to_asset as bqa
    with run_notice:
        expect("build_quote_to_asset query", lambda: bqa.sf_query("o", "SELECT 1"))

    from scripts.df_workshop import insert_workshop_quotes as ins
    with run_notice:
        expect("insert_workshop_quotes query", lambda: ins.sf_query("o", "SELECT 1"))
    return problems


CASES = [
    ("sf_errors helper", lambda: check_helper(sf_errors)),
    ("sf_error_message never returns raw stdout", lambda: check_message_never_returns_stdout(sf_errors)),
    ("tasks share the one helper", check_tasks_share_the_helper),
    ("a success payload is never echoed", check_no_success_payload_echo),
    ("fixed sites report the JSON message", check_sites),
]


def main():
    failures = 0
    for name, fn in CASES:
        try:
            problems = fn()
        except Exception as exc:  # a crash is a failure, not a pass
            problems = [f"crashed: {exc!r}"]
        print(("FAIL " if problems else "PASS ") + name + ("" if not problems else ": " + "; ".join(problems)))
        failures += bool(problems)
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
