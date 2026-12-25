# SFDMU v5 bugs: Bug 4 in detail, and the four fixed ones

Part of the `sfdmu-data-plans` skill ([`SKILL.md`](../SKILL.md)). Read this when a lookup loads blank, or when a plan or a comment
cites one of the older bugs. The rules that follow from them are in `SKILL.md`.

## Bug 4 — `$$` Lookup Reference Columns That Don't Match the Parent's Key

**Problem:** When an object has a self-referential lookup (e.g., `ProductComponentGroup.ParentGroupId` → `ProductComponentGroup`) and the CSV uses `$$` composite key notation for that reference (e.g., `ParentGroup.$$Code$ParentProduct.StockKeepingUnit`), SFDMU cannot resolve the parent record. The MissingParentRecordsReport shows anonymized hashes instead of matched records, and the lookup fields are left null after import — even though the parent records exist and SFDMU runs multiple passes.

**When it fails, and when it doesn't (verified on built orgs, 2026-11-03).** A cross-object `$$` lookup column resolves when its parts are exactly the parent object's `externalId`, declared in the same pass. qb-pricing's `Pricebook2.$$Name$IsStandard` and `ProductSellingModel.$$Name$SellingModelType`, qb-rates' `RateCardEntry.$$…` (128 RABT, none with a null entry) and qb-billing's `AccountingPeriod.$$Name$FinancialYear` (588 rows, none null) all load. It fails when the reference is **self-referential**, as above, or when the plan keys the parent differently (a `$$` of three parts against a parent keyed on `Name`). `scripts/ai/check_sfdmu_layering.py` flags a populated column in either shape, and lists the known ones in plans no current build loads.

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

## v5 Bugs

With **v5.6.4+ as the required floor**, the historical Upsert-matching bugs are
fixed and **only Bug 4 is still live**. On a 5.6.4+ plugin, author traversal
externalId plans as `Upsert` — do not add `Insert` + `deleteOldData: true`
citing Bugs 1/2/3/5. (See the **Bug 4** section above for the one live
case; existing plans still carrying Insert+deleteOldData migrate under the gated
`sfdmu-v5-optimization` initiative.)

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
