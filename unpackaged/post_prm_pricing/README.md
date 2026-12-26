# PRM Pricing Metadata (`post_prm_pricing`)

This bundle contains PRM pricing metadata deployed through the
`prm_pricing` feature path (`prepare_prm_pricing`). Baseline PRM site and
partner-channel metadata remains in `unpackaged/post_prm/`.

## Deployment Path

- Flow: `prepare_prm_pricing`
- Gate from `prepare_prm`: `project_config.project__custom__prm` and
  `project_config.project__custom__prm_pricing`
- Metadata deploy task group: `deploy_post_prm_pricing_*`
- Default branch state: `prm_pricing=true` (enabled by default since PRM pricing integration)

## Component Inventory

### Custom Fields

| Object | Fields |
| ------ | ------ |
| `Account` | `RLM_Primary_Distributor__c`, `RLM_Primary_Reseller__c` |
| `ChannelProgramLevel` | `RLM_Adjustment_Type__c`, `RLM_Adjustment_Value__c`, `RLM_Discount_Rate__c` |
| `ChannelProgramMember` | `RLM_Adjustment_Type__c`, `RLM_Adjustment_Value__c`, `RLM_Discount_Rate__c` |
| `Quote` | `RLM_Distributor_Account__c` |
| `QuoteLineItem` | `RLM_Distributor_Discount_Percent__c`, `RLM_Distributor_Unit_Price__c`, `RLM_Partner_Net_Total_Price__c` |

The four Channel Program fields that also exist in `post_prm` are kept
metadata-identical so `post_prm_pricing` redeploys them as a no-op when the
pricing feature is active.

### Pricing and Automation Metadata

- Decision table: `RLM_Channel_Program_Level_Partner`
- Pricing procedure: `RLM_PRM_DISTI_Pricing_Procedure`
- Flows: `RLM_Create_New_Quote`, `RLM_Update_Channel_Program_Member`
- Permission sets: `RLM_PRM_Pricing`, `RLM_PRM_QuoteCreation`

`RLM_PRM_Pricing` grants read/edit access to the 12 fields above. The build assigns
it to the running user.

`RLM_PRM_QuoteCreation` is for people who make quotes. It grants read on the two
`Account` fields and read and edit on `Quote.RLM_Distributor_Account__c`, and
nothing else. `prepare_personas` step 18 assigns it to the sales rep persona.

This bundle's `RLM_Create_New_Quote`, the flow behind the **New Quote** button on an
opportunity, replaces the one in `force-app`. It also sets the quote's partner and
distributor from the account's reseller, with the access of the user who runs it. For a
user with none of the three fields it fails on every account, one with no reseller
included [Measured: 2026-12-26, 264, scratch]. Without only the account's distributor it
fails on accounts that have a reseller [Measured: 2026-12-26, 264, scratch, manufacturing
build only]. So give one of the two sets to everyone who uses the button.

`RLM_PRM_QuoteCreation` is also enough to price the quote. With the procedure plan
inactive, as a default build leaves it, distributor pricing doesn't run and the three
`QuoteLineItem` fields stay blank. With the plan active, a sales rep with this set
repriced a quote with a distributor, and pricing filled the three fields with the same
values as for an administrator [Measured: 2026-12-26, 264, scratch, one quote line]. The rep
can't see those fields; `RLM_PRM_Pricing` shows them.

When the quote can't be created, the flow shows the platform's reason. Keep the two
versions of the flow the same apart from the partner and the distributor:
`tests/test_new_quote_flow.py` compares them.

## Context Mapping

PRM pricing expects these context additions on `RLM_SalesTransactionContext`:

- `SalesTransaction`: `RLM_Distributor_Account__c`, `PartnerAccount__c`
- `SalesTransactionItem`: `RLM_Distributor_Unit_Price__c`,
  `RLM_Distributor_Discount_Percent__c`,
  `RLM_Partner_Net_Total_Price__c`
- Transient `SalesTransactionItem` attribute:
  `RLM_Transient_Distributor_Discount_Percent__c`

The transient attribute is mapped to the `QuoteLineItem` node without
source-field hydration. The plan lives in
`datasets/context_plans/PrmPricing/contexts/prm_pricing.json` and is applied by
`apply_context_prm_pricing`.

## Pricing Recipe Table Mappings

Pricing procedure lookup tables require `PricingRecipeTableMapping` records in
the target org. These records are Tooling API data, not deployable metadata.

Shared/default pricing owns the core cost-book mapping:

- Payload: `datasets/tooling/PricingRecipeTableMappings/core_ngp_default.json`
- Task: `configure_core_pricing_recipe_table_mappings`
- Flow: `prepare_expression_sets`
- Mapping: `NGPDefaultRecipe` + `RLM_CostBookEntries` + `ListPrice`

PRM pricing owns the PRM channel-program lookup mapping:

- Payload: `datasets/tooling/PricingRecipeTableMappings/prm_ngp_default.json`
- Task: `configure_pricing_recipe_table_mappings`
- Flow: `deploy_post_prm_pricing`
- Mapping: `NGPDefaultRecipe` + `RLM_Channel_Program_Level_Partner` +
  `PriceAdjustmentMatrix`

The PRM payload also includes the shared `RLM_CostBookEntries` mapping
idempotently. In a full org-prep run it is already created by
`prepare_expression_sets`; keeping it in the PRM payload lets direct
`prepare_prm_pricing` runs repair the prerequisite before deploying the PRM
pricing procedure.

Missing decision tables are treated as hard prerequisite failures by default.
Use `skip_missing_tables: true` only for explicit diagnostic runs where warning
and skip behavior is intentional.

## Data and Procedure Plan Overlays

`prepare_prm_pricing` also loads feature-scoped data after metadata deployment:

- `datasets/sfdmu/qb/en-US/qb-prm-pricing/` seeds PRM pricing partner data and
  Account self-lookups when `qb=true`.
- `datasets/procedure_plan_overlays/prm_pricing.json` adds the PRM conditional
  branch to `RLM_Quote_Pricing_Procedure_Plan` when `procedureplans=true`.

The plan is built **inactive** by default (`procedureplans_active: false`; see
`datasets/sfdmu/procedure-plans/README.md` → *Activation*). `RLM_PRM_DISTI_Pricing_Procedure`
runs only through the plan, so **distributor pricing doesn't run** until the plan is active.
Set `procedureplans_active: true` for a PRM demo that needs it. You then accept the plan's
incomplete waterfall and the doubled price revision.

The procedure-plan overlay is applied by `apply_procedure_plan_overlay`,
which resolves parent IDs directly and runs through a guarded
deactivate/apply/verify sequence. It reactivates the plan only if it was active
before, so the default inactive plan stays inactive.

## UX Sources

PRM pricing UX is assembled from `templates/` and generated into
`unpackaged/post_ux/` by `assemble_and_deploy_ux`; do not edit generated
`post_ux` files directly.

Source templates:

- `templates/applications/patches/prm_pricing/RLM_Revenue_Cloud.patch.xml`
- `templates/flexipages/patches/prm_pricing_standard/RLM_Account_Record_Page.yml` (base and payments pages, `quantumbit` off)
- `templates/flexipages/patches/prm_pricing_quantumbit/RLM_Account_Record_Page.yml` (`quantumbit` on)
- `templates/flexipages/patches/prm_pricing/RLM_Quote_Record_Page.yml`
- `templates/flexipages/standalone/prm_pricing/RLM_Channel_Program_Record_Page.flexipage-meta.xml`
- `templates/flexipages/standalone/prm_pricing/RLM_Channel_Program_Level_Record_Page.flexipage-meta.xml`

Generated outputs include the PRM pricing application patch, Account and Quote
record page changes, and standalone Channel Program / Channel Program Level
record pages under `unpackaged/post_ux/`.

## Shared Core Dependencies

`RLM_PRM_DISTI_Pricing_Procedure` reuses shared cost-book pricing assets:

- `RLM_CostBookEntries` decision table from `unpackaged/pre/5_decisiontables/`
- `NGPDefaultRecipe` mapping for `RLM_CostBookEntries`
- deploy-time lookup ID transform `__LOOKUPID_RLM_COSTBOOKENTRIES__`

PRM-specific ownership remains limited to PRM fields, context extensions,
`RLM_Channel_Program_Level_Partner`, `RLM_PRM_DISTI_Pricing_Procedure`, PRM
flows, `RLM_PRM_Pricing`, `RLM_PRM_QuoteCreation`, feature-scoped data overlays, and
PRM pricing UX.
