#!/usr/bin/env python3
"""Check what one user can see or write, by running a throwaway Apex test as that user.

Anonymous Apex rejects ``System.runAs``, so a user-mode check as another user needs a
test class. This script writes one, creates it through the Tooling API, runs it with the
test runner and reads the result back:

1. Generate an ``@isTest(SeeAllData=true)`` class named ``TmpRunAsProbe_<UTC timestamp>``.
   ``SeeAllData`` lets it read the org's real records; ``System.runAs`` switches to an
   existing active user looked up by ``Username``.
2. Inside ``runAs``: object CRUD from the describe, ``Database.query(soql,
   AccessLevel.USER_MODE)`` (sharing, restriction rules, CRUD and FLS of that user), then
   optionally user-mode ``update`` or ``delete`` of the rows that query returned, and a
   user-mode ``insert`` of one record. Outside ``runAs`` the same query runs in system mode
   for comparison.
3. The test ends on a deliberate failed assertion whose message carries the results as
   JSON, so the "failed" outcome is expected; the script parses the message.
4. The class is deleted afterwards unless ``--keep-class``.

Two quirks shape this [Measured: 2026-11-30, 264 scratch org]. A class created through the
Tooling API compiled *static* SOQL on ``User`` against a schema without ``IsActive`` or
``Profile`` ("No such column 'IsActive' on entity 'User'"), so the user lookup is dynamic
SOQL. And ``sf api request rest --method DELETE`` was refused ("No 'mode' found in 'body'
entry"), so the class is removed with ``sf data delete record --use-tooling-api``.

Test DML always rolls back when the test ends, so the DML probes change nothing in the org.

    python3 "<skill_dir>/scripts/run_as_probe.py" --target-org <sf_alias> --username <user> \\
        --query "SELECT Id FROM Contract"
    python3 "<skill_dir>/scripts/run_as_probe.py" --target-org <sf_alias> --username <user> \\
        --query "SELECT Id FROM Contract WHERE Status = 'Draft'" --dml update
    python3 "<skill_dir>/scripts/run_as_probe.py" --target-org <sf_alias> --username <user> \\
        --insert Contract --set AccountId=<account id> --set Status=Draft

Every org call is ``sf ... --target-org <alias>``; no token is read or printed. Needs an
org that accepts Apex classes from the Tooling API (scratch, sandbox, developer edition).
``--preview`` prints the generated class and the ``sf`` commands and calls nothing.

Read-back: the result's ``targetOrg`` and ``class`` name what ran where. To see that nothing
stayed, run ``sf data query --use-tooling-api -q "SELECT Name FROM ApexClass WHERE Name LIKE
'TmpRunAsProbe%'" --target-org <sf_alias>``: it returns no rows unless ``--keep-class`` was given.

Org access: deletes.
It creates one throwaway Apex class and deletes it again (unless ``--keep-class``); the
test's own DML is rolled back. No other record is changed.

Exit codes: 0 = the probe ran and printed its result, or ``--preview`` printed its plan,
1 = creating or running the class failed, the class did not compile or the probe failed
before reporting, 2 = usage error (including a malformed ``--api-version``), no ``sf``, or no
API version could be worked out (no sign-in to the org, say; the CLI's own reason is printed).
A failed delete of the class only prints a WARNING naming it; the exit code is unchanged.
"""

import argparse
import json
import re
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Optional, Sequence

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE / "_shared")]
_no_bytecode = sys.dont_write_bytecode
sys.dont_write_bytecode = True  # a run leaves no __pycache__ in the skill's folder
try:
    from sf_errors import sf_error_detail  # noqa: E402
finally:  # a process that imports this file keeps its own setting
    sys.dont_write_bytecode = _no_bytecode

CLASS_PREFIX = "TmpRunAsProbe_"
MARKER = "RUNAS_PROBE_RESULT "
TIMEOUT = 600


class OneOrg(argparse.Action):
    """Refuse a second org, of which argparse would keep the last without a word, and a blank one."""

    def __call__(self, parser, namespace, value, option_string=None):
        if hasattr(namespace, "_target_org_given"):
            parser.error("--target-org is given more than once; give it once")
        if not (value or "").strip():
            parser.error("--target-org is blank, as an unset shell variable gives; name an org")
        namespace._target_org_given = True
        namespace.target_org = value


class ProbeError(RuntimeError):
    """An `sf` call failed or the probe produced no result."""


class SetupError(ProbeError):
    """The run cannot start: no API version can be worked out (exit 2, not 1)."""


def repo_api_version(here: Path = HERE) -> Optional[str]:
    """The API version in this clone's sfdx-project.json; None when the skill is not in one.

    A clone is <root>/skills/<skill>/scripts. Only <root> is read: a skill folder installed
    under some other project must not take that project's version.
    """
    parents = here.parents  # [skill, skills, root]
    if len(parents) < 3 or parents[1].name != "skills":
        return None
    project = parents[2] / "sfdx-project.json"
    try:
        return str(json.loads(project.read_text())["sourceApiVersion"])
    except (OSError, ValueError, KeyError):
        return None


def org_api_version(org: str) -> str:
    """The API version `sf org display` reports for the org."""
    try:
        out = sf_json(org_display_cmd(org))
    except ProbeError as exc:
        raise SetupError(f"could not read the API version of {org}: {exc}; "
                         "sign in to it or pass --api-version") from None
    version = (out.get("result") or {}).get("apiVersion")
    if not version:
        # sf --json reports a failure (unknown alias, no sign-in) as JSON on stdout, not as an exit
        # the caller sees; carry its own message through.
        reason = out.get("message") or "no apiVersion in the answer"
        raise SetupError(f"could not read the API version of {org}: {reason}; "
                         "sign in to it or pass --api-version")
    return str(version)


def org_display_cmd(org: str) -> List[str]:
    return ["org", "display", "--target-org", org]


def apex_str(value: str) -> str:
    """Quote a Python string as an Apex string literal."""
    escaped = (value.replace("\\", "\\\\").replace("'", "\\'")
               .replace("\n", "\\n").replace("\r", "\\r"))
    return "'" + escaped + "'"


def query_object(soql: str) -> Optional[str]:
    """The object a SOQL query reads (its outer FROM), or None. Subqueries are stripped first."""
    text = soql or ""
    while True:
        stripped = re.sub(r"\([^()]*\)", " ", text)
        if stripped == text:
            break
        text = stripped
    match = re.search(r"\bFROM\s+(\w+)", text, re.IGNORECASE)
    return match.group(1) if match else None


def class_name(now: Optional[datetime] = None) -> str:
    now = now or datetime.now(timezone.utc)
    return CLASS_PREFIX + now.strftime("%Y%m%d%H%M%S")


def build_apex(name: str, username: str, soql: str = "", dml: str = "",
               insert_object: str = "", insert_values: Optional[Dict[str, str]] = None) -> str:
    """The test class source. Every input lands in an Apex string literal, never in code."""
    objects = [o for o in (query_object(soql), insert_object) if o]
    objects = list(dict.fromkeys(objects))
    return f"""@isTest(SeeAllData=true)
private class {name} {{
    // Generated by run_as_probe.py. Throwaway: deleted after the run unless --keep-class.
    // Test DML rolls back when the test ends.
    static String errText(Database.Error e) {{
        return String.valueOf(e.getStatusCode()) + ': ' + e.getMessage();
    }}

    static Object coerce(Schema.DisplayType t, String v) {{
        if (t == Schema.DisplayType.DATE) return Date.valueOf(v);
        if (t == Schema.DisplayType.DATETIME) return (Datetime) JSON.deserialize('"' + v + '"', Datetime.class);
        if (t == Schema.DisplayType.BOOLEAN) return Boolean.valueOf(v);
        if (t == Schema.DisplayType.INTEGER) return Integer.valueOf(v);
        if (t == Schema.DisplayType.DOUBLE || t == Schema.DisplayType.CURRENCY
                || t == Schema.DisplayType.PERCENT) return Decimal.valueOf(v);
        return v;
    }}

    @isTest
    static void probe() {{
        String username = {apex_str(username)};
        String soql = {apex_str(soql)};
        String dml = {apex_str(dml)};
        String insertObject = {apex_str(insert_object)};
        String insertValues = {apex_str(json.dumps(insert_values or {}))};
        List<String> objects = (List<String>) JSON.deserialize({apex_str(json.dumps(objects))}, List<String>.class);
        Map<String, Object> out = new Map<String, Object>();

        // Dynamic on purpose: a class created through the Tooling API compiled static SOQL on User
        // against a schema without IsActive or Profile.
        User u = (User) Database.query('SELECT Id, Username FROM User '
            + 'WHERE Username = :username AND IsActive = true LIMIT 1');
        out.put('user', u.Username);
        if (soql != '') {{
            out.put('systemModeRows', Database.query(soql, AccessLevel.SYSTEM_MODE).size());
        }}

        System.runAs(u) {{
            Map<String, Object> crud = new Map<String, Object>();
            for (String n : objects) {{
                Schema.SObjectType t = Schema.getGlobalDescribe().get(n);
                if (t == null) {{
                    crud.put(n, 'unknown object');
                    continue;
                }}
                Schema.DescribeSObjectResult d = t.getDescribe();
                crud.put(d.getName(), new Map<String, Object>{{
                    'read' => d.isAccessible(), 'create' => d.isCreateable(),
                    'edit' => d.isUpdateable(), 'delete' => d.isDeletable()}});
            }}
            out.put('crud', crud);

            List<SObject> rows;
            if (soql != '') {{
                try {{
                    rows = Database.query(soql, AccessLevel.USER_MODE);
                    out.put('userModeRows', rows.size());
                }} catch (Exception e) {{
                    out.put('queryError', e.getTypeName() + ': ' + e.getMessage());
                }}
            }}

            if (rows != null && dml != '') {{
                Map<String, Object> res = new Map<String, Object>{{'operation' => dml, 'attempted' => rows.size()}};
                List<String> errors = new List<String>();
                Integer ok = 0;
                try {{
                    if (dml == 'update') {{
                        for (Database.SaveResult r : Database.update(rows, false, AccessLevel.USER_MODE)) {{
                            if (r.isSuccess()) ok++; else errors.add(errText(r.getErrors()[0]));
                        }}
                    }} else {{
                        for (Database.DeleteResult r : Database.delete(rows, false, AccessLevel.USER_MODE)) {{
                            if (r.isSuccess()) ok++; else errors.add(errText(r.getErrors()[0]));
                        }}
                    }}
                }} catch (Exception e) {{
                    errors.add(e.getTypeName() + ': ' + e.getMessage());
                }}
                res.put('succeeded', ok);
                res.put('errors', errors.size() > 5 ? new List<String>{{errors[0], errors[1], errors[2], errors[3], errors[4]}} : errors);
                out.put('dml', res);
            }}

            if (insertObject != '') {{
                Map<String, Object> res = new Map<String, Object>{{'object' => insertObject}};
                try {{
                    Schema.SObjectType t = Schema.getGlobalDescribe().get(insertObject);
                    if (t == null) throw new IllegalArgumentException('unknown object ' + insertObject);
                    Map<String, Schema.SObjectField> fields = t.getDescribe().fields.getMap();
                    SObject rec = t.newSObject();
                    Map<String, Object> vals = (Map<String, Object>) JSON.deserializeUntyped(insertValues);
                    for (String f : vals.keySet()) {{
                        rec.put(f, coerce(fields.get(f).getDescribe().getType(), String.valueOf(vals.get(f))));
                    }}
                    Database.SaveResult r = Database.insert(rec, false, AccessLevel.USER_MODE);
                    res.put('succeeded', r.isSuccess());
                    if (!r.isSuccess()) res.put('error', errText(r.getErrors()[0]));
                }} catch (Exception e) {{
                    res.put('succeeded', false);
                    res.put('error', e.getTypeName() + ': ' + e.getMessage());
                }}
                out.put('insert', res);
            }}
        }}
        System.assert(false, '{MARKER}' + JSON.serialize(out));
    }}
}}
"""


def sf_json(args: Sequence[str], stdin: Optional[str] = None) -> dict:
    """Run `sf ... --json` and return the parsed output (stdout carries JSON on failure too)."""
    proc = subprocess.run(["sf", *args, "--json"], input=stdin, capture_output=True,
                          text=True, timeout=TIMEOUT)
    try:
        return json.loads(proc.stdout)
    except json.JSONDecodeError:
        raise ProbeError(sf_error_detail(proc)) from None


def create_cmd(org: str, version: str) -> List[str]:
    return ["api", "request", "rest", f"/services/data/v{version}/tooling/sobjects/ApexClass",
            "--method", "POST", "--body", "-", "--target-org", org]


def run_cmd(org: str, name: str) -> List[str]:
    return ["apex", "run", "test", "--class-names", name, "--synchronous",
            "--result-format", "json", "--target-org", org]


def delete_cmd(org: str, class_id: str) -> List[str]:
    # Not `sf api request rest --method DELETE`: sf 2.159 refused it with or without an empty
    # body ("No 'mode' found in 'body' entry").
    return ["data", "delete", "record", "--use-tooling-api", "--sobject", "ApexClass",
            "--record-id", class_id, "--target-org", org]


def create_class(org: str, version: str, name: str, body: str) -> str:
    """Create (and compile) the class; return its Id. Pinned to the project API version."""
    payload = {"Name": name, "Body": body, "ApiVersion": float(version)}
    out = sf_json(create_cmd(org, version), stdin=json.dumps(payload))
    result = out.get("result")
    if not result or not isinstance(result, dict):
        # sf failed before any HTTP call (unknown or expired --target-org): no result, only a message.
        # No sign-in is a setup error (exit 2), the same whether the version was pinned or looked up.
        raise SetupError(f"creating {name} failed: {out.get('message') or json.dumps(out)[:1500]}")
    # On an HTTP error sf --json nests the response under result.body, beside the headers;
    # only the body is reported.
    body_out = result.get("body", result)
    if isinstance(body_out, dict) and body_out.get("id"):
        return body_out["id"]
    raise ProbeError(f"creating {name} failed: {json.dumps(body_out)[:1500]}")


def delete_class(org: str, class_id: str) -> bool:
    try:
        return sf_json(delete_cmd(org, class_id)).get("status", 1) == 0
    except ProbeError:
        return False


def parse_result(run_output: dict) -> dict:
    """The probe's JSON from the test result, or ProbeError with the test's own message."""
    tests = (run_output.get("result") or {}).get("tests") or []
    if not tests:
        raise ProbeError("the test run returned no result: " + json.dumps(run_output)[:1500])
    message = tests[0].get("Message") or ""
    idx = message.find(MARKER)
    if idx < 0:
        raise ProbeError(f"the probe failed before reporting: {message} {tests[0].get('StackTrace') or ''}".strip())
    return json.loads(message[idx + len(MARKER):])


def parse_sets(pairs: Sequence[str]) -> Dict[str, str]:
    values = {}
    for pair in pairs:
        field, sep, value = pair.partition("=")
        if not sep or not field:
            raise ValueError(f"--set expects FIELD=VALUE, got {pair!r}")
        values[field.strip()] = value
    return values


def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--target-org", action=OneOrg, required=True, help="sf CLI alias or username (not a CCI alias)")
    ap.add_argument("--username", required=True, help="Username of the active user to run as")
    ap.add_argument("--query", default="", help="SOQL to count in user mode (and in system mode for comparison)")
    ap.add_argument("--dml", choices=("update", "delete"), default="",
                    help="user-mode DML on the rows --query returned (rolled back)")
    ap.add_argument("--insert", default="", metavar="SOBJECT", help="user-mode insert of one record (rolled back)")
    ap.add_argument("--set", action="append", default=[], metavar="FIELD=VALUE",
                    help="field value for --insert; repeatable")
    ap.add_argument("--keep-class", action="store_true", help="leave the test class in the org")
    ap.add_argument("--api-version", default=None,
                    help="API version of the class, e.g. 67.0 (default: the clone's sfdx-project.json, "
                         "else the org's own)")
    ap.add_argument("--preview", action="store_true",
                    help="print the class and the sf commands, call nothing")
    args = ap.parse_args(argv)

    if not args.query and not args.insert:
        ap.error("give --query, --insert or both")
    if args.dml and not args.query:
        ap.error("--dml needs --query")
    if args.set and not args.insert:
        ap.error("--set needs --insert")
    if args.api_version is not None and not re.fullmatch(r"\d+\.0", args.api_version):
        ap.error(f"--api-version expects a number such as 67.0, got {args.api_version!r}")
    try:
        values = parse_sets(args.set)
    except ValueError as exc:
        ap.error(str(exc))

    if shutil.which("sf") is None and not args.preview:
        print("ERROR: the sf CLI is not on PATH.", file=sys.stderr)
        return 2
    name = class_name()
    body = build_apex(name, args.username, args.query, args.dml, args.insert, values)
    class_id = None
    try:
        known = args.api_version or repo_api_version()
        version = known or ("<the org's API version>" if args.preview else org_api_version(args.target_org))
        if args.preview:
            print(f"# class {name}, API version {version}\n{body}")
            cmds = [] if known else [org_display_cmd(args.target_org)]
            cmds += [create_cmd(args.target_org, version), run_cmd(args.target_org, name)]
            if not args.keep_class:
                cmds.append(delete_cmd(args.target_org, "<class id>"))
            for cmd in cmds:
                print("sf " + " ".join(cmd))
            return 0
        class_id = create_class(args.target_org, version, name, body)
        result = parse_result(sf_json(run_cmd(args.target_org, name)))
    except ProbeError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2 if isinstance(exc, SetupError) else 1
    finally:
        if class_id and not args.keep_class:
            if not delete_class(args.target_org, class_id):
                print(f"WARNING: could not delete {name} ({class_id}); delete it by hand.", file=sys.stderr)
    result["targetOrg"] = args.target_org
    result["class"] = name
    result["classKept"] = bool(args.keep_class)
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
