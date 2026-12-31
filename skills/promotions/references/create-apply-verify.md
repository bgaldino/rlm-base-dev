# Promotions — Create, Activate, Refresh, Verify

The four-call chain that makes the quote-recommendation engine apply a real promotion, with request
shapes. Placeholders in angle brackets; discover each value with the query shown. Rules for which
promotion wins and which lines can match are in [matching-and-tie-rules.md](matching-and-tie-rules.md).
The runnable form is the `prepare_promotions` flow (library setup) and the `manage_promotions` task
([post-spin-runbook.md](post-spin-runbook.md)).

## Why a bare insert does not work

A `Promotion` row is the UI-facing record; the matching logic is a rule compiled into the promotions
rule library. A plain sObject insert of `Promotion` leaves no compiled rule, so nothing matches.
[Measured: 2026-09-08, 264, demo org, not a fresh build] The documented create API compiles the rule
as part of the call. [Dev guide: Create Promotions (GET, POST, PUT)]

## The chain

| Step | Call | Result |
|------|------|--------|
| 1 Create | `POST /services/data/v68.0/global-promotions-management/promotions` | Promotion row plus a rule compiled into the library; `IsActive` false |
| 2 Activate | `PATCH /services/data/v68.0/sobjects/Promotion/<PromotionId>` body `{"IsActive": true}` | Compiled configuration unchanged |
| 3 Refresh | `POST /services/data/v68.0/actions/standard/refreshQuoteRecommendations` | `refreshStatus SUCCESS`, synchronous |
| 4 Verify | SOQL on `QuoteLineItemRecommendation` | The applied promotion named on the line |

Step 1 and 2 facts: [Measured: 2026-09-08, 264, demo org, not a fresh build]. The create resource is
documented from API 66.0 with methods GET, POST, PUT [Dev guide: Create Promotions].
Refresh is the same standard invocable action the Revenue Insight agent action runs
[Platform behaviour, traced].

## Step 1 — create request

Discover the inputs first:

```sql
SELECT Id, Name, UsageType FROM RuleLibrary WHERE UsageType = 'GlobalPromotionsForRLM'
SELECT Id, Name, ProductCode FROM Product2 WHERE ProductCode = '<ProductCode>'
SELECT Id, Name FROM ProductSellingModel WHERE Name = '<SellingModelName>'
```

Body (one product, one selling model, one reward). The shape mirrors the documented sample
[Dev guide: Create Promotions]; the checked-in example is
`skills/promotions/assets/promotion.example.json` [Repo: skills/promotions/assets/promotion.example.json].

```json
{
  "promotionDetails": {
    "name": "<Promotion Name>", "displayName": "<Display Name>", "description": "<text>",
    "isAutomatic": false, "isEmailActivated": false, "priorityNumber": 1,
    "promotionCode": "<COUPON>", "currencyIsoCode": "<ISO>",
    "startDateTime": "<ISO-8601>", "endDateTime": "<ISO-8601>",
    "promotionEligibility": {
      "eligibleCoupons": [{"couponCode": "<COUPON>", "status": "Active",
                           "startDateTime": "<ISO-8601>", "endDateTime": "<ISO-8601>"}],
      "eligibleProducts": [{"id": "<Product2Id>", "name": "<Name>", "productCode": "<ProductCode>",
                            "productType": "SimpleProduct", "stockKeepingUnit": "<ProductCode>"}]
    },
    "ruleLibrary": {"id": "<RuleLibraryId>", "name": "<RuleLibraryName>"}
  },
  "rules": [{
    "ruleName": "<RuleName>", "templateName": "GetRewardsBasedOnSellingModel",
    "journalType": "Customer Purchase", "priority": 1, "eventConfiguration": [],
    "rewardConfiguration": [{
      "scope": "SimpleProduct", "type": "PSMDiscount", "isPrimaryReward": false,
      "doNotDefineRewards": false, "childItems": [],
      "scopeDetails": [{"id": "<Product2Id>", "name": "<Name>", "productCode": "<ProductCode>"}],
      "rewardDetailsList": [{
        "productSellingModel": {"id": "<ProductSellingModelId>", "name": "<Name>"},
        "discountType": "AmountOff", "discountValue": 100
      }]
    }]
  }]
}
```

Facts about the body:

- `templateName` is the un-namespaced `GetRewardsBasedOnSellingModel`; it round-trips un-namespaced.
  [Measured: 2026-09-08, 264, demo org, not a fresh build]
- `discountType` values seen: `AmountOff` (measured) and `PercentageOff` (in the documented sample, with
  an optional `termBasedRewards` block). [Measured: 2026-09-08, 264, demo org, not a fresh build]
  [Dev guide: Create Promotions] Percentage promotions were measured later: see the category section below.
- Leave `termBasedRewards` out on Revenue Cloud Advanced. The documented sample shows it, but the API refuses
  it unless the org has the Communications term-based promotions feature. [Platform behaviour, traced]
  With the block, the POST was refused with "Enable the Term-based conditions and reward duration feature". The body
  without it was created (201), but only after the sample's product and selling model names were replaced with the
  org's own as well. [Measured: 2026-12-24, 264, fresh Enterprise build] [Open: the same body with the block where
  that feature is on]
- The shared rule library is referenced by id and name; every promotion's rule is compiled into it.
  [Measured: 2026-09-08, 264, demo org, not a fresh build]
- An automatic promotion (`isAutomatic` true) must have no `promotionCode` and no `eligibleCoupons`: with them the create was
  refused with "You can't assign a coupon to an automatic promotion". [Measured: 2026-12-29, 264, one Enterprise scratch org]
- The response carries the new id at `promotionDetails.id`.
  [Measured: 2026-09-08, 264, demo org, not a fresh build]

### Target a category instead of a product

- Set the reward `scope` to `Category` and name the category in
  `promotionEligibility.eligibleProductCategories`; the reward still names a selling model. The create wrote
  one `PromotionProductCategory` row. The scopes `ProductCategory`, `ProductCategories` and `CategoryProduct`
  were refused with "Specify a product selling model associated with the scope".
- Result with an automatic 20 percent category promotion, through a Promotion Execution step: the line in the
  category went from 1499 to 1199.2, on a headless pricing call and on a saved quote. A line outside it kept
  its price. A 10 percent product promotion on a third line, the control, took 599 to 539.1.

[Measured: 2026-12-14, 264.15.3, ent-r1 harness build] [Open: the same promotion through the quote
recommendation refresh, which needs Revenue Insights]

The promotion's value is set by an admin. For a percentage a rep enters per category on one quote, a
workaround is to put the category's lines in a quote line group and enter the discount on the group row in the
line editor, which wrote it to every line in the group, bundle children included (measured with Instant
Pricing on and no discount already on a line). The group Discount field must first be added to the page's
Display Columns and adjustment types (this repo's quote page has neither), and a Place Sales Transaction
update of the group reaches no existing line:
[ui-checks](../../transaction-line-editor/references/ui-checks.md), item 6. Bundle children stay in their
root's group whatever their own category, and a line belongs to one group, so this competes with any other use
of groups. [inferred]

## Step 2 — activate

The create call leaves `IsActive` false. A plain `PATCH` of `IsActive` activates it and the compiled
configuration survives the flip (the stored JSON changed by whitespace only).
[Measured: 2026-09-08, 264, demo org, not a fresh build] Check the HTTP status of the PATCH.

## Changing an existing promotion

An active promotion cannot be updated; the API answers "Deactivate the promotion and then try updating
it." The sequence is `PATCH IsActive=false`, then `PUT
/global-promotions-management/promotions/<PromotionId>` with the full body (the id goes in the URL), then
`PATCH IsActive=true`, then refresh. [Measured: 2026-09-08, 264, demo org, not a fresh build]
The `manage_promotions` task does not update: it reuses a promotion of the same name unchanged.
[Repo: tasks/rlm_promotions.py]

## Step 3 — refresh

```json
{"inputs": [{"quoteId": "<QuoteId>", "quoteLineItemIds": ["<QuoteLineItemId>", "..."]}]}
```

Send every line of the quote: `SELECT Id FROM QuoteLineItem WHERE QuoteId = '<QuoteId>'`. The answer is a
list; read `[0].outputValues.refreshStatus`. [Measured: 2026-09-08, 264, demo org, not a fresh build]
Errors are reported in the payload (`errorMessage`, status `FAILURE`) with the invocation itself
succeeding, so check the payload, not the HTTP status. [Platform behaviour, traced]
The action is available from Flow and REST and blocked from Apex.
[Platform behaviour, traced]
A refresh regenerates `QuoteRecommendationSummary.RecommendationSummary`, so any text written there
by hand is lost. [Measured: 2026-09-08, 264, demo org, not a fresh build]

## Step 4 — verify

```sql
SELECT QuoteLineItemId, RecommendedPromotionId, Status, Reasoning
FROM QuoteLineItemRecommendation
WHERE QuoteLineItem.QuoteId = '<QuoteId>' AND Category = 'Promotion' AND Status = 'Applied'
```

Pass: a row whose `RecommendedPromotionId` is the new promotion. The engine's `Reasoning` names it, for
example "Recommended and applied promotion: <Name> with coupon code <COUPON>, providing a <n> discount."
Lines with `Status = 'Skipped'` did not match; their `Reasoning` says why (see the matching file).
[Measured: 2026-09-08, 264, demo org, not a fresh build]
The rolled-up `RecommendationSummary` says only "N lines: Promotion matched" and never names a
promotion; the name lives in the per-line row. [Measured: 2026-09-08, 264, demo org, not a fresh build]

## What not to use

- The eligible-promotions API (`.../sales-transactions/actions/get-eligible-promotions`) is a different
  path from the recommendation engine. Refresh uses the pricing procedure's promotion evaluation, not
  that API. [Measured: 2026-09-08, 264, demo org, not a fresh build] It also needs a saved quote or order:
  `salesTransactionId` and `lineItemIds` are both required. [Dev guide: Get Eligible Promotions (POST)]
  On a fresh build it also needed an org default promotions rule library on the sales transaction context, which
  `prepare_promotions` now sets up; without it the call returned 500 for all six inputs tried:
  [the default library](promotion-execution-and-side-panel.md#get-eligible-promotions-the-default-library).
  [Measured: 2026-12-24, 264, one fresh Enterprise scratch build]
  Read [what that default does to pricing](promotion-execution-and-side-panel.md#what-the-default-does-to-pricing-and-revenue-settings)
  before you set it: with this repo's default procedure, the next save of that procedure was refused and left the
  org with none, so pricing failed. [Measured: 2026-12-25, 264, one fresh Enterprise scratch build]
  To see promotions on lines that are not saved, price them with `runSalesforceHeadlessPricing` and a procedure
  that has a Promotion Execution step: product and category promotions applied with `persistContext` false.
  [Measured: 2026-12-14, 264.15.3, ent-r1 harness build] [Open: a promotion with a quantity threshold on
  unsaved lines]
- The promotion clone endpoint does not recompile the rule, so it is not a safe way to make a matching
  copy. [Measured: 2026-09-08, 264, demo org, not a fresh build]
