# Custom CCI Task Authoring Guide

How to write Python task classes for this CumulusCI project. All custom tasks
live in `tasks/` and are registered in `cumulusci.yml`.

## Contents

- [Quick Rules](#quick-rules)
- [DO NOT](#do-not)
- [Base Class Selection](#base-class-selection)
- [Import Pattern](#import-pattern)
- [Task Options](#task-options)
- [`_run_task()` — The Main Entry Point](#_run_task--the-main-entry-point)
- [Accessing Project Configuration](#accessing-project-configuration)
- [Org Identity in Python Tasks](#org-identity-in-python-tasks)
- [REST API Patterns](#rest-api-patterns)
- [Registering in `cumulusci.yml`](#registering-in-cumulusciyml)
- [Existing Task Modules Index](#existing-task-modules-index)
- [Coding Conventions](#coding-conventions)

## Quick Rules

1. A task that reads `self.org_config` must have `salesforce_task = True`, or cci
   rejects `--org`: subclass `BaseSalesforceTask`, or for `sf` CLI use
   `(SFDXBaseTask, BaseSalesforceTask)`, or set **`salesforce_task = True`** on a
   `BaseTask` or `SFDXBaseTask` subclass (`--org` but no OAuth refresh; fine when
   it shells out to `sf` or must not fail before running). Without the flag, plain
   `BaseTask` and bare `SFDXBaseTask` are for **no-org** tasks only.
   `tests/test_cci_task_org_option.py` enforces this.
2. Use `org_config.username` for CLI calls, `access_token` for REST only.
3. Every task needs `task_options` dict + `_run_task()` method.
4. Register in `cumulusci.yml` with `group:` and `description:`.
5. Robot wrappers: `BaseSalesforceTask` + `subprocess.run(robot_cmd)`.

## DO NOT

- **DO NOT** pass `access_token` as `--target-org` — use `username`
- **DO NOT** log access tokens or session IDs
- **DO NOT** call SOQL in loops (Apex governor limits)

---

## Base Class Selection

| Base Class | Import | Use When | Org Required? |
|------------|--------|----------|---------------|
| `BaseTask` | `from cumulusci.core.tasks import BaseTask` | Local tasks that never touch an org | No — leaves `salesforce_task = False` |
| `SFDXBaseTask` | `from cumulusci.tasks.sfdx import SFDXBaseTask` | `sf` CLI tasks that need **no** org | **No** — its docstring is literally "call the sfdx cli with params and no org"; it leaves `salesforce_task = False` |
| `SFDXOrgTask` | `from cumulusci.tasks.sfdx import SFDXOrgTask` | **Don't use** — for non-scratch orgs its `_get_env` sets `SF_TARGET_ORG` to the access token | Yes; use `(SFDXBaseTask, BaseSalesforceTask)` instead |
| `BaseSalesforceTask` | `from cumulusci.tasks.salesforce import BaseSalesforceTask` | Org work via `self.org_config` (REST, Robot wrappers); refreshes the OAuth token first | Yes |
| `BaseSalesforceApiTask` | `from cumulusci.tasks.salesforce import BaseSalesforceApiTask` | Tasks using CCI's built-in REST client (`self.sf`) | Yes |
| `AnonymousApexTask` | `from cumulusci.tasks.apex.anon import AnonymousApexTask` | Run an Apex script file (no custom class needed) | Yes |
| `Deploy` | `from cumulusci.tasks.salesforce import Deploy` | Deploy metadata (no custom class needed) | Yes |
| `SalesforceCommand` | `from cumulusci.tasks.command import SalesforceCommand` | Run an `sf` CLI command directly | Yes |
| `Command` | `from cumulusci.tasks.command import Command` | Run a shell command | No |

### Decision tree

1. **No org needed** (local file ops, validation) → `BaseTask`
2. **Running Robot Framework tests** → `BaseSalesforceTask` + subprocess Robot
3. **Calling REST/Connect/Tooling API directly** → `BaseSalesforceTask` with
   `self.org_config.access_token` / `self.org_config.instance_url`
4. **Calling `sf` CLI against an org** → `(SFDXBaseTask, BaseSalesforceTask)`, passing
   `org_config.username` as `--target-org` (see the warning below). Not `SFDXOrgTask`.
   Only use bare `SFDXBaseTask` when the command genuinely needs no org.
5. **Deploying metadata from a path** → `Deploy` (no class needed)
6. **Running Apex** → `AnonymousApexTask` (no class needed)

### ⚠ `salesforce_task` decides whether your task can be pointed at an org

`BaseTask.salesforce_task` defaults to `False`, and **a task that talks to an org but
leaves it `False` still appears to work** — which is why this is easy to ship:

1. **`--org` is never offered.** cci builds the CLI option list from
   `task_class.salesforce_task` (`cumulusci/cli/task.py`), so `--org <alias>` is
   rejected with `Error: No such option: --org` and the task can only ever run
   against the **default org**.
2. **The missing-org guard is skipped.** `BaseTask.__call__` only raises
   `TaskRequiresSalesforceOrg` when the flag is set.
3. **The run does not record which org it hit.** `_log_begin` prints the
   `As user:` / `In org:` lines only when the flag is set.

If you subclass anything whose base leaves it `False` — including `SFDXBaseTask` —
and your task uses `self.org_config`, declare it explicitly:

```python
class MyOrgTask(SFDXBaseTask, BaseSalesforceTask):   # or: salesforce_task = True
    ...
```

Mixing in `BaseSalesforceTask` also brings `_update_credentials` (OAuth refresh).
Prefer it when your task hits the API directly; setting the flag is enough when you
shell out to `sf`, which authenticates itself from the username. `SFDXOrgTask` is
org-aware too, but for non-scratch orgs its `_get_env` sets `SF_TARGET_ORG` to the
access token, so this repo's tasks don't use it. When CumulusCI may be absent, give
the two fallbacks distinct stub classes: `SFDXBaseTask = BaseSalesforceTask = object`
makes the class statement fail with a duplicate-base `TypeError`.

**Verify it:** `cci task run <task> --help` must list `--org`, and
`tests/test_cci_task_org_option.py` (run under the CumulusCI interpreter) fails for
any task class under `tasks/` that reads `org_config` without the flag. Twenty-four
classes shipped without it until todo 244 (issue #320).

Don't declare an `org` entry in `task_options` as well: cci would register `--org`
twice.

---

## Import Pattern

Always guard CCI imports with try/except so the module can be imported for
linting and testing without CCI installed. Import the repo's own `tasks.*` helpers
(`tasks.soql_utils` and the like) **before** them: CumulusCI's project config registers a
synthetic `tasks` package and empties its `__path__`, so a `tasks.soql_utils` import placed
after the CumulusCI imports fails. The tasks that import it carry a one-line comment saying so
above that import.

```python
from tasks.soql_utils import option_flag, option_text, requested_names  # before CumulusCI

try:
    from cumulusci.tasks.sfdx import SFDXBaseTask
    from cumulusci.core.exceptions import TaskOptionsError, CommandException
    from cumulusci.core.keychain import BaseProjectKeychain
except ImportError:
    SFDXBaseTask = object
    TaskOptionsError = Exception
    CommandException = Exception
    BaseProjectKeychain = object
```

A task that uses a module directly under `scripts/` (`sf_errors`, `sfdmu_export` and the like) puts
that folder on the path and imports the module by its plain name:

```python
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from sf_errors import sf_error_detail  # noqa: E402
```

Never import one as `scripts.<name>`. Python then loads a second copy, and CumulusCI runs every task
in one process, so `except SfTokenError` in one task misses the error the other copy of `sf_token`
raises. `scripts/ai/check_helper_imports.py` fails the gate on the import forms its docstring lists.

A task may import a script that lives in a skill (`skills/<skill>/scripts/`), as `rlm_empty_recycle_bin.py` does:
put that folder on the path in the same way. The other direction is not allowed: a skill can be installed without
`tasks/`. Such a script puts generated copies of its helpers first on the path. The process still holds one copy
of each helper, the one imported first, and the gate keeps the copies equal to `scripts/`.

---

## Task Options

Options are declared as a class-level dict `task_options`:

```python
class MyTask(BaseTask):
    task_options = {
        "operation": {
            "description": "What to do: 'list', 'refresh', 'activate'",
            "required": True,
        },
        "developer_names": {
            "description": "List of DeveloperNames to operate on",
            "required": False,
        },
        "dry_run": {
            "description": "Preview without making changes",
            "required": False,
        },
    }
```

Read options through the shared helpers in `tasks/soql_utils.py`, and read every one
before the first request, so a refused option leaves the org untouched:

```python
# Import above the CumulusCI imports (see Import Pattern).
from tasks.soql_utils import option_flag, option_text, requested_names

def _run_task(self):
    operation = (option_text(self.options.get("operation"), "operation", TaskOptionsError) or "list").lower()
    dev_names = requested_names(self.options.get("developer_names"), "developer_names", TaskOptionsError)
    dry_run = option_flag(self.options.get("dry_run"), "dry_run", TaskOptionsError)
```

Option values can be:
- Strings, booleans, numbers (scalar). `-o name value` always arrives as a string, so
  `-o dry_run False` is the truthy string `"False"`: never test a boolean option for truthiness
- Lists (YAML sequences) — accessed from `self.options` as Python lists
- YAML anchor references (`*anchor_name`) — resolved by YAML loader

What the helpers do with each shape:

| Helper | None, blank, whitespace | Padded | int `0` | A list | Refused, naming the option |
|---|---|---|---|---|---|
| `option_text` | unset (`None`) | stripped | the value `"0"` | refused | a list, tuple, set or dict |
| `option_flag` | `default` (False unless given) | stripped | False; any int is its truth value (`2` and `-1` True), as in `process_bool_arg` | refused | text outside CumulusCI's `process_bool_arg` words (true/false, yes/no, y/n, on/off, 1/0), e.g. `"maybe"` or `"2"` |
| `requested_names` | no names (`[]`; so is `[]`) | each name stripped | refused | flattened, split on commas, de-duplicated | an int, an all-blank list, or a list item that is not a string (`- ~`, `- [A, B]`) |

`empty_recycle_bin` does not read its `objects` and `exclude` with `requested_names`: it refuses a blank value and an
empty list, because "no names" would purge every object, or keep none.

Don't hand-roll a boolean parse (`str(v).lower() == "true"` misreads `" true "` and
`["true"]`), and don't write an offline `process_bool_arg` fallback: `option_flag`
needs no CumulusCI and matches its vocabulary (`tests/cci_tasks/test_soql_option_hardening.py`
checks it against the installed CumulusCI). In a Robot task wrapper, changing how an
option is parsed is a behavioral change and needs a live run (AGENTS.md rule 9).

---

## `_run_task()` — The Main Entry Point

CCI calls `_run_task()` to execute the task. All task logic goes here (or in
methods called from here).

### Pattern A: BaseSalesforceTask with REST API

Most new tasks in this project use `BaseSalesforceTask` and access the org directly:

```python
class ManageExpressionSets(BaseSalesforceTask):
    task_options = { ... }

    def _run_task(self):
        operation = self.options.get("operation", "list")
        access_token = self.org_config.access_token
        instance_url = self.org_config.instance_url

        headers = {
            "Authorization": f"Bearer {access_token}",
            "Content-Type": "application/json",
        }

        # REST API call
        url = f"{instance_url}/services/data/v68.0/query/"
        params = {"q": "SELECT Id, DeveloperName FROM ExpressionSetDefinition"}
        response = requests.get(url, headers=headers, params=params)
        response.raise_for_status()
        records = response.json().get("records", [])

        for record in records:
            self.logger.info(f"  {record['DeveloperName']}")
```

### Pattern B: SFDXBaseTask with manual keychain

Older tasks in this project use a boilerplate `_prep_runtime()` pattern:

```python
class RefreshDecisionTable(SFDXBaseTask):
    salesforce_task = True   # SFDXBaseTask leaves it False
    keychain_class = BaseProjectKeychain
    task_options = { ... }

    def _init_options(self, kwargs):
        super()._init_options(kwargs)
        self.env = self._get_env()

    def _load_keychain(self):
        if not hasattr(self, 'keychain') or not self.keychain:
            keychain_class = self.get_keychain_class() or BaseProjectKeychain
            keychain_key = (self.get_keychain_key()
                           if keychain_class.encrypted else None)
            self.keychain = keychain_class(
                self.project_config or self.universal_config, keychain_key
            )
            if self.project_config:
                self.project_config.keychain = self.keychain

    def _prep_runtime(self):
        self._load_keychain()
        self.access_token = self.options.get(
            "access_token", self.org_config.access_token
        )
        self.instance_url = self.options.get(
            "instance_url", self.org_config.instance_url
        )

    def _run_task(self):
        self._prep_runtime()
        # ... use self.access_token, self.instance_url
```

**For new tasks, prefer Pattern A** (`BaseSalesforceTask` + `self.org_config`) —
it's simpler and doesn't need the keychain boilerplate. A Pattern B task must still
make cci offer `--org` (see the warning above).

### Pattern C: Robot Framework wrapper

Tasks that drive a browser use Robot Framework subprocess:

```python
class RunE2ETests(BaseSalesforceTask):
    task_options = {
        "suite": {"description": "Robot test suite path", "required": False},
        "outputdir": {"description": "Output directory", "required": False},
        "headed": {"description": "Headed Chrome", "required": False},
    }

    def _run_task(self):
        cmd = ["python", "-m", "robot"]
        cmd.extend(["--variable", f"ORG_ALIAS:{self.org_config.username}"])
        suite = Path(self.options.get("suite", "robot/rlm-base/tests"))

        # Pass feature flags as Robot variables
        for flag in ["billing", "rating", "dro"]:
            val = self.project_config.project__custom.get(flag, False)
            cmd.extend(["--variable", f"{flag.upper()}:{val}"])

        # A new folder per run: Robot reuses its file names, so a shared one loses earlier output.
        # Create it last, so a refused option leaves no empty folder.
        base = Path(self.options.get("outputdir", "robot/rlm-base/results"))
        cmd.extend(["--outputdir", str(robot_results_dir(base, suite))])  # tasks.robot_utils
        cmd.append(str(suite))
        # A wrapper of a setup suite also adds *scratch_org_arguments(self.org_config), from
        # tasks.robot_utils, for when Salesforce asks for a new password: the org's name for a scratch
        # org, an empty value for any other. An E2E wrapper does not.
        result = subprocess.run(cmd, cwd=str(Path.cwd()))
        if result.returncode != 0:
            raise CommandException(f"Robot exited with {result.returncode}")
```

### Pattern D: No org required

```python
class ValidateSetup(BaseTask):
    task_options = {
        "auto_fix": {"description": "Auto-fix issues", "required": False},
        "fail_on_error": {"description": "Raise on failure", "required": False},
    }

    def _run_task(self):
        # No self.org_config usage — runs without an org
        checks = []
        checks.append(self._check_python_version())
        checks.append(self._check_sf_cli())
        # ...
```

---

## Accessing Project Configuration

```python
# Feature flags
billing_enabled = self.project_config.project__custom__billing
tso_mode = self.project_config.project__custom__tso

# All custom settings as dict
custom = dict(self.project_config.config.get("project", {}).get("custom", {}))

# API version: "68.0" for Release 264. Strips a leading `v`; raises the given class when unset
# (or pass default=...). Never org_config.api_version: OrgConfig has no such attribute.
api_version = project_api_version(self.project_config, TaskOptionsError)
```

Import it above the CumulusCI imports (`from tasks.soql_utils import project_api_version`):
importing CumulusCI empties the repo's `tasks` package path. `tests/cci_tasks/test_project_api_version.py`
fails on any other read of `project__package__api_version` in `tasks/`.

---

## Org Identity in Python Tasks

CCI and `sf` CLI use different org registries with different alias formats.
Getting this wrong causes "org not found" or "auth failed" errors.

**Never pass `access_token` to an `sf` CLI command:** it fails auth, and it leaks the secret through logs and shell
history.

### Resolving the org for `sf` CLI subprocess calls

```python
# CORRECT — use username for CLI commands
org_target = self.org_config.username  # e.g. "test-abc123@example.com"
cmd = ["sf", "data", "query", "-q", soql, "--target-org", org_target]

# WRONG — never pass access_token to CLI
cmd = ["sf", "data", "query", "--target-org", self.org_config.access_token]  # FAILS + leaks secret
```

### Resolving the org for REST API calls

```python
# CORRECT — use access_token + instance_url directly
headers = {"Authorization": f"Bearer {self.org_config.access_token}"}
url = f"{self.org_config.instance_url}/services/data/v68.0/query/"
```

### `org_config` properties reference

| Property | Returns | Use For |
|----------|---------|---------|
| `self.org_config.username` | Salesforce username (e.g. `test-abc@example.com`) | `sf` CLI `--target-org` |
| `self.org_config.access_token` | OAuth token | REST API `Authorization` header |
| `self.org_config.instance_url` | `https://xx.my.salesforce.com` | REST API base URL |
| `self.org_config.name` | CCI alias (e.g. `beta`) | Logging, and `--org` of a `cci` command — NOT valid for `sf` CLI |
| `self.org_config.scratch` | `True` if scratch org | Conditional logic |

### Robot Framework wrapper pattern for org resolution

All Robot task wrappers resolve the org the same way — prefer `username`,
fall back to `name`/`alias`:

```python
org_name = getattr(self.org_config, "username", None)
if not org_name:
    org_name = getattr(self.org_config, "name", None) or getattr(
        self.org_config, "alias", None
    )
if not org_name:
    raise TaskOptionsError("Task requires an org")
```

The resolved `org_name` is passed to Robot as `--variable ORG_ALIAS:{org_name}`.
Inside the Robot suite, `sf org open -o ${ORG_ALIAS}` uses it for authenticated
browser sessions. Since `sf org open` accepts both usernames and SF CLI aliases,
the username always works.

---

## REST API Patterns

### SOQL Query (REST)

```python
headers = {"Authorization": f"Bearer {self.org_config.access_token}"}
url = f"{self.org_config.instance_url}/services/data/v68.0/query/"
resp = requests.get(url, headers=headers, params={"q": soql})
resp.raise_for_status()
records = resp.json().get("records", [])
```

### Tooling API

```python
url = f"{self.org_config.instance_url}/services/data/v68.0/tooling/query/"
resp = requests.get(url, headers=headers, params={"q": tooling_soql})
```

### Connect API

```python
url = f"{self.org_config.instance_url}/services/data/v68.0/connect/..."
resp = requests.post(url, headers=headers, json=payload)
```

### PATCH/POST with error handling

```python
resp = requests.patch(url, headers=headers, json=body)
if resp.status_code >= 400:
    self.logger.error(f"API error {resp.status_code}: {resp.text}")
    raise TaskOptionsError(f"Failed: {resp.status_code}")
```

---

## Registering in `cumulusci.yml`

Every task must be registered with at minimum `group`, `description`, and
`class_path`:

```yaml
tasks:
  my_new_task:
    group: Revenue Lifecycle Management
    description: >
      One or two sentences describing exactly what objects/APIs are affected
      and what the task does. Be specific.
    class_path: tasks.my_module.MyTaskClass
    options:
      operation: list
```

### Task groups used in this project

| Group | Purpose |
|-------|---------|
| `Revenue Lifecycle Management` | Core RLM tasks (deploy, configure, create) |
| `Data Maintenance` | Delete/reset data plans |
| `Data Management - Extract` | Extract data from org to CSV |
| `Data Management - Idempotency` | Idempotency tests |
| `UX Personalization` | Flexipage/layout/profile assembly |
| `E2E Testing` | Robot Framework UI tests |
| `Data Management - Currency` | Currency rate updates |
| `RLM Administration` | Flow group for the one-step `stamp_git_commit` and `stamp_snapshot_org` flows |

---

## Existing Task Modules Index

| Module | Classes | Purpose |
|--------|---------|---------|
| `rlm_aaf_load.py` | `LoadAAFData` | Loads mfg-aaf: moves its quarters to the current one and resolves the parent records first, compares every value it sent with the org after |
| | `TestAAFIdempotency` | Runs that load twice; the second must recognise the first's facts and keep every Id and quarter |
| | `ExtractAAFData` | Extracts mfg-aaf; stops when there are no facts or one has no category code |
| `rlm_checked_load.py` | `CheckedLoadSFDMUData` | Base for a load that stops first on a missing or doubled name, and compares the columns the plan writes with the org after |
| `rlm_rebates_load.py` | `LoadRebatesData` | Loads mfg-rebates with those checks: stops when the calculation job is not on the org |
| `rlm_sfdmu.py` | `LoadSFDMUData`, `ExtractSFDMUData`, `DeleteSFDMUData`, `TestSFDMUIdempotency` | SFDMU data operations |
| `rlm_extend_stdctx.py` | `ExtendStandardContext` | Extend standard context definitions |
| `rlm_context_service.py` | `ManageContextDefinition` | Context definition management via Connect API |
| `rlm_refresh_decision_table.py` | `RefreshDecisionTable` | Decision table refresh |
| `rlm_manage_decision_tables.py` | `ManageDecisionTables` | Comprehensive DT management |
| `rlm_manage_expression_sets.py` | `ManageExpressionSets` | Expression set version management |
| `rlm_deploy_expression_sets.py` | `DeployExpressionSets` | `Deploy` subclass behind `activate_and_deploy_expression_sets`: merges an overlay's steps into the package (`overlay_file`, `apply_overlay`), then reads back that each deployed version exists under its VersionNumber, is the one that executes and, for the merged one, holds the package's steps and variables (`version_check` fail/warn) |
| `rlm_manage_flows.py` | `ManageFlows` | Flow management: list/query versions; activate/deactivate by `developer_names` (PATCHes FlowDefinition `activeVersionNumber`) |
| `rlm_manage_transaction_processing_types.py` | `ManageTransactionProcessingTypes` | TPT management via Tooling API |
| `rlm_configure_pricing_recipe_table_mappings.py` | `ConfigurePricingRecipeTableMappings` | PricingRecipeTableMapping ensure/list operations via Tooling API |
| `rlm_ux_assembly.py` | `AssembleAndDeployUX` | Thin CCI wrapper over `scripts/ux/` (UX assembly + deploy; drift tooling is `scripts/ux/ux_tool.py`, not a task) |
| `rlm_quote_to_cash.py` | `VerifyQuoteToCash` | Thin wrapper over `cli quote-to-cash` in the Transaction Data Harness (opt-in; writes records) |
| `rlm_empty_recycle_bin.py` | `EmptyRecycleBin` | Thin wrapper over `skills/cci-orchestration/scripts/empty_recycle_bin.py` (Recycle Bin preview; purges only with `execute: true`, which the flow `purge_recycle_bin`, build step 35, passes; non-fatal by default) |
| `rlm_stamp_commit.py` | `StampGitCommit` | Git commit stamping into org |
| `rlm_validate_setup.py` | `ValidateSetup` | Local environment validation |
| `rlm_access_report.py` | `ReportOrgAccess` | Read-only: what the org offers and the users hold against what the flows assign (`report_org_access`; logic in `access_catalog.py`, guide `docs/references/org-access-report.md`) |
| `rlm_access_assign.py` | `AssignOrgAccess` | Assigns one set of `config/access_catalog.yml` by what the org has, skipping `when_available` names it lacks, with read-back (`assign_org_access`; guide `docs/references/org-access-report.md`) |
| `rlm_robot_e2e.py` | `RunE2ETests` | E2E Robot Framework test runner |
| `rlm_reorder_app_launcher.py` | `ReorderAppLauncher` | App Launcher reordering via Aura API |
| `rlm_analytics.py` | `EnableAnalyticsReplication` | Enable CRM Analytics replication |
| `rlm_configure_revenue_settings.py` | `ConfigureRevenueSettings` | Revenue Settings page configuration |
| `rlm_enable_document_builder_toggle.py` | `EnableDocumentBuilderToggle` | Turn on Document Builder, Design Document Templates and Document Templates Export: Playwright script through `setup_ui_utils.py`, or the Robot suite when Playwright isn't installed |
| `rlm_enable_revenue_insights.py` | `EnableRevenueInsights` | Turn on Revenue Insights on Revenue Settings: Playwright script through `setup_ui_utils.py`; without Playwright a warning and no change (no Robot suite) |
| `rlm_enable_constraints_settings.py` | `EnableConstraintsSettings` | Configure constraint engine settings |
| `rlm_community.py` | `DeployNetworkMetadata`, `DeployNetworkMetadataWithFragments` | Deploy Network metadata with the org's sender address, substituted in the deploy package |
| `rlm_cleanup_settings.py` | `CleanupSettingsForDev` | Remove unsupported settings before deploy |
| `rlm_apex_file.py` | `FileBasedAnonymousApexTask` | Run Apex from file (handles large scripts) |
| `rlm_docgen.py` | `FixDocumentTemplateBinaries` | Fix DocumentTemplate content binaries |
| `rlm_create_approval_email_templates.py` | `CreateApprovalEmailTemplates` | Create Lightning Email Templates via REST |
| `rlm_create_procedure_plan_def.py` | `CreateProcedurePlanDefinition`, `ActivateProcedurePlanVersion`, `DeactivateProcedurePlanVersion` | Procedure Plan via Connect API |
| `rlm_apply_procedure_plan_overlay.py` | `ApplyProcedurePlanOverlay` | JSON-driven procedure-plan overlays with guarded activation |
| `rlm_repair_pricing_schedules.py` | `EnsurePricingSchedules` | Ensure pricing schedules exist |
| `rlm_recalculate_permission_set_groups.py` | `RecalculatePermissionSetGroups` | PSG recalculation + polling; `force_recalc` recomputes a stale "Updated" group via an empty probe component |
| `rlm_assign_permission_set_groups.py` | `AssignPermissionSetGroupsTolerant` | PSG assignment with warning tolerance |
| `rlm_sync_pricing_data.py` | `SyncPricingData` | Sync pricing data |
| `rlm_reconfigure_expression_set.py` | `ReconfigureExpressionSet` | Reconfigure autoproc expression sets |
| `rlm_deploy_with_fragments.py` | `DeployWithFragments`, `SpliceFragmentsTransform` | Deploy a bundle with text spliced in at markers when a project flag is on (flag-dependent permission set grants and settings) |
| `rlm_ledger_rules.py` | `ActivateLedgerRuleFilters` | Checks for the ledger class field, runs `activateLedgerRuleFilters.apex`, then reads the rules back and fails if they are not as intended |
| `rlm_external_credentials.py` | `DeployWithAwsAccountId`, `AwsAccountIdTransform` | `deploy_post_integrations`: sets the committed placeholder AwsAccountId of an AWS external credential from the `aws_account_id` option or `RLM_AWS_ACCOUNT_ID` in the deploy zip, or drops the parameter when neither is set; repo files are never written |
| `rlm_deactivate_changed_decision_tables.py` | `DeactivateChangedDecisionTables` | Check-only deploy active repo DTs; deactivate and deploy only those a structural change blocks |
| `rlm_cml.py` | `ExportCML`, `ImportCML`, `ValidateCML` | Constraint Model Language operations |
| `rlm_clm_clause_sets.py` | `LoadClmClauseSets` | Load the qb-clm DocumentClauseSet rows (`insert_clm_clause_sets`) |
| `rlm_bre.py` | `ExportBRE` | BRE Rule Library export (SOQL → CSV + metadata retrieve) |
| `rlm_manage_fulfillment_scope_cnfg.py` | `ManageFulfillmentScopeCnfg` | CustomFulfillmentScopeCnfg CRUD via Tooling API |
| `rlm_billing.py` | `CreateSequencePolicies` | Create/configure billing sequence policies via Connect API |
| `rlm_currency.py` | `UpdateCurrencyRatesCsv`, `UpdateCurrencyRates` | Fetch live USD rates into the qb, q3 and mfg rate files and recalculate their converted amounts, or patch `CurrencyType.ConversionRate` in a running org |
| `rlm_enable_timeline.py` | `EnableTimeline` | Enable Timeline for RLM objects |
| `rlm_enable_clm_context_service.py` | `EnableClmContextService` | Robot wrapper: turn on Context Service for Salesforce Contracts (CLM General Settings) when `clm` is on |
| `rlm_expression_set_connect.py` | `ExportExpressionSet`, `ApplyExpressionSetOverlay`, `ImportExpressionSet`, `DeleteExpressionSet`, `ValidateExpressionSet` | Expression set export, overlay, import, delete and validation via the BRE Connect API (the expression-sets skill's `_schema.py` holds the validation types) |
| `rlm_activate_agents.py`, `rlm_deactivate_agents.py`, `rlm_publish_agents.py`, `rlm_test_agents.py`, `rlm_agents_common.py` | `ActivateAgents`, `DeactivateAgents`, `PublishAgents`, `TestAgents` | Agentforce agent publish, activate, deactivate and CLI Testing Center runs through `sf agent`; `rlm_agents_common.py` holds the shared discovery and JSON-envelope helpers |
| `rlm_activate_rates.py` | `ActivateRateCardEntries` | Activate rate card entries |
| `rlm_dpe_definition.py` | `DpeDefinitionTask`, `DeployDpeBundle` | Base for a task that changes a Data Processing Engine definition, and the deploy of a bundle that holds one: leaves one on the org as it is and warns when it differs; on request replaces it, and puts the org's own back if that fails |
| `rlm_large_stx_favorites.py` | `SeedLargeStxFavorites` | Write the large_stx Favorite recipes (`RLM_Favorite` custom metadata) from `config/large_stx_favorites.json`, resolved to the org's own price book entry Ids, and read them back |
| `rlm_patch_liable_summary_dpe.py` | `PatchLiableSummaryDpe` | Patch the org's `Create_Liable_Summary_v4` overage expression (deactivate, deploy, reactivate, read back) |
| `rlm_configure_core_pricing_setup.py`, `rlm_configure_product_discovery_settings.py` | `ConfigureCorePricingSetup`, `ConfigureProductDiscoverySettings` | A Robot wrapper for the Pricing Setup default procedure; a settings deploy with read-back for the Product Discovery default catalog, and a Robot suite for its toggles |
| `rlm_configure_search_index.py`, `rlm_rebuild_search_index.py` | `ConfigureSearchIndex`, `RebuildSearchIndex`, `CheckSearchIndexReadiness` | PCM search index configure, rebuild and readiness check via the Connect API |
| `rlm_enable_change_data_capture.py` | `EnableChangeDataCapture` | Select Quote and Order for Change Data Capture |
| `rlm_create_persona_user.py` | `CreatePersonaUser` | Create a persona user |
| `rlm_fix_scratch_identity.py` | `FixScratchOrgIdentity` | Repair `isScratch` in the local SF CLI auth file for Enterprise-Edition scratch orgs |
| `rlm_mcp.py` | `ConfigureMcpServers`, `ConfigureSalesforceMcpServer` | Activate hosted MCP servers and build the custom sales-transactions server; the second is bound to the Salesforce MCP Server rows |
| `rlm_sharing.py` | `SetOrgWideDefaultsSharingOnly`, `AssertSObjectOWDs` | Set the sharing-only org-wide defaults, and assert sObject OWDs |
| `rlm_validate_keys.py` | `ValidateSourceDataKeys` | Pre-extraction check of a plan's externalId key fields |
| `rlm_set_scratch_org_password.py` | `SetScratchOrgPassword` | Give the scratch org user a new random password and check that it changed |
| `soql_utils.py` | (utilities) | Option readers `option_text`, `option_flag`, `requested_names` (see **Task Options**); `soql_quote`, `soql_like_prefix` (LIKE prefixes), `split_names`, `require_identifier`, `positive_int` for every option that reaches SOQL; `project_api_version` |
| `robot_utils.py` | (utilities) | Robot Framework utility functions |

---

## Coding Conventions

1. **No SOQL in loops** — batch-query before processing
2. **Bulk DML** — `update records;` not `update record;` in a loop
3. **Logging** — use `self.logger.info()`, `.warning()`, `.error()`
4. **Error handling** — raise `TaskOptionsError` for config errors,
   `CommandException` for runtime failures
5. **Namespace handling** — some objects require namespace prefixing in scratch
   orgs vs managed packages; check existing task patterns
6. **Non-fatal pattern** — for tasks like `stamp_git_commit` (a thin wrapper over
   `scripts/build_stamp`, a CCI-free module, with `fail_on_error` to opt out) that should never
   break a flow, catch exceptions and log as warnings:
   ```python
   try:
       self._deploy()
   except Exception as exc:
       self.logger.warning(f"Non-fatal: {exc}")
   ```
