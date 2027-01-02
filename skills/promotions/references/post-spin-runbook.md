# Promotions — Post-Spin Runbook (Apply and Revert)

How to set up one promotion on an existing org, prove it, and undo it, and how to switch promotions off again;
[some of the setup stays](#switch-promotions-off). This is a manual step run once
per org after the spin. It is not part of `prepare_rlm_org`, any other flow, a feature flag, a dataset
or a build-harness step, and must not become one. [Repo: cumulusci.yml]
Calls and shapes: [create-apply-verify.md](create-apply-verify.md).
Rules: [matching-and-tie-rules.md](matching-and-tie-rules.md).

## Why setup stays out of builds

Policy: promotion setup stays out of every build. [Repo: cumulusci.yml] The first reason is measured: on a
fresh build the promotions rule library is absent (see Org prerequisites), so a build step would have
nothing to run against; the refresh action was absent too on a build that had no Revenue Insights step (it
stopped at step 23). [Measured: 2026-11-30, 264, partial fresh scratch build]

A second, weaker reason concerns template-based orgs. Populated rule libraries and `Promotion` rows are not
known to survive a spin or clone, so treat them as post-spin data:

| Item | Survives a spin or clone | Evidence |
|------|--------------------------|----------|
| Populated promotions rule library | Not known to (treat as post-spin data) | Below |
| `Promotion` rows and their compiled rules | Not known to (treat as post-spin data) | Below |
| `QuoteRecommendationSummary` and line recommendation rows | Not known to (results of a refresh) | [inferred] |
| The objects themselves (schema) | Depends on the org's licences and settings | Org prerequisites |

On a demo org the promotions rule library and the promotions were created weeks after the org was spun,
and the first recommendation rows weeks after that; a clone's other rule library was empty.
[Measured: 2026-11-10, 264, demo org record dates, not a clone test] Never read rule-library contents,
promotions or recommendation rows as evidence of what a build provisioned; compare schema, licences and
settings instead. [Open: spin an org from a template of an org with a populated promotions library and
count `RuleLibrary` and `Promotion` rows; control: the source org's counts]

## Org prerequisites

The task checks that `Promotion` and `RuleLibrary` are describable (and `QuoteLineItemRecommendation` when a
quote is given), and that a rule library with `UsageType = 'GlobalPromotionsForRLM'` exists. It puts a promotion in:

1. the definition's `ruleLibraryName`, matched against the library Name, when it is given;
2. otherwise, without `quote_id`, the org's default promotions library. It stops before any write when that name is not
   on the org or the settings cannot be read;
3. with `quote_id`, the library the Promotion Execution step of the default pricing procedure names (after the
   setup flow, `RLM_SalesTransactionPromotions`), read as step 1 of the flow reads it. It stops before any write
   when the procedure has no active version in effect or no such step, when its steps (or one step) name more
   than one library, when the named library is not on the org, or when that library's Line Rewards group is
   `Stacked` (step 8);
4. without `quote_id`, on an org with no default, the only library, or of several a complete one first, then the one with ApiName
   `GlobalPromotionsManagement`.

A promotion stays in the library it was made in. When a rerun reuses one from another library, the task warns that
pricing never applies it; with `quote_id` and no `ruleLibraryName` it stops instead, before it changes the
promotion or an incumbent. Either way, give the definition a new name and a new `promotionCode`. The task
creates no licence, setting or library; the `prepare_promotions` flow does that first (next section).
[Repo: tasks/rlm_promotions.py]

**Licence the settings need.** The four settings the flow deploys can be turned on only where the org has
the Global Promotions Management Basic licence (the scratch feature `GlobalPromotionsMgmtBasic`).
[Platform behaviour, traced] None of the four needs the full Unified Promotions licence.
[Platform behaviour, traced] On an org without the Basic licence `deploy_promotions_settings` cannot set
the fields. Whether a Revenue Cloud contract includes the Basic licence is a licensing question this repo
does not answer, so check the org before running the flow on one you did not build from this repo's shapes:

```bash
sf data query -q "SELECT DeveloperName, TotalLicenses FROM PermissionSetLicense WHERE DeveloperName = 'GlobalPromotionsMgmtBasicPsl'" --target-org <sf_alias_or_username>
```

Expect one row; none means the licence is missing.

Measured on one PARTIAL fresh build: the ent-sb0 build shape through the build harness, stopped at
`prepare_rlm_org` step 23 (`prepare_agents`, internal error, reproduced on one resume), so steps 24 onward
(numbered to 37) never ran. Promotions were never set up:

| Check | Result |
|-------|--------|
| `Promotion`, `RuleLibrary` describable | Present; `Promotion` has 0 rows |
| `RuleLibrary.UsageType` picklist | Includes `GlobalPromotionsForRLM`; only a `Dfo` library exists, no promotions library |
| Direct `RuleLibrary` insert with that usage type | Refused ("Cannot create record") |
| `QuoteLineItemRecommendation`, `QuoteRecommendationSummary`, `PromotionProduct` | Absent (not describable) |
| `GET .../global-promotions-management/promotions` | Resource exists (answers input validation, not 404) |
| `refreshQuoteRecommendations` action | Answers "Unsupported action type: REFRESH_QUOTE_RECOMMENDATIONS" |
| Licences | `GlobalPromotionsMgmtBasicPsl` and `RevPromotionsManagementPsl` active; only `PromotionViewer` permission set |

[Measured: 2026-11-30, 264, partial fresh scratch build, stopped at step 23]
After step 26 (`prepare_revenue_settings`, its task `enable_revenue_insights`) switched Revenue Insights
on, a fresh build had the recommendation object and the refresh action [Measured: 2026-12-30, 264, scratch,
one org]; with `tso`, or when the step warns (Playwright is not set up), the build leaves the switch as it
was.
[Repo: cumulusci.yml, tasks/rlm_enable_revenue_insights.py]
[Open: repeat the direct `RuleLibrary` insert and the promotions `GET` on a complete build;
control: the same probes on this partial build. The describe, count and permission-set probes were
repeated: see the paragraph on the 2026-12-21 complete build below]
Given these probes, the task would stop on such a partial build, first at the missing promotions rule library
and, with a quote, at the missing recommendation objects, and report which. [inferred]
On the scratch org used to test the flow, `QuoteLineItemRecommendation` was not describable and
`refreshQuoteRecommendations` answered "Unsupported action type". [Measured: 2026-11-30, 264, scratch org]
The recommendation objects and the refresh come from the Revenue Insights switch in Setup > Revenue Settings.
On a 264 Enterprise scratch build with no Data Cloud, `QuoteLineItemRecommendation` was not describable before
the switch and described after it, and the standard actions then listed `refreshQuoteRecommendations`; switched
off, both went away again, and switched on they came back. The switch turns on without Data Cloud. [Measured:
2026-12-30, 264, scratch, one org] Switching it on doesn't set promotions up: before `prepare_promotions` ran,
the refresh answered `Skipped` with "Global Promotions Revenue Cloud Integration is not enabled on this org".
[Measured: 2026-12-30, 264, scratch, one org] What the apply chain showed on that org: [Apply](#apply).

Each quote has a second gate, `Quote.IsRevenueRecommendationEnabled` (updateable boolean). It must be true:
when false, the refresh answers `isSuccess` true with `refreshStatus` FAILURE and "Revenue recommendations
aren't enabled for this quote". [Measured: 2026-11-30, 264, an org with Revenue Insights on]
Apply and revert with `quote_id` check the field before any write and refuse when it is false (revert can
run without `quote_id` instead, with no refresh); status only reads. The check is skipped on an org
without the field, and the task never sets it. [Repo: tasks/rlm_promotions.py]

The scratch shapes turn on three of the four Unified Promotions settings, all but
`enableGlobalPromotionsForRevenueCloud` (`orgs/README.md` → **The Unified Promotions settings**). A COMPLETE default
build on an org created that way passed. It has the standard permission sets `PromotionViewer`,
`PromotionDesignerBasic` and `DataCloudSegmentAccessForPromotionDesigner`, no `RevPromotionsManagement`, 0 `Promotion`
rows and only a `Dfo` rule library. [Measured: 2026-12-27, 264, enterprise scratch shape, fresh default build through
the build harness] `PromotionProduct` is describable there too. [Measured: 2026-12-27, 264, two Enterprise scratch
orgs with those three settings on] On the same build a person could configure: Configure opened on a bundle, from the
quote line and from the catalog, and an option added there was saved to the quote with its price. The side panel had
no Promotions tab. [Measured: 2026-12-27, 264, the same build, in a browser, as the administrator] It opened from both
places for the build's sales rep too. [Measured: 2026-12-27, 264, the same build, by Login As from the administrator's
session; nothing was saved as that user]

From 2026-12-21 until that one was taken out they turned on all four. A COMPLETE default build from such a shape
differs in two things from the partial build in the table above: `PromotionProduct` is describable, and the standard
permission sets `PromotionDesignerBasic`, `DataCloudSegmentAccessForPromotionDesigner` and `RevPromotionsManagement`
exist beside `PromotionViewer` (the build assigns none of them; `prepare_promotions` assigns the first and the third
to the running user). Re-read and unchanged: `Promotion` and `RuleLibrary` are describable,
`Promotion` has 0 rows, only a `Dfo` rule library exists, and `QuoteLineItemRecommendation` and
`QuoteRecommendationSummary` are absent (that build had no step that switches on Revenue Insights). Not repeated: the direct `RuleLibrary` insert, the promotions
`GET` and the refresh action. The build completed and the quote-to-cash check
(`verify_quote_to_cash`) passed on it, so the settings did not break that check.
[Measured: 2026-12-21, 264, enterprise scratch shape, fresh default build through the build harness]
On a fresh harness build from before that step existed, `QuoteLineItemRecommendation` was not describable
until the switch was turned on by hand. [Measured: 2026-12-30, 264, scratch, one org]
That check goes through the API. In a browser the product configurator was blocked on such a build:
[Open the configurator again](#open-the-configurator-again).

## Setup flow: `prepare_promotions`

On demand only; no other flow, default flag or build-harness step calls it. **Pricing is offline for a few minutes in
step 9**, the first time. If the flow stops, run it again. Every step is safe to rerun; with the `tso` flag on
[it sets up less](#template-orgs):

1. `check_default_pricing_procedure` reads the org's default pricing procedure and logs its name; every later
   step sets promotions up on that procedure, the shipped one (`RLM_DefaultPricingProcedure`) or another.
   [Measured: 2026-12-31, 264, one Enterprise scratch org (fresh harness build), a copy of the shipped procedure
   selected: step 9 put the step into the copy, and a second run left it with one] The
   page shows the procedure's label, and the task finds the one procedure with that label. It stops the flow,
   before any promotions setup is written, when no procedure or more than one has the label (give one another
   label), when the step is not in the procedure yet and it has no step `Applybundlebasedadjustments`, which the
   Promotion Execution step goes after, or when it does not resolve a name the step reads or writes (`IsContracted`,
   `NetUnitPrice` and the others in `datasets/expression_set_overlays/promotion_execution.json`). A name resolves
   when a variable of the version, or a step parameter or condition already in it, uses it (a name used only in a
   formula is not found); a save that fails would leave the procedure inactive. It stops when the library of
   step 8 is on another context definition than `RLM_SalesTransactionContext`, which step 8 makes it on, and
   step 8 stops on that library too. It stops as well when it would save the step into a procedure that is
   not on `RLM_SalesTransactionContext`: the platform saves the step only with a library on the procedure's
   context [Platform behaviour, traced]. A procedure that already holds the current steps (in and right,
   active, saved after the library was made) needs no save, so it is not checked against the library or the
   flow's context, and a rerun of the flow leaves the org's own procedure alone. The save of step 9 asks the
   procedure's context again on each read it builds from, against the library as read at the start of its run
   ([Known limitations](#known-limitations)).
   It stops too when a step has the
   name of a step this flow writes but is another element (another step type, action or parent); the removal
   and step 10 refuse that step as well. The removal takes out the steps that match this flow's on name, step
   type, action and parent, so a group built by hand that matches them is taken out too. The save of step 9
   and of the removal asks again on each read it builds from, its fresh read after switching the procedure off
   included: a step that has become another element by then is refused before the PATCH, and the task activates
   the procedure again, unchanged, before it stops, when it was active before the run
   ([Known limitations](#known-limitations)); the overlay's "may have partially applied" and "half-written"
   lines do not apply then, nor, once it is active again, its "DEACTIVATED" and "still INACTIVE" lines for the
   version (no change to its steps was sent, so no re-import is needed). A line about a procedure plan (still
   inactive, or its state not read) still applies: run the command printed for it, or check that plan. Rename
   such a step, and move it out of `ApplyPromotions` if it sits under it.
   [Repo: tasks/rlm_promotions_setup.py] It runs the checks the save of step 9 runs before its first write,
   through the same code: a part of the step or a changed one, an anchor step that is not at the top level, a
   version with no Rank, or a second active version stops the flow here. A
   procedure that has the whole step unchanged and needs no save is asked none of these.
   On such a procedure add the step by hand
   ([what it needs](promotion-execution-and-side-panel.md#promotion-execution-step-path)).
   An org has three separate selections of a pricing procedure: Product Discovery Settings (list prices),
   Salesforce Pricing Setup (headless calls) and Revenue Settings (quotes and orders); the check reads the
   Revenue Settings one. [Help: "Select a Pricing Procedure"]
   It reads that page in a headless browser, because no metadata names that selection, so it needs what the
   [other browser steps](../../../robot/rlm-base/tests/setup/README.md) need. It selects
   and saves nothing there; on a scratch org whose user must set a new password, the sign-in sets one first.
   With none selected it warns and goes on with the shipped procedure, and the flow does not select one. Once
   the step of step 9 is in the procedure, run `configure_revenue_settings`; while Promotions for Transactions
   is on and the step is absent, the page refuses that save.
   [Measured: 2026-12-29, 264, one Enterprise scratch org: another procedure, none and the shipped one]
2. `deploy_promotions_settings` deploys `IndustriesUnifiedPromotions` settings (Evaluation, ForRevenueCloud,
   ProductCatalogManagement, UnifiedPromotions). The second one, `enableGlobalPromotionsForRevenueCloud`, is not
   in the scratch shapes. From here until step 10 has ended a person cannot open the product configurator.
3. `deploy_promotions_settings_tso` runs in place of step 2 with the `tso` flag on: the same settings without that second one.
4. `assign_org_access` (set `promotions_permission_sets`) assigns the running user `PromotionDesignerBasic`
   (create and manage promotions) and `RevPromotionsManagement` (apply them on a quote or order). An org that
   lacks one, or has no free seat of the licence `PromotionDesignerBasic` needs, is a recorded skip.
   [Measured: 2026-12-21, 264, enterprise scratch shape with the four settings on: both assigned and read back]
   Both were assigned as well in a complete run on a built org whose `enableGlobalPromotionsForRevenueCloud` had been
   turned off first. `RevPromotionsManagement` was back about one second before this step asked for it.
   [Measured: 2026-12-27, 264, one Enterprise scratch build with manufacturing data]
   A complete run on each of two default builds created without the setting assigned both too. This step found the set on
   its only try; on the Enterprise one that was one second after the settings, a timing and not a guarantee. [Measured:
   2026-12-27, 264, one Enterprise and one Developer scratch build]
   The command below, run by itself, assigned both too. [Measured: 2026-12-27, 264, one Enterprise scratch org created
   without the setting, no build on it]
   **Check this step's summary line in the log.** The step asks the org once, and a set that is not there yet is
   skipped while the flow goes on. If the line shows a number above 0 before "not on this org", run the step again;
   it leaves alone what the user already holds [Repo: tasks/rlm_access_assign.py]:

   ```bash
   cci task run assign_org_access --org <cci_alias> -o access_set promotions_permission_sets
   ```

   If the number stays above 0, the org does not have the set the next line names: see
   [Org prerequisites](#org-prerequisites).
5. `extend_context_promotions` creates the context `ExtendedCartEligiblePromotion` by extending the standard
   cart context.
6. `apply_context_promotions` applies the context plan `Promotions`, which adds the attribute
   `CartLineProductSellingModel__c` tagged `productSellingModel__c` (the `__c` suffix is mandatory in an
   extended context).
7. `create_promotions_rule_library` makes a library on the promotions context. `manage_promotions` uses it
   when a definition names it with `ruleLibraryName`, with `quote_id` when the Promotion Execution step names
   it, or without `quote_id` on an org with no default library. It reuses a library of
   usage type `GlobalPromotionsForRLM` that is complete
   (latest version Active, with `accountId`, `contactId` and `productSellingModel` mapped), and otherwise
   creates `GlobalPromotionsManagement` beside any incomplete one. It finishes a Draft it left behind, and
   fails on an incomplete Active library with that name or one without a version (it never edits or deletes
   an Active library). It fails loudly and verifies by query that a complete library exists afterwards.
   With several complete libraries and none named `GlobalPromotionsManagement`, this step fails instead of
   guessing; name one with `ruleLibraryName` and run `manage_promotions` on its own. It never counts the library of
   step 8.
8. `create_promotions_transaction_library` creates `RLM_SalesTransactionPromotions` on
   `RLM_SalesTransactionContext`, with eleven tag mappings, and activates it. It refuses while
   `enableGlobalPromotionsForRevenueCloud` is off. When this run creates the library, it sets the library's
   Line Rewards evaluation group (`PromotionExecutionEvalGrp`) to `FirstEligiblePromotion` and reads it back. For
   a library already on the org it never changes the strategy; it completes one left as an incomplete Draft,
   whose Line Rewards group then stays as it is ([Known limitations](#known-limitations)).
   Cross Line Rewards and Cart Rewards stay `Stacked`. Under
   `Stacked` Line Rewards, two coupon promotions on one line both applied (550 to 400), and with one or two
   promotions the quote recommendation refresh applied none ("Stacked promotion strategy is not supported by
   this insight step"); under `FirstEligiblePromotion` one applied (450) and the refresh named the other
   "less favorable".
   `HighestDiscount` is refused for this library's usage type. [Measured: 2026-12-30, 264, scratch, one org]
9. `add_promotion_execution_step` adds a list group, a filter and the Promotion Execution step to the procedure
   of step 1, after the bundle-based adjustments. The filter leaves out contracted lines and lines priced at the
   last transaction price. The shipped procedure never has the step, because the step needs the library.
10. `set_default_promotions_library` sets the library as the org's default. It deploys that one field of the
    Product Discovery settings, reads the settings back and fails if another field changed.

    Steps 8 to 10 give the org its working default. The flow `prepare_promotions_default` runs step 1 and these
    three by themselves, with the `tso` flag on too. Each of the three reads the procedure of step 1 again, so
    that run by itself it also refuses a label that names no procedure or several. In either flow each of them
    gets the procedure step 1 named and stops before it writes when its own read names another: the selection
    changed while the flow ran. Step 11 does the same when it reads the procedure: with `quote_id` and no
    `ruleLibraryName`. Each one writes no promotions
    setup when its part is right, so a second run does not take pricing offline. Three more things stop each of
    them before it writes: another library on the org is the default, the procedure has a Promotion Execution
    step that names another library, or `enableGlobalPromotionsForRevenueCloud` is off. **In the full flow steps
    2 to 7 have run by then:** the settings, permission sets, context definition and the library of step 7 stay.
    A default that names a library no longer on the org is replaced, and so is `GlobalPromotionsManagement`.
    [Repo: tasks/rlm_promotions_setup.py]
11. `manage_promotions` takes its options by task name, as the flow description in `cumulusci.yml` shows:
    `cci flow run prepare_promotions --org <cci_alias> -o manage_promotions__definition <file>
    [-o manage_promotions__quote_id <id>]`. The definition is required, so a bare flow run fails here, with
    the setup of steps 1 to 10 done. Run the standalone task afterwards for later promotions or a revert.
12. `log_promotions_left_for_spin` runs with the `tso` flag on: it logs what was left out.

### After a rebuild

**A rebuild over the org takes the pricing step out.** `prepare_rlm_org` deploys the shipped procedure. Its step 3
deactivates the shipped procedures' versions before that deploy [Repo: cumulusci.yml]. Run alone on a built org,
`activate_and_deploy_expression_sets` is refused while the shipped version is active ("You can't update the
expression set version ... because it's active") and changes nothing; with that version deactivated first it deployed
[Measured: 2026-12-31, 264, Enterprise scratch org, the task alone]. After a deploy that goes through,
`activate_and_deploy_expression_sets` prints one warning, when the org's default library is the one this flow makes. Discounts stop, the old Promotion adjustment rows stay on the lines, and Configure still
opens. The next save of the default procedure on the Revenue Settings page is refused, which leaves the org without
one ([why](promotion-execution-and-side-panel.md#what-the-default-does-to-pricing-and-revenue-settings)). The task
`configure_revenue_settings` makes no such save while the page already shows the procedure. Run
`prepare_promotions_default` again once the build has ended. [Measured: 2026-12-28, by a save of the
shipped steps over the procedure, and 2026-12-29, by the two expression set steps of the build, with the warning and the
second run of the flow; 264, one Enterprise scratch org each] [Open: a whole rebuild]

On an org that prices with a procedure of its own, the deploy leaves that procedure and its step alone
[Measured: 2026-12-31, 264, Enterprise scratch org, the deploy task after a hand deactivation: your own
procedure unchanged]. `configure_revenue_settings` keeps it selected: run without a `pricing_procedure` option,
as the build runs it, it reads the page first, and when the page selects a procedure other than the shipped one
it logs a warning that names it, leaves that selection as it is and sets the rest of the page. With none
selected it checks the shipped procedure's context and then tries to select it, as on a fresh build; while
Promotions for Transactions is on, the page refuses that save, since the shipped procedure has no step
(measured above). [Repo: tasks/rlm_configure_revenue_settings.py]
[Open: a whole rebuild over such an org] The same holds where somebody selected another procedure by hand after
the flow ran: that one has the step only if it was added to it; one selected while Promotions for Transactions
was on has it, since the page refuses one without the step then. To switch promotions off later, take the step
out of each procedure that carries it ([switch promotions off](#switch-promotions-off), step 1).

To select the shipped procedure there instead: while Promotions for Transactions is on, the page refuses it
without the step, so clear the selection on the page, run `prepare_promotions_default` (with none selected it
adds the step to the shipped procedure), then `configure_revenue_settings`, which then selects it; quotes do not
price while none is selected. With Promotions for Transactions off, pass the option:

```bash
cci task run configure_revenue_settings --org <cci_alias> -o pricing_procedure "RLM Revenue Management Default Pricing Procedure"
```

### How the libraries are made

Why Python and REST, not an Apex script like the DRO and Configurator libraries: the platform service that
creates the promotions library and its mappings in one call is reachable only from Setup home, and its
Connect routes (`/global-promotions-management/rule-library` and
`/global-promotions-management/context-definition`) answer 404 to POST. [Measured: 2026-11-30, 264,
scratch org] That they are UI-tier-only is [inferred]. The generic routes work, so the task calls them:
POST `/connect/context-definitions`, POST `/sobjects/RuleLibrary`
(a Draft version is created), POST `/connect/context-rules/context-tag-mappings/rule-library-api-name/<api>/
version-number/<n>`, then PATCH the `RuleLibraryVersion` to Active. A Python task also reuses the
describe, query and verify helpers of `manage_promotions`, and the existing DRO scripts only `System.debug`
errors, which this setup must not. The usage type accepts only a subset of the mapping names; the task keeps
the accepted subset and maps `productSellingModel` to the custom tag. [Repo: tasks/rlm_promotions.py]

Activation compiles the rule into one library and ties the promotion to it: a promotion compiled into a
library with no tags cannot be activated later, so create a new promotion instead. [Measured: 2026-11-30,
264, scratch org]

On a fresh build of main (default flags) with no promotions library, the flow ran end to end: the library
step took the create branch (`GlobalPromotionsManagement`, 20 tag mappings, version 1 Active, verified by
query) and the promotion was created and activated. A rerun reused the context, the library ("nothing
changed") and the promotion; afterwards there was one promotions library and one promotion.
[Measured: 2026-11-30, 264, fresh build] On a scratch org whose library was built by hand with the same
calls, the library step took the reuse branch. [Measured: 2026-11-30, 264, scratch org]

On a default Developer build, three of the four settings already on, the fourth off at the start, the flow with an
automatic 15 percent definition succeeded: 124 steps, the default library set, the promoted line 90,000 before and
76,500 after. A second run changed nothing. The library of step 7 was there already. [Measured: 2026-12-30, 264, one
Developer scratch org] Not shown: all four off at the start. The scratch shapes that set them turn on those three, so
no default scratch build can show it.

### Template orgs

**With the `tso` flag on, `prepare_promotions` leaves out what a template source must not carry, the setting that blocks the
configurator included:**

| It sets up | It leaves out |
|---|---|
| The settings, without `enableGlobalPromotionsForRevenueCloud` (step 3). `enableUnifiedPromotions` cannot be switched off again. Where the left-out setting is already on, it stays on, and without a default library Configure stays blocked | That setting (step 2), and the check of step 1 |
| `PromotionDesignerBasic` (step 4) | `RevPromotionsManagement`, a recorded skip in step 4 while that setting is off; where it is on already, the step assigns this one too, unless the user has it |
| The context definition and the library of step 7 (steps 5 to 7) | The sales transaction library, the pricing step, the default library and a promotion (steps 8 to 11) |

The last step logs what was left out. On an org spun from it, run `prepare_promotions` with the `tso` flag off to set up the rest.
[Measured: 2026-12-30, 264, one Enterprise scratch org built without the flag: the flow succeeded without a definition, the
procedure and the default did not change, and Configure opened from a quote line; the setting was off at the start]
That Configure stays blocked where the setting was on already is [inferred]: that the setting then stays on, and that it blocks
Configure without a default, were measured apart on that org. [Open: not run on a spun org. If the spun org has the library of step 7,
it was made while the setting was off: whether recommendations work with it was not tried]

**A full template org for testing** is a build with the `tso` flag, followed by the post-spin steps, with promotions set up
by hand after them. The flag stays on for these; without the first one, the last refuses:

```bash
cci task run deploy_promotions_settings --org <cci_alias>
```

```bash
cci task run assign_org_access --org <cci_alias> -o access_set promotions_permission_sets
```

```bash
cci flow run prepare_promotions_default --org <cci_alias>
```

It is then not a clean source: a spun org could inherit the
pricing step without the library the step needs. Before others are made from it, [switch promotions off](#switch-promotions-off).
Its rule libraries, its promotions and `enableUnifiedPromotions` stay: keep a separate org as the clean source.
With the `tso` flag on, `add_promotion_execution_step` logs one line that says so, and goes on.

On a spun org that did inherit the step, run `prepare_promotions` with the `tso` flag off. The step names this flow's own library, so nothing
is refused: the flow makes the library and saves the procedure once more against it. [Repo:
tasks/rlm_promotions_setup.py] [Open: not run on a spun org]

## Open the configurator again

While `enableGlobalPromotionsForRevenueCloud` is on and the org has no default promotions library, Configure stops
with "We couldn't show promotions because there's no active Promotions Rule Library.", from a quote line and from the
catalog. [Measured: 2026-12-26 and 2026-12-27, 264, Enterprise and Developer scratch orgs built from this repo] The
library must also be on the sales transaction context: with the cart library `GlobalPromotionsManagement` as the default,
Configure hung behind a spinner. [Measured: 2026-12-27, 264, one scratch org]

**Who has this:** an org built from this repo's scratch shapes from 2026-12-21 until the setting was taken out of them,
an org where an older version of `prepare_promotions` ran, and any org where only `deploy_promotions_settings` ran.

| The org | Do |
|---|---|
| should have promotions | `cci flow run prepare_promotions_default --org <cci_alias>`; it takes pricing offline for a few minutes, and refuses while the setting is off |
| does not need promotions | [Switch promotions off](#switch-promotions-off) |

With such a default and the pricing step, Configure opened from the line and from the catalog, a configured line was
saved, and the side panel's Promotions tab listed a promotion and applied it. [Measured: 2026-12-28 and 2026-12-29, 264,
two Enterprise scratch orgs, one set up by hand and one by this flow, as the administrator]

## Switch promotions off

This opens Configure and stops the discounts. It does not return the org to what it was before promotions were set up:
see what stays, below the steps.

**Take the pricing step out first.** In the other order prices keep the discount, on new quotes too, while the org
looks as if promotions were off and nobody can see or manage them. The removal still works then, and the setup flow
refuses until the setting is on again. [Measured: 2026-12-28 and 2026-12-30, 264, two Enterprise scratch orgs]

1. Take the step out. Pricing is offline for a few minutes. When the step is not there, the procedure is not saved:

   ```bash
   cci task run remove_promotion_execution_step --org <cci_alias>
   ```

   The task takes the step out of the procedure the page selects only. Another procedure can carry it too (the
   shipped one, when the flow ran while it was selected), and pricing set up apart from that page can still use
   it. Select that procedure on the Revenue Settings page (while it has the step, the page saves it) and run the
   task once more. Select yours again only after step 2: while Promotions for Transactions is on, the page
   refuses a procedure without the step. Do not clear the selection instead: quotes do not price while none is
   selected.

2. On the Revenue Settings page, switch **Promotions for Transactions** off, reload, and check that it stayed off. That
   also clears the default library, which no deploy can do. Do this right after step 1: until then the page refuses to
   save the default pricing procedure and leaves the org without one. The removal of step 1 works on the
   procedure the page selects, the shipped one when none is, and refuses a label that names no procedure or
   several. [Measured: 2026-12-31, 264, one Enterprise scratch org (fresh harness build), a copy of the shipped
   procedure selected: the copy lost its step and the shipped one kept it]
   [Measured: 2026-12-24 to 2026-12-28, 264, two Enterprise scratch orgs]
3. Reprice a quote that had a discount. Old Promotion adjustment rows can stay on its lines; the price is right.

While the switch is off, the org has no permission set `RevPromotionsManagement`, and the quote line's side panel has no
Promotions tab. To have promotions again, run `prepare_promotions`.

**What stays:** the rule libraries, the promotions and the extended promotions context definition, and the setting
`enableUnifiedPromotions`. Once that setting is on, it can't be switched off: a deploy that set it to false was refused with
"There was an error enabling or disabling a setting", also with the other promotions settings off, and its switch on the
Setup page Global Promotions Management Settings is on and greyed out. It does not block Configure. The two others,
`enableGlobalPromotionsProductCatalogManagement` and `enableGlobalPromotionsEvaluation`, went off and on again by a
deploy, before and after this flow ran, left nothing behind, and did not change a price. [Measured: 2026-12-29, 264, one Enterprise scratch org]

### By a deploy, on an org with no default library

Only for an org that has neither the pricing step nor a default promotions library, for example a default build from
the dates above. A deploy leaves a default stored, and the next save of the default pricing procedure is then still
refused. [Measured: 2026-12-27, 264, one scratch org] How to see whether one is set:
[promotion-execution-and-side-panel.md](promotion-execution-and-side-panel.md#what-the-default-does-to-pricing-and-revenue-settings).

Make a folder `promotions-off` with these two files. The settings file names only that one setting, and the deploy
left the other promotions settings as they were, whether true or false. Not measured: an org with
`enableUnifiedPromotions` false or `enableGlblPrmtConstraintModel` true.

`promotions-off/package.xml`:

```xml
<?xml version="1.0" encoding="UTF-8"?>
<Package xmlns="http://soap.sforce.com/2006/04/metadata"><types><members>IndustriesUnifiedPromotions</members><name>Settings</name></types><version>68.0</version></Package>
```

`promotions-off/settings/IndustriesUnifiedPromotions.settings`:

```xml
<?xml version="1.0" encoding="UTF-8"?>
<IndustriesUnifiedPromotionsSettings xmlns="http://soap.sforce.com/2006/04/metadata">
    <enableGlobalPromotionsForRevenueCloud>false</enableGlobalPromotionsForRevenueCloud>
</IndustriesUnifiedPromotionsSettings>
```

Retrieve the settings first, so that you can compare:

```bash
sf project retrieve start -m Settings:IndustriesUnifiedPromotions --target-metadata-dir <folder> --unzip --target-org <sf_alias_or_username>
```

Deploy the folder:

```bash
sf project deploy start --metadata-dir promotions-off --target-org <sf_alias_or_username> --wait 15 --json
```

Retrieve the settings again, into another empty folder: `enableGlobalPromotionsForRevenueCloud` is `false` and the
others are unchanged. Then reload the quote and choose Configure.

[Measured: 2026-12-27, 264, one default Enterprise scratch build]

## Apply

Run live without a quote on an org that has a promotions library: create (rule compiled into the library),
activate, rerun ("Reusing existing promotion", configuration unchanged), status, revert (promotion off,
existing promotions untouched) and a second revert ("Already reverted"). Control, `IsActive` of the new
promotion: false before apply, true after apply, false after revert, unchanged after the second revert.
[Measured: 2026-11-30, 264, scratch org, no quote] On the scratch org used to test the flow (Revenue Insights
likely off [inferred]) the `quote_id` path could not run (`QuoteLineItemRecommendation` not describable,
refresh answered "Unsupported action type"). On an org with Revenue Insights on and the quote's
`IsRevenueRecommendationEnabled` true, apply with
`quote_id`, rerun and revert were run live, when the task still used the library of step 7 and revert repriced nothing
(the current path: [Known limitations](#known-limitations)): apply ended "Applied: line ... resulting in a $1500.0 discount",
the rerun reused the promotion and verified again, and revert deactivated it, refreshed, and the incumbent
was Applied again. Before the per-quote check existed, an apply on a quote with the flag false created and
activated the promotion and then failed at the refresh; the task now refuses that quote before any write.
Verify fails correctly when the line's selling model differs from the
definition's or the incumbent offers the larger discount (the largest discount wins, measured with a library on the cart context; under
`FirstEligiblePromotion` see [Known limitations](#known-limitations)).
[Measured: 2026-11-30, 264, an org with Revenue Insights on] [Repo: tasks/rlm_promotions.py]

On a 264 Enterprise scratch build with no Data Cloud and Revenue Insights switched on, the chain with a quote
ran too: create, activate, then a refresh. Parts were done by hand: `ruleLibraryName` was passed explicitly, the
Line Rewards group was set by an sObject update, and the `Applied` row came from a separate refresh. All of
these runs used the task code from before it picked the step's library and repriced on revert. The refresh
answered `Applied` only with the promotion in `RLM_SalesTransactionPromotions`, the library the pricing
procedure's Promotion Execution step names, and that library's Line Rewards group at `FirstEligiblePromotion`.
While the group was `Stacked` the line's row was `Skipped` with "Stacked promotion strategy is not supported by
this insight step". A promotion in `GlobalPromotionsManagement`, which that step does not read, stayed `Skipped`
("No promotion applicable for this QLI Id."). The rerun reused the promotion and the line stayed `Applied`; the
revert deactivated it, the recommendation became `Skipped` (no other active promotion in
`RLM_SalesTransactionPromotions` matched the line), and the discount stayed on the line until a Force reprice,
which is why a revert with `quote_id` reprices ([Revert](#revert)). [Measured: 2026-12-30, 264, scratch, one
org] What those runs covered: [Known limitations](#known-limitations).

On a fresh build whose Revenue Insights step ran (no Data Cloud, nothing switched by hand),
`prepare_promotions` with `quote_id` ran end to end with no hand step: step 8 set the Line Rewards group to
`FirstEligiblePromotion`, the promotion was compiled into `RLM_SalesTransactionPromotions` and `Applied`
(the line from 550 to 350), and the rerun reused it with the line still `Applied`. The task's revert
(`manage_promotions -o operation revert`) with `quote_id` left no adjustment of the promotion on the quote,
the line back at 550 and its recommendation `Skipped`, since no other active promotion in that library
matched the line. [Measured: 2026-12-30, 264, scratch, one org, complete build through the build harness]

With `quote_id` a passing run's log ends "Applied: line <id>"; otherwise the task fails with a plain message.
Two gates come first: Revenue Insights for the org ([Org prerequisites](#org-prerequisites)), and the quote's
`IsRevenueRecommendationEnabled`, which apply and revert check before any write. Matching: the line's selling
model must equal the definition's, and the largest discount wins (measured with the cart library; under
`FirstEligiblePromotion` see [Known limitations](#known-limitations)). To delete a promotion by hand, revert,
deactivate, then delete; a library that has held a promotion cannot be deleted: [Delete](#delete-by-hand).

1. Pick a promotion-capable line. Refresh once and read the recommendations (matching file); note the
   product code and the selling model name of a line that says "Applied" or is a candidate.
2. Copy `skills/promotions/assets/promotion.example.json` to a working file outside the repo. Fill:

| Key | Value |
|-----|-------|
| `name`, `promotionCode` | Unique name and coupon for the new promotion |
| `productCode`, `sellingModel` | The line's `Product2.ProductCode` and `ProductSellingModel.Name` |
| `discountType`, `discountValue` | `AmountOff` or `PercentageOff`, and the amount |
| `isAutomatic` | `true`: the pricing step applies the promotion by itself, and the task sends no coupon, because the platform refuses one on an automatic promotion. Left out or `false`: a person applies it in the quote line's side panel. [Measured: 2026-12-28 and 2026-12-29, 264, one Enterprise scratch org] |
| `deactivateOnApply` | Names of incumbent promotions to switch off (equal-discount ties) |
| `ruleLibraryName` | The library's `Name`, not its `ApiName`. Without it the promotion goes into the org's default library, and **with `quote_id` into the library the pricing procedure's Promotion Execution step names** [Measured: 2026-12-30, 264, scratch, one org]; with no such step the task stops |

3. Preview, then run. With a quote, as here, the task checks the quote recommendation:

```bash
cci task run manage_promotions --org <cci_alias> -o definition <file> -o quote_id <QuoteId> -o dry_run true
cci task run manage_promotions --org <cci_alias> -o definition <file> -o quote_id <QuoteId>
```

4. Pass: the log ends with `Applied: line ... | Recommended and applied promotion: <Name> ...`.
   A failure names the missing prerequisite, or that no Applied row names the new promotion.
5. Run it again: it reports "Reusing existing promotion" and makes no second row. A reused promotion's
   configuration is not changed; to change one, see the update path in the create file.
   [Repo: tasks/rlm_promotions.py]

Without `quote_id` the task creates and activates only, and says so. `-o operation status` prints the
promotion row and, with a quote, the applied recommendations. [Repo: tasks/rlm_promotions.py]

## Revert

```bash
cci task run manage_promotions --org <cci_alias> -o definition <file> -o operation revert -o quote_id <QuoteId>
```

Apply writes `<definition>.<org id>.state.json` (gitignored), one file per org, updated after each step:
whether apply itself activated the promotion, and the incumbents it deactivated. A definition reused on
another org never reads this org's file. Revert deactivates the promotion only when apply activated it,
reactivates only the recorded incumbents (also when the promotion was deleted by hand), then resets the file
to nothing recorded and refreshes the quote so the engine falls back to the incumbent.

**With `-o quote_id`, revert then reprices the whole quote with Force** (Place Sales Transaction,
`pricingPref: Force`, `taxPref: Skip`, one Quote PATCH record), waits up to about two and a half minutes for
`Quote.CalculationStatus = CompletedWithPricing`, and fails if a `QuoteLinePriceAdjustment` row with source
Promotion and the reverted promotion as its cause is left on the quote. Deactivating and refreshing do not
remove the adjustment apply wrote: the line keeps the discount until a Force reprice, which removed it and
restored the list price. With other active promotions in `RLM_SalesTransactionPromotions` that match the line,
the revert's refresh applied one of them (in the run, a 100 off over a 50 off) and the reprice kept it, so the
line took that discount, not the list price.
[Measured: 2026-12-30, 264, scratch, one org] Every line of the quote is repriced, not
only the promoted one. Without `quote_id` nothing is repriced, and a quote that carries the promotion's adjustment
keeps the discount until it is repriced with Force. Nor is anything repriced when the promotion is still active
after the revert (it was active before apply, or `-o reactivate` kept it on): a reprice keeps an active
promotion's adjustment, and the quote keeps the discount [inferred]; nor after the promotion was deleted.
Revert reads back each promotion it switches off or on; one that does not read as intended stops the revert
with the state file still listing it (none with `-o reactivate`), so a rerun tries it again.
[Repo: tasks/rlm_promotions.py]

A second revert reports "Already reverted" and, with `-o quote_id`, still refreshes and reprices the quote,
unless the promotion is still active or was deleted. A corrupt state file, or one
recorded for another promotion name, stops both operations (fix or delete it). Without a state file revert
refuses when the promotion exists; pass `-o reactivate "<names>"` (or `-o reactivate none`), which
reactivates only the named incumbents and leaves the promotion on unless `-o deactivate_promotion true` is
also given. `-o reactivate` is refused when the state file records an apply. With neither a promotion nor a
state file there is nothing to revert. Dry run lists what each operation would change.
[Repo: tasks/rlm_promotions.py]

Deactivate and reactivate both matter: reverting only the new promotion leaves a line with no promotion when
the incumbent was switched off. [Measured: 2026-09-08, 264, demo org, not a fresh build] The `Promotion`
row stays; the task never deletes a promotion or a library. [Repo: tasks/rlm_promotions.py]

A revert leaves the settings, the libraries and the pricing step in place. Revert with the task, not with
`prepare_promotions`, which sets them up again. [Repo: cumulusci.yml, tasks/rlm_promotions.py] To stop the discounts for the whole org:
[Switch promotions off](#switch-promotions-off), which also says what stays.

## Delete (by hand)

A promotion deletes as an ordinary record, in this order: revert (or refresh) the quotes it applies to,
deactivate it, then delete it. Both other orders are refused. An active promotion: "You can't delete an
active promotion. Deactivate the promotion and try again." An inactive one that is still the Applied
promotion on a quote line: "could not be completed because it is associated with the following quote line
price adjustments". After the delete, a refresh left the incumbent Applied and no recommendation named the
deleted promotion, and a new promotion with the same name and rule name was created, compiled, applied and
reverted normally. [Measured: 2026-11-30, 264, an org with Revenue Insights on]

A rule library that has had a promotion compiled into it cannot be deleted. With an active promotion in it
the delete answers "A rule library with ruleset cannot be deleted"; after the promotion was deactivated,
then deleted, and the library's version set Inactive, it still answers "GlobalPromotionsForRLM usageType
is already in use in subtype-association". [Measured: 2026-11-30, 264, fresh build, a second library made
for the test] A library no promotion was ever compiled into deletes with an sObject DELETE on the
`RuleLibrary` row: one with no version (the case step 7 stops on), one with a Draft version, and one whose
Active version had no tag mappings. Activating a version with no mappings is accepted, which is how an
incomplete Active library arises. [Measured: 2026-11-30, 264, an org with Revenue Insights on] A library that the
pricing step names could be neither set Inactive ("it's referenced Pricing Procedure") nor deleted (the
"subtype-association" answer), although it never held a promotion. [Measured: 2026-12-29, 264, one Enterprise scratch org]
So a library that has held a promotion stays; leave it in place and point `ruleLibraryName` at the library you want.

## Run record

Keep, per org: the definition file, the promotion id, the quote id and the verify row. Do not commit them.

## Known limitations

What the Line Rewards and revert measurements covered: two orgs, one quote line each, quantity 1, amount-off
line promotions with a coupon code. [Measured: 2026-12-30, 264, scratch, two orgs]

- **Revert with `quote_id` reprices the whole quote with Force,** unless the promotion is missing or left active.
  The request covers the whole quote, not only the promoted line; a one-line quote was measured. Leave `quote_id`
  out to reprice nothing; the quote then keeps the discount.
- **Priority or amount:** under `FirstEligiblePromotion` the promotion kept was both the higher priority and the
  larger discount, so which of the two decides is not established.
- **The configurator page itself:** the configurator's prices were read through the configure API, not on the
  page.
- **Cross-line, cart and percent promotions:** not tried, nor promotions without a coupon code. Whether a
  cross-line or cart promotion is skipped while its group stays `Stacked` is not shown.
- **A new library version:** whether the Line Rewards setting survives a new version of the library is not
  established.
- **A library made before this setting, or by a setup run that stopped after making it:** a run reuses the
  library and leaves its Line Rewards group as it is. Read the group's `EvaluationMethod` and, if it is `Stacked`,
  set it by hand. Under `Stacked` one promotion alone on a quote line was `Skipped` by the refresh too.
  [Measured: 2026-12-30, 264, scratch, one org]
- **Place errors:** when the reprice is refused, only a text error code and message are shown, the message cut
  to 300 characters. [Repo: tasks/rlm_promotions.py]
- **The procedure is found by its label:** the Revenue Settings page shows a label, and the tasks set promotions
  up on the one procedure with that label. Two procedures with one label are refused; give one another label.
  With `quote_id`, `manage_promotions` reads the step of that procedure too, and a `ruleLibraryName` in the
  definition skips the step. [Repo: tasks/rlm_promotions.py] [Measured: 2026-12-31, 264, one Enterprise scratch
  org (fresh harness build): with a copy of the shipped procedure selected, it was refused while the copy had no
  step and applied once the copy had it; the same quote applied and reverted with the shipped one selected]
- **A refusal after the switch-off:** when the save's fresh read after switching the procedure off is refused
  (any refusal while the change is worked out, before the PATCH: a step that has become another element,
  another context, a missing placement anchor, or the local check of the merged definition), no change was
  sent. The run restores the procedure plans it switched off, then the task activates the procedure again,
  unchanged, and stops with the refusal, which says the procedure is active again. The restore of a plan is a
  write with no read: only the read of the procedure's health shows the plans, and a line from it about a plan
  (still inactive, or its state not read) still applies, as that message says. A procedure that was
  inactive before the run stays inactive, and the message says so, with no command. Both hold only when a read
  in the run confirms each write of that recovery. When a write of it, or the read after it, fails (the
  switch-off, the restore of a plan, the activation, or the read of the procedure's health), the message names
  that failure (with an error class, except for the health read) and the refusal, whatever the state before
  the run, and says that the state of the procedure version and of the procedure plans that use it is not
  confirmed: check both. It gives the command that activates the procedure,
  `python3 skills/expression-sets/scripts/activate_expression_set.py --target-org <sf_alias_or_username>
  --expression-set <procedure> --version <Id> --activate --no-cascade --confirm`, with the version Id from the
  DEACTIVATED line above it, to run only if the version was active before the run and reads inactive now.
  `--no-cascade` leaves procedure plans alone: without it other plan versions that use the procedure would be
  activated too. Then check the procedure plans that use the procedure, and activate any the run switched off:
  a restore command for a plan printed above comes from the read of the procedure's health after the failure,
  and when that read fails as well, the lines above say so and no plan command is printed. Not measured on an
  org. [Repo: tasks/rlm_promotions_setup.py] The fresh read itself failing is not a refusal: the procedure
  stays inactive, as before, and the overlay's lines above name the version. Nor is a failure once the PATCH
  was tried: the procedure is not activated.
  [Repo: tasks/rlm_promotions_setup.py]
- **The library as read at the start of a run:** one read, before a task writes, decides, and every check of
  that run compares with that read, the save's fresh read after the switch-off too; step 8 reads again to verify
  what it made. A library that
  another person deletes or replaces while the run goes on is not seen. [Repo: tasks/rlm_promotions_setup.py]
- **A procedure that already holds the current steps** is not checked against the library or the flow's
  context: it needs no save, so the tasks write nothing to it and leave an org's own working procedure alone.
  [Repo: tasks/rlm_promotions_setup.py]
- **The context refusal:** not measured on an org; every pricing procedure on the orgs measured was on
  `RLM_SalesTransactionContext`. [Repo: tasks/rlm_promotions_setup.py]
- **A revert retried with no adjustment left:** when the quote has no adjustment of the promotion before the
  Force reprice, the read-back cannot tell this reprice from an earlier one; the task does not poll
  for a new one. [Repo: tasks/rlm_promotions.py]

## Troubleshooting

| Symptom | Cause | Fix |
|---------|-------|-----|
| Configure stops with "there's no active Promotions Rule Library" | `enableGlobalPromotionsForRevenueCloud` is on and no default library is set | [Open the configurator again](#open-the-configurator-again) |
| Configure hangs behind a spinner | The default library is on the cart context | The same section |
| Discounts from promotions stopped, or a build printed "was just deployed without the Promotion Execution step" | A rebuild took the pricing step out | `cci flow run prepare_promotions_default --org <cci_alias>`; on an org on its own procedure the build keeps it selected, with its step: see [after a rebuild](#after-a-rebuild) |
| Prices keep a discount although promotions are off | The pricing step is still there | [Switch promotions off](#switch-promotions-off), step 1 |
| "which this flow did not make" or "already runs promotions from another library" | The org has its own promotions setup | Use `manage_promotions` on its own, or follow the message to replace it |
| "The default pricing procedure on the Revenue Settings page is ..., and N pricing procedures have that label" or "... no pricing procedure on a context definition has that label" | The page's label names several procedures, or none. The task changed no promotions setup; in a flow, earlier steps may have | Give one of them another label, or select the procedure again, and rerun |
| "... has no step Applybundlebasedadjustments, which the Promotion Execution step goes after" | The selected procedure lacks the step the flow places the Promotion Execution step after. Nothing of the promotions setup was changed by that task | Add the step to that procedure by hand: [what the step needs](promotion-execution-and-side-panel.md#promotion-execution-step-path) |
| "... does not resolve ..., which the Promotion Execution step reads or writes" | No variable of the selected procedure's version and no step parameter or condition in it was found to use those names (a formula is not read). Nothing of the promotions setup was changed by that task | Add the step to that procedure by hand, with names its context definition has: [what the step needs](promotion-execution-and-side-panel.md#promotion-execution-step-path) |
| "... is on the context definition ... (or on no context definition whose name could be read), not on RLM_SalesTransactionContext" | The selected procedure is on another context definition (or one of its context rows has no name in text, which refuses also beside `RLM_SalesTransactionContext`; of two readable names, one `RLM_SalesTransactionContext` passes), and the platform saves a Promotion Execution step only with a library on the procedure's context, so this flow cannot set that procedure up. Refused before the save switched the procedure off, the task changed no promotions setup. Refused at the save's fresh read after the switch-off, the message says the procedure is active again: its steps are unchanged | Select a pricing procedure on `RLM_SalesTransactionContext`, or a copy of one, and rerun. A procedure left inactive (the restore of a procedure plan failed), or not confirmed active (its activation after the refusal, or the read that confirms it, failed): check it, and if it is inactive, run the command in the message ([Known limitations](#known-limitations)) |
| "Rule library RLM_SalesTransactionPromotions is on ..., not on RLM_SalesTransactionContext" | The library of this flow's name is on another context definition; this flow completes an existing Draft and changes no other library. The task changed no promotions setup | Delete that library and rerun, if it can be deleted: one that a pricing procedure names, or that ever held a compiled promotion, cannot be ([Delete (by hand)](#delete-by-hand)). Otherwise this flow cannot set promotions up on that org: leave the library in place and use `manage_promotions` on its own, with `ruleLibraryName` |
| "enableGlobalPromotionsForRevenueCloud is off, so promotions are switched off" | Somebody switched promotions off, or the org was set up with the `tso` flag on | To have promotions: `cci flow run prepare_promotions --org <cci_alias>` with the `tso` flag off |
| "has a part of the promotions step, or a changed one" | An earlier run was interrupted, or somebody edited the step | `cci task run remove_promotion_execution_step --org <cci_alias>`, then the flow |
| An active promotion is not offered | It is neither automatic nor has a coupon [Measured: 2026-12-28, 264, one Enterprise scratch org] | Create it with `manage_promotions`, which sends a coupon unless the promotion is automatic |
| "Not available on this org: ..." | Feature objects absent | Prerequisites above |
| "Expected exactly one promotions rule library" | None or several | Create or name it; set `ruleLibraryName` |
| Refresh row `Skipped`: "Global Promotions Revenue Cloud Integration is not enabled on this org" | Revenue Insights is on but promotions are not set up, or were switched off [Measured: 2026-12-30, 264, scratch, one org] | `cci flow run prepare_promotions --org <cci_alias>` with the `tso` flag off |
| Refresh row `Skipped`: "No promotion applicable for this QLI Id." | No active promotion in the library the pricing step reads matches the line; seen with the promotion in another library [Measured: 2026-12-30, 264, scratch, one org] | Create it in the step's library, then refresh: with `quote_id` and no `ruleLibraryName` the task picks it; a promotion already in another library needs a new name and `promotionCode`. Matching file |
| "has no Promotion Execution step", "names rule library ..., and no such promotions library" or "not one library" (with `quote_id`) | The pricing procedure does not run promotions, names a library that is gone, or names several | `cci flow run prepare_promotions_default --org <cci_alias>` when the step is missing or is the flow's own; otherwise set `ruleLibraryName` |
| "The Line Rewards group of rule library ... is Stacked" (with `quote_id`) | The library was made before the setup set the group, or by hand | Set the group's `EvaluationMethod` to `FirstEligiblePromotion` ([Known limitations](#known-limitations)) |
| "has no active version in effect now" (with `quote_id`) | No version of the default pricing procedure is active for today's date, so its step prices nothing | Activate a version, or set `ruleLibraryName` |
| "was made in rule library ..., not in ..." (with `quote_id`) | A rerun reuses a promotion made in another library than the step's | Give the definition a new name and a new `promotionCode` |
| Revert: "still reads IsActive=... after it was set to ..." | A switch did not hold; the state file still lists it (with `-o reactivate` there is none) | Rerun the same revert, with the same options; if it fails again, find what resets `IsActive` on that Promotion (an automation, or the platform refusing the write) |
| Revert: "Force reprice of quote ... failed", "still has ... adjustment(s) of promotion" or "did not reach CompletedWithPricing" | The Force reprice did not remove the adjustment, or pricing did not finish in time; the promotion is already reverted | Read the quote's `CalculationStatus` and adjustment rows, fix what stops the reprice and rerun the same revert with `quote_id`, or leave the quote as it is: it keeps the discount until it is repriced with Force |
| Active, but no Applied row names it | Line not capable, or an equal or larger discount wins | Matching file |
| Refresh answers success, nothing applied | Refresh success is not a match | Read the verify query |
| Create answers an error naming the library | Library missing or wrong usage type | Prerequisites |
