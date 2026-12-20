# Decision Table toolkit

Standalone commands for inspecting and managing Revenue Cloud BRE Decision
Tables. They use the authenticated `sf` CLI, not CumulusCI, and default to API
v68.0.

- Pass an **SF CLI alias or username** to `--target-org`.
- Read commands never mutate the org.
- Write commands preview by default and require `--confirm`.
- Source-controlled definitions deploy through Metadata API. Toolkit definition
  writes use Tooling API; Connect is used only for CSV data and version lifecycle.

Use the CCI tasks for repeatable org builds. Use this toolkit for inspection,
diagnosis, and deliberate one-off changes. Conceptual guidance lives in
`.cursor/skills/decision-tables/`; detailed API contracts and platform caveats
live in `docs/references/decision-table-api-reference.md`.

## Model

A Decision Table has two independently managed layers:

1. **Definition** — columns, source binding, criteria, hit policy, and status.
   Metadata API and the five Tooling setup objects represent this layer.
2. **Data** — source records, uploaded CSV rows, or runtime context data.
   Definition changes do not update this layer; refresh or upload it separately.

## Commands

### Read-only

| Command | Purpose |
|---|---|
| `list_decision_tables.py` | List tables; filter by status, usage type, or developer name. |
| `describe_decision_table.py` | Show one complete Tooling definition. |
| `diff_decision_tables.py` | Compare two definitions in one org or across two orgs. |
| `trace_decision_table.py` | Find pricing recipe mappings that reference a table. |
| `dump_decision_table_data.py` | Sample a table's rows: uploaded rows for CSV tables, live source-object rows for sObject tables (so never proof of a refresh), none for `ContextDefinition` tables. `--filter FIELD:VALUE` and `--version-number N` are available for CSV tables; without `--version-number` the read also lists rows that belong to no version. |

### Mutating, preview by default

| Command | Purpose |
|---|---|
| `create_decision_table.py` | Create with one Tooling POST. |
| `update_decision_table.py` | Replace an existing Tooling definition with one PATCH. Active tables are rejected by Salesforce. |
| `activate_decision_table.py` | Activate a table and wait for the terminal status. CSV tables activate their unambiguous file-import version. |
| `deactivate_decision_table.py` | Deactivate a table and confirm the terminal status. |
| `refresh_decision_table.py` | Queue a full or incremental refresh. Versioned CSV tables require `--version-number`. `--incremental` requests an incremental; without it Release 264 picks full or incremental itself. |
| `upload_decision_table_data.py` | Append CSV rows to a file-import version and wait for `Completed`, `CompletedWithErrors`, or `Failed`. Uses the table's only version; pass `--version-number` when there are several. Afterward, refresh an Active version (`refresh_decision_table.py --version-number N`); activate a Draft version with `activate_decision_table.py` when it is the table's only version, otherwise in Setup on the version page. Rows must go into a version: rows posted without one are listed by the data endpoint but the lookup answers No Match (see `.cursor/skills/decision-tables/authoring-and-data-model.md` → *CSV Based tables*). |
| `delete_decision_table.py` | Delete with one Tooling request. Active or referenced tables are rejected by Salesforce. |

Every command supports `--help` and `--json` for successful structured output.
Mutators also emit a JSON `error` for controlled failures; read-only inspectors
write errors to stderr. All failures exit nonzero.

## Inspect

```bash
SF_ORG="your-sf-alias"
TABLE="your-decision-table-api-name"
OTHER_TABLE="other-decision-table-api-name"

python scripts/decision_tables/list_decision_tables.py \
  --target-org "$SF_ORG"

python scripts/decision_tables/describe_decision_table.py \
  --target-org "$SF_ORG" --developer-name "$TABLE"

python scripts/decision_tables/diff_decision_tables.py \
  --target-org "$SF_ORG" --developer-name "$TABLE" --other "$OTHER_TABLE"

python scripts/decision_tables/trace_decision_table.py \
  --target-org "$SF_ORG" --developer-name "$TABLE"

python scripts/decision_tables/dump_decision_table_data.py \
  --target-org "$SF_ORG" --developer-name "$TABLE" --limit 5
```

For a cross-org diff, add `--other-org "other-sf-alias"`. For a CSV data sample,
`--filter Region:North` performs exact, case-sensitive matching, and
`--version-number N` reads one version (to check a load: the unscoped read also
lists rows that belong to no version). The command
omits `--limit` when a filter is present because the platform rejects some
filter/limit combinations.

## Mutate

Use a disposable org for destructive experiments.

```bash
SF_ORG="your-disposable-sf-alias"
TABLE="your-decision-table-api-name"
CSV_TABLE="your-csv-table-api-name"

# Preview, then create through Tooling.
python scripts/decision_tables/create_decision_table.py \
  --target-org "$SF_ORG" --spec table.json
python scripts/decision_tables/create_decision_table.py \
  --target-org "$SF_ORG" --spec table.json --confirm

# Edit an Active table with explicit lifecycle commands.
python scripts/decision_tables/deactivate_decision_table.py \
  --target-org "$SF_ORG" --developer-name "$TABLE" --confirm
python scripts/decision_tables/update_decision_table.py \
  --target-org "$SF_ORG" --spec table.json --confirm
python scripts/decision_tables/activate_decision_table.py \
  --target-org "$SF_ORG" --developer-name "$TABLE" --confirm

# Append CSV data to the Draft version, then activate (activation starts the refresh).
python scripts/decision_tables/upload_decision_table_data.py \
  --target-org "$SF_ORG" --developer-name "$CSV_TABLE" --csv rows.csv --confirm
python scripts/decision_tables/activate_decision_table.py \
  --target-org "$SF_ORG" --developer-name "$CSV_TABLE" --confirm
# Rows appended to an already Active version reach the lookup after a version refresh.
python scripts/decision_tables/refresh_decision_table.py \
  --target-org "$SF_ORG" --developer-name "$CSV_TABLE" --version-number 1 --confirm

# Queue a refresh.
python scripts/decision_tables/refresh_decision_table.py \
  --target-org "$SF_ORG" --developer-name "$TABLE" --confirm

# Delete after deactivation and dependency removal.
python scripts/decision_tables/delete_decision_table.py \
  --target-org "$SF_ORG" --developer-name "$TABLE" --confirm
```

Lifecycle commands are intentionally separate. Update and delete do not
deactivate or reactivate on the caller's behalf; they return Salesforce's own
lifecycle and dependency errors.

## Safety

- Never pass an access token. Authentication belongs to the `sf` CLI.
- Never treat an SF CLI alias as a CCI org alias; their registries are separate.
- Preview mutators before adding `--confirm`.
- Deactivate before updating or deleting an Active table.
- CSV upload is append-only. Replace data with a fresh table rather than relying
  on overwrite behavior.
- Refresh is asynchronous. Confirm completion from the later of `LastSyncDate`
  and `LastIncrementalSyncDate`, not from the queued response alone. In Release
  264 a full request can run as incremental, so which stamp moves is the
  platform's choice.
- Release 264 does not consult `isIncrementalSyncEnabled`, so
  `refresh_decision_table.py` no longer refuses `--incremental` when it is false
  (issue #587). `--allow-disabled-incremental` is accepted and has no effect.

## Verification

```bash
python tests/test_decision_tables_client.py
python tests/test_decision_tables_toolkit.py
python -m compileall -q scripts/decision_tables
```
