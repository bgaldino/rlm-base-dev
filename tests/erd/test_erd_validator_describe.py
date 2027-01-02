"""How validate_erd_against_org.py reads a describe that fails, and how it reports drift.

A describe that times out or drops its connection used to read as "object not found", so a slow
run reported live objects as missing and `--patch` stamped the shards verified anyway. This suite
mocks `subprocess.run` (no org, no sf CLI) and checks: only the platform's not-found answer counts
as not found; other failures are retried, then reported as errored; an errored object refuses
`--patch` and fails the run; a `gatedBy` object is absent as expected; drifted fields are listed
with their ERD and org values in the report and in --verbose output. The orphan cleanup and the
schema extractor share the same describe (scripts/erd/sf_describe.py) and refuse to write on an
errored one.

    python tests/erd/test_erd_validator_describe.py
"""

import contextlib
import io
import json
import os
import subprocess
import sys
from types import SimpleNamespace
from unittest import mock

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(REPO, "scripts", "erd"))
# tests/ itself, for the shared harness (_harness.py).
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.realpath(__file__))))

import sf_describe  # noqa: E402
import validate_erd_against_org as v  # noqa: E402


from _harness import Harness  # noqa: E402  (tests/ is on sys.path when run directly)

harness = Harness("erd validator describe")
check = harness.check


# The envelope sf prints on stdout under --json when the REST describe answers 404 (SfCommandError.toJson).
NOT_FOUND_ENV = json.dumps({"name": "NOT_FOUND", "message": "The requested resource does not exist",
                            "status": 1, "code": "NOT_FOUND"})
# The body `sf sobject describe NoSuchObject__x --json` (and AssetTag) printed on a fresh 264 build,
# 2026-11-29, trimmed of its stack traces: the full envelope shape, not the synthetic one above.
LIVE_NOT_FOUND_ENV = json.dumps({
    "name": "NOT_FOUND", "message": "The requested resource does not exist", "exitCode": 1,
    "context": "SObjectDescribe",
    "data": {"errorCode": "NOT_FOUND", "message": "The requested resource does not exist"},
    "cause": "NOT_FOUND: The requested resource does not exist", "warnings": [], "code": "1",
    "status": 1, "commandName": "SObjectDescribe"})
INVALID_TYPE_ENV = json.dumps({"name": "INVALID_TYPE", "message": "sObject type 'Nope' is not supported.",
                               "status": 1})
MESSAGE_ONLY_ENV = json.dumps({"name": "SfError", "message": "The requested resource does not exist",
                               "status": 1})
SERVER_ENV = json.dumps({"name": "ServerError", "message": "503 busy", "status": 1})
ALIAS_ENV = json.dumps({"name": "NamedOrgNotFound", "message": "No authorization found for nope", "status": 1})
SESSION_ENV = json.dumps({"name": "INVALID_SESSION_ID", "message": "Session expired or invalid", "status": 1})


def ok_env(name, fields):
    return json.dumps({"status": 0, "result": {"name": name, "fields": fields}})


def field(name, ftype="string", **kw):
    base = {"name": name, "type": ftype, "label": name, "referenceTo": [], "relationshipName": None,
            "nillable": True, "updateable": True, "createable": True, "custom": False}
    base.update(kw)
    return base


def proc(rc, stdout="", stderr=""):
    return SimpleNamespace(returncode=rc, stdout=stdout, stderr=stderr)


class FakeRun:
    """subprocess.run stand-in: `script[object]` is a list of results (a proc or an exception),
    consumed one per describe; `sf --version` always succeeds."""

    def __init__(self, script):
        sf_describe.reset_fatal()  # a fatal recorded by an earlier case must not leak into this one
        self.script = {k: list(vs) for k, vs in script.items()}
        self.calls = []

    def __call__(self, cmd, **kw):
        if cmd[:2] == ["sf", "--version"]:
            return proc(0, "sf/2")
        name = cmd[cmd.index("--sobject") + 1]
        self.calls.append(name)
        if name == "Account" and "Account" not in self.script:  # the canary describe
            return proc(0, ok_env("Account", [field("Name")]))
        nxt = self.script[name].pop(0)
        if isinstance(nxt, BaseException):
            raise nxt
        return nxt


def describe_with(script, name, attempts=3):
    fake = FakeRun(script)
    sleeps = []
    with mock.patch.object(v.subprocess, "run", fake), mock.patch.object(sf_describe, "_sleep", sleeps.append):
        try:
            return v.describe_sobject("org", name, attempts=attempts, timeout=5), fake, sleeps, None
        except v.DescribeError as e:
            return None, fake, sleeps, e


def run_main(argv, script, fake=None):
    """main(argv) with mocked describes; returns (exit code, stdout, save mock, patch_erd mock)."""
    fake = fake or FakeRun(script)
    out = io.StringIO()
    with mock.patch.object(v.subprocess, "run", fake), mock.patch.object(sf_describe, "_sleep", lambda s: None), \
            mock.patch.object(v.erd_shards, "save") as save, \
            mock.patch.object(v, "patch_erd", wraps=v.patch_erd) as patch_erd, \
            contextlib.redirect_stdout(out):
        try:
            code = v.main(argv) or 0
        except SystemExit as e:
            code = e.code if isinstance(e.code, int) else 1
    return code, out.getvalue(), save, patch_erd


def main():
    print("describe_sobject: not found vs errored")
    for label, env, rc in (("not_found_envelope", NOT_FOUND_ENV, 1),
                           ("invalid_type_envelope", INVALID_TYPE_ENV, 1),
                           ("not_found_message_only", MESSAGE_ONLY_ENV, 1)):
        res, fake, sleeps, err = describe_with({"X": [proc(rc, env)]}, "X")
        check(f"{label}_is_none_without_retry", res is None and err is None and fake.calls == ["X"]
              and not sleeps, f"res={res} err={err} calls={fake.calls}")
    res, fake, sleeps, err = describe_with({"X": [proc(1, LIVE_NOT_FOUND_ENV)]}, "X")
    check("live_observed_not_found_body_is_none_without_retry",
          res is None and err is None and fake.calls == ["X"] and not sleeps, f"res={res} err={err}")
    check("live_observed_not_found_body_classifies_as_not_found",
          sf_describe.classify_describe(1, LIVE_NOT_FOUND_ENV, "")[0] == sf_describe.NOT_FOUND)
    res, fake, _, err = describe_with({"X": [proc(1, "", NOT_FOUND_ENV)]}, "X")
    check("not_found_on_stderr_is_none", res is None and err is None)

    res, fake, sleeps, err = describe_with(
        {"X": [subprocess.TimeoutExpired("sf", 5), proc(1, "socket hang up"),
               proc(0, ok_env("X", [field("Name")]))]}, "X")
    check("retry_then_success_returns_describe", err is None and res and res["name"] == "X"
          and fake.calls == ["X"] * 3, f"res={res} err={err} calls={fake.calls}")
    check("retry_backs_off_exponentially", sleeps == [v.BACKOFF_SECONDS, v.BACKOFF_SECONDS * 2], str(sleeps))

    res, fake, sleeps, err = describe_with(
        {"X": [proc(1, SERVER_ENV), subprocess.TimeoutExpired("sf", 5), proc(1, "not json")]}, "X")
    check("retries_exhausted_raises", isinstance(err, v.DescribeError) and len(fake.calls) == 3
          and len(sleeps) == 2, f"err={err} calls={fake.calls}")
    check("exhausted_error_names_last_failure", err is not None and "not JSON" in str(err), str(err))

    res, fake, _, err = describe_with({"X": [proc(0, json.dumps({"status": 0, "result": {}}))]}, "X",
                                      attempts=1)
    check("ok_exit_without_fields_is_errored", isinstance(err, v.DescribeError), str(err))
    check("classify_ok", v.classify_describe(0, ok_env("X", []), "")[0] == v.OK)

    print("diff_object: status")

    def raising(_o, _n):
        raise v.DescribeError("timed out")
    d = v.diff_object("X", {"domain": "D", "fields": {}}, "org", [], describe_fn=raising)
    check("describe_error_is_errored_not_missing", d.status == v.ERRORED and "timed out" in d.error, d.status)
    d = v.diff_object("X", {"domain": "D", "fields": {}}, "org", [], describe_fn=lambda o, n: None)
    check("none_is_not_found", d.status == v.NOT_FOUND, d.status)
    d = v.diff_object("X", {"domain": "D", "fields": {}, "gatedBy": "Tags"}, "org", [],
                      describe_fn=lambda o, n: None)
    check("gated_none_is_expected_absent", d.status == v.EXPECTED_ABSENT and "Tags" in d.error, d.status)

    print("drift is listed per field")
    d = v.diff_object("X", {"domain": "D", "fields": {"Amount": {"type": "string", "properties": "Create"}}},
                      "org", [], describe_fn=lambda o, n: {"name": "X", "fields": [
                          field("Amount", "currency")]})
    rows = v.drift_rows(d)
    check("drift_row_has_erd_and_org_value", ("Amount", "type", "string", "currency") in rows, str(rows))
    report = v.generate_report([d])
    check("report_lists_drift_table", "| Field | Attribute | ERD value | Org value |" in report
          and "| `Amount` | type | string | currency |" in report, report[-800:])

    print("main(): errored objects, --patch refusal, exit code, verbose drift")
    # Product2 answers with a field the ERD lacks (so --patch would write), PricebookEntry never answers.
    erd = json.load(open(os.path.join(REPO, "docs", "erds", "erd-data.json"), encoding="utf-8"))
    pbe = next(k for k in erd["objects"] if k.lower() == "pricebookentry")
    p2_fields = [field(k, (f.get("type") or "string")) for k, f in erd["objects"]["Product2"]["fields"].items()]
    p2_fields.append(field("BrandNewField__x"))
    fail3 = [proc(1, SERVER_ENV)] * 3  # a transient error that exhausts the three attempts
    script = {"Product2": [proc(0, ok_env("Product2", p2_fields))], pbe: fail3}
    code, out, save, patch_erd = run_main(["--org", "o", "--objects", f"Product2,{pbe}", "--patch"], script)
    check("patch_refused_exits_nonzero", code == 1, f"code={code}")
    check("patch_refused_writes_nothing", not save.called and not patch_erd.called,
          f"save={save.called} patch_erd={patch_erd.called}")
    check("patch_refusal_names_errored_object", "--patch refused" in out and pbe in out, out[-600:])

    code, out, save, _ = run_main(["--org", "o", "--objects", pbe], {pbe: fail3})
    check("errored_without_patch_exits_nonzero", code == 1 and not save.called, f"code={code}")
    check("errored_listed_apart_from_not_found",
          "could not be described" in out and "Objects not in org: 0" in out, out[-600:])

    code, out, _, _ = run_main(["--org", "o", "--objects", "AssetTag"], {"AssetTag": [proc(1, NOT_FOUND_ENV)]})
    check("asset_tag_gated_absent_passes", code == 0
          and "absent as expected (gatedBy in the ERD): 1 (AssetTag)" in out, f"code={code} {out[-400:]}")

    code, out, _, _ = run_main(["--org", "o", "--objects", "Product2"],
                               {"Product2": [proc(1, NOT_FOUND_ENV)]})
    check("ungated_not_found_exits_nonzero", code == 1 and "Objects not in org: 1" in out, f"code={code}")

    first = next(k for k, f in erd["objects"]["Product2"]["fields"].items() if f.get("type") != "base64")
    drifted = [field(k, "base64" if k == first else (f.get("type") or "string"))
               for k, f in erd["objects"]["Product2"]["fields"].items()]
    code, out, _, _ = run_main(["--org", "o", "--objects", "Product2", "--verbose"],
                               {"Product2": [proc(0, ok_env("Product2", drifted))]})
    check("verbose_prints_drift_line", f"drift {first}.type:" in out and "-> org base64" in out,
          out[-600:])

    print("fatal auth and all-not-found (canary)")
    for label, env in (("invalid_session", SESSION_ENV), ("unknown_alias", ALIAS_ENV)):
        res, fake, sleeps, err = describe_with({"X": [proc(1, env)]}, "X")
        check(f"{label}_is_fatal_on_first_attempt", isinstance(err, sf_describe.DescribeFatal)
              and fake.calls == ["X"] and not sleeps, f"err={err} calls={fake.calls}")
    # A session that expires mid-scan: the first fatal answer stops every later sf call.
    script = {"Product2": [proc(1, SESSION_ENV)], "Pricebook2": [proc(0, ok_env("Pricebook2", [field("Name")]))]}
    fake = FakeRun(script)
    with mock.patch.object(sf_describe.subprocess, "run", fake), mock.patch.object(sf_describe, "_sleep", lambda s: None):
        errs = []
        for n in ("Product2", "Pricebook2", "Product2"):
            try:
                sf_describe.describe_sobject("org", n)
            except sf_describe.DescribeFatal as e:
                errs.append(str(e))
        sf_describe.check_org("org")  # a new scan starts clean
    check("fatal_mid_scan_stops_later_sf_calls", len(errs) == 3 and fake.calls == ["Product2", "Account"]
          and "INVALID_SESSION_ID" in errs[1], f"calls={fake.calls} errs={errs}")
    # A parallel worker records the fatal while this describe waits out a backoff: no more sf calls.
    fake = FakeRun({"A": [proc(1, "not json"), proc(1, "not json"), proc(1, "not json")],
                    "B": [proc(1, SESSION_ENV)]})

    def other_worker_fails(_seconds):
        try:
            sf_describe.describe_sobject("org", "B")
        except sf_describe.DescribeFatal:
            pass
    with mock.patch.object(sf_describe.subprocess, "run", fake), mock.patch.object(sf_describe, "_sleep", other_worker_fails):
        try:
            sf_describe.describe_sobject("org", "A")
            raced = None
        except (sf_describe.DescribeFatal, sf_describe.DescribeError) as e:
            raced = e
    check("fatal_recorded_during_backoff_stops_the_retry", isinstance(raced, sf_describe.DescribeFatal)
          and fake.calls == ["A", "B"], f"err={raced!r} calls={fake.calls}")
    fake = FakeRun({"Product2": [proc(1, SESSION_ENV)],
                    "Pricebook2": [proc(0, ok_env("Pricebook2", [field("Name")]))]})
    code, out, save, _ = run_main(["--org", "o", "--objects", "Product2,Pricebook2,Pricebook2",
                                   "--concurrency", "1"], None, fake=fake)
    check("validator_fatal_mid_scan_makes_one_call_and_fails", code == 1 and not save.called
          and "could not be described" in out and fake.calls == ["Account", "Product2"],
          f"code={code} calls={fake.calls} {out[-400:]}")
    allnf = {"Account": [proc(1, NOT_FOUND_ENV)]}
    code, out, save, _ = run_main(["--org", "o", "--objects", "Product2"], dict(allnf))
    check("validator_aborts_when_canary_not_found", code == 1 and "reads Account as not found" in out
          and "Objects not in org" not in out, f"code={code} {out[-300:]}")
    code, out, _, _ = run_main(["--org", "o", "--objects", "Product2"], {"Account": [proc(1, ALIAS_ENV)]})
    check("validator_aborts_on_unknown_alias", code == 1 and "cannot be read" in out, out[-300:])
    code, out, save, _ = run_main(["--org", "o", "--add-objects", "Product2", "--add-domain", "D"],
                                  dict(allnf))
    check("add_objects_runs_canary", code == 1 and not save.called and "reads Account as not found" in out,
          f"code={code} {out[-300:]}")
    code, out, save, _ = run_main(["--org", "o", "--add-objects", "Nope", "--add-domain", "D"],
                                  {"Nope": [proc(1, NOT_FOUND_ENV)]})
    check("add_objects_not_found_exits_1", code == 1 and "does not exist" in out and not save.called, out[-300:])
    code, out, save, _ = run_main(["--org", "o", "--add-objects", "Nope", "--add-domain", "D"],
                                  {"Nope": [proc(1, SERVER_ENV)] * 3})
    check("add_objects_errored_exits_1", code == 1 and "could not describe Nope" in out and not save.called,
          out[-300:])

    print("main(): an unexpected exception becomes an errored object")
    with mock.patch.object(v, "diff_object", side_effect=RuntimeError("boom")):
        code, out, _, _ = run_main(["--org", "o", "--objects", "Product2"], {})
    check("unexpected_exception_is_errored", code == 1 and "RuntimeError: boom" in out
          and "could not be described" in out, f"code={code} {out[-300:]}")

    print("drift count is not double counted with casing")
    d = v.ObjectDiff("Product2", "D", org_exists=True)
    d.field_case = [("a", "A")]
    with mock.patch.object(v, "diff_object", return_value=d):
        code, out, _, _ = run_main(["--org", "o", "--objects", "Product2"], {})
    check("casing_only_not_counted_as_drift", "disagree with the source: 0" in out
          and "differs from the platform name: 1" in out and code == 1, f"code={code} {out[-500:]}")

    print("sibling scripts: an errored describe is never read as absent")
    import cleanup_orphan_erd_fields as cleanup  # noqa: E402
    sys.path.insert(0, os.path.join(REPO, "scripts", "erd", "schema_diff"))
    import extract_schema  # noqa: E402
    objs = sorted(erd["objects"])
    script = {o: [proc(1, NOT_FOUND_ENV)] for o in objs if o != "Account"}
    script["Product2"] = fail3
    fake = FakeRun(script)
    err = io.StringIO()
    with mock.patch.object(sf_describe.subprocess, "run", fake), \
            mock.patch.object(sf_describe, "_sleep", lambda s: None), \
            mock.patch.object(cleanup.erd_shards, "save") as save, \
            mock.patch.object(cleanup, "generate_report") as report_fn, \
            mock.patch.object(sys, "argv", ["x", "--org", "o", "--safe-only", "--apply"]), \
            contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(err):
        code = cleanup.main()
    check("cleanup_refuses_apply_on_errored_describe", code == 1 and not save.called
          and not report_fn.called and "o/Product2" in err.getvalue(), f"code={code} {err.getvalue()[-300:]}")

    fake = FakeRun({"Product2": fail3, "Pricebook2": [proc(0, ok_env("Pricebook2", [field("Name")]))]})
    objfile = os.path.join(os.environ.get("TMPDIR", "/tmp"), "erd_validator_describe_objs.txt")
    outfile = objfile + ".json"
    with open(objfile, "w") as f:
        f.write("Product2\nPricebook2\n")
    err = io.StringIO()
    with mock.patch.object(sf_describe.subprocess, "run", fake), \
            mock.patch.object(sf_describe, "_sleep", lambda s: None), \
            mock.patch.object(sys, "argv", ["x", "--org", "o", "--output", outfile, "--objects", objfile]), \
            contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(err):
        code = extract_schema.main()
    check("extract_schema_refuses_snapshot_on_errored_describe", code == 1 and not os.path.exists(outfile)
          and "Product2" in err.getvalue(), f"code={code} {err.getvalue()[-300:]}")
    check("extract_schema_leaves_no_outfile_on_errored", not os.path.exists(outfile))
    if os.path.exists(outfile):
        os.unlink(outfile)

    for env, label in ((NOT_FOUND_ENV, "canary_not_found"), (ALIAS_ENV, "unknown_alias")):
        fake = FakeRun({"Account": [proc(1, env)]})
        err = io.StringIO()
        with mock.patch.object(sf_describe.subprocess, "run", fake), \
                mock.patch.object(sf_describe, "_sleep", lambda s: None), \
                mock.patch.object(sys, "argv", ["x", "--org", "o", "--output", outfile,
                                                "--objects", objfile]), \
                contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(err):
            code = extract_schema.main()
        check(f"extract_schema_{label}_aborts_before_scan", code == 1 and fake.calls == ["Account"]
              and not os.path.exists(outfile), f"code={code} calls={fake.calls}")
        fake = FakeRun({"Account": [proc(1, env)]})
        err = io.StringIO()
        with mock.patch.object(sf_describe.subprocess, "run", fake), \
                mock.patch.object(sf_describe, "_sleep", lambda s: None), \
                mock.patch.object(cleanup.erd_shards, "save") as save, \
                mock.patch.object(cleanup, "generate_report") as report_fn, \
                mock.patch.object(sys, "argv", ["x", "--org", "o", "--safe-only", "--apply"]), \
                contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(err):
            code = cleanup.main()
        check(f"cleanup_{label}_aborts_before_scan", code == 1 and fake.calls == ["Account"]
              and not save.called and not report_fn.called, f"code={code} calls={fake.calls}")
    os.unlink(objfile)

    # Canary passes but every object reads not found for one org: cleanup refuses, per-org counts printed.
    script = {o: [proc(1, NOT_FOUND_ENV)] for o in objs}
    script["Account"] = [proc(0, ok_env("Account", [field("Name")])), proc(1, NOT_FOUND_ENV)]
    fake = FakeRun(script)
    out, err = io.StringIO(), io.StringIO()
    with mock.patch.object(sf_describe.subprocess, "run", fake), \
            mock.patch.object(cleanup.erd_shards, "save") as save, \
            mock.patch.object(cleanup, "generate_report") as report_fn, \
            mock.patch.object(sys, "argv", ["x", "--org", "o", "--safe-only", "--apply"]), \
            contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = cleanup.main()
    check("cleanup_refuses_all_not_found_org", code == 1 and not save.called and not report_fn.called
          and f"o: {len(objs)} of {len(objs)} objects not found" in out.getvalue()
          and "read every object as not found" in err.getvalue(), f"code={code} {err.getvalue()[-300:]}")

    helper = open(os.path.join(REPO, "scripts", "erd", "orphan_batch_helper.py"), encoding="utf-8").read()
    check("batch_helper_no_concurrency_override", '"--concurrency"' not in helper)

    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
        try:
            v.main(["--help"])
        except SystemExit:
            pass
    text = out.getvalue()
    check("help_documents_derivation", "cascadeDelete" in text and "System Administrator" in text
          and "default: 4" in text and "NOT_FOUND" in text, text[-400:])

    print("=" * 100)
    return harness.finish()


if __name__ == "__main__":
    sys.exit(main())
