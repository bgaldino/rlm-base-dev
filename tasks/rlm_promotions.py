"""Create, activate, apply and revert one Unified Promotion on an existing org (manual, post-spin).

NOT part of any default build flow (only the on-demand prepare_promotions flow runs it): populated
rule libraries and Promotion rows are post-spin data, so promotion setup is a manual step run once
per org after the spin.
Skill and runbook: skills/promotions/SKILL.md.

Chain (apply): resolve ids from the definition file -> create the promotion with the Global
Promotions Management create API (compiles the rule into the rule library) -> activate -> optionally
deactivate named incumbents -> optionally refresh quote recommendations -> verify. A rerun reuses the
promotion that already carries the definition's name. Revert switches the promotion off only if apply
activated it and reactivates only the incumbents apply recorded in <definition>.<org id>.state.json (one
file per org, so a definition reused on another org never reads this org's record). With no state file,
-o reactivate "<names>" (or none) reactivates the named incumbents only; -o deactivate_promotion true
also switches the promotion off. A revert with quote_id refreshes the quote and reprices the whole quote with
Force, then fails if an adjustment of the promotion is left on it; it does both even when an earlier revert already
undid everything (not in a dry run). Each switch it makes is read back, and one that does not hold raises with
the record kept (none with -o reactivate). It skips the reprice while the promotion stays active (it was active before apply, or -o reactivate
without -o deactivate_promotion kept it on), or once it is deleted. With quote_id the library is the one the Promotion Execution step of the pricing procedure
names: the one selected on the Revenue Settings page (read in a browser), the shipped one when none is. The procedure
must have an active version in effect.
"""
import html
import json
import re
import time
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional

# Import before CumulusCI: cumulusci replaces the tasks package path.
from tasks.soql_utils import option_flag, option_text, project_api_version, soql_quote
from tasks.rlm_configure_product_discovery_settings import read_settings
from tasks.rlm_expression_set_connect import ExpressionSetConnectBase, executing_version, select_version
from tasks.rlm_configure_revenue_settings import DEFAULT_PRICING_PROCEDURE

try:
    import requests
    from cumulusci.tasks.salesforce import BaseSalesforceTask
    from cumulusci.core.exceptions import CommandException, TaskOptionsError
except ImportError:  # pragma: no cover - offline test environment
    requests = None
    BaseSalesforceTask = object
    CommandException = Exception
    TaskOptionsError = Exception

REQUEST_TIMEOUT = 120
LIBRARY_USAGE_TYPE = "GlobalPromotionsForRLM"
LIBRARY_NAME = "GlobalPromotionsManagement"  # the name the Setup home step "Create Rule Library" uses
LIBRARY_CONTEXT = "ExtendedCartEligiblePromotion"
TRANSACTION_LIBRARY = "RLM_SalesTransactionPromotions"  # made by tasks/rlm_promotions_setup.py; the flow's default library
DEFAULT_LIBRARY_FIELD = "promoRuleLibraryNameOrgValue"  # Product Discovery settings field; holds a library's ApiName
# (mapping name, tag name): the subset of the Setup home mappings that usage type GlobalPromotionsForRLM accepts,
# plus productSellingModel, which the GetRewardsBasedOnSellingModel template needs and which only a custom __c
# tag can supply on an extended context definition.
LIBRARY_TAG_MAPPINGS = (
    ("cartLineProduct", "cartLineProduct"), ("cartLineProductId", "cartLineProductId"),
    ("cartLineProductCode", "cartLineProductCode"),
    ("cartLineProductStockKeepingUnit", "cartLineProductStockKeepingUnit"),
    ("cartLineProductCategory", "cartLineProductCategory"), ("cartLineProductCategoryId", "cartLineProductCategoryId"),
    ("cartLineItemId", "cartLineItemId"), ("currencyISOCode", "currencyISOCode"),
    ("activityStartDate", "activityStartDate"), ("sourceLocation", "sourceLocation"),
    ("sourceLocationId", "sourceLocationId"), ("engagementChannelId", "engagementChannelId"),
    ("engagementChannel", "engagementChannel"), ("contactId", "contactId"), ("accountId", "accountId"),
    ("contactLastName", "contactLastName"), ("contactEmail", "contactEmail"),
    ("cartLineCouponCode", "cartLineCouponCode__std"), ("shouldEvaluatePromotions", "shouldEvaluatePromotions__std"),
    ("productSellingModel", "productSellingModel__c"),
)
REQUIRED_MAPPINGS = ("accountId", "contactId", "productSellingModel")
DEFAULT_PROCEDURE = "RLM_DefaultPricingProcedure"  # the shipped one; the setup works on it when none is selected
STEP_ACTION = "PromotionExecution"
PRICING_TYPE = "PricingProcedure"  # ExpressionSet.InterfaceSourceType of a pricing procedure
# A revert reprices only after it has switched the promotion off (and reset the state file, when it has one).
REPRICE_AGAIN = ("The promotion is already reverted. Fix what stops the quote from repricing and rerun the same "
                 "revert with quote_id, or leave the quote as it is: it keeps the discount until it is repriced with Force.")
REPRICE_POLLS = 30  # Quote.CalculationStatus reads after the Force reprice, REPRICE_POLL_SECONDS apart
REPRICE_POLL_SECONDS = 5
OPERATIONS = ("apply", "revert", "status")
DISCOUNT_TYPES = ("AmountOff", "PercentageOff")
REQUIRED_KEYS = ("name", "promotionCode", "productCode", "sellingModel", "discountType", "discountValue")


def load_definition(path: str, exc=ValueError) -> Dict:
    """Read and check the definition file; refuse unknown shapes before any request."""
    try:
        data = json.loads(Path(path).read_text())
    except (OSError, ValueError) as err:
        raise exc(f"Cannot read definition {path}: {err}")
    if not isinstance(data, dict):
        raise exc(f"Definition {path} must be a JSON object")
    missing = [k for k in REQUIRED_KEYS if data.get(k) in (None, "")]
    if missing:
        raise exc(f"Definition is missing: {', '.join(missing)}")
    if data["discountType"] not in DISCOUNT_TYPES:
        raise exc(f"discountType must be one of {DISCOUNT_TYPES}, got {data['discountType']!r}")
    value = data["discountValue"]
    if isinstance(value, bool) or not isinstance(value, (int, float)) or value <= 0:
        raise exc("discountValue must be a positive number")
    if data["discountType"] == "PercentageOff" and value > 100:
        raise exc("discountValue for PercentageOff must be at most 100")
    names = data.get("deactivateOnApply", [])
    if not isinstance(names, list) or not all(isinstance(n, str) and n.strip() for n in names):
        raise exc("deactivateOnApply must be a list of non-empty promotion names")
    if data["name"].casefold() in {n.casefold() for n in names}:
        raise exc("deactivateOnApply must not contain the promotion's own name")
    priority = data.get("priorityNumber", 1)
    if isinstance(priority, bool) or not isinstance(priority, (int, float)) or priority != int(priority):
        raise exc("priorityNumber must be a whole number")
    for key in ("startDateTime", "endDateTime"):
        if key in data:
            try:
                datetime.fromisoformat(str(data[key]).replace("Z", "+00:00"))
            except ValueError:
                raise exc(f"{key} must be an ISO-8601 date-time, got {data[key]!r}")
    if "currencyIsoCode" in data and not re.fullmatch(r"[A-Z]{3}", str(data["currencyIsoCode"])):
        raise exc("currencyIsoCode must be a three-letter ISO code such as USD")
    return data


def state_path(definition_path: str, org_id: str) -> Path:
    """Where apply records what it changed: next to the definition, one file per org, so a revert on the same
    org reads it and a revert on another org never does."""
    return Path(f"{definition_path}.{org_id}.state.json")


def shown_path(path: Path, org_id: str) -> str:
    """A state file's path for a message or the log, without the org's id: both are kept."""
    return str(path).replace(org_id, "<org_id>")


def _state_file(path: Path, org_id: str, text: Optional[str] = None) -> Optional[str]:
    """Write `text` to the state file, or read it (None when there is none). The system's own error quotes the
    path, so neither the message nor a chained traceback keeps it."""
    try:
        if text is None:
            return path.read_text() if path.exists() else None
        path.write_text(text)
    except OSError as err:
        raise CommandException(f"State file {shown_path(path, org_id)} cannot be {'read' if text is None else 'written'}: "
                               f"{err.strerror}") from None


def read_state(path: Path, org_id: str) -> Optional[Dict]:
    """The state apply recorded, None when there is none; an unreadable file is an error, never overwritten."""
    try:
        recorded = _state_file(path, org_id)  # text, as written: bytes would let json guess an encoding
        if recorded is None:
            return None
        data = json.loads(recorded)
        return {"deactivated": [str(n) for n in data["deactivated"]], "activated": bool(data["activated"]),
                "promotion": data.get("promotion")}
    except (ValueError, KeyError, TypeError) as err:
        raise CommandException(f"State file {shown_path(path, org_id)} is unreadable ({err}); fix or delete it")


def write_state(path: Path, org_id: str, name: str, state: Dict) -> None:
    out = {k: v for k, v in state.items() if k != "promotion"}
    _state_file(path, org_id, json.dumps(dict(out, promotion=name), indent=2))


def state_for(path: Path, org_id: str, name: str) -> Optional[Dict]:
    """read_state, refusing a file that records a different promotion than the definition names."""
    state = read_state(path, org_id)
    if state and state["promotion"] not in (None, name):
        raise CommandException(f"State file {shown_path(path, org_id)} belongs to promotion {state['promotion']!r}, "
                               f"not {name!r}; use the matching definition or delete it")
    return state


def build_payload(defn: Dict, product: Dict, model: Dict, library: Dict) -> Dict:
    """The create body: one SimpleProduct reward on one selling model (template GetRewardsBasedOnSellingModel)."""
    start = defn.get("startDateTime", "2026-01-01T00:00:00.000Z")
    end = defn.get("endDateTime", "2099-01-01T00:00:00.000Z")
    ref = {"id": product["id"], "name": product["name"], "productCode": product["code"]}
    details = {
        "additionalFieldValues": {"attributes": {}},
        "currencyIsoCode": defn.get("currencyIsoCode", "USD"),
        "description": defn.get("description", ""),
        "displayName": defn.get("displayName", defn["name"]),
        "name": defn["name"],
        "isAutomatic": bool(defn.get("isAutomatic", False)),
        "isEmailActivated": False,
        "priorityNumber": int(defn.get("priorityNumber", 1)),
        "promotionCode": defn["promotionCode"],
        "promotionEligibility": {
            "eligibleCoupons": [
                {"couponCode": defn["promotionCode"], "status": "Active", "startDateTime": start, "endDateTime": end}
            ],
            "eligibleProducts": [dict(ref, productType="SimpleProduct", stockKeepingUnit=product["code"])],
        },
        "ruleLibrary": {"id": library["id"], "name": library["name"]},
        "startDateTime": start,
        "endDateTime": end,
    }
    if details["isAutomatic"]:  # the platform refuses a coupon on an automatic promotion
        del details["promotionCode"], details["promotionEligibility"]["eligibleCoupons"]
    rule = {
        "eventConfiguration": [],
        "journalType": "Customer Purchase",
        "priority": 1,
        "rewardConfiguration": [
            {
                "scope": "SimpleProduct",
                "scopeDetails": [ref],
                "doNotDefineRewards": False,
                "rewardDetailsList": [
                    {
                        "productSellingModel": {"id": model["id"], "name": model["name"]},
                        "discountType": defn["discountType"],
                        "discountValue": defn["discountValue"],
                    }
                ],
                "childItems": [],
                "type": "PSMDiscount",
                "isPrimaryReward": False,
            }
        ],
        "ruleName": defn.get("ruleName", f"{defn['promotionCode']}_Rule"),
        "templateName": "GetRewardsBasedOnSellingModel",
    }
    return {"promotionDetails": details, "rules": [rule]}


def step_libraries(step: Dict) -> List[str]:
    """Every library value a Promotion Execution step names, in order; [] when it names none."""
    params = (step.get("customElement") or {}).get("parameters") or []
    return [html.unescape(p.get("value") or "").strip("'\"") for p in params if p.get("name") == "RuleLibrary"]


def step_library(step: Dict) -> str:
    """The first library a Promotion Execution step names, "" when it names none."""
    return next(iter(step_libraries(step)), "")


def place_error(body) -> str:
    """The error code and message of a Place answer, never the rest of it (it can carry record values). Only a
    string is shown, the message cut to 300 characters."""
    if isinstance(body, dict):
        errors = body.get("errorResponse") or ([body] if body.get("errorCode") or body.get("message") else [])
    else:
        errors = body
    errors = errors if isinstance(errors, list) else [errors] if isinstance(errors, dict) else []
    def text(value, default):
        return value[:300] if isinstance(value, str) and value else default
    said = [f"{text(e.get('errorCode'), 'no code')}: {text(e.get('message'), 'no message')}"
            for e in errors if isinstance(e, dict)]
    return "; ".join(said) or "no error code or message in the answer"


class PromotionsOrgApi(BaseSalesforceTask):
    """REST helpers shared by the promotions tasks (callers set self.api to the project API version)."""

    # --- HTTP -------------------------------------------------------------------------------------
    def _api(self, method: str, path: str, **kwargs):
        url = f"{self.org_config.instance_url}/services/data/v{self.api}{path}"
        headers = {"Authorization": f"Bearer {self.org_config.access_token}", "Content-Type": "application/json"}
        return requests.request(method, url, headers=headers, timeout=REQUEST_TIMEOUT, **kwargs)

    def _query(self, soql: str) -> List[Dict]:
        records: List[Dict] = []
        resp = self._api("GET", "/query/", params={"q": soql})
        while True:
            if resp.status_code >= 400:
                raise CommandException(f"Query failed ({resp.status_code}): {resp.text[:300]}  [{soql[:120]}]")
            body = resp.json()
            records.extend(body.get("records", []))
            more = body.get("nextRecordsUrl")
            if body.get("done", True) or not more:
                return records
            resp = self._api("GET", more.split(f"/services/data/v{self.api}", 1)[-1])

    def _check(self, resp, what: str):
        """Fail on an HTTP error or a 200 whose body reports success false."""
        if resp.status_code >= 400:
            raise CommandException(f"{what} failed ({resp.status_code}): {resp.text[:500]}")
        try:
            body = resp.json() if resp.text else None
        except ValueError:
            return None
        if isinstance(body, dict) and body.get("success") is False:
            raise CommandException(f"{what} reported success=false: {resp.text[:500]}")
        return body

    def _sobject_exists(self, name: str) -> bool:
        status = self._api("GET", f"/sobjects/{name}/describe").status_code
        if status not in (200, 404):
            raise CommandException(f"Describe {name} answered HTTP {status}; cannot tell whether it exists")
        return status == 200

    def _mappings(self, api_name: str, version: str) -> List[str]:
        path = f"/connect/context-rules/context-tag-mappings/rule-library-api-name/{api_name}/version-number/{version}"
        body = self._check(self._api("GET", path), f"Read tag mappings of {api_name}") or {}
        return [m.get("mappingName") for m in body.get("ruleLibraryTagMappings", [])]

    def _versions(self, library_id: str) -> List[Dict]:
        return self._query(
            "SELECT Id, VersionNumber, Status FROM RuleLibraryVersion "
            f"WHERE RuleLibraryId = {soql_quote(library_id)} ORDER BY VersionNumber DESC"
        )

    def _is_complete(self, lib: Dict, required=REQUIRED_MAPPINGS) -> bool:
        """Active latest version carrying every mapping the promotion create and activate calls need."""
        versions = self._versions(lib["Id"])
        if not versions or versions[0]["Status"] != "Active":
            return False
        have = self._mappings(lib["ApiName"], str(int(float(versions[0]["VersionNumber"]))))
        return all(name in have for name in required)

    def _pick_library(self, libs: List[Dict]) -> List[Dict]:
        """The one selection rule for both tasks: complete libraries first, then ApiName GlobalPromotionsManagement.

        Returns every library left after both preferences, so the caller can count them (one is a pick)."""
        libs = [l for l in libs if self._is_complete(l)] or libs
        return [l for l in libs if l["ApiName"] == LIBRARY_NAME] or libs

    def _default_library(self) -> str:
        """ApiName of the org's default promotions library, "" when none is set; an unreadable setting raises."""
        return read_settings(self.org_config.username, str(self.project_config.repo_root)).get(DEFAULT_LIBRARY_FIELD, "")


# The flows pass the procedure their first step named to each later step, from that step's return value.
PROCEDURE_OPTION = {"pricing_procedure": {
    "description": "Set by the flows, from check_default_pricing_procedure: the API name of the procedure their "
                   "first step named. The task reads the selection again and stops, before it writes, when the two "
                   "differ. Omit when the task runs by itself.",
    "required": False}}


class PromotionsProcedureApi(PromotionsOrgApi, ExpressionSetConnectBase):
    """Reads the pricing procedure on the org, for the tasks that need its Promotion Execution step."""

    _procedure_name = ""  # the procedure the setup works on, read once per run

    def _selected_procedure_label(self) -> str:
        """Label of the default pricing procedure on the Revenue Settings page, "" when none is selected (a browser)."""
        from tasks.rlm_promotions_setup import read_default_pricing_procedure  # that module imports this one
        return read_default_pricing_procedure(self.org_config, str(self.project_config.repo_root))

    def _pricing_procedure(self) -> str:
        """API name of the procedure the setup works on: the one selected on the Revenue Settings page, the shipped one when
        none is selected. Read once per run. Raises, before any write, when the selected label names no pricing
        procedure or more than one."""
        if self._procedure_name:
            return self._procedure_name
        if not getattr(self, "api", None):
            self.api = project_api_version(self.project_config, TaskOptionsError)
        self.logger.info("Reading the default pricing procedure from the Revenue Settings page (a browser, under a minute)")
        label = self._selected_procedure_label()
        if not label:
            self.logger.warning("No default pricing procedure is selected on the Revenue Settings page, and this does not select "
                                "one; quotes do not price until one is. Select %s there once it has the Promotion Execution "
                                "step, or after Promotions for Transactions is off: while it is on, the page refuses a "
                                "procedure without the step.", DEFAULT_PRICING_PROCEDURE)
            return self._same_as_first_step(label, DEFAULT_PROCEDURE)
        # The page offers only pricing procedures on a context definition, so a label is matched among those. The
        # type is on ExpressionSet, not on its definition: InterfaceSourceType PricingProcedure.
        rows = self._query("SELECT ExpressionSetDefinitionId, ExpressionSetDefinition.DeveloperName "
                           "FROM ExpressionSetDefinitionContextDefinition "
                           f"WHERE ExpressionSetDefinition.MasterLabel = {soql_quote(label)}")
        ids = sorted({r.get("ExpressionSetDefinitionId") for r in rows} - {None, ""})
        if ids:
            pricing = {r.get("ExpressionSetDefinitionId") for r in self._query(
                f"SELECT ExpressionSetDefinitionId FROM ExpressionSet WHERE InterfaceSourceType = {soql_quote(PRICING_TYPE)} "
                f"AND ExpressionSetDefinitionId IN ({', '.join(soql_quote(i) for i in ids)})")}
            rows = [r for r in rows if r.get("ExpressionSetDefinitionId") in pricing]
        names = sorted({(r.get("ExpressionSetDefinition") or {}).get("DeveloperName") for r in rows} - {None, ""})
        if len(names) != 1:
            raise CommandException(
                f"The default pricing procedure on the Revenue Settings page is {label}, and "
                + (f"{len(names)} pricing procedures have that label: {', '.join(names)}. Give one of them another "
                   "label" if names else "no pricing procedure on a context definition has that label. Select it again")
                + ", then run this task again. This task changed no promotions setup.")
        self.logger.info("The default pricing procedure is %s (%s)%s", label, names[0],
                         ", the shipped one" if names[0] == DEFAULT_PROCEDURE else "")
        return self._same_as_first_step(label, names[0])

    def _same_as_first_step(self, label: str, name: str) -> str:
        """``name``, kept for the run. Raises when the flow passed the procedure its first step named and it is
        another: the selection changed while the flow ran."""
        first = option_text((getattr(self, "options", None) or {}).get("pricing_procedure"), "pricing_procedure",
                            TaskOptionsError)
        if first and first != name:
            raise CommandException(
                f"The first step of this flow named {first} as the default pricing procedure, but the Revenue Settings "
                f"page selects {label or 'none'}, so this step would set up {name}. The selection changed while the "
                f"flow ran. Select {first} again, or run the flow again from the start. This task changed no promotions setup.")
        self._procedure_name = name
        return name

    def _procedure(self):
        """(version row, steps) of the executing version of the procedure the setup works on."""
        name = self._pricing_procedure()
        es_id = self._get_expression_set_id(name)
        row = self._resolve_version_by_es_id(es_id)
        block = select_version(self._get_expression_set_via_connect(es_id).get("versions"),
                               row.get("ApiName"), row.get("VersionNumber"))
        if block is None:
            raise CommandException(f"Version {row.get('ApiName')} of {name} could not be read.")
        self._version_variables = block.get("variables") or []  # what the setup asks before it saves a step
        return row, block.get("steps") or []


class ManagePromotions(PromotionsProcedureApi):
    """Apply, revert or report one promotion from a definition file (manual; in no default build flow; step 11 of the on-demand prepare_promotions flow)."""

    task_options = {
        "operation": {"description": "apply (default), revert or status.", "required": False},
        "definition": {
            "description": "Path to the promotion definition JSON (see skills/promotions/assets/promotion.example.json).",
            "required": True,
        },
        "quote_id": {
            "description": "Quote to refresh recommendations on and verify against; the library is then the one the "
                           "Promotion Execution step of the default pricing procedure names (read in a browser from "
                           "the Revenue Settings page; the shipped one when none is selected). Revert also reprices the whole "
                           "quote with Force. Omit to skip refresh, reprice and verify.",
            "required": False,
        },
        "reactivate": {
            "description": "Revert only, and only when this org's <definition>.<org id>.state.json written by apply is missing: "
                           "comma-separated incumbent names to reactivate, or 'none'. Refused when the file exists.",
            "required": False,
        },
        **PROCEDURE_OPTION,
        "deactivate_promotion": {
            "description": "Revert with -o reactivate only: also switch the promotion off. Never done otherwise "
                           "without the state file's record that apply switched it on.",
            "required": False,
        },
        "dry_run": {"description": "Resolve and report only; make no change.", "required": False},
    }

    # --- Resolution -------------------------------------------------------------------------------
    def _preflight(self, quote_id: Optional[str], operation: str = "apply"):
        """Report which objects the feature needs; refuse when the creation prerequisites are absent."""
        needed = ["Promotion", "RuleLibrary"] + (["QuoteLineItemRecommendation"] if quote_id else [])
        absent = [n for n in needed if not self._sobject_exists(n)]
        for name in needed:
            self.logger.info("  %s: %s", name, "ABSENT" if name in absent else "present")
        if absent:
            raise CommandException(
                f"Not available on this org: {', '.join(absent)}. This task creates no licence or setting; "
                "see the promotions skill, Org prerequisites."
            )
        if quote_id and operation != "status":  # status only reads; apply and revert refresh the quote
            self._check_quote(quote_id, operation)

    def _check_quote(self, quote_id: str, operation: str):
        """Refuse before any write when the quote has Revenue recommendations switched off (a per-quote gate)."""
        body = self._check(self._api("GET", "/sobjects/Quote/describe"), "Describe Quote") or {}
        if not any(f.get("name") == "IsRevenueRecommendationEnabled" for f in body.get("fields", [])):
            self.logger.info("  Quote.IsRevenueRecommendationEnabled: not on this org; per-quote check skipped")
            return
        rows = self._query(f"SELECT Id, IsRevenueRecommendationEnabled FROM Quote WHERE Id = {soql_quote(quote_id)}")
        if not rows:
            raise CommandException(f"Quote {quote_id} was not found")
        if not rows[0].get("IsRevenueRecommendationEnabled"):
            raise CommandException(
                f"Quote {quote_id} has Revenue recommendations switched off (Quote.IsRevenueRecommendationEnabled "
                "is false), so the refresh would fail after the promotion was changed. Switch it on for this quote, "
                "or pass another quote" + (", or revert without -o quote_id (no refresh)." if operation == "revert"
                                           else "."))

    def _resolve(self, defn: Dict, quote_id: Optional[str] = None):
        """The library, product and selling model. The library is the one the definition names; else, with quote_id,
        the one the Promotion Execution step of the pricing procedure names; else the org's default; else the one
        _pick_library prefers."""
        libs = self._query("SELECT Id, ApiName, Name FROM RuleLibrary WHERE UsageType = 'GlobalPromotionsForRLM'")
        wanted = defn.get("ruleLibraryName")
        default = "" if wanted or quote_id else self._default_library()
        if default:
            libs = [l for l in libs if l["ApiName"] == default]
            if not libs:
                raise CommandException(
                    f"The org's default promotions library is {default}, and no such library is on this org. Run the "
                    "prepare_promotions_default flow, which makes one and sets it, or name a library with "
                    "ruleLibraryName. Nothing was changed.")
        if quote_id and not wanted:
            step = self._step_library()
            libs = [l for l in libs if l["ApiName"] == step]
            if not libs:
                raise CommandException(
                    f"The Promotion Execution step of {self._pricing_procedure()} names rule library {step}, and no such "
                    "promotions library is on this org. Nothing was changed.")
        libs = [l for l in libs if not wanted or l["Name"] == wanted]
        if not wanted and len(libs) > 1:
            libs = self._pick_library(libs)
        if len(libs) != 1:
            raise CommandException(
                f"Expected exactly one promotions rule library (UsageType GlobalPromotionsForRLM"
                f"{', Name ' + wanted if wanted else ''}), found {len(libs)}. Create or name it first (skill, Org prerequisites)."
            )
        if quote_id and not wanted:
            groups = self._query("SELECT EvaluationMethod FROM PromotionExecutionEvalGrp "
                                 f"WHERE RuleLibraryId = {soql_quote(libs[0]['Id'])} AND Name = 'Line Rewards'")
            if any(g.get("EvaluationMethod") == "Stacked" for g in groups):
                # Measured with one and with two coupon promotions on one line: the refresh skipped the
                # line with "Stacked promotion strategy is not supported by this insight step".
                raise CommandException(
                    f"The Line Rewards group of rule library {libs[0]['Name']} is Stacked. With one or two "
                    "promotions on one line the quote recommendation refresh skipped the line under it "
                    "(\"Stacked promotion strategy is not supported by this insight step\"). Set the group's EvaluationMethod to "
                    "FirstEligiblePromotion (runbook, Known limitations). "
                    "Nothing was changed.")
        prods = self._query(f"SELECT Id, Name, ProductCode FROM Product2 WHERE ProductCode = {soql_quote(defn['productCode'])}")
        if len(prods) != 1:
            raise CommandException(f"Expected one Product2 with ProductCode {defn['productCode']!r}, found {len(prods)}")
        models = self._query(f"SELECT Id, Name FROM ProductSellingModel WHERE Name = {soql_quote(defn['sellingModel'])}")
        if len(models) != 1:
            raise CommandException(f"Expected one ProductSellingModel named {defn['sellingModel']!r}, found {len(models)}")
        product = {"id": prods[0]["Id"], "name": prods[0]["Name"], "code": prods[0]["ProductCode"]}
        return (
            {"id": libs[0]["Id"], "name": libs[0]["Name"]},
            product,
            {"id": models[0]["Id"], "name": models[0]["Name"]},
        )

    def _step_library(self) -> str:
        """ApiName of the library the Promotion Execution step of the procedure the setup works on names; raises unless one."""
        procedure = self._pricing_procedure()
        try:
            row, steps = self._procedure()
        except TaskOptionsError as exc:
            if "not found in org" not in str(exc) and "No ExpressionSetVersion found" not in str(exc):
                raise
            raise CommandException(f"{exc} No library prices this quote's promotions, so name one with "
                                   "ruleLibraryName. Nothing was changed.") from exc
        if executing_version([row]) is None:  # the resolver falls back to a version that does not run
            raise CommandException(
                f"{procedure} has no active version in effect now, so its Promotion Execution step prices "
                "nothing. Activate a version, or name a library with ruleLibraryName. Nothing was changed.")
        # A step that names two libraries counts as two, as two steps would.
        names = sorted({n for s in steps if s.get("actionType") == STEP_ACTION
                        for n in (step_libraries(s) or [""])})
        if not names:
            raise CommandException(
                f"{procedure} has no Promotion Execution step, so no library prices this quote's promotions. "
                "Run the prepare_promotions_default flow, which adds it, or name a library with ruleLibraryName. "
                "Nothing was changed.")
        if len(names) != 1 or not names[0]:
            raise CommandException(
                f"The Promotion Execution steps of {procedure} name "
                f"{', '.join(n or 'no library' for n in names)}, not one library. Name the library with "
                "ruleLibraryName. Nothing was changed.")
        return names[0]

    def _other_library(self, promo_id: str, name: str, library: Dict, refuse: bool):
        """A reused promotion stays in the library it was made in, so say when that is not the one resolved now.
        With ``refuse`` (a quote, and the library the pricing step names) stop before any record is changed."""
        rows = self._query(f"SELECT RuleLibraryId, RuleLibrary.Name FROM Promotion WHERE Id = {soql_quote(promo_id)}")
        held = rows[0].get("RuleLibraryId") if rows else None
        if held and held != library["id"] and refuse:
            raise CommandException(
                f"Promotion {name!r} was made in rule library {(rows[0].get('RuleLibrary') or {}).get('Name', held)}, "
                f"not in {library['name']}, which the Promotion Execution step names, so pricing this quote never "
                "applies it. Give the definition a new name and a new promotionCode. Nothing was changed.")
        if held and held != library["id"]:
            self.logger.warning(
                "Promotion %r was made in rule library %s and stays there, not in %s, so pricing that runs %s never "
                "applies it. To have it there, give the definition a new name and a new promotionCode.",
                name, (rows[0].get("RuleLibrary") or {}).get("Name", held), library["name"], library["name"])

    def _promotion(self, name: str) -> Optional[Dict]:
        rows = self._query(f"SELECT Id, Name, IsActive FROM Promotion WHERE Name = {soql_quote(name)}")
        if len(rows) > 1:
            raise CommandException(f"{len(rows)} promotions are named {name!r}; make the name unique")
        return rows[0] if rows else None

    def _set_active(self, promo_id: str, active: bool):
        resp = self._api("PATCH", f"/sobjects/Promotion/{promo_id}", json={"IsActive": active})
        self._check(resp, f"Set IsActive={active} on {promo_id}")

    def _set_and_read_back(self, promo_id: str, active: bool, name: str, recorded: bool):
        """_set_active, then read IsActive back; raise unless a row reads ``active``.
        ``recorded`` says whether a state file keeps the revert's place (not with -o reactivate)."""
        self._set_active(promo_id, active)
        rows = self._query(f"SELECT IsActive FROM Promotion WHERE Id = {soql_quote(promo_id)}")
        if not rows or bool(rows[0].get("IsActive")) != active:
            read = f"still reads IsActive={not active}" if rows else "could not be read back"
            raise CommandException(
                f"Promotion {name!r} ({promo_id}) {read} after it was set to {active}. "
                + ("The revert record still lists it; rerun the same revert." if recorded else
                   "No revert record is kept with -o reactivate; rerun with the same options."))

    # --- Refresh and verify -----------------------------------------------------------------------
    def _refresh(self, quote_id: str):
        ids = [r["Id"] for r in self._query(f"SELECT Id FROM QuoteLineItem WHERE QuoteId = {soql_quote(quote_id)}")]
        if not ids:
            raise CommandException(f"Quote {quote_id} has no lines to refresh")
        resp = self._api(
            "POST", "/actions/standard/refreshQuoteRecommendations",
            json={"inputs": [{"quoteId": quote_id, "quoteLineItemIds": ids}]},
        )
        body = self._check(resp, "refreshQuoteRecommendations")
        row = body[0] if isinstance(body, list) and body else {}
        status = (row.get("outputValues") or {}).get("refreshStatus")
        if not row.get("isSuccess", False) or status != "SUCCESS":
            raise CommandException(f"refreshQuoteRecommendations did not succeed: {json.dumps(row)[:400]}")
        self.logger.info("Refreshed recommendations on %d line(s): %s", len(ids), status)

    def _reprice(self, quote_id: str, promo_id: str):
        """Reprice the whole quote with Force, wait for CompletedWithPricing, and fail if the promotion's adjustment
        is still on it. Measured: revert leaves the adjustment, and the price discounted, until a Force reprice."""
        payload = {"pricingPref": "Force", "taxPref": "Skip", "graph": {"graphId": "revertPromotion", "records": [
            {"referenceId": quote_id, "record": {"attributes": {"type": "Quote", "method": "PATCH", "id": quote_id}}}]}}
        resp = self._api("POST", "/connect/rev/sales-transaction/actions/place", json=payload)
        try:
            body = resp.json() if resp.text else None
        except ValueError:
            body = None
        # Only an answer that says isSuccess true counts; an empty or unreadable one is a failure.
        if (resp.status_code >= 400 or not isinstance(body, dict) or body.get("isSuccess") is not True
                or body.get("errorResponse")):
            raise CommandException(f"Force reprice of quote {quote_id} failed (HTTP {resp.status_code}): "
                                   f"{place_error(body)}. {REPRICE_AGAIN}")
        # The status can read CompletedWithPricing before the reprice starts, so the wait ends only when the
        # status is done and the adjustment is gone.
        status, left = None, []
        for _ in range(REPRICE_POLLS):
            time.sleep(REPRICE_POLL_SECONDS)
            rows = self._query(f"SELECT CalculationStatus FROM Quote WHERE Id = {soql_quote(quote_id)}")
            status = rows[0].get("CalculationStatus") if rows else None
            if status != "CompletedWithPricing":
                left = []
                continue
            left = self._query(
                "SELECT Id, QuoteLineItemId FROM QuoteLinePriceAdjustment "
                f"WHERE QuoteLineItem.QuoteId = {soql_quote(quote_id)} AND AdjustmentSource = 'Promotion' "
                f"AND PriceAdjustmentCauseId = {soql_quote(promo_id)}")
            if not left:
                break
        else:
            if left:
                raise CommandException(
                    f"After the Force reprice quote {quote_id} still has {len(left)} adjustment(s) of promotion "
                    f"{promo_id}, on line(s) {', '.join(sorted({r['QuoteLineItemId'] for r in left}))}. "
                    f"{REPRICE_AGAIN}")
            raise CommandException(f"Quote {quote_id} did not reach CompletedWithPricing after the Force reprice "
                                   f"(last status {status}). {REPRICE_AGAIN}")
        self.logger.info("Repriced quote %s with Force; read back: no adjustment of promotion %s is left",
                         quote_id, promo_id)

    def _refresh_and_reprice(self, quote_id: str, promo: Optional[Dict]):
        self._refresh(quote_id)
        if not promo:
            return
        rows = self._query(f"SELECT IsActive FROM Promotion WHERE Id = {soql_quote(promo['Id'])}")
        if rows and rows[0].get("IsActive"):
            # Inferred, not measured: a reprice keeps an active promotion's adjustment.
            self.logger.info("Promotion %s stays active; no reprice of quote %s",
                             promo["Id"], quote_id)
            return
        self._reprice(quote_id, promo["Id"])

    def _applied(self, quote_id: str) -> List[Dict]:
        return self._query(
            "SELECT QuoteLineItemId, RecommendedPromotionId, Reasoning FROM QuoteLineItemRecommendation "
            f"WHERE QuoteLineItem.QuoteId = {soql_quote(quote_id)} AND Category = 'Promotion' AND Status = 'Applied'"
        )

    # --- Operations -------------------------------------------------------------------------------
    def _run_task(self):
        operation = (option_text(self.options.get("operation"), "operation", TaskOptionsError) or "apply").lower()
        if operation not in OPERATIONS:
            raise TaskOptionsError(f"operation must be one of {OPERATIONS}, got {operation!r}")
        path = option_text(self.options.get("definition"), "definition", TaskOptionsError)
        if not path:
            raise TaskOptionsError("definition is required")
        quote_id = option_text(self.options.get("quote_id"), "quote_id", TaskOptionsError)
        dry_run = option_flag(self.options.get("dry_run"), "dry_run", TaskOptionsError)
        defn = load_definition(path, TaskOptionsError)
        self.api = project_api_version(self.project_config, TaskOptionsError)
        incumbents = list(defn.get("deactivateOnApply", []))
        reactivate = option_text(self.options.get("reactivate"), "reactivate", TaskOptionsError)
        turn_off_explicit = option_flag(self.options.get("deactivate_promotion"), "deactivate_promotion",
                                        TaskOptionsError)
        if reactivate and operation != "revert":
            raise TaskOptionsError("reactivate is only valid with operation revert")
        if turn_off_explicit and not (reactivate and operation == "revert"):
            raise TaskOptionsError("deactivate_promotion is only valid with operation revert and -o reactivate")

        self.logger.info("Promotions %s on the target org (definition %s)%s", operation, path,
                         " [dry run]" if dry_run else "")
        self._preflight(quote_id, operation)
        promo = self._promotion(defn["name"])

        if operation == "status":
            self.logger.info("Promotion %r: %s", defn["name"], promo or "not found")
            if quote_id:
                for row in self._applied(quote_id):
                    self.logger.info("  applied: line %s -> %s | %s", row["QuoteLineItemId"],
                                     row["RecommendedPromotionId"], row["Reasoning"])
            return

        org_id = getattr(self.org_config, "org_id", None)
        if not org_id:
            raise CommandException("Cannot tell this org's id, and the apply record is kept per org; refusing.")
        spath = state_path(path, org_id)
        if operation == "revert":
            self._revert(defn, promo, spath, reactivate, turn_off_explicit, quote_id, dry_run)
            return
        self._apply(defn, promo, incumbents, quote_id, dry_run, spath)

    def _apply(self, defn, promo, incumbents, quote_id, dry_run, spath):
        org_id = self.org_config.org_id
        state = state_for(spath, org_id, defn["name"]) or {"deactivated": [], "activated": False}
        library, product, model = self._resolve(defn, quote_id)
        self.logger.info("Resolved library %s, product %s, selling model %s", library["name"], product["code"], model["name"])
        if promo:  # before the dry run too, so a dry run refuses what the real run refuses
            self._other_library(promo["Id"], defn["name"], library, bool(quote_id and not defn.get("ruleLibraryName")))
        if dry_run:
            self.logger.info("Dry run: would %s promotion %r", "reuse" if promo else "create", defn["name"])
            for name in incumbents:
                other = self._promotion(name)
                now = "not found" if not other else f"IsActive={other['IsActive']}"
                self.logger.info("Dry run: incumbent %r (%s)%s", name, now,
                                 " would be deactivated" if other and other["IsActive"] else " left as is")
            return
        if promo:
            self.logger.info("Reusing existing promotion %s (IsActive=%s); its configuration is not changed", promo["Id"], promo["IsActive"])
            promo_id, active = promo["Id"], promo["IsActive"]
        else:
            resp = self._api("POST", "/global-promotions-management/promotions", json=build_payload(defn, product, model, library))
            body = self._check(resp, "Create promotion") or {}
            promo_id = (body.get("promotionDetails") or {}).get("id")
            if not promo_id:
                raise CommandException(f"Create returned no promotion id: {resp.text[:400]}")
            active = False
            self.logger.info("Created promotion %s (rule compiled into library %s)", promo_id, library["name"])
        if not active:
            self._set_active(promo_id, True)
            state["activated"] = True  # apply switched it on, so revert may switch it off
        write_state(spath, org_id, defn["name"], state)
        for name in incumbents:
            other = self._promotion(name)
            if other and other["IsActive"] and other["Id"] != promo_id:
                self._set_active(other["Id"], False)
                self.logger.info("Deactivated incumbent %r", name)
                if name not in state["deactivated"]:
                    state["deactivated"].append(name)
                write_state(spath, org_id, defn["name"], state)  # after each one, so a later failure is recoverable
        self.logger.info("Recorded in %s: %s", shown_path(spath, org_id), state)
        if not quote_id:
            self.logger.info("No quote_id: refresh and verify skipped. Promotion %s is active.", promo_id)
            return
        self._refresh(quote_id)
        rows = [r for r in self._applied(quote_id) if r["RecommendedPromotionId"] == promo_id]
        if not rows:
            raise CommandException(
                f"Promotion {promo_id} is active but no Applied recommendation names it on quote {quote_id}. "
                "Check the line is promotion-capable and no other promotion wins the line (skill, Matching rules), "
                "and that the library's Line Rewards group is not Stacked (runbook, Known limitations)."
            )
        for row in rows:
            self.logger.info("Applied: line %s | %s", row["QuoteLineItemId"], row["Reasoning"])

    def _revert(self, defn, promo, spath, reactivate, turn_off_explicit, quote_id, dry_run):
        org_id = self.org_config.org_id
        state = state_for(spath, org_id, defn["name"])
        if reactivate:
            if state is not None and (state["deactivated"] or state["activated"]):
                raise CommandException(
                    f"State file {shown_path(spath, org_id)} records an apply; revert without -o reactivate so it is used "
                    "as recorded (delete the file only if it is stale)."
                )
            names = [] if reactivate.lower() == "none" else [n.strip() for n in reactivate.split(",") if n.strip()]
            state = {"deactivated": names, "activated": turn_off_explicit}
            spath = None  # an explicit revert keeps no state file; a rerun only reactivates what is still off
        elif state is None:
            if not promo:
                self.logger.info("Promotion not found and nothing recorded: it was never applied, nothing to revert.")
                return
            raise CommandException(
                f"No state file {shown_path(spath, org_id)} (written by apply on this org). Pass -o reactivate \"<names>\" with the "
                "incumbents apply deactivated (or none) so revert does not guess; add -o deactivate_promotion true "
                "to also switch the promotion off."
            )
        if any(n.casefold() == defn["name"].casefold() for n in state["deactivated"]):
            raise CommandException("The incumbents to reactivate include the promotion itself; refusing.")
        turn_off = bool(promo and promo["IsActive"] and state["activated"])
        if not turn_off and not state["deactivated"]:
            self.logger.info("Nothing to change: the named incumbents are none." if spath is None
                             else "Already reverted: apply left nothing to undo.")
            if spath and state["activated"] and not dry_run:
                # the promotion was switched off by hand; drop the stale flag so a later revert never turns it off
                write_state(spath, org_id, defn["name"], {"deactivated": [], "activated": False})
            if quote_id and not dry_run:
                # so a refresh or reprice that failed after the rollback, or was not asked for, can run
                self._refresh_and_reprice(quote_id, promo)
            return
        if dry_run:
            self.logger.info("Dry run: would %sreactivate %s", "deactivate the promotion and " if turn_off else "", state["deactivated"])
            return
        if turn_off:
            self._set_and_read_back(promo["Id"], False, defn["name"], bool(spath))  # raises with the record kept
            self.logger.info("Deactivated promotion %s; read back inactive", promo["Id"])
            state["activated"] = False
            if spath:
                write_state(spath, org_id, defn["name"], state)  # so a later failure reruns without switching anything off again
        for name in list(state["deactivated"]):
            other = self._promotion(name)
            if other and not other["IsActive"]:
                self._set_and_read_back(other["Id"], True, name, bool(spath))  # raises with the name kept in the record
                self.logger.info("Reactivated incumbent %r; read back active", name)
            state["deactivated"].remove(name)
            if spath:
                write_state(spath, org_id, defn["name"], state)
        if spath:
            write_state(spath, org_id, defn["name"], {"deactivated": [], "activated": False})
        if quote_id:
            self._refresh_and_reprice(quote_id, promo)
        else:
            self.logger.info("No quote_id: a quote that carries this promotion's adjustment keeps the discount until "
                             "it is repriced with Force.")
        self.logger.info("Reverted. The Promotion record is kept; delete it by hand if wanted.")


class CreatePromotionsRuleLibrary(PromotionsOrgApi):
    """Create the promotions rule library with its tag mappings and an Active version, or reuse one (on demand).

    The library on the sales transaction context (TRANSACTION_LIBRARY) is a different one and is never counted here."""

    task_options = {}

    def _finish(self, lib: Dict, version: Dict, mappings=LIBRARY_TAG_MAPPINGS):
        """Add the missing mappings to a Draft version and activate it (a Draft was never usable)."""
        number = str(int(float(version["VersionNumber"])))
        have = self._mappings(lib["ApiName"], number)
        missing = [m for m in mappings if m[0] not in have]
        if missing:
            body = {"contextTagMappings": {"ruleLibraryTagMappingInputList": [
                {"mappingName": m, "tagName": t} for m, t in missing]}}
            path = (f"/connect/context-rules/context-tag-mappings/rule-library-api-name/{lib['ApiName']}"
                    f"/version-number/{number}")
            self._check(self._api("POST", path, json=body), f"Create tag mappings on {lib['ApiName']}")
            self.logger.info("Created %d tag mapping(s) on %s", len(missing), lib["ApiName"])
        self._check(self._api("PATCH", f"/sobjects/RuleLibraryVersion/{version['Id']}", json={"Status": "Active"}),
                    f"Activate version {number} of {lib['ApiName']}")
        self.logger.info("Activated version %s of %s", number, lib["ApiName"])

    def _cart_libraries(self) -> List[Dict]:
        rows = self._query("SELECT Id, ApiName, Name FROM RuleLibrary "
                           f"WHERE UsageType = '{LIBRARY_USAGE_TYPE}' ORDER BY CreatedDate")
        return [l for l in rows if l["ApiName"] != TRANSACTION_LIBRARY]

    def _run_task(self):
        self.api = project_api_version(self.project_config, TaskOptionsError)
        if not self._sobject_exists("RuleLibrary"):
            raise CommandException("RuleLibrary is not available on this org; see the promotions skill, Org prerequisites.")
        libs = self._cart_libraries()
        complete = [l for l in libs if self._is_complete(l)]
        if complete:
            picked = self._pick_library(complete)
            if len(picked) != 1:
                raise CommandException(
                    f"Expected exactly one promotions rule library (UsageType {LIBRARY_USAGE_TYPE}), found "
                    f"{len(picked)} complete ones ({', '.join(l['ApiName'] for l in picked)}) and none has ApiName "
                    f"{LIBRARY_NAME}. manage_promotions could not tell which to use; name one with ruleLibraryName "
                    "(matched against the library Name) and run manage_promotions on its own.")
            self.logger.info("Reusing promotions rule library %s (Active version with the required tag mappings); "
                             "nothing changed", picked[0]["Name"])
        else:
            ours = next((l for l in libs if l["ApiName"] == LIBRARY_NAME), None)
            if ours:
                versions = self._versions(ours["Id"])
                if not versions:
                    raise CommandException(
                        f"Library {LIBRARY_NAME} exists without a version (an earlier create did not finish). "
                        "This task never deletes a library; delete it in Setup and rerun.")
                if versions[0]["Status"] != "Draft":
                    raise CommandException(
                        f"Library {LIBRARY_NAME} exists with an Active version but lacks required tag mappings "
                        f"({', '.join(REQUIRED_MAPPINGS)}). This task never edits an Active library; create a new "
                        "one under another name or fix it in Setup.")
                self.logger.info("Finishing library %s left in Draft by an earlier run", LIBRARY_NAME)
                self._finish(ours, versions[0])
            else:
                ctx = self._query(f"SELECT DeveloperName FROM ContextDefinition WHERE DeveloperName = '{LIBRARY_CONTEXT}'")
                if not ctx:
                    raise CommandException(
                        f"Context definition {LIBRARY_CONTEXT} is missing; run the earlier prepare_promotions steps "
                        "(extend_context_promotions, apply_context_promotions) first.")
                resp = self._api("POST", "/sobjects/RuleLibrary", json={
                    "Name": LIBRARY_NAME, "ApiName": LIBRARY_NAME, "UsageType": LIBRARY_USAGE_TYPE,
                    "ContextDefinitionName": LIBRARY_CONTEXT})
                body = self._check(resp, "Create rule library") or {}
                lib = {"Id": body.get("id"), "ApiName": LIBRARY_NAME}
                versions = self._versions(lib["Id"])
                if not versions:
                    raise CommandException(f"Rule library {LIBRARY_NAME} was created without a version")
                self.logger.info("Created rule library %s", LIBRARY_NAME)
                self._finish(lib, versions[0])
        verified = [l for l in self._cart_libraries() if self._is_complete(l)]
        if not verified:
            raise CommandException("After this step no promotions rule library has an Active version with the "
                                   f"required tag mappings ({', '.join(REQUIRED_MAPPINGS)}).")
        self.logger.info("Verified by query: promotions rule library %s is Active with its tag mappings", verified[0]["Name"])
