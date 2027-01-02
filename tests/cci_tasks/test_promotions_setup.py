#!/usr/bin/env python3
"""Offline checks for tasks/rlm_promotions_setup.py: the default promotions library, the pricing step, the way back.

    python tests/cci_tasks/test_promotions_setup.py

No org: a stubbed org keeps its libraries, procedure and settings between tasks, so what a read finds is what the
last write left. Behaviour against a real org is verified live.
"""
import contextlib
import html
import json
import re
import sys
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

REPO = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(REPO))

import tasks  # noqa: E402

# The first CumulusCI import empties the path of the `tasks` package, and this module needs two others that import
# CumulusCI. cci puts the path back when it loads the project; do the same here.
try:
    import cumulusci.core.config.project_config  # noqa: E402,F401
except ImportError:
    pass
tasks.__path__ = [str(REPO / "tasks")]
from tasks import rlm_promotions_setup as mod  # noqa: E402
from tasks import rlm_promotions as promo  # noqa: E402

OURS, CART = mod.TRANSACTION_LIBRARY, mod.LIBRARY_NAME
OVERLAY = json.loads(mod.OVERLAY.read_text())
STEPS = [s["name"] for s in OVERLAY["addSteps"]]
BEFORE, AFTER = "2026-01-01T00:00:00.000+0000", "2026-01-03T00:00:00.000+0000"
MADE = "2026-01-02T00:00:00.000+0000"
FIELD = mod.DEFAULT_LIBRARY_FIELD
SHIPPED, SHIPPED_LABEL = promo.DEFAULT_PROCEDURE, promo.DEFAULT_PRICING_PROCEDURE
GROUPS = ("Parent", "Line Rewards", "Cross Line Rewards", "Cart Rewards")
# What a refusal of this flow's library on another context says is left to do.
OTHER_CONTEXT_ADVICE = (r"this flow completes an existing Draft and changes no other library\. Delete that library and "
                        r"run the flow again if it can be deleted: one that a pricing procedure names, or that ever "
                        r"held a compiled promotion, cannot be \(skills/promotions/references/post-spin-runbook\.md"
                        r"#delete-by-hand\)\. Otherwise this flow cannot set promotions up on this "
                        r"org: leave that library in place and use manage_promotions on its own, with ruleLibraryName")


def resp(body=None, status=200):
    return SimpleNamespace(status_code=status, text=json.dumps(body) if body is not None else "", json=lambda: body)


def base_step(name, seq):
    return {"name": name, "stepType": "ListGroup", "sequenceNumber": seq}


# The context tags the promotions step reads and writes. Steps of the shipped procedure already use each of them,
# which is how the setup tells that the procedure resolves them (they are not in the version's variables).
SHIPPED_TAGS = ("IsContracted", "ItemPricingSource", "ItemNetTotalPrice", "LineItemQuantity", "NetUnitPrice")


def anchor_step(tags=SHIPPED_TAGS):
    """The step the promotions step goes after, with criteria that use ``tags`` as the shipped steps do."""
    return dict(base_step("Applybundlebasedadjustments", 1), advancedCondition={
        "criteria": [{"sequenceNumber": i, "operator": "IsNull", "sourceFieldName": t} for i, t in enumerate(tags, 1)]})


def promotion_steps(library=OURS):
    """The three steps as the org returns them: HTML-escaped, with no label or placement."""
    steps = [{k: v for k, v in deepcopy(s).items() if k not in ("label", "placement")} for s in OVERLAY["addSteps"]]
    steps[0]["sequenceNumber"] = 2
    steps[2]["customElement"]["parameters"][0]["value"] = library
    for criterion in steps[1]["advancedCondition"]["criteria"]:
        if "value" in criterion:
            criterion["value"] = html.escape(criterion["value"], quote=True).replace("&#x27;", "&#39;")
    return steps


PLAN_LINES_APPLY = ("A line above about a ProcedurePlanDefinitionVersion (still inactive, or its state not read) "
                    "still applies: run the command printed for it, or check that plan, before reading any price.")
PLAN_CHECK = ("Check each procedure plan that uses the procedure, and activate any this run switched off: "
              "skills/promotions/references/post-spin-runbook.md.")


def extra_child(steps):
    """A step of another name under ApplyPromotions: the removal leaves it under a group it takes out."""
    child = deepcopy(next(s for s in steps if s["name"] == "ExecutePromotions"))
    steps.append(dict(child, name="MyOwnPromotionStep", sequenceNumber=9))


class Org:
    def __init__(self, libraries=(), default="", steps=(), active=True, saved=AFTER, transactions="true", context=True,
                 procedure=True, default_procedure=SHIPPED_LABEL, procedures=None, tags=SHIPPED_TAGS, variables=(),
                 procedure_context=mod.TRANSACTION_CONTEXT):
        self.default_procedure = default_procedure
        self.procedure_context = procedure_context  # the context definition in the procedure's graph; None: none
        self.variables = [{"name": v, "type": "Constant"} for v in variables]
        # label -> API names of the pricing procedures on a context definition with that label
        self.procedures = {SHIPPED_LABEL: [SHIPPED]} if procedures is None else procedures
        self.libs, self.versions, self.maps, self.writes, self.groups = [], {}, {}, [], {}
        for lib in libraries:
            self.add_library(lib)
        self.settings = {"enableGuidedSelling": "true"}
        if default:
            self.settings[FIELD] = default
        self.steps = [anchor_step(tags), *steps]
        self.active, self.saved, self.transactions = active, saved, transactions
        self.context, self.procedure = context, procedure
        self.ignore_group_writes = False
        self.rank, self.other_versions = 1, []  # the version's Rank, and the set's other ExpressionSetVersion rows
        self.page_reads, self.queries = 0, []  # reads of the Revenue Settings page, and the SOQL the tasks sent
        self.connect_reads, self.on_read = 0, {}  # Connect GETs of the procedure; read number -> change to its steps
        self.switches, self.confirms = [], []  # (version Id, active) of each switch of a version, and of each wait

    def graph_contexts(self):
        return [] if self.procedure_context is None else [{"id": "11O", "name": self.procedure_context}]

    def add_library(self, name, context=mod.TRANSACTION_CONTEXT, status="Active", complete=True):
        self.libs.append({"Id": f"id-{name}", "ApiName": name, "Name": name, "ContextDefinitionName": context,
                          "CreatedDate": MADE})
        # The platform makes the evaluation groups with the library: Parent Sequenced, the rest Stacked.
        self.groups[f"id-{name}"] = {g: {"Id": f"g-{name}-{g}", "EvaluationMethod": "Sequenced" if g == "Parent"
                                         else "Stacked"} for g in GROUPS}
        self.versions[f"id-{name}"] = [{"Id": f"v-{name}", "VersionNumber": 1.0, "Status": status}]
        self.maps[name] = [m for m, _ in mod.TRANSACTION_TAG_MAPPINGS] if complete else ["accountId"]

    def api(self, method, path, **kw):
        if method != "GET":
            self.writes.append((method, path, kw.get("json")))
        if path.endswith("/describe"):
            return resp({})
        if path == "/query/":
            q = kw["params"]["q"]
            self.queries.append(q)
            if "FROM PromotionExecutionEvalGrp" in q:
                lib, name = q.split("RuleLibraryId = '")[1].split("'")[0], q.split("Name = '")[1].split("'")[0]
                row = self.groups.get(lib, {}).get(name)
                return resp({"records": [dict(row)] if row else []})
            if "FROM RuleLibraryVersion" in q:
                return resp({"records": self.versions.get(q.split("RuleLibraryId = '")[1].split("'")[0], [])})
            if "FROM RuleLibrary" in q:
                return resp({"records": [dict(l) for l in self.libs]})
            if "FROM ContextDefinition" in q:
                return resp({"records": [{"DeveloperName": "x"}] if self.context else []})
            if "FROM ExpressionSet WHERE InterfaceSourceType = 'PricingProcedure'" in q:
                return resp({"records": [{"ExpressionSetDefinitionId": i} for i in
                                         q.split("IN (")[1].rstrip(")").replace("'", "").split(", ")]})
            if "FROM ExpressionSetDefinitionContextDefinition" in q:
                label = q.split("MasterLabel = '")[1][:-1]
                return resp({"records": [{"ExpressionSetDefinitionId": f"esd-{n}", "ExpressionSetDefinition":
                                          {"DeveloperName": n}}
                                         for n in self.procedures.get(label, [])]})
            if "FROM ExpressionSetVersion" in q:
                return resp({"records": [{"LastModifiedDate": self.saved}]})
        if "context-tag-mappings" in path:
            name = path.split("rule-library-api-name/")[1].split("/")[0]
            if method == "GET":
                return resp({"ruleLibraryTagMappings": [{"mappingName": m} for m in self.maps.get(name, [])]})
            self.maps[name] += [m["mappingName"] for m in
                                kw["json"]["contextTagMappings"]["ruleLibraryTagMappingInputList"]]
            return resp({})
        if (method, path) == ("POST", "/sobjects/RuleLibrary"):
            body = kw["json"]
            self.add_library(body["ApiName"], body["ContextDefinitionName"], "Draft", complete=False)
            return resp({"id": f"id-{body['ApiName']}", "success": True})
        if method == "PATCH" and "/RuleLibraryVersion/" in path:
            self.versions["id-" + path.rsplit("/v-", 1)[1]][0]["Status"] = kw["json"]["Status"]
            return resp(None, 204)
        if method == "PATCH" and "/PromotionExecutionEvalGrp/" in path:
            group = next(g for gs in self.groups.values() for g in gs.values() if path.endswith("/" + g["Id"]))
            if not self.ignore_group_writes:
                group.update(kw["json"])
            return resp(None, 204)
        raise AssertionError((method, path))

    def read_page(self, *_args):
        self.page_reads += 1
        return self.default_procedure

    def read_settings(self, username, cwd, member="ProductDiscovery", label=""):
        return dict(self.settings) if member == "ProductDiscovery" else {mod.TRANSACTIONS_SETTING: self.transactions}

    def deploy_field(self, field, value, *_args):
        self.writes.append(("DEPLOY", field, value))
        self.settings[field] = value


class Setup(unittest.TestCase):
    def run_task(self, org, cls, tso=False, real_save=False, cross_check=lambda *_: None, restore_error=None,
                 real_engine=False, activate_error=None, real_validator=False, patch_error=None, confirm_error=None,
                 off_error=None, health_error=None, health_plan=None, logger=None, **options):
        """Run ``cls`` on ``org``. The overlay task's save is a stand-in that runs its merge, unless ``real_save``:
        then its own cycle runs, preflight read, switch-off, fresh read, merge and PATCH, on stubbed requests. With
        ``restore_error`` the cycle's restore after a failed mutation fails as the engine reports it. With
        ``real_engine`` the shared engine runs that cycle, with one procedure plan version PPV1 to switch off and
        on. With ``activate_error`` every switch-on of the version fails with it. With ``real_validator`` the save
        checks the graphs it builds with the overlay task's own schema check. With ``patch_error`` the PATCH of the
        definition fails with it. With ``confirm_error`` the read that confirms a switch-on fails with it, after the
        switch-on was written. With ``off_error`` the forced switch-off after a failed mutation fails with it. With
        ``health_error`` the engine's read of the procedure's health after a failure fails with it. With ``health_plan``
        the engine's own health read runs instead, and the procedure plan PPV1 reads "inactive" or cannot be read
        ("unread")."""
        t = cls.__new__(cls)
        t.options, t.logger = dict(options), logger or mock.Mock()
        t.org_config = SimpleNamespace(username="u")
        t.project_config = SimpleNamespace(project__package__api_version="68.0", repo_root=str(REPO),
                                           project__custom__tso=tso)
        t._api = org.api

        def expression_set_id(name):
            if not org.procedure:
                raise mod.TaskOptionsError(f"ExpressionSet for '{name}' not found in org.")
            org.asked = name
            return "es"

        t._get_expression_set_id = expression_set_id
        def version(_es_id=None):
            return {"Id": "ver", "ApiName": "V1", "VersionNumber": 1, "IsActive": org.active, "Rank": org.rank}

        t._resolve_version_by_es_id = version
        t._list_versions = lambda _: [version(), *org.other_versions]
        def connect_get(_es_id):
            org.connect_reads += 1
            org.on_read.get(org.connect_reads, lambda steps: None)(org.steps)
            return {"apiName": "es", "name": "es", "usageType": "Pricing", "contextDefinitions": org.graph_contexts(),
                    "versions": [{"id": "ver", "apiName": "V1", "name": "V1", "versionNumber": 1, "rank": 1,
                                  "steps": deepcopy(org.steps),
                                  "variables": deepcopy(org.variables)}]}

        t._get_expression_set_via_connect = connect_get

        def overlay_task(task):
            """The overlay task's own suite covers its cycle; here its real merge runs on the stubbed procedure."""
            overlay = task._load_overlay()
            steps = task._apply_overlay({"contextDefinitions": org.graph_contexts(),
                                         "versions": [{"apiName": "V1", "steps": org.steps}]}, overlay)["versions"][0]["steps"]
            org.writes.append(("OVERLAY", task.options["expression_set_api_name"], overlay))
            org.steps, org.active, org.saved = steps, True, AFTER

        if real_save:
            def cycle(**kw):
                org.writes.append(("DEACTIVATE",))
                org.active = False
                try:
                    kw["mutate"]()
                except Exception as failure:
                    if restore_error:  # the engine's words when a restore fails after the mutation failed
                        raise mod.TaskOptionsError(f"Overlay apply failed, and recovery also failed: {restore_error}"
                                                   ) from failure
                    raise
                org.active = True

            def patch(_self, _es_id, payload):  # on the overlay task's class: the setup tasks' own override runs
                org.writes.append(("PATCH",))
                if patch_error:
                    raise mod.TaskOptionsError(patch_error)
                org.steps, org.saved = deepcopy(payload["versions"][0]["steps"]), AFTER

            t._get_expression_set_definition_id = lambda _: "esd"
            t._ensure_resource_initialization_type = lambda *_: None
            t._capture_step_labels = lambda *_: {}
            if real_engine:
                t._wait_options = lambda: (1, 0)
                # A dry run announces each switch and writes none, as the real methods do.
                t._cascade_deactivate_procedure_plans = (
                    lambda _esd, dry_run, **__: ["PPV1"] if dry_run else org.writes.append(("PLAN OFF",)) or ["PPV1"])
                t._cascade_reactivate_procedure_plans = (
                    lambda ids, dry_run: None if dry_run else org.writes.append(("PLAN ON", *ids)))
            else:
                t._run_activation_cycle = cycle
            t._verify_overlay = lambda *_: None

        def activate(version_id, active, dry_run, force=False):
            if dry_run:
                return
            org.switches.append((version_id, active))
            if not active and force and off_error:
                raise mod.TaskOptionsError(off_error)
            if active and activate_error:
                raise mod.TaskOptionsError(activate_error)
            org.writes.append(("ACTIVATE",) if active or not real_engine else ("DEACTIVATE",))
            org.active = active

        def confirm(version_id, active, *_):
            org.confirms.append((version_id, active))
            if active and confirm_error:
                raise mod.TaskOptionsError(confirm_error)

        t._set_version_active, t._wait_for_version_state = activate, confirm
        stand_in = contextlib.nullcontext() if real_save else mock.patch.object(mod.ApplyExpressionSetOverlay, "_run_task",
                                                                                 overlay_task)
        sends = (mock.patch.object(mod.ApplyExpressionSetOverlay, "_patch_expression_set_via_connect", patch)
                 if real_save else contextlib.nullcontext())

        def health(*_, **__):  # on the overlay task's class: the setup tasks' own override runs
            if health_error:
                raise mod.TaskOptionsError(health_error)
            return []

        if health_plan:
            query = t._soql_query

            def soql(q):
                if "FROM ProcedurePlanDefinitionVersion" in q:
                    return [] if health_plan == "unread" else [{"Id": "PPV1", "IsActive": False}]
                if "FROM ExpressionSetVersion" in q:
                    return [{"Id": "ver", "IsActive": org.active}]
                return query(q)

            t._soql_query, t._find_referencing_procedure_plans = soql, lambda _: []
        reads_health = (mock.patch.object(mod.ApplyExpressionSetOverlay, "_report_procedure_health", health)
                        if real_save and real_engine and not health_plan else contextlib.nullcontext())
        with stand_in, sends, reads_health, \
                mock.patch.object(mod, "read_settings", org.read_settings), \
                mock.patch.object(mod, "deploy_field", org.deploy_field), \
                mock.patch.object(mod, "read_default_pricing_procedure", org.read_page), \
                (contextlib.nullcontext() if real_validator else
                 mock.patch.object(mod.ApplyExpressionSetOverlay, "_preflight_validate_definition", lambda *_, **__: None)), \
                mock.patch.object(mod.ApplyExpressionSetOverlay, "_preflight_validate_overlay_against_definition",
                                  cross_check), \
                mock.patch("tasks.rlm_promotions.read_settings", org.read_settings):
            t._run_task()
        return t

    def flow(self, org, **kw):
        return [self.run_task(org, cls, **kw) for cls in (
            mod.CheckDefaultPricingProcedure, mod.CreatePromotionsTransactionLibrary, mod.ManagePromotionExecutionStep, mod.SetDefaultPromotionsLibrary)]

    def assertWorking(self, org):
        self.assertEqual(org.settings, {"enableGuidedSelling": "true", FIELD: OURS})
        self.assertTrue(org.active)
        step = [s for s in org.steps if s.get("actionType") == mod.STEP_ACTION]
        self.assertEqual([mod.step_library(s) for s in step], [OURS])
        self.assertEqual({v["Status"] for v in org.versions[f"id-{OURS}"]}, {"Active"})

    def refused(self, org, cls, pattern, **kw):
        with self.assertRaisesRegex(Exception, pattern):
            self.run_task(org, cls, **kw)
        self.assertEqual(org.writes, [])

    # --- the whole flow -----------------------------------------------------------------------------
    def test_the_flow_makes_the_working_state_and_a_second_run_writes_nothing(self):
        org = Org([CART])
        self.flow(org)
        self.assertWorking(org)
        self.assertEqual([w[0] for w in org.writes], ["POST", "POST", "PATCH", "PATCH", "OVERLAY", "DEPLOY"])
        org.writes.clear()
        self.flow(org)
        self.assertEqual(org.writes, [])
        self.assertWorking(org)

    def test_a_library_this_run_makes_evaluates_line_rewards_first_eligible(self):
        org = Org()
        self.run_task(org, mod.CreatePromotionsTransactionLibrary)
        methods = {name: g["EvaluationMethod"] for name, g in org.groups[f"id-{OURS}"].items()}
        self.assertEqual(methods, {"Parent": "Sequenced", "Line Rewards": "FirstEligiblePromotion",
                                   "Cross Line Rewards": "Stacked", "Cart Rewards": "Stacked"})
        self.assertEqual([w for w in org.writes if "EvalGrp" in w[1]],
                         [("PATCH", f"/sobjects/PromotionExecutionEvalGrp/g-{OURS}-Line Rewards",
                           {"EvaluationMethod": "FirstEligiblePromotion"})])

    def test_a_library_already_on_the_org_keeps_its_evaluation_groups(self):
        """Reused complete, or finished from a Draft an earlier run left: neither is changed."""
        for org in (Org([OURS]), Org()):
            if not org.libs:
                org.add_library(OURS, status="Draft", complete=False)
            self.run_task(org, mod.CreatePromotionsTransactionLibrary)
            self.assertEqual(org.groups[f"id-{OURS}"]["Line Rewards"]["EvaluationMethod"], "Stacked")
            self.assertFalse([w for w in org.writes if "EvalGrp" in w[1]])

    def test_the_strategy_write_goes_to_the_library_the_create_returned(self):
        org = Org()
        real = org.api

        def api(method, path, **kw):
            answer = real(method, path, **kw)
            if method == "PATCH" and "/RuleLibraryVersion/" in path:  # the ApiName moves to an older library
                org.libs[0]["Id"] = "id-older"
                org.versions["id-older"] = [{"Id": "v-older", "VersionNumber": 1.0, "Status": "Active"}]
                org.groups["id-older"] = {"Line Rewards": {"Id": "g-older", "EvaluationMethod": "Stacked"}}
            return answer

        org.api = api
        self.run_task(org, mod.CreatePromotionsTransactionLibrary)
        self.assertEqual([w[1] for w in org.writes if "EvalGrp" in w[1]],
                         [f"/sobjects/PromotionExecutionEvalGrp/g-{OURS}-Line Rewards"])
        self.assertEqual(org.groups["id-older"]["Line Rewards"]["EvaluationMethod"], "Stacked")

    def test_a_line_rewards_setting_that_does_not_read_back_stops_the_run(self):
        org = Org()
        org.ignore_group_writes = True
        with self.assertRaisesRegex(Exception, "Line Rewards group of .* evaluates Stacked, not FirstEligiblePromotion"):
            self.run_task(org, mod.CreatePromotionsTransactionLibrary)

    def test_a_default_that_is_the_cart_library_is_replaced(self):
        org = Org([CART], default=CART)
        self.flow(org)
        self.assertWorking(org)

    def test_an_org_that_inherited_the_step_without_its_library_ends_in_the_working_state(self):
        for default in ("", OURS, "Gone"):
            org = Org(default=default, steps=promotion_steps(), saved=BEFORE)
            self.flow(org)
            self.assertWorking(org)
            # Saved once more, because the step was last saved before its library was made.
            self.assertEqual([w[0] for w in org.writes].count("OVERLAY"), 1, default)

    # --- the procedure pricing uses -----------------------------------------------------------------
    def test_another_selected_procedure_is_the_one_the_flow_sets_up_and_takes_out(self):
        org = Org([CART], default_procedure="Mine", procedures={"Mine": ["My_Procedure"], SHIPPED_LABEL: [SHIPPED]})
        self.flow(org)
        self.assertWorking(org)
        self.assertEqual([(w[1], w[2]["expressionSetApiName"]) for w in org.writes if w[0] == "OVERLAY"],
                         [("My_Procedure", "My_Procedure")])
        self.assertEqual(org.asked, "My_Procedure")
        org.writes.clear()
        self.flow(org)  # the read-back of a second run finds the step in that procedure
        self.assertEqual(org.writes, [])
        t = self.run_task(org, mod.ManagePromotionExecutionStep, operation="remove")
        self.assertEqual([(w[0], w[1]) for w in org.writes], [("OVERLAY", "My_Procedure")])
        self.assertEqual(org.writes[0][2]["expressionSetApiName"], "My_Procedure")
        self.assertEqual([s["name"] for s in org.steps], ["Applybundlebasedadjustments"])
        self.assertIn("My_Procedure", t.logger.info.call_args.args)

    def test_the_messages_name_the_procedure_pricing_uses(self):
        mine = {"default_procedure": "Mine", "procedures": {"Mine": ["My_Procedure"]}}
        self.refused(Org([OURS], steps=promotion_steps("Theirs"), **mine), mod.CreatePromotionsTransactionLibrary,
                     "My_Procedure already runs promotions from another library")
        self.refused(Org(["Theirs", OURS], default="Theirs", **mine), mod.SetDefaultPromotionsLibrary,
                     "not only My_Procedure")
        self.refused(Org([OURS], **mine), mod.SetDefaultPromotionsLibrary, "My_Procedure is not active")

    def test_the_procedure_is_read_once_per_run(self):
        reads = []
        org = Org([OURS], default_procedure="Mine", procedures={"Mine": ["My_Procedure"]})
        real = org.api

        def api(method, path, **kw):
            if path == "/query/" and "ExpressionSetDefinitionContextDefinition" in kw["params"]["q"]:
                reads.append(1)
            return real(method, path, **kw)

        org.api = api
        self.run_task(org, mod.ManagePromotionExecutionStep)
        self.assertEqual(len(reads), 1)

    def test_the_first_step_returns_the_procedure_it_named(self):
        mine = Org([OURS], default_procedure="Mine", procedures={"Mine": ["My_Procedure"]})
        self.assertEqual(self.run_task(mine, mod.CheckDefaultPricingProcedure).return_values,
                         {"pricing_procedure": "My_Procedure"})
        none = Org([OURS], default_procedure="", procedures={})
        self.assertEqual(self.run_task(none, mod.CheckDefaultPricingProcedure).return_values,
                         {"pricing_procedure": SHIPPED})

    def test_a_selection_that_changed_after_the_first_step_stops_every_later_step_before_it_writes(self):
        mine = {"default_procedure": "Mine", "procedures": {"Mine": ["My_Procedure"]}}
        for cls, options in ((mod.CreatePromotionsTransactionLibrary, {}), (mod.ManagePromotionExecutionStep, {}),
                             (mod.ManagePromotionExecutionStep, {"operation": "remove"}),
                             (mod.SetDefaultPromotionsLibrary, {})):
            for org in (Org([CART], **mine), Org([CART], default_procedure="", procedures={})):
                self.refused(org, cls, "The first step of this flow named Other_Procedure as the default pricing "
                             "procedure.*This task changed no promotions setup", pricing_procedure="Other_Procedure", **options)
        org = Org([CART], **mine)
        for cls in (mod.CreatePromotionsTransactionLibrary, mod.ManagePromotionExecutionStep, mod.SetDefaultPromotionsLibrary):
            self.run_task(org, cls, pricing_procedure="My_Procedure")  # the same procedure: the step goes on
        self.assertWorking(org)

    def test_a_label_that_names_no_procedure_asks_nothing_more(self):
        """With no definition of that label there is no type to ask about: no query with an empty IN list."""
        org = Org([OURS], default_procedure="Mine", procedures={})
        self.refused(org, mod.CheckDefaultPricingProcedure, "no pricing procedure on a context definition has that label")
        self.assertFalse([q for q in org.queries if "InterfaceSourceType" in q])
        self.assertTrue([q for q in org.queries if "ExpressionSetDefinitionContextDefinition" in q])

    def test_an_empty_selection_is_read_once_per_run(self):
        for cls, options in ((mod.CheckDefaultPricingProcedure, {}), (mod.ManagePromotionExecutionStep, {}),
                             (mod.ManagePromotionExecutionStep, {"operation": "remove"})):
            org = Org([OURS], default_procedure="", procedures={})
            self.run_task(org, cls, **options)
            self.assertEqual(org.page_reads, 1, (cls, options))

    def test_a_label_that_names_no_procedure_or_two_is_refused_by_every_task(self):
        for procedures, said in (({}, "is Mine, and no pricing procedure on a context definition has that label"),
                                 ({"Mine": ["A_Mine", "B_Mine"]}, "is Mine, and 2 pricing procedures have that label: "
                                                                  "A_Mine, B_Mine")):
            for cls, options in ((mod.CheckDefaultPricingProcedure, {}), (mod.CreatePromotionsTransactionLibrary, {}),
                                 (mod.ManagePromotionExecutionStep, {}), (mod.ManagePromotionExecutionStep, {"operation": "remove"}),
                                 (mod.SetDefaultPromotionsLibrary, {})):
                org = Org([OURS], steps=promotion_steps(), default_procedure="Mine", procedures=procedures)
                self.refused(org, cls, f"{said}.*This task changed no promotions setup", **options)

    def test_a_procedure_without_the_anchor_step_is_refused_before_any_write(self):
        anchor = OVERLAY["addSteps"][0]["placement"]["afterStep"]
        for cls in (mod.CheckDefaultPricingProcedure, mod.CreatePromotionsTransactionLibrary, mod.ManagePromotionExecutionStep):
            org = Org([] if cls is mod.CreatePromotionsTransactionLibrary else [OURS], default_procedure="Mine",
                      procedures={"Mine": ["My_Procedure"]})
            org.steps = [base_step("Other", 1)]
            self.refused(org, cls, f"My_Procedure has no step {anchor}.*This task changed no promotions setup")
        org = Org([OURS], steps=promotion_steps())  # once the step is in, its anchor is not asked for
        org.steps = org.steps[1:]
        self.run_task(org, mod.ManagePromotionExecutionStep)
        self.run_task(org, mod.ManagePromotionExecutionStep, operation="remove")

    def test_a_procedure_on_another_context_is_refused_before_any_write(self):
        """The platform saves the step only with a library on the procedure's context: a save would fail and leave the
        procedure inactive. The merge compares the graph it saves with the library as read then; every setup task's
        preflight runs that merge before it writes."""
        for cls in (mod.CheckDefaultPricingProcedure, mod.ManagePromotionExecutionStep):
            org = Org([OURS], default_procedure="Mine", procedures={"Mine": ["My_Procedure"]}, procedure_context="My_Context")
            before = deepcopy(org.steps)
            self.refused(org, cls, f"My_Procedure is on the context definition My_Context, not on {mod.TRANSACTION_CONTEXT}"
                         f", which rule library {OURS} is on.*Select a pricing procedure on {mod.TRANSACTION_CONTEXT}"
                         ".*This task changed no promotions setup")
            self.assertEqual((org.writes, org.steps), ([], before))
        for blank in ("", None):
            org = Org([OURS], default_procedure="Mine", procedures={"Mine": ["My_Procedure"]}, procedure_context=blank)
            self.refused(org, mod.ManagePromotionExecutionStep, "My_Procedure is on no context definition whose name "
                         f"could be read, not on {mod.TRANSACTION_CONTEXT}.*this flow cannot set it up")
        # The library of this flow's name on another context: the standalone add is refused before its switch-off.
        org = Org([], default_procedure="Mine", procedures={"Mine": ["My_Procedure"]})
        org.add_library(OURS, "Other_Context")
        self.refused(org, mod.ManagePromotionExecutionStep, f"Rule library {OURS} is on Other_Context, not on "
                     f"{mod.TRANSACTION_CONTEXT}.*{OTHER_CONTEXT_ADVICE}", real_save=True)
        # With no library yet, the first step compares with the context the flow makes it on, before any write.
        for cls in (mod.CheckDefaultPricingProcedure, mod.CreatePromotionsTransactionLibrary):
            org = Org([], default_procedure="Mine", procedures={"Mine": ["My_Procedure"]}, procedure_context="My_Context")
            self.refused(org, cls, f"not on {mod.TRANSACTION_CONTEXT}, which this flow makes "
                         f"rule library {OURS} on.*Select a pricing procedure on {mod.TRANSACTION_CONTEXT}")
            self.assertEqual((org.writes, org.libs), ([], []))
        self.run_task(Org([], default_procedure="Mine", procedures={"Mine": ["My_Procedure"]}),
                      mod.CheckDefaultPricingProcedure)  # on the transaction context with no library: passes
        org = Org([OURS], steps=promotion_steps(), default_procedure="Mine", procedures={"Mine": ["My_Procedure"]},
                  procedure_context="My_Context")
        self.run_task(org, mod.ManagePromotionExecutionStep, operation="remove")  # a removal needs no library
        self.assertFalse([s for s in org.steps if s.get("name") == "ExecutePromotions"])

    def test_the_first_step_refuses_what_the_library_step_refuses(self):
        """Steps 1 and 8 ask one rule: the library, when there is one, and the procedure are both on the context this
        flow makes the library on. A selected copy and the library on one other context pass neither, with a step
        still to add or one already in and current."""
        for steps in ((), promotion_steps()):
            for cls in (mod.CheckDefaultPricingProcedure, mod.CreatePromotionsTransactionLibrary):
                org = Org([], steps=steps, default_procedure="Mine", procedures={"Mine": ["My_Procedure"]},
                          procedure_context="My_Context")
                org.add_library(OURS, "My_Context")
                self.refused(org, cls, f"Rule library {OURS} is on My_Context, not on {mod.TRANSACTION_CONTEXT}, "
                             f"which this flow makes it on; {OTHER_CONTEXT_ADVICE}.*This task changed no "
                             "promotions setup")

    def test_only_steps_1_and_8_compare_a_library_not_made_yet_with_the_transaction_context(self):
        """The add needs the library at its one read: with none, its check refuses rather than assume the context
        the flow would make it on. Steps 1 and 8 run before the library is made, so they assume it. The direct calls pin
        this rule; in a task run the add's library check refuses first with the same words, so the last line only
        shows that the run stops there."""
        graph = {"contextDefinitions": [{"name": mod.TRANSACTION_CONTEXT}]}
        for cls, allowed in ((mod.CheckDefaultPricingProcedure, True), (mod.CreatePromotionsTransactionLibrary, True),
                             (mod.ManagePromotionExecutionStep, False)):
            t = cls.__new__(cls)
            t._library_rows, t._procedure_name = [], SHIPPED
            if allowed:
                t._refuse_other_context(graph)
            else:
                with self.assertRaisesRegex(Exception, f"Rule library {OURS} is not on this org. Run "
                                                       "create_promotions_transaction_library first"):
                    t._refuse_other_context(graph)
        self.refused(Org(), mod.ManagePromotionExecutionStep, f"Rule library {OURS} is not on this org", real_save=True)

    def test_odd_context_data_gets_the_ordinary_refusal(self):
        """A row that is not an object, or a name that is not non-empty text, is a context whose name could not be
        read: the check refuses it in its own words and never raises on it. The whole list is asked before any name
        is compared, so a match beside such a row refuses too. A graph, or a library, that is not an object gets the
        same refusal."""
        lib = {"ContextDefinitionName": mod.TRANSACTION_CONTEXT}
        unreadable = f"P is on no context definition whose name could be read, not on {mod.TRANSACTION_CONTEXT}"
        match = {"name": mod.TRANSACTION_CONTEXT}
        for rows in ([{"name": 12}], [{"name": "My_Context"}, {"name": 12}], ["My_Context"], [None, 7], 5, "x",
                     [{"name": 12}, match], [None, match], [match, "x"], [{"name": ""}, match], [match, {}]):
            self.assertIn(unreadable, mod.context_refusal("P", lib, {"contextDefinitions": rows}), rows)
        for graph in ([], [match], "x", 5):
            self.assertIn(unreadable, mod.context_refusal("P", lib, graph), graph)
        for library in ([lib], ["x"], 5, "x"):
            self.assertIn(f"Rule library {OURS} is on no readable context, not on {mod.TRANSACTION_CONTEXT}",
                          mod.context_refusal("P", library, {"contextDefinitions": [match]}), library)
        org = Org([OURS])  # a match beside a malformed row, in a task run: refused before any write
        org.graph_contexts = lambda: [{"name": 12}, match]
        self.refused(org, mod.ManagePromotionExecutionStep, unreadable.replace("P", SHIPPED, 1), real_save=True)
        org = Org([OURS])  # a null row in the library query is no library; the rows beside it are read as ever
        real = org.api
        org.api = lambda method, path, **kw: (resp({"records": [None, *org.libs]}) if path == "/query/" and
                                              "FROM RuleLibrary " in kw["params"]["q"] else real(method, path, **kw))
        self.run_task(org, mod.ManagePromotionExecutionStep)
        self.assertEqual([w[0] for w in org.writes], ["OVERLAY"])
        org = Org()
        org.api = lambda method, path, **kw: (resp({"records": [None]}) if path == "/query/" and
                                              "FROM RuleLibrary " in kw["params"]["q"] else Org.api(org, method, path, **kw))
        self.refused(org, mod.ManagePromotionExecutionStep, f"Rule library {OURS} is not on this org")
        org = Org([OURS])  # at the fresh read after the switch-off: refused before the PATCH, the version on again
        org.on_read = {4: lambda _steps: setattr(org, "graph_contexts", lambda: [{"name": 12}, "x"])}
        with self.assertRaisesRegex(Exception, "no context definition whose name could be read.*The procedure is "
                                               "active again, unchanged"):
            self.run_task(org, mod.ManagePromotionExecutionStep, real_save=True)
        self.assertEqual(org.writes, [("DEACTIVATE",), ("ACTIVATE",)])
        self.assertTrue(org.active)

    def test_a_refusal_after_the_switch_off_activates_the_unchanged_version_again(self):
        """A refusal at the save's fresh read, or a placement anchor missing there, comes before any PATCH: the
        version the run switched off is activated again before the refusal is raised, after the engine has restored
        the procedure plan it switched off. The message keeps the refusal and says the procedure is active again."""
        def drop_anchor(steps):
            steps[:] = [s for s in steps if s["name"] != "Applybundlebasedadjustments"]

        for change, reason in (("context", "RLM_DefaultPricingProcedure is on the context definition My_Context"),
                               ("anchor", "Placement target step 'Applybundlebasedadjustments' not found")):
            org = Org([OURS])
            org.on_read = {4: (lambda _steps, org=org: setattr(org, "procedure_context", "My_Context"))
                           if change == "context" else drop_anchor}
            with self.assertRaises(Exception) as caught:
                self.run_task(org, mod.ManagePromotionExecutionStep, real_save=True, real_engine=True)
            said = str(caught.exception)
            self.assertRegex(said, f"^{reason}.*The procedure is active again, unchanged: no change to its steps was "
                                   "sent", change)
            self.assertNotIn("activate_expression_set.py", said, change)
            self.assertNotIn("This task changed no promotions setup", said, change)
            self.assertEqual(org.writes, [("PLAN OFF",), ("DEACTIVATE",), ("DEACTIVATE",), ("PLAN ON", "PPV1"),
                                          ("ACTIVATE",)], change)
            self.assertTrue(org.active, change)
            # the version switched on and waited for is the one that was active, not another
            self.assertEqual((org.switches[-1], org.confirms[-1]), (("ver", True), ("ver", True)), change)
        org = Org([OURS])  # the same, with the health read failing: the plans it restored are not confirmed
        org.on_read = {4: drop_anchor}
        with self.assertRaises(Exception) as caught:
            self.run_task(org, mod.ManagePromotionExecutionStep, real_save=True, real_engine=True,
                          health_error="health read failed")
        self.assertRegex(str(caught.exception), r"^The read of the procedure's health after this refusal failed\. "
                                                "Placement target step.*is not confirmed: check both")
        self.assertIn(PLAN_CHECK, str(caught.exception))
        self.assertNotIn("is active again", str(caught.exception))
        self.assertEqual(org.writes[-2:], [("PLAN ON", "PPV1"), ("ACTIVATE",)])
        org = Org([OURS], active=False)  # a version inactive before the run stays as it was, and is not switched on
        org.on_read = {4: drop_anchor}
        with self.assertRaisesRegex(Exception, "not found in definition") as caught:
            self.run_task(org, mod.ManagePromotionExecutionStep, real_save=True, real_engine=True)
        self.assertNotIn("is active again, unchanged", str(caught.exception))
        self.assertIn("The procedure was inactive before this run and stays inactive", str(caught.exception))
        self.assertNotIn("activate_expression_set.py", str(caught.exception))  # activating it would not restore it
        self.assertNotIn(("ACTIVATE",), org.writes)
        self.assertFalse(org.active)
        org = Org([OURS], active=False)  # the same, with the health read failing: not confirmed, and no stays inactive
        org.on_read = {4: drop_anchor}
        with self.assertRaises(Exception) as caught:
            self.run_task(org, mod.ManagePromotionExecutionStep, real_save=True, real_engine=True,
                          health_error="health read failed")
        self.assertRegex(str(caught.exception), r"^The read of the procedure's health after this refusal failed\. "
                                                "Placement target step.*is not confirmed: check both")
        self.assertIn(PLAN_CHECK, str(caught.exception))
        self.assertNotIn("stays inactive", str(caught.exception))
        self.assertNotIn(("ACTIVATE",), org.writes)
        org = Org([OURS], steps=promotion_steps(), active=False)  # a refusal that carries its own note: it is dropped
        org.on_read = {4: lambda _steps: setattr(org, "procedure_context", "My_Context")}
        with self.assertRaises(Exception) as caught:
            self.run_task(org, mod.ManagePromotionExecutionStep, real_save=True, real_engine=True,
                          health_error="health read failed")
        self.assertRegex(str(caught.exception), r"^The read of the procedure's health after this refusal failed\. "
                                                "RLM_DefaultPricingProcedure is on the context definition My_Context"
                                                ".*is not confirmed: check both")
        for claim in ("stays inactive", "is inactive", "unchanged"):
            self.assertNotIn(claim, str(caught.exception))
        self.assertNotIn(("ACTIVATE",), org.writes)

    def test_a_confirmed_reactivation_keeps_the_procedure_plan_lines(self):
        """The engine restores the procedure plan it switched off with a write and no read: its own health read can show
        that plan still inactive, or fail to read it, and return. The reassurance then covers only the version, and the
        message says a line above about a procedure plan still applies."""
        def drop_anchor(steps):
            steps[:] = [s for s in steps if s["name"] != "Applybundlebasedadjustments"]

        for plan in ("inactive", "unread"):
            org = Org([OURS])
            org.on_read = {4: drop_anchor}
            log = mock.Mock()
            with self.assertRaises(Exception) as caught:
                self.run_task(org, mod.ManagePromotionExecutionStep, real_save=True, real_engine=True, health_plan=plan,
                              logger=log)
            said = str(caught.exception)
            logged = str(log.mock_calls)
            self.assertIn("ProcedurePlanDefinitionVersion PPV1", logged, plan)
            self.assertIn("The procedure is active again, unchanged", said, plan)
            self.assertIn("for the ExpressionSetVersion the 'may have partially applied'", said, plan)
            self.assertIn(PLAN_LINES_APPLY, said, plan)
            self.assertNotIn("lines above, and any restore command for it there, do not apply", said, plan)
            self.assertTrue(org.active, plan)

    def test_a_failed_reactivation_after_a_refusal_keeps_the_refusal_and_the_command(self):
        """The reactivation fails: the message names its class, keeps the refusal's words and the command that
        activates the procedure again, and is chained from the reactivation's error."""
        org = Org([OURS])
        org.on_read = {4: lambda _steps: setattr(org, "procedure_context", "My_Context")}
        with self.assertRaises(Exception) as caught:
            self.run_task(org, mod.ManagePromotionExecutionStep, real_save=True, activate_error="still off")
        said = str(caught.exception)
        self.assertRegex(said, r"^The reactivation after this refusal failed \(TaskOptionsError\)\. "
                               "RLM_DefaultPricingProcedure is on the context definition My_Context.*is not confirmed: "
                               "check both.*activate_expression_set.py --target-org <sf_alias_or_username>")
        self.assertNotIn("The procedure is inactive", said)
        self.assertNotIn("is active again, unchanged", said)
        self.assertNotIn("--target-org u ", said)  # the reader names the org
        self.assertIn("'may have partially applied' and 'half-written' lines above do not apply", said)
        # the command as printed: the version is the one the engine's line names
        self.assertIn("run python3 skills/expression-sets/scripts/activate_expression_set.py --target-org "
                      "<sf_alias_or_username> --expression-set RLM_DefaultPricingProcedure --version <the "
                      "ExpressionSetVersion Id in the DEACTIVATED line above> --activate --no-cascade --confirm "
                      "(without --no-cascade", said)
        self.assertIn("Only if the version was active before this run and reads inactive now, run python3", said)
        self.assertIn(PLAN_CHECK, said)  # the restore or the health read can fail as well: the plans are checked
        self.assertIn("still off", str(caught.exception.__cause__))
        self.assertEqual(org.writes, [("DEACTIVATE",)])
        self.assertFalse(org.active)

    def test_a_reactivation_whose_confirmation_fails_does_not_say_the_procedure_is_inactive(self):
        """The switch-on was written and only the read that confirms it failed: the state is not known. The message
        says the state is not confirmed, to check it, and the command for when it reads inactive: the same words as
        when the switch-on itself fails."""
        org = Org([OURS])
        org.on_read = {4: lambda _steps: setattr(org, "procedure_context", "My_Context")}
        with self.assertRaises(Exception) as caught:
            self.run_task(org, mod.ManagePromotionExecutionStep, real_save=True, confirm_error="read timed out")
        said = str(caught.exception)
        self.assertEqual(org.writes, [("DEACTIVATE",), ("ACTIVATE",)])
        self.assertNotIn("The procedure is inactive", said)
        self.assertNotIn("pricing with it stops until", said)
        self.assertRegex(said, r"^The reactivation after this refusal failed \(TaskOptionsError\)\. "
                               "RLM_DefaultPricingProcedure is on the context definition My_Context.*is not confirmed: "
                               "check both.*reads inactive now.*activate_expression_set.py "
                               "--target-org <sf_alias_or_username>")
        self.assertIn("read timed out", str(caught.exception.__cause__))

    def test_a_refusal_after_the_switch_off_keeps_its_instructions_when_the_restore_fails(self):
        """The terminal shows the error the cycle raises, not its cause: the refusal's words go into it, with only
        the class of the recovery's error, which the error is chained from."""
        reads = {"context": lambda org: lambda _steps: setattr(org, "procedure_context", "My_Context"),
                 "foreign": lambda org: lambda steps: next(s for s in steps if s["name"] == "ExecutePromotions")
                 .update(actionType="PriceRevision"),
                 "anchor": lambda org: lambda steps: steps.remove(next(s for s in steps
                                                                      if s["name"] == "Applybundlebasedadjustments"))}
        reasons = {"context": "RLM_DefaultPricingProcedure is on the context definition My_Context",
                   "foreign": "RLM_DefaultPricingProcedure has a step named ExecutePromotions that is not the one",
                   "anchor": "Placement target step 'Applybundlebasedadjustments' not found in definition"}
        for change, reason in reasons.items():
            # Inactive before the run: the recovery is not confirmed, so the message claims no state.
            org = Org([OURS], steps=() if change == "anchor" else promotion_steps(), active=False)
            org.on_read = {4: reads[change](org)}
            with self.assertRaises(Exception) as caught:
                self.run_task(org, mod.ManagePromotionExecutionStep, real_save=True, restore_error="plan PPV1 stays off")
            said = str(caught.exception)
            self.assertNotIn("PPV1", said, change)
            self.assertIsInstance(caught.exception.__cause__, mod.TaskOptionsError, change)
            self.assertIn("PPV1", str(caught.exception.__cause__), change)
            self.assertRegex(said, r"^The recovery after this refusal failed as well \(TaskOptionsError\)\. "
                                   + re.escape(reason) + ".*is not confirmed: check both", change)
            self.assertNotIn("stays inactive", said, change)
            self.assertIn("Only if the version was active before this run", said, change)
            self.assertIn(PLAN_CHECK, said, change)
            self.assertEqual(org.writes, [("DEACTIVATE",)], change)
        # Active before the run: it is left off, and the message keeps the refusal and the command that activates it.
        org = Org([OURS], steps=(), active=True)
        org.on_read = {4: reads["anchor"](org)}
        with self.assertRaises(Exception) as caught:
            self.run_task(org, mod.ManagePromotionExecutionStep, real_save=True, restore_error="plan PPV1 stays off")
        said = str(caught.exception)
        self.assertRegex(said, r"^The recovery after this refusal failed as well \(TaskOptionsError\)\. "
                               + re.escape(reasons["anchor"]))
        self.assertIn("activate_expression_set.py --target-org <sf_alias_or_username>", said)
        self.assertNotIn("stays inactive", said)
        self.assertIn(PLAN_CHECK, said)
        self.assertEqual(org.writes, [("DEACTIVATE",)])
        self.assertFalse(org.active)

    def test_a_dry_run_refused_at_its_fresh_read_says_nothing_was_written(self):
        """A dry run switches nothing off (measured on 264): a refusal at its fresh read says so, not that the
        procedure is inactive or how to activate it again."""
        org = Org([OURS])
        org.on_read = {4: lambda _steps: setattr(org, "procedure_context", "My_Context")}
        with self.assertRaises(Exception) as caught:
            self.run_task(org, mod.ManagePromotionExecutionStep, real_save=True, real_engine=True, dry_run="true")
        said = str(caught.exception)
        self.assertRegex(said, "^RLM_DefaultPricingProcedure is on the context definition My_Context.*This was a dry "
                               "run, so nothing was written: the procedure and its procedure plans are as they were "
                               "before the run.$")
        self.assertNotIn("The procedure is inactive", said)
        self.assertNotIn("activate_expression_set.py", said)
        self.assertEqual(org.writes, [])
        self.assertTrue(org.active)

    def test_a_refusal_with_activate_after_false_says_the_plans_stay_off(self):
        """With activate_after_apply false the engine restores neither the version nor the procedure plans it switched
        off: the message keeps the command that activates the version and does not say the plans are restored."""
        org = Org([OURS])
        org.on_read = {4: lambda _steps: setattr(org, "procedure_context", "My_Context")}
        log = mock.Mock()
        with self.assertRaises(Exception) as caught:
            self.run_task(org, mod.ManagePromotionExecutionStep, real_save=True, real_engine=True,
                          activate_after_apply="false", health_plan="inactive", logger=log)
        said = str(caught.exception)
        self.assertIn("The procedure is inactive, so pricing with it stops until it is active again.", said)
        self.assertIn("activate_expression_set.py --target-org <sf_alias_or_username>", said)
        self.assertIn("With activate_after_apply false this run leaves the procedure plans it switched off inactive "
                      "too: run the restore command printed above for each, or check any whose state was not read.",
                      said)
        self.assertNotIn("The run restores the procedure plans", said)
        self.assertRegex(str(log.mock_calls), r"ProcedurePlanDefinitionVersion PPV1: sf data update record "
                                              r"--target-org \S+ --sobject ProcedurePlanDefinitionVersion "
                                              r"--record-id PPV1 --values \\?\"IsActive=true")
        self.assertIn(("PLAN OFF",), org.writes)
        self.assertNotIn(("PLAN ON", "PPV1"), org.writes)
        self.assertNotIn(("ACTIVATE",), org.writes)
        self.assertFalse(org.active)

    def test_a_library_context_that_is_not_text_is_not_shown(self):
        for odd in ({"x": "MARK"}, ["MARK"], 7):
            said = mod.context_refusal("P", {"ContextDefinitionName": odd}, None)
            self.assertIn(f"Rule library {OURS} is on no readable context, not on {mod.TRANSACTION_CONTEXT}", said)
            self.assertNotIn("MARK", said)
            self.assertNotIn("7", said)

    def test_a_context_changed_at_any_read_before_the_save_stops_it(self):
        """The graph each read returns is the one compared: a change at the preflight's read stops the save before the
        switch-off, a change at the fresh read after it stops it before the PATCH, and the version is on again."""
        for read in (2, 3, 4):  # 2, 3: the two preflights' reads; 4: the fresh one after the switch-off
            org = Org([OURS])
            org.on_read = {read: lambda _steps, org=org: setattr(org, "procedure_context", "My_Context")}
            said = ("The procedure is active again, unchanged: no change to its steps was sent, so for the "
                    "ExpressionSetVersion the 'may have partially applied', 'DEACTIVATED', 'still INACTIVE' and "
                    "'half-written' lines above" if read == 4
                    else "This task changed no promotions setup")
            with self.assertRaisesRegex(Exception, "is on the context definition My_Context.*" + said) as caught:
                self.run_task(org, mod.ManagePromotionExecutionStep, real_save=True)
            self.assertNotIn("The procedure is inactive", str(caught.exception), read)
            self.assertNotIn("--target-org u ", str(caught.exception), read)  # the reader names the org
            self.assertNotIn(("PATCH",), org.writes, read)
            self.assertEqual(org.writes, [] if read < 4 else [("DEACTIVATE",), ("ACTIVATE",)], read)

    def test_any_context_definition_of_the_procedure_can_be_the_transaction_context(self):
        """A graph with two context definitions: the transaction context as the second passes, none of them refuses."""
        org = Org([OURS])
        org.graph_contexts = lambda: [{"name": "My_Context"}, {"name": mod.TRANSACTION_CONTEXT}]
        self.run_task(org, mod.ManagePromotionExecutionStep, real_save=True)
        self.assertEqual(org.writes, [("DEACTIVATE",), ("PATCH",)])
        org = Org([OURS])
        org.graph_contexts = lambda: [{"name": "B_Context"}, {"name": "A_Context"}]
        self.refused(org, mod.ManagePromotionExecutionStep, "RLM_DefaultPricingProcedure is on the context definition "
                     f"A_Context, B_Context, not on {mod.TRANSACTION_CONTEXT}", real_save=True)

    def test_a_save_again_without_the_placement_asks_the_context_too(self):
        """The step is in, and saved again because the version is inactive or older than the library: that save
        sends the step, so the procedure's context is asked as for a first save."""
        for active, saved in ((False, AFTER), (True, BEFORE)):
            org = Org([OURS], steps=promotion_steps(), active=active, saved=saved, procedure_context="My_Context")
            for cls in (mod.CheckDefaultPricingProcedure, mod.ManagePromotionExecutionStep):
                self.refused(org, cls, "is on the context definition My_Context, not on "
                             f"{mod.TRANSACTION_CONTEXT}.*This task changed no promotions setup", real_save=True)

    def test_one_library_read_decides_and_none_runs_after_the_switch_off(self):
        """Every check of a run compares with the library as read at its start: the save's fresh read after the
        switch-off asks no query, so no query can fail there. So does a save again without the placement, and a run
        that finds the step already in and current, or the library already complete."""
        current, inactive, older = ({"steps": promotion_steps()}, {"steps": promotion_steps(), "active": False},
                                    {"steps": promotion_steps(), "saved": BEFORE})
        for cls, org_options, options, writes in (
                (mod.CheckDefaultPricingProcedure, {}, {}, []), (mod.ManagePromotionExecutionStep, {}, {}, ["OVERLAY"]),
                (mod.ManagePromotionExecutionStep, {}, {"real_save": True}, ["DEACTIVATE", "PATCH"]),
                (mod.CreatePromotionsTransactionLibrary, {}, {}, []),
                (mod.CreatePromotionsTransactionLibrary, current, {}, []),
                (mod.CheckDefaultPricingProcedure, inactive, {}, []),
                (mod.ManagePromotionExecutionStep, current, {}, []),
                (mod.ManagePromotionExecutionStep, inactive, {"real_save": True}, ["DEACTIVATE", "PATCH"]),
                (mod.ManagePromotionExecutionStep, older, {"real_save": True}, ["DEACTIVATE", "PATCH"])):
            org = Org([OURS], **org_options)
            real, at = org.api, []  # the number of writes before each library query

            def api(method, path, **kw):
                if path == "/query/" and "FROM RuleLibrary " in kw["params"]["q"]:
                    at.append(len(org.writes))
                return real(method, path, **kw)

            org.api = api
            self.run_task(org, cls, **options)
            self.assertEqual(at, [0], (cls, org_options, options))
            self.assertEqual([w[0] for w in org.writes], writes, (cls, org_options, options))

    def test_the_library_step_reads_a_finished_draft_again_to_verify_it(self):
        """One read decides; after the library step completes a Draft, its read-back queries the library again
        rather than reuse the row it decided on: a library gone by then is not passed as complete."""
        org = Org()
        org.add_library(OURS, status="Draft", complete=False)
        real = org.api

        def api(method, path, **kw):
            answer = real(method, path, **kw)
            if method == "PATCH" and "/RuleLibraryVersion/" in path:
                org.libs.clear()
            return answer

        org.api = api
        with self.assertRaisesRegex(Exception, f"After this step {OURS} has no Active version with every tag mapping"):
            self.run_task(org, mod.CreatePromotionsTransactionLibrary)

    def test_a_save_the_overlay_task_would_refuse_is_refused_by_the_first_step(self):
        """The check of step 1 is the overlay task's own: a nested anchor, a part of the step, a version with no
        Rank, a second active version. Each is refused there, before the settings and the library are written."""
        anchor = OVERLAY["addSteps"][0]["placement"]["afterStep"]
        nested = Org([OURS])
        nested.steps = [base_step("Group", 1), dict(anchor_step(), parentStep="Group", sequenceNumber=1)]
        part = Org([OURS], steps=promotion_steps()[:1])
        part.steps = part.steps[1:]  # the group only, and no anchor
        no_rank = Org([OURS])
        no_rank.rank = None
        two_active = Org([OURS])
        # Named in the GET and in its row, so that only the other active version is wrong with this procedure.
        two_active.other_versions = [{"Id": "v2", "ApiName": "V2", "Name": "V2", "VersionNumber": 2, "IsActive": True,
                                      "Rank": 2}]
        for org, said in ((nested, f"would be refused: Placement target step '{anchor}' not found"),
                          (part, "ExecutePromotions is missing"), (no_rank, "would be refused: .*no Rank"),
                          (two_active, "would be refused: .*the run deactivates only V1, so it would rewrite V2 while "
                                       "active.*Nothing was written")):
            for cls in (mod.CheckDefaultPricingProcedure, mod.CreatePromotionsTransactionLibrary,
                        mod.ManagePromotionExecutionStep):
                copy = deepcopy(org)
                with self.assertRaisesRegex(Exception, f"{said}.*This task changed no promotions setup") as caught:
                    self.run_task(copy, cls)
                self.assertNotIn("--target-org", str(caught.exception))
                self.assertEqual(copy.writes, [], cls.__name__)

    def test_any_one_of_the_names_on_a_procedure_without_the_anchor_is_refused(self):
        """No name of this flow on the procedure, one alone included, stands in for the anchor step."""
        for step in promotion_steps():
            org = Org([OURS])
            org.steps = [base_step("Other", 1), dict(step, sequenceNumber=2)]
            for cls in (mod.CheckDefaultPricingProcedure, mod.CreatePromotionsTransactionLibrary,
                        mod.ManagePromotionExecutionStep):
                with self.assertRaisesRegex(Exception, "This task changed no promotions setup"):
                    self.run_task(org, cls)
            self.assertEqual(org.writes, [], step["name"])

    def test_a_complete_step_that_needs_no_save_needs_no_anchor_and_no_version_check(self):
        org = Org([OURS], steps=promotion_steps())
        org.steps, org.rank = org.steps[1:], None
        org.other_versions = [{"Id": "v2", "ApiName": "V2", "VersionNumber": 2, "IsActive": True, "Rank": 2}]
        for cls in (mod.CheckDefaultPricingProcedure, mod.CreatePromotionsTransactionLibrary,
                    mod.ManagePromotionExecutionStep):
            self.run_task(org, cls)
        self.assertEqual(org.writes, [])

    def test_a_procedure_that_does_not_resolve_a_name_the_step_uses_is_refused_before_any_write(self):
        for cls in (mod.CheckDefaultPricingProcedure, mod.CreatePromotionsTransactionLibrary, mod.ManagePromotionExecutionStep):
            org = Org([] if cls is mod.CreatePromotionsTransactionLibrary else [OURS], default_procedure="Mine",
                      procedures={"Mine": ["My_Procedure"]}, tags=("IsContracted", "NetUnitPrice"))
            self.refused(org, cls, "My_Procedure does not resolve ItemNetTotalPrice, ItemPricingSource, LineItemQuantity, "
                                   "which the Promotion Execution step.*This task changed no promotions setup")
        # A version variable of that name resolves it as well as a step that uses it.
        org = Org([OURS], tags=("IsContracted", "NetUnitPrice"),
                  variables=("ItemNetTotalPrice", "ItemPricingSource", "LineItemQuantity"))
        self.run_task(org, mod.ManagePromotionExecutionStep)
        self.assertTrue(org.active)

    def test_the_names_asked_for_are_the_ones_the_overlay_uses(self):
        self.assertEqual(set().union(*(mod.step_references(s) for s in OVERLAY["addSteps"])), set(SHIPPED_TAGS))

    def test_an_org_with_no_default_procedure_goes_on_with_a_warning_on_the_shipped_one(self):
        """A refused save leaves that, and putting the step back is the repair."""
        for cls, options in ((mod.CheckDefaultPricingProcedure, {}), (mod.ManagePromotionExecutionStep, {"operation": "remove"}),
                             (mod.ManagePromotionExecutionStep, {})):
            org = Org([OURS], default_procedure="", procedures={})
            t = self.run_task(org, cls, **options)
            self.assertEqual(org.asked, SHIPPED)
            warning = t.logger.warning.call_args_list[0].args
            self.assertIn("No default pricing procedure is selected", warning[0])
            self.assertIn("does not select one; quotes do not price until one is. Select %s there once it has the Promotion "
                          "Execution step, or after Promotions for Transactions is off: while it is on, the page refuses a "
                          "procedure without the step.", warning[0])
            self.assertEqual(warning[1], SHIPPED_LABEL)

    def test_the_tasks_take_no_procedure_option(self):
        for cls in (mod.CheckDefaultPricingProcedure, mod.CreatePromotionsTransactionLibrary, mod.ManagePromotionExecutionStep,
                    mod.SetDefaultPromotionsLibrary):
            self.assertNotIn("expression_set_api_name", cls.task_options)

    def test_the_page_is_read_or_the_run_stops(self):
        """The suite's file is the answer; a failed suite, or one that wrote no file, never passes for a blank page."""
        for code, text, want in ((0, " Mine \n", "Mine"), (0, "", ""), (1, "Mine", None), (0, None, None)):
            for_org = SimpleNamespace(username="u", name="scratch-u", scratch=True)
            with tempfile.TemporaryDirectory() as tmp:
                def robot(cmd, **_):
                    self.assertTrue((REPO / mod.DEFAULT_SUITE).is_file())
                    self.assertIn("ORG_ALIAS:u", cmd)
                    self.assertIn("SCRATCH_ORG:scratch-u", cmd)
                    if text is not None:
                        (Path(cmd[cmd.index("--outputdir") + 1]) / "default-pricing-procedure.txt").write_text(text)
                    return SimpleNamespace(returncode=code)

                with mock.patch.object(mod.subprocess, "run", robot):
                    if want is None:
                        with self.assertRaisesRegex(Exception, "could not be read.*This task changed no promotions setup"):
                            mod.read_default_pricing_procedure(for_org, tmp)
                    else:
                        self.assertEqual(mod.read_default_pricing_procedure(for_org, tmp), want)

    # --- refusals: another setup --------------------------------------------------------------------
    def test_another_default_library_on_the_org_is_refused_by_every_task(self):
        for cls in (mod.CreatePromotionsTransactionLibrary, mod.ManagePromotionExecutionStep, mod.SetDefaultPromotionsLibrary):
            self.refused(Org(["Theirs", OURS], default="Theirs", steps=promotion_steps()), cls, "library is Theirs")

    def test_another_default_library_says_to_take_the_step_out_of_every_procedure_first(self):
        """Taken out of the selected procedure only, the step can stay in another, which keeps discounting after the
        switch-off: the message names every procedure that carries it, then the switch-off."""
        for cls in (mod.CreatePromotionsTransactionLibrary, mod.ManagePromotionExecutionStep, mod.SetDefaultPromotionsLibrary):
            self.refused(Org(["Theirs", OURS], default="Theirs", steps=promotion_steps()), cls,
                         f"take its Promotion Execution step out of every procedure that carries it, not only {SHIPPED} "
                         r"\(skills/promotions/references/post-spin-runbook.md#switch-promotions-off\); then switch "
                         "Promotions for Transactions off on the Revenue Settings page")

    def test_a_step_that_names_another_library_is_refused_by_every_task(self):
        for cls in (mod.CreatePromotionsTransactionLibrary, mod.ManagePromotionExecutionStep, mod.SetDefaultPromotionsLibrary):
            self.refused(Org([OURS], steps=promotion_steps("Theirs")), cls, "ExecutePromotions names Theirs")

    def test_a_step_that_names_ours_twice_is_not_refused_as_another_library(self):
        steps = promotion_steps()
        params = steps[2]["customElement"]["parameters"]
        params.append(dict(params[0]))
        self.run_task(Org([OURS], steps=steps), mod.SetDefaultPromotionsLibrary)

    def test_a_create_that_returns_no_id_stops_before_the_strategy_write(self):
        t = mod.CreatePromotionsTransactionLibrary.__new__(mod.CreatePromotionsTransactionLibrary)
        t.logger = mock.Mock()
        t._query = mock.Mock(return_value=[{"DeveloperName": "ctx"}])
        t._api = mock.Mock()
        t._check = mock.Mock(return_value={})
        with self.assertRaisesRegex(Exception, "returned no id"):
            t._create()

    def test_a_step_that_names_ours_and_another_library_is_refused_by_every_task(self):
        steps = promotion_steps()
        params = steps[2]["customElement"]["parameters"]
        params.append({**params[0], "value": "Theirs"})
        for cls in (mod.CreatePromotionsTransactionLibrary, mod.ManagePromotionExecutionStep, mod.SetDefaultPromotionsLibrary):
            self.refused(Org([OURS], steps=deepcopy(steps)), cls, f"ExecutePromotions names {OURS}, Theirs")

    # --- the library --------------------------------------------------------------------------------
    def test_nothing_is_set_up_while_promotions_are_switched_off(self):
        """After a switch-off the library is still complete, so the check must come before its reuse: with the step
        back, prices would keep a discount while promotions are hidden."""
        for cls in (mod.CreatePromotionsTransactionLibrary, mod.ManagePromotionExecutionStep, mod.SetDefaultPromotionsLibrary):
            for switch in ("false", ""):
                for steps in ((), promotion_steps()):
                    self.refused(Org([CART, OURS], steps=steps, transactions=switch), cls, "is off")
        self.refused(Org(transactions="false"), mod.CreatePromotionsTransactionLibrary, "is off")

    def test_remove_works_while_promotions_are_switched_off(self):
        org = Org([OURS], steps=promotion_steps(), transactions="false")
        self.run_task(org, mod.ManagePromotionExecutionStep, operation="remove")
        self.assertEqual([s["name"] for s in org.steps], ["Applybundlebasedadjustments"])

    def test_a_missing_context_or_procedure_is_refused_before_any_write(self):
        self.refused(Org(context=False), mod.CreatePromotionsTransactionLibrary, "RLM_SalesTransactionContext is missing")
        self.refused(Org(procedure=False), mod.CreatePromotionsTransactionLibrary, "not found in org")

    def test_a_draft_library_is_finished_and_an_active_incomplete_one_is_refused(self):
        org = Org()
        org.add_library(OURS, status="Draft", complete=False)
        self.run_task(org, mod.CreatePromotionsTransactionLibrary)
        self.assertEqual(sorted(org.maps[OURS]), sorted(m for m, _ in mod.TRANSACTION_TAG_MAPPINGS))
        org = Org()
        org.add_library(OURS, complete=False)
        self.refused(org, mod.CreatePromotionsTransactionLibrary, "without every tag mapping")
        org.versions[f"id-{OURS}"] = []
        self.refused(org, mod.CreatePromotionsTransactionLibrary, "no version")

    def test_our_name_on_another_context_is_refused(self):
        org = Org()
        org.add_library(OURS, context="Other")
        self.refused(org, mod.CreatePromotionsTransactionLibrary, f"Rule library {OURS} is on Other, not on {mod.TRANSACTION_CONTEXT}.*{OTHER_CONTEXT_ADVICE}")

    # --- the step -----------------------------------------------------------------------------------
    def test_the_step_needs_its_library(self):
        self.refused(Org(), mod.ManagePromotionExecutionStep, "not on this org")
        org = Org()
        org.add_library(OURS, status="Draft")
        self.refused(org, mod.ManagePromotionExecutionStep, "not complete")

    def test_an_inactive_procedure_is_saved_and_activated(self):
        for steps in ((), promotion_steps()):
            org = Org([OURS], steps=steps, active=False)
            self.run_task(org, mod.ManagePromotionExecutionStep)
            self.assertTrue(org.active)
            self.assertEqual([w[0] for w in org.writes], ["OVERLAY"])

    def test_a_step_that_is_there_is_saved_without_its_placement(self):
        """A person may have put another step in between; the overlay task would fail that after its write."""
        org = Org([OURS], steps=promotion_steps(), saved=BEFORE)
        self.run_task(org, mod.ManagePromotionExecutionStep)
        self.assertFalse([s for s in org.writes[0][2]["addSteps"] if "placement" in s])

    def test_a_part_of_the_step_or_a_changed_one_is_refused(self):
        self.refused(Org([OURS], steps=promotion_steps()[:2]), mod.ManagePromotionExecutionStep, "ExecutePromotions is missing")
        steps = promotion_steps()
        steps[1]["advancedCondition"]["conditionLogic"] = "1 AND 2 AND 3"
        self.refused(Org([OURS], steps=steps), mod.ManagePromotionExecutionStep, "differs.*remove_promotion_execution_step")

    def test_the_tso_flag_gives_one_warning_and_stops_nothing(self):
        for steps in ((), promotion_steps()):  # added, and already there
            for tso in (True, False):
                t = self.run_task(Org([OURS], steps=steps), mod.ManagePromotionExecutionStep, tso=tso)
                self.assertEqual([c.args for c in t.logger.warning.call_args_list], [(mod.TSO_WARNING,)] if tso else [])
        self.assertFalse(any(t.logger.warning.called for t in self.flow(Org(), tso=True) if not isinstance(t, mod.ManagePromotionExecutionStep)))

    def test_a_write_that_did_not_hold_fails(self):
        org = Org([OURS])
        with mock.patch.object(mod.ManagePromotionExecutionStep, "_save", lambda *_: None):
            with self.assertRaisesRegex(Exception, "not active with the promotions step"):
                self.run_task(org, mod.ManagePromotionExecutionStep)
            org.steps += promotion_steps()
            with self.assertRaisesRegex(Exception, "still has"):
                self.run_task(org, mod.ManagePromotionExecutionStep, operation="remove")

    def test_an_unknown_operation_is_refused(self):
        self.refused(Org(), mod.ManagePromotionExecutionStep, "add or remove", operation="delete")

    # --- remove -------------------------------------------------------------------------------------
    def test_remove_takes_out_what_is_there_whichever_library_it_names(self):
        for steps in (promotion_steps(), promotion_steps("Theirs"), promotion_steps()[:1]):
            org = Org(["Theirs"], default="Theirs", steps=steps)
            self.run_task(org, mod.ManagePromotionExecutionStep, operation="remove")
            self.assertEqual([s["name"] for s in org.steps], ["Applybundlebasedadjustments"])
            self.assertEqual([w[0] for w in org.writes], ["OVERLAY"])

    def test_remove_with_nothing_there_writes_nothing_or_only_activates(self):
        org = Org()
        self.run_task(org, mod.ManagePromotionExecutionStep, operation="remove")
        self.assertEqual(org.writes, [])
        org = Org(active=False)
        self.run_task(org, mod.ManagePromotionExecutionStep, operation="remove")
        self.assertEqual((org.writes, org.active), ([("ACTIVATE",)], True))

    def test_a_step_with_a_name_of_ours_that_is_another_element_is_refused_both_ways(self):
        """A pricing action renamed to the step's name is not this flow's step: setup and removal stop before a write."""
        anchor = OVERLAY["addSteps"][0]["placement"]["afterStep"]
        # Each of this flow's steps with only its step type changed: its name, action and parent are this flow's.
        same_but_step_type = [{**{k: step[k] for k in ("name", "actionType", "parentStep") if k in step},
                               "stepType": "OtherStepType", "sequenceNumber": 1} for step in OVERLAY["addSteps"]]
        for foreign in ({"name": "ExecutePromotions", "stepType": "BusinessKnowledgeModel", "actionType": "PriceRevision",
                         "parentStep": anchor, "sequenceNumber": 1},
                        {"name": "ApplyPromotions", "stepType": "BusinessKnowledgeModel", "actionType": "PriceRevision",
                         "sequenceNumber": 2},
                        {"name": STEPS[1], "stepType": "AdvancedListFilter", "parentStep": anchor, "sequenceNumber": 1},
                        *same_but_step_type):
            for cls, options in ((mod.CheckDefaultPricingProcedure, {}), (mod.CreatePromotionsTransactionLibrary, {}),
                                 (mod.ManagePromotionExecutionStep, {}),
                                 (mod.ManagePromotionExecutionStep, {"operation": "remove"})):
                org = Org([OURS], steps=[dict(foreign)])
                self.refused(org, cls, f"step named {foreign['name']} that is not the one this flow writes.*"
                                       "move it out of ApplyPromotions.*This task changed no promotions setup",
                             **options)
                self.assertIn(foreign["name"], [s["name"] for s in org.steps])

    def test_a_removal_names_the_step_when_our_group_was_renamed(self):
        """The group ApplyPromotions renamed: its filter and ExecutePromotions keep their names under another parent.
        The removal names them before the overlay task's own checks, which would refuse only the emptied group."""
        steps = [dict(s, **({"name": "MyPromoGroup"} if s["name"] == "ApplyPromotions" else {}),
                      **({"parentStep": "MyPromoGroup"} if s.get("parentStep") == "ApplyPromotions" else {}))
                 for s in promotion_steps()]
        org = Org([OURS], steps=deepcopy(steps))
        before = deepcopy(org.steps)
        with self.assertRaisesRegex(Exception, "step named .*ExecutePromotions.* that is not the one this flow writes"
                                               ".*This task changed no promotions setup"):
            self.run_task(org, mod.ManagePromotionExecutionStep, real_save=True, operation="remove",
                          cross_check=mock.Mock(side_effect=AssertionError("the overlay task's cross-check ran first")))
        self.assertEqual((org.writes, org.steps), ([], before))

    def test_a_renamed_group_of_another_library_is_named_before_the_library(self):
        """The group renamed and its ExecutePromotions on another library: setup names the steps first, since the
        other-library advice (take the step out with the removal) would only meet the removal's refusal."""
        steps = [dict(s, **({"name": "MyPromoGroup"} if s["name"] == "ApplyPromotions" else {}),
                      **({"parentStep": "MyPromoGroup"} if s.get("parentStep") == "ApplyPromotions" else {}))
                 for s in promotion_steps("Theirs")]
        for cls in (mod.CreatePromotionsTransactionLibrary, mod.ManagePromotionExecutionStep):
            self.refused(Org(["Theirs", OURS], steps=deepcopy(steps)), cls,
                         "step named .*ExecutePromotions.* that is not the one this flow writes")

    def test_a_graph_the_schema_check_refuses_at_the_fresh_read_activates_the_unchanged_version_again(self):
        """The schema check of the merged graph runs after the merge and before the PATCH: a step of another name
        under ApplyPromotions at the removal's fresh read (GET 3) is left under a group the merge takes out, and the
        check refuses it. No PATCH was sent, so the version the run switched off is activated again."""
        org = Org([OURS], steps=promotion_steps())
        org.on_read = {3: extra_child}
        with self.assertRaises(Exception) as caught:
            self.run_task(org, mod.ManagePromotionExecutionStep, real_save=True, real_engine=True, real_validator=True,
                          operation="remove")
        said = str(caught.exception)
        self.assertIn("The procedure is active again, unchanged: no change to its steps was sent", said)
        self.assertNotIn("activate_expression_set.py", said)
        self.assertNotIn(("PATCH",), org.writes)
        self.assertEqual(org.writes, [("PLAN OFF",), ("DEACTIVATE",), ("DEACTIVATE",), ("PLAN ON", "PPV1"),
                                      ("ACTIVATE",)])
        self.assertTrue(org.active)
        org = Org([OURS], steps=promotion_steps())  # the same run on the real check with no change takes the step out
        self.run_task(org, mod.ManagePromotionExecutionStep, real_save=True, real_engine=True, real_validator=True,
                      operation="remove")
        self.assertIn(("PATCH",), org.writes)
        self.assertEqual([s["name"] for s in org.steps], ["Applybundlebasedadjustments"])
        org = Org([OURS], steps=promotion_steps())  # a failure once the PATCH was tried: the version stays off
        with self.assertRaisesRegex(Exception, "PATCH refused") as caught:
            self.run_task(org, mod.ManagePromotionExecutionStep, real_save=True, real_engine=True, real_validator=True,
                          operation="remove", patch_error="PATCH refused")
        self.assertNotIn("is active again, unchanged", str(caught.exception))
        self.assertNotIn(("ACTIVATE",), org.writes)
        self.assertFalse(org.active)

    def test_a_failed_recovery_of_a_version_inactive_before_the_run_gives_the_plan_check(self):
        """The version is off before the run and a procedure plan on. The schema check refuses at the removal's fresh
        read, the forced switch-off fails, so the engine takes the plan off. The message gives the plan check and
        claims no state of the version."""
        org = Org([OURS], steps=promotion_steps(), active=False)
        org.on_read = {3: extra_child}
        with self.assertRaises(Exception) as caught:
            self.run_task(org, mod.ManagePromotionExecutionStep, real_save=True, real_engine=True, real_validator=True,
                          operation="remove", off_error="switch-off refused")
        said = str(caught.exception)
        self.assertEqual(org.writes, [("PLAN OFF",)])
        self.assertRegex(said, r"^The recovery after this refusal failed as well \(TaskOptionsError\)\. ")
        self.assertIn(PLAN_CHECK, said)
        for claim in ("inactive before this run and", "is inactive", "stays inactive", "is active", "unchanged"):
            self.assertNotIn(claim, said)

    def test_an_unconfirmed_switch_off_is_not_reported_as_inactive(self):
        """The forced switch-off after the refusal fails, so the version's state is not read back: the
        message says the state is not confirmed, whatever the state before the run, and never that it is inactive."""
        for active in (True, False):
            org = Org([OURS], steps=promotion_steps(), active=active)
            org.on_read = {3: extra_child}
            with self.assertRaises(Exception) as caught:
                self.run_task(org, mod.ManagePromotionExecutionStep, real_save=True, real_engine=True,
                              real_validator=True, operation="remove", off_error="switch-off refused")
            said = str(caught.exception)
            self.assertIn("is not confirmed: check both", said, active)
            for claim in ("is inactive", "stays inactive", "is active", "unchanged"):
                self.assertNotIn(claim, said, active)
            self.assertIn(PLAN_CHECK, said, active)

    def test_a_step_that_turns_into_another_element_on_a_later_read_is_not_removed(self):
        """The removal's first read finds this flow's step. On the save's preflight read (GET 2), or on its fresh read
        after the switch-off (GET 3), ExecutePromotions is a price revision of the same name, step type and parent.
        The merge the save builds its definition with refuses it on that read: no PATCH."""
        def to_revision(steps):
            next(s for s in steps if s["name"] == "ExecutePromotions")["actionType"] = "PriceRevision"

        for read, writes, said in ((2, [], "This task changed no promotions setup"),
                                   (3, [("DEACTIVATE",), ("ACTIVATE",)],
                                    "move it out of ApplyPromotions.*The procedure is active again, unchanged")):
            org = Org([OURS], steps=promotion_steps())
            org.on_read = {read: to_revision}
            with self.assertRaisesRegex(Exception, "step named ExecutePromotions that is not the one this flow writes.*"
                                                   + said):
                self.run_task(org, mod.ManagePromotionExecutionStep, real_save=True, operation="remove")
            self.assertEqual(org.writes, writes, read)
            self.assertIn("ExecutePromotions", [s["name"] for s in org.steps])
        org = Org([OURS], steps=promotion_steps())  # the same cycle with no change takes the step out
        self.run_task(org, mod.ManagePromotionExecutionStep, real_save=True, operation="remove")
        self.assertEqual(org.writes, [("DEACTIVATE",), ("PATCH",)])
        self.assertEqual([s["name"] for s in org.steps], ["Applybundlebasedadjustments"])

    def test_the_default_is_not_set_while_a_name_of_ours_is_another_element(self):
        """Step 10 on its own: the procedure runs promotions from this flow's library under other names, and a price
        revision carries one of this flow's names. It is refused before the settings deploy."""
        renamed = {name: "My" + name for name in STEPS}
        ours = [dict(s, name=renamed[s["name"]], **({"parentStep": renamed[s["parentStep"]]} if s.get("parentStep") else {}))
                for s in promotion_steps()]
        for name in STEPS:
            revision = {"name": name, "stepType": "BusinessKnowledgeModel", "actionType": "PriceRevision",
                        "sequenceNumber": 9}
            org = Org([OURS], steps=deepcopy(ours) + [revision])
            self.refused(org, mod.SetDefaultPromotionsLibrary,
                         f"step named {name} that is not the one this flow writes.*This task changed no promotions setup")
        org = Org([OURS], steps=deepcopy(ours))  # without it, it is set
        self.run_task(org, mod.SetDefaultPromotionsLibrary)
        self.assertEqual(org.settings.get(FIELD), OURS)
        self.assertEqual([w[0] for w in org.writes], ["DEPLOY"])

    def test_a_removal_that_takes_out_another_step_fails_its_read_back(self):
        org = Org([OURS], steps=promotion_steps())
        real = org.steps

        def save(task, overlay):
            org.steps = [s for s in real if s["name"] not in STEPS and s["name"] != "Applybundlebasedadjustments"]

        with mock.patch.object(mod.ManagePromotionExecutionStep, "_save", save):
            with self.assertRaisesRegex(Exception, "has lost Applybundlebasedadjustments"):
                self.run_task(org, mod.ManagePromotionExecutionStep, operation="remove")

    def test_remove_leaves_and_names_a_step_of_another_name(self):
        other = dict(promotion_steps()[2], name="Theirs")
        t = self.run_task(Org(steps=[other]), mod.ManagePromotionExecutionStep, operation="remove")
        self.assertIn("Theirs", t.logger.warning.call_args.args)
        self.assertIn("before you switch", t.logger.warning.call_args.args[0])
        self.assertFalse([c for c in t.logger.info.call_args_list if "switch it off" in c.args[0]])

    # --- the default --------------------------------------------------------------------------------
    def test_the_default_needs_the_step_in_an_active_procedure(self):
        self.refused(Org([OURS]), mod.SetDefaultPromotionsLibrary, "Run add_promotion_execution_step first")
        self.refused(Org([OURS], steps=promotion_steps(), active=False), mod.SetDefaultPromotionsLibrary, "is not active")

    def test_another_field_that_changed_with_the_default_fails(self):
        org = Org([OURS], steps=promotion_steps())
        deploy = org.deploy_field

        def loses_a_field(*args):
            deploy(*args)
            org.settings.pop("enableGuidedSelling")

        org.deploy_field = loses_a_field
        with self.assertRaisesRegex(Exception, "enableGuidedSelling is empty, expected true"):
            self.run_task(org, mod.SetDefaultPromotionsLibrary)

    # --- the shipped overlay ------------------------------------------------------------------------
    def test_the_overlay_names_the_flows_library_and_the_procedure(self):
        self.assertEqual([mod.step_library(s) for s in OVERLAY["addSteps"] if s.get("actionType") == mod.STEP_ACTION], [OURS])
        self.assertEqual(OVERLAY["expressionSetApiName"], SHIPPED)
        self.assertNotIn("versionApiName", OVERLAY)
        self.assertEqual(STEPS[0], OVERLAY["addSteps"][1]["parentStep"])


if __name__ == "__main__":
    import pytest

    sys.exit(pytest.main(["-q", __file__]))
