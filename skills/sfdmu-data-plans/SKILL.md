---
name: sfdmu-data-plans
description: >-
  SFDMU v5 data plan authoring and review for Revenue Cloud. Use when creating,
  modifying, or reviewing export.json files, CSV data files, or SFDMU data plans.
  Covers v5 rules, known bugs, externalId patterns, operation selection,
  deleteOldData safety, and cross-plan dependencies.
metadata:
  area: builds
  title: "SFDMU Data Plans"
  router: "Create/modify SFDMU data plans"
  writes_org: "true"
  min_door: "knowledge"
  full_doors: "build"
---

# SFDMU v5 Data Plans

<!-- BEGIN GENERATED: needs -->
**Needs:** To read and plan: these skill files. To run every step: a full clone with the build toolchain (the `toolchain` skill). Paths outside this folder: <https://github.com/bgaldino/rlm-base-dev/tree/main/> (the current release line).
<!-- END GENERATED: needs -->

SFDMU v5.6.4+ is required (5.6.4 fixed Upsert matching for relationship-traversal externalIds). v4 syntax is not supported.

## Quick Rules

1. externalId delimiter is `;` — NOT `$$` (that's v4).
2. Relationship-traversal externalId matches under `Upsert` on the 5.6.4+ floor (Bugs 2/3/5 fixed) — the old `Insert` + `deleteOldData: true` workaround is pre-5.6.4. Only Bug 4 (a `$$` lookup reference that's self-referential, or doesn't match the parent's `externalId`) is still live.
3. Never change Upsert → Insert+deleteOldData without explicit user approval.
4. Empty CSV → set `excluded: true` (prevents destructive wipe). See [*Which empty-CSV remedy*](references/csv-locations-and-remedies.md#which-empty-csv-remedy) — three exist and they are not interchangeable.
5. Parent → child order in `objects` array (deletion runs reverse).
6. `$$` CSV column must match externalId fields exactly.
7. After extraction: run `post_process_extraction.py` to add `$$` columns.
8. **A plan that loads cleanly into a fresh org is not safe to re-run into a *used* org** — check the plan's operations against what the org already has. See [*Reloading a plan into a live org*](references/reload-and-status-objects.md#reloading-a-plan-into-a-live-org).
9. **Exit 0 is not a clean load.** SFDMU logs `Inserted N` (rows *attempted*) and exits 0 even when Salesforce rejects every row; the rejection is only in the `Errors` column of `<plan>/target/[object-set-N/]<Object>_<operation>_target.csv` (`#N/A` or empty = success). `LoadSFDMUData` reads those files and FAILS on a rejected row (`fail_on_row_errors`, default true). A plan that rejects rows on a fresh build today lists each object in `ignore_row_errors_for` with the expected error text (`Object: "substring"`) and the reason beside it; a different error, or any other object, still fails. Fix the plan and remove the entry; don't add one to get a build green.

## DO NOT

- **DO NOT** use `$$Field1$Field2` syntax in `externalId` (v4, not v5)
- **DO NOT** change `Upsert` to `Insert+deleteOldData` without user approval
- **DO NOT** leave empty CSVs without `excluded: true`
- **DO NOT** use a `$$` lookup reference column that is self-referential or whose parts aren't the parent's `externalId` (Bug 4 — it fails on import; use a simple field reference, or key the parent on exactly those parts)
- **DO NOT** add `Insert` + `deleteOldData: true` for a relationship-traversal externalId citing Bugs 2/3/5 — those are fixed on the 5.6.4+ floor; `Upsert` matches. (Existing plans that still carry that pattern migrate under the gated `sfdmu-v5-optimization` initiative, not ad hoc.)
- **DO NOT** re-run a plan into an org with live transactional data to add one record — see [Reloading a Plan Into a Live Org](references/reload-and-status-objects.md#reloading-a-plan-into-a-live-org)

## export.json Structure

```json
{
  "apiVersion": "68.0",
  "excludeIdsFromCSVFiles": "true",
  "objectSets": [
    {
      "objects": [
        {
          "query": "SELECT Field1, Field2, LookupId FROM SObject ORDER BY Field1 ASC",
          "operation": "Upsert",
          "externalId": "Field1;Field2",
          "excluded": false
        }
      ]
    }
  ],
  "orgs": []
}
```

## externalId Rules (v5)

- Use `;` delimiters: `Field1;Field2` (NOT `$$Field1$Field2` — that is v4 syntax)
- `$$` composite key columns in CSVs are still valid for source-record matching
- Relationship traversals in externalId: `Parent.Field` (1-hop), `GrandParent.Parent.Field` (2-hop)

## Operation Selection Guide

| Situation | Operation | deleteOldData | Why |
|-----------|-----------|---------------|-----|
| Has a direct unique field (Name, Code, etc.) | `Upsert` | `false` | Safe matching on direct fields |
| Composite uniqueness, all direct fields | `Upsert` | `false` | `$$` column in CSV enables matching |
| externalId uses any relationship traversal | `Upsert` | `false` | 5.6.4+ matches on traversals (Bugs 3/5 fixed); `Insert`+`deleteOldData` was the pre-5.6.4 workaround |
| Auto-number Name + all-relationship externalId | `Upsert` | `false` | 5.6.4+ matches on the traversal externalId (Bugs 3/5 fixed) — the auto-number Name is not the match key |
| Read-only reference (already loaded by another plan) | `Readonly` | `false` | Just resolves IDs for child lookups |
| Updating existing records (set fields) | `Update` | `false` | Only modifies matched records |
| Empty CSV (no records yet) | mark `excluded: true` | — | Prevents destructive delete-on-load |
| Another task later rewrites a field (e.g. an overlay resequences), and a rerun must not undo it | `Upsert` + `skipExistingRecords: true` | `false` | Inserts missing rows, never touches matched ones. **Cost:** a correction to *any* field of an existing row no longer lands on rerun (see *Reloading a Plan Into a Live Org*). Don't use `excludedFromUpdateFields` for this: in 5.8.0 the insert payload is cloned from the `fieldsToUpdate` list, so new rows are inserted without the field. On `ProcedurePlanSection` the platform then rejected them ("This sequence already exists"; todo 316) |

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

## v5 Bugs — one live on the 5.6.4 floor, four fixed upstream

With **v5.6.4+ as the required floor**, the historical Upsert-matching bugs are
fixed and **only Bug 4 is still live**. On a 5.6.4+ plugin, author traversal
externalId plans as `Upsert` — do not add `Insert` + `deleteOldData: true`
citing Bugs 1/2/3/5. (See the dedicated **Bug 4** section above for the one live
case; existing plans still carrying Insert+deleteOldData migrate under the gated
`sfdmu-v5-optimization` initiative.)

<details>
<summary>Bugs 1/2/3/5 — fixed at or below the 5.6.4 floor (history; do NOT apply their workarounds on 5.6.4+)</summary>

- **Bug 1 — all-multi-hop externalId fails validation** (`{Object} has no mandatory external Id field definition`). **Fixed in 5.3.1.** *Was:* include at least one direct field in externalId.
- **Bug 2 — 2-hop traversal columns produce malformed SOQL in the Upsert TARGET SELECT.** **Fixed in 5.6.3.** *Was:* `Insert` + `deleteOldData: true`. *Residue by design:* dotted composite segments are still dropped from child `__r` queries on **extract** (the `#N/A` blanking that `post_process_extraction.py` backfills; 5.6.3 also set `#N/A` = null marker, bare `N/A` = literal).
- **Bug 3 — Upsert with relationship-traversal externalId never matches** (duplicates every run, even 1-hop). **Fixed in the 5.6.4 release** (commit `50be987`, `_getNestedRecordFieldValue`; source-verified). *Was:* `Insert` + `deleteOldData: true`.
- **Bug 5 — composite externalId of all relationship traversals fails upsert matching.** **Fixed in 5.6.4** (same relationship-path matching fix). *Was:* prefer a direct-field externalId, else `Insert` + `deleteOldData: true` after approval.

</details>

## CRITICAL — Insert + deleteOldData Safety

**Never change Upsert to Insert + deleteOldData without:**
1. Explaining which *current* reason makes Upsert impossible (on the 5.6.4+ floor Bugs 1/2/3/5 are fixed — not those historical bugs)
2. Confirming no direct-field externalId alternative exists
3. Getting explicit user approval

`deleteOldData: true` deletes every target record matched by the object's own query (all of them when it has no WHERE) before inserting, or the records matched by a per-object `deleteQuery` if one is set (SELECT is forced to `Id`; the WHERE is used verbatim against the target org). Misapplied, it wipes data that Upsert would have safely matched: an unscoped delete on qb-rating stripped every policy from the Active usage resources on a reload of a built org (todo 298), which is why that plan now matches instead of deleting (see *Reload-Safe Status Objects and Child Lookups*).

**Scoping a delete that has to stay (verified, SFDMU 5.8.0, todo 331).** Prefer matching: on the 5.6.4+ floor every remaining delete can be dropped in favour of Upsert matching. If one can't, scope it:

- A `deleteQuery` WHERE can traverse a relationship. `SELECT Id FROM FulfillmentWorkspaceItem WHERE FulfillmentWorkspace.Name IN ('…')` selected only that shape's items on a qb org (run under `--simulation`), where the unscoped delete selected another shape's too. A malformed `deleteQuery` fails at startup.
- Scope on a **parent's stable key**, never the child's own auto-number `Name`, which changes on every delete-and-reinsert. Keep the IN list in step with the plan's parents: a parent added to the CSV but not to the list is left behind on reload.
- A scope doesn't get past records the platform won't delete (Active rating records, rows live entitlements reference). Only matching does.
- **Probe a delete safely with simulation.** `sf sfdmu run … --simulation` runs the delete query and logs `Amount of records to delete: N` (or `No records to delete`) but skips all DML, so it shows what a reload would delete without deleting it. On an org whose My Domain looks like production, pass `--canmodify <instance host>` as `LoadSFDMUData` does, or SFDMU prompts and aborts.

## Reloading a Plan Into a Live Org

<a name="reloading-a-plan-into-a-live-org"></a>

Moved to [`reload-and-status-objects.md`](references/reload-and-status-objects.md#reloading-a-plan-into-a-live-org): re-running a plan into an org that already holds data, by operation, and what to check first.

---

## Reload-Safe Status Objects and Child Lookups (qb-rating pattern)

<a name="reload-safe-status-objects-and-child-lookups-qb-rating-pattern"></a>

Moved to [`reload-and-status-objects.md`](references/reload-and-status-objects.md#reload-safe-status-objects-and-child-lookups-qb-rating-pattern): how status-bearing objects and their child lookups reload (the qb-rating pattern).

---

## Object Ordering

Objects in the `objects` array must be ordered **parent → child**. SFDMU deletes `deleteOldData: true` objects in **reverse array order** (last deleted first), so parent-first ordering ensures child records are deleted before parents.

## SOQL Query Rules

- ORDER BY fields must appear in the SELECT clause
- Every Upsert/Update matching-key component, including relationship traversals,
  must be present in SELECT; don't assume querying the parent ID substitutes for
  a traversal used by `externalId`.
- Relationship traversal columns in SOQL must match CSV header expectations
- Use relationship notation for lookup references: `Parent.Field` not `ParentId`

## CSV Conventions

- Match CSV filename case exactly to the query's FROM object, including pass
  overrides. A case-insensitive local filesystem can hide a mismatch that fails
  on Linux; `Account.csv` and `account.csv` are not interchangeable.
- With `excludeIdsFromCSVFiles: true`, omit `Id` from portable CSV headers even
  when SELECT includes it for internal matching. Validate the exported projection,
  not a literal copy of the SOQL field list.
- Verify that single-field key values are unique, non-null and not made equivalent
  by the target field's numeric coercion. A convenient Name is not inherently unique.
- `$$` composite key columns: header format `$$Field1$Parent.Field2` — values must match exactly
- **A `$$` value drops every empty part:** `A;B;0`, not `A;B;0;` for a blank
  `UpperBound`, and `QB-API;PCG`, not `;QB-API;;PCG`.
  - On the target, SFDMU 5.8.0 builds the key with the empty parts filtered out
    (`MigrationJobTask._getRecordFieldValue`).
  - A source value that keeps one never matches, so `Upsert` inserts a duplicate on
    every reload (todo 298: qb-rates RABT, qb-pcm `ProductRelatedComponent`).
  - `post_process_extraction.py` (`join_composite_parts`) and the validator's
    `--fix-composite-keys` write values this way.
- Empty CSVs: must have `excluded: true` in export.json to prevent destructive delete
- After extraction, run `scripts/post_process_extraction.py` to add `$$` columns (SFDMU v5 doesn't write them during extraction)
- A variant plan (q3, mfg, qb/ja) is aligned to its qb/en-US sibling's CSV columns on extraction. If the plan keys an object, or a parent the object references, differently from qb, list the object in the plan's top-level `"$ownSchemaObjects": [...]` (with a `$comment_ownSchemaObjects` saying why). Otherwise qb's headers drop the extra key part and distinct rows collapse on reload (q3-rates, q3-pricing; todo 319)

## Self-Lookup Edge Case (Generic)

<a name="self-lookup-edge-case-generic"></a>

Moved to [`self-lookup-and-multipass.md`](references/self-lookup-and-multipass.md#self-lookup-edge-case-generic): how a self-referencing lookup loads.

---

## Multi-Pass Architecture

<a name="multi-pass-architecture"></a>

Moved to [`self-lookup-and-multipass.md`](references/self-lookup-and-multipass.md#multi-pass-architecture): the multi-pass layout, with one effective pass per object declaration.

---

## Review Checklist

- [ ] externalId uses `;` delimiters (not `$$`)
- [ ] Relationship-traversal externalId uses `operation: Upsert` (matches on the 5.6.4+ floor — do NOT add Insert+deleteOldData citing Bugs 2/3/5)
- [ ] ORDER BY fields present in SELECT clause
- [ ] Relationship traversal columns in SOQL match CSV headers
- [ ] Empty CSVs have `excluded: true`
- [ ] Objects ordered parent → child
- [ ] `$$` composite key CSV headers match externalId fields exactly
- [ ] `deleteOldData: true` only where a concrete *current* reason applies + user approval (Bugs 1/2/3/5 are fixed on 5.6.4+ — not justifications)
- [ ] No `$$` lookup reference column that is self-referential or doesn't match the parent's `externalId` (Bug 4; `check_sfdmu_layering.py`)
- [ ] A field another plan of the same shape also writes carries the same value in both plans, or a reload of one alone changes it (`check_sfdmu_layering.py` → `intra:`; todo 337)
- [ ] Self-referential lookups use simple field references (e.g., `ParentGroup.Code` not `ParentGroup.$$Code$...`)
- [ ] All-traversal externalIds use `Upsert` on the 5.6.4+ floor (Bugs 3/5 fixed); any residual `Insert` + `deleteOldData: true` is a pre-5.6.4 plan awaiting the gated `sfdmu-v5-optimization` migration

## Where a plan's CSVs live

<a name="where-a-plans-csvs-live"></a>

Moved to [`csv-locations-and-remedies.md`](references/csv-locations-and-remedies.md#where-a-plans-csvs-live): which CSV set a plan reads and where each one lives.

---

## Which empty-CSV remedy

<a name="which-empty-csv-remedy"></a>

Moved to [`csv-locations-and-remedies.md`](references/csv-locations-and-remedies.md#which-empty-csv-remedy): choosing the remedy when a plan needs an empty CSV.

---

## Developer scratch area

<a name="developer-scratch-area"></a>

Moved to [`csv-locations-and-remedies.md`](references/csv-locations-and-remedies.md#developer-scratch-area): the gitignored scratch area for plan experiments.

---

## Validation Tool

```bash
python scripts/validate_sfdmu_v5_datasets.py                           # validate all shipped plans (skips test/, *.bak, and the gitignored extractions/ and reconcile/ output)
python scripts/validate_sfdmu_v5_datasets.py --dataset datasets/sfdmu/qb/en-US/qb-pricing  # one plan
python scripts/validate_sfdmu_v5_datasets.py --fix-all --dry-run       # preview fixes
python scripts/validate_sfdmu_v5_datasets.py --fix-all                 # apply fixes
```

After a layered or partly failed load, check the product view as well (read-only; see *Reloading a Plan
Into a Live Org*):

```bash
python scripts/sfdmu_product_view.py capture --target-org <sf_alias> --shape q3 --out q3-view.json
python scripts/sfdmu_product_view.py compare baseline.json q3-view.json   # exit 1 on any difference
```

The validator checks the **plan** (export.json/CSV v5 compliance). To check that the
plan's **README** still matches the plan after you edit objects/CSVs (record counts,
operations, externalIds, phantom/missing objects), run the consistency checker — it
fails (exit 1) on drift, so it doubles as a pre-merge gate. Use `--strict` (what
`pr_gate.py` actually runs) — without it, operation/externalId mismatches and
missing-object rows are WARN-level and exit 0:

```bash
python scripts/ai/check_plan_readme_consistency.py --strict                                  # all plans
python scripts/ai/check_plan_readme_consistency.py --strict datasets/sfdmu/qb/en-US/qb-pricing  # one plan
```

A plan outside the repo is skipped (`skip … — outside the repo`), and the run can still pass with
zero plans checked: read the "Checked N" count, not the result. To check a plan kept elsewhere (an
overlay pack), copy it without `source/`, `target/` and `reports/` under the gitignored `datasets/sfdmu/test/`,
check the copy by passing its path (a run with no path skips `test/`) and delete it. [Repo: `scripts/ai/check_plan_readme_consistency.py`]

A load run in the plan directory leaves `reports/`, `source/` and `target/` there; `reports/` isn't gitignored, so
delete it. [Repo: `tasks/rlm_sfdmu.py`, `.gitignore`]

To check a plan against the **release** (fields it selects that the release doesn't have, values a
restricted picklist won't take, required fields it leaves out), run the release audit. `pr_gate`
runs it offline against the committed describe snapshot; at the start of a release, capture a new
snapshot and triage (runbook: `skills/schema-validation/references/release-data-plan-audit.md`):

```bash
python scripts/audit_data_plans.py audit                              # committed snapshot, all plans
python scripts/audit_data_plans.py audit --target-org <sf_alias> --plans qb/en-US   # live describe
```

## Validation Checks

Offline, no org (run these first; details in *Review Checklist* and *Validation Tool* above):

- `python scripts/validate_sfdmu_v5_datasets.py` reports 0 Critical and 0 High.
- `python scripts/ai/check_plan_readme_consistency.py --strict <plan_dir>` reports 0 errors and 0 warnings.
- `python scripts/ai/check_sfdmu_layering.py` and `python scripts/audit_data_plans.py audit` pass.
- Every *Review Checklist* item holds for the plan you changed.

### Org read-back

- **Plan load** (`insert_*`/`prepare_*` CCI tasks, `LoadSFDMUData`, `sf sfdmu run`, a rerun into a
  used org). Record `T0` (UTC) before the load. Wait for: none; SFDMU is synchronous and exit 0 is not the check (Quick Rule 9). Any
  decision table that reads the loaded objects is refreshed separately: read that back under
  `decision-tables`. Row errors: for a CCI load the task's own row-error check (`fail_on_row_errors`,
  default true) and its log are the check, because a load run in a temp copy leaves no `<plan>/target/`
  of its own. After a direct `sf sfdmu run`, read `<plan>/target/[object-set-N/]<Object>_<operation>_target.csv`,
  only files modified after `T0`: every row's `Errors` must be `#N/A`, empty, or a rejection the plan lists in
  `ignore_row_errors_for` with that error text. Then, for each non-excluded object, query the org
  for the rows the plan owns, keyed on its `export.json` `externalId` fields, for example
  `sf data query -q "SELECT CurrencyIsoCode, ProductSellingModel.Name, UnitPrice FROM PricebookEntry WHERE Product2.StockKeepingUnit = 'QB-API' AND Pricebook2.IsStandard = true" --target-org <sf_alias_or_username>`,
  and compare with the CSV of the last pass that writes the object (`objectset_source/object-set-N/`
  for a multi-pass plan; a composite key also has a `$$` column). Expect exactly one org row for
  each CSV row, none missing, no key present twice (a duplicate means the rerun inserted instead of
  matching), and every selected field equal to its CSV value, except fields a later task sets (a
  Status loaded Draft and activated by Apex) and `skipExistingRecords` rows that already existed,
  which keep their org values. Rows the plan does not carry are not extra. For a `Readonly` object,
  expect the CSV keys to resolve to existing rows.
- **Plan rerun for idempotency.** After the second run, repeat the comparison above; the org row
  count per object must equal the count after the first run, and `Update`/`skipExistingRecords`
  objects must still show the values the plan or a later task set (*Reloading a Plan Into a Live Org*).
- **Catalog loads** (`qb-pcm`, `q3-pcm`, after any layered, renamed or partly failed load). Wait for:
  none. Baseline: `python scripts/sfdmu_product_view.py capture --target-org <sf_alias_or_username> --shape <qb|q3> --out <before>`
  taken before the load, from the same plan revision unless the load changes the catalog on purpose.
  Capture again to `<after>`, then `compare <before> <after>`: it exits 0 for an unchanged catalog; after an
  intended change it exits 1 and the diff must list exactly the intended changes and nothing else.
  A create-only lookup blank where the CSV has a value is a failed load.
- **Surgical load** of one record (throwaway script or anonymous Apex). Wait for: none unless the
  object has a trigger or flow; then wait for it. Query the new rows by key and compare each field
  with the row you added to the plan CSV; both must agree, or a fresh build will differ from this org.

## Additional References

- Sub-files moved out of this entry point (each keeps the original headings; stubs above point to them):
  - [`reload-and-status-objects.md`](references/reload-and-status-objects.md): reloading a plan into a live org; reload-safe status objects (qb-rating)
  - [`csv-locations-and-remedies.md`](references/csv-locations-and-remedies.md): where a plan's CSVs live; which empty-CSV remedy; the developer scratch area
  - [`self-lookup-and-multipass.md`](references/self-lookup-and-multipass.md): the self-lookup edge case; multi-pass architecture
- Plan dependency graph: [plan-dependency-graph.md](references/plan-dependency-graph.md)
- Object-to-plan mapping: [object-plan-mapping.md](references/object-plan-mapping.md)
- Full v5 migration notes: `docs/references/sfdmu-composite-key-optimizations.md`
- Plan-specific guides (detailed object notes, idempotency, 260 changes):
  - `datasets/sfdmu/qb/en-US/qb-dro/README.md` — DRO plan
  - `datasets/sfdmu/qb/en-US/qb-pcm/README.md` — PCM plan
