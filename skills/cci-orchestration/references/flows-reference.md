# CCI Flows Reference

> **Auto-generated** by `scripts/ai/generate_cci_reference.py` from `cumulusci.yml`.  
> Do not edit manually — re-run the script after changing `cumulusci.yml`.

**57 flows** across **6 groups**.

---

## Contents

- [Data Maintenance](#data-maintenance)
- [Data Management - Extract](#data-management---extract)
- [Data Management - Idempotency](#data-management---idempotency)
- [RLM Administration](#rlm-administration)
- [Revenue Lifecycle Management](#revenue-lifecycle-management)
- [UX Personalization](#ux-personalization)

## Data Maintenance

### `purge_recycle_bin`

Permanently purges the whole Recycle Bin, every object, without a preview, on scratch orgs only. On any other org this flow skips its step and purges nothing, although CumulusCI still reports the flow as completed. It exists for the build (prepare_rlm_org step 35). To look first, or to purge any other org, run the empty_recycle_bin task: it previews, and purges with -o execute true. The scratch-org guard is on this flow's own step, because CumulusCI ignores a condition on a flow step.

**Steps:**

1. **task** `empty_recycle_bin`  `when: org_config.scratch`
   - `execute`: `True`

---

## Data Management - Extract

### `run_qb_extracts`

Run all QB data extract tasks (org → CSV). Use --org to specify source org.

**Steps:**

1. **task** `extract_qb_pcm_data`
2. **task** `extract_qb_pricing_data`
3. **task** `extract_qb_dro_data`
4. **task** `extract_qb_clm_data`
5. **task** `extract_qb_rating_data`
6. **task** `extract_qb_rating_entitlements_data`
7. **task** `extract_qb_rates_data`
8. **task** `extract_qb_transactionprocessingtypes_data`
9. **task** `extract_qb_guidedselling_products_data`
10. **task** `extract_qb_tax_data`  `when: project_config.project__custom__tax and project_config.project__custom__qb`
11. **task** `extract_qb_billing_data`  `when: project_config.project__custom__billing and project_config.project__custom__qb`
12. **task** `extract_qb_prm_data`  `when: project_config.project__custom__prm and project_config.project__custom__qb`
13. **task** `extract_qb_approvals_data`  `when: project_config.project__custom__qb and project_config.project__custom__approvals`
14. **task** `extract_qb_prm_pricing_data`  `when: project_config.project__custom__prm and project_config.project__custom__prm_pricing and project_config.project__custom__qb`
15. **task** `extract_qb_price_revision_data`

---

## Data Management - Idempotency

### `run_mfg_idempotency_tests`

Run the manufacturing data idempotency tests (load twice, assert no new records): mfg-pcm, mfg-pricing, mfg-tax, mfg-billing, mfg-dro, mfg-rebates, mfg-guidedselling-products and mfg-aaf. Use --org to specify an org that holds the manufacturing data. Steps 3 to 9 run only with the flags that load their plans, so set the flags the org was built with. Step 5 sets the filtered ledger rules Active again after the billing test; if that test fails, the flow stops before it, so run activate_ledger_rule_filters by hand.

**Steps:**

1. **task** `test_mfg_pcm_idempotency`
2. **task** `test_mfg_pricing_idempotency`
3. **task** `test_mfg_tax_idempotency`  `when: project_config.project__custom__tax and project_config.project__custom__mfg`
4. **task** `test_mfg_billing_idempotency`  `when: project_config.project__custom__billing and project_config.project__custom__mfg`
5. **task** `activate_ledger_rule_filters`  `when: project_config.project__custom__billing and project_config.project__custom__mfg`
6. **task** `test_mfg_dro_idempotency`  `when: project_config.project__custom__dro and project_config.project__custom__mfg`
7. **task** `test_mfg_rebates_idempotency`  `when: project_config.project__custom__mfg_rebates`
8. **task** `test_mfg_guidedselling_products_idempotency`  `when: project_config.project__custom__mfg_guidedselling`
9. **task** `test_mfg_aaf_idempotency`  `when: project_config.project__custom__mfg_aaf and project_config.project__custom__mfg`

---

### `run_q3_idempotency_tests`

Run all Q3 data idempotency tests (load twice, assert no new records). Use --org to specify a feature-complete q3 org (q3-dro needs DRO; q3-tax/q3-billing need the qb-tax/qb-billing data loaded).

**Steps:**

1. **task** `test_q3_pcm_idempotency`
2. **task** `test_q3_pricing_idempotency`
3. **task** `test_q3_rating_idempotency`
4. **task** `test_q3_rating_entitlements_idempotency`
5. **task** `test_q3_rates_idempotency`
6. **task** `test_q3_dro_idempotency`
7. **task** `test_q3_tax_idempotency`  `when: project_config.project__custom__tax and project_config.project__custom__q3`
8. **task** `test_q3_billing_idempotency`  `when: project_config.project__custom__billing and project_config.project__custom__tax and project_config.project__custom__q3`

---

### `run_qb_idempotency_tests`

Run all QB data idempotency tests (load twice, assert no new records). Use --org to specify target org. The billing test leaves the filtered ledger rules Inactive: run activate_ledger_rule_filters afterwards.

**Steps:**

1. **task** `test_qb_pcm_idempotency`
2. **task** `test_qb_pricing_idempotency`
3. **task** `test_qb_price_revision_idempotency`
4. **task** `test_qb_dro_idempotency`
5. **task** `test_qb_clm_idempotency`
6. **task** `test_qb_rating_idempotency`
7. **task** `test_qb_rating_entitlements_idempotency`
8. **task** `test_qb_rates_idempotency`
9. **task** `test_qb_transactionprocessingtypes_idempotency`
10. **task** `test_qb_guidedselling_products_idempotency`
11. **task** `test_qb_tax_idempotency`  `when: project_config.project__custom__tax and project_config.project__custom__qb`
12. **task** `test_qb_billing_idempotency`  `when: project_config.project__custom__billing and project_config.project__custom__qb`
13. **task** `test_qb_prm_idempotency`  `when: project_config.project__custom__prm and project_config.project__custom__qb`
14. **task** `test_qb_approvals_idempotency`  `when: project_config.project__custom__qb and project_config.project__custom__approvals`
15. **task** `test_qb_prm_pricing_idempotency`  `when: project_config.project__custom__prm and project_config.project__custom__prm_pricing and project_config.project__custom__qb`

---

## RLM Administration

### `stamp_git_commit`

Stamp the build's provenance into the org: a history record and RLM_Build_Info__mdt.Latest (flow_name prepare_rlm_org). A one-step flow so the build harness can run it by name.

**Steps:**

1. **task** `stamp_git_commit`
   - `flow_name`: `prepare_rlm_org`

---

### `stamp_snapshot_org`

Stamp a repaired snapshot org with a history-only build record (flow_name prepare_snapshot_org); Latest keeps naming the build the snapshot came from. A one-step flow so the build harness can run it by name.

**Steps:**

1. **task** `stamp_git_commit`
   - `flow_name`: `prepare_snapshot_org`
   - `history_only`: `True`

---

## Revenue Lifecycle Management

### `assign_feature_permission_sets`

Assign feature-gated permission sets, and the Unified Catalog groups every build, after PSGs are updated

**Steps:**

1. **task** `assign_org_access`  `when: project_config.project__custom__einstein`
   - `access_set`: `einstein_permission_sets`
2. **task** `assign_org_access`  `when: project_config.project__custom__einstein and org_config.org_type != "Developer Edition"`
   - `access_set`: `einstein_enterprise_permission_sets`
3. **task** `assign_org_access`
   - `access_set`: `unified_catalog_groups`

---

### `assign_feature_psls`

Assign feature-gated permission set licenses, and the Analytics and template org licenses every build, after pre-deploy metadata is in place

**Steps:**

1. **task** `assign_org_access`  `when: project_config.project__custom__clm`
   - `access_set`: `clm_licenses`
2. **task** `assign_org_access`  `when: project_config.project__custom__einstein`
   - `access_set`: `einstein_licenses`
3. **task** `assign_org_access`
   - `access_set`: `analytics_licenses`
4. **task** `assign_org_access`
   - `access_set`: `tso_licenses`
   - `tolerant`: `True`

---

### `check_org_readiness`

Post-spin readiness, read-only: every decision table's freshness verdict (a table whose last full sync predates the org reads Stale: never built here), whether the search index was built in this org, and with billing and either qb or mfg on whether the filtered ledger rules are Active with their filter rows. Run it on a Trialforce-spun org after refresh_all_decision_tables and rebuild_search_index, allowing a few minutes for the index build. In Release 264 a refresh within a day of the template's full sync can run incremental and leave a table Stale (never built here); the refresh tasks send a non-incremental request and cannot force a full one; the platform chooses the type unless an admin turns on Refresh Type Auto-Selection Override (Setup, Decision Tables, Settings), which hands the choice back to the request (not measured on a spun org). Rerun more than a day after the template's last full sync. Every step reports; to fail on a not-ready result pass each step's strict option, e.g. -o check_decision_table_freshness__param1 strict -o check_search_index_readiness__strict true -o activate_ledger_rule_filters__param1 check,strict.

**Steps:**

1. **task** `check_decision_table_freshness`
2. **task** `check_search_index_readiness`
3. **task** `activate_ledger_rule_filters`  `when: project_config.project__custom__billing and (project_config.project__custom__qb or project_config.project__custom__mfg)`
   - `param1`: `check`

---

### `deploy_post_prm_pricing`

Deploy and configure the PRM pricing bundle in dependency order so context resources and recipe mappings exist before expression set deploy.

**Steps:**

1. **task** `deploy_post_prm_pricing_objects`  `when: project_config.project__custom__prm and project_config.project__custom__prm_pricing`
2. **task** `deactivate_changed_post_prm_pricing_decision_tables`  `when: project_config.project__custom__prm and project_config.project__custom__prm_pricing`
3. **task** `deploy_post_prm_pricing_decision_tables`  `when: project_config.project__custom__prm and project_config.project__custom__prm_pricing`
4. **task** `configure_pricing_recipe_table_mappings`  `when: project_config.project__custom__prm and project_config.project__custom__prm_pricing`
5. **task** `apply_context_prm_pricing`  `when: project_config.project__custom__prm and project_config.project__custom__prm_pricing`
6. **task** `deploy_post_prm_pricing_expression_sets`  `when: project_config.project__custom__prm and project_config.project__custom__prm_pricing`
7. **task** `deploy_post_prm_pricing_flows`  `when: project_config.project__custom__prm and project_config.project__custom__prm_pricing`
8. **task** `deploy_post_prm_pricing_permissionsets`  `when: project_config.project__custom__prm and project_config.project__custom__prm_pricing`

---

### `extend_context_definitions`

**Steps:**

1. **task** `enable_clm_context_service`  `when: project_config.project__custom__clm`
2. **task** `extend_context_definitions_concurrent`
3. **task** `apply_context_contract_pricing`

---

### `extract_rating`

Extract rating and rates data from an org into CSV files

**Steps:**

1. **task** `extract_qb_rating_data`
2. **task** `extract_qb_rating_entitlements_data`
3. **task** `extract_qb_rates_data`

---

### `load_clm_data_prod`

Complete CLM data load for a non-scratch (production-style) org: the qb-clm plan, then the DocumentClauseSet rows. Not part of any build flow, and unlike prepare_clm it ignores the clm and clm_data flags. insert_clm_clause_sets uses the REST API and resolves categories per org, so it needs no prod variant.

**Steps:**

1. **task** `insert_clm_data_prod`
2. **task** `insert_clm_clause_sets`

---

### `prepare_agents`

**Steps:**

1. **task** `assign_org_access`  `when: project_config.project__custom__agents`
   - `access_set`: `agents_groups`
2. **task** `deploy_agents_settings`  `when: project_config.project__custom__agents`
3. **task** `deploy_agent_classes`  `when: project_config.project__custom__agents`
4. **task** `deploy_agent_flows`  `when: project_config.project__custom__agents`
5. **task** `deactivate_agents`  `when: project_config.project__custom__agents`
6. **task** `deploy_agents`  `when: project_config.project__custom__agents`
7. **task** `publish_agents`  `when: project_config.project__custom__agents`
8. **task** `activate_agents`  `when: project_config.project__custom__agents`
9. **task** `deploy_agent_permission_sets`  `when: project_config.project__custom__agents`
10. **task** `assign_permission_sets`  `when: project_config.project__custom__agents`
   - `api_names`: `['RLM_QuotingAgent', 'RLM_QuotingAssistant', 'RLM_BillingEmployeeAgent', 'RLM_ApprovalAgent']`
11. **task** `deploy_agent_access`  `when: project_config.project__custom__agents`
12. **task** `assign_permission_sets`  `when: project_config.project__custom__agents`
   - `api_names`: `['RLM_AgentAccess', 'RLM_AgentAccessAdmin']`

---

### `prepare_analytics`

**Steps:**

1. **task** `enable_analytics_replication`  `when: project_config.project__custom__analytics`

---

### `prepare_approvals`

**Steps:**

1. **task** `deploy_post_approvals`  `when: project_config.project__custom__approvals`
2. **task** `create_approval_email_templates`  `when: project_config.project__custom__approvals`
3. **task** `assign_permission_sets`  `when: project_config.project__custom__approvals`
   - `api_names`: `['RLM_Approvals']`
4. **task** `insert_qb_approvals_data`  `when: (project_config.project__custom__qb or project_config.project__custom__mfg) and project_config.project__custom__approvals`
5. **task** `assign_permission_sets`  `when: project_config.project__custom__approvals and project_config.project__custom__tso`
   - `api_names`: `['RLM_ApprovalStatusEdit']`

---

### `prepare_approvals_pricing`

Add the approval context tags and pricing steps to an org that is already built. Needs the approvals flag on (otherwise both steps are skipped) and the approval fields in the org (prepare_approvals). Not part of prepare_rlm_org, whose steps 18 and 19 do the same before the default pricing procedure is first activated. Safe to rerun.

**Steps:**

1. **task** `apply_context_approvals`  `when: project_config.project__custom__approvals`
2. **task** `apply_approval_flags_overlay`  `when: project_config.project__custom__approvals`

---

### `prepare_billing`

**Steps:**

1. **task** `deploy_post_billing`  `when: project_config.project__custom__billing`
2. **task** `insert_billing_data`  `when: project_config.project__custom__billing and not project_config.project__custom__refresh and project_config.project__custom__qb`
3. **task** `insert_q3_billing_data`  `when: project_config.project__custom__billing and project_config.project__custom__tax and not project_config.project__custom__refresh and project_config.project__custom__qb and project_config.project__custom__q3`
4. **task** `insert_mfg_billing_data`  `when: project_config.project__custom__billing and not project_config.project__custom__refresh and project_config.project__custom__mfg`
5. **task** `create_sequence_policies`  `when: project_config.project__custom__billing and not project_config.project__custom__refresh and project_config.project__custom__qb`
6. **task** `create_sequence_policies`  `when: project_config.project__custom__billing and not project_config.project__custom__refresh and project_config.project__custom__mfg`
   - `plan_dir`: `datasets/sfdmu/mfg/en-US/mfg-billing`
7. **task** `activate_flow`  `when: project_config.project__custom__billing`
   - `developer_names`: `RLM_Order_to_Billing_Schedule_Flow`
8. **task** `activate_default_payment_term`  `when: project_config.project__custom__billing`
9. **task** `validate_billing_structure`  `when: project_config.project__custom__billing and not project_config.project__custom__refresh and (project_config.project__custom__qb or project_config.project__custom__mfg)`
10. **task** `activate_billing_records`  `when: project_config.project__custom__billing`
11. **task** `enable_timeline`  `when: project_config.project__custom__billing_ui and not project_config.project__custom__tso`
12. **task** `deploy_billing_id_settings`  `when: project_config.project__custom__billing`
13. **task** `deploy_billing_template_settings`  `when: project_config.project__custom__billing`
14. **task** `create_default_invoice_email_template`  `when: project_config.project__custom__billing`
15. **task** `deploy_billing_email_template_settings`  `when: project_config.project__custom__billing`
16. **task** `deploy_post_billing_ui`  `when: project_config.project__custom__billing_ui`
17. **task** `assign_permission_sets`  `when: project_config.project__custom__billing_ui`
   - `api_names`: `['RLM_BillingUI', 'RLM_BillingUIAssetAttributes', 'RLM_CollectionsDashboard']`
18. **task** `apply_context_billing_order`  `when: project_config.project__custom__billing and project_config.project__custom__billing_ui`
19. **task** `activate_ledger_rule_filters`  `when: project_config.project__custom__billing and not project_config.project__custom__refresh and (project_config.project__custom__qb or project_config.project__custom__mfg)`
   - `param1`: `strict`
20. **task** `recalculate_billing_psg_after_settings`  `when: project_config.project__custom__billing`
21. **task** `create_invoice_schedulers`  `when: project_config.project__custom__billing and not project_config.project__custom__refresh`
22. **task** `seed_billing_arrangement_sample`  `when: project_config.project__custom__billing and project_config.project__custom__qb and project_config.project__custom__tax and project_config.project__custom__sample_data and not project_config.project__custom__refresh`
23. **flow** `prepare_billing_portal`
24. **task** `activate_ledger_rule_filters`  `when: project_config.project__custom__billing and project_config.project__custom__refresh and (project_config.project__custom__qb or project_config.project__custom__mfg)`

---

### `prepare_billing_portal`

Create Self-Service Billing Portal community and optionally deploy site content. Every step is gated on both billing and billing_portal, so with billing false this flow is a no-op. When billing and billing_portal are both true, creates the community; when billing_portal_deploy is also true, deploys unpackaged/post_billing_portal (the deploy package carries the Network's own sender address) before publishing. When billing_portal_deploy is true and the sample data its account needs is loaded (qb, tax, sample_data, not refresh), it then creates a sample portal user and assigns it the Billing Experience Cloud User license and permission set.

**Steps:**

1. **task** `create_billing_portal`  `when: project_config.project__custom__billing and project_config.project__custom__billing_portal`
3. **task** `deploy_post_billing_portal`  `when: project_config.project__custom__billing and project_config.project__custom__billing_portal and project_config.project__custom__billing_portal_deploy`
5. **task** `publish_community`  `when: project_config.project__custom__billing and project_config.project__custom__billing_portal`
   - `name`: `Billing Portal`
6. **task** `create_billing_portal_sample_user`  `when: project_config.project__custom__billing and project_config.project__custom__billing_portal and project_config.project__custom__billing_portal_deploy and project_config.project__custom__qb and project_config.project__custom__tax and project_config.project__custom__sample_data and not project_config.project__custom__refresh`
7. **task** `assign_org_access`  `when: project_config.project__custom__billing and project_config.project__custom__billing_portal and project_config.project__custom__billing_portal_deploy and project_config.project__custom__qb and project_config.project__custom__tax and project_config.project__custom__sample_data and not project_config.project__custom__refresh`
   - `access_set`: `billing_portal_licenses`
   - `user_alias`: `billport`
8. **task** `assign_org_access`  `when: project_config.project__custom__billing and project_config.project__custom__billing_portal and project_config.project__custom__billing_portal_deploy and project_config.project__custom__qb and project_config.project__custom__tax and project_config.project__custom__sample_data and not project_config.project__custom__refresh`
   - `access_set`: `billing_portal_permission_sets`
   - `user_alias`: `billport`

---

### `prepare_clm`

**Steps:**

1. **task** `insert_clm_data`  `when: project_config.project__custom__clm and project_config.project__custom__clm_data`
2. **task** `insert_clm_clause_sets`  `when: project_config.project__custom__clm and project_config.project__custom__clm_data`

---

### `prepare_collections`

**Steps:**

1. **task** `deactivate_collections_case_matrix`  `when: project_config.project__custom__collections`
2. **task** `deploy_post_collections`  `when: project_config.project__custom__collections`
3. **task** `seed_collections_case_matrix`  `when: project_config.project__custom__collections`
4. **task** `deploy_collections_case_flow`  `when: project_config.project__custom__collections`
5. **task** `assign_permission_sets`  `when: project_config.project__custom__collections`
   - `api_names`: `['RLM_CollectionsUI']`

---

### `prepare_constraints`

**Steps:**

1. **task** `deploy_post_constraints`  `when: project_config.project__custom__constraints`
2. **task** `insert_qb_transactionprocessingtypes_data`  `when: project_config.project__custom__constraints or project_config.project__custom__constraints_data`
3. **task** `assign_permission_sets`  `when: project_config.project__custom__constraints`
   - `api_names`: `['RLM_Constraints']`
4. **task** `apply_context_constraint_engine_node_status`  `when: project_config.project__custom__constraints`
5. **task** `enable_constraints_settings`  `when: project_config.project__custom__constraints_data`
6. **task** `validate_cml`  `when: project_config.project__custom__constraints_data and project_config.project__custom__qb`
   - `data_dirs`: `datasets/constraints/qb/Server2,datasets/constraints/qb/QuantumBitBundle`
7. **task** `import_cml`  `when: project_config.project__custom__constraints_data and project_config.project__custom__qb`
   - `data_dir`: `datasets/constraints/qb/Server2`
   - `dataset_dirs`: `datasets/sfdmu/qb/en-US/qb-pcm`
8. **task** `import_cml`  `when: project_config.project__custom__constraints_data and project_config.project__custom__qb`
   - `data_dir`: `datasets/constraints/qb/QuantumBitBundle`
   - `dataset_dirs`: `datasets/sfdmu/qb/en-US/qb-pcm`
9. **task** `manage_expression_sets`  `when: project_config.project__custom__constraints_data and project_config.project__custom__qb`
   - `operation`: `deactivate_versions`
   - `version_full_names`: `QuantumBitBundle_V1,Server2_V1`
10. **task** `manage_expression_sets`  `when: project_config.project__custom__constraints_data and project_config.project__custom__qb`
   - `operation`: `activate_versions`
   - `version_full_names`: `Server2_V1,QuantumBitBundle_V1`
11. **task** `validate_cml`  `when: project_config.project__custom__constraints_data and project_config.project__custom__mfg`
   - `data_dirs`: `datasets/constraints/mfg/genSet,datasets/constraints/mfg/fuelCell`
12. **task** `import_cml`  `when: project_config.project__custom__constraints_data and project_config.project__custom__mfg`
   - `data_dir`: `datasets/constraints/mfg/genSet`
13. **task** `import_cml`  `when: project_config.project__custom__constraints_data and project_config.project__custom__mfg`
   - `data_dir`: `datasets/constraints/mfg/fuelCell`
14. **task** `manage_expression_sets`  `when: project_config.project__custom__constraints_data and project_config.project__custom__mfg`
   - `operation`: `deactivate_versions`
   - `version_full_names`: `RLM_MFG_GeneratorSet_V1,RLM_MFG_Fuel_Cell_V1`
15. **task** `manage_expression_sets`  `when: project_config.project__custom__constraints_data and project_config.project__custom__mfg`
   - `operation`: `activate_versions`
   - `version_full_names`: `RLM_MFG_GeneratorSet_V1,RLM_MFG_Fuel_Cell_V1`

---

### `prepare_core`

**Steps:**

0. **task** `check_flag_rules`
1. **task** `fix_scratch_org_identity`  `when: org_config.scratch`
2. **task** `set_scratch_org_password`  `when: org_config.scratch`
3. **task** `validate_setup`
   - `require_ui`: `False`
4. **task** `assign_org_access`
   - `access_set`: `core_licenses`
5. **task** `cleanup_settings_for_dev`
6. **task** `deactivate_changed_decision_tables`
7. **task** `deploy_pre`
8. **flow** `assign_feature_psls`
9. **task** `recalculate_permission_set_groups`
   - `access_set`: `core_groups`
10. **task** `assign_org_access`
   - `access_set`: `core_groups`
12. **task** `assign_org_access`
   - `access_set`: `tso_member_permission_sets`
   - `tolerant`: `True`
13. **flow** `extend_context_definitions`
14. **task** `create_rule_library`  `when: project_config.project__custom__breconfig`
15. **task** `create_dro_rule_library`  `when: project_config.project__custom__dro and project_config.project__custom__breconfig`
16. **flow** `assign_feature_permission_sets`
17. **task** `enable_change_data_capture`
18. **task** `deploy_quote_est_tax_settings`
   - `deploy_when`: `off`

---

### `prepare_decision_tables`

**Steps:**

1. **task** `activate_decision_tables`

---

### `prepare_docgen`

**Steps:**

1. **task** `create_docgen_library`  `when: project_config.project__custom__docgen`
2. **task** `enable_document_builder_toggle`  `when: project_config.project__custom__docgen`
3. **task** `deploy_docgen_seller_fields`  `when: project_config.project__custom__docgen`
4. **task** `deploy_docgen_qli_fields`  `when: project_config.project__custom__docgen`
5. **task** `deploy_docgen_odt_seed`  `when: project_config.project__custom__docgen`
6. **task** `deploy_post_docgen`  `when: project_config.project__custom__docgen`
7. **task** `activate_docgen_templates`  `when: project_config.project__custom__docgen`
8. **task** `fix_document_template_binaries`  `when: project_config.project__custom__docgen`
9. **task** `apply_context_docgen`  `when: project_config.project__custom__docgen`
10. **task** `assign_permission_sets`  `when: project_config.project__custom__docgen`
   - `api_names`: `['RLM_DocGen']`

---

### `prepare_dro`

**Steps:**

1. **task** `manage_fulfillment_scope_cnfg`  `when: project_config.project__custom__dro`
   - `operation`: `upsert`
   - `input_file`: `datasets/tooling/CustomFulfillmentScopeCnfg.json`
   - `on_invalid_context_tag`: `skip`
2. **task** `insert_qb_dro_data`  `when: project_config.project__custom__dro and project_config.project__custom__qb`
3. **task** `insert_q3_dro_data_scratch`  `when: org_config.scratch and project_config.project__custom__dro and project_config.project__custom__qb and project_config.project__custom__q3`
4. **task** `insert_q3_dro_data_prod`  `when: not org_config.scratch and project_config.project__custom__dro and project_config.project__custom__qb and project_config.project__custom__q3`
5. **task** `update_product_fulfillment_decomp_rules`  `when: project_config.project__custom__dro`
6. **task** `enable_dro_fallout_jeopardy`  `when: project_config.project__custom__dro`
7. **task** `refresh_dt_dro`  `when: project_config.project__custom__dro`

---

### `prepare_expression_sets`

**Steps:**

1. **task** `deactivate_expression_sets`
2. **task** `ensure_pricing_schedules`
3. **task** `configure_core_pricing_recipe_table_mappings`
4. **task** `deploy_expression_sets`

---

### `prepare_guidedselling`

**Steps:**

1. **task** `assign_permission_sets`  `when: project_config.project__custom__guidedselling`
   - `api_names`: `['OmniStudioAdmin', 'ProductCatalogManagementAdministrator']`
2. **task** `deploy_post_guidedselling`  `when: project_config.project__custom__guidedselling`
3. **task** `assign_permission_sets`  `when: project_config.project__custom__guidedselling`
   - `api_names`: `['RLM_Guided_Selling']`
4. **task** `insert_qb_guidedselling_products_data`  `when: project_config.project__custom__guidedselling and project_config.project__custom__qb`
5. **task** `configure_search_index`  `when: project_config.project__custom__guidedselling`
   - `path`: `datasets/search_index/guidedselling.json`
6. **task** `deploy_post_manufacturing_guidedselling`  `when: project_config.project__custom__mfg_guidedselling`
7. **task** `assign_permission_sets`  `when: project_config.project__custom__mfg_guidedselling`
   - `api_names`: `['RLM_MFG_Guided_Selling']`
8. **task** `insert_mfg_guidedselling_products_data`  `when: project_config.project__custom__mfg_guidedselling`
9. **task** `configure_search_index`  `when: project_config.project__custom__mfg_guidedselling`
   - `path`: `datasets/search_index/mfg_guidedselling.json`
10. **task** `deploy_post_qb_guidedselling`  `when: project_config.project__custom__guidedselling and project_config.project__custom__qb`
11. **task** `deploy_post_guidedselling_access`  `when: project_config.project__custom__guidedselling and (project_config.project__custom__qb or project_config.project__custom__mfg_guidedselling)`

---

### `prepare_integrations`

Deploy the mock integrations (credentials and DRO integration providers) that the tax and DRO data and Contracts AI use, and give the running user access to their credential. No brand flag: a build without QuantumBit needs them too.

**Steps:**

1. **task** `deploy_post_integrations`  `when: project_config.project__custom__dro or project_config.project__custom__tax or project_config.project__custom__clm or project_config.project__custom__tso or project_config.project__custom__quantumbit`
2. **task** `assign_permission_sets`  `when: project_config.project__custom__dro`
   - `api_names`: `['DRO_Integrations']`

---

### `prepare_large_stx`

**Steps:**

1. **task** `deploy_post_large_stx_settings`  `when: project_config.project__custom__large_stx`
2. **task** `deploy_post_large_stx`  `when: project_config.project__custom__large_stx`
3. **task** `assign_permission_sets`  `when: project_config.project__custom__large_stx`
   - `api_names`: `['RLM_LargeSalesTransaction']`
4. **task** `seed_large_deal_billing_treatment`  `when: project_config.project__custom__large_stx and project_config.project__custom__billing`
5. **task** `seed_large_stx_favorites`  `when: project_config.project__custom__large_stx and project_config.project__custom__qb`

---

### `prepare_manufacturing`

Deploy the manufacturing core on the mfg_core flag: settings, then fields, Apex and access, then flows. One of the flows acts on every new contract that has a source quote. With the mfg flag on too, apply the manufacturing context mappings, and with mfg and dro load the fulfillment data, which names two of those flows. The other manufacturing data loads beside qb's. On the mfg_docgen flag, deploy and activate the manufacturing document templates. On the mfg_aaf flag, which needs mfg and mfg_core, deploy account forecasting and load its data. Last, on the mfg_rebates flag, deploy the rebate metadata and load the sample rebate program. The pages and the apps get their manufacturing parts later, from prepare_ux.

**Steps:**

1. **task** `deploy_post_manufacturing_settings`  `when: project_config.project__custom__mfg_core`
2. **task** `deploy_post_manufacturing_core`  `when: project_config.project__custom__mfg_core`
3. **task** `recalculate_permission_set_groups`  `when: project_config.project__custom__mfg_core`
   - `access_set`: `mfg_core_groups`
   - `initial_delay_seconds`: `0`
   - `post_trigger_delay_seconds`: `10`
4. **task** `assign_org_access`  `when: project_config.project__custom__mfg_core`
   - `access_set`: `mfg_core_groups`
5. **task** `deploy_post_manufacturing_flows`  `when: project_config.project__custom__mfg_core`
6. **task** `apply_context_mfg`  `when: project_config.project__custom__mfg_core and project_config.project__custom__mfg`
7. **task** `insert_mfg_dro_data`  `when: project_config.project__custom__dro and project_config.project__custom__mfg`
8. **task** `update_product_fulfillment_decomp_rules`  `when: project_config.project__custom__dro and project_config.project__custom__mfg`
9. **task** `deploy_post_manufacturing_docgen`  `when: project_config.project__custom__mfg_docgen`
10. **task** `fix_document_template_binaries`  `when: project_config.project__custom__mfg_docgen`
   - `templates_dir`: `unpackaged/post_manufacturing_docgen/documentTemplates`
11. **task** `activate_mfg_docgen_templates`  `when: project_config.project__custom__mfg_docgen`
12. **task** `deploy_post_manufacturing_aaf_fields`  `when: project_config.project__custom__mfg_aaf`
13. **task** `deploy_post_manufacturing_aaf_permissions`  `when: project_config.project__custom__mfg_aaf`
14. **task** `assign_permission_sets`  `when: project_config.project__custom__mfg_aaf`
   - `api_names`: `['RLM_MFG_AAF']`
15. **task** `deploy_post_manufacturing_aaf_dim_source`  `when: project_config.project__custom__mfg_aaf`
16. **task** `deploy_post_manufacturing_aaf_forecast_set`  `when: project_config.project__custom__mfg_aaf`
17. **task** `insert_mfg_aaf_data`  `when: project_config.project__custom__mfg_aaf and project_config.project__custom__mfg`
18. **task** `deploy_post_manufacturing_rebates`  `when: project_config.project__custom__mfg_rebates`
19. **task** `insert_mfg_rebates_data`  `when: project_config.project__custom__mfg_rebates`

---

### `prepare_mcp`

Stand up the build's org-side MCP surface: deploy the ECA, then (with the mcp_custom_server flag on) the clone invocable and its permission set, assign that permission set to the running user, and activate the servers. With tso off it also activates the Salesforce MCP Server access rows and assigns the platform's HeadlessToolkitManage (force__HeadlessToolkitManage) to the running user. Every step is gated on the mcp feature flag. Where the ECA deployed, each person still runs the browser OAuth login, which no flow can do for them. The Salesforce MCP Server needs an agent registered on the org, which the flow does not do either; see skills/mcp-integration/SKILL.md.

**Steps:**

1. **task** `deploy_post_mcp`  `when: project_config.project__custom__mcp`
2. **task** `deploy_post_mcp_custom`  `when: project_config.project__custom__mcp and project_config.project__custom__mcp_custom_server`
3. **task** `assign_permission_sets`  `when: project_config.project__custom__mcp and project_config.project__custom__mcp_custom_server`
   - `api_names`: `['RLM_McpSalesTransactions']`
4. **task** `configure_mcp_servers`  `when: project_config.project__custom__mcp`
5. **task** `configure_salesforce_mcp_server`  `when: project_config.project__custom__mcp and not project_config.project__custom__tso`
6. **task** `assign_permission_sets_if_present`  `when: project_config.project__custom__mcp and not project_config.project__custom__tso`
   - `api_names`: `['force__HeadlessToolkitManage']`

---

### `prepare_partner_workshop`

Opt-in setup for the partner workshop, in no other flow. Run it on the Trialforce template before capture (or on any built QB org): approver group members for Lab 3 and the Lab 5 T1 practice price book entry, then a default pricing decision table refresh so the entry prices and a search index rebuild so it shows in Product Discovery. The rebuild finishes in the background: before capture run wait_for_org_readiness -o refresh_flow prepare_partner_workshop, which waits on this flow's tables and on a build after its request (bare, it waits on every table and fails on a template-spun org). Run it before stale_workshop_practice_entry: once the entry is staled it exits 1 on the stale table, the intended lab state, and check_search_index_readiness checks the index alone. The readiness task needs the decision table controller in post_build_support, which every build deploys. The per-org fixtures (stale_workshop_practice_entry, seed_workshop_lab_fixtures) run after Lab 4. Guide: docs/guides/workshop/lab-fixtures.md.

**Steps:**

1. **task** `assign_approver_group_members`  `when: project_config.project__custom__qb and project_config.project__custom__approvals`
2. **task** `seed_workshop_practice_entry`  `when: project_config.project__custom__qb`
3. **task** `refresh_dt_default_pricing`
4. **task** `rebuild_search_index`  `when: project_config.project__custom__qb`

---

### `prepare_payments`

**Steps:**

1. **task** `create_payments_webhook`  `when: project_config.project__custom__payments`
3. **task** `deploy_post_payments_site`  `when: project_config.project__custom__payments`
5. **task** `publish_community`  `when: project_config.project__custom__payments`
   - `name`: `Payments Webhook`
6. **task** `deploy_post_payments_settings`  `when: project_config.project__custom__payments`
7. **task** `deploy_post_payments_ext`  `when: project_config.project__custom__payments`
8. **task** `assign_permission_sets`  `when: project_config.project__custom__payments`
   - `api_names`: `['RLM_Payments']`

---

### `prepare_personas`

Deploy persona metadata (profiles, permission set groups, permission sets) and an Apex test class (RLM_BillingInvoiceDocumentsAccessTest; a deploy that runs local tests runs every local test in the org, this class included) from unpackaged/post_personas and create the Sales Rep persona user (scratch and non-scratch orgs). Gated by the personas feature flag. Runs as step 29 of prepare_rlm_org, before prepare_ux (step 31), so that persona profile templates are assembled and deployed by the UX assembler in the same pass.

**Steps:**

1. **task** `set_personas_org_wide_defaults`  `when: project_config.project__custom__personas`
2. **task** `deploy_post_personas`  `when: project_config.project__custom__personas`
3. **task** `recalculate_personas_sales_rep_psg`  `when: project_config.project__custom__personas`
4. **task** `create_personas_sales_rep_user`  `when: project_config.project__custom__personas`
5. **task** `assign_personas_sales_rep_psg`  `when: project_config.project__custom__personas`
6. **task** `assign_permission_sets`  `when: project_config.project__custom__personas`
   - `api_names`: `['RLM_QuantumBit_Sales_Representative']`
   - `user_alias`: `salesrep`
7. **task** `assign_permission_sets`  `when: project_config.project__custom__personas and project_config.project__custom__large_stx`
   - `api_names`: `['RLM_LargeSalesTransaction']`
   - `user_alias`: `salesrep`
9. **task** `assign_permission_sets`  `when: project_config.project__custom__personas and project_config.project__custom__utils`
   - `api_names`: `['RLM_DecisionTableManager', 'RLM_RenewalQuotes', 'RLM_UsageDatatables', 'RLM_UsageUploader']`
   - `user_alias`: `salesrep`
10. **task** `assign_permission_sets`  `when: project_config.project__custom__personas and project_config.project__custom__quantumbit`
   - `api_names`: `['RLM_QuantumBitDemoSetup']`
   - `user_alias`: `salesrep`
11. **task** `assign_permission_sets`  `when: project_config.project__custom__personas and project_config.project__custom__approvals`
   - `api_names`: `['RLM_Approvals']`
   - `user_alias`: `salesrep`
15. **task** `verify_personas_org_wide_defaults`  `when: project_config.project__custom__personas`
16. **task** `assign_permission_sets`  `when: project_config.project__custom__personas and project_config.project__custom__agents`
   - `api_names`: `['RLM_AgentAccess']`
   - `user_alias`: `salesrep`
17. **task** `assign_permission_sets`  `when: project_config.project__custom__personas and project_config.project__custom__docgen`
   - `api_names`: `['RLM_DocGen']`
   - `user_alias`: `salesrep`
18. **task** `assign_permission_sets`  `when: project_config.project__custom__personas and project_config.project__custom__prm and project_config.project__custom__prm_pricing`
   - `api_names`: `['RLM_PRM_QuoteCreation']`
   - `user_alias`: `salesrep`
19. **task** `grant_guided_selling_access`  `when: project_config.project__custom__personas and project_config.project__custom__guidedselling and (project_config.project__custom__qb or project_config.project__custom__mfg_guidedselling)`

---

### `prepare_price_adjustment_schedules`

**Steps:**

1. **task** `activate_price_adjustment_schedules`

---

### `prepare_pricing_data`

**Steps:**

1. **task** `insert_quantumbit_pricing_data`  `when: project_config.project__custom__qb`
2. **task** `insert_q3_pricing_data`  `when: project_config.project__custom__qb and project_config.project__custom__q3`
3. **task** `insert_qb_price_revision_data`  `when: project_config.project__custom__qb`
4. **task** `insert_mfg_pricing_data`  `when: project_config.project__custom__mfg`
5. **task** `start_first_search_index`  `when: (project_config.project__custom__qb or project_config.project__custom__mfg) and project_config.project__custom__index_and_search`

---

### `prepare_pricing_discovery`

**Steps:**

0. **task** `wait_for_search_index`  `when: (project_config.project__custom__qb or project_config.project__custom__mfg) and project_config.project__custom__index_and_search`
1. **task** `reconfigure_pricing_discovery`
2. **task** `configure_product_discovery_settings`  `when: project_config.project__custom__qb and not (project_config.project__custom__mfg and project_config.project__custom__badger)`
   - `index_and_search`: `$project_config.project__custom__index_and_search`
3. **task** `configure_product_discovery_settings`  `when: project_config.project__custom__mfg and (project_config.project__custom__badger or not project_config.project__custom__qb)`
   - `default_catalog`: `Badger Equipment`
   - `index_and_search`: `$project_config.project__custom__index_and_search`
4. **task** `configure_search_index`  `when: (project_config.project__custom__qb or project_config.project__custom__mfg) and project_config.project__custom__index_and_search`
   - `path`: `datasets/search_index/productsearch.json`
5. **task** `rebuild_search_index`

---

### `prepare_prm`

**Steps:**

1. **task** `create_partner_central`  `when: project_config.project__custom__prm`
3. **task** `deploy_post_prm`  `when: project_config.project__custom__prm and project_config.project__custom__prm_exp_bundle and project_config.project__custom__tso`
6. **task** `publish_community`  `when: project_config.project__custom__prm`
   - `name`: `rlm`
7. **task** `assign_permission_sets`  `when: project_config.project__custom__prm and project_config.project__custom__prm_exp_bundle and project_config.project__custom__tso`
   - `api_names`: `['RLM_PRM']`
8. **task** `insert_quantumbit_prm_data`  `when: project_config.project__custom__prm and project_config.project__custom__qb`
9. **task** `manage_context_definition`  `when: project_config.project__custom__prm`
   - `plan_file`: `datasets/context_plans/PartnerAccount/manifest.json`
   - `developer_name`: `RLM_SalesTransactionContext`
   - `translate_plan`: `True`
   - `activate`: `True`
10. **flow** `prepare_prm_pricing`

---

### `prepare_prm_pricing`

Deploy PRM pricing metadata and data (prm_pricing flag). Deactivates PRM expression sets, deploys objects/decision tables/recipe mappings/context/ procedures/flows/permission sets, assigns RLM_PRM_Pricing, loads qb-prm-pricing data (when qb=true), reactivates expression sets, and applies the PRM procedure-plan overlay (when procedureplans=true).

**Steps:**

1. **task** `deactivate_prm_expression_sets`  `when: project_config.project__custom__prm and project_config.project__custom__prm_pricing`
2. **flow** `deploy_post_prm_pricing`
3. **task** `assign_permission_sets`  `when: project_config.project__custom__prm and project_config.project__custom__prm_pricing`
   - `api_names`: `['RLM_PRM_Pricing']`
4. **task** `insert_quantumbit_prm_pricing_data`  `when: project_config.project__custom__prm and project_config.project__custom__prm_pricing and project_config.project__custom__qb`
5. **task** `activate_prm_expression_sets`  `when: project_config.project__custom__prm and project_config.project__custom__prm_pricing`
6. **task** `apply_procedure_plan_overlay`  `when: project_config.project__custom__prm and project_config.project__custom__prm_pricing and project_config.project__custom__procedureplans`

---

### `prepare_procedureplans`

**Steps:**

1. **task** `deploy_post_procedureplans`  `when: project_config.project__custom__procedureplans`
2. **task** `activate_procedure_plan_expression_sets`  `when: project_config.project__custom__procedureplans`
3. **task** `create_procedure_plan_definition`  `when: project_config.project__custom__procedureplans`
4. **task** `insert_procedure_plan_data`  `when: project_config.project__custom__procedureplans`
5. **task** `activate_procedure_plan_version`  `when: project_config.project__custom__procedureplans and project_config.project__custom__procedureplans_active`

---

### `prepare_product_data`

**Steps:**

1. **task** `deploy_post_qb_images`  `when: project_config.project__custom__qb`
2. **task** `insert_quantumbit_pcm_data`  `when: project_config.project__custom__qb`
3. **task** `insert_q3_pcm_data`  `when: project_config.project__custom__qb and project_config.project__custom__q3`
4. **task** `insert_default_configurator_flow`
5. **task** `deploy_post_mfg_images`  `when: project_config.project__custom__mfg`
6. **task** `insert_mfg_pcm_data`  `when: project_config.project__custom__mfg`

---

### `prepare_promotions`

ON DEMAND ONLY. Never referenced by prepare_rlm_org or any other flow, and gated by no default-on flag, so a default build never sets up a promotion. Works on the org's default pricing procedure, and stops first, before any promotions setup is written, when that procedure cannot be set up (see check_default_pricing_procedure). With no procedure selected it warns and goes on with the shipped one, and selects none: once the step is in the procedure, run configure_revenue_settings. Turns on the Unified Promotions settings, assigns the running user the two standard promotions permission sets the org has (PromotionDesignerBasic, RevPromotionsManagement), extends the promotions context definition, adds its selling model tag, creates the promotions rule library when the org has no complete one, runs the setup tasks of prepare_promotions_default (the default library, and the pricing step that applies promotions), then runs manage_promotions (create, activate, and with a quote refresh and verify). WITH THE TSO FLAG ON it leaves out what a template source must not carry: it does not turn on enableGlobalPromotionsForRevenueCloud, and it makes no sales transaction library, pricing step, default library or promotion. Run it with the flag off on an org spun from that one to set up the rest. PRICING IS OFFLINE for a few minutes on the first run, while the step is added. If the flow stops, run it again. Without a definition file it stops at manage_promotions, with the org already set up. Pass the promotion file and any options by task name: cci flow run prepare_promotions --org <alias> -o manage_promotions__definition <file> [-o manage_promotions__quote_id <QuoteId>] [-o manage_promotions__operation revert]. A revert leaves the rule libraries and the pricing step in place and the settings on; run it with the manage_promotions task, because this flow sets them up again. Needs a promotion-capable product and selling model on the org. To switch promotions off, first take the step out of every procedure that carries it with remove_promotion_execution_step, which works on the procedure the page selects, so select each such procedure in turn and run it again; then switch Promotions for Transactions off on the Revenue Settings page.

**Steps:**

1. **task** `check_default_pricing_procedure`  `when: not project_config.project__custom__tso`
2. **task** `deploy_promotions_settings`  `when: not project_config.project__custom__tso`
3. **task** `deploy_promotions_settings_tso`  `when: project_config.project__custom__tso`
4. **task** `assign_org_access`
   - `access_set`: `promotions_permission_sets`
5. **task** `extend_context_promotions`
6. **task** `apply_context_promotions`
7. **task** `create_promotions_rule_library`
8. **task** `create_promotions_transaction_library`  `when: not project_config.project__custom__tso`
   - `pricing_procedure`: `^^check_default_pricing_procedure.pricing_procedure`
9. **task** `add_promotion_execution_step`  `when: not project_config.project__custom__tso`
   - `pricing_procedure`: `^^check_default_pricing_procedure.pricing_procedure`
10. **task** `set_default_promotions_library`  `when: not project_config.project__custom__tso`
   - `pricing_procedure`: `^^check_default_pricing_procedure.pricing_procedure`
11. **task** `manage_promotions`  `when: not project_config.project__custom__tso`
   - `pricing_procedure`: `^^check_default_pricing_procedure.pricing_procedure`
12. **task** `log_promotions_left_for_spin`  `when: project_config.project__custom__tso`

---

### `prepare_promotions_default`

ON DEMAND ONLY; no flow runs it. prepare_promotions runs the same tasks, except with the tso flag on; this flow runs them with the flag on too. Gives an org with the Unified Promotions settings on a working default: a promotions rule library on RLM_SalesTransactionContext, the Promotion Execution step in the org's default pricing procedure, and that library as the org's default promotions library. PRICING IS OFFLINE for a few minutes while the step is added. A second run changes no promotions setup. Run it again after a rebuild on the shipped procedure (activate_and_deploy_expression_sets deploys it, and it never has the step). On an org that priced with its own procedure, a rebuild leaves that procedure and its step alone, and configure_revenue_settings keeps it selected, with a warning. Refuses an org that already has another default promotions library or Promotion Execution step, whose default pricing procedure cannot be set up (see check_default_pricing_procedure), or where enableGlobalPromotionsForRevenueCloud is off.

**Steps:**

1. **task** `check_default_pricing_procedure`
2. **task** `create_promotions_transaction_library`
   - `pricing_procedure`: `^^check_default_pricing_procedure.pricing_procedure`
3. **task** `add_promotion_execution_step`
   - `pricing_procedure`: `^^check_default_pricing_procedure.pricing_procedure`
4. **task** `set_default_promotions_library`
   - `pricing_procedure`: `^^check_default_pricing_procedure.pricing_procedure`

---

### `prepare_quantumbit`

**Steps:**

1. **flow** `prepare_utils`
2. **flow** `prepare_approvals`
3. **task** `deploy_quantumbit`  `when: project_config.project__custom__quantumbit`
4. **task** `assign_permission_sets`
   - `api_names`: `['RLM_QuantumBit']`
5. **task** `assign_permission_sets`  `when: project_config.project__custom__utils`
   - `api_names`: `['RLM_ExpressionSetManager', 'RLM_UtilitiesPermset', 'RLM_DecisionTableManager', 'RLM_RebuildSear...`
12. **task** `assign_permission_sets`  `when: project_config.project__custom__quantumbit and project_config.project__custom__calmdelete`
   - `api_names`: `['RLM_CALM_SObject_Access']`
13. **task** `deploy_post_setup_guide`  `when: project_config.project__custom__quantumbit`
15. **flow** `prepare_integrations`
16. **task** `deploy_post_asset_lifecycle_actions`  `when: project_config.project__custom__quantumbit and project_config.project__custom__asset_lifecycle_actions`
17. **task** `assign_permission_sets`  `when: project_config.project__custom__quantumbit and project_config.project__custom__asset_lifecycle_actions`
   - `api_names`: `['RLM_AssetLifecycleActions']`
18. **task** `deploy_post_brand_placeholders`  `when: not project_config.project__custom__quantumbit and not project_config.project__custom__badger`
19. **task** `deploy_post_analytics_settings`  `when: project_config.project__custom__analytics`
20. **task** `deploy_post_badger`  `when: project_config.project__custom__badger`

---

### `prepare_rating`

**Steps:**

1. **task** `insert_qb_rating_data`  `when: project_config.project__custom__rating and not project_config.project__custom__refresh and project_config.project__custom__qb`
2. **task** `insert_qb_rating_entitlements_data`  `when: project_config.project__custom__rating and not project_config.project__custom__refresh and project_config.project__custom__qb`
3. **task** `insert_q3_rating_data`  `when: project_config.project__custom__rating and not project_config.project__custom__refresh and project_config.project__custom__qb and project_config.project__custom__q3`
4. **task** `insert_q3_rating_entitlements_data`  `when: project_config.project__custom__rating and not project_config.project__custom__refresh and project_config.project__custom__qb and project_config.project__custom__q3`
5. **task** `insert_qb_rates_data`  `when: project_config.project__custom__rating and project_config.project__custom__rates and not project_config.project__custom__refresh and project_config.project__custom__qb`
6. **task** `insert_q3_rates_data`  `when: project_config.project__custom__rating and project_config.project__custom__rates and not project_config.project__custom__refresh and project_config.project__custom__qb and project_config.project__custom__q3`
7. **task** `activate_rating_records`  `when: project_config.project__custom__rating and project_config.project__custom__rates and not project_config.project__custom__refresh`
   - `param1`: `strict`
8. **task** `activate_rating_records`  `when: project_config.project__custom__rating and project_config.project__custom__rates and project_config.project__custom__refresh`
9. **task** `activate_rates`  `when: project_config.project__custom__rating and project_config.project__custom__rates`
10. **task** `patch_liable_summary_dpe`  `when: project_config.project__custom__rating`

---

### `prepare_revenue_settings`

**Steps:**

1. **task** `configure_revenue_settings`  `when: not project_config.project__custom__utils`
2. **task** `configure_revenue_settings`  `when: project_config.project__custom__utils`
   - `create_contracts_flow`: `RLM_CreateContractFromQuote`
   - `manage_assets_flow`: `RLM_ARC_Assets`
3. **task** `configure_core_pricing_setup`
4. **task** `enable_revenue_insights`  `when: not project_config.project__custom__tso`

---

### `prepare_rlm_org`

**Steps:**

1. **flow** `prepare_core`
2. **flow** `prepare_decision_tables`
3. **flow** `prepare_expression_sets`
4. **flow** `prepare_payments`
5. **task** `deploy_full`
6. **flow** `prepare_price_adjustment_schedules`
7. **flow** `prepare_quantumbit`
8. **flow** `prepare_product_data`
9. **flow** `prepare_pricing_data`
10. **flow** `prepare_docgen`
11. **flow** `prepare_dro`
12. **flow** `prepare_tax`
13. **flow** `prepare_billing`
14. **flow** `prepare_collections`
15. **flow** `prepare_analytics`
16. **flow** `prepare_clm`
17. **flow** `prepare_rating`
18. **task** `apply_context_approvals`  `when: project_config.project__custom__approvals`
19. **task** `activate_and_deploy_expression_sets`
20. **flow** `prepare_tso`
21. **flow** `prepare_procedureplans`
22. **flow** `prepare_prm`
23. **flow** `prepare_agents`
24. **flow** `prepare_constraints`
25. **flow** `prepare_guidedselling`
26. **flow** `prepare_revenue_settings`
27. **flow** `prepare_pricing_discovery`
28. **flow** `prepare_large_stx`
29. **flow** `prepare_personas`
30. **flow** `prepare_manufacturing`
31. **flow** `prepare_ux`
32. **flow** `prepare_scratch`
33. **flow** `refresh_all_decision_tables`
35. **flow** `purge_recycle_bin`
36. **flow** `prepare_mcp`
37. **flow** `stamp_git_commit`
38. **task** `wait_for_org_readiness`

---

### `prepare_scratch`

**Steps:**

1. **task** `insert_scratch_data`  `when: project_config.project__custom__sample_data`

---

### `prepare_snapshot_org`

Repair a scratch org created from a snapshot of a prepare_rlm_org build. The build harness runs it for `run --snapshot`. A snapshot carries the data and metadata, but not the decision table contents (the tables still say Completed), the search index, the agents or the scheduled flow jobs. Not a build: it loads no data and proves nothing about prepare_rlm_org. What it deploys (the agents, the scheduled flows, the Large Transaction settings) comes from the current checkout.

**Steps:**

1. **task** `fix_scratch_org_identity`  `when: org_config.scratch`
2. **task** `set_scratch_org_password`  `when: org_config.scratch`
3. **task** `deploy_post_large_stx_settings`  `when: project_config.project__custom__large_stx`
4. **flow** `prepare_agents`
5. **task** `deploy_scheduled_flows`  `when: org_config.scratch`
6. **flow** `refresh_all_decision_tables`
7. **task** `refresh_dt_qualification`
8. **task** `rebuild_search_index`
9. **flow** `stamp_snapshot_org`
10. **task** `wait_for_snapshot_org_readiness`

---

### `prepare_tax`

**Steps:**

1. **task** `create_tax_engine`  `when: project_config.project__custom__tax`
2. **task** `insert_tax_data`  `when: project_config.project__custom__tax and not project_config.project__custom__refresh and project_config.project__custom__qb`
3. **task** `insert_q3_tax_data`  `when: project_config.project__custom__tax and not project_config.project__custom__refresh and project_config.project__custom__qb and project_config.project__custom__q3`
4. **task** `insert_mfg_tax_data`  `when: project_config.project__custom__tax and not project_config.project__custom__refresh and project_config.project__custom__mfg`
5. **task** `activate_tax_records`  `when: project_config.project__custom__tax`
6. **task** `deploy_quote_est_tax_settings`
   - `deploy_when`: `on`

---

### `prepare_tso`

**Steps:**

1. **task** `assign_org_access`  `when: project_config.project__custom__tso`
   - `access_set`: `tso_platform_groups`
3. **task** `deploy_post_tso`  `when: project_config.project__custom__tso`
4. **task** `assign_org_access`  `when: project_config.project__custom__tso`
   - `access_set`: `tso_permission_sets`
5. **task** `assign_org_access`
   - `access_set`: `template_permission_sets`
   - `tolerant`: `True`

---

### `prepare_utils`

Deploy what the build itself uses (post_build_support, every build), then the optional demo and admin tools (post_utils, flag utils). The tools come second: the Decision Table Manager and the refresh by usage type use the first bundle's controller and flow.

**Steps:**

1. **task** `deploy_post_build_support`
2. **task** `deploy_post_utils`  `when: project_config.project__custom__utils`

---

### `refresh_all_decision_tables`

**Steps:**

1. **task** `sync_pricing_data`
2. **task** `refresh_dt_pricing_discovery`
3. **task** `refresh_dt_asset`  `when: project_config.project__custom__rating`
4. **task** `refresh_dt_rating`  `when: project_config.project__custom__rating`
5. **task** `refresh_dt_rating_discovery`  `when: project_config.project__custom__rating`
6. **task** `refresh_dt_default_pricing`
7. **task** `refresh_dt_commerce`  `when: project_config.project__custom__commerce or project_config.project__custom__tso`
8. **task** `refresh_dt_prm_pricing`  `when: project_config.project__custom__prm and project_config.project__custom__prm_pricing`
9. **task** `refresh_dt_dro`  `when: project_config.project__custom__dro`

---

### `upsert_fulfillment_scope_cnfg`

Upsert CustomFulfillmentScopeCnfg records from the standard input file. Run manually via 'cci flow run upsert_fulfillment_scope_cnfg --org <alias>'.

**Steps:**

1. **task** `manage_fulfillment_scope_cnfg`
   - `operation`: `upsert`
   - `input_file`: `datasets/tooling/CustomFulfillmentScopeCnfg.json`
   - `on_invalid_context_tag`: `skip`

---

## UX Personalization

### `prepare_ux`

Assemble and deploy all project UX personalization metadata (flexipages, layouts, applications, profiles) from feature-conditional templates. Runs at step 31 of prepare_rlm_org, after all feature provisioning (including personas at step 29 and manufacturing at step 30) is complete, ensuring all referenced objects, fields, and components exist before UX metadata is deployed. Step 2 reorders the App Launcher via browser automation. Step 3 writes a history-only build stamp.

**Steps:**

1. **task** `assemble_and_deploy_ux`  `when: project_config.project__custom__ux`
2. **task** `reorder_app_launcher`  `when: project_config.project__custom__ux`
3. **task** `stamp_git_commit`  `when: project_config.project__custom__ux`
   - `flow_name`: `prepare_ux`
   - `history_only`: `True`

---
