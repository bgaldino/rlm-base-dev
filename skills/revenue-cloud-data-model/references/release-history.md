# What each release changed in the data model, and how it was verified

Read this when a field an older query or plan names is gone in 264, when you compare 262 or 260 with 264, when you need
to know what a count or a delta was measured against or where the uncommitted evidence is kept, or before you cross-validate the committed snapshot.

## How the 264 ERD was verified

**Verified 2026-11-29 against** one fresh 264 default build, captured as the committed
`scripts/erd/schema_diff/264-schema.json` (256 objects / 3,958 fields).

**Verified 2026-08-15 against:**
- Two fresh `prepare_rlm_org` 264 scratch orgs — `<merged-org-alias>` and
  `<fresh-org-alias>` (Winter '27, API v68, `ent` shape). They agreed
  field-for-field (254 objects / 3,913 fields each); that capture has since been replaced.
- The committed 262 snapshot `scripts/erd/schema_diff/262-schema.json` as baseline —
  the same artifact the previous refresh was built from, and the same org shape, so
  that pass's delta was not confounded by shape differences. The committed diff now
  targets the 2026-11-29 tax-off build, so six of its removals are a feature artifact
  (see the tax caveat in `scripts/erd/schema_diff/262-vs-264-diff.md`).
- The platform schema definitions and the 127-entity orphan classification carried forward from the
  262 pass (`.agents/artifacts/topics/orphan-fields/`); not re-run for 264.

## 262 → 264 delta

**262 → 264 delta:** counts are in the generated
`scripts/erd/schema_diff/262-vs-264-diff.md`. It reports 14 field removals; six are tax fields
a tax-off build does not describe, not retirements. The other 8 are in the usage domain, and
**7 of the 8** are one coherent
change rather than attrition — 264 moved the usage policy bindings off the definition
and runtime objects and onto `ProductUsageResourcePolicy`, the
**product-and-resource-specific** binding site. The 8th,
`TransactionUsageEntitlement.DrawdownOrder`, is a separate change and is the row most
often got wrong — see the table below.

⚠ **PURP is the new binding site, not the only one.** `UsageResourcePolicy` still
carries the same four lookups (`RatingFrequencyPolicyId`,
`UsageAggregationPolicyId`, `UsageCommitmentPolicyId`, `UsageOveragePolicyId`) in a
264 org, bound at **resource** level rather than product-and-resource. Verified on
`<merged-org-alias>` and `<fresh-org-alias>` (2026-08-15) and in the committed 2026-11-29
snapshot. When you need the policy that applies
to a specific product's use of a resource, read PURP; `UsageResourcePolicy` is the
resource-wide default.

| Removed in 264 | Where the binding lives now |
|---|---|
| `TransactionUsageEntitlement.ChargeForOverage`, `.RatingFrequencyPolicyId`, `.UsageAggregationPolicyId` | Design time: `ProductUsageResourcePolicy` → `UsageOveragePolicy` / `RatingFrequencyPolicy` / `UsageResourceBillingPolicy`. Runtime: the same three lookups on `BindingObjUsageRsrcPlcy`, the replacement the release note names |
| `TransactionUsageEntitlement.DrawdownOrder` | **Not on PURP** — PURP has no drawdown field. In 264 `DrawdownOrder` lives on `ProductUsageGrant` (design time) and on the per-transaction policy objects `QuotLineItmUsageRsrcPlcy`, `OrderItemUsageRsrcPlcy` and `BindingObjUsageRsrcPlcy` (runtime). The maintained rating plans already carry `ProductUsageGrant.DrawdownOrder`. |
| `UsageResource.UsageResourceBillingPolicyId` | `ProductUsageResourcePolicy.UsageAggregationPolicyId` |
| `RatingFrequencyPolicy.ProductId`, `.UsageResourceId` | `ProductUsageResourcePolicy.RatingFrequencyPolicyId` (the policy no longer knows its own product/resource) |
| `ProductUsageGrant.OverageChargeable` | `UsageOveragePolicy.OverageChargeable` via `ProductUsageResourcePolicy` |

Only **one** of the eight broke the 264 compile: `TransactionUsageEntitlement.ChargeForOverage`,
which `RLM_UsageUploaderController` read in two places, fixed in #365. #365 names the
other three `TransactionUsageEntitlement` removals alongside it and sources chargeability
from the replacement `UsageOveragePolicy.OverageChargeable`, so those were already known
there — what this diff adds for them is the schema record, not the discovery. Genuinely
first recorded here: `UsageResource.UsageResourceBillingPolicyId`, both
`RatingFrequencyPolicy` lookups, and the removal of `ProductUsageGrant.OverageChargeable`
(which #365 implied by reading from the policy instead, but never stated).
Both `RatingFrequencyPolicy` removals were selected by the `qb-rating` and
`q3-rating` export queries until pack 127 dropped them; the shipped plans now select
only `Name`, `RatingDelayDuration` and `RatingPeriod`. Full diff at
`scripts/erd/schema_diff/262-vs-264-diff.md`.

## 260 → 262 delta (previous refresh, kept for history)

**260 → 262 delta:** **Field-level additive** (45 fields added, 0 removed, 0 type changes, 2 polymorphic-reference targets expanded — e.g. `Invoice.ReferenceEntityId` now also accepts `Opportunity`/`Quote`) with **value-level picklist deltas** of 243 added and 62 removed. The 62 picklist removals are IANA TimeZone renames on datetime-zone fields plus cleanup of unused industry-specific `UsageType` values (`InsuranceRuleAction`, `StageManagement`) on fulfillment objects and a few miscellaneous values. Every removed value was cross-referenced against every CSV under `datasets/sfdmu/{qb,q3,mfg}/**` — **zero maintained-plan rows reference any removed value**. Nine objects with deltas appear in existing SFDMU plans per `scripts/erd/schema_diff/260-vs-262-diff.md` `--impact` output, but **no SFDMU remediation is required**: additive fields cannot break existing CSV imports, and the removed picklist values aren't in use. Full diff at `scripts/erd/schema_diff/260-vs-262-diff.md`.

## The generated delta files

- `scripts/erd/schema_diff/262-vs-264-diff.md` — current verified release delta (262 → 264), including the SFDMU plan `--impact` cross-reference
- `scripts/erd/schema_diff/260-vs-262-diff.md` — previous release delta, kept for history

## Second-org cross-validation of the committed snapshot

⚠ **The second-org cross-validation is not a committed artifact.** The 2026-08-15 capture was dual-sourced, and its second extraction was not stored, so the repo does not carry two 2 MB snapshots per release. The committed 2026-11-29 capture is a single build with no second-org check. To cross-validate it, extract the ERD's own object list from a second org of the same release and diff:

```bash
python "<skill_dir>/../../scripts/erd/schema_diff/extract_schema.py" --org <second-alias> \
    --output /tmp/crossval.json
```

Pass **neither** `--objects` nor `--all-objects`: the default reads the object list
straight from `erd-data.json`, which is what you want. `--all-objects` fails outright
with `EXCEEDED_ID_LIMIT`, because `EntityDefinition` does not support `queryMore()`.
Re-run on 2026-08-15 against `<fresh-org-alias>`: 254 objects / 3,913 fields,
**0 field-set and 0 `referenceTo` differences** vs the capture then committed. The 9
objects reported missing were the documented feature-gated set, not a discrepancy. The two
Recipient objects joined the ERD on 2026-11-28, and the 2026-11-29 capture describes them.
Full workflow in `skills/schema-validation/SKILL.md`.

## Why the gap counts in the validation report fell

The gap counts fell from the 262 baseline because `--patch` added every field the
org had and orphan-cleanup batches plus the fields 264 retired were removed deliberately;
`--patch` adds fields and corrects existing ones but never deletes a field, so it cannot
reduce the ERD-side count.

## Internal-only sources

Internal-only (not committed; intentionally git-ignored):
- `.agents/artifacts/topics/orphan-fields/orphan-field-ownership.json` — per-entity ownership classification for 127 verified entities (used by the `orphan_batch_helper.py` workflow; not required to audit any claim in this skill).
- `docs/erds/orphan-candidates-after-batch*.md` — per-batch orphan classification reports produced by the cleanup workflow. The final outcome of the cleanup is already baked into `erd-data.json` and `validation-report.md`; the intermediate batch reports are local artifacts only.

## The per-domain counts

`python "<skill_dir>/../../tests/erd/test_erd_doc_counts.py"` enforces the Domain Overview counts in `SKILL.md`, with the
rule for making them, and the count in every `references/domains/*.md`. These numbers had drifted to describe
nothing measurable before it existed, so refresh the data and rerun rather than editing a cell.
