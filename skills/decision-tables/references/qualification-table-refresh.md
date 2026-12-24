# Qualification decision tables: refresh recipe

Read this when product or category qualification rules were edited and the catalog still shows the old answer (a
product that should be hidden is offered, or the reverse). The reasoning behind the refresh model, the permission
rules and the CCI tasks are in [`lifecycle-and-refresh.md`](lifecycle-and-refresh.md),
[`refresh-permissions.md`](refresh-permissions.md) and [`build-refresh-tasks.md`](build-refresh-tasks.md); this file is the short recipe. Source tags are defined in
`skills/skill-authoring/SKILL.md`.

## Why a recipe is needed

Two decision tables read the qualification rules (usage types `ProductQualification` and `ProductCategoryQualification`).
Nothing refreshes them after the build: no `prepare_rlm_org` step does (only `prepare_snapshot_org`, for an org created
from a snapshot, through `refresh_dt_qualification`), because their sources change only by admin edits
[Repo: skills/decision-tables/references/lifecycle-and-refresh.md]. A rule you edit is therefore not seen until you refresh
those tables yourself.

## Recipe

1. Edit the qualification rule (record or Setup UI).
2. Open the Decision Table Manager and use **Refresh stale only**. The edit turns Stale the tables that read the edited object and could change because of it
   [Repo: skills/decision-tables/references/lifecycle-and-refresh.md]. For a product rule that was measured to be
   `RLM_ProductQualification` alone [Measured: 2026-11-28, 264, scratch]; a category rule is expected to turn
   `RLM_ProductCategoryQualification` Stale [inferred].
3. If you deleted a rule, a table reads Not comparable or Unknown, or the edit is outside what the running user can read, clear the other
   filters, pick `ProductQualification` or `ProductCategoryQualification` in the **Reads object** filter and choose
   **Refresh all shown** [Repo: skills/decision-tables/references/lifecycle-and-refresh.md].
4. Wait until each refreshed table's later sync stamp is after the refresh started and `RefreshStatus` is
   `Completed` ([the wait rule](../SKILL.md#wait-for-fresh-tables-before-pricing)); queued refreshes finish later than
   the action returns (`build-refresh-tasks.md`, *Queued is not refreshed*). Don't wait for Fresh alone: a deleted
   rule never turns the table Stale, and a Not comparable table never reads Fresh.
5. Test with the Help pattern: quote for an account that matches the rule's condition and confirm the product is
   unavailable, then one that does not match and confirm it is available. Help also says to Sync Pricing Data and try again if the rule does not seem to work
   [Help: ind.product_catalog_qual_rules_example], but the repo's table lists put the two qualification tables outside
   Sync Pricing Data (see the [Open] below); the remedy here is the step 3 Reads-object refresh.
6. The refresh action needs the permissions in [`refresh-permissions.md`](refresh-permissions.md); a refusal there is a
   permission problem, not a table problem.

From the shell, the same recipe is below; replace `<table>` with the table that reads the edited object (or list both,
comma-separated):

```bash
sf data query -o <sf_alias> -q "SELECT DeveloperName, Status, RefreshStatus, LastSyncDate, LastIncrementalSyncDate FROM DecisionTable WHERE UsageType IN ('ProductQualification','ProductCategoryQualification')"
cci task run check_decision_table_freshness --org <cci_alias>
cci task run manage_decision_tables --org <cci_alias> -o operation refresh -o developer_names <table>
# rerun the query until the later stamp is after the refresh started and RefreshStatus is Completed, then:
cci task run check_decision_table_freshness --org <cci_alias>
```

Measured on a 264 org built from main: creating a `ProductQualification` record turned `RLM_ProductQualification`
Stale and left `RLM_ProductCategoryQualification` Fresh; the refresh above queued one table and the freshness check
then read Fresh [Measured: 2026-11-28, 264, scratch]. Freshness is the later of `LastSyncDate` and `LastIncrementalSyncDate` [Repo: skills/decision-tables/references/lifecycle-and-refresh.md]. The table you edited must not read Stale after step 4.

The Help example states that Sync Pricing Data refreshes the qualification tables [Help: ind.product_catalog_qual_rules_example].
The repo's table lists put them outside its 13 tables [Repo: skills/decision-tables/references/lifecycle-and-refresh.md], and the refresh
measured above did not use Sync Pricing Data [Measured: 2026-11-28, 264, scratch].
[Open: on a fresh 264 org edit a qualification rule, run Sync Pricing Data and read the two qualification tables; Fresh means Help is
right, still Stale means the repo list is.]

## Qualification rule behavior

`[Measured: 2026-12-16, 264.15.x (USA1016), ent-r1 harness build]`

- **Allow-list per product.** A product with rows but no matching row is disqualified ("do not
  match the qualification criteria"). A product with no row at all is qualified by default.
- **A blank-product row never applies**, even beside an anchored row for the same product, and with
  Consider Null Values on. Every row needs a product.
- **Optional conditions break the call.** A table whose product conditions are optional (with or
  without Consider Null) makes the qualification call fail for every product
  (`ProductQualificationFailed`, undefined row-level column). Consider Null alone works.
- **Assignment steps are refused** at deploy for the qualification usage type ("AssignmentElement
  not available"). Other element types were not tried.
- **Category disqualification** needs a `ProductCategoryDisqual` row, a decision table of usage
  `ProductCategoryQualification`, and an `EvaluateCategoryDisqualification` element in the
  procedure (the shipped procedure lacks it). Rows go on every leaf category (no parent cascade)
  and effective dates are required. A category disqualification is not overridden by a product
  row.
- **Get Categories** (`qualificationProcedureName`) takes the procedure label; the API name is
  refused.
