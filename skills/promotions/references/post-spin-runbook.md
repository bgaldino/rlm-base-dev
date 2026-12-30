# Promotions — Post-Spin Runbook (Apply and Revert)

How to set up one promotion on an existing org, prove it, and undo it. This is a manual step run once
per org after the spin. It is not part of `prepare_rlm_org`, any other flow, a feature flag, a dataset
or a build-harness step, and must not become one. [Repo: cumulusci.yml]
Calls and shapes: [create-apply-verify.md](create-apply-verify.md).
Rules: [matching-and-tie-rules.md](matching-and-tie-rules.md).

## Why setup stays out of builds

Policy: promotion setup stays out of every build. [Repo: cumulusci.yml] The first reason is measured: on a
fresh build the promotions rule library and the refresh action are absent (see Org prerequisites), so a
build step would have nothing to run against. [Measured: 2026-11-30, 264, partial fresh scratch build]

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
quote is given), and that a rule library with `UsageType = 'GlobalPromotionsForRLM'` exists. When several do,
it takes a complete one first, then the one with ApiName `GlobalPromotionsManagement`, or the definition's
`ruleLibraryName`, which is matched against the library Name. The task creates no licence, setting or library;
the `prepare_promotions` flow does that first (next section).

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
That the unrun steps do not change these results is [inferred]: no step in `prepare_rlm_org`, nor any
flow or task it calls, names Revenue Insights or the recommendation objects (`rg -i 'revenue ?insight|
QuoteRecommendation|QuoteLineItemRecommendation'` over `cumulusci.yml`, `tasks/`, `robot/`, `unpackaged/`,
`templates/`, `force-app/` and `orgs/` finds only this task and its yml entry). Step 26 sets Revenue Settings
through browser automation, which that search cannot fully rule out. [Open: repeat the direct
`RuleLibrary` insert, the promotions `GET` and the refresh action on a complete build; control: the same
probes on this partial build. The describe, count and permission-set probes were repeated: see the
paragraph on the 2026-12-21 complete build below]
Given these probes, the task would stop on a fresh build, first at the missing promotions rule library and,
with a quote, at the missing recommendation objects, and report which. [inferred]
On the scratch org used to test the flow, `QuoteLineItemRecommendation` was not describable and
`refreshQuoteRecommendations` answered "Unsupported action type". [Measured: 2026-11-30, 264, scratch org]
The Revenue Insights org preference (UI-only) is the likely cause. [inferred] Revenue Insights can be
turned on only in an org with Data Cloud, which a build cannot provision, so no build can include it and
the `quote_id` path is always a post-build step on such an org [Owner, 2026-11-30]. On an org that has it
on, the object is describable and the refresh is supported, but each quote has a second gate,
`Quote.IsRevenueRecommendationEnabled` (updateable boolean): when false, the refresh answers `isSuccess`
true with `refreshStatus` FAILURE and "Revenue recommendations aren't enabled for this quote".
[Measured: 2026-11-30, 264, an org with Revenue Insights on]
Apply and revert with `quote_id` check the field before any write and refuse when it is false (revert can
run without `quote_id` instead, with no refresh); status only reads. The check is skipped on an org
without the field, and the task never sets it. [Repo: tasks/rlm_promotions.py]
[Open: on a freshly built org with Data Cloud, confirm turning Revenue Insights on afterwards makes the
object describable; control: the same probes before and after enabling it]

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
`QuoteRecommendationSummary` are absent. Not repeated: the direct `RuleLibrary` insert, the promotions
`GET` and the refresh action. The build completed and the quote-to-cash check
(`verify_quote_to_cash`) passed on it, so the settings did not break that check.
[Measured: 2026-12-21, 264, enterprise scratch shape, fresh default build through the build harness]
That check goes through the API. In a browser the product configurator was blocked on such a build:
[Open the configurator again](#open-the-configurator-again).

## Setup flow: `prepare_promotions`

On demand only; no other flow, default flag or build-harness step calls it. Six steps, each safe to rerun:

1. `deploy_promotions_settings` deploys `IndustriesUnifiedPromotions` settings (Evaluation, ForRevenueCloud,
   ProductCatalogManagement, UnifiedPromotions). The second one, `enableGlobalPromotionsForRevenueCloud`, is not
   in the scratch shapes, and with it on a person cannot open the product configurator:
   [Open the configurator again](#open-the-configurator-again).
2. `assign_org_access` (set `promotions_permission_sets`) assigns the running user `PromotionDesignerBasic`
   (create and manage promotions) and `RevPromotionsManagement` (apply them on a quote or order). An org that
   lacks one, or has no free seat of the licence `PromotionDesignerBasic` needs, is a recorded skip.
   [Measured: 2026-12-21, 264, enterprise scratch shape with the four settings on: both assigned and read back]
   Both were assigned as well in a complete run on a built org whose `enableGlobalPromotionsForRevenueCloud` had been
   turned off first. `RevPromotionsManagement` was back about one second before this step asked for it.
   [Measured: 2026-12-27, 264, one Enterprise scratch build with manufacturing data]
   A complete run on each of two default builds created without the setting assigned both too. Step 2 found the set on
   its only try; on the Enterprise one that was one second after step 1, a timing and not a guarantee. [Measured:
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
3. `extend_context_promotions` creates the context `ExtendedCartEligiblePromotion` by extending the standard
   cart context.
4. `apply_context_promotions` applies the context plan `Promotions`, which adds the attribute
   `CartLineProductSellingModel__c` tagged `productSellingModel__c` (the `__c` suffix is mandatory in an
   extended context).
5. `create_promotions_rule_library` reuses a library of usage type `GlobalPromotionsForRLM` that is complete
   (latest version Active, with `accountId`, `contactId` and `productSellingModel` mapped), and otherwise
   creates `GlobalPromotionsManagement` beside any incomplete one. It finishes a Draft it left behind, and
   fails on an incomplete Active library with that name or one without a version (it never edits or deletes
   an Active library). It fails loudly and verifies by query that a complete library exists afterwards.
   Both tasks share one rule: a complete library first, then ApiName `GlobalPromotionsManagement`. With
   several complete libraries and none so named, this step fails (as `manage_promotions` would) instead of
   guessing; name one with `ruleLibraryName` and run `manage_promotions` on its own.
6. `manage_promotions` takes its options by task name, as the flow description in `cumulusci.yml` shows:
   `cci flow run prepare_promotions --org <cci_alias> -o manage_promotions__definition <file>
   [-o manage_promotions__quote_id <id>]`. The definition is required, so a bare flow run fails here;
   run the standalone task afterwards only for later promotions or a revert.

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

## Open the configurator again

**Who has this:** any org built from this repo's scratch shapes from 2026-12-21 until the setting was taken out of
them, whether or not `prepare_promotions` was ever run, and any org where that flow or `deploy_promotions_settings`
was run. The measurements below are on Enterprise builds. On a default Developer build created without the setting,
Configure opened too, from the quote line and from the catalog. [Measured: 2026-12-27, 264, one default Developer
scratch build] The block after a complete run of the flow, and the way back, were the same there. [Measured: 2026-12-27,
264, one default Developer scratch build] Not tried on a Developer org: one built with the setting already on.

While `enableGlobalPromotionsForRevenueCloud` is on and the org has no default promotions library, Configure stops
with "We couldn't show promotions because there's no active Promotions Rule Library.", from a quote line and from the
catalog. A complete run of the flow does not change that: the configurator asks for the org's default library, and no
step sets one. [Measured: 2026-12-26 on default builds before the flow, 2026-12-27 after it on a default build and
one with manufacturing data, 264, scratch orgs built from this repo, as the administrator]

Setting the flow's library as the default does not open it either. Configure then hung behind a spinner, for three
minutes from the line and two from the catalog, and the next save of the default pricing procedure was refused, which
left the org with no default pricing procedure. [Measured: 2026-12-27, 264, one scratch org] More on that risk:
[promotion-execution-and-side-panel.md](promotion-execution-and-side-panel.md#what-the-default-does-to-pricing-and-revenue-settings).
[Open: whether another library as the default, on `RLM_SalesTransactionContext`, opens it]

Turning off that one setting opened the configurator at once: on a bundle from the quote line, and on a simple product
and later a bundle from the catalog. A changed quantity and an added option were saved to the quote.
[Measured: 2026-12-26 and 2026-12-27, 264, one default Enterprise scratch build]

**Do not do this on an org that uses promotions.** While the setting is off, the org has no permission set
`RevPromotionsManagement`, so nobody can use it, and the quote line's side panel has no Promotions tab. The flow's rule
library and promotion stayed on the org. If the default pricing procedure has a Promotion Execution step, pricing
itself may fail: with this setting and two others off, every pricing call failed with `SF-Pricing-00024`
([step path](promotion-execution-and-side-panel.md#promotion-execution-step-path)). This setting off alone was not
tried with such a procedure.

**If someone set a default promotions library on the org, turning the setting off by a deploy is not enough.** The
default stayed stored, and the next save of the default pricing procedure was still refused. On such an org, switch
**Promotions for Transactions** off on the Revenue Settings page instead: that turned the same setting off and
cleared the default, and the procedure saved again. [Measured: 2026-12-27, 264, one scratch org] Nothing in this
repo's build or in the flow sets a default. How to see whether one is set, and the recovery steps: the same section of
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

To turn the setting on again, run `cci task run deploy_promotions_settings --org <cci_alias>`, which turns on all
four, or deploy the same folder with `true`. The configurator is then blocked again. The permission set came back,
and the user who had held it held it again [Measured: 2026-12-27, 264, one scratch org, one user]; check the
assignment of every other user who needs it. That brings back the setting and the set, not a working Promotions tab:
the tab showed an error while the setting was on, after complete runs of the flow too [Measured: 2026-12-27, 264, four
scratch orgs].

**Both at once has no measured way today.** No configuration was found that gives promotions on the quote and a
configurator a person can use. [Open: find one]

## Apply

Run live without a quote on an org that has a promotions library: create (rule compiled into the library),
activate, rerun ("Reusing existing promotion", configuration unchanged), status, revert (promotion off,
existing promotions untouched) and a second revert ("Already reverted"). Control, `IsActive` of the new
promotion: false before apply, true after apply, false after revert, unchanged after the second revert.
[Measured: 2026-11-30, 264, scratch org, no quote] On a scratch org without Revenue Insights the `quote_id`
path could not run (`QuoteLineItemRecommendation` not describable, refresh answered "Unsupported action
type"). On an org with Revenue Insights on and the quote's `IsRevenueRecommendationEnabled` true, apply with
`quote_id`, rerun and revert were run live: apply ended "Applied: line ... resulting in a $1500.0 discount",
the rerun reused the promotion and verified again, and revert deactivated it, refreshed, and the incumbent
was Applied again. Before the per-quote check existed, an apply on a quote with the flag false created and
activated the promotion and then failed at the refresh; the task now refuses that quote before any write.
Verify fails correctly when the line's selling model differs from the
definition's or the incumbent offers the larger discount (the largest discount wins).
[Measured: 2026-11-30, 264, an org with Revenue Insights on] [Repo: tasks/rlm_promotions.py]
[Open: the same chain on a freshly built org with Data Cloud after Revenue Insights is turned on]

1. Pick a promotion-capable line. Refresh once and read the recommendations (matching file); note the
   product code and the selling model name of a line that says "Applied" or is a candidate.
2. Copy `skills/promotions/assets/promotion.example.json` to a working file outside the repo. Fill:

| Key | Value |
|-----|-------|
| `name`, `promotionCode` | Unique name and coupon for the new promotion |
| `productCode`, `sellingModel` | The line's `Product2.ProductCode` and `ProductSellingModel.Name` |
| `discountType`, `discountValue` | `AmountOff` or `PercentageOff`, and the amount |
| `deactivateOnApply` | Names of incumbent promotions to switch off (equal-discount ties) |
| `ruleLibraryName` | Only when the org has several promotions libraries. For Get Eligible Promotions, give the `Name` (not the `ApiName`) of the org default library: [the default library](promotion-execution-and-side-panel.md#get-eligible-promotions-the-default-library) |

3. Preview, then run:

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
to nothing recorded and refreshes the quote so the engine falls back to the incumbent. A second revert
reports "Already reverted" and, with `-o quote_id`, still refreshes the quote. A corrupt state file, or one
recorded for another promotion name, stops both operations (fix or delete it). Without a state file revert
refuses when the promotion exists; pass `-o reactivate "<names>"` (or `-o reactivate none`), which
reactivates only the named incumbents and leaves the promotion on unless `-o deactivate_promotion true` is
also given. `-o reactivate` is refused when the state file records an apply. With neither a promotion nor a
state file there is nothing to revert. Dry run lists what each operation would change.
[Repo: tasks/rlm_promotions.py]

Deactivate and reactivate both matter: reverting only the new promotion leaves a line with no promotion when
the incumbent was switched off. [Measured: 2026-09-08, 264, demo org, not a fresh build] The `Promotion`
row stays; the task never deletes a promotion or a library. [Repo: tasks/rlm_promotions.py]

A revert does not open the configurator again: it leaves the promotions settings on. Revert with the task, not with
`prepare_promotions`, whose step 1 turns them on again. [Repo: cumulusci.yml, tasks/rlm_promotions.py] The way back is
[Open the configurator again](#open-the-configurator-again).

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
`RuleLibrary` row: one with no version (the case step 5 stops on), one with a Draft version, and one whose
Active version had no tag mappings. Activating a version with no mappings is accepted, which is how an
incomplete Active library arises. [Measured: 2026-11-30, 264, an org with Revenue Insights on] So a library
that has held a promotion stays; leave it in place and point `ruleLibraryName` at the library you want.

## Run record

Keep, per org: the definition file, the promotion id, the quote id and the verify row. Do not commit them.

## Troubleshooting

| Symptom | Cause | Fix |
|---------|-------|-----|
| Configure stops with "there's no active Promotions Rule Library" | `enableGlobalPromotionsForRevenueCloud` is on | [Open the configurator again](#open-the-configurator-again) |
| Configure hangs behind a spinner | That setting is on and a default promotions library is set | The same section |
| "Not available on this org: ..." | Feature objects absent | Prerequisites above |
| "Expected exactly one promotions rule library" | None or several | Create or name it; set `ruleLibraryName` |
| Active, but no Applied row names it | Line not capable, or an equal or larger discount wins | Matching file |
| Refresh answers success, nothing applied | Refresh success is not a match | Read the verify query |
| Create answers an error naming the library | Library missing or wrong usage type | Prerequisites |
