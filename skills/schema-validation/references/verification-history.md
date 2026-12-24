# What earlier ERD refreshes verified

Read this when you need to know what a past refresh checked, repaired or carried forward, or where the 262 findings are
kept. The current state (the 2026-11-29 capture) is in [`SKILL.md`](../SKILL.md#what-was-verified).

**264 (2026-08-15).** `erd-data.json` is a 264 capture: 263 objects and 4,252 fields
(674 relationships) at that refresh. Cross-validated across two 264 `ent` scratch orgs, which
agreed field-for-field — 254 describable objects, 3,913 platform fields each. 264 had no
schema definitions or Metadata Coverage Report at this refresh (264 definitions became available
on 2026-11-24; its verification pass is pending), so the
verification below carries forward from 262 rather than being re-run, and a live org is ground
truth for this release. The refresh added 70 fields and 12 relationships, removed the 8 fields
264 retired, and left the previous release's documented orphan set untouched. The delta file,
`scripts/erd/schema_diff/262-vs-264-diff.md`, was regenerated on 2026-11-29 against the later
capture, so its counts differ from this pass's.

Three data-quality classes were also repaired against the org, all pre-existing:
8 relationship rows whose target contradicted the org (including
`ProductUsageResourcePolicy.UsageAggregationPolicyId`, which pointed at
`UsageResource` instead of `UsageResourceBillingPolicy` — the same accumulation
policy that `UsageResourcePolicy.UsageAggregationPolicyId` also binds, at resource
rather than product-and-resource level, so neither is the sole binding site);
94 reference fields with a null `refersTo`;
and 10 `refersTo` values whose casing matched no ERD node, which silently broke
traversal (`PricebookEntry` vs the ERD's then-key `PriceBookEntry`, since renamed).
Later, every reference field gained a relationship row for each of its targets that is
an ERD node (a polymorphic field one per target), and the field types were aligned with the 264 snapshot
(`scripts/erd/schema_diff/264-schema.json`) on reference-ness: fields it types as
references are typed `reference`, and fields it types otherwise lost the `reference` type
and `refersTo` they had carried from the docs. The relationship count under *What Was Verified* in `SKILL.md` is after both.

**262 (2026-05-27).** 127 entities individually verified against the platform's
schema definitions.
Outcome: 498 PDF artifacts removed, 38 orphans remain (all explicitly-documented
feature-gated or cross-cloud fields). Findings persisted at:

- `.agents/artifacts/topics/orphan-fields/orphan-field-ownership.json` — structured per-entity classification database
- `.agents/artifacts/topics/orphan-fields/orphan-field-ownership.md` — narrative research findings
- The 262 schema audit (private artifacts): the 262 release schema research
- The 262 cross-validation (private artifacts): cross-validation between the platform's schema definitions and org introspection
