# CCI Feature Flags Reference

> **Auto-generated** by `scripts/ai/generate_cci_reference.py` from `cumulusci.yml`.  
> Do not edit manually — re-run the script after changing `cumulusci.yml`.

**54 feature flags**, **95 configuration values**, **32 YAML anchors** under `project.custom`.

---

## Contents

- [Feature Flags](#feature-flags)
- [Flag Usage Detail](#flag-usage-detail)
- [Configuration Values](#configuration-values)
- [YAML Anchors (lists/maps)](#yaml-anchors-listsmaps)

## Feature Flags

Boolean flags that gate task/flow execution via `when:` clauses.

| Flag | Default | Used in `when:` clauses |
|------|---------|------------------------|
| `agents` | `True` | 13 flow step(s) |
| `analytics` | `True` | 2 flow step(s) |
| `approvals` | `True` | 12 flow step(s) |
| `asset_lifecycle_actions` | `False` | 2 flow step(s) |
| `badger` | `False` | 4 flow step(s) |
| `billing` | `True` | 35 flow step(s) |
| `billing_portal` | `False` | 6 flow step(s) |
| `billing_portal_deploy` | `True` | 4 flow step(s) |
| `billing_ui` | `True` | 4 flow step(s) |
| `breconfig` | `False` | 2 flow step(s) |
| `calmdelete` | `True` | 1 flow step(s) |
| `clm` | `True` | 7 flow step(s) |
| `clm_data` | `False` | 2 flow step(s) |
| `collections` | `True` | 5 flow step(s) |
| `commerce` | `False` | 2 flow step(s) |
| `constraints` | `True` | 4 flow step(s) |
| `constraints_data` | `True` | 12 flow step(s) |
| `docgen` | `True` | 11 flow step(s) |
| `dro` | `True` | 15 flow step(s) |
| `einstein` | `True` | 3 flow step(s) |
| `guidedselling` | `True` | 8 flow step(s) |
| `index_and_search` | `False` | 3 flow step(s) |
| `large_stx` | `False` | 7 flow step(s) |
| `mcp` | `False` | 6 flow step(s) |
| `mcp_custom_server` | `True` | 2 flow step(s) |
| `mfg` | `False` | 30 flow step(s) |
| `mfg_aaf` | `False` | 7 flow step(s) |
| `mfg_core` | `False` | 6 flow step(s) |
| `mfg_docgen` | `False` | 3 flow step(s) |
| `mfg_guidedselling` | `False` | 7 flow step(s) |
| `mfg_rebates` | `False` | 3 flow step(s) |
| `payments` | `True` | 6 flow step(s) |
| `pde` | `False` | — |
| `personas` | `True` | 15 flow step(s) |
| `prm` | `True` | 25 flow step(s) |
| `prm_exp_bundle` | `False` | 2 flow step(s) |
| `prm_pricing` | `True` | 17 flow step(s) |
| `procedure_plan_definition_version_active` | `False` | — |
| `procedureplans` | `True` | 6 flow step(s) |
| `procedureplans_active` | `False` | 1 flow step(s) |
| `q3` | `False` | 11 flow step(s) |
| `qb` | `True` | 59 flow step(s) |
| `qbrix` | `False` | — |
| `quantumbit` | `True` | 8 flow step(s) |
| `quote_est_tax` | `False` | — |
| `rates` | `True` | 5 flow step(s) |
| `rating` | `True` | 15 flow step(s) |
| `refresh` | `False` | 24 flow step(s) |
| `sample_data` | `True` | 5 flow step(s) |
| `tax` | `True` | 16 flow step(s) |
| `trial` | `False` | — |
| `tso` | `False` | 20 flow step(s) |
| `utils` | `True` | 5 flow step(s) |
| `ux` | `True` | 3 flow step(s) |

---

## Flag Usage Detail

### `agents` (default: `True`)

- `prepare_agents` step 1 → `assign_org_access`
- `prepare_agents` step 2 → `deploy_agents_settings`
- `prepare_agents` step 3 → `deploy_agent_classes`
- `prepare_agents` step 4 → `deploy_agent_flows`
- `prepare_agents` step 5 → `deactivate_agents`
- `prepare_agents` step 6 → `deploy_agents`
- `prepare_agents` step 7 → `publish_agents`
- `prepare_agents` step 8 → `activate_agents`
- `prepare_agents` step 9 → `deploy_agent_permission_sets`
- `prepare_agents` step 10 → `assign_permission_sets`
- `prepare_agents` step 11 → `deploy_agent_access`
- `prepare_agents` step 12 → `assign_permission_sets`
- `prepare_personas` step 16 → `assign_permission_sets`

### `analytics` (default: `True`)

- `prepare_quantumbit` step 19 → `deploy_post_analytics_settings`
- `prepare_analytics` step 1 → `enable_analytics_replication`

### `approvals` (default: `True`)

- `prepare_rlm_org` step 18 → `apply_context_approvals`
- `prepare_approvals` step 1 → `deploy_post_approvals`
- `prepare_approvals` step 2 → `create_approval_email_templates`
- `prepare_approvals` step 3 → `assign_permission_sets`
- `prepare_approvals` step 4 → `insert_qb_approvals_data`
- `prepare_approvals` step 5 → `assign_permission_sets`
- `prepare_approvals_pricing` step 1 → `apply_context_approvals`
- `prepare_approvals_pricing` step 2 → `apply_approval_flags_overlay`
- `prepare_partner_workshop` step 1 → `assign_approver_group_members`
- `prepare_personas` step 11 → `assign_permission_sets`
- `run_qb_extracts` step 13 → `extract_qb_approvals_data`
- `run_qb_idempotency_tests` step 14 → `test_qb_approvals_idempotency`

### `asset_lifecycle_actions` (default: `False`)

- `prepare_quantumbit` step 16 → `deploy_post_asset_lifecycle_actions`
- `prepare_quantumbit` step 17 → `assign_permission_sets`

### `badger` (default: `False`)

- `prepare_quantumbit` step 18 → `deploy_post_brand_placeholders`
- `prepare_quantumbit` step 20 → `deploy_post_badger`
- `prepare_pricing_discovery` step 2 → `configure_product_discovery_settings`
- `prepare_pricing_discovery` step 3 → `configure_product_discovery_settings`

### `billing` (default: `True`)

- `extend_context_definitions` step 2 → `extend_context_definitions_concurrent` → `extend_context_billing`
- `extend_context_definitions` step 2 → `extend_context_definitions_concurrent` → `extend_context_collection_plan_segment`
- `prepare_large_stx` step 4 → `seed_large_deal_billing_treatment`
- `prepare_billing` step 1 → `deploy_post_billing`
- `prepare_billing` step 2 → `insert_billing_data`
- `prepare_billing` step 3 → `insert_q3_billing_data`
- `prepare_billing` step 4 → `insert_mfg_billing_data`
- `prepare_billing` step 5 → `create_sequence_policies`
- `prepare_billing` step 6 → `create_sequence_policies`
- `prepare_billing` step 7 → `activate_flow`
- `prepare_billing` step 8 → `activate_default_payment_term`
- `prepare_billing` step 9 → `validate_billing_structure`
- `prepare_billing` step 10 → `activate_billing_records`
- `prepare_billing` step 12 → `deploy_billing_id_settings`
- `prepare_billing` step 13 → `deploy_billing_template_settings`
- `prepare_billing` step 14 → `create_default_invoice_email_template`
- `prepare_billing` step 15 → `deploy_billing_email_template_settings`
- `prepare_billing` step 18 → `apply_context_billing_order`
- `prepare_billing` step 19 → `activate_ledger_rule_filters`
- `prepare_billing` step 20 → `recalculate_billing_psg_after_settings`
- `prepare_billing` step 21 → `create_invoice_schedulers`
- `prepare_billing` step 22 → `seed_billing_arrangement_sample`
- `prepare_billing` step 24 → `activate_ledger_rule_filters`
- `prepare_billing_portal` step 1 → `create_billing_portal`
- `prepare_billing_portal` step 3 → `deploy_post_billing_portal`
- `prepare_billing_portal` step 5 → `publish_community`
- `prepare_billing_portal` step 6 → `create_billing_portal_sample_user`
- `prepare_billing_portal` step 7 → `assign_org_access`
- `prepare_billing_portal` step 8 → `assign_org_access`
- `check_org_readiness` step 3 → `activate_ledger_rule_filters`
- `run_qb_extracts` step 11 → `extract_qb_billing_data`
- `run_qb_idempotency_tests` step 12 → `test_qb_billing_idempotency`
- `run_q3_idempotency_tests` step 8 → `test_q3_billing_idempotency`
- `run_mfg_idempotency_tests` step 4 → `test_mfg_billing_idempotency`
- `run_mfg_idempotency_tests` step 5 → `activate_ledger_rule_filters`

### `billing_portal` (default: `False`)

- `prepare_billing_portal` step 1 → `create_billing_portal`
- `prepare_billing_portal` step 3 → `deploy_post_billing_portal`
- `prepare_billing_portal` step 5 → `publish_community`
- `prepare_billing_portal` step 6 → `create_billing_portal_sample_user`
- `prepare_billing_portal` step 7 → `assign_org_access`
- `prepare_billing_portal` step 8 → `assign_org_access`

### `billing_portal_deploy` (default: `True`)

- `prepare_billing_portal` step 3 → `deploy_post_billing_portal`
- `prepare_billing_portal` step 6 → `create_billing_portal_sample_user`
- `prepare_billing_portal` step 7 → `assign_org_access`
- `prepare_billing_portal` step 8 → `assign_org_access`

### `billing_ui` (default: `True`)

- `prepare_billing` step 11 → `enable_timeline`
- `prepare_billing` step 16 → `deploy_post_billing_ui`
- `prepare_billing` step 17 → `assign_permission_sets`
- `prepare_billing` step 18 → `apply_context_billing_order`

### `breconfig` (default: `False`)

- `prepare_core` step 14 → `create_rule_library`
- `prepare_core` step 15 → `create_dro_rule_library`

### `calmdelete` (default: `True`)

- `prepare_quantumbit` step 12 → `assign_permission_sets`

### `clm` (default: `True`)

- `assign_feature_psls` step 1 → `assign_org_access`
- `extend_context_definitions` step 1 → `enable_clm_context_service`
- `extend_context_definitions` step 2 → `extend_context_definitions_concurrent` → `extend_context_contracts`
- `extend_context_definitions` step 2 → `extend_context_definitions_concurrent` → `extend_context_contracts_extraction`
- `prepare_integrations` step 1 → `deploy_post_integrations`
- `prepare_clm` step 1 → `insert_clm_data`
- `prepare_clm` step 2 → `insert_clm_clause_sets`

### `clm_data` (default: `False`)

- `prepare_clm` step 1 → `insert_clm_data`
- `prepare_clm` step 2 → `insert_clm_clause_sets`

### `collections` (default: `True`)

- `prepare_collections` step 1 → `deactivate_collections_case_matrix`
- `prepare_collections` step 2 → `deploy_post_collections`
- `prepare_collections` step 3 → `seed_collections_case_matrix`
- `prepare_collections` step 4 → `deploy_collections_case_flow`
- `prepare_collections` step 5 → `assign_permission_sets`

### `commerce` (default: `False`)

- `extend_context_definitions` step 2 → `extend_context_definitions_concurrent` → `extend_context_cart`
- `refresh_all_decision_tables` step 7 → `refresh_dt_commerce`

### `constraints` (default: `True`)

- `prepare_constraints` step 1 → `deploy_post_constraints`
- `prepare_constraints` step 2 → `insert_qb_transactionprocessingtypes_data`
- `prepare_constraints` step 3 → `assign_permission_sets`
- `prepare_constraints` step 4 → `apply_context_constraint_engine_node_status`

### `constraints_data` (default: `True`)

- `prepare_constraints` step 2 → `insert_qb_transactionprocessingtypes_data`
- `prepare_constraints` step 5 → `enable_constraints_settings`
- `prepare_constraints` step 6 → `validate_cml`
- `prepare_constraints` step 7 → `import_cml`
- `prepare_constraints` step 8 → `import_cml`
- `prepare_constraints` step 9 → `manage_expression_sets`
- `prepare_constraints` step 10 → `manage_expression_sets`
- `prepare_constraints` step 11 → `validate_cml`
- `prepare_constraints` step 12 → `import_cml`
- `prepare_constraints` step 13 → `import_cml`
- `prepare_constraints` step 14 → `manage_expression_sets`
- `prepare_constraints` step 15 → `manage_expression_sets`

### `docgen` (default: `True`)

- `prepare_docgen` step 1 → `create_docgen_library`
- `prepare_docgen` step 2 → `enable_document_builder_toggle`
- `prepare_docgen` step 3 → `deploy_docgen_seller_fields`
- `prepare_docgen` step 4 → `deploy_docgen_qli_fields`
- `prepare_docgen` step 5 → `deploy_docgen_odt_seed`
- `prepare_docgen` step 6 → `deploy_post_docgen`
- `prepare_docgen` step 7 → `activate_docgen_templates`
- `prepare_docgen` step 8 → `fix_document_template_binaries`
- `prepare_docgen` step 9 → `apply_context_docgen`
- `prepare_docgen` step 10 → `assign_permission_sets`
- `prepare_personas` step 17 → `assign_permission_sets`

### `dro` (default: `True`)

- `prepare_core` step 15 → `create_dro_rule_library`
- `extend_context_definitions` step 2 → `extend_context_definitions_concurrent` → `extend_context_fulfillment_asset`
- `prepare_integrations` step 1 → `deploy_post_integrations`
- `prepare_integrations` step 2 → `assign_permission_sets`
- `prepare_manufacturing` step 7 → `insert_mfg_dro_data`
- `prepare_manufacturing` step 8 → `update_product_fulfillment_decomp_rules`
- `prepare_dro` step 1 → `manage_fulfillment_scope_cnfg`
- `prepare_dro` step 2 → `insert_qb_dro_data`
- `prepare_dro` step 3 → `insert_q3_dro_data_scratch`
- `prepare_dro` step 4 → `insert_q3_dro_data_prod`
- `prepare_dro` step 5 → `update_product_fulfillment_decomp_rules`
- `prepare_dro` step 6 → `enable_dro_fallout_jeopardy`
- `prepare_dro` step 7 → `refresh_dt_dro`
- `refresh_all_decision_tables` step 9 → `refresh_dt_dro`
- `run_mfg_idempotency_tests` step 6 → `test_mfg_dro_idempotency`

### `einstein` (default: `True`)

- `assign_feature_psls` step 2 → `assign_org_access`
- `assign_feature_permission_sets` step 1 → `assign_org_access`
- `assign_feature_permission_sets` step 2 → `assign_org_access`

### `guidedselling` (default: `True`)

- `prepare_guidedselling` step 1 → `assign_permission_sets`
- `prepare_guidedselling` step 2 → `deploy_post_guidedselling`
- `prepare_guidedselling` step 3 → `assign_permission_sets`
- `prepare_guidedselling` step 4 → `insert_qb_guidedselling_products_data`
- `prepare_guidedselling` step 5 → `configure_search_index`
- `prepare_guidedselling` step 10 → `deploy_post_qb_guidedselling`
- `prepare_guidedselling` step 11 → `deploy_post_guidedselling_access`
- `prepare_personas` step 19 → `grant_guided_selling_access`

### `index_and_search` (default: `False`)

- `prepare_pricing_data` step 5 → `start_first_search_index`
- `prepare_pricing_discovery` step 0 → `wait_for_search_index`
- `prepare_pricing_discovery` step 4 → `configure_search_index`

### `large_stx` (default: `False`)

- `prepare_snapshot_org` step 3 → `deploy_post_large_stx_settings`
- `prepare_large_stx` step 1 → `deploy_post_large_stx_settings`
- `prepare_large_stx` step 2 → `deploy_post_large_stx`
- `prepare_large_stx` step 3 → `assign_permission_sets`
- `prepare_large_stx` step 4 → `seed_large_deal_billing_treatment`
- `prepare_large_stx` step 5 → `seed_large_stx_favorites`
- `prepare_personas` step 7 → `assign_permission_sets`

### `mcp` (default: `False`)

- `prepare_mcp` step 1 → `deploy_post_mcp`
- `prepare_mcp` step 2 → `deploy_post_mcp_custom`
- `prepare_mcp` step 3 → `assign_permission_sets`
- `prepare_mcp` step 4 → `configure_mcp_servers`
- `prepare_mcp` step 5 → `configure_salesforce_mcp_server`
- `prepare_mcp` step 6 → `assign_permission_sets_if_present`

### `mcp_custom_server` (default: `True`)

- `prepare_mcp` step 2 → `deploy_post_mcp_custom`
- `prepare_mcp` step 3 → `assign_permission_sets`

### `mfg` (default: `False`)

- `prepare_product_data` step 5 → `deploy_post_mfg_images`
- `prepare_product_data` step 6 → `insert_mfg_pcm_data`
- `prepare_pricing_data` step 4 → `insert_mfg_pricing_data`
- `prepare_pricing_data` step 5 → `start_first_search_index`
- `prepare_manufacturing` step 6 → `apply_context_mfg`
- `prepare_manufacturing` step 7 → `insert_mfg_dro_data`
- `prepare_manufacturing` step 8 → `update_product_fulfillment_decomp_rules`
- `prepare_manufacturing` step 17 → `insert_mfg_aaf_data`
- `prepare_billing` step 4 → `insert_mfg_billing_data`
- `prepare_billing` step 6 → `create_sequence_policies`
- `prepare_billing` step 9 → `validate_billing_structure`
- `prepare_billing` step 19 → `activate_ledger_rule_filters`
- `prepare_billing` step 24 → `activate_ledger_rule_filters`
- `prepare_tax` step 4 → `insert_mfg_tax_data`
- `check_org_readiness` step 3 → `activate_ledger_rule_filters`
- `prepare_constraints` step 11 → `validate_cml`
- `prepare_constraints` step 12 → `import_cml`
- `prepare_constraints` step 13 → `import_cml`
- `prepare_constraints` step 14 → `manage_expression_sets`
- `prepare_constraints` step 15 → `manage_expression_sets`
- `prepare_approvals` step 4 → `insert_qb_approvals_data`
- `prepare_pricing_discovery` step 0 → `wait_for_search_index`
- `prepare_pricing_discovery` step 2 → `configure_product_discovery_settings`
- `prepare_pricing_discovery` step 3 → `configure_product_discovery_settings`
- `prepare_pricing_discovery` step 4 → `configure_search_index`
- `run_mfg_idempotency_tests` step 3 → `test_mfg_tax_idempotency`
- `run_mfg_idempotency_tests` step 4 → `test_mfg_billing_idempotency`
- `run_mfg_idempotency_tests` step 5 → `activate_ledger_rule_filters`
- `run_mfg_idempotency_tests` step 6 → `test_mfg_dro_idempotency`
- `run_mfg_idempotency_tests` step 9 → `test_mfg_aaf_idempotency`

### `mfg_aaf` (default: `False`)

- `prepare_manufacturing` step 12 → `deploy_post_manufacturing_aaf_fields`
- `prepare_manufacturing` step 13 → `deploy_post_manufacturing_aaf_permissions`
- `prepare_manufacturing` step 14 → `assign_permission_sets`
- `prepare_manufacturing` step 15 → `deploy_post_manufacturing_aaf_dim_source`
- `prepare_manufacturing` step 16 → `deploy_post_manufacturing_aaf_forecast_set`
- `prepare_manufacturing` step 17 → `insert_mfg_aaf_data`
- `run_mfg_idempotency_tests` step 9 → `test_mfg_aaf_idempotency`

### `mfg_core` (default: `False`)

- `prepare_manufacturing` step 1 → `deploy_post_manufacturing_settings`
- `prepare_manufacturing` step 2 → `deploy_post_manufacturing_core`
- `prepare_manufacturing` step 3 → `recalculate_permission_set_groups`
- `prepare_manufacturing` step 4 → `assign_org_access`
- `prepare_manufacturing` step 5 → `deploy_post_manufacturing_flows`
- `prepare_manufacturing` step 6 → `apply_context_mfg`

### `mfg_docgen` (default: `False`)

- `prepare_manufacturing` step 9 → `deploy_post_manufacturing_docgen`
- `prepare_manufacturing` step 10 → `fix_document_template_binaries`
- `prepare_manufacturing` step 11 → `activate_mfg_docgen_templates`

### `mfg_guidedselling` (default: `False`)

- `prepare_guidedselling` step 6 → `deploy_post_manufacturing_guidedselling`
- `prepare_guidedselling` step 7 → `assign_permission_sets`
- `prepare_guidedselling` step 8 → `insert_mfg_guidedselling_products_data`
- `prepare_guidedselling` step 9 → `configure_search_index`
- `prepare_guidedselling` step 11 → `deploy_post_guidedselling_access`
- `prepare_personas` step 19 → `grant_guided_selling_access`
- `run_mfg_idempotency_tests` step 8 → `test_mfg_guidedselling_products_idempotency`

### `mfg_rebates` (default: `False`)

- `prepare_manufacturing` step 18 → `deploy_post_manufacturing_rebates`
- `prepare_manufacturing` step 19 → `insert_mfg_rebates_data`
- `run_mfg_idempotency_tests` step 7 → `test_mfg_rebates_idempotency`

### `payments` (default: `True`)

- `prepare_payments` step 1 → `create_payments_webhook`
- `prepare_payments` step 3 → `deploy_post_payments_site`
- `prepare_payments` step 5 → `publish_community`
- `prepare_payments` step 6 → `deploy_post_payments_settings`
- `prepare_payments` step 7 → `deploy_post_payments_ext`
- `prepare_payments` step 8 → `assign_permission_sets`

### `personas` (default: `True`)

- `prepare_personas` step 1 → `set_personas_org_wide_defaults`
- `prepare_personas` step 2 → `deploy_post_personas`
- `prepare_personas` step 3 → `recalculate_personas_sales_rep_psg`
- `prepare_personas` step 4 → `create_personas_sales_rep_user`
- `prepare_personas` step 5 → `assign_personas_sales_rep_psg`
- `prepare_personas` step 6 → `assign_permission_sets`
- `prepare_personas` step 7 → `assign_permission_sets`
- `prepare_personas` step 9 → `assign_permission_sets`
- `prepare_personas` step 10 → `assign_permission_sets`
- `prepare_personas` step 11 → `assign_permission_sets`
- `prepare_personas` step 15 → `verify_personas_org_wide_defaults`
- `prepare_personas` step 16 → `assign_permission_sets`
- `prepare_personas` step 17 → `assign_permission_sets`
- `prepare_personas` step 18 → `assign_permission_sets`
- `prepare_personas` step 19 → `grant_guided_selling_access`

### `prm` (default: `True`)

- `prepare_prm` step 1 → `create_partner_central`
- `prepare_prm` step 3 → `deploy_post_prm`
- `prepare_prm` step 6 → `publish_community`
- `prepare_prm` step 7 → `assign_permission_sets`
- `prepare_prm` step 8 → `insert_quantumbit_prm_data`
- `prepare_prm` step 9 → `manage_context_definition`
- `deploy_post_prm_pricing` step 1 → `deploy_post_prm_pricing_objects`
- `deploy_post_prm_pricing` step 2 → `deactivate_changed_post_prm_pricing_decision_tables`
- `deploy_post_prm_pricing` step 3 → `deploy_post_prm_pricing_decision_tables`
- `deploy_post_prm_pricing` step 4 → `configure_pricing_recipe_table_mappings`
- `deploy_post_prm_pricing` step 5 → `apply_context_prm_pricing`
- `deploy_post_prm_pricing` step 6 → `deploy_post_prm_pricing_expression_sets`
- `deploy_post_prm_pricing` step 7 → `deploy_post_prm_pricing_flows`
- `deploy_post_prm_pricing` step 8 → `deploy_post_prm_pricing_permissionsets`
- `prepare_prm_pricing` step 1 → `deactivate_prm_expression_sets`
- `prepare_prm_pricing` step 3 → `assign_permission_sets`
- `prepare_prm_pricing` step 4 → `insert_quantumbit_prm_pricing_data`
- `prepare_prm_pricing` step 5 → `activate_prm_expression_sets`
- `prepare_prm_pricing` step 6 → `apply_procedure_plan_overlay`
- `refresh_all_decision_tables` step 8 → `refresh_dt_prm_pricing`
- `prepare_personas` step 18 → `assign_permission_sets`
- `run_qb_extracts` step 12 → `extract_qb_prm_data`
- `run_qb_extracts` step 14 → `extract_qb_prm_pricing_data`
- `run_qb_idempotency_tests` step 13 → `test_qb_prm_idempotency`
- `run_qb_idempotency_tests` step 15 → `test_qb_prm_pricing_idempotency`

### `prm_exp_bundle` (default: `False`)

- `prepare_prm` step 3 → `deploy_post_prm`
- `prepare_prm` step 7 → `assign_permission_sets`

### `prm_pricing` (default: `True`)

- `deploy_post_prm_pricing` step 1 → `deploy_post_prm_pricing_objects`
- `deploy_post_prm_pricing` step 2 → `deactivate_changed_post_prm_pricing_decision_tables`
- `deploy_post_prm_pricing` step 3 → `deploy_post_prm_pricing_decision_tables`
- `deploy_post_prm_pricing` step 4 → `configure_pricing_recipe_table_mappings`
- `deploy_post_prm_pricing` step 5 → `apply_context_prm_pricing`
- `deploy_post_prm_pricing` step 6 → `deploy_post_prm_pricing_expression_sets`
- `deploy_post_prm_pricing` step 7 → `deploy_post_prm_pricing_flows`
- `deploy_post_prm_pricing` step 8 → `deploy_post_prm_pricing_permissionsets`
- `prepare_prm_pricing` step 1 → `deactivate_prm_expression_sets`
- `prepare_prm_pricing` step 3 → `assign_permission_sets`
- `prepare_prm_pricing` step 4 → `insert_quantumbit_prm_pricing_data`
- `prepare_prm_pricing` step 5 → `activate_prm_expression_sets`
- `prepare_prm_pricing` step 6 → `apply_procedure_plan_overlay`
- `refresh_all_decision_tables` step 8 → `refresh_dt_prm_pricing`
- `prepare_personas` step 18 → `assign_permission_sets`
- `run_qb_extracts` step 14 → `extract_qb_prm_pricing_data`
- `run_qb_idempotency_tests` step 15 → `test_qb_prm_pricing_idempotency`

### `procedureplans` (default: `True`)

- `prepare_prm_pricing` step 6 → `apply_procedure_plan_overlay`
- `prepare_procedureplans` step 1 → `deploy_post_procedureplans`
- `prepare_procedureplans` step 2 → `activate_procedure_plan_expression_sets`
- `prepare_procedureplans` step 3 → `create_procedure_plan_definition`
- `prepare_procedureplans` step 4 → `insert_procedure_plan_data`
- `prepare_procedureplans` step 5 → `activate_procedure_plan_version`

### `procedureplans_active` (default: `False`)

- `prepare_procedureplans` step 5 → `activate_procedure_plan_version`

### `q3` (default: `False`)

- `prepare_product_data` step 3 → `insert_q3_pcm_data`
- `prepare_pricing_data` step 2 → `insert_q3_pricing_data`
- `prepare_dro` step 3 → `insert_q3_dro_data_scratch`
- `prepare_dro` step 4 → `insert_q3_dro_data_prod`
- `prepare_billing` step 3 → `insert_q3_billing_data`
- `prepare_tax` step 3 → `insert_q3_tax_data`
- `prepare_rating` step 3 → `insert_q3_rating_data`
- `prepare_rating` step 4 → `insert_q3_rating_entitlements_data`
- `prepare_rating` step 6 → `insert_q3_rates_data`
- `run_q3_idempotency_tests` step 7 → `test_q3_tax_idempotency`
- `run_q3_idempotency_tests` step 8 → `test_q3_billing_idempotency`

### `qb` (default: `True`)

- `prepare_product_data` step 1 → `deploy_post_qb_images`
- `prepare_product_data` step 2 → `insert_quantumbit_pcm_data`
- `prepare_product_data` step 3 → `insert_q3_pcm_data`
- `prepare_pricing_data` step 1 → `insert_quantumbit_pricing_data`
- `prepare_pricing_data` step 2 → `insert_q3_pricing_data`
- `prepare_pricing_data` step 3 → `insert_qb_price_revision_data`
- `prepare_pricing_data` step 5 → `start_first_search_index`
- `prepare_large_stx` step 5 → `seed_large_stx_favorites`
- `prepare_dro` step 2 → `insert_qb_dro_data`
- `prepare_dro` step 3 → `insert_q3_dro_data_scratch`
- `prepare_dro` step 4 → `insert_q3_dro_data_prod`
- `prepare_billing` step 2 → `insert_billing_data`
- `prepare_billing` step 3 → `insert_q3_billing_data`
- `prepare_billing` step 5 → `create_sequence_policies`
- `prepare_billing` step 9 → `validate_billing_structure`
- `prepare_billing` step 19 → `activate_ledger_rule_filters`
- `prepare_billing` step 22 → `seed_billing_arrangement_sample`
- `prepare_billing` step 24 → `activate_ledger_rule_filters`
- `prepare_prm` step 8 → `insert_quantumbit_prm_data`
- `prepare_prm_pricing` step 4 → `insert_quantumbit_prm_pricing_data`
- `prepare_billing_portal` step 6 → `create_billing_portal_sample_user`
- `prepare_billing_portal` step 7 → `assign_org_access`
- `prepare_billing_portal` step 8 → `assign_org_access`
- `prepare_tax` step 2 → `insert_tax_data`
- `prepare_tax` step 3 → `insert_q3_tax_data`
- `prepare_rating` step 1 → `insert_qb_rating_data`
- `prepare_rating` step 2 → `insert_qb_rating_entitlements_data`
- `prepare_rating` step 3 → `insert_q3_rating_data`
- `prepare_rating` step 4 → `insert_q3_rating_entitlements_data`
- `prepare_rating` step 5 → `insert_qb_rates_data`
- `prepare_rating` step 6 → `insert_q3_rates_data`
- `check_org_readiness` step 3 → `activate_ledger_rule_filters`
- `prepare_constraints` step 6 → `validate_cml`
- `prepare_constraints` step 7 → `import_cml`
- `prepare_constraints` step 8 → `import_cml`
- `prepare_constraints` step 9 → `manage_expression_sets`
- `prepare_constraints` step 10 → `manage_expression_sets`
- `prepare_approvals` step 4 → `insert_qb_approvals_data`
- `prepare_partner_workshop` step 1 → `assign_approver_group_members`
- `prepare_partner_workshop` step 2 → `seed_workshop_practice_entry`
- `prepare_partner_workshop` step 4 → `rebuild_search_index`
- `prepare_guidedselling` step 4 → `insert_qb_guidedselling_products_data`
- `prepare_guidedselling` step 10 → `deploy_post_qb_guidedselling`
- `prepare_guidedselling` step 11 → `deploy_post_guidedselling_access`
- `prepare_pricing_discovery` step 0 → `wait_for_search_index`
- `prepare_pricing_discovery` step 2 → `configure_product_discovery_settings`
- `prepare_pricing_discovery` step 3 → `configure_product_discovery_settings`
- `prepare_pricing_discovery` step 4 → `configure_search_index`
- `prepare_personas` step 19 → `grant_guided_selling_access`
- `run_qb_extracts` step 10 → `extract_qb_tax_data`
- `run_qb_extracts` step 11 → `extract_qb_billing_data`
- `run_qb_extracts` step 12 → `extract_qb_prm_data`
- `run_qb_extracts` step 13 → `extract_qb_approvals_data`
- `run_qb_extracts` step 14 → `extract_qb_prm_pricing_data`
- `run_qb_idempotency_tests` step 11 → `test_qb_tax_idempotency`
- `run_qb_idempotency_tests` step 12 → `test_qb_billing_idempotency`
- `run_qb_idempotency_tests` step 13 → `test_qb_prm_idempotency`
- `run_qb_idempotency_tests` step 14 → `test_qb_approvals_idempotency`
- `run_qb_idempotency_tests` step 15 → `test_qb_prm_pricing_idempotency`

### `quantumbit` (default: `True`)

- `prepare_integrations` step 1 → `deploy_post_integrations`
- `prepare_quantumbit` step 3 → `deploy_quantumbit`
- `prepare_quantumbit` step 12 → `assign_permission_sets`
- `prepare_quantumbit` step 13 → `deploy_post_setup_guide`
- `prepare_quantumbit` step 16 → `deploy_post_asset_lifecycle_actions`
- `prepare_quantumbit` step 17 → `assign_permission_sets`
- `prepare_quantumbit` step 18 → `deploy_post_brand_placeholders`
- `prepare_personas` step 10 → `assign_permission_sets`

### `rates` (default: `True`)

- `prepare_rating` step 5 → `insert_qb_rates_data`
- `prepare_rating` step 6 → `insert_q3_rates_data`
- `prepare_rating` step 7 → `activate_rating_records`
- `prepare_rating` step 8 → `activate_rating_records`
- `prepare_rating` step 9 → `activate_rates`

### `rating` (default: `True`)

- `extend_context_definitions` step 2 → `extend_context_definitions_concurrent` → `extend_context_rate_management`
- `extend_context_definitions` step 2 → `extend_context_definitions_concurrent` → `extend_context_rating_discovery`
- `prepare_rating` step 1 → `insert_qb_rating_data`
- `prepare_rating` step 2 → `insert_qb_rating_entitlements_data`
- `prepare_rating` step 3 → `insert_q3_rating_data`
- `prepare_rating` step 4 → `insert_q3_rating_entitlements_data`
- `prepare_rating` step 5 → `insert_qb_rates_data`
- `prepare_rating` step 6 → `insert_q3_rates_data`
- `prepare_rating` step 7 → `activate_rating_records`
- `prepare_rating` step 8 → `activate_rating_records`
- `prepare_rating` step 9 → `activate_rates`
- `prepare_rating` step 10 → `patch_liable_summary_dpe`
- `refresh_all_decision_tables` step 3 → `refresh_dt_asset`
- `refresh_all_decision_tables` step 4 → `refresh_dt_rating`
- `refresh_all_decision_tables` step 5 → `refresh_dt_rating_discovery`

### `refresh` (default: `False`)

- `prepare_billing` step 2 → `insert_billing_data`
- `prepare_billing` step 3 → `insert_q3_billing_data`
- `prepare_billing` step 4 → `insert_mfg_billing_data`
- `prepare_billing` step 5 → `create_sequence_policies`
- `prepare_billing` step 6 → `create_sequence_policies`
- `prepare_billing` step 9 → `validate_billing_structure`
- `prepare_billing` step 19 → `activate_ledger_rule_filters`
- `prepare_billing` step 21 → `create_invoice_schedulers`
- `prepare_billing` step 22 → `seed_billing_arrangement_sample`
- `prepare_billing` step 24 → `activate_ledger_rule_filters`
- `prepare_billing_portal` step 6 → `create_billing_portal_sample_user`
- `prepare_billing_portal` step 7 → `assign_org_access`
- `prepare_billing_portal` step 8 → `assign_org_access`
- `prepare_tax` step 2 → `insert_tax_data`
- `prepare_tax` step 3 → `insert_q3_tax_data`
- `prepare_tax` step 4 → `insert_mfg_tax_data`
- `prepare_rating` step 1 → `insert_qb_rating_data`
- `prepare_rating` step 2 → `insert_qb_rating_entitlements_data`
- `prepare_rating` step 3 → `insert_q3_rating_data`
- `prepare_rating` step 4 → `insert_q3_rating_entitlements_data`
- `prepare_rating` step 5 → `insert_qb_rates_data`
- `prepare_rating` step 6 → `insert_q3_rates_data`
- `prepare_rating` step 7 → `activate_rating_records`
- `prepare_rating` step 8 → `activate_rating_records`

### `sample_data` (default: `True`)

- `prepare_scratch` step 1 → `insert_scratch_data`
- `prepare_billing` step 22 → `seed_billing_arrangement_sample`
- `prepare_billing_portal` step 6 → `create_billing_portal_sample_user`
- `prepare_billing_portal` step 7 → `assign_org_access`
- `prepare_billing_portal` step 8 → `assign_org_access`

### `tax` (default: `True`)

- `prepare_integrations` step 1 → `deploy_post_integrations`
- `prepare_billing` step 3 → `insert_q3_billing_data`
- `prepare_billing` step 22 → `seed_billing_arrangement_sample`
- `prepare_billing_portal` step 6 → `create_billing_portal_sample_user`
- `prepare_billing_portal` step 7 → `assign_org_access`
- `prepare_billing_portal` step 8 → `assign_org_access`
- `prepare_tax` step 1 → `create_tax_engine`
- `prepare_tax` step 2 → `insert_tax_data`
- `prepare_tax` step 3 → `insert_q3_tax_data`
- `prepare_tax` step 4 → `insert_mfg_tax_data`
- `prepare_tax` step 5 → `activate_tax_records`
- `run_qb_extracts` step 10 → `extract_qb_tax_data`
- `run_qb_idempotency_tests` step 11 → `test_qb_tax_idempotency`
- `run_q3_idempotency_tests` step 7 → `test_q3_tax_idempotency`
- `run_q3_idempotency_tests` step 8 → `test_q3_billing_idempotency`
- `run_mfg_idempotency_tests` step 3 → `test_mfg_tax_idempotency`

### `tso` (default: `False`)

- `prepare_integrations` step 1 → `deploy_post_integrations`
- `prepare_tso` step 1 → `assign_org_access`
- `prepare_tso` step 3 → `deploy_post_tso`
- `prepare_tso` step 4 → `assign_org_access`
- `prepare_mcp` step 5 → `configure_salesforce_mcp_server`
- `prepare_mcp` step 6 → `assign_permission_sets_if_present`
- `prepare_billing` step 11 → `enable_timeline`
- `prepare_promotions` step 1 → `check_default_pricing_procedure`
- `prepare_promotions` step 2 → `deploy_promotions_settings`
- `prepare_promotions` step 3 → `deploy_promotions_settings_tso`
- `prepare_promotions` step 8 → `create_promotions_transaction_library`
- `prepare_promotions` step 9 → `add_promotion_execution_step`
- `prepare_promotions` step 10 → `set_default_promotions_library`
- `prepare_promotions` step 11 → `manage_promotions`
- `prepare_promotions` step 12 → `log_promotions_left_for_spin`
- `prepare_prm` step 3 → `deploy_post_prm`
- `prepare_prm` step 7 → `assign_permission_sets`
- `refresh_all_decision_tables` step 7 → `refresh_dt_commerce`
- `prepare_approvals` step 5 → `assign_permission_sets`
- `prepare_revenue_settings` step 4 → `enable_revenue_insights`

### `utils` (default: `True`)

- `prepare_utils` step 2 → `deploy_post_utils`
- `prepare_quantumbit` step 5 → `assign_permission_sets`
- `prepare_revenue_settings` step 1 → `configure_revenue_settings`
- `prepare_revenue_settings` step 2 → `configure_revenue_settings`
- `prepare_personas` step 9 → `assign_permission_sets`

### `ux` (default: `True`)

- `prepare_ux` step 1 → `assemble_and_deploy_ux`
- `prepare_ux` step 2 → `reorder_app_launcher`
- `prepare_ux` step 3 → `stamp_git_commit`

### `org_config.scratch` (runtime)

- `prepare_snapshot_org` step 1 → `fix_scratch_org_identity`
- `prepare_snapshot_org` step 2 → `set_scratch_org_password`
- `prepare_snapshot_org` step 5 → `deploy_scheduled_flows`
- `prepare_core` step 1 → `fix_scratch_org_identity`
- `prepare_core` step 2 → `set_scratch_org_password`
- `prepare_dro` step 3 → `insert_q3_dro_data_scratch`
- `prepare_dro` step 4 → `insert_q3_dro_data_prod`
- `purge_recycle_bin` step 1 → `empty_recycle_bin`

---

## Configuration Values

Non-boolean scalar values under `project.custom` used as YAML anchors for context definitions, dataset paths, sleep durations, etc.

| Key | Value |
|-----|-------|
| `asset_context_base_reference` | `AssetContext__stdctx` |
| `asset_context_default_mapping` | `AssetEntitiesMapping` |
| `asset_context_name` | `RLM_AssetContext` |
| `billing_context_base_reference` | `BillingContext__stdctx` |
| `billing_context_default_mapping` | `BSGEntitiesMapping` |
| `billing_context_name` | `RLM_BillingContext` |
| `billing_default_legal_entity_name` | `Default Legal Entity - US` |
| `billing_default_tax_treatment_name` | `Default Tax Policy` |
| `billing_default_treatment_name` | `Billing Treatment - USA - Advance` |
| `cart_context_base_reference` | `CommerceCartContextDefinition__stdctx` |
| `cart_context_default_mapping` | `CommerceCartMapping` |
| `cart_context_name` | `RLM_CommerceCartContext` |
| `collection_plan_segment_context_base_reference` | `CollectionPlanSegmentContext__stdctx` |
| `collection_plan_segment_context_default_mapping` | `CollectionPlanContextMapping` |
| `collection_plan_segment_context_name` | `RLM_CollectionPlanSegmentCtx` |
| `configurator_flow_dataset` | `datasets/sfdmu/configurator-flow` |
| `context_definition_label` | `RLM_SalesTransactionContext` |
| `contracts_context_base_reference` | `ContractsContextDefinition__stdctx` |
| `contracts_context_default_mapping` | `OppToCntrPersistenceMapping` |
| `contracts_context_name` | `RLM_ContractsContext` |
| `contracts_extraction_context_base_reference` | `ContractsExtractionContext__stdctx` |
| `contracts_extraction_context_default_mapping` | `DocExtrctPersistenceMapping` |
| `contracts_extraction_context_name` | `RLM_ContractsExtractionContext` |
| `core_pricing_recipe_table_mappings` | `datasets/tooling/PricingRecipeTableMappings/core_ngp_default.json` |
| `default_context_start_date` | `2020-01-01T00:00:00.000Z` |
| `default_context_ttl` | `30` |
| `flag_rules_allow` | `` |
| `fuel_cell_constraints_data_dir` | `datasets/constraints/mfg/fuelCell` |
| `fulfillment_asset_context_base_reference` | `FulfillmentAssetContext__stdctx` |
| `fulfillment_asset_context_default_mapping` | `FulfillAssetEntitiesMapping` |
| `fulfillment_asset_context_name` | `RLM_FulfillmentAssetContext` |
| `generator_set_constraints_data_dir` | `datasets/constraints/mfg/genSet` |
| `locale` | `en_US` |
| `mfg_aaf_dataset` | `datasets/sfdmu/mfg/en-US/mfg-aaf` |
| `mfg_billing_dataset` | `datasets/sfdmu/mfg/en-US/mfg-billing` |
| `mfg_dro_dataset` | `datasets/sfdmu/mfg/en-US/mfg-dro` |
| `mfg_guidedselling_products_dataset` | `datasets/sfdmu/mfg/en-US/mfg-guidedselling-products` |
| `mfg_pcm_dataset` | `datasets/sfdmu/mfg/en-US/mfg-pcm` |
| `mfg_pricing_dataset` | `datasets/sfdmu/mfg/en-US/mfg-pricing` |
| `mfg_rebates_dataset` | `datasets/sfdmu/mfg/en-US/mfg-rebates` |
| `mfg_tax_dataset` | `datasets/sfdmu/mfg/en-US/mfg-tax` |
| `prm_pricing_procedure_plan_overlay` | `datasets/procedure_plan_overlays/prm_pricing.json` |
| `prm_pricing_recipe_table_mappings` | `datasets/tooling/PricingRecipeTableMappings/prm_ngp_default.json` |
| `procedure_plan_definition_description` | `Procedure Plan Definition for Quote Pricing` |
| `procedure_plan_definition_developer_name` | `RLM_Quote_Pricing_Procedure_Plan` |
| `procedure_plan_definition_name` | `RLM_Quote_Pricing_Procedure_Plan` |
| `procedure_plan_definition_primary_object` | `Quote` |
| `procedure_plan_definition_process_type` | `Default` |
| `procedure_plan_definition_sub_type` | `RevenueCloud` |
| `procedure_plan_definition_version_developer_name` | `RLM_Quote_Pricing_Procedure_Plan` |
| `procedure_plan_definition_version_effective_from` | `2026-01-01T00:00:00.000Z` |
| `procedure_plan_definition_version_effective_to` | `None` |
| `procedure_plan_definition_version_rank` | `1` |
| `procedure_plan_definition_version_read_context_mapping` | `QuoteEntitiesMapping` |
| `procedure_plan_definition_version_save_context_mapping` | `QuoteEntitiesMapping` |
| `procedure_plans_dataset` | `datasets/sfdmu/procedure-plans` |
| `product_dataset` | `qb` |
| `product_discovery_context_base_reference` | `ProductDiscoveryContext__stdctx` |
| `product_discovery_context_default_mapping` | `ProductDiscoveryMapping` |
| `product_discovery_context_name` | `RLM_ProductDiscoveryContext` |
| `q3_billing_dataset` | `datasets/sfdmu/q3/en-US/q3-billing` |
| `q3_dro_dataset` | `datasets/sfdmu/q3/en-US/q3-dro` |
| `q3_pcm_dataset` | `datasets/sfdmu/q3/en-US/q3-pcm` |
| `q3_pricing_dataset` | `datasets/sfdmu/q3/en-US/q3-pricing` |
| `q3_rates_dataset` | `datasets/sfdmu/q3/en-US/q3-rates` |
| `q3_rating_dataset` | `datasets/sfdmu/q3/en-US/q3-rating` |
| `q3_rating_entitlements_dataset` | `datasets/sfdmu/q3/en-US/q3-rating-entitlements` |
| `q3_tax_dataset` | `datasets/sfdmu/q3/en-US/q3-tax` |
| `quantumbit_approvals_dataset` | `datasets/sfdmu/qb/en-US/qb-approvals` |
| `quantumbit_billing_dataset` | `datasets/sfdmu/qb/en-US/qb-billing` |
| `quantumbit_bundle_constraints_data_dir` | `datasets/constraints/qb/QuantumBitBundle` |
| `quantumbit_clm_dataset` | `datasets/sfdmu/qb/en-US/qb-clm` |
| `quantumbit_dro_dataset` | `datasets/sfdmu/qb/en-US/qb-dro` |
| `quantumbit_guidedselling_products_dataset` | `datasets/sfdmu/qb/en-US/qb-guidedselling-products` |
| `quantumbit_price_revision_dataset` | `datasets/sfdmu/qb/en-US/qb-price-revision` |
| `quantumbit_pricing_dataset` | `datasets/sfdmu/qb/en-US/qb-pricing` |
| `quantumbit_prm_dataset` | `datasets/sfdmu/qb/en-US/qb-prm` |
| `quantumbit_prm_pricing_dataset` | `datasets/sfdmu/qb/en-US/qb-prm-pricing` |
| `quantumbit_product_dataset` | `datasets/sfdmu/qb/en-US/qb-pcm` |
| `quantumbit_rates_dataset` | `datasets/sfdmu/qb/en-US/qb-rates` |
| `quantumbit_rating_dataset` | `datasets/sfdmu/qb/en-US/qb-rating` |
| `quantumbit_rating_entitlements_dataset` | `datasets/sfdmu/qb/en-US/qb-rating-entitlements` |
| `quantumbit_tax_dataset` | `datasets/sfdmu/qb/en-US/qb-tax` |
| `quantumbit_transactionprocessingtypes_dataset` | `datasets/sfdmu/qb/en-US/qb-transactionprocessingtypes` |
| `rate_management_context_base_reference` | `RateManagementContext__stdctx` |
| `rate_management_context_default_mapping` | `DefaultUsageMapping` |
| `rate_management_context_name` | `RLM_RateManagementContext` |
| `rating_discovery_context_base_reference` | `RatingDiscoveryContext__stdctx` |
| `rating_discovery_context_default_mapping` | `CatalogMapping` |
| `rating_discovery_context_name` | `RLM_RatingDiscoveryContext` |
| `sales_transaction_context_base_reference` | `SalesTransactionContext__stdctx` |
| `sales_transaction_context_default_mapping` | `QuoteEntitiesMapping` |
| `sales_transaction_context_name` | `RLM_SalesTransactionContext` |
| `server2_constraints_data_dir` | `datasets/constraints/qb/Server2` |
| `sleep_default` | `30` |

---

## YAML Anchors (lists/maps)

These `project.custom` entries are YAML anchors (lists or maps) reused throughout the file for permission sets, decision tables, dataset paths, etc.

### `dt_activation_decision_tables`

*3 items:*

- `RLM_ProductCategoryQualification`
- `RLM_ProductQualification`
- `RLM_CostBookEntries`

### `dt_asset_decision_tables`

*8 items:*

- `Asset_Action_Source_Entries_Decision_Table_V2`
- `Asset_Rate_Card_Entry_Resolution_V2`
- `Asset_Rate_Decision_Table_V2`
- `Asset_Tier_based_Rate_Adjustment_V2`
- `Asset_Volume_based_Rate_Adjustment_V2`
- `Asset_Rate_Adjustment_Resolution_Entries`
- `Asset_Rate_Card_Entry_Resolution_Entries`
- `Commitment_based_Rate_Adjustment`

### `dt_commerce_decision_tables`

*5 items:*

- `Price_Book_Entry_Commerce_V2`
- `Price_Book_Entry_For_Unit_Price_Commerce_V1`
- `Pricebook_Entry_Adjustment_Commerce_V1`
- `Range_Based_Adjustments_Commerce_V1`
- `Slab_Based_Adjustments_Commerce_V1`

### `dt_default_pricing_decision_tables`

*11 items:*

- `Attribute_Based_Adjustment_Decision_Table`
- `Bundle_Based_Adjustment_Decision_Table`
- `Contract_Pricing_Adjustment_Tiers`
- `Contract_Pricing_Entries_Decision_Table`
- `Contract_Pricing_Volume_Tiers`
- `Price_Adjustment_Tier_Decision_Table`
- `Price_Book_Entry_Decision_Table_v2`
- `Tiered_Adjustment_Tier_Decision_Table`
- `StandardTax`
- `Index_Rate_Decision_Table`
- `RLM_CostBookEntries`

### `dt_dro_decision_tables`

*2 items:*

- `FulfillmentFalloutRules`
- `Fulfillment_Step_Jeopardy_Rule_Decision_Table`

### `dt_pricing_discovery_decision_tables`

*2 items:*

- `Asset_Action_Source_Entries_Decision_Table_V2`
- `Derived_Pricing_Entries_Decision_Table`

### `dt_prm_pricing_decision_tables`

*1 items:*

- `RLM_Channel_Program_Level_Partner`

### `dt_rating_decision_tables`

*22 items:*

- `Asset_Action_Source_Entries_Decision_Table_V2`
- `Asset_Rate_Card_Entry_Resolution_V2`
- `Asset_Rate_Card_Entry_Resolution_Entries`
- `Asset_Rate_Decision_Table_V2`
- `Asset_Rate_Adjustment_Resolution_Entries`
- `Asset_Tier_based_Rate_Adjustment_V2`
- `Asset_Volume_based_Rate_Adjustment_V2`
- `Attribute_based_Rate_Adjustment_by_Rate_Card_Entry_ID`
- `Binding_Object_Rate_Card_Entry_Resolution_V2`
- `Binding_Object_Rate_Card_Entry_Resolution_Entries_v2`
- `Binding_Object_Rate_Decision_Table_V2`
- `Binding_Object_Rate_Adjustment_Resolution_Entries`
- `Binding_Object_Tier_based_Rate_Adjustment_V2`
- `Binding_Object_Volume_based_Rate_Adjustment_V2`
- `Commitment_based_Rate_Adjustment`
- `Rate_Adjustment_by_Attribute_Entries_2`
- `Rate_Adjustment_by_Tier_Entries_2`
- `Rate_Adjustment_by_Volume_Entries_2`
- `Rate_Card_Entries_2`
- `Tier_based_Rate_Adjustment_by_Rate_Card_Entry_ID`
- `Volume_based_Rate_Adjustment_by_Rate_Card_Entry_ID`
- `Index_Rate_Decision_Table`

### `dt_rating_discovery_decision_tables`

*6 items:*

- `Binding_Object_Rate_Adjustment_Resolution_Entries`
- `Binding_Object_Rate_Card_Entry_Resolution_Entries_v2`
- `Pricebook_Rate_Card_Decision_Table`
- `Rate_Adjustment_by_Attribute_Resolution_Decision_Table`
- `Rate_Adjustment_by_Tier_Resolution_Decision_Table`
- `Rate_Card_Entry_Resolution_Entries_2`

### `ps_aea`

*4 items:*

- `RLM_QuotingAgent`
- `RLM_QuotingAssistant`
- `RLM_BillingEmployeeAgent`
- `RLM_ApprovalAgent`

### `ps_agent_access`

*2 items:*

- `RLM_AgentAccess`
- `RLM_AgentAccessAdmin`

### `ps_agent_access_persona`

*1 items:*

- `RLM_AgentAccess`

### `ps_approval_status_edit`

*1 items:*

- `RLM_ApprovalStatusEdit`

### `ps_approvals`

*1 items:*

- `RLM_Approvals`

### `ps_calmdelete`

*1 items:*

- `RLM_CALM_SObject_Access`

### `ps_constraints`

*1 items:*

- `RLM_Constraints`

### `ps_docgen`

*1 items:*

- `RLM_DocGen`

### `ps_dro_integrations`

*1 items:*

- `DRO_Integrations`

### `ps_guidedselling`

*2 items:*

- `OmniStudioAdmin`
- `ProductCatalogManagementAdministrator`

### `ps_guidedselling_metadata`

*1 items:*

- `RLM_Guided_Selling`

### `ps_guidedselling_persona`

*2 items:*

- `OmniStudioExecution`
- `RLM_Guided_Selling_Seller`

### `ps_large_stx`

*1 items:*

- `RLM_LargeSalesTransaction`

### `ps_mfg_aaf`

*1 items:*

- `RLM_MFG_AAF`

### `ps_mfg_guidedselling`

*1 items:*

- `RLM_MFG_Guided_Selling`

### `ps_persona_sales_rep`

*1 items:*

- `RLM_QuantumBit_Sales_Representative`

### `ps_prm`

*1 items:*

- `RLM_PRM`

### `ps_prm_pricing`

*1 items:*

- `RLM_PRM_Pricing`

### `ps_prm_pricing_persona`

*1 items:*

- `RLM_PRM_QuoteCreation`

### `ps_quantumbit`

*1 items:*

- `RLM_QuantumBit`

### `ps_quantumbit_demo_setup`

*1 items:*

- `RLM_QuantumBitDemoSetup`

### `ps_utils`

*8 items:*

- `RLM_ExpressionSetManager`
- `RLM_UtilitiesPermset`
- `RLM_DecisionTableManager`
- `RLM_RebuildSearchIndex`
- `RLM_UsageUploader`
- `RLM_UsageOrchestration`
- `RLM_UsageDatatables`
- `RLM_RenewalQuotes`

### `ps_utils_persona`

*4 items:*

- `RLM_DecisionTableManager`
- `RLM_RenewalQuotes`
- `RLM_UsageDatatables`
- `RLM_UsageUploader`
