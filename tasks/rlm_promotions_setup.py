"""Give Unified Promotions a working default on an org: a library, the pricing step and the default setting.

NOT part of any default build flow: only the on-demand flows prepare_promotions_default and prepare_promotions run these
tasks, the second one not with the tso flag on. Skill and runbook: skills/promotions/SKILL.md.

With "Promotions for Transactions" on, the product configurator opens only when the org has a default promotions
library on the sales transaction context. The pricing step is what makes promotions reach a price, and the page
refuses to save a default pricing procedure without it. The three tasks make that state, in this order, and each
one writes no promotions setup when its part is already right:

  1. CreatePromotionsTransactionLibrary: the library RLM_SalesTransactionPromotions, on RLM_SalesTransactionContext.
  2. ManagePromotionExecutionStep: the Promotion Execution step, added to the pricing procedure on the org. The
     shipped procedure never has it, because the step needs the library. Pricing is offline while the procedure
     is saved. ``operation: remove`` takes the step out again, whichever library it names.
  3. SetDefaultPromotionsLibrary: the one settings field that names the default library.

None of them replaces a promotions setup it did not make: another default library that is on the org, or a
Promotion Execution step that names another library, stops each task before it writes. So does an org where
Promotions for Transactions is off; only the removal works there.

All of it works on one procedure: the default pricing procedure selected on the Revenue Settings page, or the shipped
one when none is selected. CheckDefaultPricingProcedure runs first in both flows, and each setup task and the removal
ask the same first. A label that names no procedure or more than one, a procedure without the step the Promotion
Execution step goes after, one that does not resolve a name that step reads or writes, or a selected one not on
RLM_SalesTransactionContext (the context the flow makes its library on), is refused before any promotions setup is
written; so is a save the overlay task would refuse (its own read-only checks run first). A procedure that already
holds the current steps, active and saved after the library was made, needs no save: it is not checked against the
library or the flow's context, and nothing is written to it. The question opens a page
in a browser. On a scratch org whose user must set a new password, the sign-in sets one first, as in every browser step here.
"""
import json
import subprocess
import sys
from pathlib import Path
from typing import Dict, List, Optional, Tuple

# Import before CumulusCI: cumulusci replaces the tasks package path.
from tasks.soql_utils import option_flag, option_text, project_api_version, soql_quote
from tasks.rlm_promotions import (DEFAULT_LIBRARY_FIELD, LIBRARY_NAME, LIBRARY_USAGE_TYPE, PROCEDURE_OPTION, STEP_ACTION,
                                  TRANSACTION_LIBRARY, CommandException, CreatePromotionsRuleLibrary,
                                  PromotionsProcedureApi, TaskOptionsError, step_libraries, step_library)
from tasks.rlm_configure_product_discovery_settings import deploy_field, read_settings
from tasks.robot_utils import check_urllib3_for_robot, robot_results_dir, scratch_org_arguments
from tasks.rlm_expression_set_connect import ApplyExpressionSetOverlay, existing_step_differences

TRANSACTION_CONTEXT = "RLM_SalesTransactionContext"
# (mapping name, tag name) on the sales transaction context. All of them are needed: a library that lacks one is
# not complete.
TRANSACTION_TAG_MAPPINGS = (
    ("activityStartDate", "StartDate"), ("currencyISOCode", "CurrencyIsoCode"), ("accountId", "Account"),
    ("contactId", "BillToContact"), ("cartLineProductId", "Product"), ("cartLineProductCategoryId", "ProductCategory"),
    ("productSellingModel", "ProductSellingModel"), ("cartLineItemId", "LineItem"),
    ("shouldEvaluatePromotions", "ShouldEvaluatePromotions__std"),
    ("cartLineCouponCode", "SalesTransactionItemCouponCode__std"), ("productBundleRootId", "RootItemProduct"),
)
LINE_REWARDS = "Line Rewards"  # the evaluation group the platform makes with the library, for line promotions
LINE_REWARDS_METHOD = "FirstEligiblePromotion"
DEFAULT_SUITE = "robot/rlm-base/tests/setup/read_default_pricing_procedure.robot"
OVERLAY = Path(__file__).resolve().parents[1] / "datasets" / "expression_set_overlays" / "promotion_execution.json"
TRANSACTIONS_SETTING = "enableGlobalPromotionsForRevenueCloud"
REMOVE_COMMAND = "cci task run remove_promotion_execution_step --org <org>"
FLOW_COMMAND = "cci flow run prepare_promotions_default --org <org>"
TSO_WARNING = ("The tso flag is on. Before this org is used as a template source, take the step out again: "
               + REMOVE_COMMAND)


def read_default_pricing_procedure(org_config, repo_root: str,
                                   unchanged: str = "This task changed no promotions setup.") -> str:
    """Label of the org's default pricing procedure, "" when none is selected. Read in a browser from the Revenue
    Settings page, because no metadata names it. Raises when the page could not be read, with ``unchanged`` last in
    the message. Selects and saves nothing there; the sign-in sets a new password when Salesforce asks the user of a
    scratch org for one."""
    check_urllib3_for_robot(task_name="read_default_pricing_procedure")
    root = Path(repo_root)
    out = robot_results_dir(root / "robot/rlm-base/results", Path(DEFAULT_SUITE))
    result = subprocess.run([sys.executable, "-m", "robot", "--variable", f"ORG_ALIAS:{org_config.username}",
                             *scratch_org_arguments(org_config), "--outputdir", str(out), str(root / DEFAULT_SUITE)], cwd=str(root), capture_output=True, text=True)
    answer = out / "default-pricing-procedure.txt"
    if result.returncode != 0 or not answer.is_file():
        raise CommandException("The org's default pricing procedure could not be read from the Revenue Settings page (see "
                               f"{out / 'log.html'}). {unchanged}")
    return answer.read_text(encoding="utf-8").strip()


def step_references(step: Dict) -> set:
    """Names a step reads or writes: its criteria's source fields and the values of its Parameter parameters."""
    params = (step.get("customElement") or {}).get("parameters") or []
    criteria = (step.get("advancedCondition") or {}).get("criteria") or []
    return ({p.get("value") for p in params if p.get("type") == "Parameter"}
            | {c.get("sourceFieldName") for c in criteria}) - {None, ""}


def _kind(step: Dict) -> tuple:
    return step.get("stepType") or None, step.get("actionType") or None, step.get("parentStep") or None


def foreign_steps(wanted: List[Dict], steps: List[Dict]) -> List[str]:
    """Steps with the name of a step this flow writes that are another element: another step type or action, or under
    another parent. The setup and the removal act only on the elements the flow writes."""
    kinds = {step["name"]: _kind(step) for step in wanted}
    return [s["name"] for s in steps if s.get("name") in kinds and _kind(s) != kinds[s["name"]]]


def context_refusal(procedure: str, library: Optional[Dict], definition: Optional[Dict], made_later=False) -> str:
    """Why this flow cannot set up ``procedure``, "" when it can. The platform saves a Promotion Execution step only
    with a library on the procedure's context, and this flow makes its library on TRANSACTION_CONTEXT: so the library
    must be on it, and so must the procedure in ``definition``, a Connect graph (None: not read). No library (None)
    passes only when ``made_later``, for the steps that run before the flow makes it. Every context row of the
    graph must be an object with a name in non-empty text before any is compared, so a match beside another row
    refuses; two such names pass when one is the transaction context. A graph or a library that is not an object
    gets the same refusal."""
    if library is None and not made_later:
        return (f"Rule library {TRANSACTION_LIBRARY} is not on this org. Run create_promotions_transaction_library "
                "first.")
    if library is not None and (not isinstance(library, dict)
                                or library.get("ContextDefinitionName") != TRANSACTION_CONTEXT):
        where = library.get("ContextDefinitionName") if isinstance(library, dict) else None
        where = where if isinstance(where, str) and where else "no readable context"  # other data is never shown
        return (f"Rule library {TRANSACTION_LIBRARY} is on {where}, not on {TRANSACTION_CONTEXT}, which this flow makes "
                "it on; this flow completes an existing Draft and changes no other library. Delete that library and run "
                "the flow again if it can be deleted: one that a pricing procedure names, or that ever held a compiled "
                "promotion, cannot be (skills/promotions/references/post-spin-runbook.md#delete-by-hand). Otherwise "
                "this flow cannot set promotions up on this org: leave that library in place and use manage_promotions "
                "on its own, with ruleLibraryName.")
    if definition is None:
        return ""
    rows = definition.get("contextDefinitions") if isinstance(definition, dict) else None
    rows = rows if isinstance(rows, list) else []
    have = [c.get("name") if isinstance(c, dict) else None for c in rows]
    if not all(isinstance(name, str) and name for name in have):
        have = []  # a row that is not an object, or a name that is not non-empty text: no name could be read
    if TRANSACTION_CONTEXT in have:
        return ""
    where = (f"the context definition {', '.join(sorted(have))}" if have and all(have)
             else "no context definition whose name could be read")
    return (f"{procedure} is on {where}, not on {TRANSACTION_CONTEXT}, "
            + (f"which rule library {TRANSACTION_LIBRARY} is on" if library
               else f"which this flow makes rule library {TRANSACTION_LIBRARY} on")
            + ". The platform saves a Promotion Execution step only with a library on the procedure's context, so a "
            "save would fail and leave the procedure inactive, and this flow cannot set it up. Select a pricing "
            f"procedure on {TRANSACTION_CONTEXT}, or a copy of one, on the Revenue Settings page and run the flow again.")


class SetupRefused(CommandException):
    """A refusal of this flow's own checks on a procedure read: its text says what to do. ``reason`` is that text
    without the note on what the run changed."""

    def __init__(self, reason: str, note: str):
        super().__init__(f"{reason} {note}")
        self.reason = reason


class PromotionsSetupTask(PromotionsProcedureApi, ApplyExpressionSetOverlay):
    """What the tasks share: reading the org's libraries, default library and pricing procedure."""

    task_options = dict(PROCEDURE_OPTION)
    _saving = False  # True while the save's cycle runs: by its fresh read the procedure is switched off
    _refused_before_patch: Optional[Exception] = None  # a refusal after the save's fresh read, before any PATCH
    _read_fresh = False  # True once the save's merge has the fresh read after the switch-off
    _patch_sent = False  # True once the save has sent, or tried to send, its definition PATCH
    _was_active = True  # whether the version the save works on was active before the run
    _dry_run = False  # the save's dry_run: it switches nothing off and writes nothing
    _activate_after = True  # the save's activate_after_apply: false leaves the procedure plans it switched off inactive
    _library_rows: Optional[List[Dict]] = None  # the promotions libraries as read at the start of the run
    _library_made_later = False  # True for steps 1 and 8, which run before the flow makes its library
    _health_unread = False  # True once the engine's read of the procedure's health after a failure has failed

    def _unchanged_note(self) -> str:
        """How a refusal ends when the recovery is confirmed: at the save's fresh read the procedure is off (switched
        off, or already off before the run), so say so and how to switch it on again; before that, that nothing
        changed; in a dry run, that nothing was written. Any recovery not confirmed by a read in this run ends with
        _not_confirmed_note instead."""
        if not self._saving:
            return "This task changed no promotions setup."
        if self._dry_run:
            return ("This was a dry run, so nothing was written: the procedure and its procedure plans are as they "
                    "were before the run.")
        if not self._was_active:
            return ("The procedure was inactive before this run and stays inactive. No change to its steps was sent, "
                    "so the 'may have partially applied' and 'half-written' lines above do not apply: no re-import is "
                    "needed.")
        return ("The procedure is inactive, so pricing with it stops until it is active again. No change to its "
                "steps was sent, so the 'may have partially applied' and 'half-written' lines above do not apply: no "
                f"re-import is needed. To activate it again unchanged, run {self._activate_command()}. "
                + ("The run restores the procedure plans it switched off, unless a restore command for a procedure "
                   "plan is printed above: run that too." if self._activate_after else
                   "With activate_after_apply false this run leaves the procedure plans it switched off inactive too: "
                   "run the restore command printed above for each, or check any whose state was not read."))

    def _not_confirmed_note(self) -> str:
        """How a refusal ends when a write of the recovery, or the read after it, failed: one text, whatever the
        state before the run, since no read in this run shows the state after the last write."""
        return ("The state of the procedure version and of the procedure plans that use it is not confirmed: check "
                "both before reading any price. No change to its steps was sent, so the 'may have partially applied' "
                "and 'half-written' lines above do not apply: no re-import is needed. Only if the version was active "
                f"before this run and reads inactive now, run {self._activate_command()}. Check each procedure plan "
                "that uses the procedure, and activate any this run switched off: "
                "skills/promotions/references/post-spin-runbook.md.")

    def _activate_command(self) -> str:
        return ("python3 skills/expression-sets/scripts/activate_expression_set.py --target-org <sf_alias_or_username> "
                f"--expression-set {self._pricing_procedure()} --version <the ExpressionSetVersion Id in the "
                "DEACTIVATED line above> --activate --no-cascade --confirm (without --no-cascade it would also "
                "activate other plan versions that use it)")

    def _refuse_foreign_steps(self, steps: List[Dict]):
        """Raise when a step has the name of one this flow writes but is another element: no task adds its own then,
        removes that one or sets the default. Asked by the merge every save builds its definition with, on each read
        it builds from, and before any write by every setup task on the procedure it reads."""
        wanted = json.loads(OVERLAY.read_text(encoding="utf-8"))["addSteps"]
        foreign = foreign_steps(wanted, steps)
        if foreign:
            raise SetupRefused(
                f"{self._pricing_procedure()} has a step named {', '.join(foreign)} that is not the one this flow "
                "writes (another step type, action or parent), so this flow neither adds its own nor removes that one. "
                "Rename that step in the pricing procedure builder, move it out of ApplyPromotions if it sits under "
                "it, and run the task again.", self._unchanged_note())

    def _refuse_other_context(self, definition: Optional[Dict] = None):
        """Raise when this flow's library, as read at the start of the run, or the procedure in ``definition``, a
        Connect graph, is not on the context the flow makes the library on (context_refusal). Asked by steps 1 and 8
        before they write, and by the merge of every save that adds the step, on each graph it reads."""
        refusal = context_refusal(self._pricing_procedure(), self._our_library(), definition, self._library_made_later)
        if refusal:
            raise SetupRefused(refusal, self._unchanged_note())

    def _apply_overlay(self, definition: Dict, overlay: Dict) -> Dict:
        """The overlay task's merge, which adds and discards steps by name, refused on a version with a step of this
        flow's name that is another element, and, for an add, on a procedure not on RLM_SalesTransactionContext.
        Both reads a save builds from go through it: the preflight's and the fresh one after the switch-off."""
        self._read_fresh = self._saving
        versions = definition.get("versions") or []
        if versions:
            version = self._find_version(versions, self._overlay_version_api_name(overlay))
            self._refuse_foreign_steps(version.get("steps") or [])
        if overlay.get("addSteps"):
            self._refuse_other_context(definition)
        return super()._apply_overlay(definition, overlay)

    def _patch_expression_set_via_connect(self, es_id: str, payload: Dict) -> Dict:
        self._patch_sent = True
        return super()._patch_expression_set_via_connect(es_id, payload)

    def _report_procedure_health(self, *args, **kwargs):
        try:
            return super()._report_procedure_health(*args, **kwargs)
        except Exception:
            self._health_unread = True
            raise

    def _run_connect_mutation(self, **kwargs):
        self._saving, self._refused_before_patch, self._read_fresh, self._patch_sent = True, None, False, False
        self._health_unread = False
        self._was_active = bool(kwargs["esv"].get("IsActive"))
        self._dry_run, self._activate_after = bool(kwargs["dry_run"]), bool(kwargs["activate_after"])
        mutate = kwargs["mutate"]

        def mutate_noting_a_refusal():
            # A refusal after the fresh read and before the PATCH (the merge's, a missing placement anchor, or the
            # schema check of the merged graph) sent no change: it is kept for the handler below.
            try:
                mutate()
            except Exception as exc:
                if self._read_fresh and not self._patch_sent:
                    self._refused_before_patch = exc
                raise

        kwargs["mutate"] = mutate_noting_a_refusal
        try:
            super()._run_connect_mutation(**kwargs)
        except Exception as exc:
            # A restore that fails after a refusal raises its own error, with the refusal only as the cause, which
            # the terminal does not show: the refusal's words go into this error, with only the class of the
            # restore's error, which it is chained from.
            refusal = self._refused_before_patch
            if refusal is not None and exc is not refusal and exc.__cause__ is refusal:
                raise CommandException(f"The recovery after this refusal failed as well ({type(exc).__name__}). "
                                       f"{self._reason(refusal)} {self._not_confirmed_note()}") from exc
            esv = kwargs["esv"]
            if exc is refusal and esv.get("IsActive") and kwargs["activate_after"] and not kwargs["dry_run"]:
                self._reactivate_unchanged(esv["Id"], exc)
            if exc is refusal and self._health_unread:
                raise CommandException(f"The read of the procedure's health after this refusal failed. "
                                       f"{self._reason(exc)} {self._not_confirmed_note()}") from exc
            if exc is refusal and not self._was_active and not isinstance(exc, SetupRefused):
                # The merge's own refusal (a missing placement anchor) and the schema check's carry no note: say
                # what state it left.
                raise CommandException(f"{self._reason(exc)} {self._unchanged_note()}") from exc
            raise
        finally:
            self._saving = False

    @staticmethod
    def _reason(refusal: Exception) -> str:
        return refusal.reason if isinstance(refusal, SetupRefused) else str(refusal)

    def _reactivate_unchanged(self, version_id: str, refusal: Exception):
        """A refusal after the save's fresh read, before the PATCH, sent no change: the version the run switched off
        is unchanged, so it is activated again before the refusal is raised. The cycle has restored the procedure plans
        it switched off with a write and no read: only the health read above shows them, so the message keeps its plan
        lines. When that read failed, this returns and the caller says the state is not confirmed."""
        reason = self._reason(refusal)
        try:
            self._set_version_active(version_id, True, False)
            self._wait_for_version_state(version_id, True)
        except Exception as failed:
            raise CommandException(f"The reactivation after this refusal failed ({type(failed).__name__}). {reason} "
                                   f"{self._not_confirmed_note()}") from failed
        if self._health_unread:  # the plans it restored are not confirmed: the caller says so
            return
        raise CommandException(f"{reason} The procedure is active again, unchanged: no change to its steps was sent, "
                               "so for the ExpressionSetVersion the 'may have partially applied', 'DEACTIVATED', 'still "
                               "INACTIVE' and 'half-written' lines above, and its restore command there, do not apply: "
                               "no re-import is needed. A line above about a ProcedurePlanDefinitionVersion (still "
                               "inactive, or its state not read) still applies: run the command printed for it, or check "
                               "that plan, before reading any price.") from refusal

    def _refuse_unsavable(self, version: Dict, steps: List[Dict]) -> Tuple[Optional[Dict], str]:
        """The overlay the add saves and why, (None, "") when the step is in and right and nothing is saved. Raises
        when that save would fail, before any write: so every setup task asks this first; the removal does not. A
        failed save leaves the procedure inactive. The checks: a step of another element with one of this flow's
        names, a part of the step or a changed one,
        a missing anchor step, a name the procedure does not resolve, and
        then the read-only checks the save itself runs (placement and versions): one function for both. The
        preflight's merge asks the context definition, on the graph it reads."""
        self._refuse_foreign_steps(steps)
        overlay, why = self._planned_save(version, steps)
        if overlay is None:
            return None, ""
        have = {s.get("name") for s in steps}
        for anchor in [(step.get("placement") or {}).get("afterStep") for step in overlay["addSteps"]]:
            if anchor and anchor not in have:
                raise CommandException(
                    f"{self._pricing_procedure()} has no step {anchor}, which the Promotion Execution step goes "
                    "after, so this flow cannot place it there. Add the step to that procedure by hand: "
                    "skills/promotions/references/promotion-execution-and-side-panel.md. "
                    "This task changed no promotions setup.")
        # A name resolves when it is a variable of the version, or a name a step already in it reads or writes: that
        # proves the bound context definition supplies it (context tags are not in the version's variables).
        variables = (getattr(self, "_version_variables", None) or []) + overlay.get("addVariables", [])
        known = {v.get("name") for v in variables}
        for step in steps:
            known |= step_references(step)
        missing = sorted(set().union(*(step_references(step) for step in overlay["addSteps"])) - known)
        if missing:
            raise CommandException(
                f"{self._pricing_procedure()} does not resolve {', '.join(missing)}, which the Promotion Execution step "
                "reads or writes: no variable of its version and no step parameter or condition in it was found to use "
                "them. A save could fail and leave the procedure inactive, so add the step to that procedure by hand: "
                "skills/promotions/references/promotion-execution-and-side-panel.md. "
                "This task changed no promotions setup.")
        procedure = self._pricing_procedure()
        try:  # no org in the messages: the save's own run names it
            self._preflight_save(dict(overlay, expressionSetApiName=procedure), procedure, True, None)
        except TaskOptionsError as exc:
            raise CommandException(f"The save of the Promotion Execution step into {procedure} would be refused: "
                                   f"{exc} This task changed no promotions setup.") from exc
        return overlay, why

    def _planned_save(self, version: Dict, steps: List[Dict]) -> Tuple[Optional[Dict], str]:
        wanted = json.loads(OVERLAY.read_text(encoding="utf-8"))
        problems = self._problems(wanted, steps)
        if problems:
            raise CommandException(
                f"{self._pricing_procedure()} has a part of the promotions step, or a changed one: {'; '.join(problems)}. "
                f"Take it out ({REMOVE_COMMAND}), then run the flow again ({FLOW_COMMAND}). This task changed no promotions setup.")
        if problems is None:
            return wanted, ""
        library = self._our_library()
        why = self._why_save_again(version, library) if library else "its library is not made yet"
        if not why:
            return None, ""
        # Without the placement: the step is there, and a person may have put another one before it.
        return dict(wanted, addSteps=[{k: v for k, v in s.items() if k != "placement"} for s in wanted["addSteps"]]), why

    @staticmethod
    def _problems(wanted: Dict, steps: List[Dict]) -> Optional[List[str]]:
        """None when no wanted step is there, [] when all are and are right, else what is missing or different."""
        have = {s.get("name"): s for s in steps}
        if not any(step["name"] in have for step in wanted["addSteps"]):
            return None
        problems = []
        for step in wanted["addSteps"]:
            if step["name"] not in have:
                problems.append(f"{step['name']} is missing")
            elif existing_step_differences(step, have[step["name"]]):
                problems.append(f"{step['name']} differs")
        return problems

    def _why_save_again(self, version: Dict, library: Dict) -> str:
        if not version.get("IsActive"):
            return "it is not active"
        row = self._query(f"SELECT LastModifiedDate FROM ExpressionSetVersion WHERE Id = {soql_quote(version['Id'])}")[0]
        # Both are REST date-times in UTC with one format, so they compare as text.
        return "it was last saved before the library was made" if row["LastModifiedDate"] < library["CreatedDate"] else ""

    def _libraries(self) -> List[Dict]:
        """The org's promotions libraries. One read, before any write, decides: every check of the run compares with
        it, the save's fresh read after the switch-off too, so no query runs inside the save. Step 8 reads again to
        verify what it made. A library another person replaces during the run is not seen."""
        if self._library_rows is None:
            rows = self._query("SELECT Id, ApiName, Name, ContextDefinitionName, CreatedDate FROM "
                               f"RuleLibrary WHERE UsageType = '{LIBRARY_USAGE_TYPE}' ORDER BY CreatedDate")
            self._library_rows = [row for row in rows if isinstance(row, dict)]  # a row that is not one is no library
        return self._library_rows

    def _our_library(self) -> Optional[Dict]:
        return next((l for l in self._libraries() if l.get("ApiName") == TRANSACTION_LIBRARY), None)

    def _ours_is_complete(self, lib: Dict) -> bool:
        return self._is_complete(lib, [name for name, _ in TRANSACTION_TAG_MAPPINGS])

    def _require_library(self) -> Dict:
        lib = self._our_library()
        if not lib or not self._ours_is_complete(lib):
            raise CommandException(f"Rule library {TRANSACTION_LIBRARY} is {'not complete' if lib else 'not on this org'}. "
                                   "Run create_promotions_transaction_library first. This task changed no promotions setup.")
        return lib

    def _refuse_unfit_org(self, steps: List[Dict]) -> str:
        """The org's default library ("" when none). Raises when the org has a promotions setup this flow did not
        make, or has promotions switched off. Every setup task asks this first; the removal does not. A name that is this flow's own is never one, also while its library is not on the org."""
        default = self._default_library()
        if default not in ("", TRANSACTION_LIBRARY, LIBRARY_NAME):
            if any(l.get("ApiName") == default for l in self._libraries()):
                raise CommandException(
                    f"This org's default promotions library is {default}, which this flow did not make, so the flow "
                    "leaves it alone. To keep it, use manage_promotions on its own. To replace it, first take its "
                    "Promotion Execution step out of every procedure that carries it, not only "
                    f"{self._pricing_procedure()} (skills/promotions/references/post-spin-runbook.md#switch-promotions-off); "
                    "then switch Promotions for Transactions off on the Revenue Settings page, which clears the default, "
                    "and run prepare_promotions again. This task changed no promotions setup.")
            self.logger.info("The default promotions library is set to %s, which is not on this org; it will be replaced.",
                             default)
        others = [(s["name"], ", ".join(step_libraries(s))) for s in steps
                  if s.get("actionType") == STEP_ACTION and set(step_libraries(s)) != {TRANSACTION_LIBRARY}]
        if others:
            raise CommandException(
                f"{self._pricing_procedure()} already runs promotions from another library: "
                + ", ".join(f"step {name} names {library or 'none'}" for name, library in others)
                + ". To keep it, use manage_promotions on its own. To replace it, take that step out "
                f"({REMOVE_COMMAND} takes out one that has this flow's step names; any other goes in the pricing "
                "procedure builder) and run the flow again. This task changed no promotions setup.")
        settings = read_settings(self.org_config.username, str(self.project_config.repo_root),
                                 "IndustriesUnifiedPromotions", "Unified Promotions")
        if settings.get(TRANSACTIONS_SETTING) != "true":
            # Measured: with the step in the procedure, prices keep the discount while promotions are hidden; and
            # pricing keeps failing with a library that was made while this setting was off.
            raise CommandException(f"{TRANSACTIONS_SETTING} is off, so promotions are switched off on this org. To set "
                                   "them up, run deploy_promotions_settings first. This task changed no promotions setup.")
        return default


class CheckDefaultPricingProcedure(PromotionsSetupTask):
    """Name the procedure the setup works on, and refuse one this flow cannot set up, before a flow writes (on demand).
    Returns its API name as pricing_procedure, which the flows pass to each later step."""

    task_options = {}
    _library_made_later = True

    def _run_task(self):
        self.api = project_api_version(self.project_config, TaskOptionsError)
        self._refuse_unsavable(*self._procedure())
        self._refuse_other_context()  # also when nothing is saved: step 8 asks it so
        self.return_values = {"pricing_procedure": self._pricing_procedure()}


class CreatePromotionsTransactionLibrary(PromotionsSetupTask, CreatePromotionsRuleLibrary):
    """Create the promotions rule library on the sales transaction context with its Active version, or reuse it."""

    _library_made_later = True

    def _run_task(self):
        self.api = project_api_version(self.project_config, TaskOptionsError)
        self._pricing_procedure()
        if not self._sobject_exists("RuleLibrary"):
            raise CommandException("RuleLibrary is not available on this org; see the promotions skill, Org prerequisites.")
        version, steps = self._procedure()
        self._refuse_foreign_steps(steps)  # first: the other refusals' advice assumes the steps are this flow's
        self._refuse_unfit_org(steps)
        self._refuse_unsavable(version, steps)
        self._refuse_other_context()  # the rule step 1 asks
        lib = self._our_library()
        if lib and self._ours_is_complete(lib):
            self.logger.info("Reusing rule library %s (Active version with every tag mapping); nothing changed",
                             TRANSACTION_LIBRARY)
            return
        created = None if lib else self._create()  # the Id the create returned, kept for the strategy write
        lib = lib or created
        versions = self._versions(lib["Id"])
        if not versions or versions[0]["Status"] != "Draft":
            raise CommandException(
                f"Library {TRANSACTION_LIBRARY} has {'an Active version without every tag mapping' if versions else 'no version'}. "
                "This task never edits an Active library or deletes one; delete it in Setup and rerun.")
        self._finish(lib, versions[0], TRANSACTION_TAG_MAPPINGS)
        self._library_rows = None  # the read-back reads the library again
        lib = self._our_library()
        if not lib or not self._ours_is_complete(lib):
            raise CommandException(f"After this step {TRANSACTION_LIBRARY} has no Active version with every tag mapping.")
        self.logger.info("Verified by query: rule library %s is Active with its %d tag mappings", TRANSACTION_LIBRARY,
                         len(TRANSACTION_TAG_MAPPINGS))
        if created:  # only a library this run made; a reused one keeps its evaluation groups
            self._first_eligible_line_rewards(created["Id"])

    def _first_eligible_line_rewards(self, library_id: str):
        """Set the library's Line Rewards group to FirstEligiblePromotion and read it back. The platform makes it
        Stacked, which gave a line both of two coupon promotions; FirstEligiblePromotion gave one."""
        soql = ("SELECT Id, EvaluationMethod FROM PromotionExecutionEvalGrp "
                f"WHERE RuleLibraryId = {soql_quote(library_id)} AND Name = {soql_quote(LINE_REWARDS)}")
        rows = self._query(soql)
        if len(rows) != 1:
            raise CommandException(f"Expected one evaluation group {LINE_REWARDS} on {TRANSACTION_LIBRARY}, "
                                   f"found {len(rows)}. A rerun reuses the library and does not set it; set "
                                   f"{LINE_REWARDS} to {LINE_REWARDS_METHOD} by hand.")
        try:
            self._check(self._api("PATCH", f"/sobjects/PromotionExecutionEvalGrp/{rows[0]['Id']}",
                                  json={"EvaluationMethod": LINE_REWARDS_METHOD}), f"Set {LINE_REWARDS} evaluation")
        except CommandException as exc:
            raise CommandException(f"{exc} A rerun reuses the library and does not set it; set it by hand.") from exc
        after = self._query(soql)
        if not after or after[0].get("EvaluationMethod") != LINE_REWARDS_METHOD:
            raise CommandException(f"After this step the {LINE_REWARDS} group of {TRANSACTION_LIBRARY} evaluates "
                                   f"{after[0].get('EvaluationMethod') if after else 'nothing'}, "
                                   f"not {LINE_REWARDS_METHOD}. A rerun reuses the library and does not set it; "
                                   "set it by hand.")
        self.logger.info("Read back: the %s group of %s evaluates %s", LINE_REWARDS, TRANSACTION_LIBRARY,
                         LINE_REWARDS_METHOD)

    def _create(self) -> Dict:
        if not self._query(f"SELECT DeveloperName FROM ContextDefinition WHERE DeveloperName = '{TRANSACTION_CONTEXT}'"):
            raise CommandException(f"Context definition {TRANSACTION_CONTEXT} is missing; the org needs the base build "
                                   "(prepare_rlm_org) first. This task changed no promotions setup.")
        body = self._check(self._api("POST", "/sobjects/RuleLibrary", json={
            "Name": TRANSACTION_LIBRARY, "ApiName": TRANSACTION_LIBRARY, "UsageType": LIBRARY_USAGE_TYPE,
            "ContextDefinitionName": TRANSACTION_CONTEXT}), "Create rule library") or {}
        if not body.get("id"):
            raise CommandException(f"Create rule library {TRANSACTION_LIBRARY} returned no id. If it is on the org, "
                                   "delete it and rerun, so that its Line Rewards group is set to FirstEligiblePromotion.")
        self.logger.info("Created rule library %s on %s", TRANSACTION_LIBRARY, TRANSACTION_CONTEXT)
        return {"Id": body["id"], "ApiName": TRANSACTION_LIBRARY}


class ManagePromotionExecutionStep(PromotionsSetupTask):
    """Add the Promotion Execution step to the org's pricing procedure, or remove it (on demand)."""

    task_options = {
        "operation": {"description": "add (default) or remove.", "required": False},
        **PROCEDURE_OPTION,
        "max_wait_seconds": ApplyExpressionSetOverlay.task_options["max_wait_seconds"],
        "poll_interval_seconds": ApplyExpressionSetOverlay.task_options["poll_interval_seconds"],
    }

    def _load_overlay(self) -> dict:
        return self._overlay

    def _save(self, overlay: Dict):
        """Run the overlay task's deactivate, write, verify, activate cycle with ``overlay``."""
        procedure = self._pricing_procedure()
        self._overlay = dict(overlay, expressionSetApiName=procedure)
        self.options["expression_set_api_name"] = procedure
        self.options["overlay_file"] = OVERLAY.name  # only named in the overlay task's log
        self.logger.info("Pricing is offline until %s is active again (a few minutes).", procedure)
        ApplyExpressionSetOverlay._run_task(self)

    def _run_task(self):
        operation = (option_text(self.options.get("operation"), "operation", TaskOptionsError) or "add").lower()
        if operation not in ("add", "remove"):
            raise TaskOptionsError(f"operation must be add or remove, got {operation!r}")
        self._wait_options()
        self.api = project_api_version(self.project_config, TaskOptionsError)
        wanted = json.loads(OVERLAY.read_text(encoding="utf-8"))
        if operation == "remove":
            self._remove([step["name"] for step in wanted["addSteps"]])
        else:
            self._add(wanted)

    # --- add --------------------------------------------------------------------------------------
    def _add(self, wanted: Dict):
        procedure = self._pricing_procedure()
        version, steps = self._procedure()
        self._refuse_foreign_steps(steps)  # first: the other refusals' advice assumes the steps are this flow's
        self._refuse_unfit_org(steps)
        self._require_library()
        overlay, why = self._refuse_unsavable(version, steps)
        if overlay is None:
            self.logger.info("%s already runs promotions from %s and is active; nothing changed",
                             procedure, TRANSACTION_LIBRARY)
            self._warn_template_source()
            return
        if why:
            self.logger.info("%s already has the step, but %s; saving it once more.", procedure, why)
        self._save(overlay)
        version, steps = self._procedure()
        if self._problems(wanted, steps) != [] or not version.get("IsActive"):
            raise CommandException(f"After this step {procedure} is not active with the promotions step in it.")
        self.logger.info("Read back: %s is active and runs promotions from %s", version.get("ApiName"), TRANSACTION_LIBRARY)
        self._warn_template_source()

    def _warn_template_source(self):
        if option_flag(getattr(self.project_config, "project__custom__tso", None), "tso", TaskOptionsError):
            self.logger.warning(TSO_WARNING)

    # --- remove -----------------------------------------------------------------------------------
    def _remove(self, names: List[str]):
        procedure = self._pricing_procedure()
        version, steps = self._procedure()
        self._refuse_foreign_steps(steps)  # before the overlay task's checks, which would name only their symptom
        kept = {s.get("name") for s in steps} - set(names)
        present = [s["name"] for s in steps if s.get("name") in names]
        if present:
            self._save({"expressionSetApiName": procedure, "removeSteps": [{"name": n} for n in present]})
        elif not version.get("IsActive"):
            # An earlier remove was stopped after its write and before the activation.
            self.logger.info("The step is already out of %s, which is not active; activating it.", procedure)
            self._set_version_active(version["Id"], True, False)
            self._wait_for_version_state(version["Id"], True)
        else:
            self.logger.info("%s has no promotions step of this flow; nothing changed", procedure)
        version, steps = self._procedure()
        left = [s["name"] for s in steps if s.get("name") in names]
        lost = sorted(kept - {s.get("name") for s in steps})  # the read-back asks for every other step too
        if left or lost or not version.get("IsActive"):
            raise CommandException(f"After this step {procedure} "
                                   + (f"still has {', '.join(left)}." if left else
                                      f"has lost {', '.join(lost)}, which this flow did not write." if lost
                                      else "is not active."))
        self.logger.info("Read back: %s is active without the promotions step", version.get("ApiName"))
        others = [s["name"] for s in steps if s.get("actionType") == STEP_ACTION]
        if others:
            self.logger.warning("%s has another Promotion Execution step, which stays: %s. Prices keep its discounts. Take it "
                                "out in the pricing procedure builder before you switch Promotions for Transactions off.",
                                procedure, ", ".join(others))
            return
        self.logger.info("Take the step out of any other procedure that has it first "
                         "(skills/promotions/references/post-spin-runbook.md#switch-promotions-off). Then, if Promotions "
                         "for Transactions is on, switch it off on the Revenue Settings page. Until then the page refuses "
                         "to save %s as the default, and promotions give no discount.", procedure)


class SetDefaultPromotionsLibrary(PromotionsSetupTask):
    """Name the flow's library as the org's default promotions library, once the procedure runs it (on demand)."""

    def _run_task(self):
        self.api = project_api_version(self.project_config, TaskOptionsError)
        procedure = self._pricing_procedure()
        version, steps = self._procedure()
        self._refuse_foreign_steps(steps)
        default = self._refuse_unfit_org(steps)
        self._require_library()
        if not version.get("IsActive") or not any(s.get("actionType") == STEP_ACTION for s in steps):
            raise CommandException(f"{procedure} is not active with a Promotion Execution step that names "
                                   f"{TRANSACTION_LIBRARY}. Run add_promotion_execution_step first. This task changed no promotions setup.")
        if default == TRANSACTION_LIBRARY:
            self.logger.info("The default promotions library is already %s; nothing changed", TRANSACTION_LIBRARY)
            return
        username, cwd = self.org_config.username, str(self.project_config.repo_root)
        before = read_settings(username, cwd)
        self.logger.info("Product Discovery settings before the deploy: %s", before)
        deploy_field(DEFAULT_LIBRARY_FIELD, TRANSACTION_LIBRARY, "the default promotions library", username, cwd, self.api)
        after = read_settings(username, cwd)
        wanted = {**before, DEFAULT_LIBRARY_FIELD: TRANSACTION_LIBRARY}
        wrong = [f"{field} is {after.get(field) or 'empty'}, expected {wanted.get(field) or 'empty'}"
                 for field in sorted({*wanted, *after}) if after.get(field, "") != wanted.get(field, "")]
        if wrong:
            raise CommandException("The default promotions library was deployed, but the Product Discovery settings are not "
                                   f"as expected: {'; '.join(wrong)}. The values from before are in the log above.")
        self.logger.info("Read back: the default promotions library is %s, and no other setting changed", TRANSACTION_LIBRARY)
