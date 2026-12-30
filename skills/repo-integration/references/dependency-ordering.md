# Dependency Ordering Rules

## Metadata Deploy Ordering

### Pre-deploy numbered directories

`unpackaged/pre/` subdirectories deploy alphabetically (numbered prefixes
control order):

| Dir | Deploys | Why First |
|-----|---------|-----------|
| `1_settings/`, `2_settings/` | Org settings (`ensure_pricing_schedules` redeploys only `2_settings/IndustriesPricing.settings-meta.xml`) | Features must be enabled before metadata that uses them |
| `3_permissionsetgroups/` | PSGs, plus repo-owned permission sets they include | PSG metadata deploys here; references PSLs from `force-app/`. A permission set a PSG includes (e.g. `RLM_BillingAccountFieldAccess`) lives in this folder so it deploys in the same bundle |
| `4_tax/` | Tax adapter Apex | Must exist before the tax metadata and data that reference it |
| `5_decisiontables/` | Decision table definitions | Must exist before expression sets or flows reference them |
| `6_fields/` | Custom fields the context plans map (e.g. `QuoteLineItem.RLM_Contract_Applied_Unit_Price__c`) | A context plan's mapping needs its field, and `extend_context_definitions` runs before `prepare_expression_sets` deploys the procedure that reads the tag |

### Profile strip-and-build

The `force-app/` Admin profile is **classAccesses only**:
- Step 5 (`deploy_full`): profile with no layout assignments
- Step 31 (`prepare_ux`): full profile from `templates/profiles/base/` + patches

### Object metadata strip-and-build

These standard objects have `actionOverrides`, `compactLayoutAssignment` or both
in `templates/objects/base/` (NOT `force-app/`):
- Asset, Contract, Quote, Order, OrderItem, QuoteLineItem, FulfillmentOrderLineItem

They deploy at step 31 after referenced flexipages exist. The `force-app/`
paths are forceignored.

### Metadata dependencies

| Depends On | Must Deploy First | Reason |
|-----------|-------------------|--------|
| Custom fields | `unpackaged/pre/` or `force-app` | Referenced by flows, LWC, Apex |
| Expression sets | `force-app/main/default/expressionSetDefinition/` | Referenced by pricing/rating procedures |
| Decision tables | `unpackaged/pre/5_decisiontables/` | Referenced by pricing/rating flows |
| Permission sets | `force-app/main/default/permissionsets/` | Must exist before assignment |
| Context definitions | Extended at runtime | Created by `extend_context_*` tasks |
| Flexipages/compact layouts | `templates/` → `unpackaged/post_ux/` | Referenced by actionOverrides |
| Content assets | A bundle deployed before the page or app that names them | Named by developer name |

**Never ship different images under one content asset name in two bundles that both deploy.** The first file stays: a second
deploy under the same developer name succeeds, but adds no version and changes no bytes
[Measured: 2026-12-22, 264]. A later bundle cannot overwrite a placeholder, so gate the bundles
so that only one runs, as `deploy_quantumbit`, `deploy_post_badger` and `deploy_post_brand_placeholders` do.

---

## Data Dependencies

| Load Order | Plan | Depends On |
|-----------|------|------------|
| 0 | qb-approvals | post_approvals metadata + email templates; no product data. Loads in step 7 (when `approvals`, with `qb` or `mfg`) |
| 1 | qb-pcm (products) | None |
| 2 | qb-pricing | qb-pcm |
| 2b | qb-price-revision | None (no lookups); loads right after qb-pricing (`prepare_pricing_data` step 3); refresh `Index_Rate_Decision_Table` after |
| 3 | qb-dro | qb-pcm |
| 4 | qb-tax | qb-pcm |
| 5 | qb-billing | qb-pcm + qb-tax (LegalEntity, Readonly; qb-tax creates it) |
| 6 | qb-clm | qb-pcm |
| 7 | qb-rating | qb-pcm (loads its own UsageResourceBillingPolicy and UsageResource; qb-billing loads neither) |
| 7b | qb-rating-entitlements | qb-rating (PURs must exist; their Ids are resolved on the target org at load time) |
| 8 | qb-rates | qb-pcm + qb-rating (PURs must exist) + qb-pricing (PriceBook2) |
| 9 | qb-guidedselling-products | qb-pcm + `deploy_post_guidedselling` Product2 fields |

## Deletion Order

Reverse dependency order (children before parents):
1. Delete rates data (the usual order; `delete_qb_rating_data` does not need it first)
2. Delete rating data (PUG → PURP → PUR)
3. Delete billing data (Draft records only; Active billing treatments cannot be deleted)
4. Delete tax data (TaxTreatment → TaxPolicy → TaxEngine → LegalEntity; after billing, whose records look up LegalEntity)
5. Delete pricing data
6. Delete PCM data (products last)

A build activates qb-billing's treatments, and Active billing treatments can never be deleted. An Active LegalEntity cannot be deleted either, and it cannot be set Inactive while it has an accounting period (qb-billing loads them) or is the org-wide default (measured on a 264 scratch org, 2026-11-30). So steps 3 and 4 cannot be fully undone on a built org, and a full teardown means a fresh org. Nothing in the repo deletes qb-tax records, and `delete_draft_billing_records` removes only Draft billing records. See [the plan dependency graph](../../sfdmu-data-plans/references/plan-dependency-graph.md#deletion-order).

---

## Data vs Metadata — Choosing the Right Mechanism

| What You're Creating | Mechanism | Why |
|---------------------|-----------|-----|
| Object/field definitions, LWC, Apex, flows | Metadata API deploy | Declarative metadata |
| Bulk records (products, prices, policies) | SFDMU data plan | Bulk load with externalId matching |
| Context definition attributes | Connect API (Python task) | No Metadata API support |
| Lightning Email Templates (approval) | REST API sidecar task | EmailTemplatePage can't deploy |
| Procedure Plan definitions | Connect API (Python task) | API-only creation |
| Setup page toggles | Robot Framework | Most have no Metadata API field; at least Default Catalog and Design Document Templates do [Measured: 2026-12-24, 264, default Enterprise scratch], as does Timeline (`enableTimelinePref`, [Repo]). `configure_product_discovery_settings` deploys the Default Catalog; Design Document Templates is still set in the browser, and `enable_timeline` still runs on `billing_ui` builds other than TSO (it skips when Timeline is already on) |
| Org settings (pricing/billing enabled) | Settings XML | Standard metadata |
| App Launcher ordering | Aura XHR (Robot task) | SortOrder is platform read-only |
| Record state changes (activate/deactivate) | Apex script or management task | Requires DML with constraints |

---

## Post-Load Activation Patterns

| What | Activation Task | Key Constraint |
|------|----------------|----------------|
| PUR/PUG (rating) | `activate_rating_records` (Apex) | PURs activate in dependency order; TokenResourceId conflict; with `param1` `strict` (a build with `refresh` off) fails when a PUR or PUG stays Draft |
| Decision tables | `activate_decision_tables` / `refresh_dt_*` | Deactivate before deploy; refresh after all data loaded |
| Expression set versions | `activate_and_deploy_expression_sets` | Must set Rank before activation |
| Billing treatments | `activate_billing_records` (treatment items, then treatments, then policies) | Active records can never be deleted |
| Flows | `manage_flows` (activate) | Version management |
| DocGen templates | `activate_docgen_templates` | Binary content fix needs the deploy, not the activation |

---

## `prepare_rlm_org` Step Ordering

| Step | Sub-flow | What happens |
|------|---------|--------------|
| 1 | prepare_core | PSLs, PSGs, context defs, deploy_pre; then estimated tax off (unless `quote_est_tax` and `tax`; prepare_tax turns it on after the tax engine, before prepare_prm grants its fields) |
| 2 | prepare_decision_tables | DT lifecycle |
| 3 | prepare_expression_sets | ES lifecycle |
| 4 | prepare_payments | Payments webhook + metadata |
| 5 | deploy_full | `force-app/` bundle |
| 6 | prepare_price_adjustment_schedules | Activates two price adjustment schedules (Apex) |
| 7 | prepare_quantumbit | Build support bundle (every build; steps 31, 37 and 38 need it), tools (`utils`), approvals (`approvals`), the `RLM_QuantumBit` permission set (every build), the brand (`quantumbit` or `badger`) or, with neither on, the placeholder logos steps 10 and 31 name; the mock integrations (`dro`, `tax`, `clm`, `tso` or `quantumbit`); Data Pipelines setting (`analytics`) |
| 8 | prepare_product_data | qb product images, PCM (with their URLs), Q3; sets the org-wide default configurator flow |
| 9 | prepare_pricing_data | Pricing; then the first search index build (async, when `index_and_search`), which step 27 waits for before it turns on Index and Search |
| 10 | prepare_docgen | DocGen |
| 11 | prepare_dro | DRO + fulfillment scope |
| 12 | prepare_tax | Tax engine, data, activation; then estimated tax on (when `quote_est_tax` and `tax`) |
| 13 | prepare_billing | Billing |
| 14 | prepare_collections | Collections & Recovery: matrix + post_collections + case flow (when `collections`) |
| 15 | prepare_analytics | CRM Analytics replication |
| 16 | prepare_clm | CLM |
| 17 | prepare_rating | Rating + rates + activation |
| 18 | apply_context_approvals | Approval context tags (when `approvals`); step 19's approval steps write them |
| 19 | activate_and_deploy_expression_sets | ES activation, with the approval steps merged in (when `approvals`) |
| 20 | prepare_tso | PSGs, deploy and permission sets (when `tso`); the template org permission sets the org has (every build) |
| 21 | prepare_procedureplans | Procedure plan definitions |
| 22 | prepare_prm | PRM community + data |
| 23 | prepare_agents | Agent classes + deploy |
| 24 | prepare_constraints | Constraints + CML |
| 25 | prepare_guidedselling | Guided selling PSets + metadata + Product2 field values (qb-guidedselling-products, when `qb`); then the same for manufacturing (when `mfg_guidedselling`): its scripts embed one from `post_guidedselling`, and its values (mfg-guidedselling-products) need mfg-pcm; then the QuantumBit scripts (when `qb`), and last the sellers' access, which the org refuses without a guided selling script |
| 26 | prepare_revenue_settings | Revenue Settings (Robot) |
| 27 | prepare_pricing_discovery | Pricing discovery refresh, product discovery settings (when `qb` or `mfg`), then the PCM catalog search index build (async): load products and configure the index before it |
| 28 | prepare_large_stx | Large Transaction setting first (`post_large_stx_settings`), then large-deal sales-transaction metadata (when `large_stx`) |
| 29 | prepare_personas | Persona profiles + PSGs + Sales Rep scratch user (when `personas`) |
| 30 | prepare_manufacturing | Manufacturing settings first (`post_manufacturing_settings`), then fields, Apex and access, then flows (when `mfg_core`); then the context plan and fulfillment data (when `mfg`): two of its steps name those flows; then the document templates (when `mfg_docgen`), which use `post_docgen`'s data mappers; then account forecasting (when `mfg_aaf`): fields, access, dimension, forecast set, data; last, the rebate job and its sample program, whose rebate type looks up that job (when `mfg_rebates`) |
| 31 | prepare_ux | UX assembly + deploy (when `ux`) |
| 32 | prepare_scratch | Sample Account, Contact and BillingAccount data (when `sample_data`, on any org type) |
| 33 | refresh_all_decision_tables | DT cache refresh |
| 35 | purge_recycle_bin | Recycle Bin purge (scratch orgs only) |
| 36 | prepare_mcp | MCP surface: ECA + server config (when `mcp`); clone invocable + custom server (when `mcp_custom_server`) |
| 37 | stamp_git_commit | After every step that changes the org |
| 38 | wait_for_org_readiness | Always last: waits for the async work of steps 27 and 33 |

### Partial object deploys and retrieved pages

- A partial `CustomObject` deploy (a few fields only) resets that object's
  `compactLayoutAssignment`; redeploy the full object metadata or restore the
  assignment afterwards [Measured: 2026-12-16, 264.15.x (USA1016), ent-r1 harness build].
- A shipped page retrieved from an org (for example `RLM_Quote_Record_Page`) may
  not redeploy elsewhere when it names fields the target lacks (ramp uplift
  fields were rejected); deploy a copy without them [Measured: 2026-12-16, 264.15.x (USA1016), ent-r1 harness build].
