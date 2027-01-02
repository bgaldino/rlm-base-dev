# CCI Tasks Reference

> **Auto-generated** by `scripts/ai/generate_cci_reference.py` from `cumulusci.yml`.  
> Do not edit manually — re-run the script after changing `cumulusci.yml`.

**342 tasks** across **8 groups**.

**Options** lists the defaults `cumulusci.yml` sets. Every option a task takes, and which are required: `cci task info <task>`.

---

## Contents

- [Data Maintenance](#data-maintenance)
- [Data Management - Currency](#data-management---currency)
- [Data Management - Extract](#data-management---extract)
- [Data Management - Idempotency](#data-management---idempotency)
- [E2E Testing](#e2e-testing)
- [Revenue Lifecycle Management](#revenue-lifecycle-management)
- [UX Personalization](#ux-personalization)
- [Uncategorized](#uncategorized)

## Data Maintenance

*9 task(s)*

### `delete_draft_billing_records`

**Description:** Delete all draft billing-related records (BillingTreatmentItem, BillingTreatment, BillingPolicy, PaymentTermItem, PaymentTerm) in dependency order. Manual cleanup only; the billing data plan reloads in place and does not need it first.

**Class:** `cumulusci.tasks.apex.anon.AnonymousApexTask`

**Options:**

- `path`: `scripts/apex/deleteDraftBillingRecords.apex`

---

### `delete_q3_pricing_data`

**Description:** Manual full teardown only: delete every CostBookEntry, PricebookEntryDerivedPrice, PricebookEntry, BundleBasedAdjustment, AttributeBasedAdjustment, AttributeAdjustmentCondition and PriceAdjustmentTier record in the org, in reverse plan order (children first). prepare_pricing_data reloads q3-pricing in place (Upsert) and no longer runs it. On a built org the platform blocks some of these deletes (AttributeAdjustmentCondition, entries referenced by quotes).

**Class:** `tasks.rlm_sfdmu.DeleteSFDMUData`

**Options:**

- `pathtoexportjson`: `datasets/sfdmu/q3/en-US/q3-pricing`
- `sobjects`: `['PriceAdjustmentTier', 'AttributeAdjustmentCondition', 'AttributeBasedAdjustment', 'BundleBasedAdjustment', 'Pricebo...`

---

### `delete_q3_rates_data`

**Description:** Delete every rates record in the org, qb's included (RateAdjustmentByTier, RateCardEntry, PriceBookRateCard, RateCard) in dependency order, deactivating Active entries first. Shape-agnostic — reuses deleteQbRatesData.apex. Manual full teardown only; prepare_rating reloads q3-rates in place and no longer runs it.

**Class:** `cumulusci.tasks.apex.anon.AnonymousApexTask`

**Options:**

- `path`: `scripts/apex/deleteQbRatesData.apex`

---

### `delete_q3_rating_data`

**Description:** Delete every rating record in the org, qb's included (PUG, PURP, PUR, RatingFrequencyPolicy, etc.) in dependency order, deactivating Active PUGs first. Shape-agnostic — reuses deleteQbRatingData.apex. Manual full teardown only; prepare_rating reloads q3-rating in place and no longer runs it.

**Class:** `cumulusci.tasks.apex.anon.AnonymousApexTask`

**Options:**

- `path`: `scripts/apex/deleteQbRatingData.apex`

---

### `delete_qb_rates_data`

**Description:** Delete every rates record in the org, q3's included (RateAdjustmentByTier, RateCardEntry, PriceBookRateCard, RateCard) in dependency order, deactivating Active entries first. Manual full teardown only; prepare_rating reloads qb-rates in place and no longer runs it.

**Class:** `cumulusci.tasks.apex.anon.AnonymousApexTask`

**Options:**

- `path`: `scripts/apex/deleteQbRatesData.apex`

---

### `delete_qb_rating_data`

**Description:** Delete every rating record in the org, q3's included (PUG, PURP, PUR, RatingFrequencyPolicy, UsageGrantRolloverPolicy, etc.) in dependency order. Manual full teardown only; prepare_rating reloads in place and no longer runs it.

**Class:** `cumulusci.tasks.apex.anon.AnonymousApexTask`

**Options:**

- `path`: `scripts/apex/deleteQbRatingData.apex`

---

### `delete_quantumbit_pricing_data`

**Description:** Manual full teardown only: delete every CostBookEntry, PricebookEntryDerivedPrice, PricebookEntry, BundleBasedAdjustment, AttributeBasedAdjustment, AttributeAdjustmentCondition and PriceAdjustmentTier record in the org, in reverse plan order (children first). prepare_pricing_data reloads qb-pricing in place (Upsert) and no longer runs it. On a built org the platform blocks some of these deletes (AttributeAdjustmentCondition, entries referenced by quotes).

**Class:** `tasks.rlm_sfdmu.DeleteSFDMUData`

**Options:**

- `pathtoexportjson`: `datasets/sfdmu/qb/en-US/qb-pricing`
- `sobjects`: `['PriceAdjustmentTier', 'AttributeAdjustmentCondition', 'AttributeBasedAdjustment', 'BundleBasedAdjustment', 'Pricebo...`

---

### `delete_quantumbit_prm_pricing_data`

**Description:** Safety no-op today: deletes only the qb-prm-pricing plan's Insert-operation objects, in reverse plan order (children first), and every object in that plan is Upsert or Update, so nothing is deleted. Do not add an Insert object to the plan to make this delete: the task deletes EVERY record of an Insert object's type org-wide (SELECT Id with no filter), so making Account an Insert object would delete every Account in the org.

**Class:** `tasks.rlm_sfdmu.DeleteSFDMUData`

**Options:**

- `pathtoexportjson`: `datasets/sfdmu/qb/en-US/qb-prm-pricing`

---

### `empty_recycle_bin`

**Description:** Previews the org's Recycle Bin: counts the deleted records of every object that has one, and purges nothing. Pass -o execute true to purge them permanently (SOAP emptyRecycleBin via the cci-orchestration skill's empty_recycle_bin.py), -o objects/-o exclude to scope it. Non-fatal by default so a finished flow is never broken. The prepare_rlm_org step (flow purge_recycle_bin) passes execute and runs on scratch orgs only; on any other org run this task directly, preview first.

**Class:** `tasks.rlm_empty_recycle_bin.EmptyRecycleBin`

---

## Data Management - Currency

*2 task(s)*

### `update_currency_rates`

**Description:** Fetch live USD exchange rates from ExchangeRate-API (open.er-api.com, no auth required) and patch CurrencyType.ConversionRate for all active non-corporate currencies in a running org. Prices, costs and usage rates in the org do not follow; how to bring them in line is in skills/pricing-wiring/references/multicurrency-build.md. Use iso_codes to restrict (e.g. 'EUR,GBP'). Use dry_run true to preview without updating.

**Class:** `tasks.rlm_currency.UpdateCurrencyRates`

---

### `update_currency_rates_csv`

**Description:** Fetch live USD exchange rates from ExchangeRate-API (open.er-api.com, no auth required) into the CurrencyType.csv of the qb, q3 and mfg pricing plans, and recalculate every converted price, cost, adjustment and usage rate in the plans. Writes every file or none, adds no row to q3 or mfg, and never touches the Japanese set or an org. Commit the result so future scratch org builds use current rates. Use iso_codes to restrict (e.g. 'EUR,GBP'), dry_run true to preview, fetch false to recalculate from the rates already in the files.

**Class:** `tasks.rlm_currency.UpdateCurrencyRatesCsv`

---

## Data Management - Extract

*27 task(s)*

### `export_bre_rule_library`

**Description:** Export BRE Rule Library hierarchy from org to CSV. Exports RuleLibraryDefinition, RuleLibraryDefVersion, RuleLibrary, and RuleLibraryVersion. Use api_name to filter (e.g. DRORuleLibraryGeneric) or omit to export all.

**Class:** `tasks.rlm_bre.ExportBRE`

**Options:**

- `output_dir`: `datasets/bre/exports`

---

### `extract_mfg_aaf_data`

**Description:** Extract mfg-aaf (manufacturing account forecast) from org to CSV. Output in datasets/sfdmu/extractions/mfg-aaf/<timestamp>. Runs post-process by default. Fails when there are no facts or one comes back without its category code.

**Class:** `tasks.rlm_aaf_load.ExtractAAFData`

**Options:**

- `pathtoexportjson`: `datasets/sfdmu/mfg/en-US/mfg-aaf`

---

### `extract_q3_billing_data`

**Description:** Extract the q3-billing product mapping (Product2.BillingPolicy) from org to CSV. Output in datasets/sfdmu/extractions/q3-billing/<timestamp>/processed/. Use run_post_process false to skip.

**Class:** `tasks.rlm_sfdmu.ExtractSFDMUData`

**Options:**

- `pathtoexportjson`: `datasets/sfdmu/q3/en-US/q3-billing`

---

### `extract_q3_dro_data`

**Description:** Extract the q3-dro product decomposition settings (Product2) from org to CSV. Output in datasets/sfdmu/extractions/q3-dro/<timestamp>/processed/. Use run_post_process false to skip.

**Class:** `tasks.rlm_sfdmu.ExtractSFDMUData`

**Options:**

- `pathtoexportjson`: `datasets/sfdmu/q3/en-US/q3-dro`

---

### `extract_q3_pcm_data`

**Description:** Extract q3-pcm (product catalog) from org to CSV, aligned to the qb-pcm schema. Output in datasets/sfdmu/extractions/q3-pcm/<timestamp>/processed/. Use run_post_process false to skip.

**Class:** `tasks.rlm_sfdmu.ExtractSFDMUData`

**Options:**

- `pathtoexportjson`: `datasets/sfdmu/q3/en-US/q3-pcm`
- `object_sets`: `[0]`

---

### `extract_q3_pricing_data`

**Description:** Extract q3-pricing from org to CSV, aligned to the qb-pricing schema except PricebookEntry and its derived prices, which keep their own price-book key. Output in datasets/sfdmu/extractions/q3-pricing/<timestamp>/processed/. Use run_post_process false to skip.

**Class:** `tasks.rlm_sfdmu.ExtractSFDMUData`

**Options:**

- `pathtoexportjson`: `datasets/sfdmu/q3/en-US/q3-pricing`

---

### `extract_q3_rates_data`

**Description:** Extract q3-rates from org to CSV, aligned to the qb-rates schema except RateCardEntry and its tiers, which keep their own selling-model key. Output in datasets/sfdmu/extractions/q3-rates/<timestamp>/processed/. Use run_post_process false to skip.

**Class:** `tasks.rlm_sfdmu.ExtractSFDMUData`

**Options:**

- `pathtoexportjson`: `datasets/sfdmu/q3/en-US/q3-rates`

---

### `extract_q3_rating_data`

**Description:** Extract q3-rating from org to CSV, aligned to the qb-rating schema. Output in datasets/sfdmu/extractions/q3-rating/<timestamp>/processed/. Use run_post_process false to skip.

**Class:** `tasks.rlm_sfdmu.ExtractSFDMUData`

**Options:**

- `pathtoexportjson`: `datasets/sfdmu/q3/en-US/q3-rating`

---

### `extract_q3_rating_entitlements_data`

**Description:** Extract q3-rating-entitlements (usage policies and grants) from org to CSV, aligned to the qb-rating-entitlements schema. Output in datasets/sfdmu/extractions/q3-rating-entitlements/<timestamp>/processed/. Use run_post_process false to skip.

**Class:** `tasks.rlm_sfdmu.ExtractSFDMUData`

**Options:**

- `pathtoexportjson`: `datasets/sfdmu/q3/en-US/q3-rating-entitlements`

---

### `extract_q3_tax_data`

**Description:** Extract the q3-tax product mapping (Product2.TaxPolicy) from org to CSV. Output in datasets/sfdmu/extractions/q3-tax/<timestamp>/processed/. Use run_post_process false to skip.

**Class:** `tasks.rlm_sfdmu.ExtractSFDMUData`

**Options:**

- `pathtoexportjson`: `datasets/sfdmu/q3/en-US/q3-tax`

---

### `extract_qb_approvals_data`

**Description:** Extract qb-approvals (ApprovalAlertContentDef) from org to CSV. Output in datasets/sfdmu/extractions/qb-approvals/<timestamp>. Runs post-process by default; re-import-ready CSVs in <timestamp>/processed/. Use run_post_process false to skip.

**Class:** `tasks.rlm_sfdmu.ExtractSFDMUData`

**Options:**

- `pathtoexportjson`: `datasets/sfdmu/qb/en-US/qb-approvals`

---

### `extract_qb_billing_data`

**Description:** Extract qb-billing (billing policies, treatments, payment terms) from org to CSV. Output in datasets/sfdmu/extractions/qb-billing/<timestamp>. Runs post-process by default; re-import-ready CSVs in <timestamp>/processed/. Use run_post_process false to skip.

**Class:** `tasks.rlm_sfdmu.ExtractSFDMUData`

**Options:**

- `pathtoexportjson`: `datasets/sfdmu/qb/en-US/qb-billing`

---

### `extract_qb_clm_data`

**Description:** Extract qb-clm from org to CSV. Output in datasets/sfdmu/extractions/qb-clm/<timestamp>. Runs post-process by default; re-import-ready CSVs in <timestamp>/processed/. Use run_post_process false to skip.

**Class:** `tasks.rlm_sfdmu.ExtractSFDMUData`

**Options:**

- `pathtoexportjson`: `datasets/sfdmu/qb/en-US/qb-clm`

---

### `extract_qb_dro_data`

**Description:** Extract qb-dro from org to CSV. Output in datasets/sfdmu/extractions/qb-dro/<timestamp>. Runs post-process by default; re-import-ready CSVs in <timestamp>/processed/. Use run_post_process false to skip.

**Class:** `tasks.rlm_sfdmu.ExtractSFDMUData`

**Options:**

- `pathtoexportjson`: `datasets/sfdmu/qb/en-US/qb-dro`

---

### `extract_qb_guidedselling_products_data`

**Description:** Extract qb-guidedselling-products from org to CSV. Output in datasets/sfdmu/extractions/qb-guidedselling-products/<timestamp>. Runs post-process by default; re-import-ready CSVs in <timestamp>/processed/. Use run_post_process false to skip.

**Class:** `tasks.rlm_sfdmu.ExtractSFDMUData`

**Options:**

- `pathtoexportjson`: `datasets/sfdmu/qb/en-US/qb-guidedselling-products`

---

### `extract_qb_pcm_data`

**Description:** Extract qb-pcm (product catalog) from org to CSV. Output in datasets/sfdmu/extractions/qb-pcm/<timestamp>. Runs post-process by default; re-import-ready CSVs in <timestamp>/processed/. Use run_post_process false to skip.

**Class:** `tasks.rlm_sfdmu.ExtractSFDMUData`

**Options:**

- `pathtoexportjson`: `datasets/sfdmu/qb/en-US/qb-pcm`

---

### `extract_qb_price_revision_data`

**Description:** Extract qb-price-revision from org to CSV. Output in datasets/sfdmu/extractions/qb-price-revision/<timestamp>. Runs post-process by default; re-import-ready CSVs in <timestamp>/processed/. Use run_post_process false to skip.

**Class:** `tasks.rlm_sfdmu.ExtractSFDMUData`

**Options:**

- `pathtoexportjson`: `datasets/sfdmu/qb/en-US/qb-price-revision`

---

### `extract_qb_pricing_data`

**Description:** Extract qb-pricing from org to CSV. Output in datasets/sfdmu/extractions/qb-pricing/<timestamp>. Runs post-process by default; re-import-ready CSVs in <timestamp>/processed/. Use run_post_process false to skip.

**Class:** `tasks.rlm_sfdmu.ExtractSFDMUData`

**Options:**

- `pathtoexportjson`: `datasets/sfdmu/qb/en-US/qb-pricing`

---

### `extract_qb_prm_data`

**Description:** Extract qb-prm (partner relationship management) from org to CSV. Output in datasets/sfdmu/extractions/qb-prm/<timestamp>. Runs post-process by default; re-import-ready CSVs in <timestamp>/processed/. Use run_post_process false to skip.

**Class:** `tasks.rlm_sfdmu.ExtractSFDMUData`

**Options:**

- `pathtoexportjson`: `datasets/sfdmu/qb/en-US/qb-prm`

---

### `extract_qb_prm_pricing_data`

**Description:** Extract qb-prm-pricing (PRM pricing overlay) from org to CSV. Output in datasets/sfdmu/extractions/qb-prm-pricing/<timestamp>. Runs post-process by default; re-import-ready CSVs in <timestamp>/processed/. Use run_post_process false to skip.

**Class:** `tasks.rlm_sfdmu.ExtractSFDMUData`

**Options:**

- `pathtoexportjson`: `datasets/sfdmu/qb/en-US/qb-prm-pricing`

---

### `extract_qb_rates_data`

**Description:** Extract qb-rates from org to CSV. Output in datasets/sfdmu/extractions/qb-rates/<timestamp>. Runs post-process by default; re-import-ready CSVs in <timestamp>/processed/. Use run_post_process false to skip.

**Class:** `tasks.rlm_sfdmu.ExtractSFDMUData`

**Options:**

- `pathtoexportjson`: `datasets/sfdmu/qb/en-US/qb-rates`

---

### `extract_qb_rating_data`

**Description:** Extract qb-rating from org to CSV. Output in datasets/sfdmu/extractions/qb-rating/<timestamp>. Runs post-process by default; re-import-ready CSVs in <timestamp>/processed/. Use run_post_process false to skip.

**Class:** `tasks.rlm_sfdmu.ExtractSFDMUData`

**Options:**

- `pathtoexportjson`: `datasets/sfdmu/qb/en-US/qb-rating`

---

### `extract_qb_rating_entitlements_data`

**Description:** Extract qb-rating-entitlements (usage policies and grants) from org to CSV. Output in datasets/sfdmu/extractions/qb-rating-entitlements/<timestamp>. Runs post-process by default; re-import-ready CSVs in <timestamp>/processed/. Use run_post_process false to skip.

**Class:** `tasks.rlm_sfdmu.ExtractSFDMUData`

**Options:**

- `pathtoexportjson`: `datasets/sfdmu/qb/en-US/qb-rating-entitlements`

---

### `extract_qb_tax_data`

**Description:** Extract qb-tax (tax policies and treatments) from org to CSV. Output in datasets/sfdmu/extractions/qb-tax/<timestamp>. Runs post-process by default; re-import-ready CSVs in <timestamp>/processed/. Use run_post_process false to skip.

**Class:** `tasks.rlm_sfdmu.ExtractSFDMUData`

**Options:**

- `pathtoexportjson`: `datasets/sfdmu/qb/en-US/qb-tax`

---

### `extract_qb_transactionprocessingtypes_data`

**Description:** Extract qb-transactionprocessingtypes from org to CSV. Output in datasets/sfdmu/extractions/qb-transactionprocessingtypes/<timestamp>. Runs post-process by default; re-import-ready CSVs in <timestamp>/processed/. Use run_post_process false to skip.

**Class:** `tasks.rlm_sfdmu.ExtractSFDMUData`

**Options:**

- `pathtoexportjson`: `datasets/sfdmu/qb/en-US/qb-transactionprocessingtypes`

---

### `extract_scratch_data`

**Description:** Extract scratch data (Account, Contact, BillingAccount) from org to CSV. Output in datasets/sfdmu/extractions/scratch-data/<timestamp>. Runs post-process by default; re-import-ready CSVs in <timestamp>/processed/. Use run_post_process false to skip.

**Class:** `tasks.rlm_sfdmu.ExtractSFDMUData`

**Options:**

- `pathtoexportjson`: `datasets/sfdmu/scratch_data`
- `extractions_base_dir`: `datasets/sfdmu/extractions`

---

### `validate_source_keys`

**Description:** Pre-extraction guard: validate (and optionally populate) a plan's source-org externalId key fields (StockKeepingUnit, *.Code, *.UnitCode, ...) so extraction produces unambiguous composite keys. Report-only by default; pass populate=true to fill null single-field keys with unique derived values. Set pathtoexportjson to the plan dir.

**Class:** `tasks.rlm_validate_keys.ValidateSourceDataKeys`

**Options:**

- `pathtoexportjson`: `datasets/sfdmu/qb/en-US/qb-pcm`

---

## Data Management - Idempotency

*31 task(s)*

### `test_mfg_aaf_idempotency`

**Description:** Idempotency test for mfg-aaf (the account forecast). Needs mfg-pcm loaded and the deploy_post_manufacturing_aaf_* tasks. Runs the load of insert_mfg_aaf_data twice. The second load must recognise the facts of the first and keep every record's Id and quarter. On an org without the forecast, last_orders_quarter picks the first load's quarter.

**Class:** `tasks.rlm_aaf_load.TestAAFIdempotency`

**Options:**

- `pathtoexportjson`: `datasets/sfdmu/mfg/en-US/mfg-aaf`

---

### `test_mfg_billing_idempotency`

**Description:** Idempotency test for mfg-billing (needs mfg-tax loaded). Loads twice from source, asserts no new records. The loads set the filtered ledger rules Inactive, qb's included: run activate_ledger_rule_filters afterwards (run_mfg_idempotency_tests does).

**Class:** `tasks.rlm_sfdmu.TestSFDMUIdempotency`

**Options:**

- `pathtoexportjson`: `datasets/sfdmu/mfg/en-US/mfg-billing`
- `use_extraction_roundtrip`: `False`

---

### `test_mfg_dro_idempotency`

**Description:** Idempotency test for mfg-dro (AssignedTo resolved from target org, as insert_mfg_dro_data does). Needs mfg-pcm loaded and deploy_post_manufacturing_flows. Loads twice from source, asserts no new records.

**Class:** `tasks.rlm_sfdmu.TestSFDMUIdempotency`

**Options:**

- `pathtoexportjson`: `datasets/sfdmu/mfg/en-US/mfg-dro`
- `use_extraction_roundtrip`: `False`
- `dynamic_assigned_to_user`: `True`

---

### `test_mfg_guidedselling_products_idempotency`

**Description:** Idempotency test for mfg-guidedselling-products (Product2 guided selling field updates). Needs mfg-pcm loaded, deploy_post_manufacturing_guidedselling, and a user with RLM_MFG_Guided_Selling. The plan only updates products, so no load can add one: the test fails when a load is refused or a row is rejected.

**Class:** `tasks.rlm_sfdmu.TestSFDMUIdempotency`

**Options:**

- `pathtoexportjson`: `datasets/sfdmu/mfg/en-US/mfg-guidedselling-products`
- `use_extraction_roundtrip`: `False`

---

### `test_mfg_pcm_idempotency`

**Description:** Idempotency test for mfg-pcm (manufacturing product catalog). Loads twice from source, asserts no new records.

**Class:** `tasks.rlm_sfdmu.TestSFDMUIdempotency`

**Options:**

- `pathtoexportjson`: `datasets/sfdmu/mfg/en-US/mfg-pcm`
- `ignore_row_errors_for`: `{'ProrationPolicy': 'duplicate value found'}`
- `use_extraction_roundtrip`: `False`

---

### `test_mfg_pricing_idempotency`

**Description:** Idempotency test for mfg-pricing (needs mfg-pcm loaded). Loads twice from source, asserts no new records.

**Class:** `tasks.rlm_sfdmu.TestSFDMUIdempotency`

**Options:**

- `pathtoexportjson`: `datasets/sfdmu/mfg/en-US/mfg-pricing`
- `use_extraction_roundtrip`: `False`

---

### `test_mfg_rebates_idempotency`

**Description:** Idempotency test for mfg-rebates. Run insert_mfg_rebates_data first: this test does not make that task's checks before the load (the calculation job, two accounts or programs of one name). Loads twice from source, asserts no new records.

**Class:** `tasks.rlm_sfdmu.TestSFDMUIdempotency`

**Options:**

- `pathtoexportjson`: `datasets/sfdmu/mfg/en-US/mfg-rebates`
- `use_extraction_roundtrip`: `False`

---

### `test_mfg_tax_idempotency`

**Description:** Idempotency test for mfg-tax (needs mfg-pcm loaded and the tax engine from create_tax_engine). Loads twice from source, asserts no new records.

**Class:** `tasks.rlm_sfdmu.TestSFDMUIdempotency`

**Options:**

- `pathtoexportjson`: `datasets/sfdmu/mfg/en-US/mfg-tax`
- `use_extraction_roundtrip`: `False`

---

### `test_q3_billing_idempotency`

**Description:** Idempotency test for q3-billing (the q3 product billing-policy mapping; needs qb-billing loaded and the Billing feature enabled).

**Class:** `tasks.rlm_sfdmu.TestSFDMUIdempotency`

**Options:**

- `pathtoexportjson`: `datasets/sfdmu/q3/en-US/q3-billing`
- `use_extraction_roundtrip`: `False`

---

### `test_q3_dro_idempotency`

**Description:** Idempotency test for q3-dro (the q3 products' decomposition settings). Requires the DRO feature enabled on the target org.

**Class:** `tasks.rlm_sfdmu.TestSFDMUIdempotency`

**Options:**

- `pathtoexportjson`: `datasets/sfdmu/q3/en-US/q3-dro`
- `use_extraction_roundtrip`: `False`

---

### `test_q3_pcm_idempotency`

**Description:** Idempotency test for q3-pcm (product catalog). Loads twice from source, asserts no new records.

**Class:** `tasks.rlm_sfdmu.TestSFDMUIdempotency`

**Options:**

- `pathtoexportjson`: `datasets/sfdmu/q3/en-US/q3-pcm`
- `ignore_row_errors_for`: `{'ProrationPolicy': 'duplicate value found'}`
- `use_extraction_roundtrip`: `False`

---

### `test_q3_pricing_idempotency`

**Description:** Idempotency test for q3-pricing (load twice from source, assert no new records).

**Class:** `tasks.rlm_sfdmu.TestSFDMUIdempotency`

**Options:**

- `pathtoexportjson`: `datasets/sfdmu/q3/en-US/q3-pricing`
- `use_extraction_roundtrip`: `False`

---

### `test_q3_rates_idempotency`

**Description:** Idempotency test for q3-rates (load twice from source, assert no new records).

**Class:** `tasks.rlm_sfdmu.TestSFDMUIdempotency`

**Options:**

- `pathtoexportjson`: `datasets/sfdmu/q3/en-US/q3-rates`
- `use_extraction_roundtrip`: `False`

---

### `test_q3_rating_entitlements_idempotency`

**Description:** Idempotency test for q3-rating-entitlements (needs q3-rating loaded). Uses extraction roundtrip (extract -> post-process -> load from processed dir); each load resolves resource Ids on the org first. Persists extraction output to datasets/sfdmu/extractions/q3-rating-entitlements/<timestamp>.

**Class:** `tasks.rlm_sfdmu.TestSFDMUIdempotency`

**Options:**

- `pathtoexportjson`: `datasets/sfdmu/q3/en-US/q3-rating-entitlements`
- `use_extraction_roundtrip`: `True`
- `persist_extraction_output`: `True`

---

### `test_q3_rating_idempotency`

**Description:** Idempotency test for q3-rating (load twice from source, assert no new records).

**Class:** `tasks.rlm_sfdmu.TestSFDMUIdempotency`

**Options:**

- `pathtoexportjson`: `datasets/sfdmu/q3/en-US/q3-rating`
- `use_extraction_roundtrip`: `False`

---

### `test_q3_tax_idempotency`

**Description:** Idempotency test for q3-tax (the q3 product tax-policy mapping; needs qb-tax loaded).

**Class:** `tasks.rlm_sfdmu.TestSFDMUIdempotency`

**Options:**

- `pathtoexportjson`: `datasets/sfdmu/q3/en-US/q3-tax`
- `use_extraction_roundtrip`: `False`

---

### `test_qb_approvals_idempotency`

**Description:** Idempotency test for qb-approvals (ApprovalAlertContentDef).

**Class:** `tasks.rlm_sfdmu.TestSFDMUIdempotency`

**Options:**

- `pathtoexportjson`: `datasets/sfdmu/qb/en-US/qb-approvals`
- `use_extraction_roundtrip`: `False`

---

### `test_qb_billing_idempotency`

**Description:** Idempotency test for qb-billing. Runs the 4-pass plan twice from source CSVs and asserts no record count increase. Extraction roundtrip is not used — Passes 2 to 4 filter on Status = 'Draft' so extracted CSVs would be empty after activation, breaking re-import. The loads set the filtered ledger rules Inactive: run activate_ledger_rule_filters afterwards.

**Class:** `tasks.rlm_sfdmu.TestSFDMUIdempotency`

**Options:**

- `pathtoexportjson`: `datasets/sfdmu/qb/en-US/qb-billing`
- `use_extraction_roundtrip`: `False`

---

### `test_qb_clm_idempotency`

**Description:** Idempotency test for qb-clm.

**Class:** `tasks.rlm_sfdmu.TestSFDMUIdempotency`

**Options:**

- `pathtoexportjson`: `datasets/sfdmu/qb/en-US/qb-clm`
- `use_extraction_roundtrip`: `False`

---

### `test_qb_dro_idempotency`

**Description:** Idempotency test for qb-dro (AssignedTo resolved from target org, as insert_qb_dro_data does).

**Class:** `tasks.rlm_sfdmu.TestSFDMUIdempotency`

**Options:**

- `pathtoexportjson`: `datasets/sfdmu/qb/en-US/qb-dro`
- `use_extraction_roundtrip`: `False`
- `dynamic_assigned_to_user`: `True`

---

### `test_qb_guidedselling_products_idempotency`

**Description:** Idempotency test for qb-guidedselling-products (Product2 guided selling field updates).

**Class:** `tasks.rlm_sfdmu.TestSFDMUIdempotency`

**Options:**

- `pathtoexportjson`: `datasets/sfdmu/qb/en-US/qb-guidedselling-products`
- `use_extraction_roundtrip`: `False`

---

### `test_qb_pcm_idempotency`

**Description:** Idempotency test for qb-pcm (product catalog). Uses extraction roundtrip by default (extract -> post-process -> load) and writes to datasets/sfdmu/extractions/qb-pcm/<timestamp>.

**Class:** `tasks.rlm_sfdmu.TestSFDMUIdempotency`

**Options:**

- `pathtoexportjson`: `datasets/sfdmu/qb/en-US/qb-pcm`
- `ignore_row_errors_for`: `{'ProrationPolicy': 'duplicate value found'}`
- `use_extraction_roundtrip`: `True`
- `persist_extraction_output`: `True`

---

### `test_qb_price_revision_idempotency`

**Description:** Idempotency test for qb-price-revision.

**Class:** `tasks.rlm_sfdmu.TestSFDMUIdempotency`

**Options:**

- `pathtoexportjson`: `datasets/sfdmu/qb/en-US/qb-price-revision`
- `use_extraction_roundtrip`: `False`

---

### `test_qb_pricing_idempotency`

**Description:** Idempotency test for qb-pricing (load twice from source, assert no new records).

**Class:** `tasks.rlm_sfdmu.TestSFDMUIdempotency`

**Options:**

- `pathtoexportjson`: `datasets/sfdmu/qb/en-US/qb-pricing`
- `use_extraction_roundtrip`: `False`

---

### `test_qb_prm_idempotency`

**Description:** Idempotency test for qb-prm (partner relationship management).

**Class:** `tasks.rlm_sfdmu.TestSFDMUIdempotency`

**Options:**

- `pathtoexportjson`: `datasets/sfdmu/qb/en-US/qb-prm`
- `use_extraction_roundtrip`: `False`

---

### `test_qb_prm_pricing_idempotency`

**Description:** Idempotency test for qb-prm-pricing (PRM pricing overlay).

**Class:** `tasks.rlm_sfdmu.TestSFDMUIdempotency`

**Options:**

- `pathtoexportjson`: `datasets/sfdmu/qb/en-US/qb-prm-pricing`
- `use_extraction_roundtrip`: `False`

---

### `test_qb_rates_idempotency`

**Description:** Idempotency test for qb-rates. Runs the plan twice from source CSVs and asserts no record count increase. NOTE: extraction roundtrip is not supported for qb-rates because SFDMU v5 cannot properly extract 2-hop traversal fields in RABT composite keys (RateCardEntry.RateCard.Name extracts as #N/A), breaking FK resolution on re-import.

**Class:** `tasks.rlm_sfdmu.TestSFDMUIdempotency`

**Options:**

- `pathtoexportjson`: `datasets/sfdmu/qb/en-US/qb-rates`
- `use_extraction_roundtrip`: `False`

---

### `test_qb_rating_entitlements_idempotency`

**Description:** Idempotency test for qb-rating-entitlements (needs qb-rating loaded). Uses extraction roundtrip (extract -> post-process -> load from processed dir); each load resolves resource Ids on the org first. Persists extraction output to datasets/sfdmu/extractions/qb-rating-entitlements/<timestamp>.

**Class:** `tasks.rlm_sfdmu.TestSFDMUIdempotency`

**Options:**

- `pathtoexportjson`: `datasets/sfdmu/qb/en-US/qb-rating-entitlements`
- `use_extraction_roundtrip`: `True`
- `persist_extraction_output`: `True`

---

### `test_qb_rating_idempotency`

**Description:** Idempotency test for qb-rating. Uses extraction roundtrip (extract -> post-process -> load from processed dir) to validate that extracted CSVs can be re-imported without adding records. Persists extraction output to datasets/sfdmu/extractions/qb-rating/<timestamp>.

**Class:** `tasks.rlm_sfdmu.TestSFDMUIdempotency`

**Options:**

- `pathtoexportjson`: `datasets/sfdmu/qb/en-US/qb-rating`
- `use_extraction_roundtrip`: `True`
- `persist_extraction_output`: `True`

---

### `test_qb_tax_idempotency`

**Description:** Idempotency test for qb-tax (tax policies and treatments).

**Class:** `tasks.rlm_sfdmu.TestSFDMUIdempotency`

**Options:**

- `pathtoexportjson`: `datasets/sfdmu/qb/en-US/qb-tax`
- `use_extraction_roundtrip`: `False`

---

### `test_qb_transactionprocessingtypes_idempotency`

**Description:** Idempotency test for qb-transactionprocessingtypes.

**Class:** `tasks.rlm_sfdmu.TestSFDMUIdempotency`

**Options:**

- `pathtoexportjson`: `datasets/sfdmu/qb/en-US/qb-transactionprocessingtypes`
- `use_extraction_roundtrip`: `False`

---

## E2E Testing

*5 task(s)*

### `robot_e2e`

**Description:** Run the full Quote-to-Order UI test (headless Chrome). Validates the complete sales workflow: Reset Account → Create Opportunity → Create Quote → Browse Catalogs → Add Products → Configure Bundle Line → Create Order → Activate Order → Verify Assets → Verify Renewal Opportunity Includes Product. A second test runs Generate Renewal Quote on that renewal Opportunity (tag renewal) and checks the quote renews the product; a third runs the flow contract-first (tag contract) and checks the renewal Opportunity's ContractId. Requires a provisioned org with qb, utils, ux and sample_data on (run prepare_rlm_org first).

**Class:** `tasks.rlm_robot_e2e.RunE2ETests`

**Options:**

- `suite`: `robot/rlm-base/tests/e2e/quote_to_order.robot`
- `outputdir`: `robot/rlm-base/results`

---

### `robot_e2e_debug`

**Description:** Run the full Quote-to-Order UI test in headed Chrome with CDP debugging on port 9222. Same flow as robot_e2e but visible browser for development and debugging. Connect via chrome://inspect. Use -o pause_for_recording true to add pause points for DOM inspection.

**Class:** `tasks.rlm_robot_e2e.RunE2ETests`

**Options:**

- `suite`: `robot/rlm-base/tests/e2e/quote_to_order.robot`
- `outputdir`: `robot/rlm-base/results`
- `headed`: `True`

---

### `robot_order_from_quote`

**Description:** Add products via Browse Catalogs, create and activate an Order, and verify Assets (UI automation, headed Chrome). Part 2 of the modular Quote-to-Order flow. If no QUOTE_ID is provided, creates a fresh Quote automatically.

**Class:** `tasks.rlm_robot_e2e.RunE2ETests`

**Options:**

- `suite`: `robot/rlm-base/tests/e2e/order_from_quote.robot`
- `outputdir`: `robot/rlm-base/results`
- `headed`: `True`

---

### `robot_reset_account`

**Description:** Reset the test Account via the RLM_Reset_Account QuickAction (UI automation). Clears transactional data (Opportunities, Quotes, Orders, Assets) so E2E tests can re-run from a clean state. Runs in headed Chrome.

**Class:** `tasks.rlm_robot_e2e.RunE2ETests`

**Options:**

- `suite`: `robot/rlm-base/tests/e2e/reset_account.robot`
- `outputdir`: `robot/rlm-base/results`
- `headed`: `True`

---

### `robot_setup_quote`

**Description:** Reset Account and create an Opportunity + Quote (UI automation, headed Chrome). Part 1 of the modular Quote-to-Order flow. Can be run standalone to prepare a Quote for other tests.

**Class:** `tasks.rlm_robot_e2e.RunE2ETests`

**Options:**

- `suite`: `robot/rlm-base/tests/e2e/setup_quote.robot`
- `outputdir`: `robot/rlm-base/results`
- `headed`: `True`

---

## Revenue Lifecycle Management

*246 task(s)*

### `activate_agents`

**Description:** Activate the latest BotVersion for each RLM agent by running `sf agent activate`. Discovers agents from unpackaged/post_agents/aiAuthoringBundles minus EXCLUDED_BUNDLES (tasks/rlm_agents_common.py) — the same filtered set as publish_agents, so it never activates a bundle that was not published. BotVersion.Status is not DML-writable, so activation must go through the platform-supported CLI wrapper around the Connect REST endpoint.

**Class:** `tasks.rlm_activate_agents.ActivateAgents`

---

### `activate_and_deploy_expression_sets`

**Description:** Activate and Deploy Expression Sets, then read back each deployed version: fail (version_check: fail, the default) or warn (version_check: warn) when it is missing, under a different VersionNumber than deployed, inactive, or not the version that executes (highest Rank among active versions in their date window; earliest created among null Ranks). With the approvals flag on, it adds the approval steps (overlay_file) to RLM_DefaultPricingProcedure before sending it, and also reads back that version's stored steps; apply_context_approvals must have run first. It also reads the Product Discovery settings once, and prints one warning when prepare_promotions_default ran on the org and this deploy took its pricing step out

**Class:** `tasks.rlm_deploy_expression_sets.DeployExpressionSets`

**Options:**

- `path`: `force-app/main/default/expressionSetDefinition`
- `version_check`: `fail`
- `overlay_file`: `datasets/expression_set_overlays/approval_flags.json`
- `apply_overlay`: `$project_config.project__custom__approvals`
- `transforms`: `[{'transform': 'find_replace', 'options': {'patterns': [{'xpath': '//ExpressionSetDefinition/versions/status[text()="...`

---

### `activate_billing_records`

**Description:** Activate Billing Records

**Class:** `cumulusci.tasks.apex.anon.AnonymousApexTask`

**Options:**

- `path`: `scripts/apex/activateBillingRecords.apex`

---

### `activate_decision_tables`

**Description:** Activate selected Decision Tables via API

**Class:** `tasks.rlm_manage_decision_tables.ManageDecisionTables`

**Options:**

- `operation`: `activate`
- `developer_names`: `['RLM_ProductCategoryQualification', 'RLM_ProductQualification', 'RLM_CostBookEntries']`

---

### `activate_default_payment_term`

**Description:** Activate Default Payment Term

**Class:** `cumulusci.tasks.apex.anon.AnonymousApexTask`

**Options:**

- `path`: `scripts/apex/activateDefaultPaymentTerm.apex`

---

### `activate_docgen_templates`

**Description:** Activate the latest version of each RLM_ OmniStudio DocumentTemplate. DocumentTemplates always deploy as inactive; this script finds the highest version per template name and sets IsActive = true.

**Class:** `cumulusci.tasks.apex.anon.AnonymousApexTask`

**Options:**

- `path`: `scripts/apex/activateDocgenTemplates.apex`

---

### `activate_expression_sets`

**Description:** Activate expression set versions via Tooling API

**Class:** `tasks.rlm_manage_expression_sets.ManageExpressionSets`

**Options:**

- `operation`: `activate_versions`
- `metadata_path`: `force-app/main/default/expressionSetDefinition`

---

### `activate_ledger_rule_filters`

**Description:** Give the six filtered ledger rules of the billing plan (qb-billing or mfg-billing) their filter rows and set them Active, so subscriptions credit 2200, recurring services 2210 and other services 4200 instead of 4100. Run it after every load of either plan: the load sets these rules Inactive, and until this runs their lines post to 4100. It adds only missing rows, deletes nothing, and sets three superseded rules Inactive where lines would post twice or to the wrong account, naming each. After writing it reads the rules back and fails if the org does not hold what it intended. A rule that is missing, or has another priority or other filter rows, is reported and left alone, and the run still succeeds; with -o param1 strict the run fails, names those rules and is undone as a whole. prepare_billing passes strict unless refresh is on. Safe to run again. Changes nothing when RLM_Ledger_Class__c is not in the org: it fails, or with param1 check only warns. Pass -o param1 check to report and write nothing, or -o param1 check,strict to also fail when a rule is not ready.

**Class:** `tasks.rlm_ledger_rules.ActivateLedgerRuleFilters`

**Options:**

- `path`: `scripts/apex/activateLedgerRuleFilters.apex`

---

### `activate_mfg_docgen_templates`

**Description:** Activate the latest version of the two manufacturing DocumentTemplates (RLM_MFG_Sales_Proposal_Document, RLM_MFG_Price_Contract). Fails when either is missing. activate_docgen_templates matches both names too, but passes when one is missing

**Class:** `cumulusci.tasks.apex.anon.AnonymousApexTask`

**Options:**

- `path`: `scripts/apex/activateMfgDocgenTemplates.apex`

---

### `activate_price_adjustment_schedules`

**Description:** Activate Price Adjustment Schedules

**Class:** `cumulusci.tasks.apex.anon.AnonymousApexTask`

**Options:**

- `path`: `scripts/apex/activatePriceAdjustmentSchedules.apex`

---

### `activate_prm_expression_sets`

**Description:** Activate PRM pricing expression set versions via Tooling API

**Class:** `tasks.rlm_manage_expression_sets.ManageExpressionSets`

**Options:**

- `operation`: `activate_versions`
- `metadata_path`: `unpackaged/post_prm_pricing/expressionSetDefinition`

---

### `activate_procedure_plan_expression_sets`

**Description:** Activate Procedure Plan expression set versions (RLM_Price_Distribution_Procedure; RLM_DefaultPricingProcedure is activated by the main activate_expression_sets task)

**Class:** `tasks.rlm_manage_expression_sets.ManageExpressionSets`

**Options:**

- `operation`: `activate_versions`
- `version_full_names`: `RLM_Price_Distribution_Procedure_V1`

---

### `activate_procedure_plan_version`

**Description:** Activate the ProcedurePlanDefinitionVersion after sections and options have been inserted

**Class:** `tasks.rlm_create_procedure_plan_def.ActivateProcedurePlanVersion`

**Options:**

- `developerName`: `RLM_Quote_Pricing_Procedure_Plan`

---

### `activate_rates`

**Description:** Activate Draft RateCardEntry records (Status → Active). Uses REST Composite API instead of Apex DML — Apex path raises UNKNOWN_EXCEPTION in Release 262 (platform regression in SOAP Execute Anonymous for RateCardEntry).

**Class:** `tasks.rlm_activate_rates.ActivateRateCardEntries`

---

### `activate_rating_records`

**Description:** Set the rating records Active in the order the platform needs: unit-of-measure classes, usage resources, then product usage resources and grants. A token product usage resource that the platform refuses stops the run, with or without strict. The run goes on past any other product usage resource or grant that is refused, and logs the error. When one is still Draft at the end, the run logs how many and succeeds; with -o param1 strict it fails and is undone as a whole. It counts every Draft one in the org. prepare_rating passes strict unless refresh is on. Safe to run again.

**Class:** `tasks.rlm_apex_file.FileBasedAnonymousApexTask`

**Options:**

- `path`: `scripts/apex/activateRatingRecords.apex`

---

### `activate_tax_records`

**Description:** Activate Tax Records

**Class:** `cumulusci.tasks.apex.anon.AnonymousApexTask`

**Options:**

- `path`: `scripts/apex/activateTaxRecords.apex`

---

### `add_promotion_execution_step`

**Description:** ON DEMAND, in no default flow: add the Promotion Execution step to the org's default pricing procedure, after the bundle-based adjustments, naming the library RLM_SalesTransactionPromotions. PRICING IS OFFLINE for a few minutes while the procedure is saved. Does not save it when the step is there and right, and the procedure is active and was saved after the library was made: it then only reads the Revenue Settings page, where it selects and saves nothing, though the sign-in may set a new password for a scratch org's user. Refuses while enableGlobalPromotionsForRevenueCloud is off: prices would keep a discount that nobody can see. The shipped procedure never has this step, so a rebuild takes it out of that one: run prepare_promotions_default again. On an org that priced with its own procedure, a rebuild leaves that procedure and its step alone, and configure_revenue_settings keeps it selected, with a warning. With the tso flag on it logs one warning, because a template source must not carry the step. Refuses, before the procedure is switched off, an org without the complete library and, when it saves, a library or a procedure that is not on RLM_SalesTransactionContext (not measured on an org). A procedure that already holds the current steps is not checked against the library or the flow's context: nothing is saved, so a rerun of the task or the flow leaves an org's own working procedure alone. One read of the library, at the start of the run, decides, and a library replaced during the run is not seen. Any refusal while the change is worked out from the read after the switch-off and before the PATCH (a missing placement anchor and the local check of the merged definition included) sends no change: the task activates the procedure again, unchanged, before it fails, when it was active before the run. When a write of that recovery, or the read after it, fails (a switch-off, the restore of a procedure plan, the activation, or the read of the procedure's health), the message says the state of the procedure and of its procedure plans is not confirmed: check both. It names the activate_expression_set.py command, to run only if the procedure was active before the run and reads inactive, and the runbook's check of the procedure plans. Works on the default pricing procedure the Revenue Settings page selects, or on RLM_DefaultPricingProcedure when none is (read in a browser, see check_default_pricing_procedure). Step 3 of prepare_promotions_default.

**Class:** `tasks.rlm_promotions_setup.ManagePromotionExecutionStep`

**Options:**

- `operation`: `add`

---

### `apply_approval_flags_overlay`

**Description:** Apply the approval-flags overlay to RLM_DefaultPricingProcedure: every reprice resets each quote or order line to level 0 / blank, then bands the line Discount into Manager (15-<25), Director (25-<35) or VP (35-<100) and writes RLM_Approval_Level_Calc__c and RLM_Approval__c. For an org that is already built: in prepare_rlm_org, activate_and_deploy_expression_sets adds the same overlay.

**Class:** `tasks.rlm_expression_set_connect.ApplyExpressionSetOverlay`

**Options:**

- `overlay_file`: `datasets/expression_set_overlays/approval_flags.json`
- `dry_run`: `False`
- `verify`: `True`
- `skip_validation`: `False`
- `normalize_html_entities`: `True`
- `preserve_labels`: `True`
- `activate_after_apply`: `True`
- `cascade_deactivate_procedure_plan`: `True`
- `max_wait_seconds`: `45`
- `poll_interval_seconds`: `3`

---

### `apply_context_approvals`

**Description:** Adds the line approval flag attributes (RLM_Approval_Level_Calc__c and RLM_Approval__c) to RLM_SalesTransactionContext with QuoteLineItem mappings and matching OrderItem mappings in OrderEntitiesMapping, using an additive Context Service plan, so the approval-flags overlay on RLM_DefaultPricingProcedure can write them when pricing Quotes or Orders (Orders are priced by getRenewableAssetsSummary in the renewal flow).

**Class:** `tasks.rlm_context_service.ManageContextDefinition`

**Options:**

- `developer_name`: `RLM_SalesTransactionContext`
- `plan_file`: `datasets/context_plans/Approvals/manifest.json`
- `translate_plan`: `True`
- `deactivate_before`: `False`
- `activate`: `True`
- `verify`: `True`

---

### `apply_context_billing_order`

**Description:** Adds BillingArrangement__std and BillingProfile__std Order field mappings to the RLM_BillingContext context definition (OrderEntitiesMapping / BillingTransaction node). Maps to Order.RLM_Billing_Arrangement__c and Order.RLM_Billing_Profile__c. SavedPaymentMethod__std is excluded due to inherited mapping conflicts.

**Class:** `tasks.rlm_context_service.ManageContextDefinition`

**Options:**

- `plan_file`: `datasets/context_plans/Billing/manifest.json`
- `translate_plan`: `True`
- `deactivate_before`: `False`
- `activate`: `True`
- `verify`: `True`

---

### `apply_context_constraint_engine_node_status`

**Description:** Apply ConstraintEngineNodeStatus mappings to Sales Transaction context

**Class:** `tasks.rlm_context_service.ManageContextDefinition`

**Options:**

- `developer_name`: `RLM_SalesTransactionContext`
- `plan_file`: `datasets/context_plans/ConstraintEngineNodeStatus/manifest.json`
- `translate_plan`: `True`
- `deactivate_before`: `False`
- `activate`: `True`
- `verify`: `True`

---

### `apply_context_contract_pricing`

**Description:** Adds the RLM_Contract_Applied_Unit_Price__c attribute and tag to RLM_SalesTransactionContext with a QuoteLineItem mapping, using an additive Context Service plan, so RLM_DefaultPricingProcedure can remember the contract price it copied into Sales Price and replace it when the contract price changes or no longer applies. Runs in extend_context_definitions because the procedure references the tag and is first deployed by prepare_expression_sets.

**Class:** `tasks.rlm_context_service.ManageContextDefinition`

**Options:**

- `developer_name`: `RLM_SalesTransactionContext`
- `plan_file`: `datasets/context_plans/ContractPricing/manifest.json`
- `translate_plan`: `True`
- `deactivate_before`: `False`
- `activate`: `True`
- `verify`: `True`

---

### `apply_context_docgen`

**Description:** Creates and configures the RLM_QuoteDocGenContext context definition for Context Service document templates. Defines Quote node (AccountName, BillingStreet/City/State/PostalCode, SalesRep, QuoteNumber, CreatedDate, ExpirationDate, GrandTotal) and Line child node (ProductName, Quantity, ListPrice, Discount, NetUnitPrice, NetTotalPrice) mapped via QuoteDocGenMapping to Quote and QuoteLineItem SObjects.

**Class:** `tasks.rlm_context_service.ManageContextDefinition`

**Options:**

- `plan_file`: `datasets/context_plans/DocGen/manifest.json`
- `translate_plan`: `True`
- `deactivate_before`: `False`
- `activate`: `True`
- `verify`: `True`

---

### `apply_context_mfg`

**Description:** Adds the manufacturing attributes and mappings (covered asset, sales agreement, engine status and contract fields) to RLM_SalesTransactionContext, using an additive Context Service plan. Run it after the build user holds RLM_MFG_scratch (prepare_manufacturing step 4): a field that user cannot see is not bound.

**Class:** `tasks.rlm_context_service.ManageContextDefinition`

**Options:**

- `developer_name`: `RLM_SalesTransactionContext`
- `plan_file`: `datasets/context_plans/mfg/manifest.json`
- `translate_plan`: `True`
- `deactivate_before`: `False`
- `activate`: `True`
- `verify`: `True`

---

### `apply_context_prm_pricing`

**Description:** Adds PRM pricing context attributes and Quote/QuoteLineItem mappings to RLM_SalesTransactionContext (PartnerAccount, distributor account, and partner/distributor pricing fields) using an additive Context Service plan.

**Class:** `tasks.rlm_context_service.ManageContextDefinition`

**Options:**

- `developer_name`: `RLM_SalesTransactionContext`
- `plan_file`: `datasets/context_plans/PrmPricing/manifest.json`
- `translate_plan`: `True`
- `deactivate_before`: `False`
- `activate`: `True`
- `verify`: `True`

---

### `apply_context_promotions`

**Description:** ON DEMAND (run by the prepare_promotions flow only). Adds the CartLine selling model attribute with the productSellingModel tag to ExtendedCartEligiblePromotion, the extended promotions context definition, so the promotions rule library can map productSellingModel. The Global Promotions Management template GetRewardsBasedOnSellingModel needs that mapping to compile a promotion rule.

**Class:** `tasks.rlm_context_service.ManageContextDefinition`

**Options:**

- `developer_name`: `ExtendedCartEligiblePromotion`
- `plan_file`: `datasets/context_plans/Promotions/manifest.json`
- `translate_plan`: `True`
- `deactivate_before`: `False`
- `activate`: `True`
- `verify`: `True`

---

### `apply_expression_set_overlay`

**Description:** Apply a declarative overlay (add/remove/update/reorder steps and variables) to an expression set via BRE Connect API with deactivate/modify/reactivate lifecycle.

**Class:** `tasks.rlm_expression_set_connect.ApplyExpressionSetOverlay`

**Options:**

- `overlay_file`: `None`
- `dry_run`: `False`
- `verify`: `True`
- `skip_validation`: `False`
- `normalize_html_entities`: `True`
- `preserve_labels`: `True`
- `activate_after_apply`: `True`
- `cascade_deactivate_procedure_plan`: `True`
- `max_wait_seconds`: `45`
- `poll_interval_seconds`: `3`

---

### `apply_procedure_plan_overlay`

**Description:** Apply a Procedure Plan overlay from JSON with resolved IDs and a guarded deactivate/apply/verify sequence that leaves the plan version as active or inactive as it found it.

**Class:** `tasks.rlm_apply_procedure_plan_overlay.ApplyProcedurePlanOverlay`

**Options:**

- `overlay_file`: `datasets/procedure_plan_overlays/prm_pricing.json`
- `developerName`: `RLM_Quote_Pricing_Procedure_Plan`
- `verify`: `True`
- `activate_after_apply`: `False`

---

### `assign_approver_group_members`

**Description:** Make the running user (and, with -o param1, each comma-separated username) a member of the Advanced Approvals groups Manager, Director and VP. RLM_Quote_Smart_Approval assigns its steps to those groups, which ship with no members, so on a training org the approvals in partner workshop Lab 3 wait on empty groups. Idempotent; removes nobody. An unknown username stops the run before anything is inserted. Run by prepare_partner_workshop. param1 is passed base64-encoded, so any text in it reaches the script intact. See scripts/apex/assignApproverGroupMembers.apex.

**Class:** `tasks.rlm_apex_file.Base64ParamApexTask`

**Options:**

- `path`: `scripts/apex/assignApproverGroupMembers.apex`

---

### `assign_org_access`

**Description:** Assign one set of config/access_catalog.yml (-o access_set <name>: permission set licenses, permission sets or permission set groups) to the running user, or to the active users with -o user_alias, by what the org has. A name the catalog lists as when_available is skipped, and logged, when the org lacks it or the license it is or needs has no free seat; any other name the org lacks fails the task before anything is assigned. What the user already holds is left alone, each insert is read back, and an assignment the org refuses fails the task unless -o tolerant true, which logs it as a warning.

**Class:** `tasks.rlm_access_assign.AssignOrgAccess`

---

### `assign_permission_set_groups_tolerant`

**Description:** Assign Permission Set Groups with tolerance for permission warnings

**Class:** `tasks.rlm_assign_permission_set_groups.AssignPermissionSetGroupsTolerant`

---

### `assign_permission_sets_if_present`

**Description:** assign_permission_sets, except that a name with no PermissionSet on the org is logged as one warning and left out. Each name is assigned by its Id: ns__Name is that namespace's set (force__HeadlessToolkitManage is the platform's), a bare name the un-namespaced set only; a set of that Name in any other namespace is never assigned. Any other assignment failure (a refusal, no licence seat) fails the task, as does a missing result or an assignment the read-back does not find.

**Class:** `tasks.rlm_mcp.AssignPermissionSetsIfPresent`

---

### `assign_personas_sales_rep_psg`

**Description:** Assign RLM_Sales_Representative PSG to the sales-rep-user persona using tolerant assignment.

**Class:** `tasks.rlm_assign_permission_set_groups.AssignPermissionSetGroupsTolerant`

**Options:**

- `api_names`: `['RLM_Sales_Representative']`
- `user_alias`: `salesrep`

---

### `check_decision_table_freshness`

**Description:** Report every decision table's freshness verdict headlessly — the same comparison the Decision Table Manager component shows, without a browser. A table is Stale when any object it reads changed at or after its last sync, full or incremental, whichever is later — the tie counts as stale, because nothing establishes which came first — including objects it only pulls columns from. An object a source criterion reads on a related record is held to the last full sync, because an incremental does not apply that change. A table whose last full sync predates the org reads Stale: it was never built here. "Not comparable" means the check refused to guess (usually an unreproducible source criterion, or sharing that can hide rows from the running user), which is a refusal, not a failure. Pass -o param1 strict to FAIL on any stale table — off by default, because a build that loads data after its refresh step will legitimately show stale tables. Pass -o param1 json (or "strict,json") to also print the dependency map — per table, every object it reads and its verdict — as one DECISION_TABLE_MAP_JSON line. An unknown mode fails the run rather than being ignored. Requires post_build_support deployed.

**Class:** `tasks.rlm_apex_file.FileBasedAnonymousApexTask`

**Options:**

- `path`: `scripts/apex/checkDecisionTableFreshness.apex`

---

### `check_default_pricing_procedure`

**Description:** ON DEMAND, in no default flow: read the org's default pricing procedure from the Revenue Settings page, in a browser because no metadata names it, and log the procedure the setup works on: that one, or the shipped one (RLM_DefaultPricingProcedure) when none is selected. Stops when the label names no pricing procedure or more than one, or when the step is not in the procedure yet and it has no step Applybundlebasedadjustments for the step to follow, or does not resolve a name that step reads or writes (no variable of its version and no step parameter or condition in it was found to use the name): a failed save would leave it inactive. It also stops when the library RLM_SalesTransactionPromotions is on another context definition than RLM_SalesTransactionContext, which the flow makes it on, or when the step is to be saved into a procedure that is not on RLM_SalesTransactionContext. A procedure that already holds the current steps (in and right, active, saved after the library was made) needs no save, so it is not checked against the library or the flow's context and is left alone (not measured on an org). Selects and saves nothing on the page; on a scratch org whose user must set a new password, the sign-in sets one first, as in every browser step here. First step of prepare_promotions (not with the tso flag on) and of prepare_promotions_default. The setup tasks and remove_promotion_execution_step ask the same first.

**Class:** `tasks.rlm_promotions_setup.CheckDefaultPricingProcedure`

---

### `check_flag_rules`

**Description:** Check the feature flags in project.custom against config/flag_rules.yml and stop if they contradict each other. Prints each broken rule; warnings do not stop it. Set project.custom.flag_rules_allow, or the allow option, to a comma-separated list of rule ids to go on anyway. Makes no org call. Run without an org: cci task run check_flag_rules

**Class:** `tasks.rlm_check_flag_rules.CheckFlagRules`

---

### `check_search_index_readiness`

**Description:** Report whether the Product Catalog (PCM) search index was built in this org and completed. Reads the index build logs from the Connect API: Ready only when a build completed after Organization.CreatedDate, so a spun org showing the template's build reads "Not built in this org". Judged by the logs, not the index's lastBuildStatus, which can still say IN_PROGRESS after a build completed. Changes nothing. Pass -o strict true to fail unless Ready.

**Class:** `tasks.rlm_rebuild_search_index.CheckSearchIndexReadiness`

---

### `cleanup_settings_for_dev`

**Description:** Clean up settings files before deployment (removes fields unsupported in the target org)

**Class:** `tasks.rlm_cleanup_settings.CleanupSettingsForDev`

**Options:**

- `path`: `unpackaged/pre`
- `remove_for_scratch`: `True`

---

### `configure_core_pricing_recipe_table_mappings`

**Description:** Ensure core PricingRecipeTableMapping rows exist for NGPDefaultRecipe (RLM_CostBookEntries as a ListPrice table). Uses Tooling API for idempotent create/update without metadata deploy.

**Class:** `tasks.rlm_configure_pricing_recipe_table_mappings.ConfigurePricingRecipeTableMappings`

**Options:**

- `operation`: `ensure`
- `input_file`: `datasets/tooling/PricingRecipeTableMappings/core_ngp_default.json`
- `api_version`: `None`
- `dry_run`: `False`
- `skip_missing_tables`: `False`

---

### `configure_core_pricing_setup`

**Description:** Configure Salesforce Pricing Setup (CorePricingSetup) page: set the default Pricing Procedure (Robot test). Must run after the Pricing Procedure expression set is deployed and activated.

**Class:** `tasks.rlm_configure_core_pricing_setup.ConfigureCorePricingSetup`

**Options:**

- `suite`: `robot/rlm-base/tests/setup/configure_core_pricing_setup.robot`
- `outputdir`: `robot/rlm-base/results`
- `pricing_procedure`: `RLM Revenue Management Default Pricing Procedure`

---

### `configure_mcp_servers`

**Description:** Activate the hosted Revenue Cloud MCP servers in the task's list (McpServerAccess; the GA Salesforce MCP Server rows only with -o salesforce_mcp_server True, as configure_salesforce_mcp_server runs it) and build the custom RLMSalesTransactions server — McpServerDefinition plus two McpServerToolDefinition tools and their McpServerToolApiDefinition bindings — via the Tooling API. McpServerDefinition metadata can carry tools and bindings inline (measured for API_CATALOG, CLASSIC and CONNECT); the Tooling writes are a repo choice, while McpServerAccess is Tooling-only. Idempotent; every write checks first, and each access row is read back after the writes (missing, duplicated or inactive fails). Use -o operation list to report the org's surface without changing it, -o dry_run True to preview, and -o platform_servers True to also activate sobject-all and headless-360 (off by default: sobject-all grants read/write across every object; headless-360 is the Beta server that retires 2027-03-08). The custom server follows the mcp_custom_server flag unless -o custom_server is passed. A hosted server the org is not offered is reported as NOT OFFERED and skipped; the others still configure.

**Class:** `tasks.rlm_mcp.ConfigureMcpServers`

**Options:**

- `operation`: `ensure`

---

### `configure_pricing_recipe_table_mappings`

**Description:** Ensure PRM PricingRecipeTableMapping rows exist for NGPDefaultRecipe: RLM_Channel_Program_Level_Partner as PriceAdjustmentMatrix, plus idempotent coverage for the shared RLM_CostBookEntries ListPrice mapping. Uses Tooling API for create/update without metadata deploy.

**Class:** `tasks.rlm_configure_pricing_recipe_table_mappings.ConfigurePricingRecipeTableMappings`

**Options:**

- `operation`: `ensure`
- `input_file`: `datasets/tooling/PricingRecipeTableMappings/prm_ngp_default.json`
- `api_version`: `None`
- `dry_run`: `False`
- `skip_missing_tables`: `False`

---

### `configure_product_discovery_settings`

**Description:** Set the Default Catalog in Product Discovery Settings to 'QuantumBit Software' by a settings deploy, and turn on any optional toggle whose option is true (all off by default; Robot test, run only for a toggle). default_catalog names another one; prepare_pricing_discovery passes 'Badger Equipment' for the manufacturing data. Run it after the data that holds the catalog.

**Class:** `tasks.rlm_configure_product_discovery_settings.ConfigureProductDiscoverySettings`

**Options:**

- `suite`: `robot/rlm-base/tests/setup/configure_product_discovery_settings.robot`
- `outputdir`: `robot/rlm-base/results`
- `default_catalog`: `QuantumBit Software`

---

### `configure_revenue_settings`

**Description:** Configure Revenue Settings page defaults: Pricing Procedure, Usage Rating, Instant Pricing toggle, Create Orders from Quote flow, and optionally Create Contracts from Quote and Manage Assets flows (Robot test). Must run after all data/metadata is deployed and before decision table refresh. The pricing_procedure option must name a SalesTransactionContext-based procedure; the task refuses any other before changing the setting. Without the option, a pricing procedure the page already selects that is not the shipped one is kept, with a warning (read in a browser first); with none selected the task checks the shipped one's context and then tries to select it, and the page refuses that save while Promotions for Transactions is on and the shipped procedure has no Promotion Execution step.

**Class:** `tasks.rlm_configure_revenue_settings.ConfigureRevenueSettings`

**Options:**

- `suite`: `robot/rlm-base/tests/setup/configure_revenue_settings.robot`
- `outputdir`: `robot/rlm-base/results`
- `usage_rating_procedure`: `RLM Default Rating Discovery Procedure`
- `create_orders_flow`: `RLM_CreateOrdersFromQuote`

---

### `configure_salesforce_mcp_server`

**Description:** Activate only the Salesforce MCP Server access rows (McpServerAccess via the Tooling API): platform_headless, platform_sobject_reads and industries_pricing_ngp. No Revenue Cloud, platform or custom server is touched. A row the org is not offered is reported as NOT OFFERED and skipped. metadata_experts and salesforce_api_context are never activated. -o operation list also checks the servers configure_mcp_servers manages. In a flow with the tso flag on, ensure is refused, whatever options the flow passes; list and dry run still run. Run by hand outside a flow, it ensures the rows whatever the tso flag. It is configure_mcp_servers bound to -o salesforce_mcp_server True: a false value is refused.

**Class:** `tasks.rlm_mcp.ConfigureSalesforceMcpServer`

**Options:**

- `operation`: `ensure`
- `salesforce_mcp_server`: `True`

---

### `configure_search_index`

**Description:** Configure PCM search index fields via Connect API from a declarative JSON config (datasets/search_index/). Supports Standard, Custom, and attribute field types. Additive — merges with existing index configuration, auto-resolves types and IDs from metadata.

**Class:** `tasks.rlm_configure_search_index.ConfigureSearchIndex`

---

### `create_approval_email_templates`

**Description:** Create Lightning Email Templates for RLM Approval notifications from the dataset CSV. Reads EmailTemplate.csv from datasets/sfdmu/qb/en-US/qb-approvals/ and creates active SFX-type (Lightning) EmailTemplate records in the target org. Idempotent: a template that already exists keeps its content, and is only set active and on the CSV's entity if either differs. Required before insert_qb_approvals_data, which loads the approval alerts and links each to its template. EmailTemplatePage FlexiPages cannot be deployed via Metadata API (platform restriction).

**Class:** `tasks.rlm_create_approval_email_templates.CreateApprovalEmailTemplates`

---

### `create_billing_portal`

**Description:** Create Self-Service Billing Portal community (Experience Cloud site).

**Class:** `cumulusci.tasks.salesforce.CreateCommunity`

**Options:**

- `name`: `Billing Portal`
- `description`: `RLM Self-Service Billing Portal`
- `template`: `Self-Service Billing Portal`
- `url_path_prefix`: `billing`
- `skip_existing`: `True`

---

### `create_billing_portal_sample_user`

**Description:** Create one sample Self-Service Billing Portal user: a Customer Community Plus user (alias billport) for the bill-to contact of Sample Standalone Policyholder's default billing account, which seed_billing_arrangement_sample creates. Stops without changing anything when the bill-to contact is not on that account or another user owns it; otherwise gives the running user (the owner) the CEO role when it has none (a Customer Community Plus user needs the owner to have one). Idempotent: skips when the contact already has a user. prepare_billing_portal then assigns the BillingAdvancedExpCloudUserPsl license and the BillingExperienceCloudUser permission set to it.

**Class:** `cumulusci.tasks.apex.anon.AnonymousApexTask`

**Options:**

- `path`: `scripts/apex/createBillingPortalSampleUser.apex`

---

### `create_default_invoice_email_template`

**Description:** Create the "Default Invoice Email Template" (Lightning HTML template on Invoice, org public folder) that Billing Settings creates only from the Setup UI toggle, never from a Metadata API deploy. Same name, labels and merge fields as the platform's; skips when an Invoice template with that name or developer name exists (it uses the developer name RLM_Default_Invoice_Email_Template if a non-Invoice template holds the usual one, matches either, and stops with an error if non-Invoice templates hold both). deploy_billing_email_template_settings then selects it.

**Class:** `tasks.rlm_apex_file.FileBasedAnonymousApexTask`

**Options:**

- `path`: `scripts/apex/createDefaultInvoiceEmailTemplate.apex`

---

### `create_docgen_library`

**Description:** Create the Docgen Document Template Library and give runtime users read-only access to its template files: a read-only library permission (RLM DocGen Template Viewer) and a public group (RLM_DocGen_Template_Users, seeded with All Internal Users while it has no members) added as a library member. Without the membership only the build admin can read the templates, and every other user's document generation fails (todo 435). Idempotent; rerun it on an org built before todo 435. Members also need the Access Libraries user permission (ContentWorkspaces) to read the files (measured for DefaultInvoiceTemplate; other files inferred), which this task does not grant: Standard User and the RLM persona profiles have it, Minimum Access does not (todo 292).

**Class:** `cumulusci.tasks.apex.anon.AnonymousApexTask`

**Options:**

- `path`: `scripts/apex/createDocgenTemplateLibrary.apex`

---

### `create_dro_rule_library`

**Description:** Create DRO Rule Library

**Class:** `cumulusci.tasks.apex.anon.AnonymousApexTask`

**Options:**

- `path`: `scripts/apex/createDRORuleLibrary.apex`

---

### `create_invoice_schedulers`

**Description:** Create inactive sample invoice schedulers (catch-up, target day of month, billing period count, Generate Invoice Documents) via the Connect API from qb-billing InvoiceSchedulers.json; skips names that exist (standard DML cannot create these objects)

**Class:** `tasks.rlm_billing.CreateInvoiceSchedulers`

---

### `create_personas_sales_rep_user`

**Description:** Create the Sales Rep persona user from config/users/sales-rep-def.json with the RLM Sales Representative profile. On scratch orgs uses `sf org create user`, which registers the sf auth alias 'sales-rep-user' (usable as `--target-org sales-rep-user`). On non-scratch orgs (production, developer edition, sandbox) inserts a User sObject via REST and sets a password via the REST User password resource (never logged; supply via the 'password' option or RLM_PERSONA_USER_PASSWORD env var to use a known value) — no sf auth alias is created in that case. Idempotent: skips creation when a matching user already exists. Appends a unique username suffix to avoid conflicts.

**Class:** `tasks.rlm_create_persona_user.CreatePersonaUser`

**Options:**

- `definition_file`: `config/users/sales-rep-def.json`
- `alias`: `sales-rep-user`
- `set_unique_username`: `True`

---

### `create_procedure_plan_definition`

**Description:** Create Procedure Plan Definition via Connect API (idempotent)

**Class:** `tasks.rlm_create_procedure_plan_def.CreateProcedurePlanDefinition`

**Options:**

- `description`: `Procedure Plan Definition for Quote Pricing`
- `developerName`: `RLM_Quote_Pricing_Procedure_Plan`
- `name`: `RLM_Quote_Pricing_Procedure_Plan`
- `primaryObject`: `Quote`
- `processType`: `Default`
- `subType`: `RevenueCloud`
- `versionActive`: `False`
- `context_definition_label`: `RLM_SalesTransactionContext`
- `versionReadContextMapping`: `QuoteEntitiesMapping`
- `versionSaveContextMapping`: `QuoteEntitiesMapping`
- `versionEffectiveFrom`: `2026-01-01T00:00:00.000Z`
- `versionDeveloperName`: `RLM_Quote_Pricing_Procedure_Plan`
- `versionRank`: `1`
- `versionEffectiveTo`: `None`

---

### `create_promotions_rule_library`

**Description:** ON DEMAND, in no default flow: create the promotions rule library (UsageType GlobalPromotionsForRLM, name GlobalPromotionsManagement, on ExtendedCartEligiblePromotion) with its tag mappings and an Active version, or reuse an existing library of that usage type that already has an Active version with the required mappings. Never edits or deletes an Active library; finishes only a Draft one it left behind. Fails loudly and verifies by query that a complete library exists afterwards. Python, not Apex: tag mappings exist only on the Connect API. manage_promotions uses this library when a definition names it with ruleLibraryName, with quote_id when the Promotion Execution step names it, or without quote_id on an org with no default library; the org's default library is the one that create_promotions_transaction_library makes, and this task never counts that one.

**Class:** `tasks.rlm_promotions.CreatePromotionsRuleLibrary`

---

### `create_promotions_transaction_library`

**Description:** ON DEMAND, in no default flow: create the promotions rule library RLM_SalesTransactionPromotions on RLM_SalesTransactionContext, with its eleven tag mappings and an Active version, or reuse it. The product configurator and the pricing step need a library on this context. A library this run creates gets its Line Rewards evaluation group set to FirstEligiblePromotion, read back (one line promotion per line, not all stacked); a reused library's strategy is not changed. Refuses, before it writes any promotions setup, an org whose default pricing procedure cannot be set up (read in a browser, see check_default_pricing_procedure), whose default promotions library or Promotion Execution step is another one, and an org where enableGlobalPromotionsForRevenueCloud is off. Step 2 of prepare_promotions_default.

**Class:** `tasks.rlm_promotions_setup.CreatePromotionsTransactionLibrary`

---

### `create_rule_library`

**Description:** Create Rule Library

**Class:** `cumulusci.tasks.apex.anon.AnonymousApexTask`

**Options:**

- `path`: `scripts/apex/createRuleLibrary.apex`

---

### `create_sequence_policies`

**Description:** Create SequencePolicy and SeqPolicySelectionCondition records via the Connect API from the SequencePolicies.json of qb-billing, or of the plan plan_dir names; skips policy names that exist

**Class:** `tasks.rlm_billing.CreateSequencePolicies`

---

### `create_tax_engine`

**Description:** Create Tax Engine

**Class:** `cumulusci.tasks.apex.anon.AnonymousApexTask`

**Options:**

- `path`: `scripts/apex/createTaxEngine.apex`

---

### `create_test_rebate_journal`

**Description:** Test data, in no flow: add one rebate journal (10 units, 1,000 USD, dated now) for the member of the sample program Global Incentive Program. Each run adds a journal. Needs insert_mfg_rebates_data, loaded with the calculation job on the org. It does not start the calculation job; unpackaged/post_manufacturing_rebates/README.md has that command.

**Class:** `tasks.rlm_apex_file.FileBasedAnonymousApexTask`

**Options:**

- `path`: `scripts/apex/createTestRebateJournal.apex`

---

### `deactivate_agents`

**Description:** Deactivate the active BotVersion for each agent under unpackaged/post_agents/aiAuthoringBundles via `sf agent deactivate`. Like publish_agents/activate_agents, it skips EXCLUDED_BUNDLES (tasks/rlm_agents_common.py), so an excluded agent that an earlier build published stays active (todo 538). Supports idempotent re-runs — the platform rejects updates to an active agent version. Agents that are already inactive, or not yet deployed, are tolerated (no-op).

**Class:** `tasks.rlm_deactivate_agents.DeactivateAgents`

---

### `deactivate_changed_decision_tables`

**Description:** Check-only deploy the repo's decision tables that are Active in the org and deactivate only those the platform refuses to edit in place (structural changes), then deploy those tables itself, which reactivates them (on failure it tries to reactivate them and fails, naming any left Inactive)

**Class:** `tasks.rlm_deactivate_changed_decision_tables.DeactivateChangedDecisionTables`

**Options:**

- `path`: `unpackaged/pre/5_decisiontables`

---

### `deactivate_changed_post_prm_pricing_decision_tables`

**Description:** deactivate_changed_decision_tables for unpackaged/post_prm_pricing/decisionTables (run before deploy_post_prm_pricing_decision_tables)

**Class:** `tasks.rlm_deactivate_changed_decision_tables.DeactivateChangedDecisionTables`

**Options:**

- `path`: `unpackaged/post_prm_pricing/decisionTables`

---

### `deactivate_collections_case_matrix`

**Description:** Disable the DetermineCaseReasonAndRelatedAttributes decision-matrix version before (re)deploying the DecisionMatrixDefinition. A metadata deploy can't migrate a matrix version while an active (enabled) version with that name exists, so a second prepare_collections run fails without this. No-op on a first run (matrix not deployed yet). seed_collections_case_matrix re-enables it afterward. Run before deploy_post_collections. See scripts/apex/deactivateCollectionsCaseMatrix.apex.

**Class:** `cumulusci.tasks.apex.anon.AnonymousApexTask`

**Options:**

- `path`: `scripts/apex/deactivateCollectionsCaseMatrix.apex`

---

### `deactivate_decision_tables`

**Description:** Deactivate Decision Tables (required before updating active decision tables)

**Class:** `cumulusci.tasks.apex.anon.AnonymousApexTask`

**Options:**

- `path`: `scripts/apex/deactivateDecisionTables.apex`

---

### `deactivate_expression_sets`

**Description:** Deactivate expression set versions via Tooling API

**Class:** `tasks.rlm_manage_expression_sets.ManageExpressionSets`

**Options:**

- `operation`: `deactivate_versions`
- `metadata_path`: `force-app/main/default/expressionSetDefinition`

---

### `deactivate_prm_expression_sets`

**Description:** Deactivate PRM pricing expression set versions via Tooling API

**Class:** `tasks.rlm_manage_expression_sets.ManageExpressionSets`

**Options:**

- `operation`: `deactivate_versions`
- `metadata_path`: `unpackaged/post_prm_pricing/expressionSetDefinition`

---

### `delete_expression_set`

**Description:** Delete an expression set via BRE Connect API, or just a single old version (version_api_name) via the sObject API. Destructive — requires confirm:true.

**Class:** `tasks.rlm_expression_set_connect.DeleteExpressionSet`

**Options:**

- `expression_set_api_name`: `None`
- `version_api_name`: `None`
- `confirm`: `False`
- `dry_run`: `False`
- `max_wait_seconds`: `45`
- `poll_interval_seconds`: `3`

---

### `deploy_agent_access`

**Description:** Deploy the two Revenue Cloud agent access permission sets from unpackaged/post_agent_access (RLM_AgentAccess with RevAgenticApiAccess, RLM_AgentAccessAdmin with RevAgenticApiAdminAccess). No platform permission set grants either permission. Does not depend on any agent being published.

**Class:** `cumulusci.tasks.salesforce.Deploy`

**Options:**

- `path`: `unpackaged/post_agent_access`

---

### `deploy_agent_classes`

**Description:** Deploy Apex invocable services from unpackaged/post_agents/classes used by Product Configuration agent flows.

**Class:** `cumulusci.tasks.salesforce.Deploy`

**Options:**

- `path`: `unpackaged/post_agents/classes`

---

### `deploy_agent_flows`

**Description:** Deploy custom flows from unpackaged/post_agents/flows that back agent subagent topics. Must run before deploy_agents so the flows exist when authoring bundles are published.

**Class:** `cumulusci.tasks.salesforce.Deploy`

**Options:**

- `path`: `unpackaged/post_agents/flows`

---

### `deploy_agent_permission_sets`

**Description:** Deploy the Agentforce agent permission sets from unpackaged/post_agents/permissionsets. Must run after publish_agents — each permission set's agentAccesses compiles to a botDefinition reference, and the Bot only exists once the authoring bundle is published.

**Class:** `cumulusci.tasks.salesforce.Deploy`

**Options:**

- `path`: `unpackaged/post_agents/permissionsets`

---

### `deploy_agents`

**Description:** Deploy Agentforce Agent authoring bundles from unpackaged/post_agents/aiAuthoringBundles. Permission sets deploy separately (deploy_agent_permission_sets) after publish, because their agentAccesses reference a Bot that does not exist until publish_agents compiles the bundle.

**Class:** `cumulusci.tasks.salesforce.Deploy`

**Options:**

- `path`: `unpackaged/post_agents/aiAuthoringBundles`

---

### `deploy_agents_settings`

**Description:** Deploy Agentforce Agent Settings (EinsteinCopilot, EinsteinGpt, AgentPlatform). Required before deploying agent bots/planners.

**Class:** `cumulusci.tasks.salesforce.Deploy`

**Options:**

- `path`: `unpackaged/post_agents/settings`

---

### `deploy_billing_email_template_settings`

**Description:** Select the Default Invoice Email Template (created by create_default_invoice_email_template) as Billing Settings' default email template (defaultEmailTemplate)

**Class:** `cumulusci.tasks.salesforce.Deploy`

**Options:**

- `path`: `unpackaged/post_billing_email_template_settings`
- `transforms`: `[{'transform': 'find_replace', 'options': {'patterns': [{'xpath': '//BillingSettings/defaultEmailTemplate[text()="__D...`

---

### `deploy_billing_id_settings`

**Description:** Deploy Billing Settings with org-specific record IDs (resolved via XPath transform queries at deploy time)

**Class:** `cumulusci.tasks.salesforce.Deploy`

**Options:**

- `path`: `unpackaged/post_billing_id_settings`
- `transforms`: `[{'transform': 'find_replace', 'options': {'patterns': [{'xpath': '//BillingSettings/defaultBillingTreatment[text()="...`

---

### `deploy_billing_template_id_settings`

**Description:** NOT USED IN FLOW — retained for manual use. Deploy Billing Settings with the invoice template IDs resolved from the org: defaultEmailTemplate, defaultInvPreviewTemplate and defaultInvoiceDocTemplate. Billing defaults the preview and document templates itself; prepare_billing selects the email template with deploy_billing_email_template_settings.

**Class:** `cumulusci.tasks.salesforce.Deploy`

**Options:**

- `path`: `unpackaged/post_billing_template_id_settings`
- `transforms`: `[{'transform': 'find_replace', 'options': {'patterns': [{'xpath': '//BillingSettings/defaultEmailTemplate[text()="__D...`

---

### `deploy_billing_template_settings`

**Description:** Re-enable Invoice Email/PDF toggles to trigger auto-creation of the default invoice preview and document templates (cycle step 3); the email template is created by create_default_invoice_email_template

**Class:** `cumulusci.tasks.salesforce.Deploy`

**Options:**

- `path`: `unpackaged/post_billing_template_settings`

---

### `deploy_collections_case_flow`

**Description:** Deploy the RLM_Create_Case_for_Collection flow from unpackaged/post_collections_case_flow. This flow invokes the DetermineCaseReasonAndRelatedAttributes decision matrix as an action, which only exists once the matrix has an active version. The matrix is activated by seed_collections_case_matrix (Apex-seeded rows, not metadata), so this flow must deploy AFTER that seed — otherwise the deploy fails with "We can't find the DetermineCaseReasonAndRelatedAttributes action." Kept separate from deploy_post_collections for exactly this ordering reason.

**Class:** `cumulusci.tasks.salesforce.Deploy`

**Options:**

- `path`: `unpackaged/post_collections_case_flow`

---

### `deploy_expression_sets`

**Description:** Deploy Expression Sets

**Class:** `cumulusci.tasks.salesforce.Deploy`

**Options:**

- `path`: `force-app/main/default/expressionSetDefinition`
- `transforms`: `[{'transform': 'find_replace', 'options': {'patterns': [{'xpath': '//ExpressionSetDefinition/versions/variables/value...`

---

### `deploy_full`

**Description:** Deploy all metadata

**Class:** `cumulusci.tasks.salesforce.Deploy`

**Options:**

- `path`: `force-app/main/default`
- `transforms`: `[{'transform': 'find_replace', 'options': {'patterns': [{'xpath': '//ExpressionSetDefinition/versions/variables/value...`

---

### `deploy_org_settings`

**Description:** Deploy Org Settings

**Class:** `cumulusci.tasks.salesforce.Deploy`

**Options:**

- `path`: `force-app/main/default/settings`

---

### `deploy_post_analytics_settings`

**Description:** Turn on Data Pipelines (sonicEnabled in unpackaged/post_analytics_settings). Without it the org refuses the usage summary jobs.

**Class:** `cumulusci.tasks.salesforce.Deploy`

**Options:**

- `path`: `unpackaged/post_analytics_settings`

---

### `deploy_post_asset_lifecycle_actions`

**Description:** Deploy the asset lifecycle quick actions (flag asset_lifecycle_actions): Amend Assets on Opportunity (Initiate Amendment with the opportunity), Add Filtered Assets on Quote (root lifecycle assets with quantity, not already on the quote, added with Initiate Amendment), Amend, Renew and Cancel quick actions on the Asset record page (root assets only), and Asset.RLM_Renewal_Quantity__c, which an async after-save Quote flow applies to a renewal quote's lines once it is priced. Needs post_utils (Amend Assets and the Asset-record actions use its quote redirect component).

**Class:** `cumulusci.tasks.salesforce.Deploy`

**Options:**

- `path`: `unpackaged/post_asset_lifecycle_actions`

---

### `deploy_post_badger`

**Description:** Deploy the Badger brand (unpackaged/post_badger): the theme and its branding set, the logos, and the setting that makes the theme active. Not for an org that has the QuantumBit bundle (deploy_quantumbit) or the placeholder logos (deploy_post_brand_placeholders): a content asset deployed again under the same name keeps its first image.

**Class:** `cumulusci.tasks.salesforce.Deploy`

**Options:**

- `path`: `unpackaged/post_badger`

---

### `deploy_post_billing_portal`

**Description:** Deploy Billing Portal site metadata (experiences, themes, etc.) from unpackaged/post_billing_portal. Run when billing_portal_deploy is true after create_billing_portal. The deploy package gets the Billing Portal Network's own sender address from the org in place of the repo's placeholder; no repo file is written.

**Class:** `tasks.rlm_community.DeployNetworkMetadata`

**Options:**

- `path`: `unpackaged/post_billing_portal`
- `network_name`: `Billing Portal`
- `placeholder_email`: `billing-portal-sender@example.com`

---

### `deploy_post_billing_ui`

**Description:** Deploy Billing UI metadata from unpackaged/post_billing_ui: the rlm* LWC components for the billing console (billing schedule group, invoice, collections, dispute and payments views), their Apex controllers, helper classes and tests, 1 flow (RLM_Generate_Statement_of_Account), 2 Order custom fields (RLM_Billing_Arrangement__c, RLM_Billing_Profile__c), 2 InvoiceLine custom fields (RLM_Charge_Type__c formula, RLM_Attributes__c rich text), 3 quick actions (Account.RLM_Create_Billing_Schedule_Group, Account.RLM_Generate_Account_Statement, Invoice.RLM_Payment_Link), the RLM_InvoiceCardLogo static resource, the RLM_BillingUI permission set (field access, read on the objects the Billing UI controllers query, Apex class access, RunFlow), the RLM_BillingUIAssetAttributes permission set (CoreCPQUser, for the asset attribute query), and the Collections Dashboard: its app page (RLM_Collections_Dashboard), its tab and the RLM_CollectionsDashboard permission set (the tab, the dashboard controller and the reads it needs beyond the Collections and Recovery Specialist set, for collections users). The other flexipages and the Billing Console app for billing_ui are not in this bundle; assemble_and_deploy_ux (prepare_ux flow) deploys them from templates/ (billing_ui feature flag), and adds the dashboard tab to the Billing - Collections console when collections is on too.

**Class:** `cumulusci.tasks.salesforce.Deploy`

**Options:**

- `path`: `unpackaged/post_billing_ui`

---

### `deploy_post_brand_placeholders`

**Description:** Deploy plain grey images under the two names pages and apps use for a brand's logos (unpackaged/post_brand_placeholders), for a build with no brand. Never run it on an org that has or will get a brand: a content asset deployed again under the same name keeps its first image.

**Class:** `cumulusci.tasks.salesforce.Deploy`

**Options:**

- `path`: `unpackaged/post_brand_placeholders`

---

### `deploy_post_build_support`

**Description:** Deploy what the build itself uses, on every build: the RLM_Build_Info__mdt type that stamp_git_commit writes, RLM_DecisionTableManagerController, which wait_for_org_readiness and check_decision_table_freshness read, and the RLM_Refresh_Decision_Tables_Bulk flow it starts.

**Class:** `cumulusci.tasks.salesforce.Deploy`

**Options:**

- `path`: `unpackaged/post_build_support`

---

### `deploy_post_collections`

**Description:** Deploy Collections metadata from unpackaged/post_collections (classes, decisionMatrixDefinition, flows, omniUiCard, permissionsets, queues, quickActions, standardValueSets, timelineObjectDefinitions). Flexipages, applications and list views for collections are not in this bundle; assemble_and_deploy_ux (prepare_ux flow) deploys them from templates/ (collections feature flag). The RLM_Create_Case_for_Collection flow is NOT here — it lives in unpackaged/post_collections_case_flow and is deployed by deploy_collections_case_flow AFTER seed_collections_case_matrix activates the decision matrix it invokes.

**Class:** `cumulusci.tasks.salesforce.Deploy`

**Options:**

- `path`: `unpackaged/post_collections`

---

### `deploy_post_guidedselling`

**Description:** Deploy the shared part of guided selling (unpackaged/post_guidedselling): the integration script that saves the answers, the setting, and three product fields with their permission set. The scripts a seller picks are in deploy_post_qb_guidedselling and deploy_post_manufacturing_guidedselling.

**Class:** `cumulusci.tasks.salesforce.Deploy`

**Options:**

- `path`: `unpackaged/post_guidedselling`

---

### `deploy_post_guidedselling_access`

**Description:** Deploy what gives sellers access to guided selling (unpackaged/post_guidedselling_access): a public group, two sharing rules and a permission set. Run it once the org has a guided selling script (deploy_post_qb_guidedselling or deploy_post_manufacturing_guidedselling), then run grant_guided_selling_access for each seller.

**Class:** `cumulusci.tasks.salesforce.Deploy`

**Options:**

- `path`: `unpackaged/post_guidedselling_access`

---

### `deploy_post_integrations`

**Description:** Deploy the mock integrations the tax and DRO data and Contracts AI use (unpackaged/post_integrations): external and named credentials, the DRO integration provider definitions and the DRO_Integrations permission set. The SalesforceContractsExtCredentials AwsAccountId is a placeholder in the repo: the deploy sets it from the aws_account_id option or the RLM_AWS_ACCOUNT_ID environment variable (12 digits), and leaves the parameter out when neither is set. Repo files are never modified (the value goes into the deploy zip).

**Class:** `tasks.rlm_external_credentials.DeployWithAwsAccountId`

**Options:**

- `path`: `unpackaged/post_integrations`

---

### `deploy_post_large_stx`

**Description:** Deploy Large Sales Transaction metadata

**Class:** `cumulusci.tasks.salesforce.Deploy`

**Options:**

- `path`: `unpackaged/post_large_stx`

---

### `deploy_post_large_stx_settings`

**Description:** Turn on Large Transaction Processing and the other large-deal Revenue Settings before deploy_post_large_stx; its Apex needs the setting on to compile

**Class:** `cumulusci.tasks.salesforce.Deploy`

**Options:**

- `path`: `unpackaged/post_large_stx_settings`

---

### `deploy_post_manufacturing_aaf_dim_source`

**Description:** Deploy the forecast dimension source RLM_MFG_Category (unpackaged/post_manufacturing_aaf/dim_source) after deploy_post_manufacturing_aaf_fields and before the forecast set that names it

**Class:** `cumulusci.tasks.salesforce.Deploy`

**Options:**

- `path`: `unpackaged/post_manufacturing_aaf/dim_source`

---

### `deploy_post_manufacturing_aaf_fields`

**Description:** Deploy the three custom fields on Advanced Account Forecast Fact and the label of the forecast partner object (unpackaged/post_manufacturing_aaf/fields). Needs Advanced Account Forecasting on, which deploy_post_manufacturing_settings does

**Class:** `cumulusci.tasks.salesforce.Deploy`

**Options:**

- `path`: `unpackaged/post_manufacturing_aaf/fields`

---

### `deploy_post_manufacturing_aaf_forecast_set`

**Description:** Deploy the active forecast set RLM_MFG_CategoryForecastSet (unpackaged/post_manufacturing_aaf/forecast_set) after deploy_post_manufacturing_aaf_dim_source

**Class:** `cumulusci.tasks.salesforce.Deploy`

**Options:**

- `path`: `unpackaged/post_manufacturing_aaf/forecast_set`

---

### `deploy_post_manufacturing_aaf_permissions`

**Description:** Deploy the permission set RLM_MFG_AAF (unpackaged/post_manufacturing_aaf/permissions) after deploy_post_manufacturing_aaf_fields. Assign it before loading the forecast data

**Class:** `cumulusci.tasks.salesforce.Deploy`

**Options:**

- `path`: `unpackaged/post_manufacturing_aaf/permissions`

---

### `deploy_post_manufacturing_core`

**Description:** Deploy the manufacturing fields, Apex, Sales Agreement setting, permission set (RLM_MFG_RCA) and permission set group (RLM_MFG_scratch) from unpackaged/post_manufacturing_core

**Class:** `cumulusci.tasks.salesforce.Deploy`

**Options:**

- `path`: `unpackaged/post_manufacturing_core`

---

### `deploy_post_manufacturing_docgen`

**Description:** Deploy the manufacturing document templates and the price contract's data mappers (unpackaged/post_manufacturing_docgen) after deploy_post_docgen, whose data mappers the proposal uses. The templates arrive in Draft; run activate_mfg_docgen_templates after it

**Class:** `cumulusci.tasks.salesforce.Deploy`

**Options:**

- `path`: `unpackaged/post_manufacturing_docgen`

---

### `deploy_post_manufacturing_flows`

**Description:** Deploy the manufacturing flows and quick actions (unpackaged/post_manufacturing/flows_and_actions) after deploy_post_manufacturing_core, whose Apex and fields they use. The deploying user must already hold the permission set group RLM_MFG_scratch, or the org refuses the two flows that write Sales Agreements

**Class:** `cumulusci.tasks.salesforce.Deploy`

**Options:**

- `path`: `unpackaged/post_manufacturing/flows_and_actions`

---

### `deploy_post_manufacturing_guidedselling`

**Description:** Deploy the manufacturing guided selling questions, scripts, product fields and permission set (unpackaged/post_manufacturing_guidedselling). Run after deploy_post_guidedselling: both scripts embed the integration script that it deploys.

**Class:** `cumulusci.tasks.salesforce.Deploy`

**Options:**

- `path`: `unpackaged/post_manufacturing_guidedselling`

---

### `deploy_post_manufacturing_rebates`

**Description:** Deploy the rebate field mappings, then the rebate calculation job (unpackaged/post_manufacturing_rebates). Leaves a job that is on the org as it is, with a warning when it differs from the file or is Inactive. To replace it, run this task with -o replace_when_different true: that deactivates an Active job for a moment, and if it fails or is interrupted, puts the org's own back and says what the org holds. Run after deploy_post_manufacturing_settings turns Rebates on; the running user needs RLM_MFG_scratch.

**Class:** `tasks.rlm_dpe_definition.DeployDpeBundle`

**Options:**

- `path`: `unpackaged/post_manufacturing_rebates`
- `replace_when_different`: `False`

---

### `deploy_post_manufacturing_settings`

**Description:** Turn on Manufacturing, Sales Agreements with Revenue Management, and Rebates (unpackaged/post_manufacturing_settings) before deploy_post_manufacturing_core; the Sales Agreement objects exist only once the settings are on

**Class:** `cumulusci.tasks.salesforce.Deploy`

**Options:**

- `path`: `unpackaged/post_manufacturing_settings`

---

### `deploy_post_mcp`

**Description:** Deploy the MCP client identity — the RLM_McpClient External Client Application (5 components: app, global OAuth settings, OAuth settings, and the two policy sets). Needed by the build's MCP setup, with or without the custom server; not by the GA Salesforce MCP Server (platform/headless), which authenticates a registered agent. Refused on an org created on 264.15 or later, where a new ECA cannot add the mcp_api scope. CCI logs every component failure as one [Failed] error; when the only ones are that refusal on RLM_McpClient_oauth and its global OAuth settings or OAuth policies dependents, the task logs a warning and succeeds. Any other deploy failure fails it.

**Class:** `tasks.rlm_mcp.DeployPostMcp`

**Options:**

- `path`: `unpackaged/post_mcp`

---

### `deploy_post_mcp_custom`

**Description:** Deploy what the custom RLMSalesTransactions server needs — the RLM_CloneSalesTransaction invocable (v68.0, async-capable) behind the CLASSIC-bound cloneSalesTransaction tool, and the RLM_McpSalesTransactions permission set granting access to it. Must run before configure_mcp_servers builds the custom server, which references that invocable by action path.

**Class:** `cumulusci.tasks.salesforce.Deploy`

**Options:**

- `path`: `unpackaged/post_mcp_custom`

---

### `deploy_post_mfg_images`

**Description:** Deploy the product images the manufacturing product data names (unpackaged/post_mfg_images): static resources that Product2.DisplayUrl points at. Run before insert_mfg_pcm_data.

**Class:** `cumulusci.tasks.salesforce.Deploy`

**Options:**

- `path`: `unpackaged/post_mfg_images`

---

### `deploy_post_payments_ext`

**Description:** Deploy Payments UI extensions from unpackaged/post_payments_ext: the RLM_RefundController Apex class (native ConnectApi.Payments.refund, no callout) and its test, the rlmRefundButton LWC (Issue Refund on Payment records), and the RLM_Payments permission set (Apex class access). Kept in a separate dir from unpackaged/post_payments so it can deploy without re-deploying the immutable Payments_Webhook CustomSite. The Payment record page that hosts the button deploys via assemble_and_deploy_ux (payments flag).

**Class:** `cumulusci.tasks.salesforce.Deploy`

**Options:**

- `path`: `unpackaged/post_payments_ext`

---

### `deploy_post_personas`

**Description:** Deploy persona metadata (profiles, permission set groups, permission sets) and an Apex test class (RLM_BillingInvoiceDocumentsAccessTest) from unpackaged/post_personas. Before todo 292 the bundle had no Apex; a deploy that runs local tests (production) runs every local test in the org, this class included.

**Class:** `cumulusci.tasks.salesforce.Deploy`

**Options:**

- `path`: `unpackaged/post_personas`

---

### `deploy_post_prm_pricing_decision_tables`

**Description:** Deploy PRM pricing decision tables (RLM_Channel_Program_Level_Partner) from unpackaged/post_prm_pricing/decisionTables.

**Class:** `cumulusci.tasks.salesforce.Deploy`

**Options:**

- `path`: `unpackaged/post_prm_pricing/decisionTables`

---

### `deploy_post_prm_pricing_expression_sets`

**Description:** Deploy PRM pricing expression set definitions (RLM_PRM_DISTI_Pricing_Procedure) from unpackaged/post_prm_pricing/expressionSetDefinition.

**Class:** `cumulusci.tasks.salesforce.Deploy`

**Options:**

- `path`: `unpackaged/post_prm_pricing/expressionSetDefinition`
- `transforms`: `[{'transform': 'find_replace', 'options': {'patterns': [{'xpath': '//ExpressionSetDefinition/versions/variables/value...`

---

### `deploy_post_prm_pricing_flows`

**Description:** Deploy PRM pricing automation flows (RLM_Create_New_Quote, RLM_Update_Channel_Program_Member) from unpackaged/post_prm_pricing/flows.

**Class:** `cumulusci.tasks.salesforce.Deploy`

**Options:**

- `path`: `unpackaged/post_prm_pricing/flows`

---

### `deploy_post_prm_pricing_objects`

**Description:** Deploy PRM pricing custom fields (Account, Quote, QuoteLineItem, ChannelProgramLevel, ChannelProgramMember) from unpackaged/post_prm_pricing/objects.

**Class:** `cumulusci.tasks.salesforce.Deploy`

**Options:**

- `path`: `unpackaged/post_prm_pricing/objects`

---

### `deploy_post_prm_pricing_permissionsets`

**Description:** Deploy PRM pricing permission sets (RLM_PRM_Pricing, RLM_PRM_QuoteCreation) from unpackaged/post_prm_pricing/permissionsets.

**Class:** `cumulusci.tasks.salesforce.Deploy`

**Options:**

- `path`: `unpackaged/post_prm_pricing/permissionsets`

---

### `deploy_post_qb_guidedselling`

**Description:** Deploy the QuantumBit guided selling questions and scripts (unpackaged/post_qb_guidedselling). Run after deploy_post_guidedselling: both scripts embed the integration script that it deploys.

**Class:** `cumulusci.tasks.salesforce.Deploy`

**Options:**

- `path`: `unpackaged/post_qb_guidedselling`

---

### `deploy_post_qb_images`

**Description:** Deploy the product images the qb product data names (unpackaged/post_qb_images): static resources that Product2.DisplayUrl points at. Run before insert_quantumbit_pcm_data.

**Class:** `cumulusci.tasks.salesforce.Deploy`

**Options:**

- `path`: `unpackaged/post_qb_images`

---

### `deploy_post_setup_guide`

**Description:** Deploy the QuantumBit Demo Setup guide (Visualforce page).

**Class:** `cumulusci.tasks.salesforce.Deploy`

**Options:**

- `path`: `unpackaged/post_setup_guide`

---

### `deploy_post_utils`

**Description:** Deploy the optional demo and admin tools (flag utils). Run deploy_post_build_support first; the Decision Table Manager and the refresh by usage type use its controller and flow

**Class:** `cumulusci.tasks.salesforce.Deploy`

**Options:**

- `path`: `unpackaged/post_utils`

---

### `deploy_pre`

**Description:** Deploy Pre-deployment Metadata

**Class:** `cumulusci.tasks.salesforce.DeployBundles`

**Options:**

- `path`: `unpackaged/pre`

---

### `deploy_promotions_settings`

**Description:** ON DEMAND, in no default flow: turn on the Unified Promotions Revenue Settings (Unified Promotions, Global Promotions for Revenue Cloud, evaluation, Product Catalog Management) so PromotionProduct is available and the promotion create API can run. Idempotent. Step 2 of the prepare_promotions flow. WARNING: on its own this blocks the product configurator for a person, because it turns on enableGlobalPromotionsForRevenueCloud and the org has no default promotions library yet. The prepare_promotions_default flow sets one and opens it again. enableUnifiedPromotions cannot be switched off again once it is on.

**Class:** `cumulusci.tasks.salesforce.Deploy`

**Options:**

- `path`: `unpackaged/post_promotions_settings`

---

### `deploy_promotions_settings_tso`

**Description:** ON DEMAND, in no default flow: the same settings deploy for a template source, without enableGlobalPromotionsForRevenueCloud, which blocks the product configurator while the org has no default promotions library. An org where that setting is already on keeps it. enableUnifiedPromotions cannot be switched off again once it is on. Step 3 of the prepare_promotions flow, with the tso flag on.

**Class:** `cumulusci.tasks.salesforce.Deploy`

**Options:**

- `path`: `unpackaged/post_promotions_settings_tso`

---

### `deploy_quantumbit`

**Description:** Deploy QuantumBit Metadata (unpackaged/post_quantumbit): the themes, branding sets and brand images, and the QuantumBit flow and permission sets. Not for an org that has the Badger brand (deploy_post_badger) or the placeholder logos (deploy_post_brand_placeholders): a content asset deployed again under the same name keeps its first image. The credentials and DRO integration providers (deploy_post_integrations) and the qb product images (deploy_post_qb_images) deploy separately.

**Class:** `cumulusci.tasks.salesforce.Deploy`

**Options:**

- `path`: `unpackaged/post_quantumbit`

---

### `deploy_quote_est_tax_settings`

**Description:** Set estimated tax on quotes and orders (IncludeEstTaxInQuoteCPQ) to off, or on with quote_est_tax and tax; on creates the Quote and QuoteLineItem tax fields

**Class:** `tasks.rlm_deploy_with_fragments.DeployWithFragments`

**Options:**

- `path`: `unpackaged/post_quote_est_tax_settings`
- `flag`: `quote_est_tax,tax`
- `require_on`: `SELECT COUNT() FROM TaxPolicy WHERE Status = 'Active'`
- `fragments`: `[{'path': 'settings/IncludeEstTaxInQuoteCPQ.settings', 'marker': '<enableQuoteEstimatedTaxCPQ>false</enableQuoteEstim...`

---

### `deploy_scheduled_flows`

**Description:** Redeploy the Active schedule-triggered flows so the platform schedules them again. An org created from a scratch org snapshot has these flows Active but with no scheduled job (CronTrigger), so they never run. Scratch orgs only.

**Class:** `cumulusci.tasks.sfdx.SFDXOrgTask`

**Options:**

- `command`: `project deploy start --ignore-conflicts --wait 30 --source-dir force-app/main/default/flows/RLM_Auto_Renew.flow-meta....`

---

### `enable_change_data_capture`

**Description:** Select Quote and Order for Change Data Capture (264 STLE and Transaction Summary auto-refresh), adding only what's missing and warning instead of failing if the CDC allocation is used up

**Class:** `tasks.rlm_enable_change_data_capture.EnableChangeDataCapture`

---

### `enable_clm_context_service`

**Description:** Turn on Context Service for Salesforce Contracts at Setup → Contract Lifecycle Management → General Settings (Robot/Selenium; no Metadata API field). Needs Salesforce Contracts and Context Definitions on (unpackaged/pre). Required before extend_context_contracts, whose base ContractsContextDefinition__stdctx is hidden while it is off. Once on, contracts created from opportunities, quotes and orders use Context Service instead of field mapping.

**Class:** `tasks.rlm_enable_clm_context_service.EnableClmContextService`

**Options:**

- `suite`: `robot/rlm-base/tests/setup/enable_clm_context_service.robot`
- `outputdir`: `robot/rlm-base/results`

---

### `enable_constraints_settings`

**Description:** Set Default Transaction Type, Asset Context for Product Configurator, and enable Constraints Engine toggle on Revenue Settings (Robot test). Required before CML constraint data import.

**Class:** `tasks.rlm_enable_constraints_settings.EnableConstraintsSettings`

**Options:**

- `suite`: `robot/rlm-base/tests/setup/enable_constraints_settings.robot`
- `outputdir`: `robot/rlm-base/results`
- `default_transaction_type`: `Advanced Configurator`
- `asset_context`: `RLM_AssetContext`

---

### `enable_document_builder_toggle`

**Description:** Turn on Document Builder (Revenue Settings), Design Document Templates and Document Templates Export (General Settings) in a browser. Run before deploy_post_docgen when the org does not have them on via metadata. Runs the Playwright script in .venv-ui, a required part of setup (cci task run validate_setup -o auto_fix_ui true); without it, warns and, for now, runs the Robot suite. A failed Playwright run fails the task and never falls back. Pass a .robot path as suite to choose Robot.

**Class:** `tasks.rlm_enable_document_builder_toggle.EnableDocumentBuilderToggle`

**Options:**

- `suite`: `scripts/setup_ui/enable_document_builder.py`
- `outputdir`: `robot/rlm-base/results`

---

### `enable_dro_fallout_jeopardy`

**Description:** Create the DRO fallout and jeopardy decision tables (FulfillmentFalloutRules, Fulfillment_Step_Jeopardy_Rule_Decision_Table) when missing, by the same Connect call the Fallout and SLA Settings page makes. The settings metadata turns the preferences on but does not create the tables; without them a failing auto step goes Fatally Failed at once with "Fallout Rule is misconfigured: Specify valid name for Data set Link" and no retry, and manual steps get no jeopardy threshold. Waits until each table it created is Active, since the refresh skips a table that is not. Skips a table that exists (the platform call replaces an existing one), warning when that table is not Active, so a rerun changes nothing. Needs the DRO settings deployed first (deploy_pre).

**Class:** `tasks.rlm_enable_dro_fallout_jeopardy.EnableDroFalloutJeopardy`

---

### `enable_revenue_insights`

**Description:** Switch on Revenue Insights (Setup > Revenue Settings) in a browser, with the Playwright script scripts/setup_ui/enable_revenue_insights.py. That one switch only: the Data Cloud switch beside it is never clicked. Passes and changes nothing when it is already on; reads it back after a reload; fails when the switch is missing. When Playwright is not set up (no .venv-ui, or one without its package, the pinned version or its default browser) it warns, naming the command that sets it up and where to run it (usually cci task run validate_setup -o auto_fix_ui true, in this checkout), and changes nothing; RLM_SETUP_UI_PYTHON can name an interpreter in place of .venv-ui. One that is set up and does not work (for example a browser that CHROME_BINARY names is missing, or the browser crashes on start) fails the step. Step 4 of prepare_revenue_settings, skipped with the tso flag on. Once on, the refreshQuoteRecommendations action and QuoteLineItemRecommendation exist. Before promotions are set up (prepare_promotions) a refresh recommends no promotion: the promotion rows answer Skipped. What applied after prepare_promotions with quote_id is in the promotions post-spin runbook, Apply. Each quote also needs Quote.IsRevenueRecommendationEnabled true.

**Class:** `tasks.rlm_enable_revenue_insights.EnableRevenueInsights`

**Options:**

- `outputdir`: `robot/rlm-base/results`

---

### `enable_timeline`

**Description:** Enable the Timeline feature toggle at Setup → Feature Settings → Timeline (Robot/Selenium). Required before billing_ui flexipages that reference industries_common:timeline can be deployed. Once enabled, this toggle cannot be disabled. Skipped on TSO builds (tso=true), which expect the baseline template to have Timeline on via metadata (Industries.settings enableTimelinePref) instead of the UI toggle.

**Class:** `tasks.rlm_enable_timeline.EnableTimeline`

**Options:**

- `suite`: `robot/rlm-base/tests/setup/enable_timeline.robot`
- `outputdir`: `robot/rlm-base/results`

---

### `export_cml`

**Description:** Export constraint model data (ESDV, ESC, reference objects, blob) from org to local directory

**Class:** `tasks.rlm_cml.ExportCML`

---

### `export_expression_set`

**Description:** Export expression set definition from org to JSON via BRE Connect API

**Class:** `tasks.rlm_expression_set_connect.ExportExpressionSet`

**Options:**

- `expression_set_api_name`: `None`
- `output_file`: `None`

---

### `extend_context_asset`

**Description:** Extend Standard Asset Context

**Class:** `tasks.rlm_extend_stdctx.ExtendStandardContext`

**Options:**

- `name`: `RLM_AssetContext`
- `description`: `Extension of Standard Sales Transaction Context Definition`
- `developerName`: `RLM_AssetContext`
- `baseReference`: `AssetContext__stdctx`
- `startDate`: `2020-01-01T00:00:00.000Z`
- `contextTtl`: `30`
- `defaultMapping`: `AssetEntitiesMapping`
- `activate`: `True`

---

### `extend_context_billing`

**Description:** Extend Standard Billing Context

**Class:** `tasks.rlm_extend_stdctx.ExtendStandardContext`

**Options:**

- `name`: `RLM_BillingContext`
- `description`: `Extension of Standard Billing Context Definition`
- `developerName`: `RLM_BillingContext`
- `baseReference`: `BillingContext__stdctx`
- `startDate`: `2020-01-01T00:00:00.000Z`
- `contextTtl`: `30`
- `defaultMapping`: `BSGEntitiesMapping`
- `activate`: `True`
- `allow_skip_if_unavailable`: `True`

---

### `extend_context_cart`

**Description:** Extend Standard Cart Context

**Class:** `tasks.rlm_extend_stdctx.ExtendStandardContext`

**Options:**

- `name`: `RLM_CommerceCartContext`
- `description`: `Extension of Standard Cart Context Definition`
- `developerName`: `RLM_CommerceCartContext`
- `baseReference`: `CommerceCartContextDefinition__stdctx`
- `startDate`: `2020-01-01T00:00:00.000Z`
- `contextTtl`: `30`
- `defaultMapping`: `CommerceCartMapping`
- `activate`: `True`
- `allow_skip_if_unavailable`: `True`

---

### `extend_context_collection_plan_segment`

**Description:** Extend Standard Collection Plan Segment Context Definition

**Class:** `tasks.rlm_extend_stdctx.ExtendStandardContext`

**Options:**

- `name`: `RLM_CollectionPlanSegmentCtx`
- `description`: `Extension of Standard Collection Plan Segment Context Definition`
- `developerName`: `RLM_CollectionPlanSegmentCtx`
- `baseReference`: `CollectionPlanSegmentContext__stdctx`
- `startDate`: `2020-01-01T00:00:00.000Z`
- `contextTtl`: `30`
- `defaultMapping`: `CollectionPlanContextMapping`
- `activate`: `True`
- `allow_skip_if_unavailable`: `True`

---

### `extend_context_contracts`

**Description:** Extend Standard Contracts Context Definition

**Class:** `tasks.rlm_extend_stdctx.ExtendStandardContext`

**Options:**

- `name`: `RLM_ContractsContext`
- `description`: `Extension of Standard Contracts Context Definition`
- `developerName`: `RLM_ContractsContext`
- `baseReference`: `ContractsContextDefinition__stdctx`
- `startDate`: `2020-01-01T00:00:00.000Z`
- `contextTtl`: `30`
- `defaultMapping`: `OppToCntrPersistenceMapping`
- `activate`: `True`
- `allow_skip_if_unavailable`: `True`

---

### `extend_context_contracts_extraction`

**Description:** Extend Standard Contracts Extraction Context Definition

**Class:** `tasks.rlm_extend_stdctx.ExtendStandardContext`

**Options:**

- `name`: `RLM_ContractsExtractionContext`
- `description`: `Extension of Standard Contracts Extraction Context Definition`
- `developerName`: `RLM_ContractsExtractionContext`
- `baseReference`: `ContractsExtractionContext__stdctx`
- `startDate`: `2020-01-01T00:00:00.000Z`
- `contextTtl`: `30`
- `defaultMapping`: `DocExtrctPersistenceMapping`
- `activate`: `True`
- `allow_skip_if_unavailable`: `True`

---

### `extend_context_definitions_concurrent`

**Description:** Runs the extend_context_* tasks at the same time, each gated by its when: as a flow step would be; the org runs the creates in parallel. Every task finishes before the failures are raised together, and a skip for an unavailable base context is not a failure. Each task can still run alone.

**Class:** `tasks.rlm_extend_stdctx.ExtendContextDefinitionsConcurrent`

**Options:**

- `steps`:
  - `extend_context_sales_transaction`
  - `extend_context_product_discovery`
  - `extend_context_cart`  `when: project_config.project__custom__commerce`
  - `extend_context_billing`  `when: project_config.project__custom__billing`
  - `extend_context_collection_plan_segment`  `when: project_config.project__custom__billing`
  - `extend_context_fulfillment_asset`  `when: project_config.project__custom__dro`
  - `extend_context_contracts`  `when: project_config.project__custom__clm`
  - `extend_context_contracts_extraction`  `when: project_config.project__custom__clm`
  - `extend_context_rate_management`  `when: project_config.project__custom__rating`
  - `extend_context_rating_discovery`  `when: project_config.project__custom__rating`
  - `extend_context_asset`

---

### `extend_context_fulfillment_asset`

**Description:** Extend Standard Fulfillment Asset Context Definition

**Class:** `tasks.rlm_extend_stdctx.ExtendStandardContext`

**Options:**

- `name`: `RLM_FulfillmentAssetContext`
- `description`: `Extension of Standard Fulfillment Asset Context Definition`
- `developerName`: `RLM_FulfillmentAssetContext`
- `baseReference`: `FulfillmentAssetContext__stdctx`
- `startDate`: `2020-01-01T00:00:00.000Z`
- `contextTtl`: `30`
- `defaultMapping`: `FulfillAssetEntitiesMapping`
- `activate`: `True`
- `allow_skip_if_unavailable`: `True`

---

### `extend_context_product_discovery`

**Description:** Extend Standard Product Discovery Context

**Class:** `tasks.rlm_extend_stdctx.ExtendStandardContext`

**Options:**

- `name`: `RLM_ProductDiscoveryContext`
- `description`: `Extension of Standard Product Discovery Context Definition`
- `developerName`: `RLM_ProductDiscoveryContext`
- `baseReference`: `ProductDiscoveryContext__stdctx`
- `startDate`: `2020-01-01T00:00:00.000Z`
- `contextTtl`: `30`
- `defaultMapping`: `ProductDiscoveryMapping`
- `activate`: `True`

---

### `extend_context_promotions`

**Description:** ON DEMAND, in no default flow: extend the standard CartDetailGetEligiblePromotion context definition as ExtendedCartEligiblePromotion (the name the Setup home step uses) and activate it. The promotions rule library is built on it. Reuses an existing one, so a rerun adds nothing. Step 5 of prepare_promotions.

**Class:** `tasks.rlm_extend_stdctx.ExtendStandardContext`

**Options:**

- `name`: `ExtendedCartEligiblePromotion`
- `description`: `Extension of the standard cart eligible promotion context definition`
- `developerName`: `ExtendedCartEligiblePromotion`
- `baseReference`: `CartDetailGetEligiblePromotion__stdctx`
- `startDate`: `2020-01-01T00:00:00.000Z`
- `contextTtl`: `30`
- `defaultMapping`: `MapCartValueLoyaltyObjectField`
- `activate`: `True`

---

### `extend_context_rate_management`

**Description:** Extend Standard Rate Management Context Definition

**Class:** `tasks.rlm_extend_stdctx.ExtendStandardContext`

**Options:**

- `name`: `RLM_RateManagementContext`
- `description`: `Extension of Standard Rate Management Context Definition`
- `developerName`: `RLM_RateManagementContext`
- `baseReference`: `RateManagementContext__stdctx`
- `startDate`: `2020-01-01T00:00:00.000Z`
- `contextTtl`: `30`
- `defaultMapping`: `DefaultUsageMapping`
- `activate`: `True`
- `allow_skip_if_unavailable`: `True`

---

### `extend_context_rating_discovery`

**Description:** Extend Standard Rating Discovery Context Definition

**Class:** `tasks.rlm_extend_stdctx.ExtendStandardContext`

**Options:**

- `name`: `RLM_RatingDiscoveryContext`
- `description`: `Extension of Standard Rating Discovery Context Definition`
- `developerName`: `RLM_RatingDiscoveryContext`
- `baseReference`: `RatingDiscoveryContext__stdctx`
- `startDate`: `2020-01-01T00:00:00.000Z`
- `contextTtl`: `30`
- `defaultMapping`: `CatalogMapping`
- `activate`: `True`
- `allow_skip_if_unavailable`: `True`

---

### `extend_context_sales_transaction`

**Description:** Extend Standard Sales Transaction Context

**Class:** `tasks.rlm_extend_stdctx.ExtendStandardContext`

**Options:**

- `name`: `RLM_SalesTransactionContext`
- `description`: `Extension of Standard Sales Transaction Context Definition`
- `developerName`: `RLM_SalesTransactionContext`
- `baseReference`: `SalesTransactionContext__stdctx`
- `startDate`: `2020-01-01T00:00:00.000Z`
- `contextTtl`: `30`
- `defaultMapping`: `QuoteEntitiesMapping`
- `activate`: `True`

---

### `extend_standard_context`

**Description:** Extend a standard context definition and optionally apply a plan

**Class:** `tasks.rlm_extend_stdctx.ExtendStandardContext`

**Options:**

- `name`: `None`
- `description`: `None`
- `developerName`: `None`
- `baseReference`: `None`
- `startDate`: `None`
- `contextTtl`: `None`
- `defaultMapping`: `None`
- `activate`: `True`
- `plan_file`: `None`

---

### `fix_document_template_binaries`

**Description:** Uploads the repo .dt binary for each template in templates_dir as a new ContentVersion of its ContentDocument, unless the latest ContentVersion already has the same MD5 checksum. After an upload it reads the latest checksum back. Fails before any org query when the templates folder is missing or holds no .dt file. Otherwise fails, after processing the rest, when a .dt has no .dt-meta.xml name, no ContentDocument of that title in the library, or an upload whose checksum does not read back. A guard for a batch metadata deploy seen in or before March 2026 that left templates with the wrong binary (cause not isolated; the repo's own RLM_QuoteProposal_1.dt was also once wrong); a 264.15.6 deploy keeps each binary. Run after the templates are deployed, before or after activation.

**Class:** `tasks.rlm_docgen.FixDocumentTemplateBinaries`

---

### `fix_scratch_org_identity`

**Description:** Repair scratch-org identity in the local SF CLI auth file. Works around an SF CLI bug where Enterprise-Edition scratch orgs created via the DevHub API get isScratch=false in ~/.sfdx/<username>.json, making scratch-only commands (sf org create user, sf org generate password) fail with NonScratchOrgError. Sets isScratch=true (when false or missing) only when a devHubUsername is present. Idempotent; warns and continues on failure unless raise_on_failure is set.

**Class:** `tasks.rlm_fix_scratch_identity.FixScratchOrgIdentity`

---

### `grant_guided_selling_access`

**Description:** Give the sales-rep-user persona all that guided selling needs, or nothing: an OmniStudioDesigner license seat, the OmniStudioExecution and RLM_Guided_Selling_Seller permission sets, and membership of the public group RLM_Guided_Selling_Sellers. When the org has no free seat, or lacks the license or OmniStudioExecution, it logs a warning that names what is missing, assigns nothing and passes; a user who already had some of the four keeps them. Reads every assignment back. Safe to run again; use -o user_alias to give it to other users.

**Class:** `tasks.rlm_guided_selling_access.GrantGuidedSellingAccess`

**Options:**

- `api_names`: `['OmniStudioExecution', 'RLM_Guided_Selling_Seller']`
- `license`: `OmniStudioDesigner`
- `public_group`: `RLM_Guided_Selling_Sellers`
- `user_alias`: `salesrep`

---

### `import_cml`

**Description:** Import constraint model metadata, ESC associations, and ConstraintModel blob into org

**Class:** `tasks.rlm_cml.ImportCML`

---

### `import_expression_set`

**Description:** Import (create or replace) expression set definition from JSON via BRE Connect API

**Class:** `tasks.rlm_expression_set_connect.ImportExpressionSet`

**Options:**

- `input_file`: `None`
- `dry_run`: `False`
- `skip_validation`: `False`
- `normalize_html_entities`: `True`
- `preserve_labels`: `True`
- `activate_after_import`: `True`
- `cascade_deactivate_procedure_plan`: `True`
- `max_wait_seconds`: `45`
- `poll_interval_seconds`: `3`

---

### `insert_billing_data`

**Description:** Insert QuantumBit Billing Data. Run activate_ledger_rule_filters after it: every load sets the filtered ledger rules Inactive.

**Class:** `tasks.rlm_sfdmu.LoadSFDMUData`

**Options:**

- `pathtoexportjson`: `datasets/sfdmu/qb/en-US/qb-billing`

---

### `insert_clm_clause_sets`

**Description:** Insert the qb-clm DocumentClauseSet rows. Category is a restricted picklist of the org's ClauseCatgConfiguration record Ids, so the plan cannot carry it in a CSV; this task resolves it per org. Run after insert_clm_data. Rows already on the org are skipped.

**Class:** `tasks.rlm_clm_clause_sets.LoadClmClauseSets`

---

### `insert_clm_data`

**Description:** Insert CLM Data

**Class:** `tasks.rlm_sfdmu.LoadSFDMUData`

**Options:**

- `pathtoexportjson`: `datasets/sfdmu/qb/en-US/qb-clm`

---

### `insert_clm_data_prod`

**Description:** Insert CLM Data to Production. Loads the qb-clm plan only, not the DocumentClauseSet rows (their Category is a per-org picklist, see insert_clm_clause_sets). For a complete prod load run the load_clm_data_prod flow, which adds insert_clm_clause_sets.

**Class:** `tasks.rlm_sfdmu.LoadSFDMUData`

**Options:**

- `pathtoexportjson`: `datasets/sfdmu/qb/en-US/qb-clm`

---

### `insert_default_configurator_flow`

**Description:** Register RLM_Product_Configurator_Flow (the 264 Default Product Configurator Flow with non-blocking and instant pricing turned on) as the org's default Product Configuration Flow

**Class:** `tasks.rlm_sfdmu.LoadSFDMUData`

**Options:**

- `pathtoexportjson`: `datasets/sfdmu/configurator-flow`

---

### `insert_mfg_aaf_data`

**Description:** Insert the manufacturing account forecast data (mfg-aaf), then read back the account, the forecast partner and the facts and compare every value sent with the org. Run after insert_mfg_pcm_data and the deploy_post_manufacturing_aaf_* tasks. Moves the facts' quarters so that the last one with orders is the org's current quarter, or keeps the quarters they have when the org already holds them; last_orders_quarter picks another for a first load. Stops before loading anything when the org lacks a product, category, forecast set or fiscal period that the data names, or has two accounts named Acme or two forecast partners named Acme Forecast.

**Class:** `tasks.rlm_aaf_load.LoadAAFData`

**Options:**

- `pathtoexportjson`: `datasets/sfdmu/mfg/en-US/mfg-aaf`

---

### `insert_mfg_billing_data`

**Description:** Insert manufacturing billing data (mfg-billing; run insert_mfg_tax_data first). Run activate_ledger_rule_filters after it: every load sets the filtered ledger rules Inactive, qb's included.

**Class:** `tasks.rlm_sfdmu.LoadSFDMUData`

**Options:**

- `pathtoexportjson`: `datasets/sfdmu/mfg/en-US/mfg-billing`

---

### `insert_mfg_dro_data`

**Description:** Insert manufacturing DRO data (mfg-dro; AssignedTo resolved from target org). Run after insert_mfg_pcm_data and deploy_post_manufacturing_flows: two of its steps name flows that ship there.

**Class:** `tasks.rlm_sfdmu.LoadSFDMUData`

**Options:**

- `pathtoexportjson`: `datasets/sfdmu/mfg/en-US/mfg-dro`
- `dynamic_assigned_to_user`: `True`

---

### `insert_mfg_guidedselling_products_data`

**Description:** Set the manufacturing guided selling fields on 27 products (mfg-guidedselling-products). Run after insert_mfg_pcm_data and deploy_post_manufacturing_guidedselling, as a user with RLM_MFG_Guided_Selling. On an org that has a search index, run rebuild_search_index after it.

**Class:** `tasks.rlm_sfdmu.LoadSFDMUData`

**Options:**

- `pathtoexportjson`: `datasets/sfdmu/mfg/en-US/mfg-guidedselling-products`

---

### `insert_mfg_pcm_data`

**Description:** Insert manufacturing product catalog data (mfg-pcm)

**Class:** `tasks.rlm_sfdmu.LoadSFDMUData`

**Options:**

- `pathtoexportjson`: `datasets/sfdmu/mfg/en-US/mfg-pcm`
- `ignore_row_errors_for`: `{'ProrationPolicy': 'duplicate value found'}`
- `ignore_dropped_fields`: `['AttributePicklist.Code']`

---

### `insert_mfg_pricing_data`

**Description:** Insert manufacturing pricing data (mfg-pricing; run insert_mfg_pcm_data first)

**Class:** `tasks.rlm_sfdmu.LoadSFDMUData`

**Options:**

- `pathtoexportjson`: `datasets/sfdmu/mfg/en-US/mfg-pricing`

---

### `insert_mfg_rebates_data`

**Description:** Insert manufacturing rebate data (mfg-rebates): one program with its member, payout periods, rebate type and tiers. Run after deploy_post_manufacturing_rebates. Stops before loading anything when the org lacks the calculation job that the rebate type names, or has two accounts named Acme or two programs of the plan's name. Then compares each record with the org: every column that the plan's queries name, and the records it looks up, except the member's ship-to account, the type's unit of measure and the tier's product, which are blank in the plan. It loads no transaction journals; see create_test_rebate_journal.

**Class:** `tasks.rlm_rebates_load.LoadRebatesData`

**Options:**

- `pathtoexportjson`: `datasets/sfdmu/mfg/en-US/mfg-rebates`

---

### `insert_mfg_tax_data`

**Description:** Insert manufacturing tax data (mfg-tax; run create_tax_engine and insert_mfg_pcm_data first)

**Class:** `tasks.rlm_sfdmu.LoadSFDMUData`

**Options:**

- `pathtoexportjson`: `datasets/sfdmu/mfg/en-US/mfg-tax`

---

### `insert_procedure_plan_data`

**Description:** Insert Procedure Plan data (sections in pass 1, options with expression set links in pass 2)

**Class:** `tasks.rlm_sfdmu.LoadSFDMUData`

**Options:**

- `pathtoexportjson`: `datasets/sfdmu/procedure-plans`

---

### `insert_q3_billing_data`

**Description:** Map the Q3 products onto the qb-billing policies (run insert_billing_data first)

**Class:** `tasks.rlm_sfdmu.LoadSFDMUData`

**Options:**

- `pathtoexportjson`: `datasets/sfdmu/q3/en-US/q3-billing`

---

### `insert_q3_dro_data_prod`

**Description:** Set the Q3 products' decomposition scope (non-scratch orgs)

**Class:** `tasks.rlm_sfdmu.LoadSFDMUData`

**Options:**

- `pathtoexportjson`: `datasets/sfdmu/q3/en-US/q3-dro`

---

### `insert_q3_dro_data_scratch`

**Description:** Set the Q3 products' decomposition scope (scratch orgs)

**Class:** `tasks.rlm_sfdmu.LoadSFDMUData`

**Options:**

- `pathtoexportjson`: `datasets/sfdmu/q3/en-US/q3-dro`

---

### `insert_q3_pcm_data`

**Description:** Insert Q3 PCM (product catalog) Data

**Class:** `tasks.rlm_sfdmu.LoadSFDMUData`

**Options:**

- `pathtoexportjson`: `datasets/sfdmu/q3/en-US/q3-pcm`
- `ignore_row_errors_for`: `{'ProrationPolicy': 'duplicate value found'}`
- `ignore_dropped_fields`: `['AttributePicklist.Code']`

---

### `insert_q3_pricing_data`

**Description:** Insert Q3 Pricing Data

**Class:** `tasks.rlm_sfdmu.LoadSFDMUData`

**Options:**

- `pathtoexportjson`: `datasets/sfdmu/q3/en-US/q3-pricing`

---

### `insert_q3_rates_data`

**Description:** Insert Q3 Rates Data

**Class:** `tasks.rlm_sfdmu.LoadSFDMUData`

**Options:**

- `pathtoexportjson`: `datasets/sfdmu/q3/en-US/q3-rates`

---

### `insert_q3_rating_data`

**Description:** Insert Q3 Rating Data (usage definitions and product usage resources; run insert_q3_rating_entitlements_data next)

**Class:** `tasks.rlm_sfdmu.LoadSFDMUData`

**Options:**

- `pathtoexportjson`: `datasets/sfdmu/q3/en-US/q3-rating`

---

### `insert_q3_rating_entitlements_data`

**Description:** Insert Q3 usage policies and grants on each product usage resource (run after insert_q3_rating_data; resolves resource Ids on the target org)

**Class:** `tasks.rlm_sfdmu.LoadSFDMUData`

**Options:**

- `pathtoexportjson`: `datasets/sfdmu/q3/en-US/q3-rating-entitlements`

---

### `insert_q3_tax_data`

**Description:** Map the Q3 products onto the qb-tax policies (run insert_tax_data first)

**Class:** `tasks.rlm_sfdmu.LoadSFDMUData`

**Options:**

- `pathtoexportjson`: `datasets/sfdmu/q3/en-US/q3-tax`

---

### `insert_qb_approvals_data`

**Description:** Insert QuantumBit Approvals data. Loads ApprovalAlertContentDef records for discount and payment terms approval notifications, each linked to its email template. Requires post_approvals metadata (Flows, Fields, PathAssistant, PermissionSet) and create_approval_email_templates to be run first. EmailTemplatePage FlexiPages are excluded from deploy (platform restriction).

**Class:** `tasks.rlm_sfdmu.LoadSFDMUData`

**Options:**

- `pathtoexportjson`: `datasets/sfdmu/qb/en-US/qb-approvals`

---

### `insert_qb_dro_data`

**Description:** Insert QuantumBit DRO Data (scratch and prod; AssignedTo resolved from target org)

**Class:** `tasks.rlm_sfdmu.LoadSFDMUData`

**Options:**

- `pathtoexportjson`: `datasets/sfdmu/qb/en-US/qb-dro`
- `dynamic_assigned_to_user`: `True`

---

### `insert_qb_guidedselling_products_data`

**Description:** Update QuantumBit guided selling Product2 field values

**Class:** `tasks.rlm_sfdmu.LoadSFDMUData`

**Options:**

- `pathtoexportjson`: `datasets/sfdmu/qb/en-US/qb-guidedselling-products`

---

### `insert_qb_price_revision_data`

**Description:** Insert QuantumBit CPI index rates (Region US) and Price Index / Flat price revision policies. Refresh Index_Rate_Decision_Table after loading.

**Class:** `tasks.rlm_sfdmu.LoadSFDMUData`

**Options:**

- `pathtoexportjson`: `datasets/sfdmu/qb/en-US/qb-price-revision`

---

### `insert_qb_rates_data`

**Description:** Insert QuantumBit Rates Data

**Class:** `tasks.rlm_sfdmu.LoadSFDMUData`

**Options:**

- `pathtoexportjson`: `datasets/sfdmu/qb/en-US/qb-rates`

---

### `insert_qb_rating_data`

**Description:** Insert QuantumBit Rating Data (usage definitions and product usage resources; run insert_qb_rating_entitlements_data next)

**Class:** `tasks.rlm_sfdmu.LoadSFDMUData`

**Options:**

- `pathtoexportjson`: `datasets/sfdmu/qb/en-US/qb-rating`

---

### `insert_qb_rating_entitlements_data`

**Description:** Insert QuantumBit usage policies and grants on each product usage resource (run after insert_qb_rating_data; resolves resource Ids on the target org)

**Class:** `tasks.rlm_sfdmu.LoadSFDMUData`

**Options:**

- `pathtoexportjson`: `datasets/sfdmu/qb/en-US/qb-rating-entitlements`

---

### `insert_qb_transactionprocessingtypes_data`

**Description:** Insert QuantumBit Transaction Processing Types Data

**Class:** `tasks.rlm_sfdmu.LoadSFDMUData`

**Options:**

- `pathtoexportjson`: `datasets/sfdmu/qb/en-US/qb-transactionprocessingtypes`

---

### `insert_quantumbit_pcm_data`

**Description:** Insert QuantumBit Data

**Class:** `tasks.rlm_sfdmu.LoadSFDMUData`

**Options:**

- `pathtoexportjson`: `datasets/sfdmu/qb/en-US/qb-pcm`
- `ignore_row_errors_for`: `{'ProrationPolicy': 'duplicate value found'}`
- `ignore_dropped_fields`: `['AttributePicklist.Code']`

---

### `insert_quantumbit_pricing_data`

**Description:** Insert QuantumBit Data

**Class:** `tasks.rlm_sfdmu.LoadSFDMUData`

**Options:**

- `pathtoexportjson`: `datasets/sfdmu/qb/en-US/qb-pricing`

---

### `insert_quantumbit_prm_data`

**Description:** Insert QuantumBit PRM data using a 2-pass SFDMU plan. Pass 1 upserts partner Accounts, ChannelProgram, and ChannelProgramLevel. Pass 2 enables IsPartner on Accounts (not createable, only updateable) and upserts ChannelProgramMember linking partners to program levels.

**Class:** `tasks.rlm_sfdmu.LoadSFDMUData`

**Options:**

- `pathtoexportjson`: `datasets/sfdmu/qb/en-US/qb-prm`
- `ignore_dropped_fields`: `['ChannelProgramLevel.RLM_Deal_Expiration_Days__c', 'ChannelProgramLevel.RLM_Minimum_Deal_Size__c', 'ChannelProgramLe...`

---

### `insert_quantumbit_prm_pricing_data`

**Description:** Insert QuantumBit PRM pricing overlay data using a 3-pass SFDMU plan. Pass 1 upserts scoped Accounts, ChannelProgram, and ChannelProgramLevel records. Pass 2 updates IsPartner state and upserts ChannelProgramMember records. Pass 3 updates Account self-lookups after both sides of the relationship exist.

**Class:** `tasks.rlm_sfdmu.LoadSFDMUData`

**Options:**

- `pathtoexportjson`: `datasets/sfdmu/qb/en-US/qb-prm-pricing`
- `ignore_dropped_fields`: `['ChannelProgramLevel.RLM_Deal_Expiration_Days__c', 'ChannelProgramLevel.RLM_Minimum_Deal_Size__c']`

---

### `insert_scratch_data`

**Description:** Insert Scratch Data

**Class:** `tasks.rlm_sfdmu.LoadSFDMUData`

**Options:**

- `pathtoexportjson`: `datasets/sfdmu/scratch_data`

---

### `insert_tax_data`

**Description:** Insert QuantumBit Tax Data

**Class:** `tasks.rlm_sfdmu.LoadSFDMUData`

**Options:**

- `pathtoexportjson`: `datasets/sfdmu/qb/en-US/qb-tax`

---

### `load_sfdmu_data`

**Description:** Load SFDMU Data

**Class:** `tasks.rlm_sfdmu.LoadSFDMUData`

---

### `log_promotions_left_for_spin`

**Description:** Last step of prepare_promotions, with the tso flag on only: log what the flow left out for a template source, and that the flow without the flag sets it up on a spun org. Changes nothing.

**Class:** `cumulusci.tasks.util.LogLine`

**Options:**

- `level`: `info`
- `line`: `The tso flag is on, so this flow left out what a template source must not carry. It did not turn on enableGlobalPromo...`

---

### `manage_context_definition`

**Description:** Modify context definitions via Context Service (connect) endpoints

**Class:** `tasks.rlm_context_service.ManageContextDefinition`

**Options:**

- `context_definition_id`: `None`
- `developer_name`: `None`
- `plan_file`: `None`
- `activate`: `False`
- `dry_run`: `False`

---

### `manage_decision_tables`

**Description:** Decision Table management: list (with UsageType), query, refresh, activate, deactivate, validate_lists (compare org to project list anchors; a missing name is attributed to the flag-gated flow step that uses its list, and -o strict true fails on one missing while its step runs)

**Class:** `tasks.rlm_manage_decision_tables.ManageDecisionTables`

**Options:**

- `operation`: `list`
- `status`: `Active`
- `is_incremental`: `False`
- `sort_by`: `LastSyncDate`
- `sort_order`: `Desc`

---

### `manage_expression_sets`

**Description:** Manage Expression Sets - list or query sets (filter by status, interface_source_type, process_type), list versions, activate or deactivate versions

**Class:** `tasks.rlm_manage_expression_sets.ManageExpressionSets`

**Options:**

- `operation`: `list`
- `status`: `None`
- `interface_source_type`: `None`
- `process_type`: `None`
- `version_full_name`: `None`
- `version_full_names`: `None`
- `metadata_path`: `force-app/main/default/expressionSetDefinition`
- `sort_by`: `LastModifiedDate`
- `sort_order`: `Desc`

---

### `manage_flows`

**Description:** Manage Flows by DeveloperName - list or query flow versions, activate (the newest Draft above the Active version, else skip; with none Active, the newest Draft or Obsolete) or deactivate

**Class:** `tasks.rlm_manage_flows.ManageFlows`

**Options:**

- `operation`: `list`
- `status`: `None`
- `process_type`: `None`
- `sort_by`: `LastModifiedDate`
- `sort_order`: `Desc`

---

### `manage_fulfillment_scope_cnfg`

**Description:** Manage CustomFulfillmentScopeCnfg records via Tooling API (DRO/Industries Fulfillment setup object; apiAccess="never", introduced API v65.0). Operations: 'list' (log to console), 'extract' (write to output_file as JSON array), 'upsert' (create/update from input_file JSON array).

**Class:** `tasks.rlm_manage_fulfillment_scope_cnfg.ManageFulfillmentScopeCnfg`

**Options:**

- `operation`: `list`
- `output_file`: `datasets/tooling/CustomFulfillmentScopeCnfg.json`
- `input_file`: `None`
- `key_field`: `DeveloperName`
- `api_version`: `None`
- `dry_run`: `False`
- `on_invalid_context_tag`: `fail`

---

### `manage_promotions`

**Description:** MANUAL, post-spin, in no default flow (only the on-demand prepare_promotions flow runs it): apply, revert or report one Unified Promotion from a definition file (skills/promotions/assets/promotion.example.json). Apply creates the promotion through the Global Promotions Management create API (which compiles its rule into the promotions rule library), activates it, optionally deactivates named incumbents, and with quote_id refreshes quote recommendations and verifies an Applied recommendation names it. Reuses a promotion of the same name, so a rerun makes no duplicate. Apply records the incumbents it deactivated in <definition>.<org id>.state.json (one file per org), with whether it activated the promotion; revert deactivates the promotion only if apply activated it and reactivates only the recorded incumbents, and a second revert reports already reverted. Revert with quote_id refreshes the quote, then REPRICES THE WHOLE QUOTE WITH FORCE (Place Sales Transaction), waits for CompletedWithPricing and fails if an adjustment of the promotion is left on the quote; it does both on a second revert too. Each switch revert makes is read back, and one that does not hold fails with the state file kept (none with -o reactivate). It skips the reprice while the promotion stays active (it was active before apply, or -o reactivate without -o deactivate_promotion kept it on), or once it is deleted. Without quote_id a quote keeps the promotion's discount until it is repriced with Force. Without that file, -o reactivate "<names>" (or none) reactivates the named incumbents only and is refused when the file exists; -o deactivate_promotion true also switches the promotion off. A state file for another promotion name is refused. dry_run lists the changes without writing. Fails with a plain message when Promotion, RuleLibrary or QuoteLineItemRecommendation is absent on the org. Promotion rows and populated rule libraries are post-spin data, so never add this to a build flow. The promotion goes into the library that the definition names (ruleLibraryName), else into the org's default promotions library (prepare_promotions_default sets it); with quote_id into the one the Promotion Execution step of the default pricing procedure names: the one the Revenue Settings page selects, read in a browser (needs the Robot setup, as the other promotions setup steps), or RLM_DefaultPricingProcedure when none is selected; ruleLibraryName skips that read. It stops before any write with no active version in effect, no such step, or a reused promotion made in another library. Run with -o operation apply|revert|status -o definition <file> [-o quote_id <id>] [-o dry_run true].

**Class:** `tasks.rlm_promotions.ManagePromotions`

**Options:**

- `operation`: `apply`

---

### `manage_transaction_processing_types`

**Description:** Manage TransactionProcessingType entries via Tooling API

**Class:** `tasks.rlm_manage_transaction_processing_types.ManageTransactionProcessingTypes`

**Options:**

- `operation`: `list`
- `input_file`: `None`
- `key_field`: `DeveloperName`
- `api_version`: `None`
- `dry_run`: `False`

---

### `patch_liable_summary_dpe`

**Description:** Patch the org's Create_Liable_Summary_v4 DPE so an asset with no commitment bills its rated usage overage. The platform's IF(ISNULL({CmtNetUnitRate}), ...) expression bills that overage as 0; the task swaps in IF({CmtNetUnitRate} != null, ...). It retrieves the org's copy, deactivates it, deploys the patch as Active and reads it back. Active is always the end state, so a rerun repairs a definition an earlier failed run left Inactive. Changes nothing when the definition is missing, already patched and Active, or no longer carries the stock expression (it warns in that last case). -o dry_run true reports without deploying.

**Class:** `tasks.rlm_patch_liable_summary_dpe.PatchLiableSummaryDpe`

---

### `post_process_extraction`

**Description:** Post-process extracted CSVs into import-ready format

**Class:** `cumulusci.tasks.command.Command`

**Options:**

- `command`: `python3 scripts/post_process_extraction.py {extraction_dir} {plan_dir}`

---

### `publish_agents`

**Description:** Compile each AiAuthoringBundle under unpackaged/post_agents/aiAuthoringBundles (except any in EXCLUDED_BUNDLES, tasks/rlm_agents_common.py — currently RLM_Quoting_Assistant and RLM_Revenue_Quote_Management, todo 538) into a runnable BotVersion via `sf agent publish authoring-bundle`. Deploying the bundle metadata alone does not produce a BotVersion; this step does.

**Class:** `tasks.rlm_publish_agents.PublishAgents`

---

### `query_billing_state`

**Description:** Query billing record state (PaymentTerm, BillingTreatment, BillingPolicy, BillingTreatmentItem) for validation; check debug logs for output.

**Class:** `cumulusci.tasks.apex.anon.AnonymousApexTask`

**Options:**

- `path`: `scripts/apex/query_billing_state.apex`

---

### `rebuild_search_index`

**Description:** Rebuild the Product Catalog (PCM) search index via Connect API (FULL, IMMEDIATE). Asynchronous - initiates the build, logs the snapshot id and saves the request time in the CCI org config for wait_for_org_readiness. Fails if the request fails, since wait_for_org_readiness (prepare_rlm_org's last step) waits for this build; set raise_on_failure false to warn and continue.

**Class:** `tasks.rlm_rebuild_search_index.RebuildSearchIndex`

---

### `recalculate_billing_psg_after_settings`

**Description:** Force-recalculate RLM_RCB after the billing settings are deployed. RLM_RCB is calculated in deploy_pre, before dispute management adds the Dispute/DisputeItem billing fields that its managed Billing Admin set grants, so it reads Updated while missing them (the admin can't read DisputeItem.ApprovedAmount). A Description edit does not recalculate an Updated group; this adds and removes an empty probe component, which does, and fails if the fields are still absent. A no-op when RLM_RCB already grants them (todo 292).

**Class:** `tasks.rlm_recalculate_permission_set_groups.RecalculatePermissionSetGroups`

**Options:**

- `api_names`: `['RLM_RCB']`
- `force_recalc`: `True`
- `verify_fields`: `['DisputeItem.ApprovedAmount', 'Dispute.ApprovedAmount']`
- `timeout_seconds`: `300`
- `poll_seconds`: `10`

---

### `recalculate_permission_set_groups`

**Description:** Recalculate permission set groups and wait for Updated status

**Class:** `tasks.rlm_recalculate_permission_set_groups.RecalculatePermissionSetGroups`

**Options:**

- `timeout_seconds`: `300`
- `poll_seconds`: `10`
- `trigger_recalc`: `True`
- `initial_delay_seconds`: `60`
- `retry_count`: `2`
- `retry_delay_seconds`: `120`
- `post_trigger_delay_seconds`: `90`
- `use_tooling_api`: `False`

---

### `recalculate_personas_sales_rep_psg`

**Description:** Recalculate the RLM_Sales_Representative permission set group before user assignment.

**Class:** `tasks.rlm_recalculate_permission_set_groups.RecalculatePermissionSetGroups`

**Options:**

- `api_names`: `['RLM_Sales_Representative']`
- `post_trigger_delay_seconds`: `10`

---

### `reconfigure_pricing_discovery`

**Description:** Reconfigure the autoproc Salesforce_Default_Pricing_Discovery_Procedure expression set: fix context definition, set rank and start date, and reactivate. When the autoproc expression set does not exist (e.g. tso=true orgs), activates the fallback RLM_DefaultPricingDiscoveryProcedure instead. Required before decision table refresh.

**Class:** `tasks.rlm_reconfigure_expression_set.ReconfigureExpressionSet`

**Options:**

- `expression_set_name`: `Salesforce_Default_Pricing_Discovery_Procedure`
- `context_definition_name`: `RLM_SalesTransactionContext`
- `rank`: `1`
- `start_date`: `2020-01-01T00:00:00.000Z`
- `fallback_expression_set_name`: `RLM_DefaultPricingDiscoveryProcedure`

---

### `refresh_dt_asset`

**Description:** Refresh Asset Decision Tables

**Class:** `tasks.rlm_refresh_decision_table.RefreshDecisionTable`

**Options:**

- `developerNames`: `['Asset_Action_Source_Entries_Decision_Table_V2', 'Asset_Rate_Card_Entry_Resolution_V2', 'Asset_Rate_Decision_Table_V...`

---

### `refresh_dt_commerce`

**Description:** Refresh Commerce Decision Tables. Run by refresh_all_decision_tables when the commerce OR tso flag is true — a TSO template ships these tables regardless of the commerce flag, so a TSO build must refresh them or it inherits the template org's rows.

**Class:** `tasks.rlm_refresh_decision_table.RefreshDecisionTable`

**Options:**

- `developerNames`: `['Price_Book_Entry_Commerce_V2', 'Price_Book_Entry_For_Unit_Price_Commerce_V1', 'Pricebook_Entry_Adjustment_Commerce_...`

---

### `refresh_dt_default_pricing`

**Description:** Refresh Default Pricing Decision Tables

**Class:** `tasks.rlm_refresh_decision_table.RefreshDecisionTable`

**Options:**

- `developerNames`: `['Attribute_Based_Adjustment_Decision_Table', 'Bundle_Based_Adjustment_Decision_Table', 'Contract_Pricing_Adjustment_...`

---

### `refresh_dt_dro`

**Description:** Refresh the DRO fallout and jeopardy decision tables (FulfillmentFalloutRules, Fulfillment_Step_Jeopardy_Rule_Decision_Table). Run after the DRO rules load or change; prepare_dro does.

**Class:** `tasks.rlm_refresh_decision_table.RefreshDecisionTable`

**Options:**

- `developerNames`: `['FulfillmentFalloutRules', 'Fulfillment_Step_Jeopardy_Rule_Decision_Table']`

---

### `refresh_dt_pricing_discovery`

**Description:** Refresh Pricing Discovery Decision Tables

**Class:** `tasks.rlm_refresh_decision_table.RefreshDecisionTable`

**Options:**

- `developerNames`: `['Asset_Action_Source_Entries_Decision_Table_V2', 'Derived_Pricing_Entries_Decision_Table']`

---

### `refresh_dt_prm_pricing`

**Description:** Refresh PRM pricing decision tables (RLM_Channel_Program_Level_Partner). Run when prm and prm_pricing flags are both true.

**Class:** `tasks.rlm_refresh_decision_table.RefreshDecisionTable`

**Options:**

- `developerNames`: `['RLM_Channel_Program_Level_Partner']`

---

### `refresh_dt_qualification`

**Description:** Refresh the product and category qualification decision tables. No refresh_all_decision_tables step names them, so an org created from a snapshot needs this to build them.

**Class:** `tasks.rlm_refresh_decision_table.RefreshDecisionTable`

**Options:**

- `developerNames`: `['RLM_ProductCategoryQualification', 'RLM_ProductQualification']`

---

### `refresh_dt_rating`

**Description:** Refresh Rating Decision Tables

**Class:** `tasks.rlm_refresh_decision_table.RefreshDecisionTable`

**Options:**

- `developerNames`: `['Asset_Action_Source_Entries_Decision_Table_V2', 'Asset_Rate_Card_Entry_Resolution_V2', 'Asset_Rate_Card_Entry_Resol...`

---

### `refresh_dt_rating_discovery`

**Description:** Refresh Rating Discovery Decision Tables

**Class:** `tasks.rlm_refresh_decision_table.RefreshDecisionTable`

**Options:**

- `developerNames`: `['Binding_Object_Rate_Adjustment_Resolution_Entries', 'Binding_Object_Rate_Card_Entry_Resolution_Entries_v2', 'Priceb...`

---

### `remove_promotion_execution_step`

**Description:** ON DEMAND, in no flow: take the Promotion Execution step that add_promotion_execution_step adds out of the org's default pricing procedure (RLM_DefaultPricingProcedure when none is selected; read in a browser, see check_default_pricing_procedure), whichever library it names. PRICING IS OFFLINE for a few minutes while the procedure is saved. This is the first step to switch promotions off: take the step out of every procedure that carries it (the task works on the one the page selects, so select each such procedure in turn and run it again), then switch Promotions for Transactions off on the Revenue Settings page. In the other order prices keep the discount, and nobody can see or manage the promotions behind it. Also run it before an org is used as a template source. Any refusal while the change is worked out from the read after the switch-off and before the PATCH (a step of this flow's name that has become another element, or the local check of the merged definition) sends no change: the task activates the procedure again, unchanged, before it fails, when it was active before the run. When a write of that recovery, or the read after it, fails (a switch-off, the restore of a procedure plan, the activation, or the read of the procedure's health), the message says the state of the procedure and of its procedure plans is not confirmed: check both. It names the activate_expression_set.py command, to run only if the procedure was active before the run and reads inactive, and the runbook's check of the procedure plans.

**Class:** `tasks.rlm_promotions_setup.ManagePromotionExecutionStep`

**Options:**

- `operation`: `remove`

---

### `report_org_access`

**Description:** READ-ONLY, ON DEMAND, in no default flow: report what the org offers and what the build's users hold against what the flows assign. Queries the org's permission set licenses (with seats), permission sets and permission set groups, and the assignments of the running user and of each persona alias an assignment step names; reads the names from every assignment step under the flow, its api_names or its access_set, (-o flow, default prepare_rlm_org) with each step's when: evaluated against this project's flags; and reads config/access_catalog.yml for the names that are assigned only when available, held without being named, or deliberately ignored. Logs a count per state and warns for each name whose step runs but that the user does not hold (missing from the org, not assigned, no free seat unless the catalog lists it as assigned only when available, no such user). Writes snapshot.json and report.json under .access/<org name>. -o baseline <path> compares with a saved baseline (config/access_baselines/) and reports only what differs, which after a release upgrade is what the new release added; -o write_baseline <path> saves this org's result as one. -o strict true fails the task when a name needs attention or the org differs from the baseline; off by default, so the task reports and passes. Changes nothing in the org.

**Class:** `tasks.rlm_access_report.ReportOrgAccess`

---

### `seed_billing_arrangement_sample`

**Description:** Seed the split billing and invoice grouping samples: four sample accounts with contacts and billing accounts, an Active billing arrangement billed 40/30/30 (attached to nothing), and three standalone billing schedules (Create Standalone Billing Schedules action) with custom invoice group keys POLICY_1001 and POLICY_1002. Creates no invoice. Idempotent. See scripts/apex/seedBillingArrangementSample.apex and the qb-billing README.

**Class:** `cumulusci.tasks.apex.anon.AnonymousApexTask`

**Options:**

- `path`: `scripts/apex/seedBillingArrangementSample.apex`

---

### `seed_collections_case_matrix`

**Description:** Seed and activate the Collections "Create Case for Collection" BRE setup: the five sample CollectionPlanReason records (CPR01-CPR05) and the DetermineCaseReasonAndRelatedAttributes decision matrix rows (Code -> Reason/Priority/Type), then activate the matrix version. Idempotent; includes a runtime self-check. Run after deploy_post_collections (which deploys the DecisionMatrixDefinition schema). See scripts/apex/seedCollectionsCaseMatrix.apex.

**Class:** `cumulusci.tasks.apex.anon.AnonymousApexTask`

**Options:**

- `path`: `scripts/apex/seedCollectionsCaseMatrix.apex`

---

### `seed_large_deal_billing_treatment`

**Description:** Seed the large-deal Exclude-from-Billing policy + treatment (Default selection, no legal entity, no items). The large_stx Prepare-for-Activation action sends this treatment inside its reprice for large-deal order items that have none, for the reprice's save to write, so preprocessing sets no other treatment on them (inferred: it is expected to skip the legal-entity lookup reported as unreliable at high line counts, not measured here); every line kept it through activation [Measured: 2027-01-01, 264, scratch, harness build without the LargeTransactionPilot feature, 10 and 1,001 lines]. Idempotent.

**Class:** `cumulusci.tasks.apex.anon.AnonymousApexTask`

**Options:**

- `path`: `scripts/apex/seedLargeDealBillingTreatment.apex`

---

### `seed_large_stx_favorites`

**Description:** Write the large_stx Favorite recipes (RLM_Favorite) from config/large_stx_favorites.json, resolved to the org's Standard Price Book entries, and read each back; unchanged records are left alone, and a missing product stops it with its name

**Class:** `tasks.rlm_large_stx_favorites.SeedLargeStxFavorites`

---

### `seed_workshop_lab_fixtures`

**Description:** Create the partner workshop's Lab 5 and Lab 6 fixtures and exercise-bank orders on Infinitech: activated license and QB-COMPLETE orders, QB-API-PROD and QB-API assets, a TEST-SUB group ramp asset, an Evergreen asset with a Draft invoice, and a mixed bundle. Skips fixtures already in place. Writes records, so it is in no flow: run per org after Lab 4's Generate Invoices. -o dry_run true plans only; -o only picks fixtures. Runs scripts/partner_workshop/seed_lab_fixtures.py; guide: docs/guides/workshop/lab-fixtures.md.

**Class:** `tasks.rlm_workshop_fixtures.SeedWorkshopLabFixtures`

---

### `seed_workshop_practice_entry`

**Description:** Create the partner workshop's throwaway product Workshop Practice Item (WS-T1-PRACTICE), copied from QB-SRV-OG-PSH, with a USD One-Time Standard Price Book entry at 100, for Lab 5 ticket T1. Find-or-create; never changes an existing price. Refresh the default pricing decision tables afterwards (prepare_partner_workshop does). See scripts/apex/seedWorkshopPracticeEntry.apex.

**Class:** `tasks.rlm_apex_file.FileBasedAnonymousApexTask`

**Options:**

- `path`: `scripts/apex/seedWorkshopPracticeEntry.apex`

---

### `set_default_promotions_library`

**Description:** ON DEMAND, in no default flow: set RLM_SalesTransactionPromotions as the org's default promotions library, which opens the product configurator again after the promotions settings are on. Deploys that one Product Discovery field, then reads the settings back and fails if any other field changed. Refuses while the pricing procedure does not run that library, while enableGlobalPromotionsForRevenueCloud is off, and on an org whose default pricing procedure cannot be set up (read in a browser, see check_default_pricing_procedure). Deploys nothing when it is already the default. Step 4 of prepare_promotions_default.

**Class:** `tasks.rlm_promotions_setup.SetDefaultPromotionsLibrary`

---

### `set_personas_org_wide_defaults`

**Description:** Sets Organization-Wide Defaults for the Sales Rep persona. Sales Cloud objects Account/Asset/Contract/Order → internal Read/Write (all internal users can see and edit); Opportunity stays Private (reps own their pipeline). The product / configuration model (ProductCatalog plus the catalog/config objects below) → Read/Read so the salesrep can browse catalogs and run the Set Up Quote configurator — the PST configuration-rule engine reads those records in the running user's context. UnitOfMeasure → Read/Read and UsageSummary / UsageBillingPeriodItem → internal Read, for the Account page's usage uploader and View Usage tables, which query in user mode. Restores the OWD the deleted post_sharing object-meta bundle used to set.

**Class:** `tasks.rlm_sharing.SetOrgWideDefaultsSharingOnly`

**Options:**

- `org_wide_defaults`: `[{'api_name': 'Account', 'internal_sharing_model': 'ReadWrite', 'external_sharing_model': 'Private'}, {'api_name': 'A...`

---

### `set_scratch_org_password`

**Description:** Give the running user of a scratch org a new random password, which clears the "change password at next login" flag that would send browser steps to the "Change Your Password" page. Nothing logs or keeps the password: sign in with `sf org open`. Refuses an org that is not a scratch org, and fails when the user's LastPasswordChangeDate did not move.

**Class:** `tasks.rlm_set_scratch_org_password.SetScratchOrgPassword`

---

### `stale_workshop_practice_entry`

**Description:** Lab 5 T1 fixture: move the WS-T1-PRACTICE price book entry between 100 and 101 without a decision table refresh, so Price_Book_Entry_Decision_Table_v2 reads Stale. Run per org after Lab 4, shortly before Lab 5, exactly once after the last refresh: a second run moves the entry back to the refreshed price, so the table still reads Stale but T1 has no mismatch. In no flow, because a later refresh undoes it. Afterwards wait_for_org_readiness -o refresh_flow prepare_partner_workshop exits 1 on this table, as intended; check the index with check_search_index_readiness. Needs seed_workshop_practice_entry. See scripts/apex/staleWorkshopPracticeEntry.apex.

**Class:** `tasks.rlm_apex_file.FileBasedAnonymousApexTask`

**Options:**

- `path`: `scripts/apex/staleWorkshopPracticeEntry.apex`

---

### `stamp_git_commit`

**Description:** Stamps the build's provenance into the org as Custom Metadata Type records (RLM_Build_Info__mdt): commit, branch, dirty-tree flag, flow, org shape and release, toolchain versions, run context and boolean feature flags. Writes a history record and, unless history_only is true, Latest. Compares both stored fields and the complete payload. Logs record names and the verdict. For a full build RLM_BUILD_STAMP_OUT names a new file for the attempt's read-back receipt. Non-fatal by default: failures and read-back mismatches are warnings, so this task never breaks a completed flow; set fail_on_error true to fail instead. Implemented by scripts/build_stamp.

**Class:** `tasks.rlm_stamp_commit.StampGitCommit`

**Options:**

- `flow_name`: `manual`
- `fail_on_error`: `False`
- `history_only`: `False`

---

### `start_first_search_index`

**Description:** Start the first Product Catalog search index of a build with index_and_search on, as soon as the products and prices are loaded, and return. Product Discovery Settings refuses Index and Search until an index is active; wait_for_search_index waits for this one. A request that fails only warns: on an org that has an index, a full rebuild soon after another can be refused, and that must not stop a data load. On an org without one, wait_for_search_index then stops the build. rebuild_search_index still runs later.

**Class:** `tasks.rlm_rebuild_search_index.RebuildSearchIndex`

**Options:**

- `raise_on_failure`: `False`

---

### `sync_pricing_data`

**Description:** Sync Pricing Data

**Class:** `tasks.rlm_sync_pricing_data.SyncPricingData`

---

### `test_agents`

**Description:** Run Agentforce CLI Testing Center specs against published+activated agents. Use the agent option to run one suite (billing or quoting-assistant) or all suites in one explicit invocation; use test_files to run a comma-separated subset of YAML specs. Deploys each selected spec as an AiEvaluationDefinition (`sf agent test create`) and runs it (`sf agent test run`), failing if any topic/action assertion — or any output validation on a case that set an expectedOutcome — does not pass. Requires the target agent to be published and activated first (see prepare_agents); the quoting assistant is not published for now (todo 538), so use agent billing. Not part of prepare_agents; run only on demand or in CI after activation.

**Class:** `tasks.rlm_test_agents.TestAgents`

**Options:**

- `agent`: `quoting-assistant`

---

### `test_quoting_assistant`

**Description:** Convenience alias for `test_agents -o agent quoting-assistant`. Runs the Quoting Assistant (RLM_Quoting_Assistant) Agentforce CLI Testing Center specs on demand against a published and activated agent. Cannot run for now, because fresh builds do not publish RLM_Quoting_Assistant (todo 538).

**Class:** `tasks.rlm_test_agents.TestAgents`

**Options:**

- `agent`: `quoting-assistant`

---

### `update_product_fulfillment_decomp_rules`

**Description:** Re-save every ProductFulfillmentDecompRule in the org after the DRO load. Written for a 260 bug (ExecuteOnRuleId not created on INSERT) that 264 no longer has; on 264 it changes nothing on a fresh load, but it still corrects SourceIdentifier values an earlier mfg-dro load left behind. See scripts/apex/updateProductFulfillmentDecompRules.apex.

**Class:** `cumulusci.tasks.apex.anon.AnonymousApexTask`

**Options:**

- `path`: `scripts/apex/updateProductFulfillmentDecompRules.apex`

---

### `validate_billing_structure`

**Description:** Fail and name every BillingTreatment that has no BillingPolicyId. prepare_billing runs it before activate_billing_records; run it yourself after a load by hand.

**Class:** `cumulusci.tasks.apex.anon.AnonymousApexTask`

**Options:**

- `path`: `scripts/apex/validateBillingStructure.apex`

---

### `validate_cml`

**Description:** Validate CML file structure, annotations, and ESC association coverage

**Class:** `tasks.rlm_cml.ValidateCML`

---

### `validate_expression_set`

**Description:** Validate an expression set definition or overlay JSON against the BRE schema (enums, required keys, duplicate params, sequence/placement). No org needed. Auto-detects overlay vs definition; pass kind to force.

**Class:** `tasks.rlm_expression_set_connect.ValidateExpressionSet`

**Options:**

- `file`: `None`
- `kind`: `None`
- `strict`: `False`

---

### `validate_multicurrency_rates`

**Description:** Validate the multicurrency usage-rating configuration, scoped to the QuantumBit usage SKUs. Design-time checks (all 7 expected CURRENCY units exist, every RateCardEntry has a RateUnitOfMeasure, every Tier RateCardEntry has a tier adjustment, no Pack product carries a ProductUsageResourcePolicy, every ProductUsageResource is rated, every currency-denominated entry covers all 7 currencies) plus runtime checks (AssetRateCardEntry currency alignment, and per-asset entitlement shape compared across assets of the same product) which self-skip when no assets exist. Offline equivalent: python tests/test_qb_multicurrency_data.py

**Class:** `tasks.rlm_apex_file.FileBasedAnonymousApexTask`

**Options:**

- `path`: `scripts/apex/validateMulticurrencyRates.apex`

---

### `validate_setup`

**Description:** Validate the local developer setup for rlm-base-dev. Checks Python, CumulusCI, Salesforce CLI, SFDMU plugin version (v5.6.4+ required), Node.js, Robot Framework, SeleniumLibrary, webdriver-manager, Chrome/Chromium, ChromeDriver, Playwright for the browser setup scripts (.venv-ui), and, as warnings only, urllib3 and the pr_gate.py gate interpreter. When auto_fix=true the SFDMU plugin is automatically installed or updated to the required version; when auto_fix_robot=true (the default) missing Robot packages, or selenium below 4.10, are installed from robot/requirements.txt with pipx runpip. Playwright that is missing or does not work fails the check, which says what to do: the command to run, or, when RLM_SETUP_UI_PYTHON or a Chrome setting is in the way, what to change. auto_fix_ui=true creates .venv-ui with Playwright and its browser (default false). require_ui=false makes that failure a warning; step 3 of prepare_core and the build harness pass it, so a build goes on when the environment is missing. A broken one still stops the two browser steps. A repair that auto_fix_ui=true asked for and that fails is a failure with either value of require_ui. Pass -o auto_fix false -o auto_fix_robot false to only check. Run without an org: cci task run validate_setup

**Class:** `tasks.rlm_validate_setup.ValidateSetup`

**Options:**

- `auto_fix`: `True`
- `auto_fix_robot`: `True`
- `auto_fix_ui`: `False`
- `require_ui`: `True`
- `required_sfdmu_version`: `5.6.4`
- `fail_on_error`: `True`

---

### `verify_personas_org_wide_defaults`

**Description:** Post-set verification: asserts the persona Org-Wide Defaults actually landed (raises if any present object's internal/external sharing model does not match the expected spec). Objects absent on the target org shape are skipped, matching set_personas_org_wide_defaults' shape tolerance.

**Class:** `tasks.rlm_sharing.AssertSObjectOWDs`

**Options:**

- `org_wide_defaults`: `[{'api_name': 'Account', 'internal_sharing_model': 'ReadWrite', 'external_sharing_model': 'Private'}, {'api_name': 'A...`

---

### `verify_quote_to_cash`

**Description:** Opt-in check that a built org can carry a transaction from quote to cash. Runs the Transaction Data Harness `cli quote-to-cash` command: one quote on a billing-ready account through order, activation, a Posted invoice, a credit memo and a payment, both applied, then the read-only balance checks of `cli verify`. Fails when a scenario stops short of payment_applied, creates no credit memo or payment of its own, a check fails, or no balance was checked. Writes records, and Posted invoices cannot be deleted, so it is in no flow. Runbook: docs/guides/quote-to-cash-runbook.md.

**Class:** `tasks.rlm_quote_to_cash.VerifyQuoteToCash`

---

### `wait_for_org_readiness`

**Description:** Wait until the decision table refreshes and the Product Catalog search index build that prepare_rlm_org queued have finished, polling every poll_seconds (default 10). Until both finish the catalog cannot be browsed and Place Sales Transaction refuses products with "Could not find product with ID". Waits on the tables named in the refresh_dt_* steps of refresh_all_decision_tables for the current flags (read from the flow and its when: conditions). Its sync_pricing_data step names no tables, so a table only that step refreshes (one you mapped to a pricing recipe yourself) is not waited on until you add it to the list of a refresh_dt_* step that runs for your flags. A table missing from the org or not Active is logged and skipped, as the refresh skips it, and if none is left the task fails. Done when, in the same check, every one of those tables is built in this org with no refresh running and none Stale or Failed, and the search index has no build in flight and its newest build finished in this org completed and is on the active snapshot (one completed on a snapshot not active yet is waited on). Only builds finished after rebuild_search_index's last request count (it saves the time in the CCI org config), so on a rerun an earlier build neither passes nor fails the wait. Fails at once on a failed index build, after two minutes if no index build is running or finished, after five minutes if tables are still pending with no refresh running and nothing changing, and after timeout_seconds (default 1200) naming what is still pending. A refresh status it does not recognise counts as running. Retries connection errors and HTTP 5xx. Changes nothing. Last step of prepare_rlm_org, on every build: it reads RLM_DecisionTableManagerController, which deploy_post_build_support deploys.

**Class:** `tasks.rlm_wait_for_org_readiness.WaitForOrgReadiness`

---

### `wait_for_search_index`

**Description:** Wait until the Product Catalog search index is ready: no build in flight, and the newest build finished in this org completed and is on the active snapshot (read from the build logs, as wait_for_org_readiness does; no decision table is read). Returns at once when it is. Fails at once on a failed index build, after two minutes if no index build is running or finished, and after timeout_seconds (900 here), saying what it read and what to run. Runs before configure_product_discovery_settings when index_and_search is on. Changes nothing.

**Class:** `tasks.rlm_wait_for_org_readiness.WaitForOrgReadiness`

**Options:**

- `search_index_only`: `True`
- `timeout_seconds`: `900`

---

### `wait_for_snapshot_org_readiness`

**Description:** wait_for_org_readiness for an org created from a snapshot: waits on every table prepare_snapshot_org refreshes, which adds the two qualification tables. A task of its own, because the build harness runs each step by name and refuses options set on the step.

**Class:** `tasks.rlm_wait_for_org_readiness.WaitForOrgReadiness`

**Options:**

- `refresh_flow`: `prepare_snapshot_org`

---

## UX Personalization

*2 task(s)*

### `assemble_and_deploy_ux`

**Description:** Assembles feature-conditional UX metadata (flexipages, layouts, applications, profiles) from base templates and YAML patch files in templates/. Writes assembled SFDX-format output to unpackaged/post_ux/ (git-tracked) and deploys in a single sf project deploy start call. Supports granular invocation via metadata_type and metadata_name options for development and debugging. Thin wrapper over scripts/ux/; drift capture and writeback run without CCI via python scripts/ux/ux_tool.py (capture-drift, apply-drift).

**Class:** `tasks.rlm_ux_assembly.AssembleAndDeployUX`

---

### `reorder_app_launcher`

**Description:** Applies a priority order to the App Launcher. The Python task queries all AppMenuItem records via the Salesforce REST API (SOQL), builds a priority-ordered ApplicationId list (priority_app_labels first, remaining apps after in their current relative order), and passes the list to a Robot Framework test. The Robot test navigates to the Lightning home page and calls Aura AppLauncherController/saveOrder via synchronous XHR — no modal or DOM scraping required. Required on Trialforce-based orgs where the Metadata API cannot deploy an AppSwitcher containing managed ConnectedApp or Network entries and AppMenuItem.SortOrder is platform read-only via all other APIs. Fails when an app that this build deploys (Revenue Cloud, Billing or Collections, by the project's flags) is not there under its label; another listed app that the org lacks is a warning.

**Class:** `tasks.rlm_reorder_app_launcher.ReorderAppLauncher`

**Options:**

- `suite`: `robot/rlm-base/tests/setup/reorder_app_launcher.robot`
- `outputdir`: `robot/rlm-base/results`

---

## Uncategorized

*20 task(s)*

### `create_partner_central`

**Description:** Create Partner Central Community

**Class:** `cumulusci.tasks.salesforce.CreateCommunity`

**Options:**

- `name`: `rlm`
- `description`: `RLM Partner Digital Experience`
- `template`: `Partner Central (Enhanced)`
- `url_path_prefix`: `partners`
- `skip_existing`: `True`

---

### `create_payments_webhook`

**Description:** Create Salesforce Payments Webhook

**Class:** `cumulusci.tasks.salesforce.CreateCommunity`

**Options:**

- `name`: `Payments Webhook`
- `description`: `RLM Salesforce Payments Webhook`
- `template`: `Build Your Own (LWR)`
- `url_path_prefix`: `sfpwebhook`
- `skip_existing`: `True`

---

### `deploy_docgen_odt_seed`

**Description:** Seed-insert minimal OmniDataTransform shell records (RLMQuoteExtractBasic, RLMQuoteTransformBasic, RLMQuoteProposalExtract, RLMQuoteProposalTransform) before the full DocGen deploy. Salesforce rejects INSERT of ODTs that reference custom formula fields in inputFieldName (-692085439) but accepts UPDATE of existing records. This step creates the ODT stubs so the subsequent deploy_post_docgen runs as an UPDATE.

**Class:** `cumulusci.tasks.salesforce.Deploy`

**Options:**

- `path`: `unpackaged/pre_docgen`

---

### `deploy_docgen_qli_fields`

**Description:** Deploy RLM_ProductName__c formula field on QuoteLineItem before the main DocGen metadata deploy. The OmniDataTransform records reference this field in inputFieldName; Salesforce validates field existence on INSERT (fresh org), so it must exist before the ODTs are deployed. QuoteLineItem has no object-meta.xml, so the whole directory is safe to deploy early.

**Class:** `cumulusci.tasks.salesforce.Deploy`

**Options:**

- `path`: `unpackaged/post_docgen/objects/QuoteLineItem`

---

### `deploy_docgen_seller_fields`

**Description:** Deploy RLM_Seller_*__c, RLM_Account_Name__c, and RLM_Sales_Rep_Name__c formula fields on Quote before the main DocGen metadata deploy. The OmniDataTransform records reference these custom fields by name; Salesforce validates field existence on INSERT (fresh org), so the fields must exist before the ODTs are deployed. Targets only the Quote fields subdirectory to avoid the Quote object-meta.xml action overrides, which reference flexipages not yet deployed at this stage.

**Class:** `cumulusci.tasks.salesforce.Deploy`

**Options:**

- `path`: `unpackaged/post_docgen/objects/Quote/fields`

---

### `deploy_post_approvals`

**Description:** Deploy Advanced Approvals metadata: Quote/QuoteLineItem/OrderItem fields, RLM_Payment_Terms GVS, PathAssistant, quickAction, flows (RLM_Quote_Smart_Approval, RLM_Quote_Approval_Data, and RLM_AA_Reset_Quote_Status, which resets the quote status on recall or cancel), Apex class, and permission sets. The two EmailTemplatePage FlexiPages (RLM_Quote_Discount_Approval_Template, RLM_Quote_Payment_Terms_Approval_Template) are excluded via .forceignore — EmailTemplatePage type cannot be deployed via Metadata API (platform restriction); Lightning Email Templates are created separately by create_approval_email_templates.

**Class:** `cumulusci.tasks.salesforce.Deploy`

**Options:**

- `path`: `unpackaged/post_approvals`

---

### `deploy_post_billing`

**Description:** Deploy Billing Metadata

**Class:** `cumulusci.tasks.salesforce.Deploy`

**Options:**

- `path`: `unpackaged/post_billing`

---

### `deploy_post_commerce`

**Description:** Deploy Commerce Metadata (e.g. Commerce decision table flows). Run deploy_post_build_support first; the Commerce refresh flow calls RLM_Refresh_Decision_Tables_Bulk

**Class:** `cumulusci.tasks.salesforce.Deploy`

**Options:**

- `path`: `unpackaged/post_commerce`

---

### `deploy_post_constraints`

**Description:** Deploy Constraints Metadata

**Class:** `cumulusci.tasks.salesforce.Deploy`

**Options:**

- `path`: `unpackaged/post_constraints`

---

### `deploy_post_docgen`

**Description:** Deploy Document Generation Metadata

**Class:** `cumulusci.tasks.salesforce.Deploy`

**Options:**

- `path`: `unpackaged/post_docgen`

---

### `deploy_post_payments_settings`

**Description:** Deploy Payments Settings

**Class:** `cumulusci.tasks.salesforce.Deploy`

**Options:**

- `path`: `unpackaged/post_payments_settings`

---

### `deploy_post_payments_site`

**Description:** Deploy Payments site settings only. The site's siteAdmin and siteGuestRecordDefaultOwner must name a user in the target org, so the deploy package gets the running user's username in place of the repo's placeholder; no repo file is written.

**Class:** `cumulusci.tasks.salesforce.Deploy`

**Options:**

- `path`: `unpackaged/post_payments/sites`
- `transforms`: `[{'transform': 'find_replace', 'options': {'patterns': [{'find': 'payments-site-admin@example.com', 'inject_username'...`

---

### `deploy_post_prm`

**Description:** Deploy Partner Relationship Management Metadata (with approvals, partners also get read access to the approval fields and the quote page's line approval column; with quote_est_tax and tax, read access to the estimated-tax fields; see unpackaged/post_prm/README.md)

**Class:** `tasks.rlm_community.DeployNetworkMetadataWithFragments`

**Options:**

- `path`: `unpackaged/post_prm`
- `network_name`: `rlm`
- `placeholder_email`: `rlm-network-sender@example.com`
- `flag`: `quote_est_tax,tax`
- `require_on`: `SELECT COUNT() FROM FieldDefinition WHERE EntityDefinition.QualifiedApiName = 'Quote' AND QualifiedApiName = 'TotalPr...`
- `fragments`: `[{'path': 'permissionsets/RLM_Partner_Community_User_Perm_Set.permissionset', 'marker': '<!-- QUOTE_EST_TAX_GRANTS --...`

---

### `deploy_post_procedureplans`

**Description:** Deploy Procedure Plans Metadata

**Class:** `cumulusci.tasks.salesforce.Deploy`

**Options:**

- `path`: `unpackaged/post_procedureplans`

---

### `deploy_post_tso`

**Description:** Deploy Trialforce Source Org Metadata (App Launcher order is applied separately by reorder_app_launcher in prepare_ux, not here)

**Class:** `cumulusci.tasks.salesforce.Deploy`

**Options:**

- `path`: `unpackaged/post_tso`

---

### `enable_analytics_replication`

**Description:** Enable CRM Analytics via browser automation (Robot/Selenium, clicks "Enable CRM Analytics" on InsightsSetupGettingStarted/home; VF iframe approach removed in 262)

**Class:** `tasks.rlm_analytics.EnableAnalyticsReplication`

**Options:**

- `suite`: `robot/rlm-base/tests/setup/enable_analytics.robot`
- `outputdir`: `robot/rlm-base/results`

---

### `ensure_pricing_schedules`

**Description:** Ensure pricing schedules exist before expression sets

**Class:** `tasks.rlm_repair_pricing_schedules.EnsurePricingSchedules`

**Options:**

- `disable_settings_path`: `tasks/resources/pricing_settings_disable`
- `enable_settings_path`: `unpackaged/pre/2_settings/IndustriesPricing.settings-meta.xml`

---

### `robot`

**Options:**

- `suites`: `robot/rlm-base/tests`
- `options`: `{'outputdir': 'robot/rlm-base/results'}`

---

### `robot_testdoc`

**Options:**

- `path`: `robot/rlm-base/tests`
- `output`: `robot/rlm-base/doc/rlm-base_tests.html`

---

### `run_tests`

**Options:**

- `required_org_code_coverage_percent`: `75`

---
