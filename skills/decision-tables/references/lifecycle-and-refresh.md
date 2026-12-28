# Decision Tables — Lifecycle & Refresh

> Sub-file of `skills/decision-tables/SKILL.md`. **Pinned to Release 264 /
> API v68.0.** Read this when you need the deploy paths + source locations, the
> active-edit restriction, activate/deactivate, refresh inputs and limits,
> recipe-table mappings +
> `validate_lists`, or a brief runtime-execution note. Why the CCI refresh tasks are
> built as they are, and pricing rows written after the build, are in
> `build-refresh-tasks.md`. The exhaustive reference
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
  `{"decisionTableId": "<Id>"}` queues a refresh under a different permission gate
  (`refresh-permissions.md`). Its response is top-level `status` and `errorMessage`, not `outputValues`: HTTP 201 with
  `Queued`, or `Failed` with no message for a request while one was pending [Measured: 2026-11-18,
  264, scratch, one org]. The headless tasks here use the action, not this route. On an Active
  table, Setup's Refresh button shows for Customize Application or Modify All Data when the user
  can read the table's source object, and its click admitted the same users as this route
  (`refresh-permissions.md`).

### After the refresh flow returns — what was measured

The measurements behind [Wait for fresh tables before pricing](../SKILL.md#wait-for-fresh-tables-before-pricing),
which has the steps to follow.

`refresh_all_decision_tables` returns before the tables are fresh. The table refreshes it
queues finish later (`build-refresh-tasks.md` → *Queued is not refreshed*), and so did the
cost book table, which only the flow's first step, `sync_pricing_data`, refreshed then
([what Sync covers](../../pricing-setup/references/import-export-and-bulk-data.md#sync-pricing-data)). It is now
also in `refresh_dt_default_pricing`, so `wait_for_org_readiness` waits on it.
Measured on two fresh 264 `ent-sb0` scratch orgs on 2026-11-11:

- On one, the tier, bundle-adjustment and cost tables stayed Stale for about three minutes after
  the flow returned, then reached zero Stale.
- On the other, a quote priced about half a minute after the flow returned got empty volume and
  cost lookups, while its bundle adjustment applied. The volume step ran and left the price
  unchanged, the line had no unit cost, and no error was raised.

Why a lookup returns nothing while a refresh runs is not established. Source reading shows each
refresh's data is kept separately, keyed by table and refresh time, and the superseded copy is
normally removed after the new one completes (purging is disabled in some paths). It did not show whether a lookup during a refresh reads the
old, an empty or a partial copy. `[Platform behaviour, traced in part]` Treat the empty result
above as measured only, and do not assume stale-but-complete data while a refresh is running.

Notes on the steps there:

- **Which tables (step 1).** In that quote they were the volume tier, bundle adjustment and cost
  book tables. The tables Sync Pricing Data covers are active tables mapped to an active recipe ([what "active" means](../../pricing-setup/references/pricing-recipes.md#set-it-up)),
  plus a few more ([scope](../../pricing-setup/references/import-export-and-bulk-data.md#sync-pricing-data)).
- **Why two matching polls (step 2).** The flow requests some tables twice, and whether a queued second
  refresh already shows in `RefreshStatus` is not established. The second poll lowers that risk; it
  does not rule out a second refresh that starts later `[inferred]`. [Open: after the flow returns, poll
  a twice-requested table every few seconds and record whether, and how long after the first
  `Completed`, its stamp moves again.]
- **Why about 10 minutes (step 2).** Measured refreshes took about three to four minutes.
- **The status values.** The `RefreshStatus` picklist, by describe on a 266 org on 2026-12-17, is
  `Initiated`, `InProgress`, `Completed`, `CompletedWithWarnings`, `Failed`.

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
  Activating a contract or an order as that sales rep (for the order, with a test permission set that gave
  Activate Orders, which the build does not) refreshed every table its activation flow names [Measured: 2026-11-18, 264, scratch] (order, and contract on 2026-11-19; one org; SKILL.md rule 1).
- **9** more are covered only by Sync Pricing Data (Setup → Salesforce Pricing Setup). It
  refreshes all 11 DefaultPricing and 2 PricingDiscovery tables, so some of its 13 overlap the 17.
- **14** are refreshed by nothing after the build:
  - 11 rating tables (rate card entries, tier/volume/attribute rate adjustments, the price book
    rate card table);
  - the 2 qualification tables (usage types ProductQualification and
    ProductCategoryQualification);
  - `StandardTax`.

Their sources change only by admin edits: rates, qualification rules, tax setup. An Active or
Inactive `RateCardEntry` only allows its status to change [Measured: 2026-12-14, 264.15.3, ent-r1
harness build]; any other change is a new entry.

**After such an edit, refresh in the Decision Table Manager:**
1. **Refresh stale only.** The edit turns Stale every table that reads the edited object and
   could change because of it. Measured: retiring one rate card entry turned 8 of the 11 tables
   that read `RateCardEntry` Stale, and the other 29 tables stayed Fresh. The 3 that stayed Fresh
   are the Binding Object rate tables (`Binding_Object_Rate_Decision_Table_V2` and the Tier and
   Volume rate adjustment tables). In that org their own Binding Object source objects held no
   rows.
   Bound sales give one of those sources rows. With assets bound to an account, a contract and
   a custom object sold, `BindingObjectRateCardEntry` held 46 rows after 12 bound sales
   [Measured: 2026-12-24, 264, fresh Enterprise scratch, read after the sales]. The rows came
   with the sales; the count before the first sale was not read. That object is the source of
   `Binding_Object_Rate_Decision_Table_V2`, the only one of the three whose own source object
   now has rows, and of the two Rate Card Entry Resolution tables; their lookup contents were not read.
   `Binding_Object_Tier_based_Rate_Adjustment_V2`, `Binding_Object_Volume_based_Rate_Adjustment_V2`
   and `Binding_Object_Rate_Adjustment_Resolution_Entries` have `BindingObjectRateAdjustment` as
   their source, which held 0 rows after the same sales. All six read Fresh afterwards, each
   synced within 24 seconds of the last bound order's activation with no refresh run. The three
   on `BindingObjectRateCardEntry` synced incrementally, so read `LastIncrementalSyncDate` and
   not `LastSyncDate` alone.
   [Open: edit or retire a `RateCardEntry` while `BindingObjectRateCardEntry` holds rows and
   read whether `Binding_Object_Rate_Decision_Table_V2` turns Stale; and whether a commitment
   over a bound anchor writes `BindingObjectRateAdjustment` rows, since none was linked.]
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
  "Refresh Type Auto-Selection Override" (Setup → Decision Tables → Settings; off on a
  default build), is an **opt-out**: ON suppresses auto-selection, and the request decides
  again. [Measured: 2026-12-27, 264, Enterprise scratch org: label, path and default state]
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
  [Measured: 2026-12-20, 264, ent-r0 harness build] Turning the Setup toggle
  above on made a request without the flag run full. [Measured: 2026-12-14, 264, ent-r1 harness build]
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

Moved to [`build-refresh-tasks.md`](build-refresh-tasks.md#the-cci-refresh-tasks--why-they-are-built-this-way):
the design reasons behind `manage_decision_tables` and every `refresh_dt_*` task (auth, *Queued is
not refreshed*, the API-version pin, option parsing, missing tables, retries). Read it before
changing either task.

## Runtime-created pricing rows

Moved to [`build-refresh-tasks.md`](build-refresh-tasks.md#runtime-created-pricing-rows): why a contract
price or any row written after the build is not applied, how the repo refreshes the `Contract_Pricing_*`
tables, the two failure shapes of `refreshDecisionTable`, and the per-table staleness queries.

## Related

- Parent skill: `skills/decision-tables/SKILL.md`.
- Companion sub-file: `authoring-and-data-model.md` (setup objects, metadata
  shape, enums, two-layer model).
- Exhaustive reference: `docs/references/decision-table-api-reference.md`.
- CCI ops cookbook: `docs/references/decision-table-examples.md`.
- Pricing layering: `skills/pricing-wiring/SKILL.md`; rows written after the build: `build-refresh-tasks.md` → *Runtime-created pricing rows*.
- Pricing records these tables read, and the after-load refresh rule:
  `skills/pricing-setup/references/import-export-and-bulk-data.md` → *After-load refresh rule*.
- CCI tasks: `tasks/rlm_manage_decision_tables.py`,
  `tasks/rlm_refresh_decision_table.py`,
  `tasks/rlm_deactivate_changed_decision_tables.py`,
  `tasks/rlm_configure_pricing_recipe_table_mappings.py`.
