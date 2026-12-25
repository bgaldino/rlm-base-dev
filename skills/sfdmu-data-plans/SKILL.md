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
  org_needs: "none"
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
7. After extraction: run `scripts/post_process_extraction.py` to add `$$` columns.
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
| Another task later rewrites a field (e.g. an overlay resequences), and a rerun must not undo it | `Upsert` + `skipExistingRecords: true` | `false` | Inserts missing rows, never touches matched ones. **Cost:** a correction to *any* field of an existing row no longer lands on rerun (see *Reloading a Plan Into a Live Org*). Don't use `excludedFromUpdateFields` for this: in 5.8.0 it [strips the field from inserts too](references/reload-and-status-objects.md#a-field-that-another-task-rewrites) |

## Bug 4 — `$$` Lookup Reference Columns That Don't Match the Parent's Key

**When it fails.** A `$$` lookup column resolves only when its parts are exactly the parent object's `externalId`, declared in
the same pass (qb-pricing's `Pricebook2.$$Name$IsStandard` loads). It fails when the reference is **self-referential**
(`ParentGroup.$$Code$ParentProduct.StockKeepingUnit` on `ProductComponentGroup`), or when the plan keys the parent
differently. The lookup is left null after import, even though the parent records exist. `scripts/ai/check_sfdmu_layering.py`
flags a populated column in either shape.

**Fix:** for a self-reference, use a simple single-field reference (`ParentGroup.Code`) and make the object's `externalId`
that field; it works when the field is unique within the plan. For a cross-object reference, either do the same or
key the parent on exactly the `$$` parts.

Read [`v5-bugs.md`](references/v5-bugs.md) when a lookup loads blank or MissingParentRecordsReport shows hashes: a broken and a
working `ProductComponentGroup` example, and the shapes verified on built orgs.

## v5 Bugs — one live on the 5.6.4 floor, four fixed upstream

On the required **v5.6.4+ floor**, only Bug 4 (above) is still live. Fixed: Bug 1 (all-multi-hop externalId fails
validation) in 5.3.1, Bug 2 (malformed SOQL from 2-hop traversal columns) in 5.6.3, and Bugs 3 and 5 (Upsert never matches on
relationship-traversal externalIds) in 5.6.4. Author traversal externalId plans as `Upsert`; do not add `Insert` +
`deleteOldData: true` citing them. Read [`v5-bugs.md`](references/v5-bugs.md#v5-bugs) for each bug's error, its old
workaround, and what 5.6.3 still blanks on **extract**.

## CRITICAL — Insert + deleteOldData Safety

**Never change Upsert to Insert + deleteOldData without:**
1. Explaining which *current* reason makes Upsert impossible (on the 5.6.4+ floor Bugs 1/2/3/5 are fixed — not those historical bugs)
2. Confirming no direct-field externalId alternative exists
3. Getting explicit user approval

`deleteOldData: true` deletes every target record matched by the object's own query (all of them when it has no WHERE) before inserting, or the records matched by a per-object `deleteQuery` if one is set (SELECT is forced to `Id`; the WHERE is used verbatim against the target org). Misapplied, it wipes data Upsert would have matched: an unscoped delete on qb-rating stripped every policy from the Active usage resources on a reload of a built org.

**If a delete has to stay, scope it.** Prefer matching: on the 5.6.4+ floor every remaining delete can be dropped in favour of
Upsert matching. If one can't, give it a `deleteQuery` scoped on a parent's stable key, never the child's own auto-number `Name`,
and probe it first with `sf sfdmu run … --simulation`, which logs how many records it would delete and skips all DML. Read
[`reload-and-status-objects.md`](references/reload-and-status-objects.md#scoping-a-delete-that-has-to-stay) before writing one: the
`deleteQuery` form, what a scope can't get past, and the `--canmodify` prompt.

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
  by the target field's numeric coercion.
- `$$` composite key columns: header format `$$Field1$Parent.Field2` — values must match exactly
- **A `$$` value drops every empty part:** `A;B;0`, not `A;B;0;` for a blank `UpperBound`, and `QB-API;PCG`, not
  `;QB-API;;PCG`. A source value that keeps one never matches, so `Upsert` inserts a duplicate on every reload.
  `post_process_extraction.py` and the validator's `--fix-composite-keys` write it this way.
- Use LF in the whole file: SFDMU 5.8.0 skipped odd-ending rows, exit 0 [Measured: 2026-12-24, 264, scratch]
  ([details](references/v5-bugs.md#rows-skipped-in-a-csv-with-mixed-line-endings)).
- Empty CSVs: must have `excluded: true` in export.json to prevent destructive delete
- A variant plan (q3, mfg, qb/ja) that keys an object, or a parent it references, differently from its qb/en-US sibling lists the
  object in the plan's top-level `"$ownSchemaObjects": [...]` (with a `$comment_ownSchemaObjects` saying why), or distinct
  rows collapse on reload after an extraction ([why, and the `$$` value's form](references/csv-locations-and-remedies.md#composite-key-values-and-variant-plans)).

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

## Validation Tool

| To check | Run |
|---|---|
| The **plan** (export.json/CSV v5 compliance) | `python scripts/validate_sfdmu_v5_datasets.py`; preview fixes with `--fix-all --dry-run`, apply with `--fix-all` |
| The plan's **README** against the plan | `python scripts/ai/check_plan_readme_consistency.py --strict <plan_dir>`; without `--strict`, operation, externalId and missing-object mismatches exit 0 |
| The plan against the **release** (fields, restricted picklists, required fields) | `python scripts/audit_data_plans.py audit` |
| The catalog after a layered or partly failed load | `python scripts/sfdmu_product_view.py capture`, then `compare` (read-only; exit 1 on any difference) |

A plan outside the repo is skipped and the README check can still pass with zero plans checked: read the "Checked N" count.
After a load run in the plan directory, delete `reports/` (not gitignored). Read
[`validation-tools.md`](references/validation-tools.md) for one-plan and live-org forms, a new release's snapshot, or a plan
kept outside the repo.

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
- **Catalog loads** (`qb-pcm`, `q3-pcm`, `mfg-pcm`, after any layered, renamed or partly failed load). Wait for:
  none. Baseline: `python scripts/sfdmu_product_view.py capture --target-org <sf_alias_or_username> --shape <qb|q3|mfg> --out <before>`
  taken before the load, from the same plan revision unless the load changes the catalog on purpose.
  Capture again to `<after>`, then `compare <before> <after>`: it exits 0 for an unchanged catalog; after an
  intended change it exits 1 and the diff must list exactly the intended changes and nothing else.
  A create-only lookup blank where the CSV has a value is a failed load.
- **Surgical load** of one record (throwaway script or anonymous Apex). Wait for: none unless the
  object has a trigger or flow; then wait for it. Query the new rows by key and compare each field
  with the row you added to the plan CSV; both must agree, or a fresh build will differ from this org.

## Additional References

- [`reload-and-status-objects.md`](references/reload-and-status-objects.md): read before re-running a plan into an org that already
  holds data (*Reloading a Plan Into a Live Org*, by operation), for how status-bearing objects and their child lookups reload
  (*Reload-Safe Status Objects and Child Lookups*), and before scoping a delete
- [`csv-locations-and-remedies.md`](references/csv-locations-and-remedies.md): *Where a plan's CSVs live* and which set a plan reads;
  *Which empty-CSV remedy* a plan needs; the gitignored *Developer scratch area*; composite key values and variant plans
- [`self-lookup-and-multipass.md`](references/self-lookup-and-multipass.md): the *Self-Lookup Edge Case*: how a self-referencing lookup loads; *Multi-Pass
  Architecture*: one effective pass per object declaration
- [`v5-bugs.md`](references/v5-bugs.md): Bug 4 with examples, and the four fixed bugs
- [`validation-tools.md`](references/validation-tools.md): validator and checker commands
- [Plan dependency graph](references/plan-dependency-graph.md)
- [Object-to-plan mapping](references/object-plan-mapping.md)
- Full v5 migration notes: `docs/references/sfdmu-composite-key-optimizations.md`
- Plan-specific guides (detailed object notes, idempotency, 260 changes):
  - `datasets/sfdmu/qb/en-US/qb-dro/README.md` — DRO plan
  - `datasets/sfdmu/qb/en-US/qb-pcm/README.md` — PCM plan
