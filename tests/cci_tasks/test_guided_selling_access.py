"""grant_guided_selling_access: a seller gets everything guided selling needs, or nothing.

    python tests/cci_tasks/test_guided_selling_access.py

The task against a faked org, and the files post_guidedselling_access ships for sellers: the public group, the two
sharing rules and the seller's permission set. No org, no network. The flow step is checked in
tests/cci_tasks/test_access_catalog.py.
"""
import json
import logging
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path
from types import SimpleNamespace

import yaml

REPO = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(REPO))

from tasks import rlm_guided_selling_access as gs  # noqa: E402

BUNDLE = REPO / "unpackaged" / "post_guidedselling_access"
SHARED_BUNDLE = REPO / "unpackaged" / "post_guidedselling"
QB_BUNDLE = REPO / "unpackaged" / "post_qb_guidedselling"
MFG_BUNDLE = REPO / "unpackaged" / "post_manufacturing_guidedselling"
GROUP = "RLM_Guided_Selling_Sellers"
SELLER_SET = "RLM_Guided_Selling_Seller"
LIMIT = {"statusCode": "LICENSE_LIMIT_EXCEEDED", "message": "All seats are in use."}
ROLLED_BACK = {"statusCode": "ALL_OR_NONE_OPERATION_ROLLED_BACK", "message": "rolled back"}
ALL_FOUR = {("PermissionSetLicenseAssign", "L1"), ("PermissionSetAssignment", "P1"),
            ("PermissionSetAssignment", "P2"), ("GroupMember", "G1")}
ITEM_FIELD = {"PermissionSetLicenseAssign": "PermissionSetLicenseId", "PermissionSetAssignment": "PermissionSetId",
              "GroupMember": "GroupId"}


class _Response:
    def __init__(self, body, ok=True, status=200):
        self._body, self.ok, self.status_code, self.text = body, ok, status, json.dumps(body)

    def json(self):
        return self._body


class GrantTaskTest(unittest.TestCase):
    """What the task reads, sends, reads back and says, against an org that takes a request whole or not at all."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        (Path(self.tmp.name) / "config").mkdir()
        (Path(self.tmp.name) / "config" / "access_catalog.yml").write_text(yaml.safe_dump({
            "version": 1, "when_available": [
                {"kind": "permission_set", "reason": "r", "names": ["PlatformSet"]}]}))
        self.task = object.__new__(gs.GrantGuidedSellingAccess)
        self.task.options = {"api_names": ["PlatformSet", "SellerSet"], "license": "OmniLic",
                             "public_group": "Sellers", "user_alias": "rep"}
        self.task.project_config = SimpleNamespace(repo_root=self.tmp.name)
        self.task.logger = logging.getLogger("test_guided_selling")
        self.users = [{"Id": "U1", "Alias": "rep"}]
        self.seats = {"OmniLic": {"Id": "L1", "MasterLabel": "Omni", "TotalLicenses": 20, "UsedLicenses": 1}}
        self.sets = {"PlatformSet": ("P1", "force"), "SellerSet": ("P2", None)}
        self.groups = {"Sellers": "G1"}
        self.held = {}                 # user id -> {(object, item id)}
        self.refuse = {}               # user id -> (object refused, its errors)
        self.lose = None               # an accepted row the org does not keep
        self.posts = []
        self.task._api_base = lambda: ("https://x", "https://x/services/data/v1")
        self.task._query = self._query
        self.task._request = self._request

    def _query(self, soql):
        for obj, field in ITEM_FIELD.items():
            if f"FROM {obj} " in soql:
                user_field = "UserOrGroupId" if obj == "GroupMember" else "AssigneeId"
                return [{user_field: u, field: i} for u, rows in self.held.items() for o, i in sorted(rows)
                        if o == obj and f"'{u}'" in soql and f"'{i}'" in soql]
        if "FROM PermissionSetLicense " in soql:
            return [{"DeveloperName": n, **row} for n, row in self.seats.items() if f"'{n}'" in soql]
        if "FROM PermissionSet " in soql:
            return [{"Id": i, "Name": n, "NamespacePrefix": ns} for n, (i, ns) in self.sets.items() if f"'{n}'" in soql]
        if "FROM Group " in soql:
            self.assertIn("Type = 'Regular'", soql)
            return [{"Id": i, "DeveloperName": n} for n, i in self.groups.items() if f"'{n}'" in soql]
        if "FROM User " in soql:
            return [u for u in self.users if f"'{u['Alias']}'" in soql]
        raise AssertionError(soql)

    def _request(self, method, url, json=None, **_):
        self.assertEqual((method, url), ("POST", "https://x/services/data/v1/composite/sobjects"))
        self.assertIs(json["allOrNone"], True)
        self.posts.append(json["records"])
        rows = []
        for record in json["records"]:
            obj = record["attributes"]["type"]
            user = record["UserOrGroupId" if obj == "GroupMember" else "AssigneeId"]
            rows.append((user, obj, record[ITEM_FIELD[obj]]))
        refused = self.refuse.get(rows[0][0])
        if refused:
            return _Response([{"success": False, "errors": refused[1] if obj == refused[0] else [ROLLED_BACK]}
                              for _, obj, _ in rows])
        for user, obj, item in rows:
            if (obj, item) != self.lose:
                self.held.setdefault(user, set()).add((obj, item))
        return _Response([{"success": True, "errors": []}] * len(rows))

    def _run(self, level="INFO"):
        with self.assertLogs("test_guided_selling", level) as logged:
            self.task._run_task()
        return "\n".join(logged.output)

    def test_a_seller_with_nothing_gets_all_of_it_in_one_request(self):
        self._run()
        self.assertEqual(len(self.posts), 1)
        self.assertEqual(self.posts[0][0]["attributes"]["type"], "PermissionSetLicenseAssign")  # the sets need it
        self.assertEqual(self.held, {"U1": ALL_FOUR})
        self.assertEqual(self.task.return_values, {"granted": ["rep"], "already_complete": [], "left_out": []})

    def test_a_second_run_sends_nothing(self):
        self._run()
        self.posts.clear()
        self.assertIn("nothing to do", self._run())
        self.assertEqual(self.posts, [])
        self.assertEqual(self.task.return_values["already_complete"], ["rep"])

    def test_only_what_a_partly_equipped_seller_lacks_is_sent(self):
        self.held = {"U1": {("PermissionSetLicenseAssign", "L1"), ("GroupMember", "G1")}}
        self._run()
        self.assertEqual([r["PermissionSetId"] for r in self.posts[0]], ["P1", "P2"])
        self.assertEqual(self.held["U1"], ALL_FOUR)

    def test_no_free_seat_warns_passes_and_leaves_the_seller_with_nothing(self):
        self.seats["OmniLic"]["UsedLicenses"] = 20
        # The org refuses the license, or the set that needs it when it reaches that one first.
        for obj in ("PermissionSetLicenseAssign", "PermissionSetAssignment"):
            self.refuse, self.posts = {"U1": (obj, [LIMIT])}, []
            with self.subTest(refused=obj):
                text = self._run("WARNING")
                self.assertIn("Guided selling is left out for rep", text)
                self.assertIn("Omni", text)
                self.assertIn("20 of 20 used", text)
                self.assertIn("run this task again", text)
                self.assertEqual(self.held, {})
                self.assertEqual(self.task.return_values["left_out"], ["rep"])
                self.assertEqual(len(self.posts), 1)

    def test_the_warning_names_what_a_seller_without_a_seat_already_had(self):
        self.held = {"U1": {("GroupMember", "G1")}}
        self.refuse = {"U1": ("PermissionSetLicenseAssign", [LIMIT])}
        text = self._run("WARNING")
        self.assertIn("All seats are in use. Nothing was assigned. What the user already had, and keeps: Sellers.", text)
        self.assertEqual(self.held, {"U1": {("GroupMember", "G1")}})

    def test_an_org_without_the_license_or_the_platform_set_is_left_out_before_any_write(self):
        for missing in ("license", "set"):
            seats, sets = dict(self.seats), dict(self.sets)
            (self.seats if missing == "license" else self.sets).pop("OmniLic" if missing == "license" else "PlatformSet")
            with self.subTest(missing=missing):
                text = self._run("WARNING")
                self.assertIn("Guided selling is left out for rep", text)
                self.assertIn("OmniLic" if missing == "license" else "PlatformSet", text)
                self.assertIn("A wrong name, or one a release changed, looks the same", text)   # a typo passes too
                self.assertNotIn("already had", text)
                self.assertEqual((self.posts, self.held), ([], {}))
                self.assertEqual(self.task.return_values["left_out"], ["rep"])
                self.held = {"U1": {("GroupMember", "G1")}}
                self.assertIn("already had, and keeps: Sellers", self._run("WARNING"))
                self.held = {}
            self.seats, self.sets = seats, sets

    def test_a_missing_seller_set_or_group_fails_before_any_write(self):
        """This repository deploys both, so their absence is a broken build, even on an org without the license."""
        for where, name in ((self.sets, "SellerSet"), (self.groups, "Sellers")):
            for seats in (self.seats, {}):
                kept, self.seats = self.seats, seats
                item = where.pop(name)
                with self.subTest(missing=name, seats=bool(seats)), self.assertRaisesRegex(Exception, name):
                    self.task._run_task()
                where[name], self.seats = item, kept
        self.assertEqual(self.posts, [])

    def test_two_users_share_the_alias_and_only_one_gets_a_seat(self):
        self.users.append({"Id": "U2", "Alias": "rep"})
        self.refuse = {"U2": ("PermissionSetLicenseAssign", [LIMIT])}
        self.assertIn("left out for rep (U2)", self._run("WARNING"))
        self.assertEqual(self.held, {"U1": ALL_FOUR})
        self.assertEqual(self.task.return_values,
                         {"granted": ["rep (U1)"], "already_complete": [], "left_out": ["rep (U2)"]})

    def test_a_user_with_nothing_to_do_or_no_seat_does_not_stop_the_next_one(self):
        self.users.append({"Id": "U2", "Alias": "rep"})
        for first, held, refuse in (("already_complete", {"U1": set(ALL_FOUR)}, {}),
                                    ("left_out", {}, {"U1": ("PermissionSetLicenseAssign", [LIMIT])})):
            self.held, self.refuse = held, refuse
            with self.subTest(first=first):
                self._run()
                self.assertEqual(self.held["U2"], ALL_FOUR)
                self.assertEqual({k: v for k, v in self.task.return_values.items() if v},
                                 {first: ["rep (U1)"], "granted": ["rep (U2)"]})
        self.held, self.seats = {}, {}
        self._run()
        self.assertEqual(self.task.return_values["left_out"], ["rep (U1)", "rep (U2)"])

    def test_any_other_refusal_fails_and_says_nothing_was_written(self):
        other = {"statusCode": "FIELD_INTEGRITY_EXCEPTION", "message": "no"}
        for errors in ([other], [LIMIT, other], [ROLLED_BACK], []):
            self.refuse = {"U1": ("PermissionSetAssignment", errors)}
            with self.subTest(errors=errors), self.assertRaisesRegex(Exception, "refused.*Nothing was assigned"):
                self.task._run_task()
            self.assertEqual(self.held, {})

    def test_a_refused_request_that_left_something_behind_fails(self):
        """All or none is the org's promise; the task checks that it was kept."""
        def half(method, url, json=None, **_):
            self.held = {"U1": {("GroupMember", "G1")}}
            return _Response([{"success": False, "errors": [LIMIT]}] + [{"success": False, "errors": [ROLLED_BACK]}] * 3)

        self.task._request = half
        with self.assertRaisesRegex(Exception, "refused.*but the user now holds.*Sellers"):
            self.task._run_task()

    def test_an_accepted_part_the_read_back_does_not_show_fails(self):
        self.lose = ("PermissionSetAssignment", "P2")
        with self.assertRaisesRegex(Exception, "read-back does not show.*SellerSet"):
            self.task._run_task()

    def test_a_failed_read_back_says_what_became_of_the_request(self):
        read = self.task._query

        def down(soql):
            if self.posts and "FROM PermissionSetAssignment" in soql:
                raise Exception("Query failed (503)")
            return read(soql)

        self.task._query = down
        with self.assertRaisesRegex(Exception, "rep: the org accepted the request, but the read-back failed.*"
                                               "safe to run this task again.*Query failed"):
            self.task._run_task()
        self.assertEqual(self.held, {"U1": ALL_FOUR})
        self.held, self.posts = {}, []
        self.refuse = {"U1": ("PermissionSetLicenseAssign", [LIMIT])}
        with self.assertRaisesRegex(Exception, "refused the request .*LICENSE_LIMIT_EXCEEDED.*read-back failed"):
            self.task._run_task()

    def test_a_seat_count_that_cannot_be_read_does_not_hide_the_refusal(self):
        read = self.task._query

        def down(soql):
            if "UsedLicenses" in soql:
                raise Exception("Query failed (503)")
            return read(soql)

        self.task._query = down
        self.refuse = {"U1": ("PermissionSetLicenseAssign", [LIMIT])}
        text = self._run("WARNING")
        self.assertIn("no free license seat (OmniLic: the seat count could not be read: Query failed", text)
        self.assertIn("LICENSE_LIMIT_EXCEEDED", text)

    def test_no_clear_answer_fails_as_in_doubt_and_is_not_sent_again(self):
        def no_answer(*_, **__):
            raise ConnectionError("reset")

        cases = [(no_answer, "may or may not"),
                 (lambda *a, **k: _Response({"message": "down"}, ok=False, status=504), "504.*may or may not"),
                 (lambda *a, **k: _Response({"message": "bad"}, ok=False, status=400), "400.*Nothing was assigned"),
                 (lambda *a, **k: _Response([{"success": True}]), "unexpected answer.*may or may not"),
                 (lambda *a, **k: _Response({"message": "odd"}), "unexpected answer.*may or may not")]
        for answer, text in cases:
            sent = []

            def once(*args, _answer=answer, **kwargs):
                sent.append(1)
                return _answer(*args, **kwargs)

            self.task._request = once
            with self.subTest(text=text), self.assertRaisesRegex(Exception, text):
                self.task._run_task()
            self.assertEqual(len(sent), 1)

    def test_an_unknown_alias_and_a_blank_option_are_refused_before_any_write(self):
        self.task.options["user_alias"] = "ghost"
        with self.assertRaisesRegex(Exception, "No active user has the alias ghost"):
            self.task._run_task()
        for option in ("api_names", "license", "public_group", "user_alias"):
            options = dict(self.task.options, user_alias="rep")
            options[option] = " "
            self.task.options = options
            with self.subTest(option=option), self.assertRaisesRegex(Exception, option):
                self.task._run_task()
            self.task.options = {"api_names": ["PlatformSet", "SellerSet"], "license": "OmniLic",
                                 "public_group": "Sellers", "user_alias": "rep"}
        self.assertEqual(self.posts, [])


def _tag(element):
    return element.tag.split("}")[1]


def _tree(element):
    """A metadata element as {tag: [text or nested dict]}."""
    found = {}
    for child in element:
        found.setdefault(_tag(child), []).append(_tree(child) if len(child) else (child.text or ""))
    return found


def _file(path):
    return _tree(ET.parse(path).getroot())


class ShippedFilesTest(unittest.TestCase):
    """The group, the two rules and the seller's set that post_guidedselling_access ships."""

    def _rule(self, name):
        rules = _file(BUNDLE / "sharingRules" / f"{name}.sharingRules-meta.xml")
        self.assertEqual(list(rules), ["sharingCriteriaRules"])
        (rule,) = rules["sharingCriteriaRules"]
        return rule

    @staticmethod
    def _matches(rule, values):
        """Whether a record with these field values meets the rule. The operators and filter the two rules use."""
        met = []
        for item in rule["criteriaItems"]:
            value, wanted = values.get(item["field"][0], ""), item["value"][0]
            met.append({"equals": value == wanted, "notEqual": value != wanted}[item["operation"][0]])
        if len(met) == 1:
            return met[0]
        assert rule["booleanFilter"] == ["1 OR 2"], rule["booleanFilter"]
        return any(met)

    def test_both_rules_give_read_to_the_sellers_group_only_whoever_owns_the_record(self):
        for name in ("OmniProcess", "AssessmentQuestion"):
            rule = self._rule(name)
            with self.subTest(object=name):
                self.assertEqual(rule["accessLevel"], ["Read"])
                self.assertEqual(rule["sharedTo"], [{"group": [GROUP]}])
                self.assertEqual(rule["includeRecordsOwnedByAll"], ["true"])
        self.assertTrue((BUNDLE / "groups" / f"{GROUP}.group-meta.xml").is_file())
        self.assertEqual(_file(BUNDLE / "groups" / f"{GROUP}.group-meta.xml")["doesIncludeBosses"], ["false"])

    def test_every_script_and_question_of_both_bundles_meets_its_rule(self):
        """A script the rule misses is not listed for the seller; a question it misses loses its answer silently."""
        scripts, questions = self._rule("OmniProcess"), self._rule("AssessmentQuestion")
        for bundle in (QB_BUNDLE, MFG_BUNDLE):
            for folder, rule, fields in (
                    ("omniScripts", scripts, {"DiscoveryFrameworkUsageType": "discoveryFrameworkUsageType", "Type": "type"}),
                    ("AssessmentQuestions", questions, {"DeveloperName": "developerName"})):
                paths = sorted((bundle / folder).glob("*-meta.xml"))
                self.assertTrue(paths, f"{bundle.name}/{folder}")
                for path in paths:
                    record = _file(path)
                    values = {field: record.get(tag, [""])[0] for field, tag in fields.items()}
                    with self.subTest(file=path.name):
                        self.assertTrue(self._matches(rule, values), values)
        self.assertFalse(self._matches(scripts, {"DiscoveryFrameworkUsageType": "Default", "Type": "Other"}))

    def test_the_rules_ship_apart_from_the_scripts_whose_values_they_name(self):
        """In one deploy the org refuses them ("Picklist value does not exist"), and the whole bundle with them:
        sharing rules deploy before OmniScripts, and these values exist only once a script has them."""
        for bundle in (SHARED_BUNDLE, QB_BUNDLE, MFG_BUNDLE):
            self.assertEqual(list(bundle.rglob("*.sharingRules-meta.xml")), [], bundle.name)
        self.assertEqual(sorted(p.name for p in BUNDLE.iterdir()), ["groups", "permissionsets", "sharingRules"])
        for own in (QB_BUNDLE, MFG_BUNDLE):  # a build may have either without the other
            used = [_file(p) for b in (SHARED_BUNDLE, own) for p in (b / "omniScripts").glob("*-meta.xml")]
            for item in self._rule("OmniProcess")["criteriaItems"]:
                tag = item["field"][0][0].lower() + item["field"][0][1:]
                self.assertIn(item["value"], [script.get(tag) for script in used], f"a value the scripts of {own.name} bring")

    def test_the_shared_bundle_offers_a_seller_no_script_of_its_own(self):
        """Guide Me lists the scripts of usage type GsUsageType. What is in post_guidedselling comes to every build, so a
        brand's script there is offered in an org without that brand's products."""
        offered = [p.name for p in (SHARED_BUNDLE / "omniScripts").glob("*-meta.xml")
                   if _file(p).get("discoveryFrameworkUsageType") == ["GsUsageType"]]
        self.assertEqual(offered, [])
        self.assertEqual(list(SHARED_BUNDLE.rglob("*.aq*-meta.xml")), [], "its questions belong with a script")

    def test_the_quantumbit_bundle_has_every_question_its_scripts_ask(self):
        """The org takes a script whose question is missing only if it already has the question."""
        ns = "{http://soap.sforce.com/2006/04/metadata}"
        asked = {e.findtext(f"{ns}name") for p in (QB_BUNDLE / "omniScripts").glob("*-meta.xml")
                 for e in ET.parse(p).getroot().iter()
                 if e.findtext(f"{ns}designerCustomizationType") == "Discovery Framework"
                 and e.findtext(f"{ns}type") in ("Select", "Multi-select", "Radio", "Checkbox", "Text", "Text Area")}
        shipped = {_file(p)["developerName"][0] for p in (QB_BUNDLE / "AssessmentQuestions").glob("*-meta.xml")}
        self.assertTrue(asked)
        self.assertEqual(asked - shipped, set())

    def test_each_task_deploys_its_own_bundle(self):
        tasks = yaml.safe_load((REPO / "cumulusci.yml").read_text())["tasks"]
        for task, bundle in (("deploy_post_guidedselling", SHARED_BUNDLE), ("deploy_post_qb_guidedselling", QB_BUNDLE),
                             ("deploy_post_manufacturing_guidedselling", MFG_BUNDLE),
                             ("deploy_post_guidedselling_access", BUNDLE)):
            self.assertEqual(REPO / tasks[task]["options"]["path"], bundle, task)

    def test_the_sellers_set_reads_what_a_script_needs_and_nothing_else(self):
        body = _file(BUNDLE / "permissionsets" / f"{SELLER_SET}.permissionset-meta.xml")
        self.assertEqual(set(body), {"description", "label", "hasActivationRequired", "fieldPermissions", "objectPermissions"})
        self.assertEqual({f["field"][0]: (f["readable"][0], f["editable"][0]) for f in body["fieldPermissions"]},
                         {"OmniProcessCompilation.Content": ("true", "false"),
                          "OmniProcessCompilation.Sequence": ("true", "false")})
        (grant,) = body["objectPermissions"]
        self.assertEqual({k for k, v in grant.items() if v == ["true"]}, {"allowRead"})
        self.assertEqual(grant["object"], ["OmniInteractionConfig"])

    def test_the_task_names_what_the_bundle_ships(self):
        cci = yaml.safe_load((REPO / "cumulusci.yml").read_text())
        options = cci["tasks"]["grant_guided_selling_access"]["options"]
        self.assertEqual(options, {"api_names": ["OmniStudioExecution", SELLER_SET], "license": "OmniStudioDesigner",
                                   "public_group": GROUP, "user_alias": "salesrep"})
        catalog = yaml.safe_load((REPO / "config" / "access_catalog.yml").read_text())
        optional = {n for block in catalog["when_available"] if block["kind"] == "permission_set" for n in block["names"]}
        self.assertIn("OmniStudioExecution", optional)
        self.assertNotIn(SELLER_SET, optional)


if __name__ == "__main__":
    unittest.main()
