# Promotions — Promotion Execution Step Path and the Line Side Panel

The recommendation-engine chain is in [create-apply-verify.md](create-apply-verify.md). This file covers
the second path, promotions applied by a Promotion Execution step in the pricing procedure, and what a
rep sees and can change in the quote line side panel. Both are org-wide settings changes; make them in a
disposable org, not a shared one.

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
