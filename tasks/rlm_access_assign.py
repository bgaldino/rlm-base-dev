"""assign_org_access: assign one set of the access catalog (permission set licenses, permission
sets or permission set groups) to the build's user, by what the org actually has.

A name the catalog lists as when_available is skipped when the org lacks it, or has it with no
free seat on the license it needs; any other name the org lacks fails the task before anything is
written. Every insert is read back.
Why: docs/references/org-access-report.md.
"""
# Import before CumulusCI: cumulusci's project_config does sys.modules.setdefault("tasks", <synthetic>) and then
# sets tasks.__path__ = [], which empties the repo package's path, so a later `tasks.*` import fails.
from tasks.access_catalog import RUNNING_USER, CatalogError, bare_name, identity, plan_assignments
from tasks.rlm_access_report import DEFAULT_CATALOG, OrgAccessTask, read_catalog, repo_path
from tasks.soql_utils import option_flag, option_text, requested_names, soql_quote

# Why: skills/cci-orchestration/references/custom-task-authoring.md → Import Pattern.
try:
    from cumulusci.core.exceptions import CommandException, TaskOptionsError
except ImportError:  # pragma: no cover - exercised only in the offline test environment
    CommandException = Exception
    TaskOptionsError = Exception

BATCH = 200

# Per kind: the object that lists what the org has, the assignment object, and the field on it
# that points at the item.
SOURCES = {
    "license": {
        "available": "SELECT Id, DeveloperName FROM PermissionSetLicense WHERE DeveloperName IN ({names})",
        "object": "PermissionSetLicenseAssign", "field": "PermissionSetLicenseId"},
    "permission_set": {
        "available": "SELECT Id, Name, NamespacePrefix FROM PermissionSet "
                     "WHERE IsOwnedByProfile = false AND Type != 'Group' AND Name IN ({names})",
        "object": "PermissionSetAssignment", "field": "PermissionSetId"},
    "group": {
        "available": "SELECT Id, DeveloperName, NamespacePrefix FROM PermissionSetGroup "
                     "WHERE DeveloperName IN ({names})",
        "object": "PermissionSetAssignment", "field": "PermissionSetGroupId"},
}


def available_items(kind, rows):
    """The org's rows of one kind, keyed the way the catalog names them."""
    if kind == "license":
        return {r["DeveloperName"]: {"id": r["Id"], "name": r["DeveloperName"]} for r in rows}
    field = "Name" if kind == "permission_set" else "DeveloperName"
    return {identity(r[field], r.get("NamespacePrefix")): {"id": r["Id"], "name": r[field]} for r in rows}


def well_formed(answer, count):
    """Whether an insert's answer is one result per row sent, each in the shape sort_results reads."""
    if not isinstance(answer, list) or len(answer) != count:
        return False
    for result in answer:
        if not isinstance(result, dict) or not isinstance(result.get("success"), bool):
            return False
        errors = result.get("errors")
        if errors is not None and not (isinstance(errors, list) and all(isinstance(e, dict) for e in errors)):
            return False
    return True


# What the org answers when a license has no free seat: the limit code alone for a license or a
# permission set, and beside a second code for a group. Why: docs/references/org-access-report.md →
# Assigning from the catalog.
SEAT_LIMIT = "LICENSE_LIMIT_EXCEEDED"
SEAT_CODES = {"license": {SEAT_LIMIT}, "permission_set": {SEAT_LIMIT},
              "group": {SEAT_LIMIT, "FIELD_INTEGRITY_EXCEPTION"}}


def sort_results(rows, results, kind, catalog):
    """Split the planned inserts by what the org answered: (inserted, no_seat, refused).

    An insert the org already had counts as inserted. A when_available name refused for a license
    with no free seat is a skip, whatever its kind: the org gives that code for the license itself
    and for a permission set or group that needs it, and for a group it comes beside
    FIELD_INTEGRITY_EXCEPTION (SEAT_CODES). The limit code beside any other code is not a seat skip.
    Every other refusal is a failure to report. Skipped and refused rows carry the org's reason.
    """
    inserted, no_seat, refused = [], [], []
    for row, result in zip(rows, results):
        errors = result.get("errors") or []
        codes = {str(e.get("statusCode")) for e in errors}   # as text: a code of any shape sorts as a refusal
        reason = "; ".join(f"{e.get('statusCode')}: {e.get('message')}" for e in errors) or "no reason given"
        if result.get("success") or codes == {"DUPLICATE_VALUE"}:
            inserted.append(row)
        elif (SEAT_LIMIT in codes and codes <= SEAT_CODES[kind]
              and catalog[kind].get(row["name"], {}).get("tier") == "when_available"):
            no_seat.append({**row, "error": reason})
        else:
            refused.append({**row, "error": reason})
    return inserted, no_seat, refused


class AssignOrgAccess(OrgAccessTask):
    task_options = {
        "access_set": {
            "description": "The set in the access catalog whose names to assign.",
            "required": True,
        },
        "user_alias": {
            "description": "Alias, or aliases, of the users to assign to: every active user with one of them. "
                           "Default: the running user.",
            "required": False,
        },
        "tolerant": {
            "description": "True logs an assignment the org refuses as a warning and passes. Default False: "
                           "a refused assignment fails the task.",
            "required": False,
        },
    }

    def _run_task(self):
        set_name = option_text(self.options.get("access_set"), "access_set", TaskOptionsError)
        if not set_name:
            raise TaskOptionsError("access_set is required: the name of a set in the access catalog")
        aliases = requested_names(self.options.get("user_alias"), "user_alias", TaskOptionsError)
        tolerant = option_flag(self.options.get("tolerant"), "tolerant", TaskOptionsError)
        try:
            # One catalog for every step: report_org_access reads this file to say what each step assigns.
            catalog, sets = read_catalog(repo_path(self.project_config.repo_root, DEFAULT_CATALOG, "catalog"))
        except CatalogError as exc:
            raise TaskOptionsError(str(exc)) from None
        if set_name not in sets:
            raise TaskOptionsError(
                f"access_set {set_name!r} is not in {DEFAULT_CATALOG}. Sets: {', '.join(sorted(sets)) or 'none'}")
        kind, names = sets[set_name]["kind"], sets[set_name]["names"]
        source = SOURCES[kind]

        users = self._users(aliases)
        quoted = ", ".join(soql_quote(n) for n in sorted({*names, *(bare_name(n) for n in names)}))
        available = available_items(kind, self._query(source["available"].format(names=quoted)))
        record_ids = sorted(item["id"] for item in available.values())
        plan = plan_assignments(kind, names, catalog, available, users, self._held(source, users, record_ids))
        if plan["missing"]:
            raise CommandException(
                f"{set_name}: the org does not have {kind} {', '.join(plan['missing'])}. Nothing was assigned. "
                f"If this repository deploys it, an earlier step should have; if it comes with the org and this "
                f"org is not meant to have it, list it under when_available in {DEFAULT_CATALOG}.")

        # A batch the org did not answer cleanly stops the sending; what earlier batches wrote is
        # still read back and reported below before the task fails for it.
        results, stopped = self._insert(source, plan["assign"])
        inserted, no_seat, refused = sort_results(plan["assign"][:len(results)], results, kind, catalog)

        # Read back: every insert the org accepted must now be held.
        held = self._held(source, users, record_ids)
        unseen = [r for r in inserted if r["record_id"] not in held.get(r["user_id"], set())]

        self.return_values = {
            "access_set": set_name, "kind": kind,
            "assigned": sorted({r["name"] for r in inserted}),
            "already_held": sorted({r["name"] for r in plan["held"]}),
            "skipped_absent": sorted(plan["skipped"]),
            "skipped_no_seat": sorted({r["name"] for r in no_seat}),
            "refused": sorted({r["name"] for r in refused}),
        }
        self.logger.info(
            f"{set_name} ({kind}): {len(inserted)} assigned, {len(plan['held'])} already held, "
            f"{len(plan['skipped'])} not on this org, {len(no_seat)} without a free seat, {len(refused)} refused")
        if plan["skipped"]:
            self.logger.info(f"  not on this org (when available): {', '.join(sorted(plan['skipped']))}")
        for row in no_seat:
            self.logger.warning(f"  no free seat (when available): {self._labels([row])[0]}: {row['error']}")
        for row in refused:
            self.logger.warning(f"  refused: {self._labels([row])[0]}: {row['error']}")
        if stopped:
            self.logger.warning(f"  stopped: {stopped}")
        if unseen:
            raise CommandException(
                f"{set_name}: the org accepted these but the read-back does not show them: "
                f"{', '.join(self._labels(unseen))}")
        if stopped:
            raise CommandException(
                f"{set_name}: {stopped} -- {len(inserted)} assignment(s) from earlier batches are on the org "
                "and were read back; the write was not sent again.")
        if refused and not tolerant:
            raise CommandException(
                f"{set_name}: the org refused {len(refused)} assignment(s): {', '.join(self._labels(refused))}")

    @staticmethod
    def _labels(rows):
        return sorted({r["name"] if r["user"] == RUNNING_USER else f"{r['name']} for {r['user']}" for r in rows})

    # --- the org ---

    def _users(self, aliases):
        """(label, user id) for each user to assign to: the running user, or every active user with an alias."""
        if not aliases:
            return [(RUNNING_USER, self._running_user_id())]
        quoted = ", ".join(soql_quote(a) for a in aliases)
        rows = self._query(f"SELECT Id, Alias FROM User WHERE IsActive = true AND Alias IN ({quoted}) ORDER BY Alias, Id")
        found = {str(r["Alias"]).lower() for r in rows}
        absent = [a for a in aliases if a.lower() not in found]
        if absent:
            raise CommandException(f"No active user has the alias {', '.join(absent)}")
        return [(r["Alias"], r["Id"]) for r in rows]

    def _held(self, source, users, record_ids):
        """{user id: the ids of the set's items that user holds}."""
        held = {user_id: set() for _, user_id in users}
        if not record_ids:
            return held
        user_ids = ", ".join(soql_quote(user_id) for _, user_id in users)
        for start in range(0, len(record_ids), BATCH):
            ids = ", ".join(soql_quote(i) for i in record_ids[start:start + BATCH])
            for row in self._query(
                    f"SELECT AssigneeId, {source['field']} FROM {source['object']} "
                    f"WHERE AssigneeId IN ({user_ids}) AND {source['field']} IN ({ids})"):
                held[row["AssigneeId"]].add(row[source["field"]])
        return held

    def _insert(self, source, rows):
        """Insert one assignment per row; a refused row does not stop the others.

        Returns (one result per row sent and answered, why the sending stopped early or None). A batch
        that fails is never sent again, and the batches after it are not sent.
        """
        _, api = self._api_base()
        results = []
        for start in range(0, len(rows), BATCH):
            chunk = rows[start:start + BATCH]
            body = {"allOrNone": False, "records": [
                {"attributes": {"type": source["object"]}, "AssigneeId": r["user_id"], source["field"]: r["record_id"]}
                for r in chunk]}
            where = f"rows {start + 1}-{start + len(chunk)} of {len(rows)}"
            try:
                response = self._request("POST", f"{api}/composite/sobjects", json=body)
            except Exception as exc:  # noqa: BLE001 - no answer: the batch may or may not have been written
                return results, f"the insert of {where} got no answer ({exc}), so it may or may not be on the org."
            if not response.ok:
                # A 5xx can follow a commit (a gateway timing out on an insert the org finished).
                doubt = ", so it may or may not be on the org" if response.status_code >= 500 else ""
                return results, f"the insert of {where} failed ({response.status_code}){doubt}: {response.text[:500]}"
            try:
                answer = response.json()
            except ValueError:
                answer = response.text
            if not well_formed(answer, len(chunk)):
                return results, (f"the insert of {where} returned an unexpected answer, so it may or may not "
                                 f"be on the org: {str(answer)[:300]}")
            results += answer
        return results, None
