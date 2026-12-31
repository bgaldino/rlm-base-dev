---
name: promotions
description: >-
  Create, activate, apply, verify and revert a Revenue Cloud Unified Promotion so the quote recommendation
  engine applies it to a quote line, as a manual post-spin runbook on an existing org. Use when a workshop
  or test needs a real applied promotion, when explaining why a promotion did or did not match a line,
  or when asking why promotions are not in a standard build. Pricing-procedure promotion elements:
  pricing-procedures. Pricing setup: pricing-setup.
metadata:
  area: configuration
  title: "Promotions"
  router: "Create, apply, verify and revert a Unified Promotion post-spin (manual, never in a build); why a promotion did or did not match a line"
  writes_org: "true"
  min_door: "knowledge"
  full_doors: "build"
  org_needs: "promotions-license"
---

# Promotions — Create, Apply and Verify a Unified Promotion (Post-Spin Runbook)

<!-- BEGIN GENERATED: needs -->
**Needs:** To read and plan: these skill files. To run every step: a full clone with the build toolchain (the `toolchain` skill). Other paths: from the plugin's or clone's root, else <https://github.com/bgaldino/rlm-base-dev/tree/main/>.

**Org needs:** run the queries in [org-needs.md](references/org-needs.md) before the first command.
<!-- END GENERATED: needs -->

Use this skill to make a promotion real on an org: a `Promotion` whose rule is compiled into the promotions
rule library, active, and applied to a quote line by the quote recommendation engine, with a query that
proves it. It is written for workshops and tests, for any consumer of the repo.

**Promotion setup is a manual post-spin step and never part of a standard build.** Repo policy
[Repo: cumulusci.yml]. On a fresh build the promotions rule library and the refresh action are absent, so a
build step would have nothing to run against [Measured: 2026-11-30, 264, partial fresh scratch build; see
the runbook's org prerequisites]. A second, weaker reason for template-based orgs: populated rule
libraries and `Promotion` rows are not known to survive a spin or clone, so run the setup once per org
afterwards [Measured: 2026-11-10, 264, demo org record dates, not a clone test]. [Open: spin an org from a
template of an org with a populated promotions library and count RuleLibrary and Promotion rows; control:
the source org's counts]
The repo ships the setup as the on-demand flow `prepare_promotions` (settings, permission sets, context, rule
libraries, the pricing step, the default library, then `manage_promotions`). No other flow calls it.
[Repo: cumulusci.yml]

> **`prepare_promotions` changes the org's default pricing procedure, and pricing is offline for a few minutes
> while it does.** It works on the shipped procedure; an org that uses another is refused, because this release cannot
> set that up yet. Its steps 8 to 10, also in the flow `prepare_promotions_default`, make a rule library on the sales
> transaction context, add a Promotion Execution step to the procedure and set the library as the org's
> default. Without that default a person cannot open the product configurator while
> `enableGlobalPromotionsForRevenueCloud` is on: Configure stops with "We couldn't show promotions because
> there's no active Promotions Rule Library." An org where an older version of the flow ran is in that state;
> [run the new flow there](references/post-spin-runbook.md#open-the-configurator-again). **A rebuild takes the
> step out, and discounts stop:** run `prepare_promotions_default` again. If somebody selected another default procedure by
> hand, the build can also stop: [after a rebuild](references/post-spin-runbook.md#after-a-rebuild). To switch promotions
> off, [take the step out first](references/post-spin-runbook.md#switch-promotions-off). [Measured: 2026-12-28 and
> 2026-12-29, 264, two Enterprise scratch orgs]
> **With the `tso` flag on the flow sets up less** and does not turn on the setting that blocks the configurator:
> [Template orgs](references/post-spin-runbook.md#template-orgs).

## Quick Rules

1. **Run the chain in order: create, activate, refresh, verify.** A created promotion is inactive, and
   an inactive one cannot match. Call forms: [create-apply-verify.md](references/create-apply-verify.md).
2. **Create through the Global Promotions Management create API, never a bare `Promotion` insert.** A
   bare insert does not compile the rule; the API does. [Measured: 2026-09-08, 264, demo org, not a fresh build]
3. **Only promotion-capable lines can match.** A line whose pricing procedure has no promotion element is
   skipped with "No Promotion element found". Find capable lines first:
   [matching-and-tie-rules.md](references/matching-and-tie-rules.md).
4. **To win a line against an incumbent, offer more, or deactivate the incumbent when equal.** An equal
   discount is a non-deterministic tie. [Measured: 2026-09-08, 264, demo org, not a fresh build, with a library
   on the cart context; under `FirstEligiblePromotion` see the runbook's Known limitations]
5. **Pass the org prerequisites before creating anything.** The feature objects can be absent; the task
   reports which. Facts and open checks: [post-spin-runbook.md](references/post-spin-runbook.md#org-prerequisites).
6. **Run `cci flow run prepare_promotions --org <cci_alias> -o manage_promotions__definition <file> [-o
   manage_promotions__quote_id <id>]`, after you have read the warning above.** If it stops, run it again: each
   step reuses what is right. Steps 8 to 10 refuse an org with another default library or Promotion Execution step. Use
   the standalone `cci task run manage_promotions --org <cci_alias> -o definition <file>` for later promotions
   or `-o operation revert` (with `quote_id` it reprices the whole quote with Force, unless the promotion
   stays active or was deleted); a revert leaves the libraries, the step and the settings. The cases that stop a
   step: [post-spin-runbook.md](references/post-spin-runbook.md#setup-flow-prepare_promotions).
7. **Check the verify query, not the call status.** Refresh answers success when nothing matched
   [Measured: 2026-09-08, 264, demo org, not a fresh build]; only the `QuoteLineItemRecommendation`
   rows show the result.
8. **Tag what you measure.** A new fact enters these files with its date, release and org kind; a fresh
   build and a long-lived demo org are different evidence.

## DO NOT

- **DO NOT** add promotion setup to `prepare_rlm_org`, any other flow, a default-on feature flag, a dataset,
  an SFDMU plan or a build-harness step. `prepare_promotions` stays on demand. The
  promotions context, the promotions rule library and the recommendation objects are absent on a fresh
  build, and the data is not known to survive a spin. The scratch
  shapes turn on three of the four Unified Promotions settings (`orgs/README.md` → **The Unified Promotions
  settings**), which only makes the permission sets `PromotionDesignerBasic` and
  `DataCloudSegmentAccessForPromotionDesigner` available. Step 2 of the flow turns on all four; with the `tso` flag on, step 3 turns on those three.
- **DO NOT** add `enableGlobalPromotionsForRevenueCloud` to a scratch shape: it blocks the configurator (above).
- **DO NOT** add a Promotion Execution step to a shipped pricing procedure: it needs a library that only the
  flow makes.
- **DO NOT** use an org that ran the flow as a template source before you
  [take the step out](references/post-spin-runbook.md#template-orgs).
- **DO NOT** insert `Promotion` rows with SFDMU or the sObject API and expect a match; the rule is never
  compiled. [Measured: 2026-09-08, 264, demo org, not a fresh build]
- **DO NOT** use the promotion clone endpoint to copy a working promotion; it does not recompile the
  rule. [Measured: 2026-09-08, 264, demo org, not a fresh build]
- **DO NOT** write promotion text into `RecommendationSummary` by hand and call it applied; a refresh
  rewrites it, and only the per-line recommendation is the engine's result.
- **DO NOT** pick an equal-discount tie and trust it; deactivate the incumbent instead.
- **DO NOT** report a measurement from a long-lived demo org as how a fresh scratch build behaves.
- **DO NOT** put org names, record ids, usernames or instance URLs in committed text; use placeholders.

## Entry Conditions

| Task | Use |
|------|-----|
| Create and apply a promotion on an org after the spin | This skill |
| Configure stops: "no active Promotions Rule Library", or promotions must go off | [post-spin-runbook.md](references/post-spin-runbook.md#open-the-configurator-again) |
| A promotion did not apply to a line, or two promotions compete | [matching-and-tie-rules.md](references/matching-and-tie-rules.md) |
| What happens to a promotion when an asset is amended, renewed or cancelled | [promotion-execution-and-side-panel.md](references/promotion-execution-and-side-panel.md#amend-renew-and-cancel) |
| Set up Get Eligible Promotions, or find out why it returns 500 | [promotion-execution-and-side-panel.md](references/promotion-execution-and-side-panel.md#get-eligible-promotions-the-default-library); read its pricing warning first |
| Configure the promotion element in a pricing procedure | [../pricing-procedures/references/elements/promotion-execution.md](../pricing-procedures/references/elements/promotion-execution.md) |
| Pricing setup (books, recipes, selling models) | [../pricing-setup/SKILL.md](../pricing-setup/SKILL.md) |
| Business API reference for promotion endpoints | [../rlm-business-apis/SKILL.md](../rlm-business-apis/SKILL.md) |
| Add a step to a standard build | Not this skill: promotion setup stays out of builds (DO NOT) |

## What this skill holds

| File | Content |
|------|---------|
| [create-apply-verify.md](references/create-apply-verify.md) | The four calls, request shapes, update path, verify query |
| [matching-and-tie-rules.md](references/matching-and-tie-rules.md) | Capable-line condition, exclusivity, ties, reading the result |
| [promotion-execution-and-side-panel.md](references/promotion-execution-and-side-panel.md) | Promotion Execution step path, applied-promotion audit rows, side-panel toggles and permission set, promotions on amend, renew and cancel. Also the org default promotions library: what it does to pricing and Revenue Settings when the procedure lacks the step, and the recovery |
| [post-spin-runbook.md](references/post-spin-runbook.md) | Org prerequisites, the flow step by step, the way back when Configure is blocked, switching promotions off, apply and revert, what is not known to persist |

Shipped helpers: `tasks/rlm_promotions.py` (`manage_promotions` and the cart library),
`tasks/rlm_promotions_setup.py` (the default library, the pricing step and its removal), and the example
definition `skills/promotions/assets/promotion.example.json`.

## Mechanism in one paragraph

The create API stores a `Promotion` row and compiles its rule into a `RuleLibrary` whose usage type is
`GlobalPromotionsForRLM`. Activation is a field update on the row. The `refreshQuoteRecommendations`
action runs each quote line through its pricing procedure; where the procedure has a promotion element,
the engine evaluates the active promotions, applies the most favorable discount (measured with a library on the
cart context) and writes a
`QuoteLineItemRecommendation` with `Category = 'Promotion'` and `Status = 'Applied'`.
[Measured: 2026-09-08, 264, demo org, not a fresh build]
The action's access check is org-level: Revenue Insights enabled and its rollout gate enabled, plus Core
CPQ access for the calling user. [Platform behaviour, traced]

A promotion can also discount an entire product category, automatically or when a rep applies it.
[Help: `release-notes.rn_revenue_increase_sales_with_promotions`] Request shape and measured result:
[create-apply-verify.md](references/create-apply-verify.md#target-a-category-instead-of-a-product).
The promotion's value is set by an admin. For a percentage a rep enters per category on one quote, a workaround is to put the
category's lines in a quote line group and enter the discount on the group row in the line editor, which wrote it to every
line in the group, bundle children included (measured with Instant Pricing on and no discount already on a line). The group Discount field must first be added to the page's Display Columns and
adjustment types (this repo's quote page has neither), and a Place Sales Transaction update of the group reaches no existing line:
[ui-checks](../transaction-line-editor/references/ui-checks.md), item 6. Bundle children stay in their root's group whatever their own
category, and a line belongs to one group, so this competes with any other use of groups. [inferred]

## Examples

Example 1 — apply a promotion to one quote line and prove it.

1. Copy `skills/promotions/assets/promotion.example.json` to a working file outside the repo; fill the product
   code, selling model name, coupon and discount.
2. `cci task run manage_promotions --org <cci_alias> -o definition <file> -o quote_id <QuoteId>`.
3. Pass: the log ends with "Applied: line <id>"; the task fails with a plain message otherwise.
   There are two gates. The org gate: without Revenue Insights, which needs Data Cloud and which no build can
   include, `QuoteLineItemRecommendation` is not describable and the refresh answers "Unsupported action type".
   The per-quote gate: with `Quote.IsRevenueRecommendationEnabled` false, apply and revert refuse the quote before
   any write (revert can run without `quote_id`). The task never sets the field.
   Matching: the line's selling model must equal the definition's, and the largest discount wins (measured with the
   cart library; under `FirstEligiblePromotion` see the runbook's Known limitations).
   What was measured: [the runbook](references/post-spin-runbook.md#apply).
   Deleting by hand (revert, deactivate, then delete; a library that has held a promotion cannot be
   deleted) is in the runbook's Delete section.

Example 2 — a second promotion with the same discount does not take over.

1. Create promotion B with the same amount as active promotion A on the same product and selling model.
2. Refresh; the winner may be either (measured with a library on the cart context). Put A's name in
   `deactivateOnApply`, rerun, and B is the sole candidate. Revert reactivates A.

Example 3 — a line stays skipped.

1. Query the line's recommendation. "No Promotion element found in default Pricing procedure" means the
   line cannot match; choose another line or add the element, see
   [promotion-execution.md](../pricing-procedures/references/elements/promotion-execution.md).

## Validation Checks

- `python tests/test_promotions_task.py` and `python tests/test_promotions_setup.py` pass (offline).
- No other flow runs it: `FlowWiringTests` in `tests/test_promotions_task.py` fails if another flow reaches a
  promotions flow or task, whatever its flags, or if a shipped file has the pricing step or a default library.
- Every `[Open:` item is listed by `rg -n '\[Open:' skills/promotions`.
- After a live run: the verify query returns a row for the new promotion, and a second run creates no
  second promotion.
- Prose lines at 112 characters or fewer; no org names, ids or private paths in committed text.

### Org read-back

Run each query after the write and compare; the task's own "Applied" log line is not the check.

- **Promotion create, activate, revert:** synchronous, nothing to wait for.
  `sf data query -q "SELECT Id, Name, IsActive FROM Promotion WHERE Name = '<Name>'" --target-org <sf_alias_or_username>`.
  Expect exactly one row (a second means a duplicate), `IsActive` true after apply; after revert false if apply activated it, else the value it had before apply
  (the task deactivates only what it activated).
  Query each incumbent named in `deactivateOnApply` before apply and after revert; `IsActive` must equal
  its pre-apply value. The compiled rule is not readable here; the Applied row below is its only check.
- **Refresh and apply to a quote:** the refresh is synchronous; a success status is not a match, so read
  `sf data query -q "SELECT QuoteLineItemId, RecommendedPromotionId, Status, Reasoning FROM QuoteLineItemRecommendation WHERE QuoteLineItem.QuoteId = '<QuoteId>' AND Category = 'Promotion'" --target-org <sf_alias_or_username>`.
  `RecommendedPromotionId` of the target line's Applied row must equal the new promotion's `Id`; every other
  line must keep the Applied or Skipped row it had before. After revert the Applied row names the incumbent.
- **Rule libraries (`prepare_promotions`; with the `tso` flag on it makes no `RLM_SalesTransactionPromotions`, step or
  default, so expect none of the three that was not there before):** synchronous.
  `sf data query -q "SELECT Id, ApiName, ContextDefinitionName FROM RuleLibrary WHERE UsageType = 'GlobalPromotionsForRLM'" --target-org <sf_alias_or_username>`
  must return `RLM_SalesTransactionPromotions` on `RLM_SalesTransactionContext`, and a complete library beside it,
  `GlobalPromotionsManagement` unless the org had its own. For each,
  `sf data query -q "SELECT VersionNumber, Status FROM RuleLibraryVersion WHERE RuleLibraryId = '<Id>' ORDER BY VersionNumber DESC" --target-org <sf_alias_or_username>`
  must show the latest version `Active`. Tag mappings are read through the Connect GET
  `/connect/context-rules/context-tag-mappings/rule-library-api-name/<ApiName>/version-number/<n>`
  (`sf api request rest`; `<n>` is the integer form of `VersionNumber`); `mappingName` must list `accountId`, `contactId` and `productSellingModel`, and
  all eleven of `TRANSACTION_TAG_MAPPINGS` in `tasks/rlm_promotions_setup.py` for the first one.
  The context definition itself is unverified: human must read back. `QuoteLineItemRecommendation`,
  `RuleLibrary` and `RuleLibraryVersion` are not in the tracked 264 schema, so confirm each field with
  `sf sobject describe` on the org before relying on the queries; treat an unknown field as unconfirmed.
- **Pricing step:** wait until the task has ended. The version must be active:
  `sf data query -q "SELECT ApiName, IsActive, LastModifiedDate FROM ExpressionSetVersion WHERE ApiName LIKE 'RLM_DefaultPricingProcedure%'" --target-org <sf_alias_or_username>`.
  `python3 skills/expression-sets/scripts/describe_expression_set.py --target-org <sf_alias> --developer-name RLM_DefaultPricingProcedure --params`
  must show one `PromotionExecution` step whose `RuleLibrary` is `RLM_SalesTransactionPromotions`; none after a remove.
- **Line Rewards (step 8, a library the run made):** synchronous.
  `sf data query -q "SELECT Name, EvaluationMethod FROM PromotionExecutionEvalGrp WHERE RuleLibraryId = '<Id>'" --target-org <sf_alias_or_username>`
  must show `Line Rewards` as `FirstEligiblePromotion`; Cross Line Rewards and Cart Rewards stay `Stacked`.
- **Revert with `quote_id`:** wait until the quote's `CalculationStatus` reads `CompletedWithPricing`, then
  `sf data query -q "SELECT Id FROM QuoteLinePriceAdjustment WHERE QuoteLineItem.QuoteId = '<QuoteId>' AND AdjustmentSource = 'Promotion' AND PriceAdjustmentCauseId = '<PromotionId>'" --target-org <sf_alias_or_username>`
  must return no row once the promotion is inactive ([runbook](references/post-spin-runbook.md#revert)).
- **Org default promotions library:** once the settings deploy has finished there is nothing to wait for. Retrieve
  into a temporary folder:
  `sf project retrieve start -m Settings:ProductDiscovery --target-metadata-dir <tmp> --unzip --target-org <sf_alias_or_username>`.
  `promoRuleLibraryNameOrgValue` must equal the library's `ApiName`, not its `Name`; after promotions are switched
  off on the page the field must be gone.
