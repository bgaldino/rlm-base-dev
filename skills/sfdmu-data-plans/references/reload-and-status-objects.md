# Reloading a Plan and Reload-Safe Status Objects

Moved from `SKILL.md`. Reload behavior for a plan already loaded into a live org, the qb-rating status-object pattern, a field that another task rewrites, and scoping a delete that has to stay.

## Reloading a Plan Into a Live Org

Plans are written for a **fresh org**. Re-running one into an org that already has
assets, entitlements, or other transactional data can duplicate or fail — and the
failure mode differs by operation. Check before re-running:

| Operation | Re-run into a used org |
|-----------|------------------------|
| `Upsert` / `Update` | ✅ No duplicates — matches on externalId (qb-pcm, qb-billing, qb-tax). ⚠️ Not the same as "the change applies": objects carrying `skipExistingRecords: true` (for example qb-billing's payment terms and items, billing policies, treatments and treatment items, and `ProcedurePlanSection` in procedure-plans) skip matched rows entirely in that pass, so a **correction** to existing data silently does not land unless a later pass writes it (qb-billing's passes 2 and 3 update only Draft policies, treatments and treatment items). |
| `Insert`, **no** `deleteOldData` | ⛔ **Duplicates every row.** No matching happens at all. |
| `Insert` + `deleteOldData: true` | ⛔ Blocked when live records reference the design-time rows it must delete first |

The QB pricing, rates and rating plans now reload into a built org without deleting
anything (todo 298). They match existing rows on their externalId, and Status is never
sent to an Active record:

- **`qb-pricing`**: every object is `Upsert`/`Update`/`Readonly`.
  `prepare_pricing_data` no longer runs `delete_quantumbit_pricing_data`, which is
  kept for a manual full teardown only.
- **`qb-rates`**: two passes, and no `deleteOldData`.
  - Pass 1 upserts `RateCardEntry` with `skipExistingRecords`, so a missing entry is
    inserted as Draft (RABT must be inserted under a Draft entry).
  - Pass 2 updates it without Status.
  - `prepare_rating` no longer runs `delete_qb_rates_data`.
  - The platform still locks activated rate data: an Active or Inactive entry accepts only
    Status changes, Inactive can't return to Draft, and an RABT under an Active entry can't
    be edited [Measured: 2026-12-14, 264.15.3, ent-r1 harness build]. A correction to either needs a new Draft entry
    created in the org, with the old one retired; deactivating first doesn't unlock the entry.
    While the old entry exists, a changed CSV row can't add the replacement: its key matches [inferred].
    The other route is the org-wide teardown (`delete_qb_rates_data`) and a reload; it fails while `AssetRateCardEntry`
    records reference the entries.
    [Open: whether a replacement can sit on the same rate card beside the old entry, and in
    which order to retire and activate; an RABT edit under an Inactive entry.]
- **`qb-rating` + `qb-rating-entitlements`**: same pattern (see *Reload-Safe Status
  Objects and Child Lookups* below).
- **`UnitOfMeasureClass` in every pcm plan** (qb en-US and ja, q3; mfg excludes it): `Upsert` +
  `skipExistingRecords: true`, so a pcm reload never sends `Status=Draft` to a class that
  `activate_rating_records` has activated. The class is created Draft because the
  platform allows nothing else; a correction to an existing class's other fields lands only
  through qb-rating's or q3-rating's pass 2, for the classes those plans carry. ja has no such
  pass. mfg has no classes and no rating plan, so mfg-pcm declares the object `excluded`.

**An object that can't be updated through the API can't be upserted.** SFDMU 5.8.0 changes `Upsert` to `Insert` for it, reads no target rows and exits 0, so every load adds the rows again:
two loads of one `BillingBatchFilterCriteria` row left two [Measured: 2026-12-24, 264, scratch]. Create such rows in a step that adds only what is missing, as `activate_ledger_rule_filters` does.

**A load that fails partway can leave children that no reload repairs** (todo 330). When
SFDMU rejects a parent row, it still inserts the children that look it up, with that lookup
blank. A later reload matches those children on their key, but it can't set a lookup the
platform makes **create-only** (createable, not updateable). The child stays wrong until it
is deleted and inserted again. Optional (nillable) create-only lookups in the qb and q3 plans
(264 schema):

| Object.field | Plans |
|---|---|
| `ProductAttributeDefinition.AttributeCategoryId`, `.OverriddenProductAttributeDefinitionId` | qb-pcm, q3-pcm |
| `ProductClassificationAttr.AttributeCategoryId` | qb-pcm, q3-pcm |
| `ProductClassification.ParentProductClassificationId` | qb-pcm, q3-pcm |
| `ProductRelatedComponent.ChildProductId`, `.ChildProductClassificationId`, `.ParentSellingModelId` | qb-pcm, q3-pcm |
| `ProductSellingModelOption.ProrationPolicyId` | qb-pcm, q3-pcm |
| `AttributeDefinition.PicklistId` | qb-pcm, q3-pcm |
| `Product2.UnitOfMeasureId` | qb-pcm, q3-pcm |
| `AttributeBasedAdjustment.ProductSellingModelId`; `BundleBasedAdjustment.ProductSellingModelId`, `.ParentProductSellingModelId`, `.RootProductSellingModelId` | qb-pricing, q3-pricing |
| `GeneralLedgerAcctAsgntRule.LegalEntityId` | qb-billing |

(Required create-only lookups, such as a master-detail parent, make the child insert fail outright
instead.) So when a load reports rejected rows, fix the cause, delete the children inserted in
that run whose create-only lookup is blank where the plan's CSV has a value, and reload. Then check what users see:
`python scripts/sfdmu_product_view.py capture --target-org <org> --shape <qb|q3|mfg> --out <file>` reads
the configurator's view (PCM `/connect/pcm/products/bulk`) and list prices. `compare <baseline>
<candidate>` diffs it against a single-shape build. Run it after any layered load or rename.

**To add one product to a live org, load it surgically** — insert just the new
records and their relationships (a throwaway script or anonymous Apex), rather than
re-running the plan. Then:

1. **Still commit the new rows to the plan CSVs** so a *fresh* build picks them up.
2. Update the plan README and re-run `check_plan_readme_consistency.py --strict`.
3. **Verify plan-level wiring on the next full `prepare_rlm_org` build** — a
   surgical load proves the *records* work, not that the *plan* creates them
   correctly. Track that verification as owed work until it runs.

---

## Reload-Safe Status Objects and Child Lookups (qb-rating pattern)

The design behind this pattern (shape ownership, how to add a data shape, the remaining destructive
operations and their guardrails) is in
[docs/analysis/sfdmu-data-shape-layering.md](../../../docs/analysis/sfdmu-data-shape-layering.md).

Rating records (and many other RLM design-time objects) can't be deleted while Active, and a
`Status` sent on update either fails (`ProductUsageResource` rejects Active -> Draft) or silently
demotes the record (`ProductUsageGrant`). `qb-rating` and `qb-rating-entitlements` show the
pattern that reloads a built org with no deletes and no status changes (live-verified 2026-10-30):

1. **Two passes per status object.** Pass 1: `Upsert` + `skipExistingRecords: true` with the full
   CSV (Status = Draft), which inserts missing rows and never touches existing ones. Pass 2: `Update` with
   `Status` removed from the query and from `objectset_source/object-set-2/<Object>.csv`, so a
   correction to another field can land, unless the platform locks that field on an Active
   record (see below). Activation stays in Apex. Don't use
   `excludedFromUpdateFields: ["Status"]` instead: in 5.8.0 it strips the field from inserts too,
   and Status is required on insert.
2. **Declare every lookup's parent in each pass**, even if only as `Readonly` with no CSV (a single-field
   lookup resolves from the org; a parent reached through a `$$` composite column provisionally keeps
   its CSV, see [*Where a plan's CSVs live*](csv-locations-and-remedies.md#where-a-plans-csvs-live)). An `Update` row whose lookup target object isn't in the pass is sent with that lookup **null**:
   qb-rating's pass 2 blanked `UnitOfMeasureClass.BaseUnitOfMeasure` until `UnitOfMeasure` was
   added as `Readonly`.
3. **A child that can only match on its parent's composite traversal key** fails on 5.8.0
   (upstream #1218: the child's target query drops the parent prefix, "Didn't understand
   relationship 'Product'"). Match it on the direct lookup (`ProductUsageResourceId`) in a
   **separate plan that runs after the parent's**, and add a `parent_id_lookups.json`:
   `LoadSFDMUData` resolves the target Ids from the CSV's portable key columns into a temp copy
   (`scripts/sfdmu_id_lookups.py`), and extraction turns the Ids back into keys. Tracked CSVs
   never carry Ids. The parent is declared `Readonly`, `externalId: Id`, with one field besides
   `Id` (an Id-only Readonly object is dropped: "Only Id remains").

The platform still locks some fields on Active records: `ProductUsageResource.EffectiveEndDate`
while its grant is Active, `UsageResource` fields tied to active rate card entries or grants, every field
but Status on an Active or Inactive `RateCardEntry`, and an RABT under an Active one. Pass 2 then fails the load with the
platform's message; it never skips the row silently.

---

## A Field That Another Task Rewrites

When another task later rewrites a field (an overlay that resequences, for example) and a rerun must not undo it, use `Upsert` +
`skipExistingRecords: true`. Don't use `excludedFromUpdateFields` for this: in 5.8.0 the insert payload is cloned from the `fieldsToUpdate` list, so new rows are inserted without the field. On `ProcedurePlanSection` the platform then rejected them ("This sequence already exists"; todo 316).

---

## Scoping a Delete That Has to Stay

Misapplied, `deleteOldData: true` wipes data that Upsert would have safely matched: an unscoped delete on qb-rating stripped every policy from the Active usage resources on a reload of a built org (todo 298), which is why that plan now matches instead of deleting (see *Reload-Safe Status Objects and Child Lookups* above).

**Scoping a delete that has to stay (verified, SFDMU 5.8.0, todo 331).** Prefer matching: on the 5.6.4+ floor every remaining delete can be dropped in favour of Upsert matching. If one can't, scope it:

- A `deleteQuery` WHERE can traverse a relationship. `SELECT Id FROM FulfillmentWorkspaceItem WHERE FulfillmentWorkspace.Name IN ('…')` selected only that shape's items on a qb org (run under `--simulation`), where the unscoped delete selected another shape's too. A malformed `deleteQuery` fails at startup.
- Scope on a **parent's stable key**, never the child's own auto-number `Name`, which changes on every delete-and-reinsert. Keep the IN list in step with the plan's parents: a parent added to the CSV but not to the list is left behind on reload.
- A scope doesn't get past records the platform won't delete (Active rating records, rows live entitlements reference). Only matching does.
- **Probe a delete safely with simulation.** `sf sfdmu run … --simulation` runs the delete query and logs `Amount of records to delete: N` (or `No records to delete`) but skips all DML, so it shows what a reload would delete without deleting it. On an org whose My Domain looks like production, pass `--canmodify <instance host>` as `LoadSFDMUData` does, or SFDMU prompts and aborts.
