# SFDMU v5 bugs: Bug 4 and #1218 in detail, and the four fixed ones

Part of the `sfdmu-data-plans` skill ([`SKILL.md`](../SKILL.md)). Read this when a lookup loads blank, a load stops with `Didn't understand
relationship`, a reload adds duplicates, or a plan or a comment cites one of the older bugs. The rules that follow from them are in `SKILL.md`.

## Bug 4 — `$$` Lookup Reference Columns That Don't Match the Parent's Key

**Problem:** When an object has a self-referential lookup (e.g., `ProductComponentGroup.ParentGroupId` → `ProductComponentGroup`) and the CSV uses `$$` composite key notation for that reference (e.g., `ParentGroup.$$Code$ParentProduct.StockKeepingUnit`), SFDMU cannot resolve the parent record. The MissingParentRecordsReport shows anonymized hashes instead of matched records, and the lookup fields are left null after import — even though the parent records exist and SFDMU runs multiple passes.

**When it fails, and when it doesn't (verified on built orgs, 2026-11-03).** A cross-object `$$` lookup column resolves when its parts are exactly the parent object's `externalId`, declared in the same pass. qb-pricing's `Pricebook2.$$Name$IsStandard` and `ProductSellingModel.$$Name$SellingModelType`, qb-rates' `RateCardEntry.$$…` (128 RABT, none with a null entry) and qb-billing's `AccountingPeriod.$$Name$FinancialYear` (588 rows, none null) all load. It fails when the reference is **self-referential**, as above, or when the plan keys the parent differently (a `$$` of three parts against a parent keyed on `Name`). `scripts/ai/check_sfdmu_layering.py` flags a populated column in either shape, and lists the one known case that is harmless.

**Fix:** Use simple single-field references for self-referential lookups:
- Change `ParentGroup.$$Code$ParentProduct.StockKeepingUnit` → `ParentGroup.Code`
- Ensure the `externalId` for the object is the simple field (e.g., `Code`) — not a composite
- This works when the simple field is unique (or unique within the context of the plan)

**Example (ProductComponentGroup):**
```
# BROKEN — ParentGroup reference uses $$ composite, SFDMU cannot resolve
Header: $$Code$ParentProduct.StockKeepingUnit,...,ParentGroup.$$Code$ParentProduct.StockKeepingUnit
Value:  Cooling;QB-QRack-750,...,Computing;QB-QRack-750
externalId: "Code;ParentProduct.StockKeepingUnit"

# WORKS — ParentGroup reference uses simple field
Header: Code,...,ParentGroup.Code
Value:  Cooling,...,Computing
externalId: "Code"
```

**Fix:** for a self-reference, use a simple single-field reference. For a cross-object reference, either do the same or key the parent on exactly the `$$` parts.

## #1218 — A Composite Parent Key of Relationship Fields Only

**Problem:** SFDMU 5.8.0 looks up a child's existing records through the parent's key, but drops the parent's own prefix (upstream issue #1218). If the parent has a composite key made only of relationship fields, and the child has no relationship of one of those names, the query fails with `Didn't understand relationship '<name>'` and the load stops before it writes a row. `mfg-pcm` did this with `ProductClassificationAttr` keyed on `ProductClassification.Code;AttributeDefinition.Code;AttributeCategory.Code`: its child `ProductAttributeDefinition` has no `ProductClassification`.

A real load of one record of each object stopped with `Didn't understand relationship 'ProductClassification'` and wrote nothing. With the parent keyed on `Name` and nothing else changed, the same load updated both existing records and added none. [Measured: 2026-12-24, SFDMU 5.8.0, 264, scratch, real loads]

Two earlier records are simulations, which write nothing: the whole `mfg-pcm` plan (2026-12-24), and the children of `ProductUsageResource` in the rating data, which failed on `'Product'` (2026-10-30) and are in their own plan for that reason ([`qb-rating-entitlements`](../../../datasets/sfdmu/qb/en-US/qb-rating-entitlements/README.md)).

**When it doesn't fail:** the parent has a direct field in its key (`ProductClassification.Code;Name` loaded in the same test), its key is one relationship field (`ProductClassification.Code` loaded too), or the child happens to have every relationship in it (`RateCardEntry` and `RateAdjustmentByTier`).

**Fix:** key the parent on a direct field that is unique in the plan and in the org, such as `Name`. If there is none, put the child in its own plan that matches on the parent's Id (see [`reload-and-status-objects.md`](reload-and-status-objects.md)). `scripts/ai/check_sfdmu_layering.py` reports the shape as `parent-key`.

In `mfg-pcm`, an object that works around one of these two bugs says so in its `$comment` in `export.json`, starting `SFDMU workaround (1218):` or `SFDMU workaround (Bug 4):`. Other plans have the same keys without that comment, so search for the keys too.

## A Lookup Queried Only Through Its Relationship

**Problem:** a query with `Parent.Field` and no `ParentId` never writes the lookup. SFDMU logs `Referenced field removed from the script query. It will be added automatically if required`, exits 0, and loads the row with the lookup blank. No missing-parent report is written, and a rerun reports the row as unchanged. `qb-approvals` loaded its alerts without their email templates this way.

**Fix:** name the lookup field, `ParentId`; `Parent.Field` beside it is optional, as the shipped plans that name only the Id field show. The CSV still carries only `Parent.Field`. An object loaded in two passes is right if any pass that writes it does so. `tests/sfdmu/test_sfdmu_lookup_links.py` checks every shipped plan for a relationship that is queried without its lookup field and that the CSV fills. [Measured: 2026-12-27, SFDMU 5.8.0, 264, scratch, real loads]

## Match Keys with an Empty Part

SFDMU leaves an empty part out when it builds a record's key from the org. A `$$` key column that keeps it (`A;;C`, or `A;#N/A`) never matches, so an Upsert inserts the row again on every reload and an Update skips it. Leave the part out: `A;C`. The validator reports such a key as High, and `--fix-composite-keys` writes the right form when it adds a missing column.

## v5 Bugs

With **v5.6.4+ as the required floor**, the historical Upsert-matching bugs are
fixed. Of those numbered bugs, **only Bug 4 is still live**; #1218, above, is live too. On a 5.6.4+ plugin, author traversal
externalId plans as `Upsert` — do not add `Insert` + `deleteOldData: true`
citing Bugs 1/2/3/5. (See the **Bug 4** section above;
no shipped plan carries that pattern any more.)

<details>
<summary>Bugs 1/2/3/5 — fixed at or below the 5.6.4 floor (history; do NOT apply their workarounds on 5.6.4+)</summary>

- **Bug 1 — all-multi-hop externalId fails validation** (`{Object} has no mandatory external Id field definition`). **Fixed in 5.3.1.** *Was:* include at least one direct field in externalId.
- **Bug 2 — 2-hop traversal columns produce malformed SOQL in the Upsert TARGET SELECT.** **Fixed in 5.6.3.** *Was:* `Insert` + `deleteOldData: true`. *Residue by design:* dotted composite segments are still dropped from child `__r` queries on **extract** (the `#N/A` blanking that `post_process_extraction.py` backfills; 5.6.3 also set `#N/A` = null marker, bare `N/A` = literal).
- **Bug 3 — Upsert with relationship-traversal externalId never matches** (duplicates every run, even 1-hop). **Fixed in the 5.6.4 release** (commit `50be987`, `_getNestedRecordFieldValue`; source-verified). *Was:* `Insert` + `deleteOldData: true`.
- **Bug 5 — composite externalId of all relationship traversals fails upsert matching.** **Fixed in 5.6.4** (same relationship-path matching fix). *Was:* prefer a direct-field externalId, else `Insert` + `deleteOldData: true` after approval.

</details>

## Rows skipped in a CSV with mixed line endings

A CSV had 12 rows ending in CRLF, then two ending in LF. SFDMU 5.8.0 read 12 of the 14, updated those the org needed changed, and exited 0 with no warning and no error in
`target/`. Two places showed it: the log's count of records retrieved from the source, and the two rows missing from `source/<Object>_source.csv`. The same rows with LF throughout
were all read [Measured: 2026-12-24, 264, scratch]. Files that start with LF and change to CRLF were not run.

Git stores the repository's CSVs with LF (`.gitattributes`), so this happens to a working copy that a tool or a hand edit changed, and the working copy is what loads.
`scripts/validate_sfdmu_v5_datasets.py` reports mixed endings as High in every plan. It reports a last line with no ending as Info: three plans ship such a file, and the last
row of the two checked in an org was there [Measured: 2026-12-24, 264, scratch].
