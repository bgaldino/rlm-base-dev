"""grant_guided_selling_access: give a seller everything guided selling needs, or nothing.

A seller needs an Omnistudio license, the platform's Omnistudio set, this repository's seller set, and the
public group the scripts and questions are shared with. With only some of them Guide Me opens and then fails,
or loses the answers, so all four go to the org in one request that it takes whole or not at all.
Why: unpackaged/post_guidedselling/README.md → Access for sellers.
"""
# Import before CumulusCI: cumulusci's project_config does sys.modules.setdefault("tasks", <synthetic>) and then
# sets tasks.__path__ = [], which empties the repo package's path, so a later `tasks.*` import fails.
from tasks.access_catalog import CatalogError, bare_name, resolve_name
from tasks.rlm_access_assign import SEAT_LIMIT, SOURCES, AssignOrgAccess, available_items, well_formed
from tasks.rlm_access_report import DEFAULT_CATALOG, read_catalog, repo_path
from tasks.soql_utils import option_text, requested_names, soql_quote

# Why: skills/cci-orchestration/references/custom-task-authoring.md → Import Pattern.
try:
    from cumulusci.core.exceptions import CommandException, TaskOptionsError
except ImportError:  # pragma: no cover - exercised only in the offline test environment
    CommandException = Exception
    TaskOptionsError = Exception

# What the org answers for the other rows of an all-or-none request when one of them is refused.
ROLLED_BACK = "ALL_OR_NONE_OPERATION_ROLLED_BACK"

# The object that holds each kind of grant: (the field naming the user, the field naming what is granted).
GRANTS = {
    "PermissionSetLicenseAssign": ("AssigneeId", "PermissionSetLicenseId"),
    "PermissionSetAssignment": ("AssigneeId", "PermissionSetId"),
    "GroupMember": ("UserOrGroupId", "GroupId"),
}


class GrantGuidedSellingAccess(AssignOrgAccess):
    task_options = {
        "api_names": {
            "description": "The permission sets a seller needs. One the access catalog lists as when_available may be "
                           "absent from the org, and guided selling is then left out; any other must be there.",
            "required": True,
        },
        "license": {
            "description": "DeveloperName of the permission set license the platform's set needs.",
            "required": True,
        },
        "public_group": {
            "description": "DeveloperName of the public group the scripts and questions are shared with.",
            "required": True,
        },
        "user_alias": {
            "description": "Alias, or aliases, of the sellers: every active user with one of them.",
            "required": True,
        },
    }

    def _run_task(self):
        set_names = self._required(requested_names, "api_names")
        license_name = self._required(option_text, "license")
        group_name = self._required(option_text, "public_group")
        aliases = self._required(requested_names, "user_alias")
        try:
            catalog, _ = read_catalog(repo_path(self.project_config.repo_root, DEFAULT_CATALOG, "catalog"))
        except CatalogError as exc:
            raise TaskOptionsError(str(exc)) from None

        users = self._users(aliases)
        parts, absent = self._parts(set_names, license_name, group_name, catalog["permission_set"])
        self.return_values = {"granted": [], "already_complete": [], "left_out": []}
        shared = {alias for alias, _ in users if [a for a, _ in users].count(alias) > 1}
        for alias, user_id in users:
            alias = f"{alias} ({user_id})" if alias in shared else alias
            before = self._holds(parts, user_id)
            if absent:
                self._leave_out(alias, f"the org does not have {', '.join(absent)}", before,
                                "A wrong name, or one a release changed, looks the same: check it. Once the org has it")
                continue
            lacking = [p for p in parts if p not in before]
            if not lacking:
                self.logger.info(f"{alias} already has all that guided selling needs; nothing to do")
                self.return_values["already_complete"].append(alias)
                continue
            refusal, no_seat = self._grant(alias, user_id, lacking)
            try:
                after = self._holds(parts, user_id)
            except Exception as exc:  # noqa: BLE001 - whatever stopped the read, say what became of the write
                answer = f"refused the request ({refusal})" if refusal else "accepted the request"
                raise CommandException(
                    f"{alias}: the org {answer}, but the read-back failed, so what the user holds is not confirmed. "
                    f"It is safe to run this task again: it gives only what is missing. {exc}") from None
            if refusal:
                kept = [p["name"] for p in after if p not in before]
                if kept:
                    raise CommandException(
                        f"{alias}: the org refused the request ({refusal}), but the user now holds {', '.join(kept)}. "
                        "Take that away or finish the grant by hand: with part of it, guided selling fails.")
                if not no_seat:
                    raise CommandException(f"{alias}: the org refused the request: {refusal}. Nothing was assigned.")
                self._leave_out(alias, f"no free license seat ({self._seats(license_name)}). "
                                       f"The org's answer: {refusal}", before)
                continue
            unseen = [p["name"] for p in parts if p not in after]
            if unseen:
                raise CommandException(
                    f"{alias}: the org accepted the request but the read-back does not show: {', '.join(unseen)}")
            self.logger.info(f"{alias} can now use guided selling: {', '.join(p['name'] for p in lacking)}")
            self.return_values["granted"].append(alias)

    def _required(self, read, option):
        value = read(self.options.get(option), option, TaskOptionsError)
        if not value:
            raise TaskOptionsError(f"{option} is required")
        return value

    def _leave_out(self, alias, why, held, then="With a seat free"):
        kept = f" What the user already had, and keeps: {', '.join(p['name'] for p in held)}." if held else ""
        self.logger.warning(f"Guided selling is left out for {alias}: {why}. Nothing was assigned.{kept} "
                            f"{then}, run this task again.")
        self.return_values["left_out"].append(alias)

    # --- the org ---

    def _parts(self, set_names, license_name, group_name, optional_sets):
        """What a seller needs, license first because the platform's set needs it, and what the org lacks of it.

        Only the license and a when_available set may be lacking. The rest is this repository's to deploy.
        """
        parts, absent, missing = [], [], []
        if rows := self._query(SOURCES["license"]["available"].format(names=soql_quote(license_name))):
            parts.append({"object": "PermissionSetLicenseAssign", "id": rows[0]["Id"], "name": license_name})
        else:
            absent.append(f"the license {license_name}")
        quoted = ", ".join(soql_quote(n) for n in sorted({*set_names, *(bare_name(n) for n in set_names)}))
        available = available_items(
            "permission_set", self._query(SOURCES["permission_set"]["available"].format(names=quoted)))
        for name in set_names:
            found = resolve_name(name, available)
            if not found:
                optional = optional_sets.get(name, {}).get("tier") == "when_available"
                (absent if optional else missing).append(f"the permission set {name}")
            parts += [{"object": "PermissionSetAssignment", "id": available[key]["id"], "name": name} for key in found]
        groups = self._query(
            f"SELECT Id, DeveloperName FROM Group WHERE Type = 'Regular' AND DeveloperName = {soql_quote(group_name)}")
        if groups:
            parts.append({"object": "GroupMember", "id": groups[0]["Id"], "name": group_name})
        else:
            missing.append(f"the public group {group_name}")
        if missing:
            raise CommandException(f"The org does not have {', '.join(missing)}. Nothing was assigned. "
                                   "Run deploy_post_guidedselling_access first.")
        return parts, absent

    def _holds(self, parts, user_id):
        """The parts this user holds."""
        held = set()
        for grant, (user_field, item_field) in GRANTS.items():
            ids = ", ".join(soql_quote(p["id"]) for p in parts if p["object"] == grant)
            if ids:
                held |= {(grant, row[item_field]) for row in self._query(
                    f"SELECT {item_field} FROM {grant} "
                    f"WHERE {user_field} = {soql_quote(user_id)} AND {item_field} IN ({ids})")}
        return [p for p in parts if (p["object"], p["id"]) in held]

    def _seats(self, license_name):
        """The seat count for a message. The org's refusal has already decided, so a failed read only costs the count."""
        try:
            row = self._query("SELECT MasterLabel, TotalLicenses, UsedLicenses FROM PermissionSetLicense "
                              f"WHERE DeveloperName = {soql_quote(license_name)}")[0]
        except Exception as exc:  # noqa: BLE001
            return f"{license_name}: the seat count could not be read: {exc}"
        return f"{row['MasterLabel']}, {license_name}: {row['UsedLicenses']} of {row['TotalLicenses']} used"

    def _grant(self, alias, user_id, parts):
        """Send every part in one all-or-none request. Returns (why the org refused it or None, whether for a seat).

        A request with no clear answer fails the task and is never sent again.
        """
        _, api = self._api_base()
        records = []
        for part in parts:
            user_field, item_field = GRANTS[part["object"]]
            records.append({"attributes": {"type": part["object"]}, user_field: user_id, item_field: part["id"]})
        doubt = "so it may or may not be on the org. Check before running this task again"
        try:
            response = self._request("POST", f"{api}/composite/sobjects", json={"allOrNone": True, "records": records})
        except Exception as exc:  # noqa: BLE001 - no answer: the request may or may not have been written
            raise CommandException(f"{alias}: the request got no answer ({exc}), {doubt}.") from None
        if not response.ok:
            # A 5xx can follow a commit (a gateway timing out on an insert the org finished).
            after = doubt if response.status_code >= 500 else "and nothing was sent again. Nothing was assigned"
            raise CommandException(
                f"{alias}: the request failed ({response.status_code}), {after}: {response.text[:500]}")
        try:
            answer = response.json()
        except ValueError:
            answer = response.text
        if not well_formed(answer, len(parts)):
            raise CommandException(f"{alias}: the request returned an unexpected answer, {doubt}: {str(answer)[:300]}")
        if all(result["success"] for result in answer):
            return None, False
        reasons, codes = [], set()
        for part, result in zip(parts, answer):
            for error in result.get("errors") or []:
                if error.get("statusCode") != ROLLED_BACK:
                    codes.add(str(error.get("statusCode")))
                    reasons.append(f"{part['name']}: {error.get('statusCode')}: {error.get('message')}")
        return "; ".join(reasons).rstrip(".") or "no reason given", codes == {SEAT_LIMIT}
