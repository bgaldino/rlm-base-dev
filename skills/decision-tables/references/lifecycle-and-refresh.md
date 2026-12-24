# Decision Tables — Lifecycle & Refresh

> Sub-file of `skills/decision-tables/SKILL.md`. **Pinned to Release 264 /
> API v68.0.** Read this when you need the deploy paths + source locations, the
> active-edit restriction, activate/deactivate, refresh inputs and limits,
> recipe-table mappings +
> `validate_lists`, a brief runtime-execution note, or why the CCI refresh tasks are
> built as they are (read that before changing them). The exhaustive reference
> is `docs/references/decision-table-api-reference.md`; the CCI ops cookbook is
> `docs/references/decision-table-examples.md`.

## Contents

- [Lifecycle at a glance](#lifecycle-at-a-glance)
- [Deploy paths + source locations](#deploy-paths--source-locations)
- [Activate / deactivate](#activate--deactivate)
- [Refresh (data sync) — in depth](#refresh-data-sync--in-depth)
- [CSV Based tables — upload + version lifecycle](#csv-based-tables--upload--version-lifecycle)
- [Recipe-table mappings + `validate_lists`](#recipe-table-mappings--validate_lists)
- [Runtime execution (brief — secondary)](#runtime-execution-brief--secondary)
- [The CCI refresh tasks — why they are built this way](#the-cci-refresh-tasks--why-they-are-built-this-way)
- [Runtime-created pricing rows](#runtime-created-pricing-rows)
- [Related](#related)

## Lifecycle at a glance

```
author/deploy  →  activate  →  deactivate  →  edit  →  activate  →  refresh (async)
 .decisionTable    Status=        explicit, separate commands        rows sync into cache
 -meta.xml         Active
```

The **definition** is deployed and activated; the **data** becomes live only
after a successful refresh. These are independent — see the two-layer model in
`authoring-and-data-model.md`.

## Deploy paths + source locations

Project definitions live in metadata and deploy through the Metadata API:

| Source location | Deployed by |
|---|---|
| `unpackaged/pre/5_decisiontables/` | `deploy_pre` |
| `unpackaged/post_prm_pricing/decisionTables/` | `deploy_post_prm_pricing_decision_tables` |

`deploy_pre` runs through `prepare_core`; the PRM bundle runs later through
`prepare_prm`. A one-off / out-of-build deploy uses `sf project deploy start`.

## Activate / deactivate

Activation state is the `Status` field (Active ↔ Inactive/Draft;
`ActivationInProgress` is a transient reported during activation). The repo
manages it three ways:

| Path | Mechanism |
|---|---|
| CCI task | `manage_decision_tables -o operation activate` / `deactivate` (Tooling `Status` update) |
| Apex | `scripts/apex/deactivateDecisionTables.apex` (`deactivate_decision_tables` task — bulk) |
| Build (deploy path) | `deactivate_changed_decision_tables` (before `deploy_pre`) and `deactivate_changed_post_prm_pricing_decision_tables` (before the PRM table deploy) check-only deploy the repo's Active tables, deactivate only those the platform rejects, and deploy them at once (which reactivates them; on failure it tries to reactivate them, names any left Inactive, and the step fails) |

### The active-edit restriction — deactivate first

**An Active table's definition cannot be structurally modified in place.** An
update is platform-blocked with `FIELD_NOT_UPDATABLE` / "Can't edit an active
Decision Table". An active delete can instead return `INVALID_OPERATION` plus
`DEPENDENCY_EXISTS`. To edit:

```
deactivate  →  edit/redeploy the definition  →  reactivate  →  refresh
```

**Metadata deploy is narrower than that** — measured on a 264 org, 2026-10-02.
Redeploying over an Active table succeeds when the XML is unchanged or the change
is non-structural (a description), and the change applies. Only a structural
change (e.g. a parameter's `isRequired`) fails. After deactivating, the same
deploy succeeds and — because the repo XML carries `<status>Active</status>` —
reactivates the table and syncs it (`LastSyncDate` = deploy time). So the build
does not exclude Active tables: `deactivate_changed_decision_tables` check-only
deploys the repo's Active tables, deactivates only the ones rejected for the
active-edit restriction, and deploys those itself straight away. It does not leave
the reactivation to `deploy_pre`, which deploys the earlier numbered bundles first —
a failure there would strand the tables Inactive. If deactivation or its own deploy
fails, it tries to reactivate the tables it deactivated and fails, logging any it
could not reactivate with the manual activate command. The later bundle deploy
then sees unchanged XML on an Active table, which is accepted. Any other check-only
failure is logged and left for the bundle deploy to report, and while one remains
the task deactivates nothing. (It replaced `exclude_active_decision_tables` /
`restore_decision_tables`, which parked every Active table in `.skip/` and so
silently dropped repo changes on an already-prepared org.)

The toolkit does not reproduce this platform guard or compose lifecycle transitions. `update_decision_table.py` sends one
Tooling PATCH and `delete_decision_table.py` sends one Tooling DELETE; Salesforce
returns its own lifecycle/dependency errors when the table is Active. Run
`deactivate_decision_table.py`, the requested mutation, and
`activate_decision_table.py` as separate commands. Crucially, **the spec's
`status` never drives an update** — a create spec or describe round-trip cannot
change lifecycle state during the definition PATCH.

The toolkit updates definitions only through **Tooling `Metadata` PATCH**.
`status` is a **required field** (a status-free body is rejected with
`FIELD_INTEGRITY_EXCEPTION: Required field is missing: status`). `update` stamps
the status returned by its table-resolution query; the spec's own status is
dropped. Salesforce then accepts or rejects the single complete PATCH.
Raw Connect Definitions mutations are reference-only and are not exposed as
toolkit definition-write paths.

## Refresh (data sync) — in depth

The `refreshDecisionTable` **standard invocable action** syncs source rows into
the BRE engine cache. It is how a data change (or a redeployed definition) becomes
live to the engine.

- **Endpoint:** `POST /services/data/v68.0/actions/standard/refreshDecisionTable`
- **Action-describe inputs** (`GET …/actions/standard/refreshDecisionTable`):

  | Input | Type | Required |
  |---|---|---|
  | `DecisionTableApiName` | STRING | **true** |
  | **`isDecisionTableIncremental`** | BOOLEAN | false |
  | `VersionNumber` | INTEGER | false * |

  > \* `VersionNumber` is action-describe-optional but **required for versioned
  > CSV-based tables** — omitting it there fails `INVALID_API_INPUT: Enter a valid
  > versionNumber for versioned CSV-based decision tables.` See *CSV Based
  > tables* below.

> ⚠ The action input is `isDecisionTableIncremental`, not `isIncremental`.

> **Casing is not the trap; the name is.** Input names match
> **case-insensitively** — `DecisionTableApiName` (the describe spelling, used by
> the flows and `scripts/decision_tables/`) and `decisionTableApiName` (the
> Salesforce doc sample, used by `tasks/rlm_*.py`) both refresh correctly,
> verified live on v67.0 by confirming `LastSyncDate` advanced to
> `RefreshStatus=Completed` for each. Prefer the describe spelling in new code.
> A wrong *name* is a different matter: `isIncremental` is silently ignored.

- **Async + rate-limited.** The action is asynchronous. Full refreshes use
  separate hourly pools: **40 Standard** and **60 Advanced**; CSV-based tables
  inherit the Advanced pool. Do **not** loop refreshes in a tight build step.
- A completed **full refresh** advances `LastSyncDate`; a completed
  **incremental refresh** advances `LastIncrementalSyncDate` and usually not
  `LastSyncDate`. `list`/`describe` surface both fields.
- The response carries `outputValues.Status = "Queued"` and no tracker id. Poll
  the later of the two timestamps rather than treating the response as
  completion: in Release 264 the request does not decide which one moves.
- **Connect route.** `POST /services/data/v68.0/connect/decision-table/refresh` with
  `{"decisionTableId": "<Id>"}` queues a refresh under a different permission gate (SKILL.md
  rule 1). Its response is top-level `status` and `errorMessage`, not `outputValues`: HTTP 201 with
  `Queued`, or `Failed` with no message for a request while one was pending [Measured: 2026-11-18,
  264, scratch, one org]. The headless tasks here use the action, not this route. On an Active
  table, Setup's Refresh button shows for Customize Application or Modify All Data when the user
  can read the table's source object, and its click admitted the same users as this route
  (SKILL.md rule 1).

### After editing setup data — what refreshes what

Measured on a fresh 264 build, 40 tables:
- **17** are refreshed at runtime by flows: contract activation, the asset Platform Event flow,
  Account reset and Commerce. The refresh action is admin-only, with measured exceptions that
  include the repo's contract- and order-activation flows (SKILL.md rule 1). Account reset is a
  screen flow that sets no run mode. Its refresh subflow, invoked directly over REST with the
  reset's input (PricingDiscovery) by a sales rep without either admin permission, finished but
  moved neither PricingDiscovery table's stamps, while an admin's run refreshed both
  [Measured: 2026-11-19, 264, scratch, one org]. A screen flow with no run mode runs in the user's
  context and its subflow inherits that (inferred), so a non-admin's reset is expected to refresh
  nothing; the subflow still finished because the bulk flow's fault path counts the error instead
  of raising it [Repo: unpackaged/post_build_support/flows/RLM_Refresh_Decision_Tables_Bulk.flow-meta.xml]. [Open: run the reset itself as a
  non-admin and read its screen and the table stamps; unchanged stamps with no screen error mean a silent no-op]
  Activating a contract or an order as that sales rep refreshed every table its activation flow
  names [Measured: 2026-11-18, 264, scratch] (order, and contract on 2026-11-19; one org; SKILL.md rule 1).
- **9** more are covered only by Sync Pricing Data (Setup → Salesforce Pricing Setup). It
  refreshes all 11 DefaultPricing and 2 PricingDiscovery tables, so some of its 13 overlap the 17.
- **14** are refreshed by nothing after the build:
  - 11 rating tables (rate card entries, tier/volume/attribute rate adjustments, the price book
    rate card table);
  - the 2 qualification tables (usage types ProductQualification and
    ProductCategoryQualification);
  - `StandardTax`.

Their sources change only by admin edits: rates, qualification rules, tax setup. An Active
`RateCardEntry` only allows its status to change; any other change is a new entry.

**After such an edit, refresh in the Decision Table Manager:**
1. **Refresh stale only.** The edit turns Stale every table that reads the edited object and
   could change because of it. Measured: retiring one rate card entry turned 8 of the 11 tables
   that read `RateCardEntry` Stale, and the other 29 tables stayed Fresh. The 3 that stayed Fresh
   are the Binding Object rate tables. Their own source objects hold no rows, so they are empty
   whatever `RateCardEntry` holds, and the verdict says so.
2. When a table reads **Not comparable** or **Unknown**, or the edit is outside what you can
   see (the verdict is judged on what the running user can read), use the **Reads object**
   filter instead.
   - Clear the other filters, pick the object you edited, then **Refresh all shown**.
   - It lists every table that reads the object, whatever its verdict.
   - It matches exact API names, so `RateCardEntry` doesn't pull in `AssetRateCardEntry` tables.
   - Objects reached only through a traversing source criterion are not listed, nor are a
     table's column objects when its parameter scan failed (the verdict then withholds
     Fresh).

There is deliberately no automatic refresh for these:
- A scheduled flow would spend 14 full refreshes a night against the 40/h pool, for edits that
  are rare and made by someone already in Setup.
- A record-triggered refresh on rate objects would spend up to 11 refreshes per saved row in a
  bulk edit.

**Scheduled refresh, the Help pattern.** For tables you do want refreshed on a cadence, the 264 Help
describes a schedule-triggered flow with one Refresh Decision Table action per table, run off-peak,
deactivated during bulk loads (a refresh mid-import captures a partial state), with a fault path
or flow error emails because a failed action alerts nobody by default, and checked afterwards by
the table's last refreshed time [Help: ind.pricing_automate_pricing_data_sync.htm]. It lists
Assetize Order for a complete sync. The flow's running user needs the refresh permissions in
`refresh-permissions.md`; a schedule-triggered flow ran as the admin who scheduled it and its
refresh queued [Measured: 2026-11-18, 264, scratch, one org].

**Qualification tables.** The Help's qualification example points to Sync Pricing Data, but the
2 qualification tables are in the 14 that nothing refreshes (above), so after editing qualification
rules refresh them from the Manager. A record-triggered refresh on the qualification rule object
would follow the timing rule in SKILL.md (fire when the row reaches the state the table's source
criteria need, and keep a fault from rolling back the save). No record-triggered recipe for it is built in this repo [inferred]. [Open: build a record-triggered flow on
`ProductQualification` that refreshes `RLM_ProductQualification`, edit a rule, wait until queued refreshes finish, then run `check_decision_table_freshness`; Fresh means the
recipe works, Stale means the flow did not fire or the refresh did not run.] The manual edit and refresh was measured in
[`qualification-table-refresh.md`](qualification-table-refresh.md).

### Release 264 chooses the refresh type (`AutoSelectRefreshDT`)

⭐ **In 264 the request does not fix the type that runs.** Read from the
platform's refresh logic (implementation, not a documented contract; the 264 Help does not
describe it) and confirmed on a fresh 264 build, 2026-10-27:

- `isDecisionTableIncremental = true` is honored: an incremental runs. Two cases force a
  full anyway: the table's last incremental failed (`HasIncrementalSyncFailed`), or its
  source object hard-deletes records.
- `false` and **omitted are the same**: the platform chooses. It runs **full** when the
  last full refresh is more than 24 hours old, when the table is not an sObject-sourced
  MediumVolume (HBase) table (CSV upload, LowVolume, Data Cloud), when the table holds no
  records or its cached data is missing, when its last incremental failed, when its source
  object hard-deletes records (price book entries are one), or when nothing can be counted.
  Otherwise it runs **incremental** if the changed rows since the later of the two stamps
  are under `IncrementalRefreshThreshold` (an org value, default 20%) of the table's rows
  **and** within an incremental row limit, and full above either. Any error in this
  decision falls back to full. [Platform behaviour, traced]
- Measured: a request without incremental (`isDecisionTableIncremental` false) on all 40 tables of a fresh build, 2 hours after the first
  refresh, ran as **incremental on 12** — `LastIncrementalSyncDate` moved and
  `LastSyncDate` did not. An explicit incremental request on a table with no
  incremental history (`LastIncrementalSyncDate` null) stamped **both** fields at the
  same instant — so do not infer the type that ran from which stamp moved.
- `IsIncrementalSyncEnabled` is **not consulted** (a Salesforce engineer: "not
  consequential"). LowVolume tables reject an explicit incremental request.
- The org preference **`AutoSelectRefreshDT`** turns this **off**. Its Setup toggle,
  "Auto Select Refresh for Decision Tables" (Setup → Decision Tables → Settings), is
  an **opt-out**: ON suppresses auto-selection, and the request decides again.
- **Freshness is the later of `LastSyncDate` and `LastIncrementalSyncDate`**, the rule
  the Decision Table app page uses. 264 Setup shows only the full date. A
  price book entry table should always run full under auto-select, because its
  source hard-deletes; if an incremental stamp appears (for example from an explicit
  incremental request), check the rows before trusting it. [inferred]

- ⚠ **An incremental does not apply a change that reaches the table only through a
  source criterion on a related record.** A table filtered on a parent's field (a tier
  table filtered on its schedule's `IsActive`) kept its old rows through every
  incremental refresh after the parent was toggled, in both directions, while
  `LastIncrementalSyncDate` advanced each time; only a full refresh moved the rows.
  [Measured: 2026-12-14, 264, ent-r1 harness build, custom tier table filtered on its schedule's `IsActive`]
  The shipped tables with such a criterion on a default build are
  `Contract_Pricing_Adjustment_Tiers`, `Contract_Pricing_Volume_Tiers` and
  `Asset_Rate_Decision_Table_V2`; the incremental miss itself was measured on the custom
  table only. [inferred for the shipped three]
- So the Manager and `check_decision_table_freshness` hold an object that such a
  criterion reads to **`LastSyncDate` alone**. A change to it after the last full sync
  reads **Stale** with `needsFullRefresh: true` in the json output, and stays Stale
  after an incremental. On a fresh build: a rate card entry was touched, the table read
  Stale; an incremental was requested and ran, and the table still read Stale and asked
  for a full refresh. [Measured: 2026-12-20, 264, ent-r0 harness build, `Asset_Rate_Decision_Table_V2`]
  The check over-reports when the parent edit did not touch the criterion's field.
- **Getting a full refresh.** With auto-selection on, a request cannot ask for one:
  two requests without the incremental flag both ran incremental 18 hours after the
  last full sync, and setting the table Inactive then Active did not sync it at all.
  [Measured: 2026-12-20, 264, ent-r0 harness build] Turning auto-selection off (the
  Setup toggle above) made a request without the flag run full. [Measured: 2026-12-14, 264, ent-r1 harness build]
  Otherwise the platform chooses full once the last full sync is more than 24 hours
  old. [Platform behaviour, traced]

No caller here refuses or rewrites the request: the CCI tasks, the Decision Table
Manager and `refresh_decision_table.py` all send it as given. The Manager and
`check_decision_table_freshness` judge freshness by the later of the two stamps, with
the one exception above; the template-spin check also stays on `LastSyncDate`, because
an incremental applies changes on top of rows that may have been built in another org.

## CSV Based tables — upload + version lifecycle

A `CsvUpload` table's data layer is loaded from an uploaded CSV rather than a
source SObject, so its lifecycle has an extra step between deploy and refresh:
**upload the rows**. The full sequence:

```
create (auto-mints version 1)  →  upload CSV (two-phase, append)
  →  activate (table Status → Active)  →  refresh
```

1. **Create** a `CsvUpload` definition (`sourceObject:"CSV"`); the platform
   creates its initial file-import version.
2. **Upload** the rows with `upload_decision_table_data.py` — a two-phase load
   (insert a `ContentVersion` with the base64 CSV → POST its `068…` id to the
   table's Connect `/file` sub-resource with `?versionNumber=N`). The loader
   **appends only** — rows are added to the table's only version, or to the one
   `--version-number` names. The version is what puts the rows in reach of the
   lookup: rows posted without it are listed by the data endpoint but answer No
   Match [Measured: 264 scratch org, 2026-11-30]. The toolkit does not expose
   overwrite; replace rows with a **fresh table** plus append. The import is
   **async**. The loader waits for `uploadStatus` and exits nonzero on
   `CompletedWithErrors` / `Failed`; the platform does not identify individual
   rejected rows, so dump the rows only when row-level inspection is needed.
   See the full upload contract in `authoring-and-data-model.md` → *CSV Based tables*.
3. **Activate** with `activate_decision_table.py`. For a CsvUpload table the
   lifecycle engine PATCHes the unambiguous file-import version's
   `versionStatus` through Connect; the table's own `Status` cascades to
   **Active**. Activation is **async** — the tool polls past
   `ActivationInProgress` (raise `--max-wait` for slow orgs).
4. **Refresh** — `refreshDecisionTable` requires an **Active** table; run it after
   activation, with the same `isDecisionTableIncremental` flag as above. For a
   **versioned** CSV table `VersionNumber` is required. Pass a valid
   `refresh_decision_table.py --version-number N`. Activation of a Draft version
   started a refresh by itself: the version's `RefreshStatus` reached Completed and
   the lookup matched with no separate request. Rows appended to an **Active**
   version (with `--version-number`) answered No Match until this refresh, then
   matched; the refresh is refused while that upload is still in progress
   [Measured: 264 scratch org, 2026-11-30].

Read rows with `dump_decision_table_data.py` (Connect `/data` GET), optionally
using `--filter Field:Value` for exact, case-sensitive matching. Pass
`--version-number N` to read one version: the unscoped GET also lists rows that
belong to no version, which the lookup never sees.

> ⚠ **Teardown order — deactivate the version before the table.**
> `deactivate_decision_table.py` uses the version-aware lifecycle engine: it
> resolves and deactivates the CSV version first
> (`PATCH …/versions/{N}` `{"versionStatus":"Inactive"}`). That **cascades the
> table to Inactive**, after which `delete_decision_table.py` can proceed. A
> direct table status PATCH while a version remains Active is rejected with
> `INVALID_INPUT`.

## Recipe-table mappings + `validate_lists`

A pricing recipe consults a table through a `PricingRecipeTableMapping` row
(normal REST — **not** Tooling):

- Fields: `PricingRecipeId`, `PricingComponentType` (ListPrice, VolumeDiscount,
  VolumeTierDiscount, AttributeDiscount, BundleDiscount, PriceAdjustmentMatrix, …),
  `LookupTableId`, `IsInternal`, `FileBasedDecisionTableName`.
- **There is no `DecisionTableId` field.** For SObject-backed tables,
  `LookupTableId` == `DecisionTable.Id`; for file/CSV-backed tables, correlate via
  `FileBasedDecisionTableName` == DeveloperName.

The mappings are wired by `configure_pricing_recipe_table_mappings` (PRM) and
`configure_core_pricing_recipe_table_mappings` (core) — Tooling create/update, no
deploy. To read them:

- **Introspect** — `trace_decision_table.py` (read-only): *what recipes use this
  table?* — resolves the DT via Tooling, queries the mappings via REST, and
  correlates in Python.
- **Validate** — `manage_decision_tables -o operation validate_lists` is the
  **authoritative** project-list validator (compares the org to the project list
  anchors). `trace` introspects; `validate_lists` validates — they don't
  duplicate logic.

Where DTs sit in the broader pricing layering (recipes → recipe-table mappings →
procedure plans → context) is `skills/pricing-wiring/SKILL.md`.

## Runtime execution (brief — secondary)

At pricing time the BRE evaluates the table against the hydrated context: INPUT
columns are matched (per `conditionType` / `conditionCriteria`), the hit policy
(`filterResultBy`) selects the winning row(s), and OUTPUT columns are returned to
the calling expression set / pricing procedure. Direct runtime invocation is
available via the Connect Decision Table **Lookup / Invocation / Execution**
resources (`lookup-table-resources`) and `ConnectApi` from Apex — out of scope
for this setup/authoring toolkit; see the reference doc's *Runtime resources*
note. The expression sets that consume a table's output are covered in
`skills/expression-sets/SKILL.md`.

---

## The CCI refresh tasks — why they are built this way

The single record of the design reasons behind `tasks/rlm_manage_decision_tables.py`
(`manage_decision_tables`) and `tasks/rlm_refresh_decision_table.py` (every `refresh_dt_*`
task). The code carries one-line pointers to these subsections. Change the reasoning here,
not in the code. Option names differ: `manage_decision_tables` takes `developer_names` and
`is_incremental`, and `refresh_dt_*` takes `developerNames` and `isIncremental`.

### Auth and the token refresh

`salesforce_task = True` gives each task its `--org` option and missing-org guard. Without it,
`cci task run <task> --org <alias>` fails with "No such option: --org", and a run without `--org`
silently uses the CCI default org (issue #320;
`tests/test_cci_task_org_option.py` asserts the flag).

The flag does **not** refresh the token. `BaseTask` defines `_update_credentials` as a bare
`pass`, and both `ManageDecisionTables(BaseTask)` and `RefreshDecisionTable(SFDXBaseTask)`
inherit it; only `BaseSalesforceTask` overrides it. Both tasks call the REST API directly, so
per `cci-orchestration/references/custom-task-authoring.md` they override it to call `refresh_oauth_token`
inside `save_if_changed()`, as `BaseSalesforceTask` does. Without the wrapper, the user and org
info that `refresh_oauth_token` reloads is discarded on exit. For `refresh_dt_*` the consequence
of a stale token is concrete: it builds its own `Authorization: Bearer` header from
`org_config.access_token`, `_make_request` returns None on any non-2xx, and the DecisionTable
status query then fails the step.

Scope that risk honestly. A stale token needs a plain `OrgConfig`, the `cci org connect` shape.
This project has none: the sf CLI manages auth, so every org is an `SfdxOrgConfig` (or its
`ScratchOrgConfig` subclass). It resolves `access_token` through `sf org display` behind a TTL
cache, so the token is always fresh. It also overrides `refresh_oauth_token` to shell
`sf org display`, with no OAuth flow and no connected app, which is why there is no
connected-app handling and `ServiceNotConfigured` cannot be raised. Verified against the
keychain on 2026-07-27: zero plain `OrgConfig`. The override is insurance for the class, not a
fix for anything seen here.

### Queued is not refreshed

`refreshDecisionTable` is asynchronous. `isSuccess` means the request was **accepted**, and
Salesforce documents `outputValues.Status` as `Queued` or `Failed`. So both tasks:

- log "queued", never "refreshed". An old log line said "Refresh Process Success: True" above
  "Refresh Status: Queued", which an operator scrolling a 32-step build log reads as done.
- **fail closed**: only an explicit `Queued` counts. A missing, empty or unrecognised Status is
  not evidence of acceptance and counts as not queued. An earlier version accepted anything
  but `Failed`, which let a malformed or version-drifted response claim a queue.
- apply the `'Unknown'` fallback **after** stripping the Status, because a whitespace-only Status
  is truthy and would otherwise print as an empty string. The two tasks' gates are kept
  identical.
- never point at `DecisionTable.RefreshStatus`: an unresolvable name leaves no record to stamp
  (`pricing-wiring/SKILL.md`). The accepted-but-not-Queued message names
  `check_decision_table_freshness`, whose later-sync-stamp signal holds in every case.
- report "not queued", not "failed to refresh": neither task observes a refresh completing.
  "Not queued" covers a rejected request and one accepted with another Status.

`queued_guidance()` gives one rule for both modes, because Release 264 may run a request that did not ask for incremental as
incremental (*Release 264 chooses the refresh type*). It exists in both files, and
`tests/test_decision_table_tasks.py` holds the two copies together.

### The API-version pin (`manage_decision_tables`)

`org_config.salesforce_client` uses `latest_api_version`, the last entry of `/services/data`,
so it moves up as soon as an org is upgraded ahead of the project. `_pinned_salesforce_client`
builds the client on the project's version (`project.package.api_version`, read through
`soql_utils.project_api_version`) instead. Its instance normalisation is
exactly what CCI's `OrgConfig.salesforce_client` does, so My Domain, sandbox and enhanced-domain
hosts behave the same.

With no pin, or without `simple_salesforce`, it falls back to the unpinned client and logs a
warning. That path is unreachable today (`cumulusci.yml` pins `api_version: "68.0"`), which is
why it must not be silent: a fix that stops the damage without propagating the signal is the
shape `REVIEW.md` calls out.

**Every call goes through `_sf`**: query, refresh, and the activate/deactivate write. An
earlier version pinned only the refresh, leaving the query and the one write on the org's newest
API. Writes are where a version bump is most likely to change validation, so a new operation
must use `self._sf`.

`refresh_dt_*` builds its URL from the same project version.

### Request shape

- The action input is `isDecisionTableIncremental`. The action ignores unknown keys, so the
  old `isIncremental` ran every incremental request as a full one (issue #351). The task options
  keep their old names.
- `simple_salesforce`'s `restful()` takes a path relative to `/services/data/v<version>/`. An
  absolute path doubled the prefix and returned 404.

### CLI option parsing

- **Booleans:** CCI passes CLI options as strings, so `-o is_incremental false` (or
  `-o isIncremental false`) arrives as the truthy `"false"`. Unparsed, `manage_decision_tables`
  selected an incremental refresh while logging "full", and `refresh_dt_*` sent a string into a
  Boolean REST field. Both tasks read booleans through `option_flag` in `tasks/soql_utils.py`, which follows CumulusCI's `process_bool_arg` vocabulary. YAML callers pass real booleans.
- **Name lists:** `-o developer_names "A,B"` (or `-o developerNames "A,B"`) arrives as one string.
  Both tasks split on commas. Before 2026-07-27, `manage_decision_tables` operated on one table
  named `A,B` while reporting "1 decision table(s)", and `refresh_dt_*` skipped it as missing,
  passing while the real tables never refreshed.
- **Every option, one rule:** both tasks read options through `option_text` and `requested_names`
  in `tasks/soql_utils.py`. Blank or whitespace is not set (a blank `isIncremental` requests no incremental, so the
  platform chooses the type, *Release 264 chooses the refresh type*); `0` and `False` are values; a list for a scalar option such as `isIncremental` is
  refused. `refresh_dt_*` needs at least one name, so `developerNames` that is unset, blank or an
  empty list is refused with `TaskOptionsError: developerNames is required`, before any data or action request.
  An unparseable `isIncremental` (e.g. `maybe`) is a `TaskOptionsError` naming the option.
  `refresh_dt_*` has no snake_case aliases: only `developerNames` and `isIncremental`.

### Missing, inactive and failed tables (`refresh_dt_*`)

Names are de-duplicated case-insensitively first, because each refresh draws on the hourly pool.
The task then partitions **before** refreshing. A configured table that is missing or inactive
in the org is a list/org mismatch (the `cumulusci.yml` lists are not org-scoped, and
`refresh_dt_default_pricing` runs unconditionally in `refresh_all_decision_tables`), so it is
skipped and reported. An active table that does not queue is a real failure and fails the task;
before, the step exited 0 even when every refresh failed. One table's exception does not abandon
the tables after it. The org's spelling of each name is sent, since SOQL matched
case-insensitively and nothing establishes that the action does.

### Dropped connections (`refresh_dt_*`)

A full build's `refresh_dt_rating` measured two "Connection reset by peer" in 22 POSTs, and those
tables stayed unrefreshed. Each request is retried on a connection error or timeout (3 attempts).
Resending is harmless: at worst a table is queued twice.

### Importing without CumulusCI

Both modules guard their CumulusCI imports, as `tasks/rlm_apex_file.py` does and
`cci-orchestration/references/custom-task-authoring.md` prescribes, so `tests/test_decision_table_tasks.py`
runs without CumulusCI installed. `rlm_refresh_decision_table.py` once lacked the guard, and the
suite died on its import before a single check ran. There is no offline copy of
`process_bool_arg`: `option_flag` is plain Python in `tasks/soql_utils.py`, so the tasks and
tests read booleans the same way with or without CumulusCI. An earlier offline fallback returned
`bool(arg)` for anything unrecognised ("maybe" was True offline and raised under CCI), and tests
using it proved the wrong thing; PR 940 removed it.

---

## Runtime-created pricing rows

> Why a contract price or any row written after the build is not applied, how the repo refreshes the Contract_Pricing tables, and how to check staleness. The pricing-wiring skill keeps a short pointer to this section.

A decision table goes stale the moment its source object gains or changes a row, and
pricing then prices from the table as last refreshed, as if that row did not exist. A changed
source row prices at its old value until the refresh. A lookup with no matching row returns no
match: an adjustment or tier step leaves the price from earlier steps unchanged, and a list-price
step sets no list price (one set by an earlier step is kept, not zeroed [Platform behaviour, traced]; see
[list-price.md](../../pricing-procedures/references/elements/list-price.md); a new line has none to keep); no error is raised in
the traced path [Platform behaviour, traced]. That trace covers the procedure lookup path only. For a
List Price or Price Tracking step with output resolution on, Help says the line stops instead.
One probe on a missing product row saw no error in the overall response (line-level not read);
the missing-currency case was not measured [Measured: 2026-11-30, 264, fresh scratch build], see
[output resolution](../../pricing-procedures/references/operations-and-troubleshooting.md#4-procedure-output-resolution). Most
pricing sources in this repo are loaded once at org build and never touched again, so in
practice the tables stay correct. The ones that bite are the sources normal selling
writes to *after* the build.

`ContractItemPrice` / `ContractItemPriceAdjTier` are the case that bites: selling a contract
with contract prices writes rows that the three `Contract_Pricing_*` tables have not seen.
`RLM_Contract_Activation_Refresh_Pricing_Tables` (record-triggered on `Contract`) refreshes
all three when a contract becomes **Activated**, which covers every path — the UI Activate
button, REST/SOAP, Apex, another flow — because they all end in the same status change.

**Refresh on activation, not on creation.** The two tier tables filter their source on
`ContractItemPriceId.ContractId.StatusCode = 'Activated'` (inspect any table's filter via
`DecisionTableSourceCriteria`). A contract is created **Draft**, so a refresh fired at
creation time excludes that contract's tier rows and *still* stamps `LastSyncDate` — leaving
a table that reads fresh while holding nothing, which is worse than leaving it visibly stale.
`Contract_Pricing_Entries_Decision_Table` has no such filter, so only two of the three tables
show the symptom, which makes it easy to half-test and conclude the wrong thing.

A refresh is still needed by hand after a **bulk data load** of contract prices that does not
end in an activation:

```bash
cci task run refresh_dt_default_pricing
```

(`refresh_dt_*` tasks accept `--org`: `RefreshDecisionTable` sets
`salesforce_task = True`. Without it they silently ran against the CCI **default** org.
`manage_expression_sets` accepts `--org` too, and `tests/test_cci_task_org_option.py` fails the
gate for any task that reads `self.org_config` without `salesforce_task = True`.)

**Use the table's latest sync — the later of `LastSyncDate` and `LastIncrementalSyncDate`
— to decide whether a refresh happened.** Release 264 can run a full request as
incremental, which moves only `LastIncrementalSyncDate` (see *Release 264 chooses the refresh type* above). A sync date only
advances on a refresh that actually ran, so the staleness comparison below is the one check that holds for every
failure shape. Do not rely on `DecisionTable.RefreshStatus` / `RefreshFailureReason` as the
detector: they live *on a table record*, so they only tell you anything once a refresh has
been accepted for a table that exists.

Two failure shapes, measured against a live org — the difference matters before you add
error handling to a flow that calls `refreshDecisionTable`:

| Shape | What you get | Where it shows |
|---|---|---|
| Invalid or inactive `DecisionTableApiName` | **A Flow fault** (*"The decision table API Name is invalid…"*), not a `Failed` status | Nowhere on `DecisionTable` — an unresolvable name identifies no table record to stamp. Only the flow's own fault handling sees it. |
| Accepted refresh that then fails | `status = Queued`, async job result | `RefreshStatus` (observed on a live org going `Initiated` then `Completed`; not traced) and `RefreshFailureReason` |

Consequences:

- A flow calling this action needs a `faultConnector`, and in a **record-triggered
  after-save** flow it needs one urgently: an unhandled fault rolls back the triggering DML,
  so a refresh problem would block the very save that should have caused the refresh.
- The documented `status = Failed` output could not be provoked — a valid table returned
  `Queued` on every attempt, including five back-to-back refreshes of the same table.
- Because the fault case leaves no trace on the table, a flow that swallows the fault leaves
  the sync dates as the *only* evidence. That is by design, but it means the staleness check
  below is the monitoring story, not an afterthought.

To tell whether a table is stale, compare **each** table against **its own** source object's
newest `LastModifiedDate`. Two things make this easy to get wrong:

- The three tables do **not** share one source, so a single source query proves nothing about
  the other two: `Contract_Pricing_Entries_Decision_Table` ← `ContractItemPrice`, while
  `Contract_Pricing_Adjustment_Tiers` and `Contract_Pricing_Volume_Tiers` ←
  `ContractItemPriceAdjTier`.
- Use `LastModifiedDate`, not `CreatedDate`. An **edited** price row invalidates the table
  exactly as a new one does, and `CreatedDate` cannot see it.

The source query must also **reproduce the table's own source criteria**, or it reports rows
the table deliberately excludes. The tier tables only admit rows whose contract is Activated,
so an unfiltered `MAX` over a Draft contract's tiers would report them stale forever:

```bash
sf data query -q "SELECT DeveloperName, LastSyncDate, LastIncrementalSyncDate FROM DecisionTable WHERE DeveloperName LIKE 'Contract_Pricing%' ORDER BY DeveloperName" --target-org <sf_alias>

# Entries <- ContractItemPrice, which has NO source criteria: no filter here.
sf data query -q "SELECT MAX(LastModifiedDate) newest FROM ContractItemPrice" --target-org <sf_alias>

# Both tier tables <- ContractItemPriceAdjTier, filtered to activated contracts.
# Note the SOQL relationship names differ from the criteria field path stored in
# DecisionTableSourceCriteria: ContractItemPriceId.ContractId -> ContractItemPrice.Contract
sf data query -q "SELECT MAX(LastModifiedDate) newest FROM ContractItemPriceAdjTier WHERE ContractItemPrice.Contract.StatusCode = 'Activated'" --target-org <sf_alias>
```

A table whose latest sync (the later of the two dates) is **earlier** than its own source's `newest` is stale, and the
contract's negotiated price is not being applied. The contract tier tables filter on the contract's status, so
after an activation count only a **full** sync: an incremental can advance its stamp without moving the tier rows
(*Release 264 chooses the refresh type* above). [inferred from the custom-table measurement there] A `null` `newest` means that source has no
qualifying rows, so its tables cannot be stale.

Generalising: read the table's real filter out of the org rather than assuming it has none —

```bash
sf data query -q "SELECT DecisionTable.DeveloperName, SourceFieldName, Operator, Value FROM DecisionTableSourceCriteria WHERE DecisionTable.DeveloperName = '<table>'" --target-org <sf_alias>
```

Never generalise one source's timestamp to a sibling table, and never compare against rows the
table would have excluded anyway.

---

## Related

- Parent skill: `skills/decision-tables/SKILL.md`.
- Companion sub-file: `authoring-and-data-model.md` (setup objects, metadata
  shape, enums, two-layer model).
- Exhaustive reference: `docs/references/decision-table-api-reference.md`.
- CCI ops cookbook: `docs/references/decision-table-examples.md`.
- Pricing layering: `skills/pricing-wiring/SKILL.md`; rows written after the build: *Runtime-created pricing rows* above.
- Pricing records these tables read, and the after-load refresh rule:
  `skills/pricing-setup/references/import-export-and-bulk-data.md` → *After-load refresh rule*.
- CCI tasks: `tasks/rlm_manage_decision_tables.py`,
  `tasks/rlm_refresh_decision_table.py`,
  `tasks/rlm_deactivate_changed_decision_tables.py`,
  `tasks/rlm_configure_pricing_recipe_table_mappings.py`.
