---
name: decision-tables
description: >-
  Decision tables and lookups: stale data, quotes ignoring newly loaded prices or rates,
  and how to inspect, author, deploy, refresh and verify them. Use when lookup data is
  stale, pricing differs from source data, adding table definitions or CSV uploads,
  comparing orgs, or wiring a refresh after catalog, pricing, rate or contract changes
  in Revenue Cloud.
metadata:
  area: configuration
  title: "Decision Tables"
  router: "Inspect/author/manage, refresh, diagnose, or verify decision tables"
  version: "2.3.1"
  writes_org: "true"
  destructive: "true"
  min_door: "knowledge"
  full_doors: "build"
  org_needs: "build-support"
---

# Decision Tables — Manage, Refresh and Verify

<!-- BEGIN GENERATED: needs -->
**Needs:** To read and plan: these skill files. To run every step: a full clone with the build toolchain (the `toolchain` skill). Other paths: from the plugin's or clone's root, else <https://github.com/bgaldino/rlm-base-dev/tree/main/>.

**Org needs:** run the queries in [org-needs.md](references/org-needs.md) before the first command.
<!-- END GENERATED: needs -->

Decision tables are materialised lookups. A refresh reads their source objects and
**copies** rows in; nothing re-reads the source afterwards. So a decision table is a
cache with no invalidation, and every symptom below is the same bug:

> pricing is right in the data and wrong in the quote · a tier does not apply · a
> contracted price is ignored · a new SKU prices as if it did not exist

## Quick Rules

1. **Refresh after any catalog, pricing, rate or contract change, then wait before pricing.**
   `prepare_rlm_org` refreshes its tables near the end (step 33, `refresh_all_decision_tables`); data
   loaded after that step leaves them stale. The refresh flow returns before the tables are fresh, so
   wait for each table's sync stamp and `RefreshStatus` as in
   [Wait for fresh tables before pricing](#wait-for-fresh-tables-before-pricing).
   Rating setup, qualification and tax tables have no runtime refresh: after editing that data, use the
   Manager's **Refresh stale only**, or its **Reads object** filter
   (`references/lifecycle-and-refresh.md` → *After editing setup data*). The exception is the tables the
   order-activation flow queues; Asset Action Source Entries V2 can still read Stale minutes after an
   activation, so wait, then poll before pricing an amendment
   (`references/refresh-permissions.md` → *The order-activation flow*).
   **The Refresh Decision Table action is admin-only, with measured exceptions**: it queues only for a
   user with Modify All Data *and* Customize Application, unless the flow runs in system context
   without sharing (the contract- and order-activation flows do). The refusal is a generic fault that
   names no permission. Other refresh surfaces have their own gates (same file).
2. **Check freshness headlessly**: `cci task run check_decision_table_freshness --org <cci_alias>`.
   Add `-o param1 strict` to fail on any stale table, or `-o param1 json` for the dependency map
   (`references/examples-and-platform-facts.md`). Without `strict` it exits 0 even when tables are
   Stale, so read the counts [Repo: scripts/apex/checkDecisionTableFreshness.apex]. On a Trialforce-spun
   org, `cci flow run check_org_readiness --org <cci_alias>` also checks the search index was built there
   (`check_search_index_readiness`).
3. **Freshness is measured against EVERY object a table reads**, not just its source object: a table
   that pulls a column across a lookup goes stale when that lookup's record changes.
4. **Fire a refresh when the table's source CRITERIA become true**, not when a row is written:
   [The timing rule](#the-timing-rule).
5. **Discover tables from the org; do not trust a hardcoded list.** The `dt_*_decision_tables` lists in
   `cumulusci.yml` are refresh *instructions* scoped by feature flag, not a census.
   `manage_decision_tables -o operation validate_lists` compares them to the org and attributes each
   missing name to the `when:` of the flow step that uses its list: expected with the flag off,
   unexpected with it on (`-o strict true` fails on those).
6. **Only Stale is a positive finding.** "Not comparable" is a refusal to guess, not a failure.
7. **Definition and data are separate layers.** Editing columns or source bindings does not sync source
   rows; a refresh does. A CSV upload loads a file-import version, whose rows reach the lookup when a
   Draft version is activated or after an Active version is refreshed.
8. **Deactivate before modifying an Active definition.** Run deactivate, update and activate as separate
   commands so each failure returns on its own. Every mutator only previews without
   `--confirm`.

## DO NOT

- **DO NOT** `insert`/`update`/`delete` a `DecisionTable` from Apex. It is a setup object
  and DML on it is rejected **at compile time**, not at runtime — `DML operation Update
  not allowed on List<DecisionTable>`. There is no exception to catch and no runtime
  fallback to write: the class will not deploy. Use Setup, the Metadata API, or the REST
  API.
- **DO NOT** call the `refreshDecisionTable` action from Apex. It is invocable from
  **Flow and REST only**. Apex must bridge through a flow —
  `Flow.Interview.createInterview(...).start()` — which is what
  `RLM_Refresh_Decision_Tables_Bulk` exists for.
- **DO NOT** identify a table by `MasterLabel`. On `DecisionTable` that field is the
  constant string `"Decision Tables"` for every row. Use `DeveloperName` (API name) or
  `SetupName` (display label).
- **DO NOT** treat a `LastSyncDate` as proof the table holds current rows if the sync
  predates the org. A Trialforce spin inherits the template's timestamps.
- **DO NOT** add a name to a `dt_*_decision_tables` list without confirming the table
  exists in an org **built with that feature flag on**.
- **DO NOT** run `delete_decision_table.py` or `update_decision_table.py` (it replaces every column) with
  `--confirm` without the user's yes for that org and table. Probe in a disposable scratch org, never
  `beta`. The list, describe, diff, trace and dump scripts only read.
- **DO NOT** pass access tokens to toolkit scripts. They delegate authentication to the
  `sf` CLI and take an SF CLI alias via `--target-org`, not a CCI alias.
- **DO NOT** use the raw Connect Definitions POST/PATCH/DELETE resources as a
  toolkit authoring path. Definition writes are Metadata/Tooling-only; Connect is
  used for CSV data/version resources.

## Entry Conditions

Use this skill when you are:

- refreshing decision tables, or deciding whether a refresh is needed
- diagnosing pricing/rating that is correct in the data and wrong at runtime
- adding a decision table, or wiring one into `cumulusci.yml`
- building automation that must fire a refresh at the right moment
- maintaining an org headlessly and needing its readiness state
- inspecting, diffing, tracing, creating, updating, activating, or deleting a definition
- sampling source-backed rows or uploading data to a `CsvUpload` table
- changing `manage_decision_tables` or the `refresh_dt_*` task code (read
  `references/build-refresh-tasks.md` → *The CCI refresh tasks* first)

Not this skill: authoring the pricing procedures that *consume* a lookup
(`skills/pricing-wiring/SKILL.md`), expression-set overlays
(`skills/expression-sets/SKILL.md`), or a wrong price once the lookups are known to be fresh
([`pricing-debug`](../pricing-debug/SKILL.md)).

## Toolkit and authoring routes

This skill's scripts inspect, compare and sample tables, upload CSV rows, and write, activate and refresh;
build-critical deploy and refresh stay in CCI. Run one as `python3 "<skill_dir>/scripts/<script>"`;
`<skill_dir>` is this file's folder.
`references/authoring-and-data-model.md` has the script per goal, first commands, setup objects, metadata
shape, enums and CSV upload contract; `references/discovery.md` has queries for an org's tables,
sources, criteria and columns, and the `DecisionTableParameter` edge cases.
`dump_decision_table_data.py` reads **live source rows** for an sObject table, so it never proves a
refresh; CSV rows loaded without a version answer No Match.

## Freshness — what the verdicts mean

`check_decision_table_freshness` and the **Decision Table Manager** share one
implementation and cannot disagree.

| Verdict | Means |
|---|---|
| **Fresh** | The later of the last full and incremental syncs is later than the newest change **visible to the running user** in *every* object the table reads. An object that a source criterion reads on a related record counts against the last **full** sync only: after a change there the table reads Stale with `needsFullRefresh` until a full sync runs. |
| **Stale** | Something the table reads changed **at or after** the sync. The reason names the object. |
| **Not comparable** | The check refused to guess: a source criterion it could not reproduce, a dependency it could not check, sharing that can hide rows it reads, or no sObject behind the table (`CsvUpload`, `ContextDefinition`). Compare by hand. |
| **Unknown** | The source could not be read: none recorded, missing from this org, no permission, or a failed probe. |

Two limits can leave a stale table reading **Fresh**:

- A **deleted** source row leaves no timestamp behind.
- Probes see only rows the running user can see. ⚠ **Run the check as an operator with org-wide read.**
  Sharing that can hide rows from that user turns Fresh into Not comparable, but restriction rules and external
  users' sharing are unchecked.

So Fresh is a readiness signal, **not** proof the table is current, and no substitute for a refresh
after a data load or a deletion. In full: `references/freshness-verdicts.md`.

## Refreshing

| Path | Use when |
|---|---|
| `cci flow run refresh_all_decision_tables --org <cci_alias>` | After a build, a data load, or any catalog/pricing change. Flag-scoped. |
| The **Decision Table Manager** component (Home page, utilities accordion; `utils` builds, the default) | Per-table refresh (admin only), status polling, why a table is stale. |
| Setup → Decision Tables | One Active table, manually. Neither admin permission alone is enough (`references/refresh-permissions.md`). |
| `RLM_Refresh_Decision_Tables_Bulk` flow | From Apex or another flow; the only way Apex can reach the refresh action. From `with sharing` Apex it queued for an admin, not for a user with neither admin permission. |

An **incremental** sync moves `LastIncrementalSyncDate` and usually not `LastSyncDate`. ⚠ In Release 264
a **request that did not ask for incremental can run as incremental**, so judge a refresh by the later
of the two stamps, except for a table filtered on a related record's field. That exception and getting
a full refresh: `references/lifecycle-and-refresh.md` → *Release 264 chooses the refresh type*.

### Wait for fresh tables before pricing

`refresh_all_decision_tables` returns before the tables are fresh, by minutes on a fresh org, and a quote
priced mid-refresh can get empty lookups with no error: do not assume stale-but-complete data mid-refresh.
Measured times and `wait_for_org_readiness`: `references/lifecycle-and-refresh.md` → *After the refresh
flow returns*.

Before pricing:

1. List the tables your pricing reads that the refresh covered. After `refresh_all_decision_tables`
   that includes those Sync Pricing Data covers
   ([scope](../pricing-setup/references/import-export-and-bulk-data.md#sync-pricing-data)), not only
   those in a `refresh_dt_*` list.
2. Poll them with the query in [Org read-back](#org-read-back) until each one's later sync stamp is
   after the refresh started and `RefreshStatus` is `Completed`, with the same stamp, on two polls in a
   row about 30 seconds apart (the flow requests some tables twice). Stop and report on a missing or
   inactive table, on `Failed` or `CompletedWithWarnings` once its stamp is after the refresh started
   (an earlier status can be left over), and on any table still not done about 10 minutes after the
   last request.
3. Then run `check_decision_table_freshness`: none of the tables your pricing reads may be Stale. Alone,
   this can pass mid-refresh: a deleted source row or a Not comparable table never reads Stale.

## The timing rule

> **A refresh must fire when the table's source criteria become TRUE — not when the
> triggering row is written.**

A table that filters on `...ContractId.StatusCode = 'Activated'`, refreshed at contract creation,
excludes those rows and still advances `LastSyncDate`. Before automating a refresh, read the
table's `DecisionTableSourceCriteria` and fire when a row **reaches** the state that satisfies them.

⚠ An unhandled fault in a record-triggered **after-save** flow rolls back the triggering DML: a failed
refresh must not take the contract with it.

## Wiring a new table into the build

1. Add the metadata under its `unpackaged/post_*/decisionTables/`.
2. Add its **`DeveloperName`** to the `dt_*_decision_tables` anchor in `cumulusci.yml` whose feature
   flag gates the same functionality.
3. Check that the name resolves in an org built **with that flag on**; a listed name missing where the
   flag is off is correct, not drift.
4. Run `python scripts/ai/generate_cci_reference.py`.

## Validation Checks

- `python tests/skills/decision-tables/test_decision_tables_toolkit.py` passes offline.
- `cci task run check_decision_table_freshness --org <cci_alias>` reports every table with a
  verdict, and the count matches the `DecisionTable` row count in the org.
- Each name added to a `dt_*_decision_tables` list resolves in an org built with its flag on.
- A table you deliberately made stale (edit any object it reads) flips to Stale and the
  reason names that object.

### Org read-back

A write here is not done when the task returns, and the freshness check alone is not the read-back:
`refresh_all_decision_tables` skips inactive or missing tables, and a table never synced stays Stale.
Check the tables you wrote, and record `T0` (UTC) before the write.

- **Refresh** (`refresh_all_decision_tables`, `refresh_dt_*`, `manage_decision_tables -o operation refresh`,
  `refresh_decision_table.py`, the Manager, the `refreshDecisionTable` action). `isSuccess` or `Queued`
  does not show it finished. Wait for each table's later sync stamp to pass `T0` and `RefreshStatus` to be
  `Completed`, `CompletedWithWarnings` or `Failed`; `Initiated`, `InProgress` or any other non-blank
  value is still running. `Failed`, or still running about 10 minutes after the last request, is a
  failed refresh. After a flow that can request a table twice, such as `refresh_all_decision_tables`,
  take two matching polls ([the wait rule](#wait-for-fresh-tables-before-pricing)). Query the standard
  API, not `-t`:

  ```bash
  sf data query -q "SELECT DeveloperName, Status, RefreshStatus, RefreshFailureReason, LastSyncDate, LastIncrementalSyncDate FROM DecisionTable WHERE DeveloperName IN ('<table1>','<table2>')" --target-org <sf_alias_or_username>
  ```

  Compare with the list you meant to refresh: exactly one row per name (a missing row means no such
  table in this org); `Status` is `Active` (an inactive one was skipped); the later of `LastSyncDate` and
  `LastIncrementalSyncDate` is after `T0`; `RefreshStatus` is `Completed` and `RefreshFailureReason` is
  empty (`CompletedWithWarnings` is finished but not a pass: report its reason). A table that fails one
  of these is not refreshed, whatever the flow reported. Then run
  `cci task run check_decision_table_freshness --org <cci_alias> -o param1 json`: your tables read Fresh;
  ignore others. One that reads Not comparable (CsvUpload, ContextDefinition, or reading IndexRate or
  BindingObjectRateCardEntry without View All) gets no Fresh verdict: for it the
  checks above are the whole read-back.
- **Stored values** after a source change. Fresh does not show a stale value or a deleted source row,
  and `dump_decision_table_data.py` reads the source object, not the materialized lookup. Probe the
  lookup: price a line, or call it with the changed key, and compare with the value you loaded; for a
  deleted row it must return no match. If you cannot probe it, label the stored value "unverified: human
  must read back".
- **Definition write or activation** (`create_`/`update_`/`activate_`/`deactivate_decision_table.py`, a
  deploy of `.decisionTable-meta.xml`). Wait for: none for the Tooling write; activation starts a sync,
  so then read as for a refresh. Query the same `DecisionTable` row and
  `describe_decision_table.py --target-org <sf_alias_or_username> --developer-name <table>`: `Status` must
  be the one you set; columns, source object and criteria must equal the spec or XML you applied.
- **CSV upload** (`upload_decision_table_data.py --confirm`), which is append-only. First record the
  version's row count (`dump_decision_table_data.py --target-org <sf_alias_or_username> --developer-name <table> --version-number N --json --limit <above the expected total>`;
  the default is 5). Wait for the upload to report `Completed` (`CompletedWithErrors`, `Failed` or not
  finished after about 5 minutes is a failure), then activate or refresh the version and read back as
  for a refresh: appended rows answer No Match until then. Repeat the same dump: expect the prior count plus
  the CSV's rows, none missing, none extra, and for each CSV row (match with `--filter FIELD:VALUE`)
  every column equal to the CSV.

## Related

- `references/freshness-verdicts.md`: the verdicts in full, a row edited out of a filter, and why the
  check over-reports.
- `references/lifecycle-and-refresh.md`: deploy paths, activation, active-edit limits, CSV versions,
  refresh inputs, hourly limits and type, what refreshes what, recipe-table mappings.
- `references/build-refresh-tasks.md`: why the CCI refresh tasks are built as they are; contract prices
  and other rows written after the build.
- `references/refresh-permissions.md`: who can refresh, by surface; order activation.
- `references/qualification-table-refresh.md`: refresh after a qualification rule edit; how the rules
  behave.
- `references/examples-and-platform-facts.md`: setup-object DML, source counts, Trialforce stamps, the
  readiness check, the table-to-object map, a wrong price with right data.
- `references/toolkit-scripts.md`: toolkit commands and safety model.
- `docs/references/decision-table-api-reference.md`: every object, API and error;
  `docs/references/decision-table-examples.md`: CCI operations.
- `skills/troubleshooting/SKILL.md`: build and deploy failures.
