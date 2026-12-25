# Pricing Recipes

> Sub-file of `skills/pricing-setup/SKILL.md`. Release 264 / API v68.0. Sources:
> `ind.pricing_pricing_recipes.htm`, `ind.pricing_create_new_pricing_recipe.htm`,
> `ind.pricing_view_pricing_recipes.htm`, `ind.pricing_sync_decision_tables_in_a_pricing_recipe.htm`,
> `ind.pricing_automate_pricing_data_sync.htm`; repo: `../../pricing-wiring/SKILL.md` section A,
> `datasets/tooling/PricingRecipeTableMappings/README.md`. Page paths read on a used 264 Enterprise scratch
> build on 2026-12-24; the rest not live-verified
> except where marked measured.

A pricing recipe groups the decision tables a pricing procedure may read, and is the single place that
says how those tables are used. Each subtype has one default recipe (set it on the Pricing Recipes page, below);
Builder element lookups list only tables mapped to the **default recipe of the procedure's subtype**. [Help]

## When you need it

- A procedure element (List Price, Price Adjustment Matrix, Price Revision, ...) cannot find or reject a decision table.
- You added a custom decision table and want it selectable in the Builder.
- You run more than one cloud (Revenue Cloud, Life Sciences Cloud) and need a default recipe per subtype.
- You need to know which recipe is the default, or to re-sync a recipe's tables.

## Set it up

Permission for all steps: Salesforce Pricing Design Time. [Help]

**View / select the default recipe**
1. Setup > Quick Find > `Pricing Recipes`.
2. On the recipe's row menu choose **Mark as Default** (the menu also has Clone, Delete and Sync; Mark as Default and Delete are disabled on the recipe that is already the default) [Measured: 2026-12-24, 264, used Enterprise scratch build].
   Help instead sends you to **Select a Pricing Recipe** in Salesforce Pricing Setup [Help: ind.pricing_view_pricing_recipes.htm]; that page had no such setting [Measured: 2026-12-24, 264, used Enterprise scratch build].
   Help also says an org has only one active recipe, while its create article gives each subtype its own default [Help: ind.pricing_create_new_pricing_recipe.htm]; the page itself speaks only of a default [Measured: 2026-12-24, 264, used Enterprise scratch build].
   The `PricingRecipe` record has an `IsActive` field and no field that marks a recipe as the default [Dev guide: sforce-api-objects-pricingrecipe]. Where these skills say "active recipe", they probably mean that field [inferred]; how it relates to Mark as Default wasn't tested. [Open: mark a second recipe as default and read `IsActive` on both]
3. Activating Salesforce Pricing creates the predefined recipe `NGPDefaultRecipe`, mapped to all predefined decision tables. [Help]

**Create a recipe** (when the predefined one is not enough; decision tables must already exist) [Help: ind.pricing_create_new_pricing_recipe.htm]
1. Setup > Quick Find > `Pricing Recipes`.
2. Click **Add** (Help names no button): enter a Recipe Name and pick a **Subtype** (required) [Measured: 2026-12-24, 264, used Enterprise scratch build]. The list shows only clouds matching your active licenses. Each subtype may have several recipes, one of them the default (changeable).
3. Save, open the recipe, go to the **Price Adjustment Matrix** tab, click **Modify** (that tab lists the tables you mapped; the predefined ones are on **Standard Price Adjustment Matrix**, which has no Modify [Measured: 2026-12-24, 264, used Enterprise scratch build]), select the decision tables to map, save.
4. New procedures with usage type Pricing then offer the predefined tables plus the ones you mapped.

**Sync a recipe's decision tables**: Setup > Pricing Recipes > row action **Sync**. [Help: ind.pricing_sync_decision_tables_in_a_pricing_recipe.htm]

## Fields and rules

| UI label | API name | Rules |
|---|---|---|
| Pricing Recipe | `PricingRecipe` (Tooling API) [Repo] | One default per subtype. `NGPDefaultRecipe` is the shipped developer name [Help, Repo]. Not in the offline ERD; confirm by describe. |
| Subtype | not confirmed | Settable on create and clone, not on edit. Procedures created before Winter '27 default to the Revenue Cloud subtype. [Help] |
| Recipe-table mapping | `PricingRecipeTableMapping` (Tooling API) [Repo] | Links a recipe to a `DecisionTable` with a `PricingComponentType` (for example `ListPrice`) (see [pricing-wiring](../../pricing-wiring/SKILL.md), section A) [Repo]. UI path is the recipe's tabs: Standard Price Adjustment Matrix for predefined tables, Price Adjustment Matrix for the ones you mapped. |

Element lookups show only tables linked to the **default recipe of the procedure's subtype**. [Help]

## How pricing uses it

- The Builder's lookup pickers (List Price, Price Adjustment Matrix, Price Revision, ...) list mapped tables only. Element fields: [`../../pricing-procedures/references/elements/list-price.md`](../../pricing-procedures/references/elements/list-price.md), [`../../pricing-procedures/references/elements/price-adjustment-matrix.md`](../../pricing-procedures/references/elements/price-adjustment-matrix.md).
- Help adds that a recipe supports Dynamic Output Mapping: map a table, then define custom outputs per element, so pricing is data-model independent. [Help]
- Unmapped table: a List Price step can fail with `Ensure that the lookup table in the ListPrice step is valid and try again.` even when the table exists and is Active. [Repo skill, see List Price element]
- Which procedure runs and how to simulate/activate it: [`../../pricing-procedures/references/operations-and-troubleshooting.md`](../../pricing-procedures/references/operations-and-troubleshooting.md).

## Data and automation

- Repo build of recipe-table mappings (tasks, JSON payloads, flow order, idempotency): [`../../pricing-wiring/SKILL.md`](../../pricing-wiring/SKILL.md) section A and [`datasets/tooling/PricingRecipeTableMappings/README.md`](../../../datasets/tooling/PricingRecipeTableMappings/README.md). Not repeated here.
- Refresh mechanics, freshness and ordering after data changes: [`../../decision-tables/SKILL.md`](../../decision-tables/SKILL.md).
- Three Help refresh paths [Help]: recipe **Sync** action; **Sync Pricing Data** button in Salesforce Pricing Setup; a schedule-triggered Flow calling the **Refresh Decision Table** action (one action per table).
- Scheduled flow cautions [Help: ind.pricing_automate_pricing_data_sync.htm]: run off-peak;
  deactivate during bulk loads and run a manual sync after; add a fault path or enable flow error
  emails (failures are silent otherwise, e.g. deactivated table or hourly limit); confirm via
  Decision Tables > Last Refreshed. Permissions, with Help's purposes: Manage Flow to create and
  activate the flow, Salesforce Pricing Design Time to enable data sync (measured on one 264 org, the
  Setup page also needed Customize Application: [import-export](import-export-and-bulk-data.md#sync-pricing-data)),
  Assetize Order for a complete sync of decision tables. The action has its own gate:
  [decision-tables](../../decision-tables/SKILL.md) (the refresh flow action is admin-only, with measured exceptions that include the repo's contract- and order-activation flows, and the Connect refresh route has a different gate; both in [refresh-permissions.md](../../decision-tables/references/refresh-permissions.md)).

## Verify

```bash
sf data query --use-tooling-api --target-org <sf_alias> -q "SELECT Id, DeveloperName FROM PricingRecipe"
sf data query --use-tooling-api --target-org <sf_alias> -q "SELECT PricingComponentType, LookupTableId FROM PricingRecipeTableMapping WHERE PricingRecipeId = '<id>'"
```
(Object and field names are taken from the repo's validation playbook; describe first if a query errors.) In the UI: the Pricing Recipes page shows the default recipe; the Builder lookup picker lists the mapped tables; Decision Tables shows Last Refreshed.

## Troubleshooting

| Symptom | Cause | Fix |
|---|---|---|
| Custom table missing from Builder picker | Not mapped to the default recipe of the procedure's subtype | Add on the recipe's Price Adjustment Matrix tab |
| List Price "lookup table ... is valid" error | Mapping row absent or table inactive | Map and activate the table; in this repo see pricing-wiring section A |
| Recipe exists but picker still empty | Recipe is not the default for the subtype, or procedure has another subtype | Make it the subtype default; check the procedure's subtype |
| Prices plausible but stale | Table not synced after data change | Sync the recipe or refresh the table |
| Cannot change subtype | Only possible when cloning | Clone with the new subtype |

## Open questions

- The API field behind Mark as Default is not confirmed here.
- Help does not say whether Sync activates tables. Traced: it refreshes only active mapped tables and never activates one ([scope](import-export-and-bulk-data.md#sync-pricing-data)).
