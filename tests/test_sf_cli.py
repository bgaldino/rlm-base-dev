"""sf --json failures are reported from the JSON message, not from a stderr update notice (todo 504).

check_sites and check_more_sites drive every changed call site except
scripts/build_harness/harness/execution.py probe_org (tests/build_harness/test_execution.py
covers it) and the sync_appmenu/sf_token sites, which check_sites drives with clean JSON.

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
from tasks import rlm_sfdmu  # noqa: E402,F401  (tasks import sf_errors)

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
        problems.append("tasks/sf_cli.py is a second copy; import sf_errors")
    import tasks.rlm_sfdmu as sfdmu
    if sfdmu.sf_error_detail is not sf_errors.sf_error_detail:
        problems.append("rlm_sfdmu does not use sf_errors.sf_error_detail")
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


def check_parse():
    """parse_sf_json finds the payload past a curly notice and ahead of trailing text."""
    problems = []
    for label, text, want in [
        ("curly notice before payload", 'Notice {curly} text\n{"status":1,"message":"real"}', "real"),
        ("status 0 then Warning line", '{"status":0,"result":{}}\nWarning: x', None),
    ]:
        got = sf_errors.parse_sf_json(text)
        if not got or (want and got.get("message") != want) or (want is None and got.get("status") != 0):
            problems.append(f"{label}: {got!r}")
    if sf_errors.parse_sf_json("{curly} only") is not None:
        problems.append("non-payload braces parsed")
    return problems


def check_redaction():
    """Credentials are redacted by value as well as by key; an ordinary org id is kept."""
    token = "00DAB0000000001EAA!AQEAQ.sessionsecret"
    auth_url = "force://PlatformCLI::5Aep861secret@example.my.salesforce.com"
    problems = []
    for label, text, secret in [
        ("key: value", f"accessToken: {token}", token),
        ("raw force:// auth URL", f"cannot use {auth_url} here", auth_url),
        ("bare access token in prose", f"session {token} rejected", token),
        ("spaced table key", f"Access Token     {token}", token),
        ("box table key", f"│ Access Token │ {token} │", token),
        ("spaced sfdx auth url key", f"Sfdx Auth Url    {auth_url}", auth_url),
        ("token with + / =", "token 00DAB0000000001EAA!AQ+abc/def= expired", "abc/def"),
        ("JSON password with spaces", '{"password": "my secret pw"}', "secret"),
        ("password=value", "password=hunter2", "hunter2"),
        ("password table row", "Password     hunter2", "hunter2"),
        ("client secret bare colon", "client_secret: 3MVG9abcdefghijklmnop", "3MVG9abc"),
    ]:
        got = sf_errors._redact(text)
        if secret in got or "<redacted>" not in got:
            problems.append(f"{label}: {got!r}")
    for label, text in [
        ("an org id without '!'", "org 00DAB0000000001EAA is not authorized"),
        ("an 18-char org id in a table", "Org Id           00DAB0000000001EAA"),
        ("prose naming a password", "the password is wrong"),
        ("code ending in PASSWORD", "INVALID_NEW_PASSWORD: Your password must have at least 8 characters"),
        ("password after a bare colon", "Error: password: too short"),
        ("capitalised password prose", "Password: must be at least 8 characters"),
        ("access token prose", "Access token: expired, log in again"),
    ]:
        if sf_errors._redact(text) != text:
            problems.append(f"{label} was changed: {sf_errors._redact(text)!r}")
    # sf_error_message redacts the failure message and stderr too.
    for label, result in [
        ("stderr", done("", f"ERROR: bad auth url {auth_url}")),
        ("failure message", done(json.dumps({"status": 1, "message": f"token {token} expired"}))),
    ]:
        got = sf_errors.sf_error_message(result)
        if token in got or auth_url in got or "<redacted>" not in got:
            problems.append(f"sf_error_message {label}: {got!r}")
    if sf_errors.sf_error_detail(done("", f"Access Token   {token}")).count(token):
        problems.append("sf_error_detail kept a spaced table token")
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
        expect("sync_appmenu _get_running_user_id", lambda: sync._get_running_user_id("o"))
        expect("sync_appmenu _run_sf_query", lambda: sync._run_sf_query("o", "SELECT Id FROM User"))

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
    # run_notice, not run: on clean JSON the old code already read payload["message"].
    with run_notice:
        expect("rlm_sfdmu sf_query_records", lambda: sfdmu.sf_query_records("o", "SELECT 1"))

    import build_quote_to_asset as bqa
    with run_notice:
        expect("build_quote_to_asset query", lambda: bqa.sf_query("o", "SELECT 1"))

    from scripts.df_workshop import insert_workshop_quotes as ins
    with run_notice:
        expect("insert_workshop_quotes query", lambda: ins.sf_query("o", "SELECT 1"))
    return problems


class _Log:
    """A logger that keeps every message, so a site that logs rather than raises can be checked."""

    def __init__(self):
        self.lines = []

    def _keep(self, msg, *args, **kwargs):
        self.lines.append(str(msg) % args if args else str(msg))

    info = warning = error = debug = _keep


def _task_module(name):
    """Import tasks.<name>. cumulusci empties tasks.__path__ on import, so restore it first."""
    import importlib
    import tasks as pkg
    sys.modules["tasks"] = pkg
    pkg.__path__ = [str(REPO / "tasks")]
    return importlib.import_module(f"tasks.{name}")


def check_more_sites():
    """The remaining fixed sites, each driven with stdout = a notice line + the JSON failure and
    stderr = only the update notice. The old code reported the notice (or nothing) at every one,
    so each case fails with the fix reverted."""
    import contextlib
    import io
    from types import SimpleNamespace
    problems = []
    notice = lambda *a, **k: done("Warning: x\n" + ENVELOPE)  # noqa: E731

    def judge(label, text):
        if REAL not in text or "update available" in text:
            problems.append(f"{label}: reported {text!r}")

    def raised(label, fn):
        try:
            fn()
        except BaseException as exc:  # noqa: BLE001
            judge(label, str(exc))
        else:
            problems.append(f"{label}: did not fail")

    def printed(label, fn):
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            fn()
        judge(label, err.getvalue())

    def logged(label, log):
        judge(label, " ".join(log.lines))

    with mock.patch.object(subprocess, "run", notice):
        # scripts/docgen and the document-generation skill's scripts (6 sites)
        sys.path[:0] = [str(REPO / "skills/document-generation/scripts"), str(REPO / "scripts" / "docgen")]
        odt_create = load(REPO / "skills/document-generation/scripts/docgen_odt_create.py", "t_odt_create")
        printed("docgen_odt_create sf_api", lambda: odt_create.sf_api("POST", "/x", {}, "o"))
        odt_execute = load(REPO / "skills/document-generation/scripts/docgen_odt_execute.py", "t_odt_execute")
        printed("docgen_odt_execute execute_odt", lambda: odt_execute.execute_odt("n", "001", "o"))
        tgen = load(REPO / "scripts/docgen/docgen_template_generate.py", "t_tgen")
        printed("docgen_template_generate sf_api_post", lambda: tgen.sf_api_post("/x", {}, "o"))
        hier = load(REPO / "skills/document-generation/scripts/docgen_odt_inspect_hierarchy.py", "t_hier")
        printed("docgen_odt_inspect_hierarchy sf_query", lambda: hier.sf_query("SELECT Id FROM X", "o"))
        tman = load(REPO / "scripts/docgen/docgen_template_manage.py", "t_tman")
        printed("docgen_template_manage _sf_query", lambda: tman._sf_query("SELECT Id FROM X", "o"))
        printed("docgen_template_manage _sf_update", lambda: tman._sf_update("X", "a01", "A=1", "o"))

        mcp_org = load(REPO / "skills/mcp-integration/scripts/mcp_org.py", "t_mcp_org")
        raised("mcp_org _retrieve_consumer_key", lambda: mcp_org._retrieve_consumer_key("al"))

        ui = load(REPO / "skills/robot-testing/scripts/ui_check.py", "t_ui_check")
        with mock.patch("shutil.which", return_value="sf"):  # it looks for sf before it runs it
            raised("ui_check frontdoor_login", lambda: ui.frontdoor_login(mock.Mock(), "o"))

        ext = load(REPO / "scripts/df_workshop/extract_workshop_quotes.py", "t_extract")
        raised("extract_workshop_quotes sf_query", lambda: ext.sf_query("o", "SELECT 1"))
        raised("extract_workshop_quotes describe", lambda: ext.describe("o", "Quote"))

        ins = load(REPO / "scripts/df_workshop/insert_workshop_quotes.py", "t_insert")
        raised("insert_workshop_quotes insert", lambda: ins.sf_dml_insert("o", "Account", {"Name": "a"}))
        raised("insert_workshop_quotes update", lambda: ins.sf_dml_update("o", "Account", "001", {"Name": "a"}))
        with mock.patch.object(ins, "sf_query", lambda org, soql: [{"Id": "0Q0"}]):
            raised("insert_workshop_quotes --replace delete",
                   lambda: ins.replay_quote("o", {"name": "q"}, {}, {}, {}, False, True))

        persona = _task_module("rlm_create_persona_user")
        user = persona.CreatePersonaUser.__new__(persona.CreatePersonaUser)
        user.org_config, user.logger = SimpleNamespace(username="u@x.com", scratch=True), _Log()
        raised("create_persona_user scratch create", lambda: user._create_scratch_user("d.json", "a", False))
        raised("create_persona_user profile lookup", lambda: user._resolve_profile_id("Standard User"))
        raised("create_persona_user existing-user check", lambda: user._find_existing_user({"Username": "u@x.com"}))

        validate = _task_module("rlm_validate_setup")
        vs = validate.ValidateSetup.__new__(validate.ValidateSetup)
        vs.logger = _Log()
        judge("validate_setup sfdmu install", vs._install_or_update_sfdmu("sfdmu")["detail"])

        agents = _task_module("rlm_test_agents")
        ta = agents.TestAgents.__new__(agents.TestAgents)
        ta.logger = _Log()
        raised("test_agents _run_and_evaluate", lambda: ta._run_and_evaluate("s.yaml", "Spec", "o"))

        # wrong-shape successes (exit 0, status 0) show the result keys and a redacted slice
        tok2 = "00D" + "A" * 15 + "!" + "c" * 40
        shape = json.dumps({"status": 0, "result": {"summary": "x"}, "note": f"Access Token {tok2}"})
        ok_run = lambda *a, **k: done(shape, "", 0)  # noqa: E731

        def shown(label, fn):
            try:
                text = fn()
            except BaseException as exc:  # noqa: BLE001
                text = str(exc)
            if "no error text" in text or "summary" not in text or tok2 in text:
                problems.append(f"{label} wrong-shape success: reported {text!r}")

        with mock.patch.object(subprocess, "run", ok_run):
            for label, mod, call in (
                ("docgen_template_manage _sf_query", tman, lambda: tman._sf_query("SELECT Id FROM X", "o")),
                ("docgen_odt_inspect_hierarchy sf_query", hier, lambda: hier.sf_query("SELECT Id FROM X", "o")),
                ("mcp_org _retrieve_consumer_key", mcp_org, lambda: mcp_org._retrieve_consumer_key("al")),
            ):
                err = io.StringIO()
                with contextlib.redirect_stderr(err):
                    shown(label, lambda: (call() or "") if label.startswith("mcp") else (call(), err.getvalue())[1])
        ins = load(REPO / "scripts/df_workshop/insert_workshop_quotes.py", "t_ins_shape")
        ins._run = lambda args: (0, shape, "")
        shown("insert_workshop_quotes sf_dml_insert", lambda: ins.sf_dml_insert("o", "Account", {"Name": "A"}))
        # the redaction runs before the cut, so a token straddling the limit is not split
        cut = sf_errors.sf_success_shape(done("x" * 280 + " " + tok2, "", 0), limit=300)
        if "00DAAAAAAAAAAAAAAA!" in cut or "cccc" in cut:
            problems.append(f"sf_success_shape leaked a cut token: {cut!r}")

        # status-0 payload without testCases keeps a redacted stdout slice, not "no error text"
        tok = "00D" + "A" * 15 + "!" + "b" * 40
        ok0 = json.dumps({"status": 0, "result": {"summary": "x"}, "note": f"Access Token {tok}"})
        with mock.patch.object(subprocess, "run", lambda *a, **k: done(ok0, "", 0)):
            try:
                ta._run_and_evaluate("s.yaml", "Spec", "o")
            except BaseException as exc:  # noqa: BLE001
                text = str(exc)
                if "no error text" in text or "summary" not in text or tok in text:
                    problems.append(f"test_agents exit-0 payload: reported {text!r}")
            else:
                problems.append("test_agents exit-0 payload: did not fail")

        sfdmu = _task_module("rlm_sfdmu")
        raised("rlm_sfdmu target_org_user_name", lambda: sfdmu.target_org_user_name("u@x.com"))
        idem = sfdmu.TestSFDMUIdempotency.__new__(sfdmu.TestSFDMUIdempotency)
        idem.logger, idem.options = _Log(), {}
        idem._get_org_for_cli = lambda: "o"
        idem.COUNT_RETRY_DELAY_SECONDS = 0
        idem._get_record_counts(["Account"])
        logged("rlm_sfdmu idempotency record count", idem.logger)
        extract = sfdmu.ExtractSFDMUData.__new__(sfdmu.ExtractSFDMUData)
        extract.logger = _Log()
        extract._cli_org = lambda: "o"
        extract._sf_query_records("SELECT Id FROM Product2")
        logged("rlm_sfdmu code-map query", extract.logger)
    return problems


CASES = [
    ("sf_errors helper", lambda: check_helper(sf_errors)),
    ("sf_error_message never returns raw stdout", lambda: check_message_never_returns_stdout(sf_errors)),
    ("tasks share the one helper", check_tasks_share_the_helper),
    ("a success payload is never echoed", check_no_success_payload_echo),
    ("credentials are redacted by key and by value", check_redaction),
    ("parse_sf_json scans every brace", check_parse),
    ("fixed sites report the JSON message", check_sites),
    ("remaining fixed sites report the JSON message", check_more_sites),
]


from _harness import Harness  # noqa: E402  (tests/ is on sys.path when run directly)


def main():
    harness = Harness("sf cli")
    for name, fn in CASES:
        try:
            problems = fn()
        except Exception as exc:  # a crash is a failure, not a pass
            problems = [f"crashed: {exc!r}"]
        harness.check(name, not problems, "; ".join(problems))
    return harness.finish()


if __name__ == "__main__":
    sys.exit(main())
