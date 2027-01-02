# Decision Tables — Build Refresh Tasks and Rows Written After the Build

> Sub-file of `skills/decision-tables/SKILL.md`. Read *The CCI refresh tasks* before changing
> `manage_decision_tables` or any `refresh_dt_*` task. Read *Runtime-created pricing rows* when a
> contract price, or any row written after the build, is not applied, or before adding a refresh or
> its error handling to a flow. The refresh action itself is in `lifecycle-and-refresh.md`.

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
  (why, and what to use: [Runtime-created pricing rows](#runtime-created-pricing-rows)). The accepted-but-not-Queued message names
  `check_decision_table_freshness`, whose later-sync-stamp signal holds in every case.
- report "not queued", not "failed to refresh": neither task observes a refresh completing.
  "Not queued" covers a rejected request and one accepted with another Status.

`queued_guidance()` gives one rule for both modes, because Release 264 may run a request that did not ask for incremental as
incremental (`lifecycle-and-refresh.md` → *Release 264 chooses the refresh type*). It exists in both files, and
`tests/cci_tasks/test_decision_table_tasks.py` holds the two copies together.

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
  platform chooses the type, `lifecycle-and-refresh.md` → *Release 264 chooses the refresh type*); `0` and `False` are values; a list for a scalar option such as `isIncremental` is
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
`cci-orchestration/references/custom-task-authoring.md` prescribes, so `tests/cci_tasks/test_decision_table_tasks.py`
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
incremental, which moves only `LastIncrementalSyncDate` (see `lifecycle-and-refresh.md` → *Release 264 chooses the refresh type*). A sync date only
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
(`lifecycle-and-refresh.md` → *Release 264 chooses the refresh type*). [inferred from the custom-table measurement there] A `null` `newest` means that source has no
qualifying rows, so its tables cannot be stale.

Generalising: read the table's real filter out of the org rather than assuming it has none —

```bash
sf data query -q "SELECT DecisionTable.DeveloperName, SourceFieldName, Operator, Value FROM DecisionTableSourceCriteria WHERE DecisionTable.DeveloperName = '<table>'" --target-org <sf_alias>
```

Never generalise one source's timestamp to a sibling table, and never compare against rows the
table would have excluded anyway.
