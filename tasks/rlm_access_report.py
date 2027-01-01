"""report_org_access: read what an org offers (permission set licenses, permission sets, permission
set groups), what the build's users hold, and compare both with what the flows assign.

Read-only: SOQL queries and local files. Why: docs/references/org-access-report.md.
"""
import json
import os
import sys
import time
from pathlib import Path

# Import before CumulusCI: cumulusci's project_config does sys.modules.setdefault("tasks", <synthetic>) and then
# sets tasks.__path__ = [], which empties the repo package's path, so a later `tasks.*` import fails.
from tasks.access_catalog import (
    KINDS, RUNNING_USER, CatalogError, attention, build_report, collect_intent, compare_baseline, differs,
    identity, load_catalog, load_sets, to_baseline,
)
from tasks.soql_utils import option_flag, option_text, project_api_version, soql_quote

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from _output_root import output_root  # noqa: E402

# Why: skills/cci-orchestration/references/custom-task-authoring.md → Import Pattern.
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
    "skipped_absent": "skipped: it, or what its step gives with it, is not on this org",
    "skipped_no_seat": "skipped: no free seat on this org",
    "flag_off": "not run: its step's flag is off",
    "undetermined": "could not tell whether its step runs",
    "missing": "MISSING: its step runs, and the org does not have it",
    "not_assigned": "NOT ASSIGNED: on the org, its step runs, the user does not hold it",
    "no_seat": "NO SEAT: the license it is or needs has no free seat, and the user does not hold it",
    "no_such_user": "NO SUCH USER: no active user has this alias",
}


def platform_owned(available):
    """What the platform or an installed package put on the org, as opposed to what this build deployed:
    every license, every permission set that is not custom or has a namespace (a package's sets are
    custom), and every group with a namespace."""
    return {
        "license": sorted(available["license"]),
        "permission_set": sorted(n for n, m in available["permission_set"].items()
                                 if not m["custom"] or m["namespace"]),
        "group": sorted(n for n, m in available["group"].items() if m["namespace"]),
    }


def group_license_names(component_rows, license_names):
    """{group identity: the permission set licenses its permission sets need}, from the group's components."""
    out = {}
    for row in component_rows:
        group = row.get("PermissionSetGroup") or {}
        name = license_names.get((row.get("PermissionSet") or {}).get("LicenseId"))
        if group.get("DeveloperName") and name:
            out.setdefault(identity(group["DeveloperName"], group.get("NamespacePrefix")), set()).add(name)
    return {key: sorted(names) for key, names in out.items()}


def holdings_by_label(running_user_id, alias_rows, set_rows, license_rows, requested=None):
    """What each assignee holds: {label: {kind: [names]}} for the running user and each alias.

    An alias that is the running user's own gets the running user's holdings. When several active
    users share an alias, the alias holds only what all of them hold, so one user's assignment
    cannot stand in for another's; its entry then also carries `each`, the holdings of every one of
    them, because a name that stands for several packaged items is met per user (see `_state`).
    """
    per_user = {}

    def holder(user):
        return per_user.setdefault(user, {k: set() for k in KINDS})

    holder(running_user_id)
    for row in alias_rows:
        holder(row["Id"])
    for row in set_rows:
        record = row.get("PermissionSetGroup") or {}
        group = record.get("DeveloperName")
        if not group:
            record = row.get("PermissionSet") or {}
        name = group or record.get("Name")
        if name:
            holder(row["AssigneeId"])["group" if group else "permission_set"].add(
                identity(name, record.get("NamespacePrefix")))
    for row in license_rows:
        name = (row.get("PermissionSetLicense") or {}).get("DeveloperName")
        if name:
            holder(row["AssigneeId"])["license"].add(name)
    by_alias = {}
    for row in alias_rows:
        by_alias.setdefault(str(row["Alias"]).lower(), []).append(row["Id"])
    out = {RUNNING_USER: {k: sorted(per_user[running_user_id][k]) for k in KINDS}}
    # Keyed by the spelling the flow uses: the org matches an alias whatever its case.
    for alias in (requested if requested is not None else sorted({row["Alias"] for row in alias_rows})):
        users = by_alias.get(str(alias).lower())
        if users:
            out[alias] = {k: sorted(set.intersection(*(per_user[u][k] for u in users))) for k in KINDS}
            if len(users) > 1:
                out[alias]["each"] = [{k: sorted(per_user[u][k]) for k in KINDS} for u in sorted(users)]
    return out


def _load_yaml_without_repeated_keys(text):
    """Parse YAML as usual, first refusing a mapping that gives one plain key twice.

    Plain YAML keeps the last of two equal keys, silently. Only the check is added: the parse is
    yaml.safe_load, so merge keys, anchors and everything else read as they always did.
    """
    seen_nodes, pending = set(), [yaml.compose(text, Loader=yaml.SafeLoader)]
    while pending:
        node = pending.pop()
        if node is None or id(node) in seen_nodes:
            continue
        seen_nodes.add(id(node))
        if isinstance(node, yaml.MappingNode):
            keys = set()
            for key_node, value_node in node.value:
                pending.append(value_node)
                if not isinstance(key_node, yaml.ScalarNode) or key_node.tag == "tag:yaml.org,2002:merge":
                    continue
                key = (key_node.tag, key_node.value.strip())
                if key in keys:
                    raise yaml.constructor.ConstructorError(
                        None, None, f"the key {key[1]!r} is given twice in one mapping", key_node.start_mark)
                keys.add(key)
        elif isinstance(node, yaml.SequenceNode):
            pending.extend(node.value)
    return yaml.safe_load(text)


def read_catalog(path):
    """The access catalog file at `path`, validated: (catalog, sets)."""
    try:
        data = _load_yaml_without_repeated_keys(Path(path).read_text())
    except (OSError, yaml.YAMLError) as exc:
        raise CatalogError(f"cannot read {path}: {exc}") from None
    catalog = load_catalog(data)
    return catalog, load_sets(data, catalog)


def repo_path(repo_root, relative, option):
    """A path option, taken under the repository root; one that leaves it is refused.

    A build harness workspace is a folder whose top-level entries are links to the checkout, so the
    root's own entries may be links, to anywhere: that is the workspace's design and is not
    checked. Below one of them nothing may lead out: the path's real location must be inside the
    real location of the top-level entry it goes through (so a link from one top-level folder into
    another is refused too).
    """
    root = Path(os.path.abspath(repo_root))
    path = Path(os.path.abspath(root / relative))
    refusal = TaskOptionsError(f"{option} must be a path inside the repository, got {relative!r}")
    if path != root and root not in path.parents:
        raise refusal
    if path != root:
        entry = Path(os.path.realpath(root / path.relative_to(root).parts[0]))
        real = Path(os.path.realpath(path))
        if real != entry and entry not in real.parents:
            raise refusal
    return path


class OrgAccessTask(BaseSalesforceTask):
    """What the access tasks share: reading the org with SOQL and finding the running user."""

    def _api_base(self):
        base = self.org_config.instance_url.rstrip("/")
        return base, f"{base}/services/data/v{project_api_version(self.project_config, TaskOptionsError)}"

    def _request(self, method, url, **kwargs):
        headers = {"Authorization": f"Bearer {self.org_config.access_token}"}
        for attempt in range(1, CONNECTION_ATTEMPTS + 1):
            try:
                return requests.request(method, url, headers=headers, timeout=120, **kwargs)
            except (requests.exceptions.ConnectionError, requests.exceptions.Timeout):
                # A write is not repeated: the first attempt may have reached the org.
                if method != "GET" or attempt == CONNECTION_ATTEMPTS:
                    raise
                time.sleep(2 * attempt)

    def _query(self, soql):
        base, api = self._api_base()
        url, params, records = f"{api}/query/", {"q": soql}, []
        while url:
            response = self._request("GET", url, params=params)
            if not response.ok:
                raise CommandException(f"Query failed ({response.status_code}): {response.text[:500]}\n{soql}")
            body = response.json()
            records += body.get("records", [])
            url, params = (base + body["nextRecordsUrl"] if body.get("nextRecordsUrl") else None), None
        return records

    def _running_user_id(self):
        username = self.org_config.username
        rows = self._query(f"SELECT Id FROM User WHERE Username = {soql_quote(username)}")
        if not rows:
            raise CommandException("The running user was not found in the org")
        return rows[0]["Id"]


class ReportOrgAccess(OrgAccessTask):
    task_options = {
        "flow": {
            "description": "The flow whose assignment steps state what the build assigns. Default prepare_rlm_org.",
            "required": False,
        },
        "baseline": {
            "description": "Path to a saved baseline to compare with, relative to the repository root "
                           "(config/access_baselines/<name>.json). Omit to report without comparing.",
            "required": False,
        },
        "write_baseline": {
            "description": "Write this org's result as a baseline: a .json file directly under config/access_baselines/. "
                           "Review the diff before committing it.",
            "required": False,
        },
        "strict": {
            "description": "True fails the task when a name needs attention, a step's state is undetermined, or "
                           "the org differs from the baseline. "
                           "Default False: the task reports and passes.",
            "required": False,
        },
        "output_dir": {
            "description": "Folder for snapshot.json and report.json, relative to the current folder. Default "
                           ".access/<org name> under the output folder (the repository root when run inside a clone).",
            "required": False,
        },
    }

    def _run_task(self):
        flow = option_text(self.options.get("flow"), "flow", TaskOptionsError) or "prepare_rlm_org"
        baseline_path = option_text(self.options.get("baseline"), "baseline", TaskOptionsError)
        write_path = option_text(self.options.get("write_baseline"), "write_baseline", TaskOptionsError)
        strict = option_flag(self.options.get("strict"), "strict", TaskOptionsError)
        output_dir = option_text(self.options.get("output_dir"), "output_dir", TaskOptionsError)
        repo_root = Path(self.project_config.repo_root)

        # The one catalog the assignment steps read, so the report states what they assign.
        catalog_file = self._repo_path(repo_root, DEFAULT_CATALOG, "catalog")
        baseline_file = self._repo_path(repo_root, baseline_path, "baseline") if baseline_path else None
        write_file = self._repo_path(repo_root, write_path, "write_baseline") if write_path else None

        try:
            catalog, sets = read_catalog(catalog_file)
            baseline = self._read_json(baseline_file) if baseline_file else None
            flags = dict(self.project_config.project__custom or {})
            org = {"org_type": self.org_config.org_type, "scratch": bool(self.org_config.scratch),
                   "name": self.org_config.name}
            config = self.project_config.config
            intent = collect_intent(config.get("flows") or {}, flow, flags, org, config.get("tasks") or {}, sets)
        except CatalogError as exc:
            raise TaskOptionsError(str(exc)) from None

        aliases = sorted({e["assignee"] for e in intent if e["assignee"] != RUNNING_USER})
        snapshot = self._snapshot(aliases)
        report = build_report(intent, catalog, snapshot, sets)
        try:
            diff = compare_baseline(report, baseline) if baseline_file else None
        except CatalogError as exc:
            raise TaskOptionsError(f"{baseline_path}: {exc}") from None

        out = Path(output_dir) if output_dir else self._default_output_dir(repo_root)
        out.mkdir(parents=True, exist_ok=True)
        (out / "snapshot.json").write_text(json.dumps(snapshot, indent=1, sort_keys=True) + "\n")
        (out / "report.json").write_text(json.dumps(
            {"flow": flow, "baseline": baseline_path, "baseline_diff": diff, **report}, indent=1, sort_keys=True) + "\n")
        if write_file:
            if report["counts"].get("undetermined"):
                raise TaskOptionsError(
                    "Not writing a baseline: the task could not tell whether some steps run "
                    f"(state undetermined; see report.json in {self._shown(out)}).")
            write_file.parent.mkdir(parents=True, exist_ok=True)
            write_file.write_text(json.dumps(to_baseline(report, write_file.stem), indent=1, sort_keys=True) + "\n")
            self.logger.info(f"Baseline written: {write_path}")

        self._log(report, diff, baseline_path, out)
        problems = attention(report)
        undetermined = report["counts"].get("undetermined", 0)
        if strict and (problems or undetermined or (diff is not None and differs(diff))):
            raise CommandException(
                f"Org access check failed: {len(problems)} name(s) need attention"
                + (f", {undetermined} undetermined" if undetermined else "")
                + (", and the org differs from the baseline" if diff is not None and differs(diff) else "")
                + f". See report.json in {self._shown(out)}.")

    # --- local files ---

    def _repo_path(self, repo_root, relative, option):
        """A path option, taken under the repository root (see repo_path); one that leaves it is refused."""
        root = Path(os.path.abspath(repo_root))
        path = repo_path(root, relative, option)
        if option == "write_baseline":
            # The file written is where the path really leads: below config/ (itself a link in a
            # build workspace) no link may stand in for the folder or the file, or the write would
            # land on another file, such as the catalog.
            folder = Path(os.path.realpath(root / "config")) / "access_baselines"
            if (path.suffix != ".json" or root / "config" / "access_baselines" != path.parent
                    or Path(os.path.realpath(path)) != folder / path.name):
                raise TaskOptionsError(
                    f"write_baseline must be a .json file directly under config/access_baselines/, and not a "
                    f"link, got {relative!r}")
        return path

    def _read_json(self, path):
        try:
            return json.loads(path.read_text())
        except (OSError, ValueError) as exc:
            raise CatalogError(f"cannot read {path}: {exc}") from None

    def _default_output_dir(self, repo_root):
        try:
            root = output_root(repo_root)
        except OSError as exc:
            raise TaskOptionsError(f"{exc} (or pass -o output_dir <folder>)") from None
        return root / ".access" / self.org_config.name

    def _shown(self, out):
        """``out`` for the log: the default folder is named after the org, and a CCI name can be an email address."""
        return out.parent / "<org>" if out.name == self.org_config.name else out

    # --- the org ---

    def _snapshot(self, aliases):
        licenses = self._query(
            "SELECT Id, DeveloperName, TotalLicenses, UsedLicenses, Status FROM PermissionSetLicense")
        sets = self._query(
            "SELECT Name, NamespacePrefix, IsCustom, LicenseId FROM PermissionSet "
            "WHERE IsOwnedByProfile = false AND Type != 'Group'")
        groups = self._query("SELECT DeveloperName, NamespacePrefix, Status FROM PermissionSetGroup")
        components = self._query(
            "SELECT PermissionSetGroup.DeveloperName, PermissionSetGroup.NamespacePrefix, PermissionSet.LicenseId "
            "FROM PermissionSetGroupComponent")
        # LicenseId points at a permission set license or a user license; only the first has seats to run out of.
        license_names = {r["Id"]: r["DeveloperName"] for r in licenses}
        group_licenses = group_license_names(components, license_names)
        available = {
            "license": {r["DeveloperName"]: {"total": r.get("TotalLicenses"), "used": r.get("UsedLicenses"),
                                             "status": r.get("Status")} for r in licenses},
            "permission_set": {identity(r["Name"], r.get("NamespacePrefix")): {
                "name": r["Name"], "namespace": r.get("NamespacePrefix"), "custom": bool(r.get("IsCustom")),
                "licenses": sorted({license_names[r["LicenseId"]]} if r.get("LicenseId") in license_names else ())}
                for r in sets},
            "group": {identity(r["DeveloperName"], r.get("NamespacePrefix")): {
                "name": r["DeveloperName"], "namespace": r.get("NamespacePrefix"), "status": r.get("Status"),
                "licenses": group_licenses.get(identity(r["DeveloperName"], r.get("NamespacePrefix")), [])}
                for r in groups},
        }
        # What the platform or a package put on the org, as opposed to what this build deployed.
        platform = platform_owned(available)

        user_id = self._running_user_id()
        alias_rows = []
        if aliases:
            quoted = ", ".join(soql_quote(a) for a in aliases)
            alias_rows = self._query(f"SELECT Id, Alias FROM User WHERE IsActive = true AND Alias IN ({quoted})")
        user_ids = sorted({user_id, *(row["Id"] for row in alias_rows)})
        ids = ", ".join(soql_quote(i) for i in user_ids)
        set_rows = self._query(
            "SELECT AssigneeId, PermissionSet.Name, PermissionSet.NamespacePrefix, PermissionSetGroup.DeveloperName, "
            "PermissionSetGroup.NamespacePrefix FROM PermissionSetAssignment "
            f"WHERE AssigneeId IN ({ids}) AND PermissionSet.IsOwnedByProfile = false")
        license_rows = self._query(
            "SELECT AssigneeId, PermissionSetLicense.DeveloperName FROM PermissionSetLicenseAssign "
            f"WHERE AssigneeId IN ({ids})")
        assigned = holdings_by_label(user_id, alias_rows, set_rows, license_rows, aliases)
        return {"available": available, "platform": platform, "assigned": assigned}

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
            self.logger.warning(f"  catalog lists {entry} as when_available, but no set holds it and no step of the flow assigns it")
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
                      "newly_skipped": "now skipped as absent", "no_longer_skipped": "no longer skipped",
                      "newly_without_seat": "now skipped for want of a free seat",
                      "no_longer_without_seat": "no longer skipped for want of a free seat"}
            for key, label in labels.items():
                if diff[key]:
                    self.logger.warning(f"  {label}: {', '.join(diff[key])}")
        log(f"Written: snapshot.json and report.json in {self._shown(out)}")
