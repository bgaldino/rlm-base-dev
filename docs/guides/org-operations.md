# Org Operations

[Home](../../README.md) · [Documentation](../index.md) · [Local installation](local-installation.md)

How to connect a Revenue Cloud org and operate it: sign in, check it, build it and
troubleshoot it. For parallel scratch builds, see [Isolated Docker builds](isolated-docker-builds.md).

| You have | You can | Start at |
|----------|---------|----------|
| An org somebody else built, and an agent with the skill files only (`knowledge`) | Read and plan with most skills (each skill's Needs line says), and check the answers in the org's UI | [Get the skills](agent-skill-discovery.md) |
| Also the Salesforce CLI, signed in to that org; with Python and the repository's files as well, that is the full workstation setup (`workstation`) | Query the org and run the checks that need no CumulusCI | [Connect an org you were given](#connect-an-org-you-were-given) |
| A clone of this repository with the build toolchain: CumulusCI and SFDMU (`build`) | Everything on this page | [Local installation](local-installation.md), then [Quick start](#quick-start) |

Not sure which row you are in? Ask your agent to use the
[`setup-tiers`](../../skills/setup-tiers/SKILL.md) skill; it checks and tells you.

From [Quick start](#quick-start) down, every section uses `cci` commands and needs the
build toolchain (`build`), unless it says otherwise: run those commands from the root of a
clone, after the [installation and access prerequisites](local-installation.md#prerequisites).
Use a CumulusCI org alias with CCI commands; Salesforce CLI aliases are a separate
registry. Commands without `--org` use the default CCI org, so confirm it before running
a deployment.

- [Connect an org you were given](#connect-an-org-you-were-given)
- [Quick start](#quick-start)
- [Refresh or rebuild a released template org](#refresh-or-rebuild-a-released-template-org)
- [Build harness and TUI](#build-harness-and-tui)
- [Task examples](#using-custom-tasks)
- [Common workflows](#common-workflows)
- [PRM Network email](#prm-network-email)
- [Troubleshooting](#troubleshooting)

For the full sequence, read the [build-process guide](prepare-rlm-org-build-guide.md).
Use the generated [task reference](../../skills/cci-orchestration/references/tasks-reference.md),
[flow reference](../../skills/cci-orchestration/references/flows-reference.md), and
[feature flags](../../skills/cci-orchestration/references/feature-flags.md) for options,
flow definitions, and flag conditions.

## Connect an org you were given

To have your agent do this with you, ask it to use the
[`setup`](../../skills/setup/SKILL.md) skill: it installs only what is missing, asks before each
install, and tells you whether the org is production. By hand:

This needs the Salesforce CLI
([install page](https://developer.salesforce.com/tools/salesforcecli)) and the org's login
from whoever provisioned it. It needs no clone and no CumulusCI.

```bash
sf org login web --alias <sf-alias>
# For a sandbox, add --instance-url https://test.salesforce.com
sf org display --target-org <sf-alias>     # confirms the sign-in
```

The login opens a browser. Sign in there; never paste a password, token or auth URL into
an agent's chat.

**What you can do with the Salesforce CLI alone:**

- Open the org and query it: `sf org open --target-org <sf-alias>` and
  `sf data query --query "<SOQL>" --target-org <sf-alias>`.
- Give your agent the alias and ask for read-only work with a skill. Each skill's "Needs"
  line says what its steps use; the [example prompts](example-prompts.md) are grouped the
  same way.
- Run anonymous Apex from the
  [headless-org-operations](../../skills/headless-org-operations/SKILL.md) skill,
  which is written for a machine without this repository: it gives paste-ready snippets
  (refresh the Active decision tables, set the default app) to run with
  `sf apex run --file <file> --target-org <sf-alias>`. These write to the org; read the
  skill first.

**With Python and the repository's files as well** (a plugin install or a clone; no
CumulusCI), the scripts that go through the Salesforce CLI run too. For example, the
[decision table toolkit](../../skills/decision-tables/references/toolkit-scripts.md)
(`python3 skills/decision-tables/scripts/list_decision_tables.py --target-org <sf-alias>`), the
read-back check `scripts/verify_org_state.py`, and the
[transaction data harness](txn-data-harness.md) (which also needs the `requests` and
`PyYAML` packages). From a plugin install, run them as
[Running scripts from a plugin install](agent-skill-discovery.md#running-scripts-from-a-plugin-install)
describes.

**What needs the build toolchain (`build`):** every `cci` command on this page. That is
all of [Quick start](#quick-start) (creating a scratch org, deploying a build, the
`cci` post-spin commands for a
[Trialforce-spun org](#use-an-org-spun-from-a-trialforce-template), which says what has
another route, and the `cci` steps of [Verify your org](#verify-your-org)), the
[build harness](#build-harness-and-tui), the [task examples](#using-custom-tasks), the
[common workflows](#common-workflows) and most of [Troubleshooting](#troubleshooting).
Install it with [local installation](local-installation.md), or use the
[Docker image](../../docker/README.md), which carries it.

## Quick Start

Everything in Quick Start needs the build toolchain (`build`), except where a step says
otherwise.

A full build goes through the [build harness](#build-harness-and-tui). It creates the
scratch org, runs the `prepare_rlm_org` flow, records each step and can resume a failed
or interrupted build. An AI agent always builds through the harness
([AGENTS.md](../../AGENTS.md), DO NOT 10). A person can instead register the org with
`cci org scratch ent <alias>` and run `cci flow run prepare_rlm_org --org <alias>`, which
creates the org and builds it; that run can't resume, so after a failure it starts again
from the first step. Running tasks or flows on an org you already have is covered under
[Work with an existing org](#work-with-an-existing-org).

### Create a Scratch Org

Authenticate a Dev Hub first ([local installation, Step 10](local-installation.md#step-10--authenticate-with-salesforce)).
The scratch definitions in `orgs/` request Revenue Cloud features, so the Dev Hub must be
allowed to create orgs with them. A scratch org takes the release of its Dev Hub, and this
repository targets Release 264 (API v68.0): confirm the Dev Hub is on 264 first, with
`sf org display --target-org <devhub-alias>` (look at the API version; it shows the version your sf
config requests when `org-api-version` is set, so unset it for this check [inferred]). An earlier
release is not supported by this branch.

```bash
# Create the scratch org and build it (about 35 to 55 minutes).
# ent is the enterprise shape with the full Revenue Cloud feature set.
python scripts/build_harness/harness.py run --scenario ent-default --keep-orgs
python scripts/build_harness/harness.py report --run-id <run_id>
```

Run it from the root of your clone, with a Python that has PyYAML: see
[Before the first build](build-harness.md#before-the-first-build). The report printed at the end
names the run id and the new org's alias.

Use `ent-default` unless you need Developer Edition (`dev-default`); the scenarios are in
`scripts/build_harness/scenarios.json` and [`orgs/README.md`](../../orgs/README.md) compares
the shapes. The `orgs/internal/` shapes pin a Salesforce instance that a typical
Dev Hub cannot create orgs on; do not use them unless yours can. The flow the harness runs is
`prepare_rlm_org`. After the build ends, [verify the org](#verify-your-org).

**The org lasts one day.** Every scenario in `scenarios.json` except the two PDE
profiles (30) sets `days` to `1`, and
`--keep-orgs` only stops the harness deleting the org after a successful build; it does
not extend the lifetime. For an org you will work in for longer, copy the scenarios file,
raise `days` on the scenario and pass `--scenarios-file <copy>`; the
[build-harness skill](../../skills/build-harness/SKILL.md) has the recipe under
"Keep an org for a multi-day build". The Build Manager TUI defaults to 30 days.

### Work with an existing org

```bash
# Register the existing org if it does not yet have a CCI alias
cci org connect <cci-alias>
# For a sandbox, add --sandbox to the connect command

# Set default org (an SF CLI alias alone cannot be used here)
cci org default <cci-alias>

# Run an individual task or feature flow for that org
cci task run <task-name> --org <cci-alias>
```

Full builds always run through the harness. It normally creates a scratch org. A full build
against an org that already exists (rather than one the harness creates) is not a plain
`cci flow run prepare_rlm_org`: it follows the adoption path, with its
[adoption requirements](../../skills/build-harness/references/implementation-notes.md#adoption-pause-and-isolated-job-evidence).

### Replace a scratch org and rebuild

To replace a scratch org with a fresh full build (billing data included when applicable),
delete the old org, then run the harness again with a new run id. The harness creates the
new org, which lasts one day unless you use a scenarios file with a longer lifetime (see
[Create a Scratch Org](#create-a-scratch-org)):

```bash
# Delete existing scratch org (use the same alias you created it with)
cci org scratch_delete <org-alias>

python scripts/build_harness/harness.py run --scenario ent-default --run-id <new_run_id> --keep-orgs
```

Decision tables under `unpackaged/pre/5_decisiontables` are deployed by this flow. When a table is already Active and the repo carries a structural change to it, `deactivate_changed_decision_tables` (run just before `deploy_pre`) deactivates that table and deploys the change, which reactivates it; unchanged and non-structural redeploys apply in place. Permission set groups are recalculated only when they are in **Outdated** state; if all are already **Updated**, the recalc step exits without waiting.

### Use an org spun from a Trialforce template

A Trialforce-spun org already carries a finished build (the template was captured from
one), so **do not run `prepare_rlm_org` on it**. This is the usual case for someone who
was handed an org. Connect it, then run the post-spin checks. You need its login from
whoever provisioned it.

Which step needs what:

| Step | Needs |
|------|-------|
| Sign in (`sf org login web`) | The Salesforce CLI only |
| Register the org with CumulusCI (`cci org connect`, `cci org default`) | The build toolchain (`build`) |
| Rebuild the decision tables and the search index, then check them (`refresh_all_decision_tables`, `rebuild_search_index`, `check_org_readiness`) | The build toolchain (`build`) for these commands; see below for the parts that have another route |

**Without CumulusCI** you can sign in, open the org and do the same rebuild and check
from inside it. Ask whoever provisioned the org whether the post-spin checks were already
run. If they were not:

- **In the org.** A build with `utils` on (the default) puts two utilities on its Home page: **Decision
  Tables** (refresh the tables shown, and read each one as Fresh, Stale, Not comparable or
  Unknown) and **Catalog Index** (build the search index). The workshop's
  [environment check](workshop/block-0-environment-check.md#refresh-decision-tables-and-build-the-catalog-index)
  has the click path, and its [section 0.2](workshop/block-0-environment-check.md#02-verify-in-the-org)
  has the check. Refreshing needs an admin user: the
  refresh is refused without Modify All Data and Customize Application.
- **Decision tables with the Salesforce CLI.** With the repository's files,
  `skills/decision-tables/scripts/refresh_decision_table.py` queues a refresh for one table
  ([toolkit](../../skills/decision-tables/references/toolkit-scripts.md)). Without them, the
  [headless-org-operations](../../skills/headless-org-operations/SKILL.md) skill
  queues a refresh of the Active tables with anonymous Apex and gives a separate verify
  snippet; run it as a System Administrator, for the same reason. Neither covers the
  search index.

The `cci` commands below, `check_org_readiness` included, need the toolchain
([local installation](local-installation.md)). The note below about a table that still
reads Stale after a refresh is about the platform's choice of refresh type, so expect it
on these routes as well [inferred].

With the toolchain:

```bash
sf org login web --alias <sf-alias>
cci org connect <cci-alias>                            # separate registry; connect once per alias
cci org default <cci-alias>

# A spun org keeps the template's last decision-table sync and search index, not its own.
# Rebuild both, then check them (rerun the check after a few minutes if the index is not ready).
cci flow run refresh_all_decision_tables --org <cci-alias>
cci task run rebuild_search_index --org <cci-alias>
cci flow run check_org_readiness --org <cci-alias>
```

`check_org_readiness` is read-only. It reports each decision table's freshness, whether the
Product Catalog search index was built in this org and, with `billing` and either `qb` or `mfg` on, whether the filtered ledger
rules are Active with their filter rows (if not, run `activate_ledger_rule_filters`); add `-o check_decision_table_freshness__param1 strict
-o check_search_index_readiness__strict true -o activate_ledger_rule_filters__param1 check,strict` to make a not-ready result fail the command.
A table that reads Stale because its last full sync predates the org (the check prints "A full
refresh clears this; an incremental one does not") needs a full refresh, but nothing shipped here
can force one: every refresh task sends a non-incremental request, and the platform chooses the
type unless an admin turns on "Refresh Type Auto-Selection Override" (Setup, Decision Tables,
Settings), which hands the choice back to the request
[Repo: skills/decision-tables/references/lifecycle-and-refresh.md]. [Open: does a non-incremental
request then run full on a spun org? Settle it by turning the toggle on in a spun org, running
`refresh_all_decision_tables`, then `check_decision_table_freshness`.] In 264 a refresh within a day of the template's last full sync can run incremental and
leave the table Stale, so if it still reads Stale after the run above, rerun
`refresh_all_decision_tables` once more than 24 hours after the table's last full sync
[Repo: skills/decision-tables/references/lifecycle-and-refresh.md]. Full refreshes draw on hourly pools
(40 Standard, 60 Advanced), and a refresh response other than Queued fails the task once every
table has been tried, so do not loop the flow. Then continue with [Verify your org](#verify-your-org) from
step 3. A non-admin's first quote with configuration rules can fail on a cold constraint solver
until an admin has run the rules once; see the
[troubleshooting skill](../../skills/troubleshooting/SKILL.md) entry
"A non-admin's quote fails: Something went wrong while running configuration rules".

### Refresh or rebuild a released template org

For whoever maintains the **source org** that a Trialforce template is captured from. An org
spun from that template is a separate org: for one of those, use the section above.

When the repository moves on after a release, you can **refresh** the source org (deploy the
changes onto it) or **rebuild** it. The repository's own
[template instructions](../../orgs/tfid/README.md#the-tsotrue-build-cycle-input--output) describe
only the rebuild, and the refresh steps linked below have not been tried on a template. So a
rebuild is the default, and this section says when a refresh is worth considering. The points and
cut-offs are judgment, not measurements.

What matters most is what the repository has removed. A build never deletes a component because
the repository dropped it
[Repo: [git-commit-stamping.md](../features/git-commit-stamping.md#v1-compatibility-and-what-the-change-cost)],
so it stays in a refreshed org. No step here finds and removes such leftovers today. Only
[retired Apex classes](../../skills/troubleshooting/references/data-and-deploy-errors.md#deleted-apex-classes-still-on-an-already-built-org)
have instructions, and those are manual.

#### Step 1: check the starting point

```bash
python -m scripts.build_stamp read --target-org <sf_alias_or_username> --record all --json
```

Read the JSON, not the table: the table leaves out the state at the start of the build
[Repo: `scripts/build_stamp/__main__.py`]. Take the `Latest` record. **Rebuild, without listing or
scoring anything, unless all of these hold:**

- `run.flow` is `prepare_rlm_org`, and no newer record names another `git.commit`.
- `git.start_commit` is there and equals `git.commit`. If they differ, early steps ran other code,
  and neither commit describes the org.
- `git.dirty` and `git.dirty_at_start` are both `false`.
- `flags.tso` is `true`, and `truncated` doesn't list `flags`.
- `org.release` is the Salesforce release the target commit is for.
- The build's own report says it succeeded. The stamp can't show that: it is written before the
  last step [Repo: `cumulusci.yml`, `prepare_rlm_org`].

After a refresh, `Latest` reads `template_refresh` and has no `git.start_commit`. Accept it only with
the [record kept from that refresh](../references/template-refresh-or-rebuild.md#refresh-the-source-org).

#### Step 2: list what changed

Score the whole range once, not commit by commit:

```bash
git diff --no-renames --name-status <stamped_commit> <target_commit> -- . ':!*.md' ':!unpackaged/post_ux' \
  $(sed -n 's|^\([^#].*\)/$|:!\1|p' config/isolated-build-excludes.txt)
```

It hides only what never reaches an org: Markdown, `unpackaged/post_ux/` (generated again by each
build) and the folders in
[`config/isolated-build-excludes.txt`](../../config/isolated-build-excludes.txt), which isolated
builds run without. Everything else prints, `skills/` and `scripts/` included, because build tasks
run code from both.

- **It prints nothing:** leave the org alone, and don't score.
- **It prints anything:** score it, even if you think the change writes nothing. A needless score
  of 0 costs little, and a missed change costs a wrong template.
- **It is too long to read through:** rebuild. The score keeps only the worst change for each
  question, so it doesn't show many small ones adding up.

`D` marks a dropped path. `--no-renames` lists a rename as one path dropped and one added, because
the old component can stay in the org. Look inside changed files too, for an entry dropped from a permission
set, `config/access_catalog.yml` or a data plan.

#### Step 3: score it

**First, a setting that can't be turned off.** If the target needs one off and the source org has
it on, don't score: a refresh can't reach the target. Rebuild, after checking that the org you
build from has it off. Example: Timeline
([Help](../salesforce/264/help/articles/ind.collections_enable_timeline.htm.md)).

Otherwise give each question the highest score that any listed change earns. If you can't tell,
take the higher.

| Question | 0 | 1 | 2 |
|---|---|---|---|
| **Left behind:** what would stay that the repository dropped? | Nothing. *A new field* | Parts that don't run, can't be opened and give nobody access. *A class nothing calls* | Anything that runs, can be opened or gives access. *A trigger, an active flow, a permission set someone still holds* |
| **Order:** what must happen around the deploy, counting removal of the dropped parts? | Nothing; parts that deploy together don't count. *A new type with its fields* | One active thing is switched off and on again. *A structural change to an Active decision table* | Parts that refer to each other are changed or removed in turn. *A field that a context mapping reads* |
| **Data:** what happens to records? Assume they exist unless you queried and found none | Nothing | Rows are added, or seed rows get their new values. *An `Upsert` of a corrected price* | Values are deleted or stranded, or a dropped or re-keyed seed row stays as an extra. *Values in a retired field* |
| **Reach:** who meets the change without choosing to? | Nobody yet. *A type nothing uses* | Users of one optional feature or page. *The Collections page* | Anyone who signs in, or saves or prices a quote or order. *A quote line trigger* |
| **Settings:** does it change an org setting? | No. A feature flag is not an org setting | Yes, and it can be changed back. *A toggle the build turns off and on* | Yes, and it can't be turned off again, or you can't tell. *Turning on Timeline* |

| Result | Recommendation |
|---|---|
| 2 for **Left behind** or **Data** | Rebuild, whatever the total |
| Any other total of 5 or more | Rebuild |
| Any other total of 0 to 4 | Refresh, if you can rehearse it |

**Look in the org too.** A list of files doesn't show these. Score what you find under **Left
behind**, or under **Data** for seed rows:

| Look for | How |
|---|---|
| A retired flow with an Active version | `cci task run manage_flows --org <cci-alias> -o status Active` |
| A scheduled job for a retired flow | The `CronTrigger` query in [the harness read-back](../../skills/build-harness/SKILL.md#org-read-back) |
| Users who still hold dropped access; assignment steps only add [Repo: `tasks/access_catalog.py`] | Query `PermissionSetAssignment` for each dropped name |
| Seed rows the plan no longer has | Query the object for the dropped keys |
| A published site the change touches | Open it; its sender address can't change once it exists ([PRM Network email](#prm-network-email)) |

**Then carry it out.**
[Refreshing or rebuilding a template org](../references/template-refresh-or-rebuild.md) has the
steps for each route. Its
[worked example](../references/template-refresh-or-rebuild.md#worked-example) scores three real
changes: removing the Ramp Builder scores 8 (rebuild), a new metadata type scores 0 (refresh), and
a new guide isn't scored (leave alone).

**Proposed convention for removals.** A pull request that removes a deployed feature also ships
its cleanup for orgs that already have it: an optional step, never part of a default build, that
removes the parts in dependency order, does nothing when they are already gone, and was rehearsed
on a disposable org. Until a removal has one, its description lists the parts left behind, the
order to remove them in, the data they hold and the score above.

### Verify your org

Run these after a build, or after the post-spin checks above. Use the CCI alias. Steps 1
and 2, and the `cci` task in step 4, need the build toolchain (`build`). Without it, do
step 3 with `sf org open --target-org <sf-alias>`; the quote-to-cash runbook in step 4
runs with the Salesforce CLI, Python and the repository's files.

1. **The flow finished.** `cci flow run prepare_rlm_org` ends with `Ran prepare_rlm_org in <duration>` and
   exit code 0. A harness build prints a `Ran <flow> in <duration>` line per sub-flow instead, and ends with
   the run report: `status: success` and exit code 0. A failure prints the failing step and task; fix the cause (a network error is
   worth a plain retry) and run the same command again. The flow is built to be re-run, because the data
   plans upsert on their external keys; the per-plan READMEs name any exception
   ([data plans](data-plans.md)). A harness build is resumed with
   `harness.py resume --run-id <run_id> --scenario <scenario> --keep-orgs` instead.
2. **Decision tables and the search index are ready.**
   `cci flow run check_org_readiness --org <cci-alias>`. Steps 27 and 33 of the build queue the
   index build and the decision-table refreshes, and step 38 (`wait_for_org_readiness`) waits
   for both, so after a full build no table it waited on reads Stale (a table whose feature flag is off was never built and can still read Stale). After a partial run or a
   later load, a table can read Stale until its refresh finishes: after
   `cci flow run refresh_all_decision_tables`, `cci task run wait_for_org_readiness --org <cci-alias>` waits for that. It waits on the tables named in the flow's `refresh_dt_*` steps, the cost book table included; a table you mapped to a pricing recipe yourself is refreshed by the flow's `sync_pricing_data` step but not waited on until you add it, in `cumulusci.yml`, to the list of a `refresh_dt_*` step that runs for your flags. It passes a table whose refresh ended in `CompletedWithWarnings`, so check its log for "Refresh finished with warnings". A table reported `Not comparable` is not a failure: the check declined to guess, so compare it by hand if it matters.
   The search index line should read `Ready. FULL build completed`.
3. **The org opens and the data is there.** `cci org browser <cci-alias>` opens it. Look at
   Products, Price Books and Quotes; the default QuantumBit build loads the product catalog
   and sample accounts.
4. **A transaction completes (optional, writes records).** For a quote-to-cash check, follow the
   [quote-to-cash runbook](quote-to-cash-runbook.md), or run `cci task run verify_quote_to_cash --org <cci-alias>`.
   It leaves a posted invoice, credit memo and payment behind, so use a scratch or demo org.
   A run on a fresh default build reached `payment_applied` with one invoice, one credit memo and one
   payment applied, and ended `QUOTE-TO-CASH: pass` [Measured: 2026-11-28, 264, scratch].

### List Available Flows and Tasks

```bash
cci flow list
cci task list
```

## Build Harness and TUI

Use the local build harness to profile, resume, and report on `prepare_rlm_org`
runs across the standard `dev` and `ent` scratch org scenarios. A bare `run` builds
every scenario except the [profiles](build-harness.md#profiles) and, by default, **deletes each org after a successful build**. To build one
org and keep it, name the scenario and pass `--keep-orgs`:

```bash
python scripts/build_harness/harness.py run --scenario ent-default --keep-orgs
python scripts/build_harness/harness.py report --run-id <run_id>
```

A kept org still expires after its scenario's `days` (1 in the shipped
`scenarios.json`, 30 for the PDE profiles); for a longer-lived org pass `--scenarios-file` with a copy that sets a
larger `days`.

For a demo or a test run, an org made from a snapshot of an earlier build is much faster than a
full build. It does not verify the build: see
[Create an org from a snapshot](build-harness.md#create-an-org-from-a-snapshot).

For an interactive scratch org build manager, launch the Textual TUI from the
repo root:

```bash
./tui-cci
```

See [`docs/guides/build-harness.md`](../../docs/guides/build-harness.md) for the full
CLI/TUI workflow, run artifacts, resume behavior, and test commands.

### Using Custom Tasks

All custom tasks are automatically available via CumulusCI. Use them like any standard CCI task:

```bash
# List decision tables (includes UsageType)
cci task run manage_decision_tables --operation list

# Validate decision table lists vs org
cci task run manage_decision_tables --operation validate_lists

# Manage flows
cci task run manage_flows --org <org> -o operation list -o process_type Flow
cci task run manage_flows --org <org> -o operation activate -o developer_names MyFlow_One,MyFlow_Two

# Manage expression sets
cci task run manage_expression_sets --org <org> -o operation list -o status Active -o interface_source_type PricingProcedure

# Export a constraint model
cci task run export_cml --org <org> -o developer_name QuantumBitBundle -o version 1 -o output_dir datasets/constraints/qb/QuantumBitBundle

# Import a constraint model (with dry run)
cci task run import_cml --org <org> -o data_dir datasets/constraints/qb/QuantumBitBundle -o dataset_dirs "datasets/sfdmu/qb/en-US/qb-pcm" -o dry_run true

# Validate each model's shipped blob against its own ESC rows
cci task run validate_cml -o data_dirs "datasets/constraints/qb/Server2,datasets/constraints/qb/QuantumBitBundle"
```

For detailed examples and usage, see:
- [Decision Table Examples](../../docs/references/decision-table-examples.md)
- [Flow and Expression Set Examples](../../docs/references/task-examples.md)
- [Constraints Utility Guide](../../datasets/constraints/README.md)

## Common Workflows

### Full Org Setup

```bash
# Creates the scratch org (needs a connected Dev Hub) and runs the prepare_rlm_org flow
python scripts/build_harness/harness.py run --scenario ent-default --keep-orgs
```

### Skip UX Assembly

```bash
# Set ux: false under project.custom in cumulusci.yml first (flags are not -o options;
# revert the edit afterwards), then run the full build without assembling/deploying UX
# metadata (useful for isolated testing)
python scripts/build_harness/harness.py run --scenario ent-default --keep-orgs
```

### Assemble and Deploy UX Metadata

```bash
# Assemble all UX metadata and deploy (same as step 31)
cci flow run prepare_ux

# Dry-run only — inspect unpackaged/post_ux/ without deploying
cci task run assemble_and_deploy_ux -o deploy false

# Regenerate and deploy a single flexipage by full filename
cci task run assemble_and_deploy_ux \
    -o metadata_name RLM_Quote_Record_Page.flexipage-meta.xml

# Assemble only layouts (no deploy)
cci task run assemble_and_deploy_ux -o metadata_type layouts -o deploy false
```

### Deploy Specific Features

```bash
# Enable a feature flag in cumulusci.yml, then build a fresh org with it:
python scripts/build_harness/harness.py run --scenario ent-default --keep-orgs

# Or run the flow again on an org you already have:
cci flow run prepare_rlm_org --org <cci-alias>
```

### Prepare Constraints (with Data)

```bash
# Run the constraints flow; constraints_data defaults to true in project.custom
cci flow run prepare_constraints --org <org>
```

This will validate CML files, import the constraint models (Server2 and QuantumBitBundle with `qb`, RLM_MFG_GeneratorSet and RLM_MFG_Fuel_Cell with `mfg`), then deactivate and reactivate their versions so the rebuilt models take effect. See [Constraints Setup](../../docs/guides/constraints-setup.md) for flow details.

### Export a Constraint Model

```bash
# Export from a source org to a local data plan directory
cci task run export_cml --org <source_org> \
    -o developer_name QuantumBitBundle \
    -o version 1 \
    -o output_dir datasets/constraints/qb/QuantumBitBundle
```

See the [Constraints Utility Guide](../../datasets/constraints/README.md) for full export/import/validate documentation.

### App Launcher order

```bash
# Capture the order of the user that <sf_alias> signs in as, as a reference snapshot (writes templates/appMenus/base/; no deploy)
python scripts/sync_appmenu_from_user.py --target-org <sf_alias>

# Apply the App Launcher order (runs as step 2 of prepare_ux on all ux=true orgs)
cci flow run prepare_ux --org <org>

# Apply the App Launcher order only, without the rest of prepare_ux
# (reorder_app_launcher orders by its priority_app_labels option via Aura saveOrder; assemble_and_deploy_ux
#  does NOT handle appMenus, and AppSwitcher can't deploy via the Metadata API when the AppMenu contains
#  managed ConnectedApp/Network entries — the Trialforce case)
cci task run reorder_app_launcher --org <cci-alias>
```

### Load Product Data

```bash
# Load QuantumBit PCM data (products carry their image URLs)
cci task run insert_quantumbit_pcm_data
```

### Load Billing Data

```bash
cci task run insert_billing_data
# The load sets the filtered ledger rules Inactive; this gives them their filter rows and activates them
cci task run activate_ledger_rule_filters
```

The `prepare_billing` flow deploys Billing Settings in five steps: a three-step cycle (steps 1, 12 and 13) that configures ID-based fields and triggers auto-creation of the default invoice preview and document templates, then two steps (14 and 15) that create and select the email template, which the cycle doesn't create:

1. **Step 1** (`deploy_post_billing`): Enable billing toggles (`enableInvoiceEmailDelivery`, `enableInvoicePdfGeneration` = `true`) and set `billingContextDefinition`
2. **Step 12** (`deploy_billing_id_settings`): Set context mapping, DPE definition names, and record IDs via XPath transforms; disable invoice toggles (`false`)
3. **Step 13** (`deploy_billing_template_settings`): Re-enable invoice toggles (`true`) to trigger Salesforce auto-creation of default invoice preview and document templates
4. **Step 14** (`create_default_invoice_email_template`): Create the Default Invoice Email Template. Billing creates it only from the Setup toggle, never from a Metadata API deploy, so steps 12–13 leave Select Default Email Template empty
5. **Step 15** (`deploy_billing_email_template_settings`): Select it as `defaultEmailTemplate`

The ID fields (`defaultBillingTreatment`, `defaultLegalEntity`, `defaultTaxTreatment`) use XPath transform SOQL queries to resolve org-specific record IDs at deploy time. The `billingContextDefinition` must be deployed in step 1 (before step 12) because `billingContextSourceMapping` requires it to already be persisted.

For **QuantumBit** (`dro=true`, `qb=true`), `prepare_dro` uses one **qb-dro**
plan for scratch and non-scratch orgs. `insert_qb_dro_data` replaces
`__DRO_ASSIGNED_TO_USER__` in `FulfillmentStepDefinition.csv`, `User.csv`, and
`UserAndGroup.csv` with the target org's default user Name before loading. No
separate scratch-specific **QuantumBit** DRO plan is required.

With **Q3** on as well (`dro=true`, `qb=true`, `q3=true`), the flow then runs
`insert_q3_dro_data_scratch` on scratch orgs and `insert_q3_dro_data_prod` on
non-scratch orgs. Both load the same q3-dro plan, which only sets the Q3 products'
decomposition scope: the Q3 source org has no fulfillment design, so the step groups,
steps and scenarios on the org are the QuantumBit ones.

The Q3 data loads on top of the QuantumBit data. In every `prepare_*` flow the q3 steps run after
the qb steps they build on, only with both `qb` and `q3` on. A full build with `q3` on and `qb` off
stops at the flag check. Building past that check does not help: no Q3 data loads without `qb`.

`create_tax_engine` (`prepare_tax` step 1) needs the `RLM_MockTax` named credential. It ships in
`unpackaged/post_integrations`, which `prepare_integrations` deploys before `prepare_tax` whenever
`tax` is on, with or without `quantumbit`.

The Q3 products use the qb tax and billing designs, which `insert_tax_data` and
`insert_billing_data` load when `qb` is on. The q3-tax and q3-billing plans then only map the 78
Q3 products onto those policies. Billing on any build needs `tax=true`: qb-billing reads the legal
entities that qb-tax creates, and `deploy_billing_id_settings` resolves two qb-tax records, the
'Default Legal Entity - US' entity and the 'Default Tax Policy' treatment. An org built before
Q3 moved onto the qb tax and billing data carries q3's own tax and billing records
(with the Canada entity in USD) and can't be converted in place; build a fresh one.

In `prepare_dro` step 5 → `update_product_fulfillment_decomp_rules`, an Apex
update re-saves every decomposition rule. It was written for a Release 260 bug
(`ExecuteOnRuleId` not created on insert) that 264 no longer has.
That step runs whenever `dro=true`. See the
[generated flow](../../skills/cci-orchestration/references/flows-reference.md#prepare_dro)
for the complete sequence and conditions.

### Extract Rating Data

```bash
# Extract rating and rates data from an org
cci flow run extract_rating --org <org>
```

### Manage Decision Tables

```bash
# List all active decision tables (with UsageType)
cci task run manage_decision_tables --operation list

# Validate project list anchors against the org
cci task run manage_decision_tables --operation validate_lists

# Refresh all decision tables (full or incremental)
cci task run manage_decision_tables --operation refresh
# Or use the flow: cci flow run refresh_all_decision_tables
```
Decision table activate/deactivate and expression set version activation use CCI tasks only; the former SFDMU data plans for these have been removed.

## PRM Network Email

The tracked `unpackaged/post_prm/force-app/main/default/networks/rlm.network-meta.xml`
stores `rlm-network-sender@example.com` as its sender placeholder. Never commit an
org's real sender address to this file.

For the Experience Bundle deployment, `prepare_prm` runs `deploy_post_prm` when
`prm`, `prm_exp_bundle`, and `tso` are enabled. The task reads the existing Network's
sender address, which cannot change after the Network is created, and puts it in the
deploy package in place of the placeholder. It writes no repo file, so a deployment
that fails leaves the working tree as it was. Community creation precedes the deploy.

`deploy_post_billing_portal` does the same for the Billing Portal Network, and
`deploy_post_payments_site` sends the running user's username in place of the Payments
site's placeholder.

See the [task implementations](../../tasks/rlm_community.py) and the
[generated PRM flow](../../skills/cci-orchestration/references/flows-reference.md#prepare_prm)
for the full behavior and conditions.

## Troubleshooting

### Fixing a global pip install (headless robot tasks)

If you installed Robot Framework or SeleniumLibrary with `pip install` and got a warning about modifying the global environment:

1. Uninstall from the Python you used:
   ```bash
   python3 -m pip uninstall -y robotframework-seleniumlibrary robotframework selenium webdriver-manager
   ```
2. Install them into CumulusCI's environment so headless robot tasks can run. If you use **pipx** for CumulusCI:
   ```bash
   pipx runpip cumulusci install -r robot/requirements.txt
   ```
   For project-venv CCI, activate its venv and run `python -m pip install --upgrade -r robot/requirements.txt` instead.
3. Follow [setup validation for your CCI environment](local-installation.md#step-11--verify-the-full-setup). Robot and urllib3 auto-fixes target pipx only; venv users must install requirements in their venv and disable those auto-fixes. Once the org is ready, run the task to confirm end-to-end.

### Headless robot: Chrome/Chromium or ChromeDriver not found

Robot tasks run headless and require Chrome or Chromium plus ChromeDriver. Use the [validation command for your CCI environment](local-installation.md#step-11--verify-the-full-setup) to diagnose. Common fixes:

- **Chrome/Chromium missing:** Install per [Setup for headless robot runs](local-installation.md#setup-for-headless-robot-runs) (macOS: `brew install --cask google-chrome` or `brew install chromium`; Linux: `apt install chromium`). On managed workstations where stock headless Chrome crashes on Setup pages, use [Chrome for Testing](local-installation.md#chrome-for-testing-managed-workstations); `validate_setup` checks the Chrome/ChromeDriver pairing. The Docker image ships its own Chromium and ChromeDriver, so container runs need no install.
- **ChromeDriver missing:** Install webdriver-manager in the CCI environment (`pipx runpip cumulusci install webdriver-manager` for pipx, or `python -m pip install webdriver-manager` inside the CCI venv) so it downloads ChromeDriver at runtime, or install chromedriver on PATH (e.g. `apt install chromium-driver` on Debian/Ubuntu).
- **CI:** Set `CHROME_BIN` to the browser path (e.g. `/usr/bin/chromium`).

### Headless robot: "Unable to receive message from renderer" on Setup pages

Chrome launches and the driver connects, but the renderer dies when the Robot step loads a Salesforce Setup page. This has been seen on managed workstations with stock Chrome; the same build succeeds on other machines. (A different symptom, `StaleElementReferenceException` on an XPath lookup on any machine, comes from ChromeDriver 158+ and LWC synthetic shadow; the Robot resources handle it, see [Chrome for Testing](local-installation.md#chrome-for-testing-managed-workstations).) Install Chrome for Testing 157.0.8103.78 and point the Robot helpers at it with `CHROME_BINARY` and `CHROMEDRIVER_PATH`. Steps: [Chrome for Testing (managed workstations)](local-installation.md#chrome-for-testing-managed-workstations). Then rerun the failed step on the same org; a Robot step failure does not require a new org.

### Document Builder: "Timeout value connect was &lt;object object at ...&gt;"

This is a Selenium 3.x / urllib3 2.x compatibility issue. Selenium 3.x passes `socket._GLOBAL_DEFAULT_TIMEOUT` (a sentinel `object()`) to `urllib3.PoolManager`, which urllib3 2.x rejects. This project requires `selenium>=4.10`, which does not have this issue — if you see this error, an older selenium may still be installed in the environment running CCI. A `pipx upgrade cumulusci` can cause this: CCI 4.11.0 declares `selenium<4`, so the upgrade moves selenium back to 3.141.0. For pipx, put the repo's selenium back:

```bash
pipx runpip cumulusci install -r robot/requirements.txt
```

For project-venv CCI, activate the venv and run `python -m pip install --upgrade -r robot/requirements.txt` instead. Then re-run the Document Builder task or flow.

### CumulusCI Not Found

CumulusCI is part of the build toolchain. You can start on an org you were given without
it: see [Connect an org you were given](#connect-an-org-you-were-given). Each skill's
Needs line says whether a step asks for it.
To install it, follow [local installation, Step 7](local-installation.md#step-7--install-cumulusci),
then check with `cci version`.

### SFDMU Not Found or Outdated

SFDMU v5.6.4 or later is required. Install it per
[local installation, Step 9](local-installation.md#step-9--install-sfdmu-plugin-v564);
`sf plugins list` shows the installed version. The `validate_setup` task checks SFDMU and
updates it when `auto_fix=true` (the default):

```bash
cci task run validate_setup
```

### SFDMU Duplicate Records on Re-run

If you see duplicate records after reloading data, verify SFDMU v5.6.4 or later
and review the plan's operations and its required task/flow sequence. A compatible
plugin does not make every plan safe to rerun: Insert operations can duplicate
rows, and delete-and-reinsert plans can fail when live records block deletion.
See the [data-plan reloading guidance](data-plans.md#sfdmu-data-plans) and the
per-plan README before another run.

### Permission Set Groups stuck Outdated / Updating

- After assigning permission set licenses or deploying PSG metadata, the platform may queue recalculation. The `recalculate_permission_set_groups` task waits with an initial delay, polls for Updated status, and retries with a delay on timeout (see `initial_delay_seconds`, `retry_count`, `retry_delay_seconds`, `post_trigger_delay_seconds` in `cumulusci.yml`). If you still hit timeouts, increase those options or run the flow again once the org has finished recalculating.

### Permission Errors

- Ensure your Salesforce user has appropriate permissions
- For scratch orgs, ensure Dev Hub is enabled
- Check org access: `sf org display`

### Deployment Errors

- Check feature flags in `cumulusci.yml` match your org's capabilities
- Review deployment logs for specific error messages
- Some features require specific licenses (e.g., Einstein, CLM)

### Constraint Import Errors

- **MALFORMED_QUERY**: Product names with special characters (single quotes, backslashes) can cause SOQL issues. The CML utility automatically escapes these, but if you encounter this error, check that you're using the latest `tasks/rlm_cml.py`.
- **NOT_FOUND for ExpressionSetConstraintObj**: The target org may not have the RLM Constraints feature enabled. Enable it in Setup before running the import.
- **Could not resolve ReferenceObjectId**: The target org is missing products or PRC records that the constraint model references. Ensure the product data plan (e.g., `qb-pcm`) has been loaded first.
