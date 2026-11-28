# Attribute-based adjustments: bulk-create runbook

Read this when attribute-based adjustments must be created in bulk (a migration between orgs, a spreadsheet of
attribute discounts, a data plan) rather than one by one in the UI. The records and their limits are in
[`price-adjustment-schedules.md`](price-adjustment-schedules.md); the generic bulk and refresh rules are in
[`import-export-and-bulk-data.md`](import-export-and-bulk-data.md). Source tags are defined in
`.cursor/skills/skill-authoring/SKILL.md`.

## The model in one paragraph

An `AttributeBasedAdjRule` groups conditions. Each `AttributeAdjustmentCondition` names an attribute, an operator and a
value on a product. Each `AttributeBasedAdjustment` belongs to a rule and a schedule and carries the adjustment type and
value, and an `AttributeAdjConditionsHash` that the platform derives from the rule's conditions
[Repo: datasets/sfdmu/qb/en-US/qb-pricing/README.md]. Help describes saving a condition as regenerating the parent
hash [Help: ind.pricing_considerations_for_migrating_attribute_based_adjustments]. The hash is why order and batching matter.

## Runbook

1. **Prepare the schedule.** Use the single Attribute schedule (do not create one per currency)
   [Repo: datasets/sfdmu/qb/en-US/qb-pricing/README.md]. Write numeric values with a decimal (`10.0`), use no Boolean-type
   picklists, use only attributes that belong directly to the product's classification (not inherited ones), and
   avoid attributes with an overridden bundle context [Help: ind.pricing_attribute_based_pricing_limits]. Marking
   each attribute price-impacting and active is [inferred].
2. **Load in this order, each as its own step:** rules, then conditions, then adjustments
   [Help: ind.pricing_considerations_for_migrating_attribute_based_adjustments].
3. **Keep every condition of one rule in one batch.** Never split a rule's conditions across parallel batches; parallel
   inserts can produce hash conflicts that stop the adjustment applying
   [Help: ind.pricing_considerations_for_migrating_attribute_based_adjustments]. The plan lists rules, then
   conditions, then adjustments [Repo: datasets/sfdmu/qb/en-US/qb-pricing/export.json], following the parent-to-child
   array rule in `.cursor/skills/sfdmu-data-plans/SKILL.md`. Array order does not by itself place a rule's conditions in one batch;
   that one rule's conditions land in a single Bulk API batch is [Open: SFDMU Bulk API batching for a large
   condition set; settle by loading a rule with more conditions than one batch holds and comparing
   `AttributeAdjConditionsHash` on every `AttributeBasedAdjustment` of that rule].
4. **Key the records by name, not by Id.** The shipped plan upserts rules on `Name`, conditions on
   `AttributeBasedAdjRule.Name;AttributeDefinition.Code;Product.StockKeepingUnit` and adjustments on
   `AttributeBasedAdjRule.Name;PriceAdjustmentSchedule.Name;Product.StockKeepingUnit;ProductSellingModel.Name;CurrencyIsoCode`,
   so a rerun matches rather than duplicates [Repo: datasets/sfdmu/qb/en-US/qb-pricing/README.md].
   In a multicurrency org load one adjustment row per currency (`price-adjustment-schedules.md`, Troubleshooting).
5. **Refresh the adjustment decision tables** after the load and wait until they read Fresh
   ([refresh rule](import-export-and-bulk-data.md#after-load-refresh-rule)).
6. **Validate.** No single check across all migrated records was found [inferred]; validate in the Pricing Operations Console, then
   price one product that each rule covers and confirm the Attribute Based step in the waterfall.
   Help says to validate migrated records in the Pricing Operations Console and run a validation transaction
   [Help: ind.pricing_considerations_for_migrating_attribute_based_adjustments]; the per-rule waterfall check is
   repo advice [inferred]
   (`../pricing-procedures/pricing-preference-and-plan-cache.md`, section 3, for reading it).

## When an adjustment does not apply

If the record looks right and the table is Fresh, suspect a hash mismatch. Help says to compare the hash the Operations Console
shows with the hash value of the Attribute Adjustment Conditions record
[Help: ind.pricing_considerations_for_migrating_attribute_based_adjustments]; this repo stores `AttributeAdjConditionsHash` on the
rule's `AttributeBasedAdjustment` records [Repo: datasets/sfdmu/qb/en-US/qb-pricing/README.md]. [Open: describe
`AttributeAdjustmentCondition` and `AttributeBasedAdjustment` for a hash field, query each with the Console value, and read which
record's value matches: a match on the adjustment means the repo location is the one to compare; a match only on the condition means
the Help location is.] If they differ, open any affected condition and save it unchanged, which regenerates the parent hash, then price
again [Help: ind.pricing_considerations_for_migrating_attribute_based_adjustments].
On a 264 org built from main the shipped plan's stored `AttributeAdjConditionsHash` for a rule is the same on every currency row of that rule, and a rerun that
leaves the conditions intact leaves it unchanged [Measured: 2026-11-28, 264, scratch]. The qb-pricing adjustment CSV has no hash
column [Repo: datasets/sfdmu/qb/en-US/qb-pricing/AttributeBasedAdjustment.csv], so 264 derives the field [inferred].
Other causes: a numeric value without a decimal, an inherited or Boolean-picklist attribute, a
date outside the effective range, a stale table (decimal rule: [Help: ind.pricing_attribute_based_pricing_limits]; others: `price-adjustment-schedules.md`, Troubleshooting).

[Open: whether a load that follows the order but splits one rule's conditions over several batches always yields a
hash mismatch, and whether a single-row condition edit after the load is enough to repair a whole rule. Settle on a
fresh 264 org: load a rule with three conditions in three separate API calls, compare the adjustment hash and price a
matching line, then save one condition unchanged and price again.]
