#!/usr/bin/env python3
"""Read-only report of what a Revenue Cloud org actually has.

Part of the implementation-planning skill (SKILL.md, step 4). Standard library only.
Reports the org, every permission set license the org holds (total above zero), expression sets (pricing, rating,
discovery, qualification, constraint procedures) with their active versions, context
definitions, decision tables, product catalogs, constraint models, the catalog search index
and MCP servers, so a plan is checked against the org and not against what a build was
meant to leave behind.

    python3 org_truth.py --target-org <sf_alias_or_username> [--json] [--only SECTION[,SECTION]]

Strictly read-only. Every call is one of two shapes, checked before ``sf`` is started:
``sf data query -q <soql> --target-org <org> --json`` (optionally ``--use-tooling-api``) and
``sf api request rest <path> --target-org <org>`` (the default GET). The guard is an allowlist:
those flags and one positional path are accepted, and every other flag or argument is refused. ``--target-org`` is an sf alias or username; no token is
read or printed. A section that cannot be read is reported as ``unreadable`` with the
reason, never as zero, because an absent object or a permission gap would otherwise read as
"the org has none".

It reports on one org: a second ``--target-org`` is refused.

Org access: reads.

Exit codes: 0 = report printed (unreadable sections are in the report), 2 = usage error or
the org itself could not be reached, 3 = the read-only guard refused a call the script built
(a bug in this script; no write was sent).
"""
import argparse
import json
from datetime import datetime
import re
import subprocess
import sys

# The only command shapes this script may run. Checked on every call.
ALLOWED = (("data", "query"), ("api", "request", "rest"))
# Per command, the only flags the script uses: flag -> takes a value. Anything else is refused,
# so a flag sf adds later (a request file, a header, a method override) cannot slip through.
ALLOWED_FLAGS = {
    ("data", "query"): {"-q": True, "--target-org": True, "--json": False, "--use-tooling-api": False},
    ("api", "request", "rest"): {"--target-org": True},
}
TIMEOUT_SECONDS = 120


class ReadOnlyViolation(Exception):
    pass


def check_read_only(args):
    """Allow only the exact argv shapes this script builds. ``args`` excludes the leading ``sf``.

    ``data query``: ``-q <soql> --target-org <org> [--json] [--use-tooling-api]``.
    ``api request rest``: one positional ``/path`` and ``--target-org <org>``; the method is the
    default GET. Every other token, including every other flag, is refused.
    """
    shape = next((a for a in ALLOWED if tuple(args[:len(a)]) == a), None)
    if shape is None:
        raise ReadOnlyViolation(f"not a read command: sf {' '.join(args)}")
    flags, seen, positional, i = ALLOWED_FLAGS[shape], [], [], len(shape)
    while i < len(args):
        token = args[i]
        if token in flags:
            if token in seen:
                raise ReadOnlyViolation(f"repeated flag {token!r} in: sf {' '.join(args)}")
            seen.append(token)
            if flags[token]:
                i += 1
                if i >= len(args) or not args[i] or (token == "--target-org" and args[i].startswith("-")):
                    raise ReadOnlyViolation(f"{token} needs a value in: sf {' '.join(args)}")
        elif shape == ("api", "request", "rest") and token.startswith("/") and not positional:
            positional.append(token)
        else:
            raise ReadOnlyViolation(f"flag or argument {token!r} is not allowed in: sf {' '.join(args)}")
        i += 1
    required = ["--target-org"] + (["-q"] if shape == ("data", "query") else [])
    if any(r not in seen for r in required) or (shape == ("api", "request", "rest") and not positional):
        raise ReadOnlyViolation(f"incomplete read command: sf {' '.join(args)}")


def clean(text):
    """One line of sf output without ANSI codes and without the CLI's update and warning notices."""
    kept = []
    for line in re.sub(r"\x1b\[[0-9;]*[A-Za-z]", "", str(text or "")).splitlines():
        bare = line.strip().lstrip("\u203a").strip()
        if bare and "update available" not in bare and not bare.startswith("Warning:"):
            kept.append(bare)
    return " ".join(kept)


def sf_json(args):
    """Run a read-only sf command and return its parsed JSON. Raises RuntimeError with the reason."""
    check_read_only(args)
    try:
        proc = subprocess.run(["sf", *args], capture_output=True, text=True, encoding="utf-8", errors="replace", check=False, timeout=TIMEOUT_SECONDS)
    except subprocess.TimeoutExpired:
        raise RuntimeError(f"sf {' '.join(args[:2])} timed out after {TIMEOUT_SECONDS}s")
    except OSError as exc:
        raise RuntimeError(f"sf could not be run: {exc}")
    try:
        data = json.loads(proc.stdout)
    except ValueError:
        data = None
    if proc.returncode != 0:
        detail = data.get("message") if isinstance(data, dict) else None
        raise RuntimeError((clean(detail) or clean(proc.stderr) or clean(proc.stdout) or f"exit {proc.returncode}")[:300])
    if data is None:
        raise RuntimeError((clean(proc.stderr) or clean(proc.stdout) or "no output")[:300])
    if isinstance(data, list) and data and all(isinstance(e, dict) and "errorCode" in e for e in data):
        raise RuntimeError("; ".join(f"{e['errorCode']}: {e.get('message', '')}" for e in data)[:300])
    if isinstance(data, dict) and "result" in data and data.get("status", 0) != 0:
        raise RuntimeError(str(data.get("message") or data)[:300])
    if isinstance(data, dict) and data.get("name") and data.get("message") and "result" not in data:
        raise RuntimeError(data["message"][:300])
    return data.get("result", data) if isinstance(data, dict) and "result" in data else data


def query(org, soql, tooling=False):
    args = ["data", "query", "-q", soql, "--target-org", org, "--json"]
    if tooling:
        args.append("--use-tooling-api")
    result = sf_json(args)
    records = result.get("records") if isinstance(result, dict) else None
    if not isinstance(records, list):
        raise RuntimeError(f"query returned no records list: {str(result)[:200]}")
    # sf applies org-max-query-limit and still says done: only totalSize shows the loss.
    if result.get("done") is not True or result.get("totalSize") != len(records):
        raise RuntimeError(f"query result is incomplete: {len(records)} of {result.get('totalSize')} "
                           f"records, done={result.get('done')}")
    return [{k: v for k, v in r.items() if k != "attributes"} for r in records]


def parse_time(value):
    """An API timestamp (``...Z`` or ``...+0000``) as an aware datetime; RuntimeError if it cannot be read."""
    text = value.replace("Z", "+00:00") if isinstance(value, str) else ""
    if len(text) > 5 and text[-5] in "+-" and text[-3] != ":":
        text = text[:-2] + ":" + text[-2:]  # +0000 -> +00:00, for fromisoformat
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        parsed = None
    if parsed is None or parsed.tzinfo is None:
        raise RuntimeError(f"unreadable build time: {value!r}")
    return parsed


def get(org, path):
    return sf_json(["api", "request", "rest", path, "--target-org", org])


def latest_api_version(org):
    versions = get(org, "/services/data")
    if not (isinstance(versions, list) and versions and isinstance(versions[-1], dict) and versions[-1].get("version")):
        raise RuntimeError(f"/services/data returned no version list: {str(versions)[:200]}")
    return versions[-1]["version"]


# Each section returns a dict of facts. Sections are independent; a failure in one is isolated.

def _count(value, what):
    if isinstance(value, bool) or not isinstance(value, int):
        raise RuntimeError(f"{what} is not a number: {value!r}")
    return value


def _key(value, what):
    if not isinstance(value, str) or not value:
        raise RuntimeError(f"{what} is missing: {value!r}")
    return value


def sec_org(org):
    row = query(org, "SELECT Id, Name, IsSandbox, CreatedDate FROM Organization")[0]
    try:
        row["latestApiVersion"] = latest_api_version(org)
    except RuntimeError as exc:
        # The query above already proved the org is reachable; a version-list failure must not
        # suppress the other sections.
        row["latestApiVersion"] = None
        row["latestApiVersionUnreadable"] = str(exc)
    return row


def sec_licenses(org):
    """Every permission set license with a total above zero (status not read), so a core RLM license is never filtered out."""
    rows = query(org, "SELECT DeveloperName, TotalLicenses, UsedLicenses FROM PermissionSetLicense ORDER BY DeveloperName")
    for r in rows:
        _count(r["TotalLicenses"], f"{r['DeveloperName']} TotalLicenses")
        _count(r["UsedLicenses"], f"{r['DeveloperName']} UsedLicenses")
    return {"permissionSetLicenses": [r for r in rows if r["TotalLicenses"] > 0]}


def sec_procedures(org):
    types = query(org, "SELECT UsageType, COUNT(Id) n FROM ExpressionSet GROUP BY UsageType")
    rows = query(org, "SELECT ExpressionSet.ApiName, ExpressionSet.UsageType, ApiName, VersionNumber, Rank "
                      "FROM ExpressionSetVersion WHERE IsActive = true ORDER BY ExpressionSet.ApiName, VersionNumber")
    # Rank is compared within one expression set, so each row names its parent and usage type.
    for r in rows:
        parent = r.get("ExpressionSet")
        if not isinstance(parent, dict) or not parent.get("ApiName") or not parent.get("UsageType"):
            raise RuntimeError(f"active version has no parent expression set: {str(r)[:200]}")
    active = [{"expressionSet": r["ExpressionSet"]["ApiName"], "usageType": r["ExpressionSet"]["UsageType"],
               "ApiName": r["ApiName"], "VersionNumber": r["VersionNumber"], "Rank": r["Rank"]} for r in rows]
    return {"expressionSetsByUsageType": {_key(t["UsageType"], "UsageType"): _count(t["n"], "expression set count") for t in types}, "activeVersions": active}


def sec_context_definitions(org):
    return {"contextDefinitions": [r["DeveloperName"] for r in query(org, "SELECT DeveloperName FROM ContextDefinition ORDER BY DeveloperName")]}


def sec_decision_tables(org):
    by_status = query(org, "SELECT Status, COUNT(Id) n FROM DecisionTable GROUP BY Status")
    return {"decisionTablesByStatus": {_key(r["Status"], "decision table Status"): _count(r["n"], "decision table count") for r in by_status},
            "freshness": "run: cci task run check_decision_table_freshness --org <cci_alias>"}


def sec_catalogs(org):
    out = {}
    for label, obj in (("catalogs", "ProductCatalog"), ("categories", "ProductCategory"), ("products", "Product2")):
        out[label] = _count(query(org, f"SELECT COUNT(Id) n FROM {obj}")[0]["n"], f"{obj} count")
    return out


def sec_constraint_models(org):
    rows = query(org, "SELECT ApiName FROM ExpressionSet WHERE UsageType = 'Constraint' ORDER BY ApiName")
    return {"constraintModels": [r["ApiName"] for r in rows]}


INDEX_LOGS_REQUESTED = 100  # numberOfIndexLogs accepts 0 through 100 (default 25)


def _list_field(obj, name, where):
    value = obj.get(name)
    if not isinstance(value, list):
        raise RuntimeError(f"{where} has no {name} list: {str(obj)[:200]}")
    return value


def sec_search_index(org):
    response = get(org, f"/services/data/v{latest_api_version(org)}/connect/pcm/index/snapshots"
                        f"?numberOfIndexLogs={INDEX_LOGS_REQUESTED}")
    if not isinstance(response, dict):
        raise RuntimeError(f"snapshots response is not an object: {str(response)[:200]}")
    if response.get("errors"):
        raise RuntimeError(f"snapshots response carries errors: {str(response['errors'])[:200]}")
    snaps = _list_field(response, "snapshots", "snapshots response")
    logs, capped, returned = [], False, 0
    for snap in snaps:
        if not isinstance(snap, dict) or not isinstance(snap.get("activationStatus"), str):
            raise RuntimeError(f"snapshot has no activationStatus: {str(snap)[:200]}")
        if snap["activationStatus"] == "EXPIRED":
            continue  # expired snapshots are never read for builds, so their logs are not counted
        for index in _list_field(snap, "snapshotIndexes", "snapshot"):
            index_logs = _list_field(index, "indexLogs", "snapshot index")
            if any(not isinstance(log, dict) for log in index_logs):
                raise RuntimeError(f"index log is not an object: {str(index_logs)[:200]}")
            # A build can finish on a snapshot that is not active yet, so completed builds are read
            # from every snapshot that is not expired (as check_search_index_readiness does).
            returned += len(index_logs)
            capped = capped or len(index_logs) >= INDEX_LOGS_REQUESTED
            logs.extend(index_logs)
    done = []
    for log in logs:
        if not isinstance(log.get("indexBuildStatus"), str):
            raise RuntimeError(f"index log has no indexBuildStatus: {str(log)[:200]}")
        if log["indexBuildStatus"] == "COMPLETED":
            if not log.get("completionTime"):
                raise RuntimeError(f"completed build has no completionTime: {str(log)[:200]}")
            done.append(log["completionTime"])
    latest = max(done, key=parse_time) if done else None
    active = [s for s in snaps if s["activationStatus"] == "ACTIVE"]
    return {"snapshots": len(snaps), "activeSnapshots": len(active), "indexLogsReturned": returned,
            "indexLogsCapped": capped, "lastCompletedBuild": latest,
            "note": "lastCompletedBuild is the newest completed build among the index logs returned for snapshots that are not expired"
                    + (f" ({INDEX_LOGS_REQUESTED} per index, the most the API returns); older builds are not visible" if capped else ""),
            "readiness": "run: cci task run check_search_index_readiness --org <cci_alias> (compares with org creation)"}


def sec_mcp(org):
    defs = [r["DeveloperName"] for r in query(org, "SELECT DeveloperName FROM McpServerDefinition ORDER BY DeveloperName", tooling=True)]
    access = query(org, "SELECT DeveloperName, Active FROM McpServerAccess ORDER BY DeveloperName", tooling=True)
    return {"customServerDefinitions": defs, "accessRows": access,
            "note": "configured, not proof a server is served (see mcp-integration); "
                    "fuller audit: cci task run configure_mcp_servers -o operation list --org <cci_alias>"}


SECTIONS = {
    "org": sec_org, "licenses": sec_licenses, "procedures": sec_procedures,
    "contexts": sec_context_definitions, "decision-tables": sec_decision_tables,
    "catalogs": sec_catalogs, "constraint-models": sec_constraint_models,
    "search-index": sec_search_index, "mcp": sec_mcp,
}


def collect(org, only=None, sections=None):
    report = {}
    for name, fn in (sections or SECTIONS).items():
        if only is not None and name not in only:
            continue
        try:
            report[name] = fn(org)
        except ReadOnlyViolation:
            raise
        except Exception as exc:  # any failure reads as unreadable, never as zero
            report[name] = {"unreadable": f"{type(exc).__name__}: {exc}" if not isinstance(exc, RuntimeError) else str(exc)}
    return report


def render(report):
    lines = []
    for name, facts in report.items():
        lines.append(f"## {name}")
        if "unreadable" in facts:
            lines.append(f"- unreadable: {facts['unreadable']}")
        for key, val in facts.items():
            if key != "unreadable":
                lines.append(f"- {key}: {json.dumps(val, default=str)}")
        lines.append("")
    return "\n".join(lines)


class OneOrg(argparse.Action):
    """Refuse a second --target-org. argparse would keep the last one without a word, and the report would be about
    another org than the first one named. Refuse a blank one too: it would leave the org to the sf CLI. The parsed
    options then carry a mark, `_target_org_given`, also in vars(args)."""

    def __call__(self, parser, namespace, value, option_string=None):
        mark = f"_{self.dest}_given"
        if hasattr(namespace, mark):
            parser.error("--target-org is given more than once; give it once")
        if not value.strip():
            parser.error("--target-org is blank, as an unset shell variable gives; name an org")
        setattr(namespace, mark, True)
        setattr(namespace, self.dest, value)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--target-org", action=OneOrg, required=True, help="sf alias or username")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--only", help="comma-separated sections: " + ", ".join(SECTIONS))
    a = ap.parse_args(argv)
    if not a.target_org or a.target_org.startswith("-"):
        ap.error("--target-org must be an sf alias or username, not a flag")
    only = None
    if a.only is not None:
        only = {name.strip() for name in a.only.split(",") if name.strip()}
        if not only:
            ap.error("--only needs at least one section: " + ", ".join(SECTIONS))
    if only and only - set(SECTIONS):
        ap.error("unknown section(s): " + ", ".join(sorted(only - set(SECTIONS))))
    try:
        probe = collect(a.target_org, {"org"})
        if "unreadable" in probe["org"]:
            print("org section unreadable (unreachable, or an unexpected result): " + probe["org"]["unreadable"], file=sys.stderr)
            return 2
        rest = collect(a.target_org, (only - {"org"}) if only is not None else None, {k: v for k, v in SECTIONS.items() if k != "org"})
    except ReadOnlyViolation as exc:
        print(f"read-only guard refused: {exc} (bug)", file=sys.stderr)
        return 3
    report = {**(probe if not only or "org" in only else {}), **rest}
    print(json.dumps(report, indent=2, default=str) if a.json else render(report))
    return 0


if __name__ == "__main__":
    sys.exit(main())
