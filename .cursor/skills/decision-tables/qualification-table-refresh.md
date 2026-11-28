# Qualification decision tables: refresh recipe

Read this when product or category qualification rules were edited and the catalog still shows the old answer (a
product that should be hidden is offered, or the reverse). The reasoning behind the refresh model, the permission
rules and the CCI tasks are in [`lifecycle-and-refresh.md`](lifecycle-and-refresh.md) and
[`refresh-permissions.md`](refresh-permissions.md); this file is the short recipe. Source tags are defined in
`.cursor/skills/skill-authoring/SKILL.md`.

## Why a recipe is needed

Two decision tables read the qualification rules (usage types `ProductQualification` and `ProductCategoryQualification`).
Nothing refreshes them after the build: no build task and no flow does, because their sources change only by admin edits
[Repo: .cursor/skills/decision-tables/lifecycle-and-refresh.md]. A rule you edit is therefore not seen until you refresh
those tables yourself.

## Recipe

1. Edit the qualification rule (record or Setup UI).
2. Open the Decision Table Manager and use **Refresh stale only**. The edit turns Stale only the qualification table
   that reads the edited object (a product rule: `RLM_ProductQualification`; a category rule:
   `RLM_ProductCategoryQualification`), so that table is the one that refreshes
   [Repo: .cursor/skills/decision-tables/lifecycle-and-refresh.md] [Measured: 2026-11-28, 264, scratch].
3. If a table reads Not comparable or Unknown, or the edit is outside what the running user can read, clear the other
   filters, pick `ProductQualification` or `ProductCategoryQualification` in the **Reads object** filter and choose
   **Refresh all shown** [Repo: .cursor/skills/decision-tables/lifecycle-and-refresh.md].
4. Wait until the tables read Fresh; queued refreshes finish later than the action returns
   (`lifecycle-and-refresh.md`, *Queued is not refreshed*).
5. Test with the Help pattern: quote for an account that matches the rule's condition and confirm the product is
   unavailable, then one that does not match and confirm it is available. If the rule does not seem to work, Sync Pricing
   Data and try again [Help: ind.product_catalog_qual_rules_example].
6. The refresh action needs the permissions in [`refresh-permissions.md`](refresh-permissions.md); a refusal there is a
   permission problem, not a table problem.

From the shell, the same recipe is below; replace `<table>` with the table that reads the edited object (or list both,
comma-separated):

```bash
sf data query -o <sf_alias> -q "SELECT DeveloperName, Status, LastSyncDate, LastIncrementalSyncDate FROM DecisionTable WHERE UsageType IN ('ProductQualification','ProductCategoryQualification')"
cci task run check_decision_table_freshness --org <cci_alias>
cci task run manage_decision_tables --org <cci_alias> -o operation refresh -o developer_names <table>
```

Measured on a 264 org built from main: creating a `ProductQualification` record turned `RLM_ProductQualification`
Stale and left `RLM_ProductCategoryQualification` Fresh; the refresh above queued one table and the freshness check
then read Fresh [Measured: 2026-11-28, 264, scratch]. Freshness is the later of `LastSyncDate` and `LastIncrementalSyncDate` [Repo: .cursor/skills/decision-tables/lifecycle-and-refresh.md]. The table you edited must not read Stale after step 4.

[Open: Sync Pricing Data refreshing the qualification tables is stated by the Help example but the repo's table lists
put them outside its 13 tables, and the refresh measured above did not use it. Settle on a fresh 264 org: edit a qualification rule, run Sync Pricing Data, and read
whether the two qualification tables moved from Stale to Fresh.]
