# Promotions — Promotion Execution Step Path and the Line Side Panel

The recommendation-engine chain is in [create-apply-verify.md](create-apply-verify.md). This file covers
the second path, promotions applied by a Promotion Execution step in the pricing procedure, what a
rep sees and can change in the quote line side panel, the org setup the Get Eligible Promotions API needs, and
promotions on amend, renew and cancel. The flow `prepare_promotions` sets up the library, the step and the default
([the flow](post-spin-runbook.md#setup-flow-prepare_promotions)); it changes the org's default pricing procedure.

## Promotion Execution step path

[Measured: 2026-12-16, 264.15.x, ent-r1 harness build]
- Revenue Insights is not needed on this path (the quote recommendation refresh is the part that needs it).
- Setup that applied promotions on a quote: the Unified Promotions settings switched on by a settings deploy
  (this also turned Promotions for Transactions on); a promotion rule library on the sales transaction context,
  activated and set as the Revenue Settings rule library; a copy of the default pricing procedure with a
  Promotion Execution step, set as the default pricing procedure.
- A quote placed through Place Sales Transaction (System pricing) with an automatic 5 percent promotion gave one
  `QuoteLinePriceAdjustment`: source Promotion, 5 percent, `AppliedPromotionDate` set, `CouponCode` empty. A
  manual promotion's row carries `CouponCode`. A control line on another product got no row.
- Audit: those adjustment rows are the record of which promotion applied and when; read them, not the waterfall.

Order of setup, and what fails without it [Measured: 2026-12-14, 264.15.3, ent-r1 harness build]:

- Turn the promotions settings on before creating the rule library. (That includes
  `enableGlobalPromotionsForRevenueCloud`, which a default build leaves off: while it is on, the product configurator
  opens only with [the right default library](post-spin-runbook.md#open-the-configurator-again).) With the evaluation, Revenue Cloud and
  catalog switches off (Unified Promotions itself on), a procedure with a Promotion Execution step failed
  the whole pricing call with `SF-Pricing-00024` ("We couldn't retrieve the promotion details needed for
  pricing"). A library created while they were off kept failing after they went on; a new library, with
  promotions created afterwards, worked. With a library created while they were on, pricing did not fail when Promotions
  for Transactions was switched off later: it went on giving the discount, on new quotes too. [Measured: 2026-12-28,
  264, one Enterprise scratch org] So the likely cause of the error is the library, not the switch [inferred].
- The step names its library in the parameter `RuleLibrary`, by `ApiName`. [Measured: 2026-12-28, 264, one Enterprise scratch org]
- In the default procedure the step sits after "Apply bundle-based adjustments", in a list group with the filter
  `(IsContracted is null OR IsContracted = false) AND ItemPricingSource != 'LastTransaction'` [Help:
  "Configure Your Pricing Procedure for Promotions in Revenue Cloud"]. An automatic promotion of 15 percent took a line from 90,000 to
  76,500, and the quote's other three lines kept their prices. [Measured: 2026-12-28, 264, one Enterprise scratch org]
- `ShouldEvaluatePromotions` false on the header is not an off switch here: the call still failed with the
  settings off, and promotions still applied with them on (headless calls).
- While an org default promotions library is set, Revenue Settings accepts only a default pricing procedure
  whose Promotion Execution step uses that library ("Add a Promotion Execution element to the default
  transaction pricing procedure for this org...") [Measured: 2026-12-14, 264.15.3, ent-r1 harness build]. The page
  clears the old procedure before it saves the new one, so a refused save left the org with no default pricing
  procedure, and pricing failed:
  [what happens and how to recover](#what-the-default-does-to-pricing-and-revenue-settings).
  [Measured: 2026-12-25, 264, one fresh Enterprise scratch build]
- The guided selection API returned each product's eligible promotions only with `usePromotions` true and the
  account in `userContext.accountId`; without the account every list was empty. The product list API returned
  them too (not tried without the account).

## Get Eligible Promotions: the default library

In the run below, `POST .../revenue/transaction-management/sales-transactions/actions/get-eligible-promotions`
answered 201 only with an org default promotions rule library on the sales transaction context.
Results below, unless a line says otherwise: [Measured: 2026-12-24, 264, one fresh Enterprise scratch build].

| Org default promotions library | Answer, for a line the promotion covers |
|---|---|
| None, though a suitable Active library existed | 500 `UNKNOWN_EXCEPTION`, and no debug log |
| `GlobalPromotionsManagement`, on the cart context `ExtendedCartEligiblePromotion` | 500 "The field inputPayload can't be empty" |
| One on `RLM_SalesTransactionContext` | 201, for a quote and for an order, naming only the covered line |

With the right default, a line with no promotion returns an empty list and a line of another transaction
returns 400 "Specify valid line item IDs."

**`prepare_promotions` sets this up**, with the pricing step the default needs
([its steps 8 to 10](post-spin-runbook.md#setup-flow-prepare_promotions)). The steps below are the calls behind it, as they were
first run by hand, for an org that cannot run the flow.

> **A default library without the pricing step can cost the org its pricing.** With the default set and a default
> pricing procedure that has no Promotion Execution step (the one this repo ships has none), the next save of
> that procedure on the Revenue Settings page was refused, and the org was left with no default pricing procedure.
> [Measured: 2026-12-25, 264, one fresh Enterprise scratch build]
> Read [what the default does to pricing](#what-the-default-does-to-pricing-and-revenue-settings) before step 4.

Turn the promotions settings on first (`cci task run deploy_promotions_settings --org <cci_alias>`): a library
created while they are off keeps failing (above). The run's user also held `PromotionDesignerBasic` and
`RevPromotionsManagement`, which step 4 of `prepare_promotions` assigns. [Open: do these calls need them]
Paths below start after `/services/data/v68.0`.

1. Create the library: `POST /sobjects/RuleLibrary` with `Name`, `ApiName`, `UsageType`
   `GlobalPromotionsForRLM` and `ContextDefinitionName` `RLM_SalesTransactionContext`. A version 1 comes with it.
2. Add all ten tag mappings, before you activate, with a `POST` to
   `/connect/context-rules/context-tag-mappings/rule-library-api-name/<ApiName>/version-number/1`. Body:
   `{"contextTagMappings": {"ruleLibraryTagMappingInputList": [{"mappingName": "...", "tagName": "..."}]}}`

   | `mappingName` | `tagName` |
   |---|---|
   | `activityStartDate` | `EffectiveDate` |
   | `currencyISOCode` | `CurrencyIsoCode` |
   | `accountId` | `Account` |
   | `contactId` | `BillToContact` |
   | `cartLineProductId` | `Product` |
   | `cartLineProductCategoryId` | `ProductCategory` |
   | `productSellingModel` | `ProductSellingModel` |
   | `cartLineItemId` | `LineItem` |
   | `shouldEvaluatePromotions` | `ShouldEvaluatePromotions__std` |
   | `cartLineCouponCode` | `SalesTransactionItemCouponCode__std` |

   A `GET` on the same path must then list all ten `mappingName` values. The flow follows Help instead: it maps
   `activityStartDate` to `StartDate` and adds `productBundleRootId` to `RootItemProduct`, eleven in all.
   The run added the last two after the version was Active, and that was accepted too. Without them a promotion
   with a coupon was created but could not be activated (403, naming them). The same error names
   `cartCouponCode`, but this usage type refuses that mapping and activation worked without it.
3. Activate it: `PATCH /sobjects/RuleLibraryVersion/<id>` with `{"Status": "Active"}`. The id, and afterwards the
   read-back (`Active`): `SELECT Id, VersionNumber, Status FROM RuleLibraryVersion WHERE RuleLibraryId = '<id>'`.
4. Make it the default: retrieve the `ProductDiscovery` settings, add this field to the retrieved file, keep its
   other values, and deploy it: `<promoRuleLibraryNameOrgValue>LIBRARY_API_NAME</promoRuleLibraryNameOrgValue>`.
   Use the library's `ApiName`. For a library whose `Name` differs, the `Name` also deployed without an error and
   was stored, but the request then returned 500 `UNKNOWN_EXCEPTION`; with the `ApiName` it returned 201. A
   check-only deploy passed even for a library that does not exist, so it does not check the value.
   [Measured: 2026-12-25, 264, one fresh Enterprise scratch build] The 264 guide page for
   `ProductDiscoverySettings` does not list the field. Read it back with a new retrieve and compare it with the
   `ApiName` you meant. To correct a wrong value, deploy the field again: setting it to another library worked
   [Measured: 2026-12-24, 264, one fresh Enterprise scratch build].
5. Create a promotion in this library and activate it ([create-apply-verify.md](create-apply-verify.md)). With
   the API, name this library in `ruleLibrary`. `manage_promotions` takes the org's default library by itself; with
   `quote_id` it takes the library the Promotion Execution step names. To use another, set `ruleLibraryName` in the
   definition to the library's `Name` (not the `ApiName`) [Repo: tasks/rlm_promotions.py]. Until a promotion was active, the call returned an empty list
   [Measured: 2026-12-24, 264, one fresh Enterprise scratch build].
   With both libraries on the org, the call returned the promotion made in the default library and not the one
   made in `GlobalPromotionsManagement`. The two promotions were for different
   products, both on the quote; the same promotion was not tried in each library.
   [Measured: 2026-12-25, 264, one fresh Enterprise scratch build]

### What the default does to pricing and Revenue Settings

[Measured: 2026-12-25, 264, one fresh Enterprise scratch build], with this repo's default pricing procedure, which
has no Promotion Execution step. The promotions settings were already on in the finished build, so there is no
comparison with an org that never had them on. Not measured: orders, any other pricing procedure. The refused save,
the loss of pricing and recovery steps 1 and 2 below were the same on a second scratch org, with the flow's library
as the default [Measured: 2026-12-27, 264].

- **Prices did not move.** One four-line quote priced the same before and after the default was set, with no active
  promotion and with an active automatic one on one of its lines. Get Eligible Promotions returned that promotion;
  pricing did not apply it.
- **A procedure that is already set stays set,** and the deploy of the default gives no warning.
- **Saving the default pricing procedure again was refused.** On the Revenue Settings page the procedure is cleared
  first and then selected again. The clear was saved; the new selection was not: "Add a Promotion Execution element
  to the default transaction pricing procedure for this org. Then, select the rule library used in the element."
- **Pricing then failed.** The org had no default pricing procedure, and repricing the quote returned "We couldn't
  find the default pricing procedure. Ask your Salesforce admin for help." The quote kept its old prices with
  `CalculationStatus` `SaveFailedOrIncomplete`.
- **A passing `configure_revenue_settings` run does not prove that a save works.** With the procedure already set,
  the task passed because it skips that save. With the procedure empty it failed with `No pill appeared in "Set Up
  Salesforce Pricing"`, which does not name the library as the cause.

To see whether a default is set, retrieve the settings into a temporary folder, so that no tracked file is
overwritten: `sf project retrieve start -m Settings:ProductDiscovery --target-metadata-dir <tmp> --unzip --target-org <sf_alias_or_username>`.
If one is set, the retrieved `ProductDiscovery.settings` file holds `promoRuleLibraryNameOrgValue`.

**To keep promotions, give the procedure the step instead:** `cci flow run prepare_promotions_default --org <cci_alias>`
when the default is this flow's library. With the step in it, the procedure was cleared and saved again on the page and
was still set after a reload. [Measured: 2026-12-28, 264, one Enterprise scratch org] Then select the procedure again if it is blank.

The steps below recovered the org by switching promotions off; it prices with this repo's default procedure, and no
other was tried. They switch promotions off for the whole org, so do not follow them on an org that prices through a
Promotion Execution step on that library. There, `configure_revenue_settings` run without its
`pricing_procedure` option keeps the org's own procedure selected, with a warning. Do not run it with that
option naming another procedure there, such as this repo's: it clears the org's procedure to select the one
named, and that save is refused when the named one has no step. If the
default procedure is blank there, select your own procedure again on the Revenue Settings page before you run
the task: with none selected, it checks this repo's context and then tries to select it, and while Promotions
for Transactions is on the page refuses that save, as above, since this repo's procedure has no step.
[Repo: tasks/rlm_configure_revenue_settings.py]
[Repo: robot/rlm-base/tests/setup/configure_revenue_settings.robot] (read from the task and its suite, not run on such
an org)

1. On the Revenue Settings page, switch **Promotions for Transactions** off and reload to check that it stayed off.
   This cleared the default library: retrieve the settings again and check that the field is gone. It also took the
   permission set `RevPromotionsManagement` off the org while the switch was off. A settings deploy could not clear
   the default (field left out or `xsi:nil`: old value kept; empty value: deploy failed)
   [Measured: 2026-12-24, 264, one fresh Enterprise scratch build], and the page's Rule Library list has no empty
   choice. A deploy that turned `enableGlobalPromotionsForRevenueCloud` off did not clear it either: the default stayed
   stored and the save was still refused. After such a deploy, turn the setting on again with a deploy, then use the
   switch on the page. [Measured: 2026-12-27, 264, one scratch org]
2. Set this repo's default procedure again: with none selected on the page, `cci task run configure_revenue_settings
   --org <cci_alias>`, which also sets this repo's other Revenue Settings values (with another procedure selected it
   keeps that one, with a warning). If your org has its own values there, select only the pricing
   procedure on the page instead; that save was accepted with no default library set. Check the page after a reload,
   and reprice the quote that failed.
3. To have promotions on again, run `prepare_promotions`. Then check that, after a reload, the switch is on and the
   default pricing procedure is still set, that a new retrieve has `promoRuleLibraryNameOrgValue` with the value
   `RLM_SalesTransactionPromotions`, and that `RevPromotionsManagement` is assigned again. Its absence is the
   check after step 1, not here. The page did not save the switch without a rule library; with one it was not tried.

In the run on which these steps were measured, step 3 only deployed the settings and set no default. Every settings file
then matched the one from before the default was set, and the rule libraries, the promotions and the quote's prices were unchanged.

## Line side panel (Promotions tab)

[Measured: 2026-12-16, 264.15.x, ent-r1 harness build, browser]
- The tab and the permission set below are on the org only while `enableGlobalPromotionsForRevenueCloud` is on, which
  a default build no longer turns on.
- Assign the standard permission set `RevPromotionsManagement` ("Apply Promotions on Sales Transactions") to
  anyone who opens the tab; a build assigns the licence only, and `prepare_promotions` assigns the set to the
  running user alone. (On 2026-12-27 the tab said "This page has an error" for that user too, on four scratch orgs
  with no default promotions library. With one on the sales transaction context the tab listed a promotion and applied
  it [Measured: 2026-12-28, 264, one Enterprise scratch org].) Without it the tab fails with "Something went
  wrong" because its query cannot read `QuoteLinePriceAdjustment.AppliedPromotionDate` and `CouponCode`. A
  custom permission set granting read and edit on those two fields plus Promotion read fixed the query but the
  promotion-details call still failed server-side, so use the standard set.
- An automatic promotion shows an "Applied" tick and an "Automatic" badge with no toggle and no remove control. A
  manual promotion shows an "Enable this promotion" toggle; switching it on previews the combined net before
  Save, and Save persists through Place Sales Transaction. Switching it off and saving removes only that row.
- Manual promotions stack with an applied automatic one rather than displacing it, under Class exclusivity and
  under Global exclusivity (set by sObject update, and again after recompile and reactivation). The automatic
  row kept its original applied date when the manual one was added.
- Entering the manual promotion's coupon code in "Add a Promo Code" was refused ("Enter a promo code that is
  eligible for this line item.") although the coupon was active; the toggle was the working path. [Open: cause.]
- Removing an automatic promotion: deactivate the promotion, then toggle off the manual one (or otherwise
  reprice) and save; the automatic row is dropped and the line returns to list. Until the save the panel still
  shows it as Applied. No non-removable flag exists, so deactivation is not blocked. [Open: whether deleting the adjustment row
  directly is permitted and removes the promotion.]

## Amend, renew and cancel

Help's rules, from the live page read 2026-12-23 because it is not in the snapshot [Help:
[Amend, Renew, or Cancel Assets][arc-help]]. For an asset that isn't ramped and has a promotion, its pricing
source decides what an amendment does:

- **List price:** the line is treated as a new sale line, so promotions are evaluated again.
- **Last transaction price:** the promotion carries over. The side panel shows no available promotions for the
  line; the product configurator does.

For every asset:

- The side panel offers eligible promotions on an amendment only when the pricing source is list price or empty,
  and only after an edit such as quantity, an attribute or the end date.
- An amendment, renewal or cancellation gives a promotion discount only together with another change that
  affects the price. To apply a promotion alone, change the quantity and change it back.
- Negative-quantity amendments and cancellations show no eligible promotions.
- Each application on a sale, amendment or renewal adds an Asset Action Source Price Adjustment record.

Measured with one automatic 12.5 percent promotion on an annual product, list price 360, sold at 315:

| Step | Net unit price | Reading |
|---|---|---|
| New sale | 315 | The asset got an `AssetActionSrcPriceAdjustment` row: source Promotion, value 12.5 |
| Amend +2, list price source | 315 | Evaluated again from list |
| Amend +2, last transaction source | 275.625 | The promotion applied again on the carried 315 |
| Renew, last transaction source | 275.625 | The same second discount |
| Cancel | credited at 315 | No promotion adjustment row on the line |

[Measured: 2026-12-14, 264.15.3, ent-r1 harness build] The procedure was a copy of the default with a
Promotion Execution step that had no condition, so check the net price of the first amendment and the first
renewal before relying on a setup like it. The renewal row got its discount with no other edit recorded,
which doesn't match Help's rule above that another change is needed.

**With the step this repo's flow adds, there was no second discount.** Its filter leaves out lines priced at the last
transaction price. A monthly product, list price 1,500, sold at 1,275 with one automatic 15 percent promotion: amended by
+1 at the last transaction price it stayed 1,275, and renewed it came to 6,375 a month for 5, which is 1,275 each. Neither line
got a Promotion adjustment row. The renewal line's `PricingSource` and `NetUnitPrice` were empty.
[Measured: 2026-12-29, 264, one Enterprise scratch org]

[arc-help]: https://help.salesforce.com/s/articleView?id=ind.rev_promotions_amend_renew_or_cancel_assets.htm&type=5
