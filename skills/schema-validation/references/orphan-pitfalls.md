# Orphan-cleanup pitfalls (verified from prior cleanup work)

Read this while you classify orphan fields, before you call a field a PDF artifact or remove one: how the v260 PDF
extraction polluted the ERD, the near-identical names that are different things, and the fields that look wrong and are
real.

## Pitfall 1: Ignoring the chapter-sweep signature
The v260 PDF extraction conflated fields from multiple objects in the same chapter into individual object field lists. Watch for:
- An entity with 20+ orphans where the canonical entity has only 4-10 flexFields → 100% PDF artifacts
- Top offenders historically: `AttrPicklistExcludedValue` (68 orphans, 4 real fields), `TaxPolicy` (61 vs 4), `QuoteLineRateCardEntry` (56 vs 7)

## Pitfall 2: Self-`Id` suffix orphans
A field like `EntityNameId` on `EntityName` is almost always a PDF artifact (related-list column harvested as a field). The actual field uses just the relationship name.

## Pitfall 3: Sibling-entity name pollution
PDF extraction sometimes attaches a sibling entity's fields to the wrong object. Example: `SeqPolicySelectionCondition` field-listed on `SequenceGapReconciliation`.

## Pitfall 4: Definition-vs-runtime split
DRO has paired entities — `FulfillmentStepDependencyDef` (design-time, references `DependsOnStepDefinition`) vs `FulfillmentStepDependency` (runtime, references `DependsOnStep`). Don't conflate.

## Pitfall 5: Polymorphic lookup confusion
Fields like `UsageEntitlementBucket.ProductId` don't exist as direct FKs — products reach those entities only through polymorphic `Parent`/`GrantBindingTarget` lookups.

## Pitfall 6: Casing matters
`Asset.RolledbackAssetAction` (lowercase 'b') is a PDF artifact — canonical is `RolledBackAssetAction` (capital 'B'). Same for `PricingAPIExecution` → canonical `PricingApiExecution`.

## Pitfall 7: Currency-conversion fields are real
The pattern `*CnvAmount` / `*CnvRate` / `*CnvDate` / `*IsoCode` IS canonical RC schema, gated by invoicing or multi-currency being enabled. Always keep these — they appear identically across CreditMemoLineTax and InvoiceLineTax.
