---
name: troubleshooting
description: >-
  Diagnose Revenue Cloud Foundations build, metadata deployment, data load, and local
  toolchain failures. Use when a CCI flow step fails, SFDMU loads misbehave, permissions
  or activation block deployment, or usage and rating results are unexpected. To audit,
  update or verify the toolchain itself, use toolchain.
metadata:
  area: builds
  title: "Troubleshooting"
  router: "Debug a build/deploy failure"
  writes_org: "true"
  min_door: "knowledge"
  full_doors: "build"
---

# Troubleshooting & Common Errors

<!-- BEGIN GENERATED: needs -->
**Needs:** To read and plan: these skill files. To run every step: a full clone with the build toolchain (the `toolchain` skill). Paths outside this folder: <https://github.com/bgaldino/rlm-base-dev/tree/main/> (the current release line).
<!-- END GENERATED: needs -->

Use this skill when diagnosing failures in the rlm-base-dev build pipeline,
data loading, metadata deployment, or local environment setup. To audit, update
or verify the local toolchain itself (shell config, PATH order, corporate CA,
`update-toolchain.sh`), use the [toolchain skill](../toolchain/SKILL.md).

## Quick Rules

1. Run `cci task run validate_setup` first — it checks everything. When only
   diagnosing, add `-o auto_fix false -o auto_fix_robot false` so it changes nothing.
2. CCI alias `beta` ≠ SF CLI alias `rlm-base__beta`. Never mix them.
3. SFDMU load fails → check stdout for specific object error.
4. Duplicates on re-run → missing `$$` composite key column in CSV.
5. Rating errors → delete and reload the rating data (`delete_qb_rating_data`); rates need not be deleted first.
6. Deploy fails → check for missing fields or wrong deploy order.
7. Source tracking corrupt → `rm -rf .sf/orgs/<org-id>/localSourceTracking`
8. Active billing records → can NEVER be deleted (platform constraint).
9. Rated usage reads **zero** with no error → an ordering problem, not a data problem. See [Usage & Consumption Errors](references/usage-and-billing-errors.md#usage--consumption-errors).
10. Usage records won't delete in any order → the graph is **circular**; use a convergent loop.

---

## Quick Diagnosis: Which Step Failed?

The `prepare_rlm_org` flow runs 36 steps, numbered 1-38 (there is no step 31 or 34). Identify the failing step from
CCI output, then follow the matching link in the table below.

| Step Range | Category | Section |
|-----------|----------|---------|
| 1 (prepare_core) | PSLs, PSGs, context defs, deploy_pre | [Permission & PSG Errors](references/permissions-and-context-errors.md#permission--psg-errors), [Context Definition Errors](references/permissions-and-context-errors.md#context-definition-errors) |
| 2–3 | Decision tables, expression sets | [Decision Table Errors](references/pricing-and-rating-errors.md#decision-table-errors), [Expression Set Errors](references/pricing-and-rating-errors.md#expression-set-errors) |
| 5 (deploy_full) | Metadata deploy (force-app) | [Metadata Deploy Errors](references/data-and-deploy-errors.md#metadata-deploy-errors) |
| 8–9 (prepare_product_data, prepare_pricing_data) | Product/pricing data load | [SFDMU Data Loading Errors](references/data-and-deploy-errors.md#sfdmu-data-loading-errors) |
| 10 (prepare_docgen) | DocGen | [DocGen Errors](references/feature-and-transaction-errors.md#docgen-errors) |
| 11 (prepare_dro) | DRO data load | [SFDMU Data Loading Errors](references/data-and-deploy-errors.md#sfdmu-data-loading-errors) |
| 12–13 (prepare_tax, prepare_billing) | Tax/billing data + activation | [Billing & Tax Errors](references/usage-and-billing-errors.md#billing--tax-errors) |
| 17 (prepare_rating) | Rating/rates data + activation | [Rating & Rates Errors](references/pricing-and-rating-errors.md#rating--rates-errors) |
| *(post-build, runtime)* | Recording/rating usage, commitments, drawdown | [Usage & Consumption Errors](references/usage-and-billing-errors.md#usage--consumption-errors) |
| 22 (prepare_prm) | PRM community + data | [PRM & Community Errors](references/feature-and-transaction-errors.md#prm--community-errors) |
| 24 (prepare_constraints) | Constraints + CML import | [Constraints / CML Errors](#constraints--cml-errors) |
| 30 (prepare_ux) | UX assembly + deploy | [UX Assembly Errors](references/feature-and-transaction-errors.md#ux-assembly-errors) |
| 33 (refresh_all_decision_tables) | Decision table refresh | [Decision Table Errors](references/pricing-and-rating-errors.md#decision-table-errors) |
| *(any time)* | Claude Code refuses a raw `sf` command before it runs | [Claude Code Refuses a Raw `sf` Command](references/data-and-deploy-errors.md#claude-code-refuses-a-raw-sf-command) |
| *(post-build, runtime)* | A quote or order price is wrong, missing or stale | [`../pricing-debug/SKILL.md`](../pricing-debug/SKILL.md) |
| *(post-build, runtime)* | Place, quote-to-order and order API errors | [Quote and Order API Errors](references/feature-and-transaction-errors.md#quote-and-order-api-errors) |

### Sub-files by domain

Read the sub-file for the failing step; each keeps its section headings, so the anchors in the table
above resolve inside it.

| Sub-file | Read when |
|----------|-----------|
| `references/data-and-deploy-errors.md` | An SFDMU load or a metadata deploy fails (steps 5, 8-9, 11), or Claude Code refuses a raw `sf` command |
| `references/permissions-and-context-errors.md` | A permission set group, field visibility or context definition fails (step 1) |
| `references/pricing-and-rating-errors.md` | Decision tables, expression sets, PURs or rate cards fail or look stale (steps 2-3, 17, 33) |
| `references/usage-and-billing-errors.md` | Rated usage reads zero, journals stay pending, billing or tax records will not delete or activate (steps 12-13) |
| `references/feature-and-transaction-errors.md` | DocGen, UX assembly, PRM, constraints, DRO, or the place, quote-to-order and order APIs fail (steps 10, 22, 24, 30) |
| [`large-deal-preprocess-reference.md`](references/large-deal-preprocess-reference.md) | A large-deal Prepare for Activation flow fails |

---

## Environment & Setup Errors

### `cci task run validate_setup` fails

Run this first — it checks everything:

| Check | Fix |
|-------|-----|
| Python < 3.11 | Install Python 3.12 or 3.13 via `pyenv` (3.11 is the repo floor: CumulusCI 4.10.1 needs `>=3.11,<3.14`). Then rebuild CCI on it: `pipx reinstall cumulusci --python "$(pyenv prefix)/bin/python3"`, then `pipx upgrade cumulusci` (a reinstall keeps the version spec CCI was installed with, such as `cumulusci==4.10.0`), then `pipx runpip cumulusci install -r robot/requirements.txt`. On pipx 1.21+, if either step fails see [pipx can't upgrade, reinstall or inject into CumulusCI](../../docs/guides/dev-environment-setup.md#pipx-cant-upgrade-reinstall-or-inject-into-cumulusci) |
| CumulusCI not found | `pipx install cumulusci --python "$(pyenv prefix)/bin/python3"` |
| SF CLI < v2 | `npm install -g @salesforce/cli` (NOT `brew install sf`) |
| SFDMU plugin missing/outdated | Auto-fixed by default (`auto_fix=true`). Manual: `sf plugins install sfdmu` |
| Node.js not found | **If nvm already has a Node** (`nvm ls`), run only `scripts/bash/update-toolchain.sh`, with the owner's OK: it installs Node and `sf` under it, then sets nvm's default to the exact version; a standalone `nvm install` first can move a floating default to a Node without `sf`. On a first-time setup, `nvm install 26` (the line pinned in `.nvmrc`), then the script. Other npm globals are listed, not moved. Don't run `nvm alias default` by hand |
| Robot Framework deps missing | Auto-fixed by default. Manual: `pipx runpip cumulusci install -r robot/requirements.txt` |
| Chrome/ChromeDriver missing | Install Chrome; `pip install webdriver-manager` |
| Chrome/ChromeDriver versions mismatch, a browser override has no `CHROMEDRIVER_PATH`, or an override path is not executable or does not run cleanly (wrong architecture, nonzero `--version` exit) | Install the matching driver and point `CHROMEDRIVER_PATH` at it, or fix/unset `CHROME_BINARY` / `CHROME_BIN` / `CHROMEDRIVER_PATH` |
| Robot step dies with "Unable to receive message from renderer" on a Setup page (managed workstations) | Chrome for Testing via `CHROME_BINARY` + `CHROMEDRIVER_PATH`; see `docs/guides/local-installation.md` → Chrome for Testing |
| Robot step dies with `StaleElementReferenceException` on an XPath lookup on a Lightning page, on any machine | ChromeDriver 158+ treats LWC synthetic shadow elements as detached. The browser opened without `Allow Synthetic Shadow Element References` (`ChromeOptionsHelper.py`): open it through `Open Browser For Setup` / `Open Browser For E2E`; see `docs/guides/local-installation.md` → Chrome for Testing |
| urllib3 < 2.6.3 (CVE) | `pipx runpip cumulusci install "urllib3>=2.6.3"` |

If `cci` stops on `This project requires CumulusCI version 4.10.1 or later` and upgrading
leaves it on 4.9.0, `validate_setup` can't run: CumulusCI's venv is on Python 3.14 or later,
which CumulusCI 4.10.0+ doesn't support. See
[the guide's entry](../../docs/guides/dev-environment-setup.md#this-project-requires-cumulusci-version-4101-or-later-and-upgrading-doesnt-help).

### `sf` or `node` not found in IDE / CI

**Cause:** `~/.zshenv` doesn't load nvm or put pyenv on PATH. Non-interactive
shells (IDE tasks, CI runners, Claude Code's Bash tool) don't source `~/.zshrc`.

**Fix:** Merge the `~/.zshenv` template's Homebrew, NVM and pyenv blocks from
`docs/guides/dev-environment-setup.md` §2, in its order: the NVM block finds
Homebrew's nvm through `brew`, which a non-login shell has only from the Homebrew
block (`~/.zshrc` needs only the nvm completion lines). Don't add an `nvm.sh`
source line of your own to `~/.zshrc` or `~/.zshenv`: without `--no-use`, nvm's
auto-use runs in every shell, and a line in both files loads nvm twice in an
interactive shell.

### "Org not found" or "auth failed" errors

CCI and `sf` CLI maintain **separate org registries** with different aliases.

| Tool | Alias Format | Example |
|------|-------------|---------|
| `cci` (`--org`) | Short alias | `beta` |
| `sf` (`--target-org`) | Project-prefixed | `rlm-base__beta` |
| Either | Username (always works) | `test-abc123@example.com` |

**Common mistakes:**
- Using CCI alias `beta` with `sf` CLI → **fails** (use `rlm-base__beta`)
- Using SF CLI alias `rlm-base__beta` with `cci` → **fails** (use `beta`)
- Using `org_config.access_token` as `--target-org` → **fails** + leaks secret

**In Python tasks:** Always use `self.org_config.username` for `sf` CLI
calls. Use `self.org_config.access_token` + `.instance_url` only for
direct REST API calls via `requests`.

```bash
# Find the right identifier
cci org list              # shows CCI aliases
sf org list               # shows sf aliases (rlm-base__* prefix)
cci org info beta         # shows username, instance URL
```

### `INVALID_AUTH_HEADER` / "Expired session" on a healthy scratch org

**Symptom:** every `cci` command that touches an org fails with
`INVALID_AUTH_HEADER` (or "Expired session"), even on a brand-new org — but
`sf data query --target-org USERNAME` reaches the same org fine.

**Cause:** CumulusCI 4.10.0 and earlier parse `sf org display` for the access
token, and sf CLI 2.136.8+ (the May 27, 2026 change, forcedotcom/cli#3560) **redacts** it. CCI sends a bogus header.

**Fix:** upgrade CumulusCI to **4.10.1 or later** (`pipx upgrade cumulusci`, then
`pipx runpip cumulusci install -r robot/requirements.txt`, since CCI's own pins
downgrade selenium), which falls back to `sf org auth show-access-token`. If your pipx CumulusCI was built on Python 3.10, `pipx upgrade` can't install 4.10.1
(it needs Python 3.11–3.13); rebuild it on a supported interpreter with
`pipx reinstall cumulusci --python "$(pyenv prefix)/bin/python3"`, then
`pipx upgrade cumulusci` (a reinstall keeps the version spec CCI was installed with, such as `cumulusci==4.10.0`) and the same
Robot reinstall, or `scripts/bash/update-toolchain.sh`. On pipx 1.21+, if the upgrade or reinstall fails see
[pipx can't upgrade, reinstall or inject into CumulusCI](../../docs/guides/dev-environment-setup.md#pipx-cant-upgrade-reinstall-or-inject-into-cumulusci). The repo no longer exports
`SF_TEMP_SHOW_SECRETS` for CumulusCI (`.envrc`, Docker, CI); a few scripts still set it on
their own `sf` calls. On an older CCI you can still set it for a one-off.
**Do not** delete or recreate the org — and never `cci org remove` a scratch org
(it deletes it).
Full guide, including how to remove a personal copy of the flag:
[cci-sf-cli-token-workaround.md](../../docs/guides/cci-sf-cli-token-workaround.md).

### `NonScratchOrgError` ("This command works with only scratch orgs")

**Symptom:** a scratch-only SF CLI command — most often `sf org create user`
(the `create_personas_sales_rep_user` task in `prepare_personas`), but also
`sf org generate password` — fails with `NonScratchOrgError` against an org you
created as a scratch org. Common on **Enterprise-Edition / "ent"** shapes
(e.g. `orgs/internal/ent-r1.json`).

**Cause:** an SF CLI bug — EE scratch orgs created via the DevHub API get
`"isScratch": false` written to the local auth file
(`~/.sfdx/<username>.json`) even though they are real scratch orgs (valid
`devHubUsername`, listed under `scratchOrgs` in `sf org list`). The CLI then
refuses scratch-only commands. CCI's own `org_config.scratch` is unaffected, so
**`prepare_rlm_org` self-heals** — `prepare_core` step 1 runs
`fix_scratch_org_identity` before any scratch-only CLI command.

**Fix (standalone, when running CLI commands outside the flow):**

```bash
cci task run fix_scratch_org_identity --org ent-r1   # sets isScratch=true (when false or missing) if devHubUsername is present
```

The task is idempotent (no-op when already correct) and only sets
`isScratch=true` (when it is false or missing) when the auth file has a
`devHubUsername` (so it never mis-tags a real non-scratch org).

---

## Constraints / CML Errors

<a name="constraints--cml-errors"></a>

Unresolved ESC associations (load qb-pcm before the model import), a non-admin's quote failing with
"Something went wrong while running configuration rules", and `manage_expression_sets` failing with
"Constraint version status update failed" are in
[`feature-and-transaction-errors.md`](references/feature-and-transaction-errors.md#constraints--cml-errors).

---

## Timeout Reference

| Operation | Default Timeout |
|-----------|----------------|
| Apex execution (`sf apex run`) | 300s (5 min) |
| UX metadata deploy | 600s (10 min) |
| Stamp commit deploy | 300s (5 min) |
| PSG recalculation (per attempt) | 300s |
| PSG retry delay between attempts | 120s |
| SFDMU record count query | 60s per attempt, 3 attempts, 5s apart |
| Pricing schedule repair | 6 × 10s polls |
| Row-lock retry backoff | 2s, 4s, 6s |
| GitHub Actions workflow | 120 min total |

---

## Diagnostic Commands

```bash
# Validate local setup
cci task run validate_setup

# Check org build info
sf data query -q "SELECT DeveloperName, RLM_Commit_Hash__c, RLM_Branch__c, \
  RLM_Build_Timestamp__c, RLM_Feature_Flags__c FROM RLM_Build_Info__mdt" --target-org rlm-base__beta

# Validate SFDMU datasets
python scripts/validate_sfdmu_v5_datasets.py

# Check billing structure
cci task run validate_billing_structure --org beta

# Query billing state
cci task run query_billing_state --org beta

# List decision tables with status
cci task run manage_decision_tables -o operation list --org beta

# List expression sets
cci task run manage_expression_sets -o operation list --org beta

# UX dry-run (assemble without deploy)
cci task run assemble_and_deploy_ux -o deploy false

# Clear source tracking corruption
rm -rf .sf/orgs/<org-id>/localSourceTracking

# Validate each CML model's shipped blob against its own ESC rows (no org needed)
cci task run validate_cml -o data_dirs "datasets/constraints/qb/Server2,datasets/constraints/qb/QuantumBitBundle"
```

---

## Live-Org Evidence Capture (RLM async / pricing / preprocess failures)

RLM async failures (Place Sales Transaction, preprocess, assetize, rating) leave their
root cause in **records, not stdout** — and that evidence is **destroyed by an account/
data reset**. So when a UI flow fails (e.g. "Preprocessing failed", "prices aren't
updated", an activation/repricing error):

1. **Capture before any reset.** Note the record id from the URL/UI, then query the
   error logs + async trackers + the record's calc state immediately:

```bash
# The actual failure reason (message + code + category)
sf data query --target-org $ORG -q "SELECT Category, ErrorCode, Severity, ErrorMessage, ConfiguratorErrorMessage, PrimaryRecordId, CreatedDate FROM RevenueTransactionErrorLog ORDER BY CreatedDate DESC LIMIT 15"
# Async job outcomes (PSTBaseJob/PSTPrice/PSTPersist/PreprocessOrder/AssetizationAsyncJob/QuoteToOrderJob)
sf data query --target-org $ORG -q "SELECT JobType, Status, ReferenceEntityId, CreatedDate FROM AsyncOperationTracker ORDER BY CreatedDate DESC LIMIT 25"
# The record's pricing/preprocess state (Order example)
sf data query --target-org $ORG -q "SELECT Status, CalculationStatus, ValidationResult, PreprocessingStatus FROM Order WHERE Id='<id>'"
```

2. **Interpret the signals.** `RevenueTransactionErrorLog.ErrorMessage` is usually the
   real reason; `CalculationStatus` is the pricing lifecycle; `ValidationResult != null`
   means "prices not current"; `AsyncOperationTracker.Status=Failure` pinpoints the failed
   async job. Settings/config live in metadata, not SOQL — retrieve them (see below), do
   not expect them in a query.

3. **Settings caution.** `sf project retrieve start -m Settings:RevenueManagement`
   decomposes org settings back into **existing** source paths (it can clobber
   `unpackaged/pre/1_settings/…` and other tracked copies). Retrieve to a throwaway, or
   `git checkout` the clobbered files afterward. Settings deploys **merge** field-by-field.

For the large-deal "Prepare for Activation" (reprice → preprocess → activate) flow
specifically — the `CalculationStatus` enum, the `ValidationResult` gate, async pricing
behavior, the `PreprocessingStatus` decode, and tax-skip — read
**`troubleshooting/references/large-deal-preprocess-reference.md`**.

---

## Validation Checks

Offline, no org needed:

```bash
cci task run validate_setup                          # local setup; read every Warnings line
python scripts/validate_sfdmu_v5_datasets.py         # after a data-plan fix: 0 Critical, 0 High
python scripts/ai/skill_manifest.py --check          # after editing this skill or its sub-files
python scripts/ai/analyze_agent_tooling.py check
```

Also review: a new fix recipe names a task or script that exists (`rg` it in `cumulusci.yml` and
`scripts/`), uses `<sf_alias_or_username>` with `sf` and `<cci_alias>` with `cci`, and links any
sub-file it adds from **Sub-files by domain**.

### Org read-back

A fix here is a write to the org, so confirm it landed; the task's success line is not the check.
The diagnostic queries above (Live-Org Evidence Capture, Diagnostic Commands) are reads and need none.

- **Decision table refresh, activate or deactivate** (`manage_decision_tables`, `refresh_all_decision_tables`).
  Wait for: the queued refresh to finish. Follow the `decision-tables` skill's **Org read-back**: the
  `DecisionTable` query for `Status`, `RefreshStatus` and the later sync stamp against the time of the
  write. `check_decision_table_freshness` alone is not enough (it skips inactive tables and reports
  Not comparable for some).
- **Data reload** (`delete_qb_rating_data`, `prepare_rating`, `insert_*` and `activate_*` tasks). Wait
  for: none; the activation tasks run Apex synchronously. Follow the `sfdmu-data-plans` skill's
  **Org read-back** for the plan's rows against its CSV. After a reload that fixed an overlap, also
  expect no duplicate Draft rows:
  `SELECT Product.StockKeepingUnit, UsageResource.Code, Status, COUNT(Id) FROM ProductUsageResource GROUP BY Product.StockKeepingUnit, UsageResource.Code, Status`
  must give one row per product and resource, each `Active` once `activate_rating_records` has run.
- **Expression set, constraint or plan activation** (`manage_expression_sets`, the
  `ProcedurePlanDefinitionVersion` update). Wait for: none (a record update is synchronous; a Connect reactivation is not, see
  `expression-sets` -> **Org read-back**; for constraints read the response body, which can say failed under
  HTTP 200). Query
  `SELECT Id, ApiName, IsActive, VersionNumber, Rank FROM ExpressionSetVersion WHERE ExpressionSet.ApiName = '<name>'`
  and `SELECT Id, DeveloperName, ProcedurePlanDefinition.DeveloperName, Rank, IsActive FROM ProcedurePlanDefinitionVersion WHERE ProcedurePlanDefinition.DeveloperName = '<plan>'`
  (the plan that references the set; the same `ProcedurePlanDefinition.DeveloperName` filter `tasks/rlm_create_procedure_plan_def.py` uses; `set_step_formula.py` `read_plan_states` reads the versions by Id from `ProcedurePlanSection`); expect exactly the versions you
  meant active to be `IsActive = true` (a cutover leaves the old and the new version both active, and the
  new one has the largest unique `Rank`) and every other version of that set `false`. If you deactivated a plan version for the deploy, compare its
  `ProcedurePlanDefinitionVersion.IsActive` with the state you recorded before (this repo leaves some plans
  inactive on purpose). Then run a
  constant-control transaction; a plausible number alone is not the check (see the plan section).
- **Metadata deploy fixes** (the sharing-rule deploy, the destructive-manifest deploy).
  Wait for: none. Re-run the failing step, or retrieve the component read-only into a scratch
  directory (`sf project retrieve start --metadata <Type:Name> --target-metadata-dir <tmp> --unzip --target-org <sf_alias_or_username>`) and compare it with the source you
  deployed. A destructive deploy is confirmed by the component being absent from that retrieve.
  Cannot be read back here: whether another user's access changed. Label that "unverified: human must
  read back".
