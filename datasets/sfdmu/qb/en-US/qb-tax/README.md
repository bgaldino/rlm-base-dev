# qb-tax Data Plan

SFDMU data plan for QuantumBit (QB) tax configuration. Creates legal entities, tax engine/provider records, tax policies, tax treatments, and assigns the tax policy to products. Uses a 2-pass architecture: Pass 1 inserts records in Draft status, Pass 2 activates and sets defaults.

## CCI Integration

### Flow: `prepare_tax`

This plan is executed as **step 2** of the `prepare_tax` flow (when `tax=true`, `refresh=false` and `qb=true`). With `q3` on too, q3-tax (step 3) then maps the q3 products onto its policies (todo 210).

| Step | Task                     | When (`when:`)                | Description                                                |
|------|--------------------------|-------------------------------|------------------------------------------------------------|
| 1    | `create_tax_engine`      | `tax`                         | Runs `createTaxEngine.apex` (creates the TaxEngineProvider via REST API and the TaxEngine by an Apex insert) |
| 2    | `insert_tax_data`        | `tax` and not `refresh` and `qb` | Runs this SFDMU plan (2 passes)               |
| 3    | `insert_q3_tax_data`     | `tax` and not `refresh` and `qb` and `q3` | Maps the q3 products onto this plan's policies |
| 4    | `insert_mfg_tax_data`    | `tax` and not `refresh` and `mfg` | Runs the manufacturing tax plan, mfg-tax               |
| 5    | `activate_tax_records`   | `tax`                         | Runs `activateTaxRecords.apex`                             |
| 6    | `deploy_quote_est_tax_settings` | `quote_est_tax` and `tax` | Turns estimated tax on                                 |

### Task Definition

```yaml
insert_tax_data:
  class_path: tasks.rlm_sfdmu.LoadSFDMUData
  options:
    pathtoexportjson: "datasets/sfdmu/qb/en-US/qb-tax"
```

Two lookups have to resolve for this plan to load with no rejected rows:
- **`TaxEngine.MerchantCredential`:** the plan reads the `RLM_MockTax` NamedCredential (deployed as metadata)
  as a `Readonly` object, so `MerchantCredential.DeveloperName` resolves. Without it, SFDMU can't find the parent
  and sends the TaxEngine update with no `MerchantCredentialId`, which the platform rejects.
- **`TaxPolicy.DefaultTaxTreatment` (pass 2):** a TaxPolicy can't be set Active without a default treatment
  ("cannot be updated to Active as defaultTaxTreatment cannot be NULL"). Pass 2 queries `DefaultTaxTreatmentId`
  and its CSV uses the single-field `DefaultTaxTreatment.Name` lookup (SFDMU v5 can't decompose a `$$` composite
  in a lookup column), so the treatment is set in the same update that activates the policy.

Both TaxTreatment declarations also set `restApiBatchSize: 1`, so each save carries one legal entity:
- **Why:** on an org with Commerce B2B or B2C enabled, the platform's TaxTreatment save hook builds a
  `WebStoreLegalBody` query from the batch's legal entities. It joins them into one quoted value.
- **Effect:** a batch spanning two or more legal entities then fails every row with "invalid ID field". The
  dependent TaxPolicy activation fails after it.
- **Where it shows:** builds from the base `tfid-cdo` template have Commerce enabled. ent-sb0 doesn't, so it
  never sees the error.
- **Cost:** the plan has 9 treatments, so batch size 1 costs up to 9 calls per pass. A rerun sends fewer,
  because unchanged rows are skipped.

`activateTaxRecords.apex` updates its treatments one legal entity at a time for the same reason.

## Data Plan Overview

The plan uses **2 SFDMU passes** plus an **Apex prerequisite** and **Apex activation**:

```
Apex Prerequisite       Pass 1 (SFDMU)           Pass 2 (SFDMU)          Apex Activation
──────────────────      ─────────────────        ─────────────────       ─────────────────
createTaxEngine.apex -> Insert/Upsert all   ->   Activate TaxTreatment   activateTaxRecords.apex
(TaxEngineProvider +    objects in Draft          + set TaxPolicy          (activates remaining
 TaxEngine)             + assign TaxPolicy         defaults                TaxTreatment + TaxPolicy)
                        to Product2
```

### Pass 1 — Insert/Upsert with Draft Status

| # | Object           | Operation | External ID                        | Records |
|---|------------------|-----------|------------------------------------|---------|
| 1 | NamedCredential  | Readonly  | `DeveloperName`                    | — (org) |
| 2 | LegalEntity      | Upsert    | `Name`                             | 7       |
| 3 | TaxEngineProvider| Upsert    | `DeveloperName`                    | 1       |
| 4 | TaxEngine        | Upsert    | `TaxEngineName`                    | 1       |
| 5 | TaxTreatment     | Upsert    | `Name`                             | 9       |
| 6 | TaxPolicy        | Upsert    | `Name`                             | 3       |
| 7 | Product2         | Update    | `StockKeepingUnit`                 | 316     |

**Note:** TaxTreatment and TaxPolicy use `skipExistingRecords: true` to avoid updating records that already exist. Product2 is Update-only (sets `TaxPolicyId`). The `create_tax_engine` Apex script creates the TaxEngineProvider (via REST API) and the TaxEngine before this SFDMU pass runs, so the SFDMU upsert of those objects acts as a safety net.

**Multicurrency regions:** LegalEntity now spans seven currencies — US (USD), Canada (CAD, corrected from USD), EU (EUR), UK (GBP), Australia (AUD), Switzerland (CHF), Japan (JPY) — to back the per-region billing treatments in `qb-billing`. The two Default-selection treatments are US-only. 'Tax Policy for LE' (`TreatmentSelection = LegalEntity`, added for the q3 products in todo 210) has one non-taxable treatment per legal entity, 'Tax Treatment for <region> LE', and defaults to the US one. No qb product uses it.

**Note:** `export.json` declares `externalId: Name` for TaxTreatment (both passes), so matching is by `Name` alone. `TaxTreatment.csv` has no `$$` composite column.

### Pass 2 — Activate and Set Defaults

| # | Object       | Operation | External ID                        | Records |
|---|--------------|-----------|------------------------------------|---------|
| 1 | TaxTreatment | Update    | `Name`                             | 9       |
| 2 | TaxPolicy    | Update    | `Name`                             | 3       |

Pass 2 activates TaxTreatment (sets `Status`) and sets `DefaultTaxTreatmentId` on each TaxPolicy. `Default Tax Policy` defaults to `Default Tax Policy` (taxable); `Non Taxable Tax Policy` defaults to `Non Taxable Tax Treatment` (non-taxable); `Tax Policy for LE` defaults to `Tax Treatment for US LE`. All `Product2.TaxPolicyId` assignments in this plan still target `Default Tax Policy` — opting a product into non-taxable behavior requires updating `Product2.csv` (or post-load configuration) to point at `Non Taxable Tax Policy`.

## Apex Scripts

### `createTaxEngine.apex` (Prerequisite)

Creates the TaxEngineProvider with a REST API request and the TaxEngine with an Apex insert. Requires:
- `ApexClass` named `RLM_MockTaxAdapter` (deployed as metadata)
- `NamedCredential` named `RLM_MockTax` (deployed as metadata)

The script creates the TaxEngineProvider via REST API (because it cannot be inserted via standard DML), then creates a TaxEngine record linked to it.

It is safe to run again. With both records there it changes nothing, and with only the provider there it creates only the engine. It goes by their names and links (provider to class, engine to provider) and leaves their other values as they are. A refused request, a missing class or credential, or a record of that name with another link fails the step.

### `activateTaxRecords.apex` (Activation)

Activates tax records in dependency order:
1. TaxTreatment: sets every non-Active record in the org to `Status = 'Active'`, one update per legal entity.
2. TaxPolicy: backfills `DefaultTaxTreatmentId` from the policy's treatment where it's null, then sets every
   non-Active policy Active. It applies to all policies in the org, not only this plan's.

It's idempotent: records already Active with a default treatment are left alone. For qb, pass 2 already sets
both, so the script is a safety net.

## Configuration

### Notable Settings

- **`excludeIdsFromCSVFiles: "false"`** — Raw Salesforce IDs are included in CSVs. This is a **portability concern** as IDs are org-specific.
- **`useSeparatedCSVFiles: true`** — SFDMU uses `objectset_source/` subdirectories for pass-specific CSV overrides.
- **`skipExistingRecords: true`** on TaxTreatment and TaxPolicy — prevents overwriting existing records on re-runs.

## Portability

### PORTABILITY CONCERN: `excludeIdsFromCSVFiles: "false"`

Unlike most other QB plans, this plan sets `excludeIdsFromCSVFiles: "false"`, meaning raw Salesforce IDs may be present in the CSV files. These IDs are org-specific and will not resolve correctly in a different org.

**Recommended fix:** Change to `excludeIdsFromCSVFiles: "true"` and carry each lookup in the CSV as a relationship field (`TaxPolicy.Name`, not `TaxPolicyId`). Keep `TaxPolicyId` in the query beside it: without the lookup field, SFDMU loads the lookup blank.

### External IDs

All external IDs use portable fields:
- `Name` for LegalEntity, TaxPolicy (human-readable: "Default Legal Entity - US", "Default Tax Policy")
- `DeveloperName` for TaxEngineProvider
- `TaxEngineName` for TaxEngine
- `StockKeepingUnit` for Product2
- `Name` for TaxTreatment

No auto-numbered Name fields are used.

## Dependencies

**Upstream:**
- **qb-pcm** — Product2 records must exist (matched by `StockKeepingUnit`)
- **Metadata deployment** — `RLM_MockTaxAdapter` Apex class and `RLM_MockTax` NamedCredential must be deployed

**Downstream:**
- None directly — tax configuration is consumed at runtime by the billing/invoicing engine

## File Structure

```
qb-tax/
├── export.json                          # SFDMU data plan (2 passes, 9 object entries)
├── README.md                            # This file
│
│  Source CSVs (Pass 1 - Draft status)
├── LegalEntity.csv                      # 7 records
├── TaxEngineProvider.csv                # 1 record
├── TaxEngine.csv                        # 1 record
├── TaxTreatment.csv                     # 9 records
├── TaxPolicy.csv                        # 3 records
├── Product2.csv                         # 316 records (Update only)
├── NamedCredential.csv                  # 1 record (Readonly lookup for TaxEngine)
│
│  Source CSVs (Pass 2 - Activate)
├── objectset_source/
│   └── object-set-2/
│       ├── TaxTreatment.csv             # 9 records (Status -> Active)
│       └── TaxPolicy.csv               # 3 records (DefaultTaxTreatment + Status)
│
│  SFDMU Runtime (gitignored)
├── source/                              # SFDMU-generated source snapshots
└── target/                              # SFDMU-generated target snapshots
```

## Idempotency

Pass 1 uses `skipExistingRecords: true` on TaxTreatment and TaxPolicy, so re-runs will skip existing records. Product2 Update will re-apply the same `TaxPolicyId`. Pass 2 updates Status fields, which should be idempotent (setting Active on already-Active records).

`test_qb_tax_idempotency` passes on a fresh ent-sb0 build and on a Commerce-enabled `tfid-cdo` build (2026-11-03).

## Schema Notes

Checked against the 264 org describe (`scripts/erd/schema_diff/264-schema.json`). Field existence, required fields and picklists are re-checked by `python scripts/audit_data_plans.py audit`; this section records only what that audit does not.

- **Polymorphic fields:** none other than the standard `OwnerId` (`Group`, `User`), which the plan does not load [Repo: scripts/erd/schema_diff/264-schema.json]. Every other reference field on the plan's objects is a single-target lookup.
- **Self-referencing fields:** none [Repo: datasets/sfdmu/qb/en-US/qb-tax/export.json].
- **Fields that exist in 264 but are not in the plan's queries** (all updateable) [Repo: scripts/erd/schema_diff/264-schema.json]:
  - `LegalEntity`: `EmailTemplateId`, `ShouldAttachInvoiceDocToEmail`, `LegalEntityLatitude`, `LegalEntityLongitude`, `LegalEntityGeocodeAccuracy`.
  - `TaxEngineProvider`: `ApexAdapterId` (set by the Apex script), `CustomMetadataTypeApiName`.
  - `TaxEngine`: `ExternalReference`, `TaxEngineStreet`, `TaxEngineCity`, `TaxEngineState`, `TaxEnginePostalCode`, `TaxEngineLatitude`, `TaxEngineLongitude`, `Type`, `TaxPrvdAccountIdentifier`, `ShouldCaptureTaxesAtHeader`.
  - `TaxTreatment`: `ProductId`, `ShouldUseTaxTreatmentItems`.

  Extracting from an org that sets any of them loses those values; add the field to the query and CSV if a scenario needs it.

### Cross-Object Dependencies

| Lookup Target         | Source          | Status                                       |
|-----------------------|-----------------|----------------------------------------------|
| Product2              | qb-pcm          | Update only (`TaxPolicyId`)                  |
| TaxEngineProvider     | This plan       | Upsert (also created via REST API by script) |
| TaxEngine             | This plan       | Upsert (also a safety-net upsert in script)  |
| LegalEntity           | This plan       | Upsert                                       |
| TaxPolicy             | This plan       | Upsert, then Update                          |
| TaxTreatment          | This plan       | Upsert, then Update                          |
| NamedCredential       | Metadata deploy | Readonly (lookup for TaxEngine)              |
| EmailTemplate         | Metadata deploy | Not in plan (`LegalEntity.EmailTemplateId` is not loaded) |
| ApexClass             | Metadata deploy | Not in plan (`ApexAdapterId` is set by script) |

## External ID / Composite Key Analysis (Confirmed via Org Describe)

### Schema-Enforced Unique Fields

| Object            | Field              | isUnique | isIdLookup | Current ExternalId Uses It? |
|-------------------|--------------------|----------|------------|------------------------------|
| TaxEngineProvider | `ApexAdapterId`    | **Yes**  | No         | No — uses `DeveloperName` (better choice) |
| TaxEngine         | `ExternalReference`| **Yes**  | Yes        | No — uses `TaxEngineName` (idLookup) |

**TaxEngine.ExternalReference** is schema-unique and could be used as an alternative externalId. However, `TaxEngineName` is the standard idLookup field and is more readable. No change recommended unless `ExternalReference` provides better cross-org portability.

**TaxEngineProvider.ApexAdapterId** is unique but it's a REFERENCE to ApexClass — not useful as a portable externalId. `DeveloperName` is the correct choice.

### ExternalId Assessment

| Object           | Current ExternalId              | Name Auto-Num | Unique? | Assessment |
|------------------|---------------------------------|---------------|---------|------------|
| LegalEntity      | `Name`                          | No            | No      | ✅ OK — human-readable, few records |
| TaxEngineProvider| `DeveloperName`                 | N/A (CMDT-like)| No     | ✅ OK — standard pattern for metadata types |
| TaxEngine        | `TaxEngineName`                 | N/A           | No      | ✅ OK — idLookup field |
| TaxTreatment     | `Name`                          | No            | No      | ✅ OK — `export.json` declares `Name` |
| TaxPolicy        | `Name`                          | No            | No      | ✅ OK — human-readable, 3 records |
| Product2         | `StockKeepingUnit`              | No*           | No*     | ✅ OK — platform-enforced unique when RLM enabled |

### Composite Key Complexity

All declared externalIds are simple single-field keys. `export.json` declares `externalId: Name` for TaxTreatment, so matching is by `Name` alone: this plan requires treatment names that are unique across legal entities and policies.

## Optimization Opportunities

1. **Fix `excludeIdsFromCSVFiles`**: Change from `"false"` to `"true"` for portability — carry lookups in the CSV as relationship fields, with the lookup field still in the query
2. **Add unloaded fields if a scenario needs them**: see Schema Notes. `TaxTreatment.ProductId`, `TaxTreatment.ShouldUseTaxTreatmentItems`, `TaxEngine.Type` and `TaxEngine.ShouldCaptureTaxesAtHeader` are the functional ones; the geo, address and email fields are the rest.
3. **Consider retiring the activation script for qb**: pass 2 now sets `DefaultTaxTreatmentId` and activates both objects, so `activateTaxRecords.apex` is only a safety net (q3 builds load this plan too since todo 210).
4. **API version management**: `createTaxEngine.apex` has a hardcoded `v68.0` — consider making this dynamic
