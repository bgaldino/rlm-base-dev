# Pricing Setup: Worked Examples

> Sub-file of `skills/pricing-setup/SKILL.md`. Release 264 / API v68.0. Source tags are defined there.

**Runtime user prices nothing in the UI.** Check the Run Time permission set, then the
org-wide defaults for Price Book, Expression Set and Price Adjustment Schedule
([`org-enablement-and-permissions.md` → Record sharing](org-enablement-and-permissions.md#record-sharing)).

**New volume discount is ignored.** Confirm the tiers are in date (an inactive schedule still prices on 264)
([`price-adjustment-schedules.md`](price-adjustment-schedules.md)), refresh the adjustment
tier table, then check the Volume Discount element
([`../../pricing-procedures/references/elements/volume-and-tier-discount.md`](../../pricing-procedures/references/elements/volume-and-tier-discount.md)).

**Price Propagation is off in the shipped procedures, on purpose.** Every pricing procedure the repo ships sets
`IsPropagationEnabled` false on its Pricing Setting step, and the owner decided to keep it off (todo 506). Before
turning it on in a copy, read
[`../../pricing-procedures/references/elements/price-propagation.md`](../../pricing-procedures/references/elements/price-propagation.md):
what the element computes, its placement rules next to Discount Distribution Service, and what was measured.

**A custom decision table is not offered in the Builder.** Map it in the recipe for the
procedure's subtype and sync ([`pricing-recipes.md`](pricing-recipes.md)).

**Renewal uplift by CPI.** Create the index rates and revision policy
([`price-revision-policies.md`](price-revision-policies.md)), then configure the Price
Revision element ([`../../pricing-procedures/references/elements/price-revision.md`](../../pricing-procedures/references/elements/price-revision.md)).
This repo's CPI data load is in [`../../pricing-wiring/references/price-revision-cpi.md`](../../pricing-wiring/references/price-revision-cpi.md).
