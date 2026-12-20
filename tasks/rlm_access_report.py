"""report_org_access: read what an org offers (permission set licenses, permission sets, permission
set groups), what the build's users hold, and compare both with what the flows assign.

Read-only: SOQL queries and local files. Why: docs/references/org-access-report.md.
"""
import json
import time
from pathlib import Path

# Import before CumulusCI: cumulusci's project_config does sys.modules.setdefault("tasks", <synthetic>) and then
# sets tasks.__path__ = [], which empties the repo package's path, so a later `tasks.*` import fails.
from tasks.access_catalog import (
    KINDS, RUNNING_USER, CatalogError, attention, build_report, collect_intent, compare_baseline, differs,
    load_catalog, to_baseline,
)
from tasks.soql_utils import option_flag, option_text, project_api_version, soql_quote

# Why: .cursor/skills/cci-orchestration/custom-task-authoring.md → Import Pattern.
try:
    import requests
    import yaml
    from cumulusci.core.exceptions import CommandException, TaskOptionsError
    from cumulusci.tasks.salesforce import BaseSalesforceTask
except ImportError:  # pragma: no cover - exercised only in the offline test environment
    requests = None
    yaml = None
    BaseSalesforceTask = object
    CommandException = Exception
    TaskOptionsError = Exception

CONNECTION_ATTEMPTS = 3
DEFAULT_CATALOG = "config/access_catalog.yml"
STATE_TEXT = {
    "assigned": "assigned",
    "skipped_absent": "skipped: not on this org (when available)",
    "flag_off": "not run: its step's flag is off",
    "undetermined": "could not tell whether its step runs",
    "missing": "MISSING: its step runs, and the org does not have it",
    "not_assigned": "NOT ASSIGNED: on the org, its step runs, the user does not hold it",
    "no_seat": "NO SEAT: on the org with no free seat, and the user does not hold it",
    "no_such_user": "NO SUCH USER: no active user has this alias",
}


class ReportOrgAccess(BaseSalesforceTask):
    task_options = {
        "flow": {
            "description": "The flow whose assignment steps state what the build assigns. Default prepare_rlm_org.",
            "required": False,
        },
        "catalog": {
            "description": f"Path to the access catalog, relative to the repository root. Default {DEFAULT_CATALOG}.",
            "required": False,
        },
        "baseline": {
            "description": "Path to a saved baseline to compare with, relative to the repository root "
                           "(config/access_baselines/<name>.json). Omit to report without comparing.",
            "required": False,
        },
        "write_baseline": {
            "description": "Path to write this org's result to as a new baseline, relative to the repository root. "
                           "Review the diff before committing it.",
            "required": False,
        },
        "strict": {
            "description": "True fails the task when a name needs attention or the org differs from the baseline. "
                           "Default False: the task reports and passes.",
            "required": False,
        },
        "output_dir": {
            "description": "Folder for snapshot.json and report.json. Default .access/<org name> under the "
                           "output folder (the repository root when run inside a clone).",
            "required": False,
        },
    }

    def _run_task(self):
        flow = option_text(self.options.get("flow"), "flow", TaskOptionsError) or "prepare_rlm_org"
        catalog_path = option_text(self.options.get("catalog"), "catalog", TaskOptionsError) or DEFAULT_CATALOG
        baseline_path = option_text(self.options.get("baseline"), "baseline", TaskOptionsError)
        write_path = option_text(self.options.get("write_baseline"), "write_baseline", TaskOptionsError)
        strict = option_flag(self.options.get("strict"), "strict", TaskOptionsError)
        output_dir = option_text(self.options.get("output_dir"), "output_dir", TaskOptionsError)
        repo_root = Path(self.project_config.repo_root)

        try:
            catalog = load_catalog(self._read_yaml(repo_root / catalog_path))
            baseline = self._read_json(repo_root / baseline_path) if baseline_path else None
            flags = dict(self.project_config.project__custom or {})
            org = {"org_type": self.org_config.org_type, "scratch": bool(self.org_config.scratch),
                   "name": self.org_config.name}
            intent = collect_intent(self.project_config.config.get("flows") or {}, flow, flags, org)
        except CatalogError as exc:
            raise TaskOptionsError(str(exc)) from None

        aliases = sorted({e["assignee"] for e in intent if e["assignee"] != RUNNING_USER})
        snapshot = self._snapshot(aliases)
        report = build_report(intent, catalog, snapshot)
        try:
            diff = compare_baseline(report, baseline) if baseline is not None else None
        except CatalogError as exc:
            raise TaskOptionsError(f"{baseline_path}: {exc}") from None

        out = Path(output_dir) if output_dir else self._default_output_dir(repo_root)
        out.mkdir(parents=True, exist_ok=True)
        (out / "snapshot.json").write_text(json.dumps(snapshot, indent=1, sort_keys=True) + "\n")
        (out / "report.json").write_text(json.dumps(
            {"flow": flow, "baseline": baseline_path, "baseline_diff": diff, **report}, indent=1, sort_keys=True) + "\n")
        if write_path:
            target = repo_root / write_path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(json.dumps(to_baseline(report, target.stem), indent=1, sort_keys=True) + "\n")
            self.logger.info(f"Baseline written: {write_path}")

        self._log(report, diff, baseline_path, out)
        problems = attention(report)
        if strict and (problems or (diff is not None and differs(diff))):
            raise CommandException(
                f"Org access check failed: {len(problems)} name(s) need attention"
                + (", and the org differs from the baseline" if diff is not None and differs(diff) else "")
                + f". See {out / 'report.json'}.")

    # --- local files ---

    def _read_yaml(self, path):
        try:
            return yaml.safe_load(path.read_text())
        except (OSError, yaml.YAMLError) as exc:
            raise CatalogError(f"cannot read {path}: {exc}") from None

    def _read_json(self, path):
        try:
            return json.loads(path.read_text())
        except (OSError, ValueError) as exc:
            raise CatalogError(f"cannot read {path}: {exc}") from None

    def _default_output_dir(self, repo_root):
        from scripts._output_root import output_root
        try:
            root = output_root(repo_root)
        except OSError as exc:
            raise TaskOptionsError(f"{exc} (or pass -o output_dir <folder>)") from None
        return root / ".access" / self.org_config.name

    # --- the org ---

    def _query(self, soql):
        base = self.org_config.instance_url.rstrip("/")
        url = f"{base}/services/data/v{project_api_version(self.project_config, TaskOptionsError)}/query/"
        headers = {"Authorization": f"Bearer {self.org_config.access_token}"}
        records, params = [], {"q": soql}
        while url:
            for attempt in range(1, CONNECTION_ATTEMPTS + 1):
                try:
                    response = requests.get(url, headers=headers, params=params, timeout=120)
                    break
                except (requests.exceptions.ConnectionError, requests.exceptions.Timeout):
                    if attempt == CONNECTION_ATTEMPTS:
                        raise
                    time.sleep(2 * attempt)
            if not response.ok:
                raise CommandException(f"Query failed ({response.status_code}): {response.text[:500]}\n{soql}")
            body = response.json()
            records += body.get("records", [])
            url, params = (base + body["nextRecordsUrl"] if body.get("nextRecordsUrl") else None), None
        return records

    def _snapshot(self, aliases):
        licenses = self._query(
            "SELECT DeveloperName, TotalLicenses, UsedLicenses, Status FROM PermissionSetLicense")
        sets = self._query(
            "SELECT Name, NamespacePrefix, IsCustom FROM PermissionSet "
            "WHERE IsOwnedByProfile = false AND Type != 'Group'")
        groups = self._query("SELECT DeveloperName, NamespacePrefix, Status FROM PermissionSetGroup")
        available = {
            "license": {r["DeveloperName"]: {"total": r.get("TotalLicenses"), "used": r.get("UsedLicenses"),
                                             "status": r.get("Status")} for r in licenses},
            "permission_set": {r["Name"]: {"namespace": r.get("NamespacePrefix"), "custom": bool(r.get("IsCustom"))}
                               for r in sets},
            "group": {r["DeveloperName"]: {"namespace": r.get("NamespacePrefix"), "status": r.get("Status")}
                      for r in groups},
        }
        # What the platform or a package put on the org, as opposed to what this build deployed.
        platform = {
            "license": sorted(available["license"]),
            "permission_set": sorted(n for n, m in available["permission_set"].items() if not m["custom"]),
            "group": sorted(n for n, m in available["group"].items() if m["namespace"]),
        }

        user_id = self._running_user_id()
        users = {user_id: RUNNING_USER}
        if aliases:
            quoted = ", ".join(soql_quote(a) for a in aliases)
            for row in self._query(f"SELECT Id, Alias FROM User WHERE IsActive = true AND Alias IN ({quoted})"):
                users.setdefault(row["Id"], row["Alias"])
        assigned = {label: {k: [] for k in KINDS} for label in users.values()}
        ids = ", ".join(soql_quote(i) for i in users)
        for row in self._query(
                "SELECT AssigneeId, PermissionSet.Name, PermissionSetGroup.DeveloperName FROM PermissionSetAssignment "
                f"WHERE AssigneeId IN ({ids}) AND PermissionSet.IsOwnedByProfile = false"):
            holder = assigned[users[row["AssigneeId"]]]
            group = (row.get("PermissionSetGroup") or {}).get("DeveloperName")
            if group:
                holder["group"].append(group)
            else:
                holder["permission_set"].append((row.get("PermissionSet") or {}).get("Name"))
        for row in self._query(
                "SELECT AssigneeId, PermissionSetLicense.DeveloperName FROM PermissionSetLicenseAssign "
                f"WHERE AssigneeId IN ({ids})"):
            assigned[users[row["AssigneeId"]]]["license"].append(
                (row.get("PermissionSetLicense") or {}).get("DeveloperName"))
        for holder in assigned.values():
            for kind in KINDS:
                holder[kind] = sorted({n for n in holder[kind] if n})
        return {"available": available, "platform": platform, "assigned": assigned}

    def _running_user_id(self):
        username = self.org_config.username
        rows = self._query(f"SELECT Id FROM User WHERE Username = {soql_quote(username)}")
        if not rows:
            raise CommandException("The running user was not found in the org")
        return rows[0]["Id"]

    # --- the summary ---

    def _log(self, report, diff, baseline_path, out):
        log = self.logger.info
        log("Org access report")
        for state, count in report["counts"].items():
            log(f"  {count:4d}  {STATE_TEXT.get(state, state)}")
        problems = attention(report)
        for item in problems:
            who = "" if item["assignee"] == RUNNING_USER else f" for {item['assignee']}"
            self.logger.warning(
                f"  {item['kind']} {item['name']}{who}: {STATE_TEXT[item['state']]} ({', '.join(item['steps'])})")
        for entry in report["catalog_names_no_step_assigns"]:
            self.logger.warning(f"  catalog lists {entry} as when_available, but no step of the flow assigns it")
        counts = ", ".join(f"{len(report['unnamed_available'][k])} {k}" for k in KINDS)
        log(f"On the org and named by no step or catalog entry: {counts}")
        if diff is None:
            log("No baseline given: pass -o baseline <path> to see only what changed.")
        elif not differs(diff):
            log(f"Matches the baseline {baseline_path}.")
        else:
            self.logger.warning(f"Differs from the baseline {baseline_path}:")
            labels = {"new_unnamed": "new on the org, in no step or catalog entry",
                      "no_longer_unnamed": "in the baseline, now gone from the org or named",
                      "newly_skipped": "now skipped as absent", "no_longer_skipped": "no longer skipped"}
            for key, label in labels.items():
                if diff[key]:
                    self.logger.warning(f"  {label}: {', '.join(diff[key])}")
        log(f"Written: {out / 'snapshot.json'} and {out / 'report.json'}")
