"""sf --json failures are reported from the JSON message, not from a stderr update notice (pack 504).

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

from tasks import sf_cli  # noqa: E402
import sf_errors  # noqa: E402

WARNING = "›   Warning: @salesforce/cli update available from 2.158.5 to 2.160.0."
REAL = "No such column 'Bogus__c' on entity 'Account'"
ENVELOPE = json.dumps({"status": 1, "name": "INVALID_FIELD", "message": REAL})


def done(stdout="", stderr=WARNING, rc=1):
    return subprocess.CompletedProcess([], rc, stdout, stderr)


def check_helper(mod):
    """Both copies: JSON message first, component failures appended, notices never the cause."""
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


def check_copies_match():
    """scripts/sf_errors.py is the scripts-side copy of tasks/sf_cli.py: identical past the docstring."""
    def body(path):
        text = path.read_text()
        return text.split('"""', 2)[2]
    if body(REPO / "tasks" / "sf_cli.py") != body(REPO / "scripts" / "sf_errors.py"):
        return ["tasks/sf_cli.py and scripts/sf_errors.py differ; change both"]
    return []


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

    import sync_appmenu_from_user as sync
    with run:
        expect("sync_appmenu _get_running_user_id", sync._get_running_user_id)
        expect("sync_appmenu _run_sf_query", lambda: sync._run_sf_query("SELECT Id FROM User"))

    import sf_token
    with run:
        expect("sf_token _run_json", lambda: sf_token._run_json(["org", "display"], "a", 5))

    import qb_usage
    with run, mock.patch("builtins.print") as printed:
        qb_usage.sf_query("o", "SELECT 1")
        shown = " ".join(str(c.args[0]) for c in printed.call_args_list)
        if REAL not in shown or "update available" in shown:
            problems.append(f"qb_usage sf_query: printed {shown!r}")

    import tasks.rlm_sfdmu as sfdmu
    with run:
        expect("rlm_sfdmu sf_query_records", lambda: sfdmu.sf_query_records("o", "SELECT 1"))

    import build_quote_to_asset as bqa
    with run:
        expect("build_quote_to_asset query", lambda: bqa.sf_query("o", "SELECT 1"))

    from scripts.df_workshop import insert_workshop_quotes as ins
    with run:
        expect("insert_workshop_quotes query", lambda: ins.sf_query("o", "SELECT 1"))
    return problems


CASES = [
    ("tasks/sf_cli helper", lambda: check_helper(sf_cli)),
    ("scripts/sf_errors helper", lambda: check_helper(sf_errors)),
    ("sf_error_message never returns raw stdout (tasks copy)", lambda: check_message_never_returns_stdout(sf_cli)),
    ("sf_error_message never returns raw stdout (scripts copy)", lambda: check_message_never_returns_stdout(sf_errors)),
    ("the two copies are identical", check_copies_match),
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
