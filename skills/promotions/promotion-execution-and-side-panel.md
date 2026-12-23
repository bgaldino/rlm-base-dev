# Promotions — Promotion Execution Step Path and the Line Side Panel

The recommendation-engine chain is in [create-apply-verify.md](create-apply-verify.md). This file covers
the second path, promotions applied by a Promotion Execution step in the pricing procedure, what a
rep sees and can change in the quote line side panel, and promotions on amend, renew and cancel. Setting up
the step path and the side panel changes org-wide settings; do it in a disposable org, not a shared one.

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
