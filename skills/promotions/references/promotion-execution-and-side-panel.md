# Promotions — Promotion Execution Step Path and the Line Side Panel

The recommendation-engine chain is in [create-apply-verify.md](create-apply-verify.md). This file covers
the second path, promotions applied by a Promotion Execution step in the pricing procedure, what a
rep sees and can change in the quote line side panel, the org setup the Get Eligible Promotions API needs, and
promotions on amend, renew and cancel. Setting up the step path, that API and the side panel changes org-wide
settings; do it in a disposable org, not a shared one.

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

- Turn the promotions settings on before creating the rule library. With the evaluation, Revenue Cloud and
  catalog switches off (Unified Promotions itself on), a procedure with a Promotion Execution step failed
  the whole pricing call with `SF-Pricing-00024` ("We couldn't retrieve the promotion details needed for
  pricing"). A library created while they were off kept failing after they went on; a new library, with
  promotions created afterwards, worked.
- `ShouldEvaluatePromotions` false on the header is not an off switch here: the call still failed with the
  settings off, and promotions still applied with them on (headless calls).
- While an org default promotions library is set, Revenue Settings accepts only a default pricing procedure
  whose Promotion Execution step uses that library ("Add a Promotion Execution element to the default
  transaction pricing procedure for this org...").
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
| The one `prepare_promotions` creates, on the cart context `ExtendedCartEligiblePromotion` | 500 "The field inputPayload can't be empty" |
| One on `RLM_SalesTransactionContext` | 201, for a quote and for an order, naming only the covered line |

With the right default, a line with no promotion returns an empty list and a line of another transaction
returns 400 "Specify valid line item IDs."

> **Try this on a disposable org first. A settings deploy could not clear the default once it was set.**
> Leaving the field out of the file, or sending it as `xsi:nil`, deployed successfully and kept the old value;
> an empty value failed the deploy. Setting it to another library worked. On another build, an
> org default promotions library made Revenue Settings accept only a default pricing procedure whose Promotion
> Execution step uses that library (above); not checked with the field set here. [Open: does a quote still
> price the same with a default library set and a default procedure that has no Promotion Execution step, as
> this repo's has not]

Turn the promotions settings on first (`cci task run deploy_promotions_settings --org <cci_alias>`): a library
created while they are off keeps failing (above). The run's user also held `PromotionDesignerBasic` and
`RevPromotionsManagement`, which step 2 of `prepare_promotions` assigns. [Open: do these calls need them]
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

   A `GET` on the same path must then list all ten `mappingName` values.
   The run added the last two after the version was Active, and that was accepted too. Without them a promotion
   with a coupon was created but could not be activated (403, naming them). The same error names
   `cartCouponCode`, but this usage type refuses that mapping and activation worked without it.
3. Activate it: `PATCH /sobjects/RuleLibraryVersion/<id>` with `{"Status": "Active"}`. The id, and afterwards the
   read-back (`Active`): `SELECT Id, VersionNumber, Status FROM RuleLibraryVersion WHERE RuleLibraryId = '<id>'`.
4. Make it the default: retrieve the `ProductDiscovery` settings, add this field to the retrieved file, keep its
   other values, and deploy it: `<promoRuleLibraryNameOrgValue>LIBRARY_NAME</promoRuleLibraryNameOrgValue>`.
   [Open: does the field take the library's `Name` or its `ApiName`? The run's library had the same value for
   both; deploy the field for a library where they differ, and read it back.] The 264 guide page for
   `ProductDiscoverySettings` does not list the field. Read it back with a new retrieve and compare it with the
   library you meant.
5. Create a promotion in this library and activate it ([create-apply-verify.md](create-apply-verify.md)). With
   the API, name this library in `ruleLibrary`. With `manage_promotions`, set `ruleLibraryName` in the definition
   to this library's `Name`; without it the task takes `GlobalPromotionsManagement` when that is complete
   [Repo: tasks/rlm_promotions.py]. Until a promotion was active, the call returned an empty list.
   [Open: does the call return a promotion compiled into a library other than the default]

## Line side panel (Promotions tab)

[Measured: 2026-12-16, 264.15.x, ent-r1 harness build, browser]
- Assign the standard permission set `RevPromotionsManagement` ("Apply Promotions on Sales Transactions") to
  anyone who opens the tab; a build assigns the licence only, and `prepare_promotions` assigns the set to the
  running user alone. Without it the tab fails with "Something went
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
which doesn't match Help's rule above that another change is needed. [Open: repeat the last transaction rows
with the step kept off those lines; expect 315 and no second adjustment]

[arc-help]: https://help.salesforce.com/s/articleView?id=ind.rev_promotions_amend_renew_or_cancel_assets.htm&type=5
