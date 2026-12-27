# Loading a Catalog Plan

> Sub-file of [`SKILL.md`](../SKILL.md). Release 264. Read when turning a catalog model into an SFDMU plan, loading it, deciding on a second
> pass, or explaining a value a load left wrong. Plan mechanics are in
> [`../../sfdmu-data-plans/SKILL.md`](../../sfdmu-data-plans/SKILL.md). Source tags follow [`source-tags.md`](../../product-catalog-modeling/references/source-tags.md). Moved from
> `product-catalog-modeling`; steps and fact letters are unchanged.

Loading is `sfdmu-data-plans`; derive a new plan from the QuantumBit one rather than from
scratch: copy `datasets/sfdmu/qb/en-US/qb-pcm/` (its `export.json` already orders
attributes → classifications → products → selling models → bundles → catalogs, and its
README documents each key), cut it to your objects, and keep its externalIds unless you
have a reason in that skill's terms.

## From model to plan

1. **Copy the QuantumBit plan, then cut.** `datasets/sfdmu/qb/en-US/qb-pcm/` already has
   the dependency order: picklists → picklist values → unit of measure → attribute
   definitions → attribute categories → classifications → classification attributes →
   products → product attributes → selling models → proration policy → selling model
   options → ramp segments → relationship types → component groups → related components →
   overrides → catalogs → categories → category products → qualifications → attribute scope.
   Its README states each object's key. [Repo: datasets/sfdmu/qb/en-US/qb-pcm/export.json, README.md]
2. **Keep the keys.** Products on `StockKeepingUnit`; definitions, classifications, groups,
   categories and catalogs on `Code`. Use `;` composite keys and matching `$$` columns as
   `sfdmu-data-plans` describes; avoid Bug 4 shapes (a `$$` lookup whose parts are not
   exactly the parent's `externalId`, including a self-reference).
   [Repo: sfdmu-data-plans/SKILL.md]
3. **Mark empty objects `excluded: true`.** [Repo: sfdmu-data-plans/SKILL.md]
4. **Write a README** and run the plan checks (below).
5. **Load into a fresh org, then check.** Run `scripts/check_classification_attrs.py --json <file>` after the load, keep that first output (the third-pass test needs its missing-row list), and follow this bounded rule. Exit 0: no second pass, and extract is safe. Exit 1 (a missing row or a key-field difference; investigate a missing row as a possible load failure first): run the second pass. Exit 2 (could not compare; a Python traceback is not a result, so treat it as exit 2): fix the cause and rerun the check (a failed `sf` call or an unwritable `--json` path is yours to fix; an unreadable or empty CSV, a missing key column or a duplicate CSV key is a plan defect (a wrong `--plan` path is yours to fix), so stop, fix the plan and restart this procedure on a fresh load); if an `sf` or query error cannot be fixed, run the second pass anyway (it only applies the CSV's values); an org key shared with another plan's rows persists through any load, so stop and investigate. Recheck after the second pass: exit 0 means extract; exit 1 with no missing row and every key-field difference (a `DIFF KEY` line) on a row the first check listed missing means one third pass and a recheck; anything else (including exit 2 on a recheck), or any non-zero result after the third pass, means stop and investigate, with no extract and no further load; rerunning only the check after fixing a transient `sf` error is allowed. One pass is enough for QuantumBit [Measured: 2026-11-23, 264, org kind not recorded].
6. **Run the `refresh_all_decision_tables` flow and the `rebuild_search_index` task** before
   placing a quote (fact f; the refresh is `decision-tables` Quick Rule 1).

```bash
# A new plan, through the generic loader (CCI alias, not sf alias). If the plan keeps
# ProrationPolicy, tolerate the platform-seeded duplicate as insert_quantumbit_pcm_data does;
# otherwise drop the ignore_row_errors_for option.
cci task run load_sfdmu_data -o pathtoexportjson datasets/sfdmu/<shape>/<locale>/<plan> -o ignore_row_errors_for "{ProrationPolicy: duplicate value found}" --org <cci_alias>
python scripts/check_classification_attrs.py --target-org <sf_alias> --plan datasets/sfdmu/<shape>/<locale>/<plan> --json first-check.json   # outcomes and the second pass: step 5 above
cci task run load_sfdmu_data -o pathtoexportjson datasets/sfdmu/<shape>/<locale>/<plan> -o ignore_row_errors_for "{ProrationPolicy: duplicate value found}" --org <cci_alias>   # second pass: only as step 5 above directs
python scripts/check_classification_attrs.py --target-org <sf_alias> --plan datasets/sfdmu/<shape>/<locale>/<plan>   # recheck: follow step 5 above (extract only on exit 0; at most one third pass)
cci flow run refresh_all_decision_tables --org <cci_alias>
cci task run rebuild_search_index --org <cci_alias>   # async: takes minutes
cci task run wait_for_org_readiness --org <cci_alias>   # waits for both to finish; Place "Could not find product" until then
```

### PCM load facts (264)

| Fact | Consequence |
|---|---|
| **(a)** On the measured PCM plan (the QuantumBit plan does not need it; see [below](#quantumbit-and-other-load-notes)), after the first SFDMU insert on a fresh org, classification attributes' `AttributeNameOverride` and `IsRequired` held the attribute definition's values rather than the plan's; a second, update pass applied the plan's values. [Measured: 2026-11, 264, org kind not recorded] Traced: an insert copies these from the attribute definition, an update does not. [Platform behaviour, traced] | Load, run `scripts/check_classification_attrs.py` and follow step 5 above (one pass is enough for QuantumBit [Measured: 2026-11-23, 264, org kind not recorded]). Never extract before that check exits 0, or the definition's values become the plan. |
| **(b)** A `Readonly` anchor reached through a `$$` composite lookup column, with no CSV for the anchor, left those lookups silently unresolved. [Measured: 2026-11, 264, org kind not recorded] Whether the lookup shape is the cause is open. Owned by [`sfdmu-data-plans/references/csv-locations-and-remedies.md`](../../sfdmu-data-plans/references/csv-locations-and-remedies.md#where-a-plans-csvs-live) -> *Where a plan's CSVs live*, including the open check. | When a plan anchors on objects another plan loaded through `$$` lookups, keep the anchor's CSV with the `$$` columns its children reference. |
| **(c)** Without `useSeparatedCSVFiles: true`, repeating an object across object sets gives pass 2 the plan-root CSV again. [Measured: 2026-11, 264, org kind not recorded] Owned by [`sfdmu-data-plans/references/csv-locations-and-remedies.md`](../../sfdmu-data-plans/references/csv-locations-and-remedies.md#where-a-plans-csvs-live) -> *Where a plan's CSVs live*. | For fact (a)'s second pass, run the whole plan again: that is the measured fix. |
| **(d)** A generated category code that collided across levels made a category its own parent. [Measured: 2026-11, 264, org kind not recorded] | See [*Coding categories*](../../product-catalog-modeling/references/catalogs-and-loading.md#coding-categories). |
| **(e)** A configurator test of a bundle must place the quote with configuration rules on. [Measured: 2026-11, 264, org kind not recorded] | See `constraint-models`. |
| **(f)** Place Sales Transaction answered "Could not find product with ID …" for newly loaded products until `refresh_all_decision_tables` and `rebuild_search_index` had run and the index build had finished, minutes later. [Measured: 2026-11-11, 264, fresh ent-sb0 scratch org] | After a load that adds products, run both, then retry Place until the error stops. The message is raised when the product lookup in the configurator step does not return the product; qualification procedures that read decision tables run there unless the recipe is the transaction recipe, so a stale table is plausible, not shown. No search-index dependence was found. [Platform behaviour, traced in part] The measured wait for both stays; the catalog cannot be browsed until both finish [Owner, 2026-11-29]. `wait_for_org_readiness` (the last `prepare_rlm_org` step) waits for both: every table `refresh_all_decision_tables` refreshes for the current flags built in this org, with no refresh running and none Stale or Failed, and no index build in flight with a completed one built in this org. `check_search_index_readiness` can't confirm this rebuild on an org that already had one: it reads Ready once any build has completed since the org was created (`tasks/rlm_rebuild_search_index.py`). |
| **(g)** A `Family` value outside the org's picklist is stored through the API but not offered in the UI. [Measured: 2026-11-11, 264, fresh ent-sb0 scratch org] | Deploy the picklist value with the plan; see [below](#new-family-and-unit-values). |
| **(h)** On `ProductRelatedComponent`, `ParentProductRole` and `ChildProductRole` are not writable, `MinQuantity` must be at least 1 when given, and `QuantityScaleMethod` rejects the string `None`. [Measured: 2026-11-11, 264, fresh ent-sb0 scratch org] | Carry `QuantityScaleMethod` in the CSV for rows that must keep it: an Upsert with it blank cleared `Proportional` on editable rows [Measured: 2026-11-16, 264, scratch]. See [`bundles-and-cardinality.md`](../../product-catalog-modeling/references/bundles-and-cardinality.md#two-kinds-of-cardinality) and [quantity scaling](../../product-catalog-modeling/references/bundles-and-cardinality.md#quantity-scaling-and-lifecycle). |

In this repo `prepare_product_data` runs `insert_quantumbit_pcm_data` once.
`test_qb_pcm_idempotency` loads the plan once, extracts the org, reloads the extraction and
fails if counts rise; its second load replays the one-pass org state, not the CSVs, so it is
not fact (a)'s second pass. [Repo: cumulusci.yml; tasks/rlm_sfdmu.py TestSFDMUIdempotency]
The QuantumBit plan needs no second load: on a fresh one-pass build all 36 classification attribute rows
matched the CSV (0 missing, 0 differences; `scripts/check_classification_attrs.py`), because each CSV
`AttributeNameOverride` and `IsRequired` already equals its attribute definition's value, and
`DefaultValue`, `Description` and `HelpText` match wherever the definition sets one.
[Measured: 2026-11-23, 264, fresh ent-sb0 scratch org]

Other load constraints: `ProrationPolicy` is create-only and platform-seeded, so its insert
is rejected as a duplicate and tolerated (`ignore_row_errors_for`); several PCM lookups are
create-only, so a partial failure needs a delete before a reload; bundle depth beyond 3 needs
`MaxBundleDepth`. [Repo: cumulusci.yml; sfdmu-data-plans/SKILL.md; datasets/sfdmu/qb/en-US/qb-pcm/README.md]

### Check before and after

```bash
python scripts/validate_sfdmu_v5_datasets.py                             # expected result: AGENTS.md pre-merge checklist
python scripts/ai/check_sfdmu_layering.py                                # Bug 4 lookups, #1218 parent keys
python scripts/ai/check_plan_readme_consistency.py --strict <plan_dir>   # 0 errors, 0 warnings
python scripts/sfdmu_product_view.py capture --target-org <sf_alias> --shape <qb|q3|mfg> --sku <SKU> --out <file>   # what the configurator sees; --sku (repeatable) is required for a plan outside qb/q3/mfg-pcm, else it reads that shape's Product2.csv
```

After the load, re-run the Discovery queries in [`discovery-queries.md`](../../product-catalog-modeling/references/discovery-queries.md) and
compare against the CSVs, especially `ProductClassificationAttr.AttributeNameOverride` and
`IsRequired` (fact a) and `ProductCategory.ParentCategory.Code` (fact d).

## New Family and unit values

**Add new Family and unit values to their picklists as part of the load, or map the
source's values onto existing ones.** The `Family` picklist is unrestricted, so a load stores any value
through the API, but a value that is not one of the org's picklist values is not offered in
the UI's Family picklist. [Measured: 2026-11-11, 264, fresh ent-sb0 scratch org]
`QuantityUnitOfMeasure` likewise stored units that are not among its picklist values (the UI
wasn't checked). [Measured: 2026-11-11, 264, fresh ent-sb0 scratch org] A clean load is therefore no check on these values;
compare the plan's distinct `Family` and `QuantityUnitOfMeasure` values with the org's
picklist values before loading. Add a new Family value to the `Product2Family`
standard value set (a metadata deploy) in the same change as the plan that uses it. In this
repo that file is `force-app/main/default/standardValueSets/Product2Family.standardValueSet-meta.xml`;
it lists the values the QuantumBit plan uses and no `None` value; the q3 and mfg PCM plans load values it does
not list. Deploying the set without `None` took it out of what the org offers: the value left
`Product2.Family`'s picklist values and a retrieve of the set no longer listed it, while a
product holding it kept the stored value `None`. Whether the value is deleted or only made
inactive was not checked. [Measured: 2026-11-24, 264, fresh ent-sb0 scratch org] [Repo: that file; datasets/sfdmu/q3/en-US/q3-pcm/Product2.csv; datasets/sfdmu/mfg/en-US/mfg-pcm/Product2.csv]

## Loading attributes

Measured on a 264 build of one PCM plan (the QuantumBit plan does not need a second pass; see [below](#quantumbit-and-other-load-notes)): after the **first** SFDMU insert on a fresh org,
classification attributes' `AttributeNameOverride` and `IsRequired` held the attribute definition's values rather than the plan's;
a second, update pass applied the plan's values. [Measured: 2026-11-26, 264, fresh ent-sb0 scratch org] Run `scripts/check_classification_attrs.py` after the load and follow step 5 above; one pass is enough for QuantumBit [Measured: 2026-11-23, 264, org kind not recorded]. Traced explanation: on **insert** of a classification attribute the platform copies the attribute definition's `IsRequired`, `DefaultValue`, descriptions, help text and name (`AttributeNameOverride`) into the new row (overwriting a supplied value when the definition's is valid), except for a row that overrides an inherited attribute; an **update** copies nothing, so the stored values stay and a later pass does not reset them. No equivalent copy was found for `ProductAttributeDefinition`. [Platform behaviour, traced] `IsComponentRequired` and `MinBundleComponents` take no value from a definition: no defaulting was found in their save checks (entity defaults not read) (see [`bundles-and-cardinality.md`](../../product-catalog-modeling/references/bundles-and-cardinality.md#two-kinds-of-cardinality)). A first insert with values that differed from the definition's stored the definition's values in all five fields
(`AttributeNameOverride`, `DefaultValue`, `Description`, `HelpText`, `IsRequired`) [Measured: 2026-11-26, 264, fresh ent-sb0 scratch org], and `ProductAttributeDefinition` was not copied [Measured: 2026-11-26, 264, fresh ent-sb0 scratch org]. Number attributes with a min and max and a blank default were refused (the default must be between min and max) [Measured: 2026-11-26, 264, fresh ent-sb0 scratch org]; give them a default.

`ProductAttributeDefinition.AttributeCategoryId` and `ProductClassificationAttr.AttributeCategoryId`
are create-only: a row first inserted without its category keeps it blank on reload.
[Repo: [sfdmu-data-plans/references/reload-and-status-objects.md](../../sfdmu-data-plans/references/reload-and-status-objects.md#reloading-a-plan-into-a-live-org) → *Reloading a Plan Into a Live Org*]

## QuantumBit and other load notes

In this repo, `prepare_product_data` runs `insert_quantumbit_pcm_data` once. The
`test_qb_pcm_idempotency` task loads the plan once, extracts the org, and reloads the
extraction, so its second load replays the one-pass org state, not the CSVs: it is not
fact (a)'s second pass. [Repo: cumulusci.yml; tasks/rlm_sfdmu.py TestSFDMUIdempotency] One pass is enough for QuantumBit: on a fresh one-pass build, all 36
classification attribute rows match `ProductClassificationAttr.csv` (0 missing, 0 differences; a query of the rows' `CreatedDate` and `LastModifiedDate` showed none modified after
creation), run with `python scripts/check_classification_attrs.py --target-org <sf_alias>`. [Measured: 2026-11-23, 264, fresh ent-sb0 scratch org] Why: every QuantumBit
`AttributeNameOverride` and `IsRequired` equals its definition's, and `DefaultValue`, `Description` and `HelpText` match wherever the definition sets one, so the
copy an insert makes already equals the CSV. [Repo: datasets/sfdmu/qb/en-US/qb-pcm/ProductClassificationAttr.csv] [Dev guide: sforce-api-objects-productclassificationattr.md]

After a load of new products, run the `refresh_all_decision_tables` flow and the
`rebuild_search_index` task before placing a quote. That and two more load facts (a `Family`
value missing from the picklist, component fields an insert can't set or values it rejects) are facts (f)–(h) [above](#pcm-load-facts-264).

Two more load constraints that shape the model, from the QB plan: bundle depth is capped by
the org value `MaxBundleDepth` (default 3; the repo's scratch shapes set 5, the highest value used here; the platform ceiling was not traced), and
several PCM lookups are create-only, so a partial failure needs a delete before a reload.
[Repo: datasets/sfdmu/qb/en-US/qb-pcm/README.md; orgs/README.md; sfdmu-data-plans/SKILL.md]

## Open

- **A `Readonly` anchor behind a `$$` lookup.** The open check and its owner are in [`sfdmu-data-plans/references/csv-locations-and-remedies.md`](../../sfdmu-data-plans/references/csv-locations-and-remedies.md#where-a-plans-csvs-live) ->
  *Where a plan's CSVs live*; until it runs, keep the CSV.
