# Data Plans

[Home](../../README.md) · [Documentation](../index.md) · [Data-plan skill](../../skills/sfdmu-data-plans/SKILL.md)

Run commands from the repository root. Validation reports are regenerable output:
write them to a temporary directory and do not commit them.

> **Working with a coding agent?** Use the [sfdmu-data-plans](../../skills/sfdmu-data-plans/SKILL.md) skill. Each skill's "Needs" line says what its
> steps ask of your setup, and [setup-tiers](../../skills/setup-tiers/SKILL.md) checks what
> yours has.

- [SFDMU plans and validation](#sfdmu-data-plans)
- [QuantumBit plan catalog](#quantumbit-qb-data-plans)
- [Constraint model plans](#constraint-model-data-plans)


Data plans provide the reference data loaded during org setup. This project uses two mechanisms:

### SFDMU Data Plans

> **Requires SFDMU v5.6.4+.** Re-run safety depends on the plan, its orchestration,
> and the target org's existing data. Read the per-plan README before reloading.
> `qb-pricing`, `qb-rates`, `qb-rating` and `qb-rating-entitlements` match existing rows
> and delete nothing, so they reload a built org cleanly. Fields locked on
> Active records (a rate card entry, once Active or Inactive, accepts only Status) still need a manual step. See [reloading a plan into a live org](../../skills/sfdmu-data-plans/references/reload-and-status-objects.md#reloading-a-plan-into-a-live-org)
> for these limitations and [Composite Key Optimizations](../../docs/references/sfdmu-composite-key-optimizations.md)
> for migration history.

SFDMU data plans are located under `datasets/sfdmu/` and are loaded by the per-plan `insert_*` tasks (for example `insert_quantumbit_pcm_data`, `insert_q3_pcm_data`), which are built on the `LoadSFDMUData` task class (`tasks/rlm_sfdmu.py`). Each plan contains an `export.json` defining the objects, fields, and ordering for SFDMU.

#### Validating SFDMU Data Plans

The project includes `scripts/validate_sfdmu_v5_datasets.py` for validating SFDMU v5 compliance:

**Validation:**

```bash
# Validate all SFDMU datasets
python scripts/validate_sfdmu_v5_datasets.py

# Validate specific dataset
python scripts/validate_sfdmu_v5_datasets.py --dataset datasets/sfdmu/qb/en-US/qb-billing

# Validate all QB datasets
python scripts/validate_sfdmu_v5_datasets.py --dataset datasets/sfdmu/qb

# Generate report file (regenerable; do not commit it)
python scripts/validate_sfdmu_v5_datasets.py --output "${TMPDIR:-/tmp}/sfdmu-v5-validation-report.md"
```

**Automatic Fixes:**

```bash
# Fix empty CSV headers
python scripts/validate_sfdmu_v5_datasets.py --fix-headers

# Fix missing composite key columns
python scripts/validate_sfdmu_v5_datasets.py --fix-composite-keys

# Fix all issues (dry-run first recommended)
python scripts/validate_sfdmu_v5_datasets.py --fix-all --dry-run
python scripts/validate_sfdmu_v5_datasets.py --fix-all
```

The validator checks for:

- Legacy `$$` notation in externalId definitions (v5 requires semicolon format)
- Missing composite key columns in CSVs
- An empty or null part in a `$$` match key (High: the key never matches, so a reload adds the row again)
- Empty CSV files without headers
- Mixed line endings in a CSV (High: SFDMU can skip rows and still exit 0) and a last line with no ending (Info)
- Nested (2+ hop) relationship paths in an externalId, reported as Info: they match on SFDMU 5.6.4+, but an extraction can write their nested segments as `#N/A`. `post_process_extraction.py` backfills only the code columns it has a Name→Code map for and blanks the rest, so check an extracted CSV before reloading it

To generate a validation report:

```bash
# Console output
python scripts/validate_sfdmu_v5_datasets.py

# Save to file (regenerable; do not commit it)
python scripts/validate_sfdmu_v5_datasets.py --output "${TMPDIR:-/tmp}/sfdmu-v5-validation-report.md"
```

#### Data plan directory structure

Plans follow a **shape / locale / plan-name** tree so multiple data shapes (e.g. QuantumBit, Manufacturing) can coexist:

```
datasets/sfdmu/
├── <shape>/           # e.g. qb, mfg, q3
│   └── <locale>/      # e.g. en-US
│       └── <plan-name>/   # e.g. qb-pcm, mfg-pcm
│           ├── export.json
│           ├── Object1.csv
│           ├── Object2.csv
│           └── (optional) objectset_source/   # for multi-pass plans
├── procedure-plans/
└── extractions/       # extract output: <plan-name>/<timestamp>/ and .../processed/
```

**Examples:** `datasets/sfdmu/qb/en-US/qb-pcm`, `datasets/sfdmu/mfg/en-US/mfg-pcm`. The `mfg` plans load with the `mfg` flag, off by default, alone or on top of the qb plans: `mfg-pcm`, `mfg-pricing`, `mfg-tax` (needs `tax`), `mfg-billing` (`billing`) and `mfg-dro` (`dro` and `mfg_core`); the tax and billing loads skip on `refresh`. `mfg-aaf` loads with the `mfg_aaf` flag, also off by default, which needs `mfg` and `mfg_core`. `mfg-rebates` loads with its own flag, `mfg_rebates` (needs `mfg_core` and `analytics`), and `mfg-guidedselling-products` with `mfg_guidedselling` (needs `guidedselling`, `mfg` and `index_and_search`). No task loads the other `mfg` plans; the build imports the [constraint models](#constraint-model-data-plans) from `datasets/constraints/mfg/` (see [`datasets/sfdmu/mfg/README.md`](../../datasets/sfdmu/mfg/README.md)). The `q3-*` plans (`q3-pcm`, `q3-pricing`, `q3-tax`, `q3-billing`, `q3-dro`, `q3-rating`, `q3-rating-entitlements`, `q3-rates`) load on top of the qb plans, when both `qb` and `q3` are on (defaults `qb: true`, `q3: false`); most also need their feature flags (`q3-tax`: `tax`; `q3-billing`: `billing` and `tax`; `q3-dro`: `dro`; `q3-rating` and `q3-rating-entitlements`: `rating`; `q3-rates`: `rating` and `rates`); the tax, billing, rating and rates loads also skip on `refresh`. The q3 `extract_*` tasks and most of the qb ones do not filter by data set, so from an org with both data sets keep only the rows of the plan you are refreshing.
For this standard shape/locale/plan layout, `ExtractSFDMUData` defaults to
`datasets/sfdmu/extractions/<plan-name>/<timestamp>/`, with post-processed CSVs
under `processed/`. The default base is derived from the plan's directory depth:
`datasets/sfdmu/procedure-plans`, for example, would write under repository-level
`extractions/`. For other layouts, set the extraction task's `extractions_base_dir`
option explicitly (for example, `-o extractions_base_dir datasets/sfdmu/extractions`).
An explicit `output_dir` instead selects the complete output directory and takes
precedence over that base. See the [extraction task](../../tasks/rlm_sfdmu.py).

**Adding a new data shape (here `acme`):**

1. Create the directory tree: `datasets/sfdmu/acme/en-US/<plan-name>/` (e.g. `acme-pcm`).
2. Add `export.json` and CSV files following the same patterns as QB (single-pass with flat `objects`, or multi-pass with `objectSets`; see [qb-pcm](../../datasets/sfdmu/qb/en-US/qb-pcm/README.md) or [qb-rating](../../datasets/sfdmu/qb/en-US/qb-rating/README.md) as reference).
3. In `cumulusci.yml`, under **DATA PLAN NAMES AND PATHS**, add an anchor (e.g. `acme_pcm_dataset: &acme_pcm_dataset "datasets/sfdmu/acme/en-US/acme-pcm"`).
4. Add load, extract, and idempotency tasks that reference that anchor (`pathtoexportjson: *acme_pcm_dataset`). Use the same task classes (`LoadSFDMUData`, `ExtractSFDMUData`, `TestSFDMUIdempotency`) and groups (Data Management - Extract / Idempotency) so extract runs post-process by default and output goes to `datasets/sfdmu/extractions/acme-pcm/<timestamp>/processed/` for this layout.
5. Add a README in the plan directory and, if desired, list the plan in the table below.

#### QuantumBit (QB) Data Plans

| Data Plan | Directory | Description | Documentation |
|-----------|-----------|-------------|---------------|
| qb-pcm | `datasets/sfdmu/qb/en-US/qb-pcm/` | Product Catalog Management -- products, classifications, components, attributes | [README](../../datasets/sfdmu/qb/en-US/qb-pcm/README.md) |
| qb-pricing | `datasets/sfdmu/qb/en-US/qb-pricing/` | Pricing data (pricebook entries, price adjustments) | [README](../../datasets/sfdmu/qb/en-US/qb-pricing/README.md) |
| qb-price-revision | `datasets/sfdmu/qb/en-US/qb-price-revision/` | CPI index rates (Region US) and Price Index / Flat price revision policies | [README](../../datasets/sfdmu/qb/en-US/qb-price-revision/README.md) |
| qb-tax | `datasets/sfdmu/qb/en-US/qb-tax/` | Tax engine data (tax treatments, policies) | [README](../../datasets/sfdmu/qb/en-US/qb-tax/README.md) |
| qb-billing | `datasets/sfdmu/qb/en-US/qb-billing/` | Billing data (billing terms, schedules) | [README](../../datasets/sfdmu/qb/en-US/qb-billing/README.md) |
| qb-dro | `datasets/sfdmu/qb/en-US/qb-dro/` | Dynamic Revenue Orchestration plans | [README](../../datasets/sfdmu/qb/en-US/qb-dro/README.md) |
| qb-transactionprocessingtypes | `datasets/sfdmu/qb/en-US/qb-transactionprocessingtypes/` | Transaction Processing Type records | [README](../../datasets/sfdmu/qb/en-US/qb-transactionprocessingtypes/README.md) |
| qb-rating | `datasets/sfdmu/qb/en-US/qb-rating/` | Rating design-time data | [README](../../datasets/sfdmu/qb/en-US/qb-rating/README.md) |
| qb-rates | `datasets/sfdmu/qb/en-US/qb-rates/` | Rates data | [README](../../datasets/sfdmu/qb/en-US/qb-rates/README.md) |
| qb-rating-entitlements | `datasets/sfdmu/qb/en-US/qb-rating-entitlements/` | Per-product usage policies (`ProductUsageResourcePolicy`) and grants (`ProductUsageGrant`), loaded right after `qb-rating` | [README](../../datasets/sfdmu/qb/en-US/qb-rating-entitlements/README.md) |
| qb-prm | `datasets/sfdmu/qb/en-US/qb-prm/` | Partner Relationship Management (channel programs, levels, members) | [README](../../datasets/sfdmu/qb/en-US/qb-prm/README.md) |
| qb-prm-pricing | `datasets/sfdmu/qb/en-US/qb-prm-pricing/` | PRM pricing overlay data (partner accounts, channel programs, member pricing, account self-lookups) | [README](../../datasets/sfdmu/qb/en-US/qb-prm-pricing/README.md) |
| qb-approvals | `datasets/sfdmu/qb/en-US/qb-approvals/` | Advanced Approvals notification records | [README](../../datasets/sfdmu/qb/en-US/qb-approvals/README.md) |
| qb-clm | `datasets/sfdmu/qb/en-US/qb-clm/` | Contract clauses and lifecycle state definitions | [README](../../datasets/sfdmu/qb/en-US/qb-clm/README.md) |
| qb-guidedselling-products | `datasets/sfdmu/qb/en-US/qb-guidedselling-products/` | Guided-selling attributes for existing products | [README](../../datasets/sfdmu/qb/en-US/qb-guidedselling-products/README.md) |

#### Procedure Plans Data Plan

| Data Plan | Directory | Description | Documentation |
|-----------|-----------|-------------|---------------|
| procedure-plans | `datasets/sfdmu/procedure-plans/` | Procedure Plan sections and options with expression set links (2-pass upsert + Connect API; activation only with `procedureplans_active`) | [README](../../datasets/sfdmu/procedure-plans/README.md) |

Procedure-plan overlays that require resolved parent IDs live under
`datasets/procedure_plan_overlays/` and are applied by dedicated CCI tasks
rather than SFDMU.

#### Removed Data Plans

The following historical constraint plans were removed from this checkout and
replaced by the CML utility. Their names are retained here for migration context;
there is no `datasets/sfdmu/_archived/` directory to browse:

- `qb-constraints-product` -- replaced by CML utility
- `qb-constraints-component` -- replaced by CML utility
- `qb-constraints-consolidated` -- replaced by CML utility
- `qb-constraints-prc-aisummit` -- replaced by CML utility
- `mfg-constraints-p`, `mfg-constraints-prc` -- held part of the `RLM_MFG_GeneratorSet` model; the build imports it from `datasets/constraints/mfg/`

### Constraint Model Data Plans

Constraint model data is managed by the Python-based CML utility (`tasks/rlm_cml.py`) instead of SFDMU. These plans are stored under `datasets/constraints/` and include CSVs for Expression Sets, ESC associations, and the ConstraintModel blobs — which are **plain-text CML**, uploaded verbatim, not compiled binaries.

| Model | Directory | ESC Records | Active after `prepare_constraints`? |
|-------|-----------|-------------|-------------------------------------|
| QuantumBitBundle | `datasets/constraints/qb/QuantumBitBundle/` | 61 | **yes** — the QuantumBit model |
| Server2 | `datasets/constraints/qb/Server2/` | 81 | **yes** — hardware model, not part of the QuantumBit family |
| RLM_MFG_GeneratorSet | `datasets/constraints/mfg/genSet/` | 467 | with `mfg` — generator set and switchgear |
| RLM_MFG_Fuel_Cell | `datasets/constraints/mfg/fuelCell/` | 29 | with `mfg` — fuel cell |

Exactly one QuantumBit model may be active at a time; the others are separate models and
are active alongside it.

For details on exporting new models, importing into target orgs, polymorphic ID resolution, and CCI integration, see the [Constraints Utility Guide](../../datasets/constraints/README.md).
