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
The repo ships the setup as the on-demand flow `prepare_promotions` (settings, permission sets, context, rule library, then
`manage_promotions`). No other flow calls it. [Repo: cumulusci.yml]

> **After `prepare_promotions` a person cannot open the product configurator.** Its step 1 turns on
> `enableGlobalPromotionsForRevenueCloud`, and no step sets the org's default promotions library, which the
> configurator asks for. Configure, from a quote line and from the catalog, stops with "We couldn't show
> promotions because there's no active Promotions Rule Library.", although the flow's library is Active.
> [Measured: 2026-12-27, 264, complete runs on four scratch orgs] Setting the flow's library as the default does
> not help: Configure then hangs, and pricing is at risk. Checks through the API do not show the block. Do not run
> the flow on an org where people configure products. The way back and its cost:
> [Open the configurator again](references/post-spin-runbook.md#open-the-configurator-again). No setup was found that
> gives both the configurator and promotions on quotes. [Open: find one] Step 2 can skip a permission set without
> failing: [check its log line](references/post-spin-runbook.md#setup-flow-prepare_promotions).

## Quick Rules

1. **Run the chain in order: create, activate, refresh, verify.** A created promotion is inactive, and
   an inactive one cannot match. Call forms: [create-apply-verify.md](references/create-apply-verify.md).
2. **Create through the Global Promotions Management create API, never a bare `Promotion` insert.** A
   bare insert does not compile the rule; the API does. [Measured: 2026-09-08, 264, demo org, not a fresh build]
3. **Only promotion-capable lines can match.** A line whose pricing procedure has no promotion element is
   skipped with "No Promotion element found". Find capable lines first:
   [matching-and-tie-rules.md](references/matching-and-tie-rules.md).
4. **To win a line against an incumbent, offer more, or deactivate the incumbent when equal.** An equal
   discount is a non-deterministic tie. [Measured: 2026-09-08, 264, demo org, not a fresh build]
5. **Pass the org prerequisites before creating anything.** The feature objects can be absent; the task
   reports which. Facts and open checks: [post-spin-runbook.md](references/post-spin-runbook.md#org-prerequisites).
6. **Run `cci flow run prepare_promotions --org <cci_alias> -o manage_promotions__definition <file>
   [-o manage_promotions__quote_id <id>]`, after you have read the warning above.** Its last step is
   `manage_promotions`, so the flow applies the promotion once; use the standalone
   `cci task run manage_promotions --org <cci_alias> -o definition <file>` only for later promotions or
   `-o operation revert`. The library step reuses a complete library, creates `GlobalPromotionsManagement`
   when none is complete (finishing a Draft it left), and never edits an Active library, never deletes one,
   and never touches a promotion; the cases that stop it (several complete
   libraries, none named `GlobalPromotionsManagement`; an incomplete Active `GlobalPromotionsManagement`,
   or one with no version) are in runbook step 5. Rerun is safe; revert leaves the library in place and the
   settings on (Configure stays blocked).
   Runbook: [post-spin-runbook.md](references/post-spin-runbook.md).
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
  `DataCloudSegmentAccessForPromotionDesigner` available. Step 1 of the flow turns on all four.
- **DO NOT** add `enableGlobalPromotionsForRevenueCloud` to a scratch shape: it blocks the configurator (above).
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
| Configure stops: "no active Promotions Rule Library" | [post-spin-runbook.md](references/post-spin-runbook.md#open-the-configurator-again) |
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
| [promotion-execution-and-side-panel.md](references/promotion-execution-and-side-panel.md) | Promotion Execution step path, applied-promotion audit rows, side-panel toggles and permission set, promotions on amend, renew and cancel. Also the org default promotions library that Get Eligible Promotions needed: with one set, saving this repo's default pricing procedure again was refused and left the org with no default pricing procedure, so pricing failed [Measured: 2026-12-25, 264, one fresh Enterprise scratch build]; and the recovery, which switches promotions off for the whole org |
| [post-spin-runbook.md](references/post-spin-runbook.md) | Org prerequisites, the way back when Configure is blocked, apply and revert, what is not known to persist |

Shipped helper: `tasks/rlm_promotions.py` (the `manage_promotions` task, in no default build flow; step 6
of the on-demand `prepare_promotions` flow), the example definition
`skills/promotions/assets/promotion.example.json`, and `tests/test_promotions_task.py`.
[Repo: tasks/rlm_promotions.py]

## Mechanism in one paragraph

The create API stores a `Promotion` row and compiles its rule into a `RuleLibrary` whose usage type is
`GlobalPromotionsForRLM`. Activation is a field update on the row. The `refreshQuoteRecommendations`
action runs each quote line through its pricing procedure; where the procedure has a promotion element,
the engine evaluates the active promotions, applies the most favorable discount and writes a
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
   Run live without a quote: create, activate, rerun, revert and a second revert behave as described.
   With `quote_id` on an org that has Revenue Insights on, apply, rerun and revert were run live: apply
   printed "Applied: line ... resulting in a $1500.0 discount", the rerun reused the promotion and still
   verified, and revert deactivated it and the incumbent was Applied again.
   [Measured: 2026-11-30, 264, an org with Revenue Insights on]
   There are two gates. The org gate: on a scratch org without it `QuoteLineItemRecommendation` was not
   describable and `refreshQuoteRecommendations` answered "Unsupported action type"
   [Measured: 2026-11-30, 264, scratch org]; the UI-only Revenue Insights preference as its cause is
   [inferred]. The per-quote gate: `Quote.IsRevenueRecommendationEnabled` false makes the refresh answer
   `isSuccess` true with `refreshStatus` FAILURE ("Revenue recommendations aren't enabled for this quote")
   [Measured: 2026-11-30, 264, an org with Revenue Insights on]; apply and revert refuse such a quote
   before any write (revert can run without `quote_id`), status still reads it, and the task never sets
   the field.
   Matching: the line's selling model must equal the definition's, and the largest discount wins; a
   smaller discount or another selling model leaves the incumbent Applied and verify fails.
   [Measured: 2026-11-30, 264, an org with Revenue Insights on]
   [Repo: tasks/rlm_promotions.py] [Open: the same on a freshly built org with Data Cloud after Revenue
   Insights is turned on] A build cannot include Revenue Insights: it needs Data Cloud [Owner, 2026-11-30].
   Deleting by hand (revert, deactivate, then delete; a library that has held a promotion cannot be
   deleted) is in the runbook's Delete section.

Example 2 — a second promotion with the same discount does not take over.

1. Create promotion B with the same amount as active promotion A on the same product and selling model.
2. Refresh; the winner may be either. Put A's name in `deactivateOnApply`, rerun, and B is the sole
   candidate. Revert reactivates A.

Example 3 — a line stays skipped.

1. Query the line's recommendation. "No Promotion element found in default Pricing procedure" means the
   line cannot match; choose another line or add the element, see
   [promotion-execution.md](../pricing-procedures/references/elements/promotion-execution.md).

## Validation Checks

- `python tests/test_promotions_task.py` passes (offline).
- No other flow runs it: `FlowWiringTests` in `tests/test_promotions_task.py` fails if any flow has a
  `flow: prepare_promotions` step or a promotions task step outside `prepare_promotions`.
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
- **Rule library setup (`prepare_promotions`):** synchronous.
  `sf data query -q "SELECT Id, ApiName, Name FROM RuleLibrary WHERE UsageType = 'GlobalPromotionsForRLM'" --target-org <sf_alias_or_username>`
  must return the one expected library, then
  `sf data query -q "SELECT VersionNumber, Status FROM RuleLibraryVersion WHERE RuleLibraryId = '<Id>' ORDER BY VersionNumber DESC" --target-org <sf_alias_or_username>`
  must show the latest version `Active`. Tag mappings are read through the Connect GET
  `/connect/context-rules/context-tag-mappings/rule-library-api-name/<ApiName>/version-number/<n>`
  (`sf api request rest`; `<n>` is the integer form of `VersionNumber`); `mappingName` must list `accountId`, `contactId` and `productSellingModel`.
  The context definition itself is unverified: human must read back. `QuoteLineItemRecommendation`,
  `RuleLibrary` and `RuleLibraryVersion` are not in the tracked 264 schema, so confirm each field with
  `sf sobject describe` on the org before relying on the queries; treat an unknown field as unconfirmed.
- **Org default promotions library** (set by hand for Get Eligible Promotions; `prepare_promotions` does not
  set it): once the settings deploy has finished there is nothing to wait for. Retrieve into a temporary folder:
  `sf project retrieve start -m Settings:ProductDiscovery --target-metadata-dir <tmp> --unzip --target-org <sf_alias_or_username>`.
  In the retrieved `ProductDiscovery.settings`, `promoRuleLibraryNameOrgValue` must equal the `ApiName` of the
  library you meant, not its `Name`: a deploy accepted the `Name`, and the request then returned 500
  [Measured: 2026-12-25, 264, one fresh Enterprise scratch build]. After the recovery the field must be gone.
  What a default does to pricing:
  [the reference](references/promotion-execution-and-side-panel.md#what-the-default-does-to-pricing-and-revenue-settings).
