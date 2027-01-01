#!/usr/bin/env python3
"""Offline checks for tasks/rlm_promotions.ManagePromotions (definition, payload, apply/revert flow).

    python tests/test_promotions_task.py

No org: the HTTP layer is replaced by a recorder. Behaviour against a real org is verified live.
"""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock
from xml.etree import ElementTree as ET

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

import tasks  # noqa: E402

# The first CumulusCI import empties the path of the `tasks` package, and this module needs two others that import
# CumulusCI. cci puts the path back when it loads the project; do the same here.
try:
    import cumulusci.core.config.project_config  # noqa: E402,F401
except ImportError:
    pass
tasks.__path__ = [str(REPO / "tasks")]
from tasks import rlm_promotions as mod  # noqa: E402


def promotion_step(library):
    """A Promotion Execution step as the org returns it."""
    return {"name": "ExecutePromotions", "actionType": mod.STEP_ACTION,
            "customElement": {"parameters": [{"name": "RuleLibrary", "value": library}]}}

DEFN = {"name": "P", "promotionCode": "C", "productCode": "PC", "sellingModel": "SM",
        "discountType": "AmountOff", "discountValue": 5, "deactivateOnApply": ["Old"]}


def resp(body=None, status=200):
    return SimpleNamespace(status_code=status, text=json.dumps(body) if body is not None else "",
                           json=lambda: body)


class DefinitionTests(unittest.TestCase):
    def load(self, data):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "d.json"
            p.write_text(json.dumps(data))
            return mod.load_definition(str(p))

    def test_valid(self):
        self.assertEqual(self.load(DEFN)["name"], "P")

    def test_missing_and_bad_values_refused(self):
        with self.assertRaises(ValueError):
            self.load({k: v for k, v in DEFN.items() if k != "productCode"})
        with self.assertRaises(ValueError):
            self.load(dict(DEFN, discountType="Free"))
        with self.assertRaises(ValueError):
            self.load(dict(DEFN, discountValue=0))

    def test_deactivate_list_and_shape_validated(self):
        with self.assertRaisesRegex(ValueError, "list of non-empty"):
            self.load(dict(DEFN, deactivateOnApply="Old"))
        with self.assertRaisesRegex(ValueError, "list of non-empty"):
            self.load(dict(DEFN, deactivateOnApply=["Old", " "]))
        with self.assertRaisesRegex(ValueError, "JSON object"):
            self.load([1, 2])
        with self.assertRaisesRegex(ValueError, "positive number"):
            self.load(dict(DEFN, discountValue=True))

    def test_other_fields_validated(self):
        for bad, msg in [(dict(DEFN, deactivateOnApply=["P"]), "own name"),
                         (dict(DEFN, deactivateOnApply=["p"]), "own name"),
                         (dict(DEFN, priorityNumber="x"), "priorityNumber"),
                         (dict(DEFN, priorityNumber=1.5), "priorityNumber"),
                         (dict(DEFN, discountType="PercentageOff", discountValue=101), "at most 100"),
                         (dict(DEFN, startDateTime="soon"), "ISO-8601"),
                         (dict(DEFN, currencyIsoCode="usd"), "currencyIsoCode")]:
            with self.assertRaisesRegex(ValueError, msg):
                self.load(bad)
        self.load(dict(DEFN, discountType="PercentageOff", discountValue=100, currencyIsoCode="USD",
                       startDateTime="2026-01-01T00:00:00.000Z", priorityNumber=2))

    def test_example_file_has_required_keys(self):
        data = json.loads((REPO / "skills/promotions/assets/promotion.example.json").read_text())
        self.assertTrue(all(k in data for k in mod.REQUIRED_KEYS))

    def test_payload(self):
        body = mod.build_payload(DEFN, {"id": "p1", "name": "Prod", "code": "PC"},
                                 {"id": "m1", "name": "SM"}, {"id": "l1", "name": "Lib"})
        rule = body["rules"][0]
        self.assertEqual(rule["templateName"], "GetRewardsBasedOnSellingModel")
        reward = rule["rewardConfiguration"][0]["rewardDetailsList"][0]
        self.assertEqual((reward["discountType"], reward["discountValue"]), ("AmountOff", 5))
        self.assertEqual(body["promotionDetails"]["ruleLibrary"]["id"], "l1")
        self.assertEqual(body["promotionDetails"]["promotionEligibility"]["eligibleCoupons"][0]["couponCode"], "C")

    def test_automatic_promotion_carries_no_coupon(self):
        # The create API answers "You can't assign a coupon to an automatic promotion".
        body = mod.build_payload(dict(DEFN, isAutomatic=True), {"id": "p1", "name": "Prod", "code": "PC"},
                                 {"id": "m1", "name": "SM"}, {"id": "l1", "name": "Lib"})
        self.assertTrue(body["promotionDetails"]["isAutomatic"])
        self.assertNotIn("promotionCode", body["promotionDetails"])
        self.assertNotIn("eligibleCoupons", body["promotionDetails"]["promotionEligibility"])


class FlowTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = str(Path(self.tmp.name) / "d.json")
        Path(self.path).write_text(json.dumps(DEFN))
        self.state = Path(self.path + ".00Dorg.state.json")
        sleep = mock.patch.object(mod.time, "sleep")
        sleep.start()
        self.addCleanup(sleep.stop)

    def tearDown(self):
        self.tmp.cleanup()

    def task(self, promos, applied=None, libs=None, absent=(), refresh=None, org_id="00Dorg", quote_flag="no field",
             default="", held=None, steps=("Lib",), place=None, calc="CompletedWithPricing", left=(),
             line_rewards="FirstEligiblePromotion", version=None, stuck=(), unread=(), procedure=mod.DEFAULT_PROCEDURE,
             **options):
        t = mod.ManagePromotions.__new__(mod.ManagePromotions)
        t.options = dict(definition=self.path, **options)
        t.logger = mock.Mock()
        t.calls, t.queries = [], []
        t.org_config = SimpleNamespace(username="u", org_id=org_id)
        t.project_config = SimpleNamespace(project__package__api_version="68.0")
        t._default_library = mock.Mock(side_effect=default if isinstance(default, Exception) else [default])
        t._pricing_procedure = mock.Mock(return_value=procedure)  # the browser read; ProcedureTests covers it
        t._procedure = mock.Mock(return_value=({"IsActive": True} if version is None else version,
                                               [promotion_step(s) for s in steps]))
        libs = [{"Id": "l1", "ApiName": "Lib", "Name": "Lib"}] if libs is None else libs

        def api(method, path, **kw):
            t.calls.append((method, path, kw.get("json")))
            if path.endswith("/Quote/describe"):
                return resp({"fields": [] if quote_flag == "no field" else
                             [{"name": "IsRevenueRecommendationEnabled"}]})
            if path.endswith("/describe"):
                return resp({}, 404 if any(path.split("/")[-2] == a for a in absent) else 200)
            if path == "/query/":
                q = kw["params"]["q"]
                t.queries.append(q)
                if "SELECT CalculationStatus FROM Quote" in q:
                    return resp({"records": [{"CalculationStatus": calc}]})
                if "FROM QuoteLinePriceAdjustment" in q:
                    return resp({"records": list(left)})
                if "FROM Quote WHERE" in q:
                    return resp({"records": [] if quote_flag == "missing" else
                                 [{"Id": "q1", "IsRevenueRecommendationEnabled": quote_flag is True}]})
                if "FROM RuleLibraryVersion" in q:
                    return resp({"records": [{"Id": "v", "VersionNumber": 1, "Status": "Active"}]})
                if "FROM RuleLibrary" in q:
                    return resp({"records": libs})
                if "FROM Product2" in q:
                    return resp({"records": [{"Id": "p1", "Name": "Prod", "ProductCode": "PC"}]})
                if "FROM ProductSellingModel" in q:
                    return resp({"records": [{"Id": "m1", "Name": "SM"}]})
                if "SELECT RuleLibraryId" in q:
                    return resp({"records": [{"RuleLibraryId": held, "RuleLibrary": {"Name": "Old library"}}]})
                if "FROM PromotionExecutionEvalGrp" in q:
                    return resp({"records": [{"EvaluationMethod": line_rewards}]})
                if "FROM Promotion WHERE Id = '" in q:
                    pid = q.split("Id = '")[1].split("'")[0]
                    return resp({"records": [dict(r) for r in promos if r["Id"] == pid and pid not in unread]})
                if "FROM Promotion " in q:
                    name = q.split("Name = '")[1].split("'")[0]
                    return resp({"records": [dict(r) for r in promos if r["Name"] == name]})
                if "FROM QuoteLineItem " in q:
                    return resp({"records": [{"Id": "li1"}]})
                if "FROM QuoteLineItemRecommendation" in q:
                    return resp({"records": applied or []})
            if method == "GET" and "context-tag-mappings" in path:
                return resp({"ruleLibraryTagMappings": [{"mappingName": m} for m in mod.REQUIRED_MAPPINGS]})
            if method == "POST" and path.endswith("/promotions"):
                promos.append({"Id": "new1", "Name": "P", "IsActive": False})
                return resp({"promotionDetails": {"id": "new1"}})
            if method == "PATCH":
                pid = path.rsplit("/", 1)[1]
                for r in promos:
                    if r["Id"] == pid and pid not in stuck:  # a stuck record answers 204 and keeps its value
                        r["IsActive"] = kw["json"]["IsActive"]
                return resp(None, 204)
            if path.endswith("refreshQuoteRecommendations"):
                return resp(refresh or [{"isSuccess": True, "outputValues": {"refreshStatus": "SUCCESS"}}])
            if (method, path) == ("POST", "/connect/rev/sales-transaction/actions/place"):
                return place if hasattr(place, "status_code") else resp(None) if place == "empty" else resp(place or {"isSuccess": True})
            raise AssertionError((method, path))

        t._api = api
        return t

    REFRESH, PLACE = "/actions/standard/refreshQuoteRecommendations", "/connect/rev/sales-transaction/actions/place"

    def applied_then_reverted(self, **revert):
        """Apply on q1 (deactivating Old), then revert on q1; returns (promotions, the revert task)."""
        promos = [{"Id": "old1", "Name": "Old", "IsActive": True}]
        applied = [{"QuoteLineItemId": "li1", "RecommendedPromotionId": "new1", "Reasoning": "r"}]
        self.task(promos, applied, operation="apply", quote_id="q1")._run_task()
        t = self.task(promos, operation="revert", quote_id="q1", **revert)
        t._run_task()
        return promos, t

    def test_apply_with_a_quote_refuses_a_stacked_line_rewards_group_before_any_write(self):
        t = self.task([], operation="apply", quote_id="q1", line_rewards="Stacked")
        with self.assertRaisesRegex(mod.CommandException, "Line Rewards group of rule library Lib is Stacked"):
            t._run_task()
        self.assertEqual(self.writes(t), [])

    def test_apply_without_a_quote_does_not_read_the_line_rewards_group(self):
        t = self.task([], operation="apply", line_rewards="Stacked")
        t._run_task()
        self.assertFalse([q for q in t.queries if "PromotionExecutionEvalGrp" in q])
        self.assertFalse(t._pricing_procedure.called)  # nor the pricing procedure, in a browser

    def test_with_a_quote_the_messages_name_the_procedure_pricing_uses(self):
        for steps, said in (((), "My_Procedure has no Promotion Execution step"),
                            (("Lib", "Other"), "Promotion Execution steps of My_Procedure name"),
                            (("Gone",), "step of My_Procedure names rule library Gone")):
            t = self.task([], operation="apply", quote_id="q1", steps=steps, procedure="My_Procedure")
            with self.assertRaisesRegex(mod.CommandException, said):
                t._run_task()
            self.assertEqual(self.writes(t), [])
        t = self.task([], operation="apply", quote_id="q1", procedure="My_Procedure", version={"IsActive": False})
        with self.assertRaisesRegex(mod.CommandException, "My_Procedure has no active version in effect"):
            t._run_task()

    def test_apply_with_a_quote_and_no_pricing_procedure_says_nothing_was_changed(self):
        t = self.task([], operation="apply", quote_id="q1")
        t._procedure = mock.Mock(side_effect=mod.TaskOptionsError(
            "ExpressionSet for 'RLM_DefaultPricingProcedure' not found in org."))
        with self.assertRaisesRegex(mod.CommandException, "not found in org. .*Nothing was changed"):
            t._run_task()
        self.assertEqual(self.writes(t), [])

    def test_apply_with_a_quote_and_a_named_library_does_not_read_the_line_rewards_group(self):
        Path(self.path).write_text(json.dumps(dict(DEFN, ruleLibraryName="Lib")))
        applied = [{"QuoteLineItemId": "li1", "RecommendedPromotionId": "new1", "Reasoning": "r"}]
        t = self.task([], applied, operation="apply", quote_id="q1", line_rewards="Stacked")
        t._run_task()
        self.assertFalse([q for q in t.queries if "PromotionExecutionEvalGrp" in q])

    def test_revert_refresh_of_a_deleted_promotion_does_not_reprice(self):
        t = self.task([])
        t._refresh_and_reprice("q1", None)
        self.assertTrue([c for c in t.calls if c[1] == self.REFRESH])
        self.assertFalse([c for c in t.calls if c[1] == self.PLACE])

    def test_apply_with_a_quote_keeps_a_failed_procedure_read_as_it_is(self):
        t = self.task([], operation="apply", quote_id="q1")
        t._procedure = mock.Mock(side_effect=mod.TaskOptionsError("SOQL query failed (401): expired"))
        with self.assertRaises(mod.TaskOptionsError) as caught:
            t._run_task()
        self.assertEqual(str(caught.exception), "SOQL query failed (401): expired")
        self.assertEqual(self.writes(t), [])

    @staticmethod
    def posts(t):
        return [c for c in t.calls if c[0] == "POST" and c[1].endswith("/promotions")]

    @staticmethod
    def writes(t):
        return [c for c in t.calls if c[0] in ("POST", "PATCH")]

    def saved(self):
        return json.loads(self.state.read_text())

    @staticmethod
    def active(promos):
        return {r["Name"]: r["IsActive"] for r in promos}

    def test_apply_is_idempotent_and_records_state(self):
        promos = [{"Id": "old1", "Name": "Old", "IsActive": True}]
        applied = [{"QuoteLineItemId": "li1", "RecommendedPromotionId": "new1", "Reasoning": "r"}]
        t = self.task(promos, applied, operation="apply", quote_id="q1")
        t._run_task()
        body = self.posts(t)[0][2]
        self.assertEqual(body["promotionDetails"]["name"], "P")
        self.assertEqual(body["rules"][0]["templateName"], "GetRewardsBasedOnSellingModel")
        self.assertEqual(self.active(promos), {"Old": False, "P": True})
        self.assertEqual(self.saved(), {"promotion": "P", "deactivated": ["Old"], "activated": True})
        t2 = self.task(promos, applied, operation="apply", quote_id="q1")
        t2._run_task()
        self.assertEqual([c for c in t2.calls if c[0] in ("POST", "PATCH") and "refresh" not in c[1]], [])
        self.assertEqual(self.saved()["deactivated"], ["Old"])
        self.assertTrue(self.saved()["activated"])

    def test_apply_fails_when_nothing_applied(self):
        with self.assertRaisesRegex(Exception, "no Applied recommendation names it"):
            self.task([], [], operation="apply", quote_id="q1")._run_task()

    def test_revert_reactivates_only_what_apply_deactivated(self):
        promos = [{"Id": "old1", "Name": "Old", "IsActive": True},
                  {"Id": "oth1", "Name": "Other", "IsActive": False}]
        Path(self.path).write_text(json.dumps(dict(DEFN, deactivateOnApply=["Old", "Other"])))
        applied = [{"QuoteLineItemId": "li1", "RecommendedPromotionId": "new1", "Reasoning": "r"}]
        self.task(promos, applied, operation="apply", quote_id="q1")._run_task()
        self.assertEqual(self.saved()["deactivated"], ["Old"])
        self.task(promos, operation="revert")._run_task()
        self.assertEqual(self.active(promos), {"Old": True, "Other": False, "P": False})

    def test_revert_leaves_a_promotion_that_was_active_before_apply(self):
        promos = [{"Id": "new1", "Name": "P", "IsActive": True}]
        self.task(promos, [{"QuoteLineItemId": "l", "RecommendedPromotionId": "new1", "Reasoning": "r"}],
                  operation="apply", quote_id="q1")._run_task()
        self.assertFalse(self.saved()["activated"])
        self.task(promos, operation="revert")._run_task()
        self.assertEqual(self.active(promos), {"P": True})

    def test_revert_with_a_quote_does_not_reprice_while_the_promotion_stays_active(self):
        promos = [{"Id": "new1", "Name": "P", "IsActive": True}]
        applied = [{"QuoteLineItemId": "l", "RecommendedPromotionId": "new1", "Reasoning": "r"}]
        self.task(promos, applied, operation="apply", quote_id="q1")._run_task()
        t = self.task(promos, operation="revert", quote_id="q1", left=[{"Id": "a1", "QuoteLineItemId": "l"}])
        t._run_task()
        self.assertEqual(self.active(promos), {"P": True})
        self.assertNotIn(self.PLACE, [c[1] for c in t.calls])
        self.assertIn("stays active; no reprice", " ".join(str(c) for c in t.logger.info.call_args_list))

    def test_second_revert_is_a_no_op(self):
        promos = [{"Id": "old1", "Name": "Old", "IsActive": True}]
        applied = [{"QuoteLineItemId": "li1", "RecommendedPromotionId": "new1", "Reasoning": "r"}]
        self.task(promos, applied, operation="apply", quote_id="q1")._run_task()
        self.task(promos, operation="revert")._run_task()
        self.assertEqual(self.saved(), {"promotion": "P", "deactivated": [], "activated": False})
        t = self.task(promos, operation="revert")
        t._run_task()
        self.assertFalse(self.writes(t))
        self.assertIn("Already reverted", " ".join(str(c) for c in t.logger.info.call_args_list))

    def test_already_reverted_still_refreshes_a_named_quote(self):
        promos = [{"Id": "old1", "Name": "Old", "IsActive": True}]
        applied = [{"QuoteLineItemId": "li1", "RecommendedPromotionId": "new1", "Reasoning": "r"}]
        self.task(promos, applied, operation="apply", quote_id="q1")._run_task()
        self.task(promos, operation="revert")._run_task()
        t = self.task(promos, operation="revert", quote_id="q1")
        t._run_task()
        self.assertEqual([c[1] for c in self.writes(t)], [self.REFRESH, self.PLACE])
        dry = self.task(promos, operation="revert", quote_id="q1", dry_run="true")
        dry._run_task()
        self.assertFalse(self.writes(dry))

    def test_failed_refresh_after_rollback_can_be_rerun(self):
        promos = [{"Id": "old1", "Name": "Old", "IsActive": True}]
        applied = [{"QuoteLineItemId": "li1", "RecommendedPromotionId": "new1", "Reasoning": "r"}]
        self.task(promos, applied, operation="apply", quote_id="q1")._run_task()
        bad = [{"isSuccess": False, "outputValues": {"refreshStatus": "FAILED"}}]
        with self.assertRaisesRegex(Exception, "did not succeed"):
            self.task(promos, refresh=bad, operation="revert", quote_id="q1")._run_task()
        self.assertEqual(self.active(promos), {"Old": True, "P": False})
        t = self.task(promos, operation="revert", quote_id="q1")
        t._run_task()
        self.assertEqual([c[1] for c in self.writes(t)], [self.REFRESH, self.PLACE])

    def test_revert_with_a_quote_reprices_it_with_force_and_reads_the_adjustments_back(self):
        promos, t = self.applied_then_reverted()
        self.assertEqual(self.active(promos), {"Old": True, "P": False})
        self.assertEqual([c[1] for c in self.writes(t)][-2:], [self.REFRESH, self.PLACE])
        self.assertEqual(self.writes(t)[-1][2], {"pricingPref": "Force", "taxPref": "Skip", "graph": {
            "graphId": "revertPromotion", "records": [{"referenceId": "q1", "record": {
                "attributes": {"type": "Quote", "method": "PATCH", "id": "q1"}}}]}})
        left = [q for q in t.queries if "QuoteLinePriceAdjustment" in q]
        self.assertEqual(left, ["SELECT Id, QuoteLineItemId FROM QuoteLinePriceAdjustment WHERE "
                                "QuoteLineItem.QuoteId = 'q1' AND AdjustmentSource = 'Promotion' "
                                "AND PriceAdjustmentCauseId = 'new1'"])
        status = [i for i, q in enumerate(t.queries) if "CalculationStatus" in q]
        self.assertTrue(status and status[-1] < t.queries.index(left[0]))

    def test_an_adjustment_left_after_the_reprice_fails_the_revert(self):
        with self.assertRaisesRegex(Exception, "still has 1 adjustment.*promotion new1, on line.*li1"):
            self.applied_then_reverted(left=[{"Id": "a1", "QuoteLineItemId": "li1"}])

    def test_a_quote_that_never_finishes_pricing_fails_the_revert_after_the_bound(self):
        with self.assertRaisesRegex(Exception, "did not reach CompletedWithPricing.*last status PriceCalculationFailed"):
            self.applied_then_reverted(calc="PriceCalculationFailed")

    def test_a_refused_reprice_fails_the_revert(self):
        with self.assertRaisesRegex(Exception, "Force reprice of quote q1 failed"):
            self.applied_then_reverted(place={"isSuccess": False, "errorResponse": [{"message": "no"}]})

    def test_an_empty_or_not_successful_place_answer_fails_the_revert(self):
        for place in ("empty", {"result": "ok"}, {"isSuccess": "true"}):
            with self.assertRaisesRegex(Exception, "Force reprice of quote q1 failed"):
                self.applied_then_reverted(place=place)
            self.state.unlink()

    def test_a_failed_place_answer_says_only_its_error_code_and_message(self):
        place = {"isSuccess": False, "secret": "00Dsecret", "errorResponse": [
            {"errorCode": "BAD", "message": "no", "detail": "token-xyz"}]}
        with self.assertRaises(Exception) as caught:
            self.applied_then_reverted(place=place)
        said = str(caught.exception)
        self.assertIn("BAD: no", said)
        self.assertNotIn("00Dsecret", said)
        self.assertNotIn("token-xyz", said)

    def test_an_http_error_list_body_says_only_its_error_code_and_message(self):
        said = mod.place_error([{"errorCode": "INVALID_INPUT", "message": "bad quote", "fields": ["00Dsecret"]}])
        self.assertEqual(said, "INVALID_INPUT: bad quote")
        self.assertEqual(mod.place_error(None), "no error code or message in the answer")

    def test_an_http_error_on_the_reprice_fails_with_its_status_and_no_record_values(self):
        place = resp([{"errorCode": "INVALID_INPUT", "message": "bad quote", "fields": ["00Dsecret"]}], 400)
        with self.assertRaises(Exception) as caught:
            self.applied_then_reverted(place=place)
        self.assertIn("HTTP 400", str(caught.exception))
        self.assertIn("INVALID_INPUT: bad quote", str(caught.exception))
        self.assertNotIn("00Dsecret", str(caught.exception))

    def test_a_place_error_shows_only_string_values_and_cuts_the_message(self):
        said = mod.place_error([{"errorCode": {"x": "00Dsecret"}, "message": "m" * 400},
                                {"errorCode": "E", "message": {"record": "00Dsecret"}}])
        self.assertEqual(said, "no code: " + "m" * 300 + "; E: no message")

    def test_a_place_answer_without_an_error_says_so(self):
        self.assertEqual(mod.place_error({"result": "ok"}), "no error code or message in the answer")
        self.assertEqual(mod.place_error({"errorCode": "X", "message": "m"}), "X: m")

    def test_a_deactivation_that_does_not_read_back_raises_and_keeps_the_record(self):
        promos = [{"Id": "old1", "Name": "Old", "IsActive": True}]
        applied = [{"QuoteLineItemId": "li1", "RecommendedPromotionId": "new1", "Reasoning": "r"}]
        self.task(promos, applied, operation="apply", quote_id="q1")._run_task()
        t = self.task(promos, operation="revert", quote_id="q1", stuck=("new1",))
        with self.assertRaisesRegex(Exception, "'P' .*still reads IsActive=True"):
            t._run_task()
        self.assertEqual(self.saved(), {"promotion": "P", "deactivated": ["Old"], "activated": True})
        self.assertNotIn(self.PLACE, [c[1] for c in t.calls])
        self.assertNotIn("Reverted", " ".join(str(c) for c in t.logger.info.call_args_list))
        self.task(promos, operation="revert", quote_id="q1")._run_task()  # the rerun finishes it
        self.assertEqual(self.active(promos), {"Old": True, "P": False})
        self.assertEqual(self.saved(), {"promotion": "P", "deactivated": [], "activated": False})

    def test_a_reactivation_that_does_not_read_back_raises_and_keeps_the_incumbent(self):
        promos = [{"Id": "old1", "Name": "Old", "IsActive": True}]
        self.task(promos, operation="apply")._run_task()
        t = self.task(promos, operation="revert", stuck=("old1",))
        with self.assertRaisesRegex(Exception, "'Old' .*still reads IsActive=False"):
            t._run_task()
        self.assertEqual(self.saved(), {"promotion": "P", "deactivated": ["Old"], "activated": False})
        self.task(promos, operation="revert")._run_task()
        self.assertEqual(self.active(promos), {"Old": True, "P": False})

    def test_a_switch_off_with_no_row_to_read_back_raises_and_keeps_the_record(self):
        promos = []
        self.task(promos, operation="apply")._run_task()
        with self.assertRaisesRegex(Exception, "'P' .*could not be read back"):
            self.task(promos, operation="revert", unread=("new1",))._run_task()
        self.assertEqual(self.saved(), {"promotion": "P", "deactivated": [], "activated": True})

    def test_a_reactivation_with_no_row_to_read_back_raises_and_keeps_the_incumbent(self):
        promos = [{"Id": "old1", "Name": "Old", "IsActive": True}]
        self.task(promos, operation="apply")._run_task()
        with self.assertRaisesRegex(Exception, "'Old' .*could not be read back"):
            self.task(promos, operation="revert", unread=("old1",))._run_task()
        self.assertEqual(self.saved(), {"promotion": "P", "deactivated": ["Old"], "activated": False})

    def test_a_revert_skips_an_incumbent_that_is_gone_and_drops_it_from_the_record(self):
        promos = [{"Id": "old1", "Name": "Old", "IsActive": True}]
        self.task(promos, operation="apply")._run_task()
        promos[:] = [r for r in promos if r["Id"] != "old1"]
        t = self.task(promos, operation="revert")
        t._run_task()
        self.assertNotIn(("PATCH", "/sobjects/Promotion/old1"), [c[:2] for c in t.calls])
        self.assertEqual(self.saved(), {"promotion": "P", "deactivated": [], "activated": False})

    def test_the_log_names_the_target_org_not_its_username(self):
        t = self.task([], operation="apply", dry_run=True)
        t.org_config.username = "someone@example.invalid"
        t._run_task()
        self.assertNotIn("someone@example.invalid", " ".join(str(c) for c in t.logger.method_calls))

    def test_revert_without_a_quote_says_a_quote_keeps_the_discount_until_a_force_reprice(self):
        promos = [{"Id": "old1", "Name": "Old", "IsActive": True}]
        self.task(promos, operation="apply")._run_task()
        t = self.task(promos, operation="revert")
        t._run_task()
        self.assertNotIn(self.PLACE, [c[1] for c in t.calls])
        self.assertIn("keeps the discount until it is repriced with Force",
                      " ".join(str(c) for c in t.logger.info.call_args_list))

    def test_stale_activated_flag_is_dropped_when_the_promotion_was_switched_off_by_hand(self):
        promos = []
        self.task(promos, operation="apply")._run_task()
        self.assertEqual(self.active(promos), {"P": True})
        promos[0]["IsActive"] = False  # switched off by hand
        self.task(promos, operation="revert")._run_task()
        self.assertEqual(self.saved(), {"promotion": "P", "deactivated": [], "activated": False})
        promos[0]["IsActive"] = True  # switched on again by hand
        t = self.task(promos, operation="revert")
        t._run_task()
        self.assertFalse(self.writes(t))
        self.assertEqual(self.active(promos), {"P": True})

    def test_each_org_reverts_from_its_own_record(self):
        org_a = [{"Id": "a1", "Name": "Old", "IsActive": True}]
        org_b = [{"Id": "b1", "Name": "Old", "IsActive": True}, {"Id": "b2", "Name": "P", "IsActive": True}]
        self.task(org_a, operation="apply", org_id="00DA")._run_task()
        self.task(org_b, operation="apply", org_id="00DB")._run_task()
        file_a = Path(self.path + ".00DA.state.json")
        file_b = Path(self.path + ".00DB.state.json")
        before_a = file_a.read_text()
        self.assertEqual(json.loads(file_b.read_text())["activated"], False)
        self.task(org_b, operation="revert", org_id="00DB")._run_task()
        self.assertEqual(self.active(org_b), {"Old": True, "P": True})
        self.assertEqual(file_a.read_text(), before_a)
        self.assertEqual(self.active(org_a), {"Old": False, "P": True})

    def test_state_is_kept_per_org(self):
        promos = [{"Id": "old1", "Name": "Old", "IsActive": True}]
        self.task(promos, operation="apply")._run_task()
        self.assertEqual(self.active(promos), {"Old": False, "P": True})
        other = [{"Id": "old1", "Name": "Old", "IsActive": False}, {"Id": "new1", "Name": "P", "IsActive": True}]
        t = self.task(other, operation="revert", org_id="00Dother")
        with self.assertRaisesRegex(Exception, "No state file"):
            t._run_task()
        self.assertFalse(self.writes(t))
        self.assertEqual(self.active(other), {"Old": False, "P": True})
        self.assertFalse(Path(self.path + ".00Dother.state.json").exists())
        t = self.task([], operation="apply", org_id="")
        with self.assertRaisesRegex(Exception, "org's id"):
            t._run_task()
        self.assertFalse(self.writes(t))

    def test_revert_reactivates_incumbents_when_the_promotion_is_gone(self):
        promos = [{"Id": "old1", "Name": "Old", "IsActive": False}]
        state_path = Path(self.path + ".00Dorg.state.json")
        state_path.write_text(json.dumps({"deactivated": ["Old"], "activated": True}))
        self.task(promos, operation="revert")._run_task()
        self.assertEqual(self.active(promos), {"Old": True})

    def test_state_is_written_after_each_deactivation(self):
        promos = [{"Id": "o1", "Name": "Old", "IsActive": True}, {"Id": "o2", "Name": "Two", "IsActive": True}]
        Path(self.path).write_text(json.dumps(dict(DEFN, deactivateOnApply=["Old", "Two"])))
        t = self.task(promos, operation="apply")
        real = t._api

        def failing(method, path, **kw):
            if method == "PATCH" and path.endswith("/o2"):
                return resp({"message": "boom"}, 500)
            return real(method, path, **kw)

        t._api = failing
        with self.assertRaisesRegex(Exception, "failed"):
            t._run_task()
        self.assertEqual(self.saved()["deactivated"], ["Old"])

    def test_apply_refuses_a_corrupt_state_file(self):
        Path(self.path + ".00Dorg.state.json").write_text("{not json")
        t = self.task([], operation="apply")
        with self.assertRaisesRegex(Exception, "unreadable"):
            t._run_task()
        self.assertFalse(self.writes(t))
        self.assertEqual(Path(self.path + ".00Dorg.state.json").read_text(), "{not json")

    def test_a_state_file_that_is_not_plain_utf8_is_refused_and_kept(self):
        good = json.dumps({"deactivated": ["Old"], "activated": True, "promotion": "P"})
        cases = {"a byte-order mark": b"\xef\xbb\xbf" + good.encode(),
                 "UTF-16": good.encode("utf-16"),
                 "a lone surrogate": good.encode().replace(b'"P"', b'"P\xed\xa0\x80"')}
        for name, content in cases.items():
            for operation in ("apply", "revert"):
                with self.subTest(name=name, operation=operation):
                    Path(self.path + ".00Dorg.state.json").write_bytes(content)
                    t = self.task([], operation=operation)
                    with self.assertRaisesRegex(Exception, "unreadable"):
                        t._run_task()
                    self.assertFalse(self.writes(t))
                    self.assertEqual(Path(self.path + ".00Dorg.state.json").read_bytes(), content)

    def test_revert_refuses_without_state_and_accepts_explicit_names(self):
        promos = [{"Id": "old1", "Name": "Old", "IsActive": False},
                  {"Id": "new1", "Name": "P", "IsActive": True}]
        with self.assertRaisesRegex(Exception, "No state file"):
            self.task(promos, operation="revert")._run_task()
        self.assertEqual(self.active(promos), {"Old": False, "P": True})
        t = self.task(promos, operation="revert", reactivate="Old")
        t._run_task()
        self.assertEqual(self.active(promos), {"Old": True, "P": True})  # the promotion is left alone
        self.task(promos, operation="revert", reactivate="none", deactivate_promotion="true")._run_task()
        self.assertEqual(self.active(promos), {"Old": True, "P": False})

    def test_a_reactivation_by_name_that_does_not_read_back_says_there_is_no_record(self):
        promos = [{"Id": "old1", "Name": "Old", "IsActive": False}]
        t = self.task(promos, operation="revert", reactivate="Old", stuck=("old1",))
        with self.assertRaisesRegex(Exception, "No revert record is kept with -o reactivate"):
            t._run_task()
        self.assertFalse(self.state.exists())

    def test_reactivate_refused_when_a_state_file_exists(self):
        promos = [{"Id": "old1", "Name": "Old", "IsActive": True}]
        applied = [{"QuoteLineItemId": "l", "RecommendedPromotionId": "new1", "Reasoning": "r"}]
        self.task(promos, applied, operation="apply", quote_id="q1")._run_task()
        before = self.state.read_text()
        t = self.task(promos, operation="revert", reactivate="none")
        with self.assertRaisesRegex(Exception, "revert without -o reactivate"):
            t._run_task()
        self.assertFalse(self.writes(t))
        self.assertEqual(self.state.read_text(), before)

    def test_reactivate_without_revert_is_refused(self):
        t = self.task([], reactivate="Old")  # operation defaults to apply
        with self.assertRaisesRegex(Exception, "only valid with operation revert"):
            t._run_task()
        self.assertFalse(t.calls)

    def test_empty_state_does_not_block_reactivate(self):
        self.state.write_text(json.dumps({"promotion": "P", "deactivated": [], "activated": False}))
        promos = [{"Id": "old1", "Name": "Old", "IsActive": False}]
        self.task(promos, operation="revert", reactivate="Old")._run_task()
        self.assertEqual(self.active(promos), {"Old": True})

    def test_reactivate_naming_the_promotion_is_refused_case_insensitively(self):
        promos = [{"Id": "new1", "Name": "P", "IsActive": True}]
        t = self.task(promos, operation="revert", reactivate="p")
        with self.assertRaisesRegex(Exception, "promotion itself"):
            t._run_task()
        self.assertFalse(self.writes(t))

    def test_reactivate_none_with_no_state_changes_nothing(self):
        promos = [{"Id": "new1", "Name": "P", "IsActive": True}]
        t = self.task(promos, operation="revert", reactivate="none")
        t._run_task()
        self.assertFalse(self.writes(t))
        self.assertFalse(self.state.exists())
        self.assertEqual(self.active(promos), {"P": True})

    def test_deactivate_promotion_needs_reactivate(self):
        with self.assertRaisesRegex(Exception, "only valid"):
            self.task([], operation="revert", deactivate_promotion="true")._run_task()

    def test_apply_never_deactivates_the_promotion_itself(self):
        promos = [{"Id": "new1", "Name": "P", "IsActive": True}]
        Path(self.path).write_text(json.dumps(dict(DEFN, deactivateOnApply=["Old"])))
        promos.append({"Id": "new1", "Name": "Old", "IsActive": True})  # same Id under the incumbent's name
        t = self.task(promos, operation="apply")
        t._run_task()
        self.assertFalse([c for c in t.calls if c[0] == "PATCH"])

    def test_revert_refuses_a_state_file_for_another_promotion(self):
        self.state.write_text(json.dumps({"promotion": "Other", "deactivated": ["Old"], "activated": True}))
        promos = [{"Id": "old1", "Name": "Old", "IsActive": False}]
        t = self.task(promos, operation="revert")
        with self.assertRaisesRegex(Exception, "belongs to promotion 'Other'"):
            t._run_task()
        self.assertFalse(self.writes(t))

    def test_revert_that_fails_partway_finishes_on_rerun(self):
        promos = [{"Id": "old1", "Name": "Old", "IsActive": True}, {"Id": "two1", "Name": "Two", "IsActive": True}]
        Path(self.path).write_text(json.dumps(dict(DEFN, deactivateOnApply=["Old", "Two"])))
        applied = [{"QuoteLineItemId": "l", "RecommendedPromotionId": "new1", "Reasoning": "r"}]
        self.task(promos, applied, operation="apply", quote_id="q1")._run_task()
        t = self.task(promos, operation="revert")
        real = t._api

        def failing(method, path, **kw):
            if method == "PATCH" and path.endswith("/old1"):
                return resp({"message": "boom"}, 500)
            return real(method, path, **kw)

        t._api = failing
        with self.assertRaisesRegex(Exception, "failed"):
            t._run_task()
        self.assertEqual(self.active(promos), {"Old": False, "Two": False, "P": False})
        self.assertEqual(self.saved(), {"promotion": "P", "deactivated": ["Old", "Two"], "activated": False})
        self.task(promos, operation="revert")._run_task()
        self.assertEqual(self.active(promos), {"Old": True, "Two": True, "P": False})
        self.assertEqual(self.saved(), {"promotion": "P", "deactivated": [], "activated": False})

    def test_revert_does_nothing_when_never_applied(self):
        t = self.task([], operation="revert", quote_id="q1")
        t._run_task()
        self.assertFalse(self.writes(t))

    def test_dry_run_changes_nothing_and_lists_incumbents(self):
        promos = [{"Id": "old1", "Name": "Old", "IsActive": True}]
        t = self.task(promos, operation="apply", dry_run="true")
        t._run_task()
        self.assertFalse(self.writes(t))
        logged = " ".join(str(c) for c in t.logger.info.call_args_list)
        self.assertIn("incumbent", logged)
        self.assertIn("IsActive=True", logged)
        self.assertFalse(self.state.exists())

    def test_dry_run_revert_makes_no_patch(self):
        promos = [{"Id": "new1", "Name": "P", "IsActive": True}]
        self.state.write_text(json.dumps({"promotion": "P", "deactivated": ["Old"], "activated": True}))
        promos.append({"Id": "old1", "Name": "Old", "IsActive": False})
        t = self.task(promos, operation="revert", dry_run="true")
        t._run_task()
        self.assertFalse(self.writes(t))
        self.assertEqual(self.active(promos), {"P": True, "Old": False})
        self.assertIn("Dry run: would deactivate the promotion and reactivate ['Old']",
                      " ".join(str(c.args[0] % c.args[1:]) for c in t.logger.info.call_args_list))

    def test_preflight_refuses_when_objects_absent(self):
        with self.assertRaisesRegex(Exception, "Not available on this org: QuoteLineItemRecommendation"):
            self.task([], absent=("QuoteLineItemRecommendation",), operation="apply", quote_id="q1")._run_task()
        t = self.task([], absent=("Promotion",), operation="apply")
        with self.assertRaisesRegex(Exception, "Not available on this org: Promotion"):
            t._run_task()
        self.assertFalse(self.writes(t))

    def test_quote_with_recommendations_off_is_refused_before_any_write(self):
        for extra in ({}, {"dry_run": "true"}, {"operation": "revert"}, {"operation": "revert", "dry_run": "true"}):
            promos = []
            t = self.task(promos, quote_flag=False, **dict({"operation": "apply", "quote_id": "q1"}, **extra))
            with self.assertRaisesRegex(Exception, "Revenue recommendations switched off"):
                t._run_task()
            self.assertFalse(self.writes(t), extra)
            self.assertEqual(promos, [])

    def test_revert_refusal_offers_revert_without_quote(self):
        t = self.task([], quote_flag=False, operation="revert", quote_id="q1")
        with self.assertRaisesRegex(Exception, "revert without -o quote_id"):
            t._run_task()

    def test_status_reads_a_quote_with_recommendations_off(self):
        t = self.task([], quote_flag=False, operation="status", quote_id="q1")
        t._run_task()
        self.assertFalse(self.writes(t))
        self.assertFalse(any(c[1].endswith("/Quote/describe") for c in t.calls))

    def test_quote_describe_error_is_not_a_missing_field(self):
        t = self.task([], quote_flag=True, operation="apply", quote_id="q1")
        real = t._api
        t._api = lambda m, p, **kw: resp({}, 500) if p.endswith("/Quote/describe") else real(m, p, **kw)
        with self.assertRaisesRegex(Exception, "Describe Quote failed"):
            t._run_task()
        self.assertFalse(self.writes(t))

    def test_quote_with_recommendations_on_proceeds(self):
        promos = []
        applied = [{"QuoteLineItemId": "li1", "RecommendedPromotionId": "new1", "Reasoning": "r"}]
        self.task(promos, applied, quote_flag=True, operation="apply", quote_id="q1")._run_task()
        self.assertEqual(self.active(promos), {"P": True})

    def test_missing_quote_field_skips_the_check(self):
        promos = []
        applied = [{"QuoteLineItemId": "li1", "RecommendedPromotionId": "new1", "Reasoning": "r"}]
        self.task(promos, applied, operation="apply", quote_id="q1")._run_task()
        self.assertEqual(self.active(promos), {"P": True})

    def test_quote_not_found_is_a_plain_error(self):
        t = self.task([], quote_flag="missing", operation="apply", quote_id="q1")
        with self.assertRaisesRegex(Exception, "Quote q1 was not found"):
            t._run_task()
        self.assertFalse(self.writes(t))

    def test_describe_error_other_than_404_is_not_absence(self):
        t = self.task([], operation="apply")
        real = t._api
        t._api = lambda m, p, **kw: resp({}, 503) if p.endswith("/describe") else real(m, p, **kw)
        with self.assertRaisesRegex(Exception, "HTTP 503"):
            t._run_task()

    def test_zero_or_several_rule_libraries_refused(self):
        with self.assertRaisesRegex(Exception, "found 0"):
            self.task([], libs=[], operation="apply")._run_task()
        two = [{"Id": "l1", "ApiName": "A", "Name": "A"}, {"Id": "l2", "ApiName": "B", "Name": "B"}]
        with self.assertRaisesRegex(Exception, "found 2"):
            self.task([], libs=two, operation="apply")._run_task()

    CART = {"Id": "c", "ApiName": mod.LIBRARY_NAME, "Name": mod.LIBRARY_NAME}
    OURS = {"Id": "t", "ApiName": mod.TRANSACTION_LIBRARY, "Name": "Label"}

    def created_in(self, t):
        t._run_task()
        return json.dumps(self.posts(t)[0][2])

    def test_the_orgs_default_library_is_used_and_matched_by_api_name(self):
        body = self.created_in(self.task([], libs=[self.CART, self.OURS], default=mod.TRANSACTION_LIBRARY))
        self.assertIn('"t"', body)
        self.assertNotIn('"c"', body)

    def test_without_a_default_the_cart_library_is_used(self):
        self.assertIn('"c"', self.created_in(self.task([], libs=[self.OURS, self.CART])))

    def test_a_library_named_in_the_definition_wins_and_the_settings_are_not_read(self):
        Path(self.path).write_text(json.dumps(dict(DEFN, ruleLibraryName=mod.LIBRARY_NAME)))
        t = self.task([], libs=[self.OURS, self.CART], default=mod.TRANSACTION_LIBRARY)
        self.assertIn('"c"', self.created_in(t))
        t._default_library.assert_not_called()

    def test_with_a_quote_the_library_of_the_pricing_step_is_used_and_the_settings_are_not_read(self):
        applied = [{"QuoteLineItemId": "li1", "RecommendedPromotionId": "new1", "Reasoning": "r"}]
        for step, made_in in ((mod.TRANSACTION_LIBRARY, '"t"'), (mod.LIBRARY_NAME, '"c"')):
            t = self.task([], applied, libs=[self.OURS, self.CART], default=mod.TRANSACTION_LIBRARY, quote_id="q1",
                          steps=(step,))
            self.assertIn(made_in, self.created_in(t))
            t._default_library.assert_not_called()

    def test_with_a_quote_and_no_usable_pricing_step_nothing_is_written(self):
        for steps, said in (((), "has no Promotion Execution step"),
                            (("Gone",), "names rule library Gone, and no such promotions library"),
                            ((mod.TRANSACTION_LIBRARY, mod.LIBRARY_NAME), "name .*, not one library"),
                            (("",), "name no library, not one library")):
            t = self.task([], libs=[self.OURS, self.CART], quote_id="q1", operation="apply", steps=steps)
            with self.assertRaisesRegex(Exception, said):
                t._run_task()
            self.assertEqual(self.writes(t), [], steps)

    def test_with_a_quote_a_procedure_with_no_version_in_effect_stops_before_any_write(self):
        for version in ({"IsActive": False}, {"IsActive": True, "EndDateTime": "2020-01-01T00:00:00.000+0000"},
                        {"IsActive": True, "StartDateTime": "2999-01-01T00:00:00.000+0000"}):
            t = self.task([{"Id": "old1", "Name": "Old", "IsActive": True}], operation="apply", quote_id="q1",
                          version=version)
            with self.assertRaisesRegex(Exception, "no active version in effect.*Nothing was changed"):
                t._run_task()
            self.assertEqual(self.writes(t), [], version)

    def test_with_a_quote_one_step_naming_two_libraries_stops_before_any_write(self):
        t = self.task([], libs=[self.OURS, self.CART], quote_id="q1", operation="apply")
        step = promotion_step(mod.TRANSACTION_LIBRARY)
        step["customElement"]["parameters"].append({"name": "RuleLibrary", "value": mod.LIBRARY_NAME})
        t._procedure = mock.Mock(return_value=({"IsActive": True}, [step]))
        with self.assertRaisesRegex(Exception, "name .*, not one library"):
            t._run_task()
        self.assertEqual(self.writes(t), [])
        same = promotion_step("Lib")
        same["customElement"]["parameters"].append({"name": "RuleLibrary", "value": "Lib"})
        t = self.task([], [{"QuoteLineItemId": "li1", "RecommendedPromotionId": "new1", "Reasoning": "r"}],
                      quote_id="q1", operation="apply")
        t._procedure = mock.Mock(return_value=({"IsActive": True}, [same]))
        t._run_task()  # the same name twice is one library

    def test_with_a_quote_a_reused_promotion_in_another_library_stops_before_any_write(self):
        promos = [{"Id": "x", "Name": "P", "IsActive": False}, {"Id": "old1", "Name": "Old", "IsActive": True}]
        t = self.task(promos, operation="apply", quote_id="q1", held="other")
        with self.assertRaisesRegex(Exception, "made in rule library Old library, not in Lib.*Nothing was changed"):
            t._run_task()
        self.assertEqual(self.writes(t), [])
        self.assertEqual(self.active(promos), {"P": False, "Old": True})

    def test_a_dry_run_refuses_a_reused_promotion_in_another_library_as_the_real_run_does(self):
        promos = [{"Id": "x", "Name": "P", "IsActive": False}]
        t = self.task(promos, operation="apply", quote_id="q1", held="other", dry_run="true")
        with self.assertRaisesRegex(Exception, "made in rule library Old library, not in Lib"):
            t._run_task()
        self.assertEqual(self.writes(t), [])

    def test_with_a_quote_a_named_library_skips_the_pricing_step_checks(self):
        Path(self.path).write_text(json.dumps(dict(DEFN, ruleLibraryName="Lib")))
        step = promotion_step("Lib")
        step["customElement"]["parameters"].append({"name": "RuleLibrary", "value": "Other"})
        t = self.task([{"Id": "x", "Name": "P", "IsActive": False}], operation="apply", quote_id="q1",
                      held="other", dry_run="true")
        t._procedure = mock.Mock(return_value=({"IsActive": False}, [step]))
        t._run_task()  # no version in effect, two libraries in a step, a promotion held elsewhere: none refuses
        self.assertEqual(self.writes(t), [])
        self.assertTrue([c for c in t.logger.warning.call_args_list if "Old library" in c.args])

    def test_a_default_that_is_not_on_the_org_stops_before_any_write(self):
        t = self.task([], libs=[self.CART], default="Gone")
        with self.assertRaisesRegex(Exception, "Gone, and no such library"):
            t._run_task()
        self.assertEqual(self.writes(t), [])

    def test_unreadable_settings_stop_before_any_write(self):
        t = self.task([], default=RuntimeError("no settings"))
        with self.assertRaisesRegex(Exception, "no settings"):
            t._run_task()
        self.assertEqual(self.writes(t), [])

    def test_a_reused_promotion_in_another_library_is_named_in_a_warning(self):
        for held, warned in (("other", True), ("l1", False), (None, False)):
            t = self.task([{"Id": "x", "Name": "P", "IsActive": True}], held=held)
            t._run_task()
            said = [c.args for c in t.logger.warning.call_args_list if "Old library" in c.args]
            self.assertEqual(bool(said), warned, held)

    def test_refresh_failure_payload_raises(self):
        bad = [{"isSuccess": False, "outputValues": {"refreshStatus": "FAILURE"}}]
        promos = [{"Id": "new1", "Name": "P", "IsActive": True}]
        with self.assertRaisesRegex(Exception, "did not succeed"):
            self.task(promos, refresh=bad, operation="apply", quote_id="q1")._run_task()

    def test_query_follows_next_records_url(self):
        pages = [resp({"records": [{"Id": "a"}], "done": False,
                       "nextRecordsUrl": "/services/data/v68.0/query/01g-2000"}),
                 resp({"records": [{"Id": "b"}], "done": True})]
        t = mod.ManagePromotions.__new__(mod.ManagePromotions)
        t.api = "68.0"
        seen = []
        t._api = lambda m, p, **kw: (seen.append(p), pages.pop(0))[1]
        self.assertEqual([r["Id"] for r in t._query("SELECT Id FROM X")], ["a", "b"])
        self.assertEqual(seen, ["/query/", "/query/01g-2000"])


class LibraryTaskTests(unittest.TestCase):
    """CreatePromotionsRuleLibrary against a recorder of the org's libraries, versions and mappings."""

    def task(self, libs=None, versions=None, mappings=None, context=True, describe=200,
             cls=None):
        cls = cls or mod.CreatePromotionsRuleLibrary
        t = cls.__new__(cls)
        t.logger = mock.Mock()
        t.calls = []
        t.project_config = SimpleNamespace(project__package__api_version="68.0")
        t._default_library = lambda: ""
        t.libs = libs if libs is not None else []
        t.versions = versions if versions is not None else {}
        t.maps = mappings if mappings is not None else {}

        def api(method, path, **kw):
            t.calls.append((method, path, kw.get("json")))
            if path.endswith("/describe"):
                return resp({}, describe)
            if path == "/query/":
                q = kw["params"]["q"]
                if "FROM RuleLibraryVersion" in q:
                    lid = q.split("RuleLibraryId = '")[1].split("'")[0]
                    return resp({"records": t.versions.get(lid, [])})
                if "FROM RuleLibrary" in q:
                    return resp({"records": [dict(l) for l in t.libs]})
                if "FROM ContextDefinition" in q:
                    return resp({"records": [{"DeveloperName": mod.LIBRARY_CONTEXT}] if context else []})
                if "FROM PromotionExecutionEvalGrp" in q:
                    return resp({"records": [{"EvaluationMethod": "FirstEligiblePromotion"}]})
            if method == "GET" and "context-tag-mappings" in path:
                name = path.split("rule-library-api-name/")[1].split("/")[0]
                return resp({"ruleLibraryTagMappings": [{"mappingName": m} for m in t.maps.get(name, [])]})
            if method == "POST" and path == "/sobjects/RuleLibrary":
                t.libs.append({"Id": "new", "ApiName": mod.LIBRARY_NAME, "Name": mod.LIBRARY_NAME})
                t.versions["new"] = [{"Id": "v1", "VersionNumber": 1.0, "Status": "Draft"}]
                return resp({"id": "new", "success": True})
            if method == "POST" and "context-tag-mappings" in path:
                name = path.split("rule-library-api-name/")[1].split("/")[0]
                t.maps.setdefault(name, []).extend(m["mappingName"] for m in
                                                   kw["json"]["contextTagMappings"]["ruleLibraryTagMappingInputList"])
                return resp({"ids": ["x"]})
            if method == "PATCH" and "/RuleLibraryVersion/" in path:
                for v in t.versions.values():
                    for r in v:
                        if r["Id"] == path.rsplit("/", 1)[1]:
                            r["Status"] = kw["json"]["Status"]
                return resp(None, 204)
            raise AssertionError((method, path))

        t._api = api
        return t

    @staticmethod
    def writes(t):
        return [c for c in t.calls if c[0] in ("POST", "PATCH")]

    def test_creates_library_with_mappings_and_activates_it(self):
        t = self.task()
        t._run_task()
        created = [c for c in t.calls if c[1] == "/sobjects/RuleLibrary"][0][2]
        self.assertEqual(created["UsageType"], "GlobalPromotionsForRLM")
        self.assertEqual(created["ContextDefinitionName"], "ExtendedCartEligiblePromotion")
        self.assertTrue(set(mod.REQUIRED_MAPPINGS) <= set(t.maps[mod.LIBRARY_NAME]))
        self.assertEqual(t.versions["new"][0]["Status"], "Active")

    def test_rerun_reuses_and_writes_nothing(self):
        t = self.task()
        t._run_task()
        t2 = self.task(libs=t.libs, versions=t.versions, mappings=t.maps)
        t2._run_task()
        self.assertEqual(self.writes(t2), [])

    def test_reuses_any_complete_library_of_the_usage_type(self):
        lib = {"Id": "o", "ApiName": "Other", "Name": "Other"}
        t = self.task(libs=[lib], versions={"o": [{"Id": "v", "VersionNumber": 1, "Status": "Active"}]},
                      mappings={"Other": list(mod.REQUIRED_MAPPINGS)})
        t._run_task()
        self.assertEqual(self.writes(t), [])

    def test_the_library_on_the_sales_transaction_context_is_never_counted(self):
        ours = {"Id": "o", "ApiName": mod.TRANSACTION_LIBRARY, "Name": mod.TRANSACTION_LIBRARY}
        t = self.task(libs=[ours], versions={"o": [{"Id": "v", "VersionNumber": 1, "Status": "Active"}]},
                      mappings={mod.TRANSACTION_LIBRARY: list(mod.REQUIRED_MAPPINGS)})
        t._run_task()
        self.assertEqual(t.versions["new"][0]["Status"], "Active")

    def test_incomplete_active_library_is_not_reused_or_edited(self):
        bare = {"Id": "o", "ApiName": "Bare", "Name": "Bare"}
        t = self.task(libs=[bare], versions={"o": [{"Id": "v", "VersionNumber": 1, "Status": "Active"}]})
        t._run_task()  # a new library is created beside it; the bare one is untouched
        self.assertFalse([c for c in self.writes(t) if "Bare" in c[1] or c[1].endswith("/RuleLibraryVersion/v")])
        self.assertEqual(t.maps.get("Bare"), None)
        self.assertEqual(t.versions["o"][0]["Status"], "Active")

    def test_active_library_with_our_name_but_missing_mappings_fails(self):
        ours = {"Id": "o", "ApiName": mod.LIBRARY_NAME, "Name": mod.LIBRARY_NAME}
        t = self.task(libs=[ours], versions={"o": [{"Id": "v", "VersionNumber": 1, "Status": "Active"}]})
        with self.assertRaisesRegex(Exception, "never edits an Active library"):
            t._run_task()
        self.assertEqual(self.writes(t), [])

    def test_draft_left_by_a_failed_run_is_finished(self):
        ours = {"Id": "o", "ApiName": mod.LIBRARY_NAME, "Name": mod.LIBRARY_NAME}
        t = self.task(libs=[ours], versions={"o": [{"Id": "v", "VersionNumber": 1, "Status": "Draft"}]},
                      mappings={mod.LIBRARY_NAME: ["accountId"]})
        t._run_task()
        self.assertEqual(t.versions["o"][0]["Status"], "Active")
        self.assertEqual(t.maps[mod.LIBRARY_NAME].count("accountId"), 1)

    def test_missing_context_definition_fails_before_any_write(self):
        t = self.task(context=False)
        with self.assertRaisesRegex(Exception, "ExtendedCartEligiblePromotion is missing"):
            t._run_task()
        self.assertEqual(self.writes(t), [])

    def test_failed_activation_raises_and_is_not_swallowed(self):
        t = self.task()
        real = t._api
        t._api = lambda m, p, **kw: resp([{"message": "boom"}], 400) if m == "PATCH" else real(m, p, **kw)
        with self.assertRaisesRegex(Exception, "Activate version"):
            t._run_task()

    def test_unavailable_object_is_reported(self):
        with self.assertRaisesRegex(Exception, "RuleLibrary is not available"):
            self.task(describe=404)._run_task()

    def test_library_created_without_a_version_is_reported_as_such(self):
        ours = {"Id": "o", "ApiName": mod.LIBRARY_NAME, "Name": mod.LIBRARY_NAME}
        t = self.task(libs=[ours], versions={"o": []})
        with self.assertRaisesRegex(Exception, "without a version"):
            t._run_task()
        self.assertEqual(self.writes(t), [])

    def _two(self, a_api, b_api, a_complete=True, b_complete=True, a_name=None):
        a = {"Id": "a", "ApiName": a_api, "Name": a_name or a_api}
        b = {"Id": "b", "ApiName": b_api, "Name": b_api}
        active = [{"Id": "v", "VersionNumber": 1, "Status": "Active"}]
        maps = {}
        if a_complete:
            maps[a_api] = list(mod.REQUIRED_MAPPINGS)
        if b_complete:
            maps[b_api] = list(mod.REQUIRED_MAPPINGS)
        return [a, b], {"a": active, "b": active}, maps

    def _resolve_with(self, libs, versions, maps, quote_id=None):
        t = self.task(libs=libs, versions=versions, mappings=maps, cls=mod.ManagePromotions)
        orig = t._query
        t._query = lambda q: ([{"Id": "p", "Name": "Prod", "ProductCode": "PC"}] if "FROM Product2" in q else
                              [{"Id": "m", "Name": "SM"}] if "FROM ProductSellingModel" in q else orig(q))
        return t._resolve(DEFN, quote_id)

    def test_with_a_quote_the_library_the_pricing_step_names_is_the_only_candidate(self):
        libs, versions, maps = self._two("Custom", mod.TRANSACTION_LIBRARY)
        with mock.patch.object(mod.ManagePromotions, "_procedure",
                               return_value=({"IsActive": True}, [promotion_step(mod.TRANSACTION_LIBRARY)])), \
                mock.patch.object(mod.ManagePromotions, "_pricing_procedure", return_value=mod.DEFAULT_PROCEDURE):
            self.assertEqual(self._resolve_with(libs, versions, maps, "q1")[0]["id"], "b")

    def test_two_complete_libraries_none_named_fail_in_both_tasks_without_writes(self):
        libs, versions, maps = self._two("One", "Two")
        t = self.task(libs=libs, versions=versions, mappings=maps)
        with self.assertRaisesRegex(Exception, "found 2 complete"):
            t._run_task()
        self.assertEqual(self.writes(t), [])
        with self.assertRaisesRegex(Exception, "found 2"):
            self._resolve_with(libs, versions, maps)

    def test_two_complete_libraries_the_named_one_wins_in_both_tasks(self):
        libs, versions, maps = self._two("One", mod.LIBRARY_NAME)
        t = self.task(libs=libs, versions=versions, mappings=maps)
        t._run_task()
        self.assertEqual(self.writes(t), [])
        self.assertEqual(self._resolve_with(libs, versions, maps)[0]["id"], "b")

    def test_incomplete_named_library_loses_to_another_complete_one(self):
        libs, versions, maps = self._two(mod.LIBRARY_NAME, "Other", a_complete=False)
        self.assertEqual(self._resolve_with(libs, versions, maps)[0]["id"], "b")

    def test_the_preference_reads_ApiName_not_Name(self):
        libs, versions, maps = self._two(mod.LIBRARY_NAME, "Other", a_name="Renamed in Setup")
        self.assertEqual(self._resolve_with(libs, versions, maps)[0]["id"], "a")

    def test_resolve_prefers_a_complete_library_over_an_incomplete_one(self):
        other = {"Id": "o", "ApiName": "Other", "Name": "Other"}
        bare = {"Id": "b", "ApiName": "Bare", "Name": "Bare"}
        active = [{"Id": "v", "VersionNumber": 1, "Status": "Active"}]
        t = self.task(libs=[other, bare], versions={"o": active, "b": active},
                      mappings={"Other": list(mod.REQUIRED_MAPPINGS)}, cls=mod.ManagePromotions)
        orig = t._query
        t._query = lambda q: ([{"Id": "p", "Name": "Prod", "ProductCode": "PC"}] if "FROM Product2" in q else
                              [{"Id": "m", "Name": "SM"}] if "FROM ProductSellingModel" in q else orig(q))
        got = t._resolve(DEFN)
        self.assertEqual(got[0]["id"], "o")

    def test_resolve_prefers_the_library_this_task_creates(self):
        libs = [{"Id": "l1", "ApiName": "Bare", "Name": "Bare"},
                {"Id": "l2", "ApiName": mod.LIBRARY_NAME, "Name": mod.LIBRARY_NAME}]
        ft = FlowTests()
        ft.setUp()
        self.addCleanup(ft.tearDown)
        self.assertEqual(ft.task([], libs=libs, operation="apply")._resolve(DEFN)[0]["id"], "l2")


class ProcedureTests(unittest.TestCase):
    """The procedure pricing uses: the label the Revenue Settings page selects, resolved to one API name."""

    def task(self, label, procedures):
        t = mod.ManagePromotions.__new__(mod.ManagePromotions)
        t.logger, t.api, t.asked, t.reads = mock.Mock(), "68.0", [], []
        t.org_config = SimpleNamespace(username="u")
        t.project_config = SimpleNamespace(repo_root=str(REPO))
        def query(q):
            if "FROM ExpressionSet WHERE" in q:  # the type of each: names starting Rating_ are rating procedures
                t.typed = q
                return [{"ExpressionSetDefinitionId": i} for i in q.split("IN (")[1].rstrip(")").replace("'", "").split(", ")
                        if not i.startswith("esd-Rating_")]
            return [{"ExpressionSetDefinitionId": f"esd-{n}", "ExpressionSetDefinition": {"DeveloperName": n}}
                    for n in procedures.get(q.split("MasterLabel = '")[1][:-1], [])]

        t._query = query
        t._get_expression_set_id = lambda name: t.asked.append(name) or "es"
        t._resolve_version_by_es_id = lambda _: {"ApiName": "V1", "VersionNumber": 1, "IsActive": True}
        t._get_expression_set_via_connect = lambda _: {"versions": [
            {"apiName": "V1", "versionNumber": 1, "steps": [promotion_step("Lib")]}]}

        def read(*_):
            t.reads.append(1)
            return label

        # The task's own read: the browser step of the setup tasks, imported when it runs.
        self.patch = mock.patch("tasks.rlm_promotions_setup.read_default_pricing_procedure", read)
        return t

    def test_with_a_quote_the_step_of_the_selected_procedure_names_the_library_and_the_page_is_read_once(self):
        t = self.task("Mine", {"Mine": ["My_Procedure"]})
        with self.patch:
            self.assertEqual(t._step_library(), "Lib")
            t._procedure()
        self.assertEqual((t.asked, len(t.reads)), (["My_Procedure", "My_Procedure"], 1))

    def test_none_selected_is_the_shipped_procedure_with_a_warning(self):
        t = self.task("", {})
        with self.patch:
            self.assertEqual(t._pricing_procedure(), mod.DEFAULT_PROCEDURE)
        self.assertIn("No default pricing procedure is selected", t.logger.warning.call_args.args[0])

    def test_only_a_pricing_procedure_with_the_label_counts(self):
        t = self.task("Mine", {"Mine": ["My_Procedure", "Rating_Mine"]})
        with self.patch:
            self.assertEqual(t._pricing_procedure(), "My_Procedure")
        self.assertIn("InterfaceSourceType = 'PricingProcedure'", t.typed)
        t = self.task("Mine", {"Mine": ["Rating_Mine"]})
        with self.patch, self.assertRaisesRegex(mod.CommandException, "no pricing procedure on a context definition"):
            t._pricing_procedure()

    def test_a_label_that_names_no_procedure_or_two_is_refused(self):
        for procedures, said in (({}, "is Mine, and no pricing procedure"),
                                 ({"Mine": ["A", "B"]}, "is Mine, and 2 pricing procedures have that label: A, B")):
            t = self.task("Mine", procedures)
            with self.patch, self.assertRaisesRegex(mod.CommandException, said):
                t._step_library()
            self.assertEqual(t.asked, [])


class FlowWiringTests(unittest.TestCase):
    """prepare_promotions is on demand only: no flow, step or default flag reaches it."""

    @classmethod
    def setUpClass(cls):
        import yaml
        cls.cfg = yaml.safe_load((REPO / "cumulusci.yml").read_text())

    OURS = {"deploy_promotions_settings", "extend_context_promotions", "apply_context_promotions",
            "create_promotions_rule_library", "manage_promotions", "create_promotions_transaction_library",
            "add_promotion_execution_step", "remove_promotion_execution_step", "set_default_promotions_library",
            "log_promotions_left_for_spin", "deploy_promotions_settings_tso", "check_default_pricing_procedure"}
    TSO = "project_config.project__custom__tso"
    FLOWS = {"prepare_promotions", "prepare_promotions_default"}

    def names(self, flow):
        steps = self.cfg["flows"][flow]["steps"]
        return [steps[k].get("task") or steps[k]["flow"] for k in sorted(steps)]

    def reached(self, flow, seen=None):
        """Every task and flow under ``flow``, through its sub-flows, with every ``when:`` ignored."""
        seen = set() if seen is None else seen
        for step in self.cfg["flows"].get(flow, {}).get("steps", {}).values():
            for name in (step.get("task"), step.get("flow")):
                if name and name not in seen:
                    seen.add(name)
                    if name == step.get("flow"):
                        self.reached(name, seen)
        return seen

    def test_flow_runs_the_whole_setup_in_order(self):
        self.assertEqual(self.names("prepare_promotions"),
                         [self.names("prepare_promotions_default")[0], "deploy_promotions_settings",
                          "deploy_promotions_settings_tso", "assign_org_access", "extend_context_promotions", "apply_context_promotions",
                          "create_promotions_rule_library", *self.names("prepare_promotions_default")[1:], "manage_promotions",
                          "log_promotions_left_for_spin"])
        # The check comes before any write. The step needs the library, and the default needs the step: the platform
        # refuses the other orders.
        self.assertEqual(self.names("prepare_promotions_default"),
                         ["check_default_pricing_procedure", "create_promotions_transaction_library", "add_promotion_execution_step",
                          "set_default_promotions_library"])

    def test_the_later_steps_take_the_procedure_the_first_step_named(self):
        """Each step after the check that reads the procedure gets its return value, and CCI resolves the reference
        to it, inside prepare_promotions_default too."""
        from cumulusci.core.flowrunner import FlowCoordinator
        ref = "^^check_default_pricing_procedure.pricing_procedure"
        readers = {"create_promotions_transaction_library", "add_promotion_execution_step",
                   "set_default_promotions_library", "manage_promotions"}
        for flow in self.FLOWS:
            steps = self.cfg["flows"][flow]["steps"]
            first = min(k for k in steps if steps[k].get("task") == "check_default_pricing_procedure")
            passed = {s["task"] for k, s in steps.items() if (s.get("options") or {}).get("pricing_procedure") == ref}
            self.assertEqual(passed, readers & {s.get("task") for k, s in steps.items() if k > first}, flow)
        self.assertEqual(self.cfg["tasks"]["check_default_pricing_procedure"].get("options"), None)
        import importlib
        for task in readers:
            module, name = self.cfg["tasks"][task]["class_path"].rsplit(".", 1)
            self.assertIn("pricing_procedure", getattr(importlib.import_module(module), name).task_options, task)
        result = SimpleNamespace(path="prepare_promotions_default.check_default_pricing_procedure",
                                 return_values={"pricing_procedure": "My_Procedure"})
        coordinator = SimpleNamespace(results=[result])
        coordinator._find_result_by_path = lambda path: FlowCoordinator._find_result_by_path(coordinator, path)
        options = {"pricing_procedure": ref}
        FlowCoordinator.resolve_return_value_options(coordinator, options)
        self.assertEqual(options, {"pricing_procedure": "My_Procedure"})

    def test_a_rebuild_on_its_own_procedure_is_said_to_keep_it_selected(self):
        for description in (self.cfg["tasks"]["add_promotion_execution_step"]["description"],
                            self.cfg["flows"]["prepare_promotions_default"]["description"]):
            self.assertRegex(description, r"leaves\s+that procedure and its step alone, and\s+configure_revenue_settings"
                                          r"\s+keeps it selected")
            self.assertNotIn("no procedure selected", description)
            self.assertNotIn("resume", description)

    def test_no_other_flow_reaches_the_flows_or_their_tasks(self):
        """With every flag on, tso included, no build sets up promotions."""
        self.assertIn("prepare_tso", self.reached("prepare_rlm_org"))
        for name in self.cfg["flows"]:
            if name not in self.FLOWS:
                self.assertFalse((self.OURS | self.FLOWS) & self.reached(name), f"{name} runs promotions setup")

    def guards(self):
        return {s["task"]: s["when"] for s in self.cfg["flows"]["prepare_promotions"]["steps"].values() if "when" in s}

    def test_the_tso_flag_skips_the_default_setup_and_says_so(self):
        """The parent names the tasks, because CCI ignores a when: on a flow: step; the sub-flow has no guard,
        so it still runs by hand on a template org."""
        skipped = [*self.names("prepare_promotions_default"), "manage_promotions"]
        self.assertEqual({t: w for t, w in self.guards().items() if "settings" not in t},
                         {**{t: f"not {self.TSO}" for t in skipped}, "log_promotions_left_for_spin": self.TSO})
        self.assertFalse([s for s in self.cfg["flows"]["prepare_promotions_default"]["steps"].values() if "when" in s])
        line = self.cfg["tasks"]["log_promotions_left_for_spin"]["options"]["line"].format()  # a stray brace would stop the flow
        for words in ("enableGlobalPromotionsForRevenueCloud", "RevPromotionsManagement", "no sales transaction library, pricing "
                      "step, default library or promotion", "run prepare_promotions with the tso flag off"):
            self.assertIn(words, line)

    def test_the_tso_flag_leaves_out_the_setting_that_blocks_the_configurator(self):
        """Exactly one of the two settings steps runs, and they differ in that one field."""
        self.assertEqual({t: w for t, w in self.guards().items() if "settings" in t},
                         {"deploy_promotions_settings": f"not {self.TSO}", "deploy_promotions_settings_tso": self.TSO})

        def fields(task):
            file, = (REPO / self.cfg["tasks"][task]["options"]["path"]).rglob("*-meta.xml")
            return {e.tag.split("}")[1]: e.text for e in ET.parse(file).getroot()}

        every = fields("deploy_promotions_settings")
        self.assertEqual(every.pop("enableGlobalPromotionsForRevenueCloud"), "true")
        self.assertEqual(fields("deploy_promotions_settings_tso"), every)
        self.assertEqual(set(every.values()), {"true"})

    def test_no_flag_turns_promotions_on(self):
        self.assertNotIn("promotions", " ".join(self.cfg["project"]["custom"]))

    def test_nothing_shipped_carries_the_step_the_default_library_or_the_blocking_switch(self):
        """The step needs a library that only prepare_promotions_default makes, and the switch blocks the
        configurator until that flow has run."""
        for folder, pattern, words in (
                ("force-app", "*.expressionSet*", ["PromotionExecution"]), ("unpackaged", "*.expressionSet*", ["PromotionExecution"]),
                ("unpackaged", "*.settings-meta.xml", [mod.DEFAULT_LIBRARY_FIELD, "enableGlobalPromotionsForRevenueCloud"]),
                ("orgs", "*.json", [mod.DEFAULT_LIBRARY_FIELD, '"enableGlobalPromotionsForRevenueCloud"'])):
            files = [f for f in (REPO / folder).rglob(pattern) if "post_promotions_settings" not in f.parts]
            if (folder, pattern) != ("unpackaged", "*.expressionSet*"):
                self.assertTrue(files, folder)
            for file in files:
                text = file.read_text()
                self.assertFalse([w for w in words if w in text], file)


if __name__ == "__main__":
    import pytest

    sys.exit(pytest.main(["-q", __file__]))
