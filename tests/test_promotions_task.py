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

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

from tasks import rlm_promotions as mod  # noqa: E402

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
        data = json.loads((REPO / "scripts/promotions/promotion.example.json").read_text())
        self.assertTrue(all(k in data for k in mod.REQUIRED_KEYS))

    def test_payload(self):
        body = mod.build_payload(DEFN, {"id": "p1", "name": "Prod", "code": "PC"},
                                 {"id": "m1", "name": "SM"}, {"id": "l1", "name": "Lib"})
        rule = body["rules"][0]
        self.assertEqual(rule["templateName"], "GetRewardsBasedOnSellingModel")
        reward = rule["rewardConfiguration"][0]["rewardDetailsList"][0]
        self.assertEqual((reward["discountType"], reward["discountValue"]), ("AmountOff", 5))
        self.assertEqual(body["promotionDetails"]["ruleLibrary"]["id"], "l1")


class FlowTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = str(Path(self.tmp.name) / "d.json")
        Path(self.path).write_text(json.dumps(DEFN))
        self.state = Path(self.path + ".00Dorg.state.json")

    def tearDown(self):
        self.tmp.cleanup()

    def task(self, promos, applied=None, libs=None, absent=(), refresh=None, org_id="00Dorg", **options):
        t = mod.ManagePromotions.__new__(mod.ManagePromotions)
        t.options = dict(definition=self.path, **options)
        t.logger = mock.Mock()
        t.calls = []
        t.org_config = SimpleNamespace(username="u", org_id=org_id)
        t.project_config = SimpleNamespace(project__package__api_version="68.0")
        libs = [{"Id": "l1", "Name": "Lib"}] if libs is None else libs

        def api(method, path, **kw):
            t.calls.append((method, path, kw.get("json")))
            if path.endswith("/describe"):
                return resp({}, 404 if any(path.split("/")[-2] == a for a in absent) else 200)
            if path == "/query/":
                q = kw["params"]["q"]
                if "FROM RuleLibrary" in q:
                    return resp({"records": libs})
                if "FROM Product2" in q:
                    return resp({"records": [{"Id": "p1", "Name": "Prod", "ProductCode": "PC"}]})
                if "FROM ProductSellingModel" in q:
                    return resp({"records": [{"Id": "m1", "Name": "SM"}]})
                if "FROM Promotion " in q:
                    name = q.split("Name = '")[1].split("'")[0]
                    return resp({"records": [dict(r) for r in promos if r["Name"] == name]})
                if "FROM QuoteLineItem " in q:
                    return resp({"records": [{"Id": "li1"}]})
                if "FROM QuoteLineItemRecommendation" in q:
                    return resp({"records": applied or []})
            if method == "POST" and path.endswith("/promotions"):
                promos.append({"Id": "new1", "Name": "P", "IsActive": False})
                return resp({"promotionDetails": {"id": "new1"}})
            if method == "PATCH":
                pid = path.rsplit("/", 1)[1]
                for r in promos:
                    if r["Id"] == pid:
                        r["IsActive"] = kw["json"]["IsActive"]
                return resp(None, 204)
            if path.endswith("refreshQuoteRecommendations"):
                return resp(refresh or [{"isSuccess": True, "outputValues": {"refreshStatus": "SUCCESS"}}])
            raise AssertionError((method, path))

        t._api = api
        return t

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
        self.assertEqual([c[1] for c in self.writes(t)], ["/actions/standard/refreshQuoteRecommendations"])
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
        self.assertEqual([c[1] for c in self.writes(t)], ["/actions/standard/refreshQuoteRecommendations"])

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

    def test_describe_error_other_than_404_is_not_absence(self):
        t = self.task([], operation="apply")
        real = t._api
        t._api = lambda m, p, **kw: resp({}, 503) if p.endswith("/describe") else real(m, p, **kw)
        with self.assertRaisesRegex(Exception, "HTTP 503"):
            t._run_task()

    def test_zero_or_several_rule_libraries_refused(self):
        with self.assertRaisesRegex(Exception, "found 0"):
            self.task([], libs=[], operation="apply")._run_task()
        two = [{"Id": "l1", "Name": "A"}, {"Id": "l2", "Name": "B"}]
        with self.assertRaisesRegex(Exception, "found 2"):
            self.task([], libs=two, operation="apply")._run_task()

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


if __name__ == "__main__":
    unittest.main()
