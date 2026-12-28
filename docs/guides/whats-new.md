# What's New

[Home](../../README.md) · [Documentation index](../index.md) · [Skill catalog](../../skills/README.md)

A living page: newest release first. Each section lists what changed for people who already know
the previous release. For the full history, see the repository's commit log.

## After 264.14 (not yet tagged)

Scope: what changed on `main` after the `264.14` tag in how you get and use the skills, the new `utils` flag, the `approvals` flag, builds without the QuantumBit brand, the check on contradicting feature flags, the Badger brand, the manufacturing core, data, document templates, rebates and guided selling, guided selling for the sales rep persona, some changes to the build's step order, access to the Receivables Management app, the journals a sample invoice line gets, the generator set's terminal housings and generator lines, the product configurator on a default build, and how a build is stopped.
Other changes since the tag are in the commit log until the next release section is written.

### Highlights

- **Start with no clone.** Three install routes need no clone: a zip of the
  skill folders, the `npx skills add` installer, and a plugin (Claude Code and Codex). The [install guide](agent-skill-discovery.md) has the commands, what
  each route carries and what has been verified. The plugin has been tried in Claude Code
  and the Codex CLI; the zip in Claude Code, Codex and GitHub Copilot; the
  installer in a clean container, where the GitHub Copilot CLI listed every skill, and per
  project, where Claude Code and Codex did. Those runs predate the move to `skills/` below; the
  guide lists [what has been checked since](agent-skill-discovery.md#since-the-move-to-skills).
- **Every skill says what it needs.** A "Needs" line under each skill's title, and a Needs
  column in the [skill catalog](../../skills/README.md), name the setup a skill
  asks for: the skill files only (`knowledge`), a Salesforce MCP Server connector on a
  prepared org (`mcp`), the Salesforce CLI, Python and the repository's files
  (`workstation`), or a clone with the build toolchain (`build`).
- **A skill that tells you what you can run.** `setup-tiers` checks which of those setups
  you have, lists the skills you can use, and names the next step for each one you lack.
  It installs nothing and signs in to nothing.
- **Some skills say what the org must hold.** Under its Needs line a skill can carry an
  **Org needs** line that points to its `references/org-needs.md`: things in the org that its
  commands and scripts read, call or depend on, each with where it comes from and the
  read-only queries that show whether it is there. It is a spot check to run before the
  skill's first command, not a list of everything the skill touches. The first skills to
  carry one are `txn-data-harness`, `promotions` and `document-generation`, and `setup` says
  when to run the queries. A skill with no such line has not been checked for this, unless
  its front matter says `org_needs: "none"`. The needs are defined once, in
  `config/org_needs.json`.
- **Building an org is now the advanced path.** The setup guides start from an org you were
  given: [connect it](org-operations.md#connect-an-org-you-were-given) with the Salesforce
  CLI alone. [Local installation](local-installation.md) and the
  [Docker image](../../docker/README.md) are for people who build orgs or contribute.

### New and expanded skills

| Skill | What it covers | Status |
|---|---|---|
| [setup](../../skills/setup/SKILL.md) | Connecting an org with the Salesforce CLI, installing only what is missing (asking first), and one read-only check | New |
| [setup-tiers](../../skills/setup-tiers/SKILL.md) | Which setups a person has, which skills they can use, and the next step for a missing setup | New |
| [billing-payments](../../skills/billing-payments/SKILL.md) | Payments, credits, write-offs, period close and the ledger, split out of billing-operations | New |
| [product-catalog-loading](../../skills/product-catalog-loading/SKILL.md) | Loading a catalog, editing it in an org, browsing and qualification changes, the search index and product deep clone, split out of product-catalog-modeling | New |

### Behavior changes and things to know

| Change | What to do |
|---|---|
| The skills moved from `.cursor/skills/` to `skills/`, with no skill renamed | Change scripts, notes and bookmarks that name the old path. Nothing is left at the old path: a script or a web link to a file on `main` there no longer resolves |
| `billing-operations` now covers schedules, invoicing and tax; payments, credits, write-offs, period close and the ledger moved to the new skill `billing-payments`, with the files `payments-and-credits.md` and `accounting.md` | Ask for `billing-payments` by name in saved prompts, and change notes and bookmarks that link those two files: nothing is left at the old path |
| `product-catalog-modeling` now covers the design of a catalog and how reps browse it; loading, record edits in an org, browsing and qualification changes, the search index and product deep clone moved to the new skill `product-catalog-loading` | Ask for `product-catalog-loading` by name in saved prompts. The files `catalogs-and-loading.md` and `discovery-and-clone.md` keep their place and point to what moved |
| A zip holds the skill folders and the license, and an installer copy the skill folders: neither has `scripts/`, `docs/`, `datasets/` or `AGENTS.md` | Read a file a skill names on GitHub, or use the plugin or a clone when a step runs a script |
| A plugin install is a copy of the whole repository in the client's plugin cache (in Claude Code, replaced on update) | Run scripts from your own folder, not the install folder ([how](agent-skill-discovery.md#running-scripts-from-a-plugin-install)) |
| The new `utils` flag (on by default) controls the optional demo and admin tools in `unpackaged/post_utils` and their permission sets, whatever `quantumbit` or `tso` says | Nothing for a default build. A build with `quantumbit` and `tso` off now gets the tools, the Account page's Add Usage and View Usage tabs among them; set `utils: false` to leave them out |
| With `utils` off, the quote-to-opportunity sync and renewal-close flows are absent, so activating an order no longer updates its opportunity from the quote or closes a renewal opportunity; Asynchronous Opportunity Sync is not turned on; the contract and asset flows in Revenue Settings are left as they are; and the account reset, usage, Home page, quick quote and renewal actions are not on the pages | Keep `utils` on where people order from renewal quotes or run the demo scripts. `asset_lifecycle_actions` needs it on |
| What the build itself uses (the build stamp type, the readiness check's class, the bulk decision table refresh flow) moved to `unpackaged/post_build_support`, which every build deploys, and every build now ends with the readiness wait | Run `deploy_post_build_support`, not `deploy_post_utils`, before `check_decision_table_freshness` or `deploy_post_commerce` on an org this repository did not build |
| The `approvals` flag (on by default) now works by itself: it no longer needs `quantumbit` | Nothing for a default build. A build with `quantumbit` off now gets the quote approval (fields, flows, **Submit for Approval**, the approval level steps in the default pricing procedure, and `RLM_Approvals` for the running user and the sales rep persona); set `approvals: false` to leave it out |
| With `approvals` off, no page, permission set or partner site page names an approval field or flow | Nothing for the users the build assigns: with `approvals` on, they keep the field access they had. The approval field grants left `RLM_QuantumBit_Sales_Representative` and the template org's copy of `RLM_QuantumBit`, so give `RLM_Approvals` to anyone else you assigned either set. Edit on the quote's approval status is now in a new set, `RLM_ApprovalStatusEdit`, which a template build assigns to the running user |
| A build with `personas` on and `docgen` off no longer fails when it deploys the personas | Nothing for the users the build assigns: with `docgen` on, the sales rep persona user now also gets `RLM_DocGen` and keeps the field access it had. Read on the account name, sales rep name and seller fields of the quote left `RLM_QuantumBit_Sales_Representative`, so give `RLM_DocGen` to anyone else you assigned that set. On an existing org, run `prepare_personas`, not only `deploy_post_personas`, or the persona user loses that access |
| With `personas` on, the `RLM Sales Representative` profile has a page layout for Price Book and Contact. Without one, a lookup to a price book showed such a user an error in a flow, and one to a contact did too | Nothing for a new build. For an existing org, set the flags it was built with in `cumulusci.yml` and run `cci task run assemble_and_deploy_ux -o metadata_name "RLM Sales Representative.profile-meta.xml" --org <cci_alias>`. It deploys that profile only, and replaces every setting the file holds: layouts, apps, tabs, and class and object access. The file names the platform's own `Contact Layout` and `Price Book Layout`, which this repository does not ship. If one was renamed or deleted in the org, expect the deploy to fail: put the name of the org's layout into your copy of `templates/profiles/base/RLM Sales Representative.profile-meta.xml`, and run it again |
| With `billing_ui` on, as by default, the **All Invoices** tab of the Order page now lists the invoices made from the order's billing schedules. It stayed empty: the page layout lacked the platform's All Invoices list, and the page showed it with a component that does not support it [Measured: 2026-12-27, 264, scratch] | Nothing for a new build. For an existing org, set the flags it was built with in `cumulusci.yml`, then run `cci task run assemble_and_deploy_ux -o metadata_name "Order-RLM Order Layout.layout-meta.xml" --org <cci_alias>` and `cci task run assemble_and_deploy_ux -o metadata_name RLM_Order_Record_Page.flexipage-meta.xml --org <cci_alias>`. Each deploys that one file and replaces the org's own, with any edits made there |
| `quantumbit` is now only the QuantumBit brand. With it off and the other flags at their defaults, a build has the same data, tools and approvals and a page for everything the app opens, without the QuantumBit theme, the demo setup guide on the Home page, the flow that sets an opportunity's currency from its account, the CALM delete permission set, the rest of `unpackaged/post_quantumbit` that no build step uses, and the Lightning preview setting that brand turns on | Nothing for a default build. Set `quantumbit: false` for an org with your own brand; the logos are then plain grey placeholders. `asset_lifecycle_actions` still needs `quantumbit` |
| Every brand now gets the same Account page, the one QuantumBit builds had. A build with `quantumbit` off gains the Suspend Billing, Resume Billing and Create Credit Memo actions; the settlement card, billing profiles and debit memos on the Billing tab; and a Slack tab. The account's fields move from the side to the Details tab, where a second activity panel was; contracts move to the Assets tab and saved payment methods to the Billing tab. With `payments` on, such a build also gains Preview Invoices; with `payments` off, it gains Reset Account (with `utils` on), and the Rates and Grants sub-tabs become one | Nothing for a default build: its page is the same. One thing changes when you write an org's pages back to the templates: if a component that a patch places right after or before another one is no longer there, because it was moved or something was added between the two, the write-back stops and changes nothing. An example is the Payments sub-tab on this page, dragged before Invoices. [Change the place in the patch](../features/dynamic-ux-assembly.md#patch-yaml-auto-update) to keep the org's order. With `payments` off, a QuantumBit build's Billing tab no longer has the Payments sub-tab. For an org already built with `quantumbit` or `payments` off, set the flags it was built with in `cumulusci.yml`, and `utils` off if the org does not have the components of `unpackaged/post_utils`. Then run `cci task run assemble_and_deploy_ux -o metadata_name RLM_Account_Record_Page.flexipage-meta.xml --org <cci_alias>`. It deploys that page only, under the name it already has, and overwrites changes you made to it in the org. Do this, and then a full `assemble_and_deploy_ux -o deploy false`, before you capture that org's changes and write them back to the templates (`apply-drift`): with its old page, that stops, or replaces the shared page |
| With `billing` on, the Settlements & Adjustments card on the Account page's Billing tab is there only for a user with billing access: one of the permissions that come with the platform's billing permission sets, or View All Data. For a user who cannot read invoices, the sales rep persona among them, it never finished loading. Parent Account is in the details once, not twice | Nothing for administrators and for users with a billing permission set. A user who reads invoices only through `RLM_BillingUI`, a stock profile, or a Commerce or Order Management permission set no longer sees the card: assign a billing permission set. For an existing org, set the flags it was built with in `cumulusci.yml` and run `cci task run assemble_and_deploy_ux -o metadata_name "RLM_Account_Record_Page.flexipage-meta.xml" --org <cci_alias>`, which replaces that page |
| The Contract page lists the contract's files: **Notes & Attachments**, at the bottom of the Related tab, as on the Quote page. Before, no list on that page showed a file attached to the contract, such as a manufacturing price contract | Nothing for a new build. For an existing org, set the flags it was built with in `cumulusci.yml`, then run `cci task run assemble_and_deploy_ux -o metadata_name RLM_Contract_Record_Page.flexipage-meta.xml --org <cci_alias>`. It deploys that page only and replaces the org's own, with any edits made there |
| The sales rep persona can now use the managed assets list on the Account page's Assets tab, and so reach Amend, Renew and Cancel there. The list showed an error, because that user could not read one field it filters on, `AssetRelationship.RelatedAssetRole`. `RLM_QuantumBit_Sales_Representative` now grants read on it | Nothing for a new build. For an existing org, run `cci task run deploy_post_personas --org <cci_alias>`; users with the set get the field at once. If the org has `docgen` and its sales rep user does not have `RLM_DocGen` yet (builds up to `264.14`), also run `cci task run assign_permission_sets -o api_names RLM_DocGen -o user_alias salesrep --org <cci_alias>`: that deploy removes the quote's account name, sales rep name and seller fields from `RLM_QuantumBit_Sales_Representative` |
| A build now checks its feature flags against each other first (`config/flag_rules.yml`) and stops if it could not finish with them, for example `billing` on with `tax` off, or `ux` on with `billing` off. It also warns about some combinations where a flag that is on does nothing, or only part of its work. The harness and the Build Manager check before they create an org; a bare `cci flow run prepare_rlm_org` checks as its first step | Nothing for a default build. See [Contradicting flags](build-harness.md#contradicting-flags) for the check on its own and the override. A build with `q3` on and `qb` off is refused too (next row) |
| The `q3` flag now adds the Q3 data to the QuantumBit data. Before, the Q3 plans loaded only with `qb` off, so `q3` with `qb` on loaded nothing extra | Nothing for a default build (`q3` is off). To get the Q3 products, set `q3: true` and keep `qb` on. There is no Q3-only build any more: with `qb` off no Q3 data loads, and the flag check stops the build |
| Every build with `analytics` on now turns on Data Pipelines, whatever its brand. Before, only a build with `quantumbit` on did, so on any other build the org refused the usage summary jobs with an access error. The setting (`sonicEnabled`) is no longer part of `deploy_quantumbit`: it has its own bundle, `unpackaged/post_analytics_settings`, and task, `deploy_post_analytics_settings`, step 19 of `prepare_quantumbit`, which every build runs. A build with `analytics` off does not deploy it: earlier, when the setting was still part of `deploy_quantumbit`, the platform refused it on such a build and that step failed (not measured again since). Such a build now prints a warning if `rating` is on, because its usage summary jobs will be refused | Nothing for a default build. For an org built with `analytics` on and `quantumbit` off, or where you run `deploy_quantumbit` by hand for that setting, run `cci task run deploy_post_analytics_settings --org <cci_alias>` |
| A build with `analytics` off now assigns the build user the CRM Analytics Plus license too. Without it the org refused the core groups `RLM_RCB` and `RLM_RMI`, and `deploy_post_billing` failed. The flag still gates turning on CRM Analytics and Data Pipelines | Nothing for a default build. An org without that license cannot be built by turning `analytics` off |
| `python scripts/qb_usage.py orchestrate` and `python -m scripts.txn_data_harness.cli rate` read the org before they send any Apex: for the class `RLM_UsageOrchestrationController` (from the optional tools, so absent with `utils` off) and for the flow they start | Nothing on an org that has both. Where a read does not find one (it is not there, or the running user cannot see it) the command now names it, starts nothing, and exits 3 (`orchestrate`) or 1 (`rate`); before, a missing class was an Apex compile error and a missing flow a failed Apex run. A read that fails, a flow with no active version, or a namespaced `rate --flow-name` the read does not find is reported and the command carries on |
| `python scripts/qb_usage.py orchestrate` no longer reports a stall (exit 2) while a job is still running. When no journal moves it waits for the job, up to the new `--max-wait` (15 minutes from the start by default), then exits 1 and names the jobs still running. An exit 2 now also says whether orchestration runs are paused or a job failed | A script that treats exit 1 as "check again" needs no change. Allow for a longer run before an exit 2, and raise `--max-wait` for a large usage load |
| The build harness has named profiles, such as `ent-no-brand`, `ent-baseline`, `cdo-template` and `ent-badger`, and a `profiles` command that lists them | Build one by name: `python scripts/build_harness/harness.py run --scenario <profile> --keep-orgs`. A run without `--scenario` does not build them |
| Stopping a build now lets the running step clean up. Before, cancelling or leaving the Build Manager (`./tui-cci`), a plain `kill` of the harness or closing its terminal during a data load could leave the org's access token in that plan's tracked `export.json`, and the load could go on writing to the org. Data loads now also run in a temp copy of their plan, so the token is never in the checkout, not even when a load is killed. SFDMU's `source/`, `target/` and `reports/` are still put beside the plan | If you ever stopped a build in one of those ways, run `git grep -l accessToken -- datasets/sfdmu` in that checkout. It should print nothing. Do not commit a file it lists: undo it with `git restore`, or set its `orgs` to `[]` by hand if you had edited it. If such a file was already committed or shared, end the session it belongs to. The Build Manager now takes up to about 30 seconds to close during a build. See [Resume Behavior](build-harness.md#resume-behavior) |
| `scripts/build_pde_dev_r1.sh` builds a PDE org through the build harness, from a new `pde` profile, so an interrupted build can be resumed. It no longer edits `cumulusci.yml` | Resume with `scripts/build_pde_dev_r1.sh resume <run-id>`. `SHAPE` takes `tfid-pde` (default; on 264 its build stops at step 3) or `dev-r1`. The script stops if `ORG` or `FLOW` is set: use `RUN_ID`, or a copy of the scenarios file passed as `--scenarios-file` ([PDE org build](../../skills/pde-org-build/SKILL.md)) |
| Two content assets were renamed: `RLM_QuantumBit` is now `RLM_Brand_Logo` (the logo on the quote document page), and `RLM_quantumBit_logo_sq` is now `RLM_Brand_Logo_Square` (the Revenue Cloud app logo). The static resource `RLM_quantumBit_logo_sq`, which product images use, and the permission set `RLM_QuantumBit` keep their names | If your own page, app or theme names one of the two old assets, change it to the new name: a new org does not have the old ones. An existing org keeps them, but needs the new ones before you redeploy document generation or the pages: run `deploy_quantumbit` if it has the QuantumBit brand, otherwise `deploy_post_brand_placeholders`, never both. Whichever image is deployed first stays: on an org that has the grey placeholders, deploying a brand later does not change the logos. The two assets have to be deleted first, and deleting them while a page and the app name them is not measured, so a new build with the brand on is the sure way ([your own logos](lightning-themes.md#brand-images-with-neutral-names)) |
| The product images the `qb` data names moved from `unpackaged/post_quantumbit` to `unpackaged/post_qb_images`, which deploys when `qb` is on | On an existing org, run `deploy_post_qb_images` where you ran `deploy_quantumbit` for the product images |
| The mock integrations (the external and named credentials that tax, DRO and Contracts AI use, and the `DRO_Integrations` permission set) moved from `unpackaged/post_quantumbit` to `unpackaged/post_integrations` | To set the AWS account id for Contracts AI on an existing org, run `deploy_post_integrations` where you ran `deploy_quantumbit`, with `RLM_AWS_ACCOUNT_ID` set as before |
| The build assigns the permission sets of `unpackaged/post_utils` in one step for the running user (`prepare_quantumbit` step 5) and one for the sales rep persona (`prepare_personas` step 9), not one step per set. The same users get the same sets | Nothing for a build. `prepare_quantumbit` steps 6 to 11 and 14 and `prepare_personas` steps 12 to 14 are gone, with their `ps_*` lists in `cumulusci.yml` (`ps_utils` and `ps_utils_persona` replace them), so change anything of yours that names one |
| The build starts the product search index build earlier: `rebuild_search_index` is now the last step of `prepare_pricing_discovery`, which runs before the personas, pages and sample accounts, not a step of its own near the end (34). The wait at the end of the build still covers it. Steps 35 to 38 keep their numbers | If you added a step after step 27 that loads or changes products, move it before step 27, or run `rebuild_search_index` after it. Running `prepare_pricing_discovery` on its own now also starts an index build |
| The build adds the approval steps to the default pricing procedure when it first activates it, instead of deactivating and reactivating it afterwards. Step 18 of `prepare_rlm_org` is now `apply_context_approvals` and step 19 is `activate_and_deploy_expression_sets`; `prepare_approvals_pricing` is no longer in the build. The other steps keep their numbers. The build should be shorter by that second activation; this has not been measured | Nothing for a build. If you skip or configure `prepare_approvals_pricing` in your own copy of `prepare_rlm_org`, change that. On an org already built, `prepare_approvals_pricing` still adds the steps (with the flag on, after `prepare_approvals`). If you run `activate_and_deploy_expression_sets` yourself with `approvals` on, run `apply_context_approvals` first, or pass `-o apply_overlay false` to leave the steps out |
| `apply_expression_set_overlay` and `apply_approval_flags_overlay` now refuse two kinds of overlay that they used to accept: one that removes, moves or adds steps so that a group the version already has is left empty, without its list filter, or with only its list filter; and one whose `addVariables` declares a variable that a step in its own `addSteps` produces. Before, the tasks went on to deactivate the version and only then sent the change; the org refuses each of the three kinds of group, and the version stayed switched off. `validate_expression_set` (the task and the script) now reports the second kind too. The toolkit's `apply_expression_set_overlay.py` had both checks, but its group check looked only for a group left empty and did not see steps moved in or out: it now uses the same rules | Nothing for the overlays in this repository: none is of either kind. In your own overlay, leave each group a list filter and at least one step after it, or remove the group with its steps; and leave a step's output out of `addVariables` |
| The same tasks and `apply_expression_set_overlay.py` now also refuse, before any write: a list group that the overlay adds without a list filter and a step after it; a group with a step before its filter, a second filter or a gap in its step numbers; and an `addVariables` entry for a variable that a step of the target version writes. The org refuses each of these and leaves the version switched off. `validate_expression_set`, which reads no org, warns about such an added group, and so does `export_expression_set_overlay.py`, which then writes no file unless you pass `--allow-warnings`. A value of the wrong kind in the steps and variables of an overlay or a definition, for example `removeSteps` that is no list, is now an error that names the place; before, it could stop the command with a Python error | If you copied the example in the [overlay README](../../datasets/expression_set_overlays/README.md), add a condition to its filter and a step after it, as the example now has: an org refuses the old one |
| The module `tasks/expression_set_schema.py` is gone. The build's tasks use the expression-sets skill's validator, which held the same code | If your own script imports it, put `skills/expression-sets/scripts` on the Python path and import `expression_sets._schema` |
| The readiness wait at the end of a build (`wait_for_org_readiness`, and `wait_for_snapshot_org_readiness` for an org from a snapshot) checks every 10 seconds, not every 30. Its 20-minute limit is unchanged | Nothing. Pass `-o poll_seconds 30` to a task run for the old interval |
| The `qb` billing data keeps one invoice line ledger rule of priority 1 Active. Before, three posted every US invoice line, so a line got three debit and credit pairs of journals; now it gets one | Nothing for a new build. On an existing org, see the next row. Journals already posted stay as they were |
| The `qb` billing data shows deferred revenue again. On the US entity, a subscription billed in advance credits 2200, a recurring service billed in advance 2210, any other service 4200, and everything else 4100; voids, and credit memos made from an invoice, reverse the same accounts. It shows how billing posts to the ledger; it is not revenue recognition | Nothing for a new build. After you load the billing plan again, run `activate_ledger_rule_filters`: the load sets the filtered rules Inactive. For an existing org, follow [On an org built earlier](../../skills/billing-payments/references/accounting.md#the-filtered-rules) |
| `activate_ledger_rule_filters` also sets an org's own Active copies of `USD Invoice Line Hardware`, `USD Invoice Line Journal Entry Rule - SaaS Subscription Invoice (Deferred Revenue)` and `USD Revenue Rule - Equipment` Inactive, where they have no filter rows and are not behind an Active `USD Revenue Rule` on the same legal entity: lines would post twice or to the wrong account | Nothing for a new build. On an existing org, deploy the field first ([steps](../../skills/billing-payments/references/accounting.md#the-filtered-rules)), then run it with `-o param1 check`: it names them and changes nothing. Running `prepare_billing` again skips that look and sets them Inactive. To keep one, give it a filter row and [a priority of its own](../../skills/billing-payments/references/accounting.md#the-filtered-rules) |
| `validate_sfdmu_v5_datasets.py` reports a CSV with mixed line endings as High, because SFDMU skipped such rows and exited 0. It reports a last line with no ending as Info. A match key with an empty or `#N/A` part is High too: it never matches, so an Upsert adds the row again on every reload | Convert your own plan's CSV to one line ending if it is named. For a named key, leave the empty part out (`A;C`, not `A;;C`) |
| `empty_recycle_bin` run by hand now only previews: it counts the deleted records per object and purges nothing. Before, it permanently purged every object on whatever org you named | Nothing for a build: on a scratch org, step 35 of `prepare_rlm_org`, now the flow `purge_recycle_bin`, still purges. To purge by hand, read the preview, then add `-o execute true`. Add `execute: true` to a custom flow step that runs this task to purge |
| `scripts/recycle_bin/empty_recycle_bin.py` moved to `skills/cci-orchestration/scripts/`, so a skills-only install has it too. It now refuses a blank option value, and an empty name in a list (`",Quote"`). An unset shell variable gives both, and a blank `--objects` or `--exclude` purged more than was asked for. It refuses a shortened option, such as `--exe`. It refuses an option with a value given twice, where only the last one counted: `--target-org A --target-org B` acted on B. And it refuses a name with a space or another character that no object name has: `--objects "Account Contact"` purged accounts even with `--exclude Account`. An object named twice, in any letter case, is counted and purged once. A name in `--objects` or `--exclude` that the org does not list is refused: the script exits with 2, and the task purges nothing and logs a warning, or fails with `-o fatal true`. Before, a misspelled `--exclude` name was ignored, and that object was purged. To check the names, a run with `--objects` now also reads the org's list of objects (the global describe) first: if that call fails, or lists no object with a Recycle Bin, nothing is purged and the script exits with 1. The task refuses a blank `objects` or `exclude`, an empty list (`objects: []`), an empty name, a name with a character that no object name has, and a `$project_config` value that is not set. The script exits 1, not 2, when an API call fails. An object that could not be counted is named and gives exit 1; before, it was skipped, and the bin could be reported as empty. These are exit 1 too: a count without a number, fewer counts than objects, a purge call without exactly one result for each record, and an org that lists no object with a Recycle Bin | Nothing if you use the CumulusCI task as the build does. If you pass a blank `objects` or `exclude`, leave the option out. If a custom flow excludes an object that only some orgs have, it now purges nothing on the others. For an object that could not be counted, the task now logs a warning, or fails if you pass `-o fatal true`. If you run the script, use the [new path](../../skills/cci-orchestration/references/recycle-bin.md), and check for exit 1 as well as 2 |
| `org_truth.py`, the org report of the `implementation-planning` skill, refuses a second `--target-org`, and one of only spaces, with exit 2. Before, it reported on the last one and said nothing about the first, and it gave the spaces to `sf` as the org | Nothing if you name one org. For two orgs, run it once for each |
| The 13 expression set commands refuse a second `--target-org` and a blank one; before, the last one counted. Without the `sf` CLI, a connection or a sign-in to the org they exit with 2, not 1, and so do `diff_expression_set.py` for a file it cannot read or that holds no version, `apply_expression_set_overlay.py` and `import_expression_set.py` for a file that is no JSON object, and `relabel_expression_set.py` for a folder given as the label file. `list_expression_sets.py --versions` exits with 1 when it cannot read the versions; before, it listed none and exited with 0. `describe_expression_set.py --labels --json` gives null for `label`, `labelDrift` and `labelDriftCount` when it cannot read the labels, with a warning and exit code 0; before, it stopped with a traceback when the call failed, and counted every step as drift when the org returned no label data for the version. `--help` now prints the whole description: what the command does to the org, its exit codes and examples | Change a script of yours that reads exit code 1 for those cases, and one that takes `labelDriftCount` as a number |
| The 13 expression set commands moved from `scripts/expression_sets/` to `skills/expression-sets/scripts/`, so a skills-only install has them too. Nothing stays at the old path. The commands that the tools and `activate_and_deploy_expression_sets` print name the new one | Change the path in your own scripts and notes: [old and new path of each command](#moved-expression-set-commands). Names and options are the same. Nothing for the CCI tasks |
| The `revenue-cloud-data-model` skill carries its object and field lookup and the data it reads, so a skills-only install can look up objects, fields and paths with Python alone. The skill's folder grows by 1.3 MB on disk. In a clone, `scripts/ai/query_erd.py` gives the same answers, but: a wrong command, or a data file that is missing or cannot be read, exits 2 with the message on stderr (before: 1, mostly on stdout, and without `contracts-erd-data.json` it answered from the other file); `--help` and `-h` exit 0 and print the help, also after a command; a word such as `-x` is an option, so `stats --target-org x` or `search -x` exits 2 (before: 0, the word ignored or searched for); `--` ends the options, so `describe -- Product2` describes Product2 (before: `--` was the name); and the hint for an object that is not found reads `Try the command: search "X"` | Nothing if you only read the answers. In a script of yours: test for exit 2, not 1; read usage and errors from stderr; take out options that were ignored; write `search -- -x` to search for such a word; and look for `not found`, not for the hint's old words |
| Two new flags, both off by default: `badger` deploys the Badger brand (theme, logos, and an app header color that does not show while the org's theme applies), and `mfg_core` deploys the manufacturing settings, fields, Apex, flows and access. Neither adds manufacturing products (the `mfg` flag does, below). With `mfg_core` on, a flow also renames every new contract that has a source quote, copies its account's addresses to it, and adds sample obligations | Nothing for a default build. For both, build the new harness profile `ent-badger` (shape `ent-mfg`). On your own flags: `badger` needs `quantumbit` off, and `mfg_core` needs `constraints` on and the `ent-mfg` shape |
| With `mfg_core` on, a new contract that has a source quote takes its billing and shipping addresses, postal codes included, from its own account. A field the account does not have stays as it is on the contract. Before, the billing country and the shipping street, city, state and country came from the quote's account, the flow copied no postal code, and an empty value replaced a filled one. So a contract could mix the addresses of two accounts or lose part of its own. An address typed on a new contract is still replaced where the account has one | Nothing for a default build. Contracts that exist keep the addresses they have: check those that have a source quote and correct them by hand. An org built earlier with `mfg_core`: run `deploy_post_manufacturing_core`, `recalculate_permission_set_groups -o access_set mfg_core_groups` and `deploy_post_manufacturing_flows`, in that order |
| With `mfg_core` and `ux` on, the pages and the app get their manufacturing parts: buttons on the Account, Quote and Contract pages, cost, margin and covered asset on the Quote page, the sales agreement on the Quote, Order and Contract pages, two new tabs on the Contract page (one with `clm` off), a Sales Agreement page, and the Sales Agreements tab in the Revenue Cloud app. They are added to the existing pages; there is no second copy of any page | Nothing for a default build: no page or app changes. For an org already built with `mfg_core`: first set in `cumulusci.yml` every flag the org was built with (for a harness profile, `python scripts/build_harness/harness.py profiles --show ent-badger` prints them; an `ent-badger` org built before the profile took on five more flags does not have those five, see that row below). The assembler reads only that file, and with other flags it replaces the org's pages and app with another build's. Then run, in this order, `deploy_post_manufacturing_core`, `recalculate_permission_set_groups -o access_set mfg_core_groups`, `deploy_post_manufacturing_flows` and `assemble_and_deploy_ux`. The last one overwrites every page, layout, compact layout, list view, app and profile this repository ships, with any changes you made to them in the org, and sets the org's default record page and compact layout of the objects in `templates/objects/base` again |
| The action on a sales agreement that makes an order from it is labelled **Create Order**. It was labelled **Quick Quote**, the name of another action | Nothing: only the label changed. Its API name is still `SalesAgreement.RLM_MFG_Quick_Quote`. An org built earlier shows the old label until you run the first three tasks of the row above, in that order |
| On an order's fulfillment plan, **Launch Flow** on the step **Create Service Contract** opens a window headed **Create Service Contract from Order**. It was headed with the flow's internal name | Nothing for a new org. An org built earlier with `mfg_core` shows the old heading until you run `deploy_post_manufacturing_core`, `recalculate_permission_set_groups -o access_set mfg_core_groups` and `deploy_post_manufacturing_flows`, in that order |
| **Create Order** on a sales agreement now finds the products for an order dated on the last day of a period, the last day of the agreement included. Before, the list was empty for that date and no order could be made. Every other date gives the same products as before | Nothing for a default build. An org built earlier with `mfg_core`: run `deploy_post_manufacturing_core`, `recalculate_permission_set_groups -o access_set mfg_core_groups` and `deploy_post_manufacturing_flows`, in that order |
| **Create Sales Agreement**, on a quote or a contract, can now make a one-time agreement. With **Onetime** as the schedule frequency the screen asks for an end date in place of the schedule count. Before, that choice was always refused, because the screen had no end date. Every other frequency works as before, and a schedule count below 1 is now refused with a message that says so | Nothing for a default build. An org built earlier with `mfg_core`: run `deploy_post_manufacturing_core`, `recalculate_permission_set_groups -o access_set mfg_core_groups` and `deploy_post_manufacturing_flows`, in that order |
| With `mfg_core` on, a new contract that has a source quote no longer gets a fixed 12-month term from the manufacturing flow. A contract made with a sales agreement has no term until someone enters one, and can be activated without it. The build's own Create Contracts flow (`RLM_CreateContractFromQuote`, from the `utils` flag, on by default) still sets a term and gives every price an end date. With **Create Pricing Contract** ticked, **Create Sales Agreement** now ends every contract price with the sales agreement at the latest. That covers one-time and evergreen prices, which have no end date of their own, and terms that run longer than the agreement; the quote lines keep their own terms. Before, a quote with a term longer than 12 months got an agreement and no contract, and on an agreement shorter than 12 months the prices ran past it, so the contract could not take a term that fits. The screen names the rule, and it now refuses dates that cannot work before it saves the agreement: an agreement that starts after its pricing contract would, or one that ends before a quote line starts. Before, such an agreement could be left without its contract | Nothing for a default build. An org built earlier with `mfg_core`: run `deploy_post_manufacturing_core`, `recalculate_permission_set_groups -o access_set mfg_core_groups` and `deploy_post_manufacturing_flows`, in that order. Contracts and prices that exist do not change. A contract that your own automation makes from a quote, without a sales agreement, now has no term unless it sets one, and its one-time and evergreen prices have no end date. If you enter a term there, give those prices an end date too: otherwise the contract cannot be activated |
| `RLM_MFG_RCA` now gives edit on the contract's source quote; before, it gave read. When a user who holds that set and is not an administrator makes a sales agreement with **Create Pricing Contract**, the contract now has its source quote, so the manufacturing flow gives it the quote's name, the account's addresses and the sample obligations. Before, the source quote stayed empty without a message and the flow did not run. Other users who make contracts may have the same gap; that is [still to be tested](../references/revenue-cloud-permissions.md#manufacturing-psg-set-mfg_core_groups----mfg_core-true) | Nothing for a default build. An org built earlier with `mfg_core`: run `deploy_post_manufacturing_core`, then `recalculate_permission_set_groups -o access_set mfg_core_groups`. Contracts that exist do not change |
| With `mfg_core` and `ux` on, a service contract's Related tab lists its entitlements. The new page layout `RLM_MFG_Service_Contract_Layout`, given to the System Administrator and `RLM Sales Representative` profiles, adds the list to what the platform's own layout has. Before, the entitlements were on no page of the contract or its line | Nothing for a default build. For an org already built with `mfg_core`, set the flags it was built with in `cumulusci.yml`, then run `assemble_and_deploy_ux` with `--org <cci_alias>` once for each file, the layout first: `-o metadata_name "ServiceContract-RLM_MFG_Service_Contract_Layout.layout-meta.xml"`, `-o metadata_name Admin.profile-meta.xml` and, if the org was built with `personas` on, `-o metadata_name "RLM Sales Representative.profile-meta.xml"`. A profile file replaces every setting it holds. No access changes: the build's sales rep still does not see the list, cannot read the field that links an entitlement to its contract, and cannot open a service contract that someone else owns |
| The new `mfg` flag, off by default, loads the manufacturing data in `datasets/sfdmu/mfg`: catalog with images, prices, tax, billing and fulfillment, plus the manufacturing context mappings. It works in place of the qb data, or beside it (`qb` stays on). The harness profile `ent-badger` now builds it with `qb` off | Nothing for a default build. Build `ent-badger`, or set `mfg` and `mfg_core` on the `ent-mfg` shape. With the Badger brand, or without `qb`, the Default Catalog is `Badger Equipment` |
| The manufacturing pricing data (`mfg-pricing`) no longer has the attribute pricing rule `Rule_1725503719641`. It had no condition and no adjustment, so it never changed a price | Nothing for a default build. An org loaded earlier with `mfg` keeps the rule, because a load does not delete. It does no harm there. To remove it, delete the `AttributeBasedAdjRule` record of that name |
| The names of the manufacturing product images, of the Badger theme, branding set and logos, and of the action that opens a record at the end of six manufacturing flows (`OpenSObject`) now start with `RLM_MFG_`. The theme is still labeled Badger | Nothing for a default build. An org built earlier keeps the old names, and its images still show. To move it, follow the READMEs of [the images](../../unpackaged/post_mfg_images/README.md) and [the brand](../../unpackaged/post_badger/README.md). For the action, deploy `deploy_post_manufacturing_core` before `deploy_post_manufacturing_flows`, as the build does. The old components, `OpenSObject` included, stay in the org, unused. If your own page, flow or data names one of them, change it to the new name |
| With `mfg` and `constraints_data` on, the build also imports and activates the two manufacturing constraint models, `RLM_MFG_GeneratorSet` and `RLM_MFG_Fuel_Cell` (steps 11 to 15 of `prepare_constraints`, after qb's). The data plans `mfg-constraints-p` and `mfg-constraints-prc`, which held part of one model and which no build loaded, are removed. The fuel cell's CSA certificate can now be configured: its stored Value is `CSA_C22.2`, and the text users see is unchanged | Nothing for a default build. For an org that already has the `mfg` data, run `insert_mfg_pcm_data`, then `prepare_constraints` with `mfg` on. If that data was loaded before 2026-12-25, first change the two codes named in the [plans' README](../../datasets/sfdmu/mfg/README.md) |
| The new `mfg_docgen` flag, off by default, deploys and activates two document templates with the Badger logo: a sales proposal for a quote and a price contract for a contract with contract prices | Nothing for a default build. The flag needs `docgen`; the flag check stops a build without it. Read [the bundle's README](../../unpackaged/post_manufacturing_docgen/README.md) before you use the contract's text |
| The `document-generation` skill and the guides said that the Omnistudio User permission set fixes a generated document that is empty although its status is Success. That was measured for a billing user on invoices. For a sales rep on quotes, in requests through the API, the set did not help, and the cause is not known | After a build, and after a data mapper is saved, have an administrator generate one document for each pair of data mappers in use and check that it has its values: a workaround, not a fix ([details](../../skills/document-generation/references/quote-line-attributes-and-rep-access.md#when-the-first-document-is-empty)). If you assigned the set to a sales rep for this reason, it can stay, but it is not a fix and it uses an OmniStudio license |
| The new `mfg_aaf` flag, off by default, adds account forecasting to the manufacturing data: a forecast set by category and product, the permission set `RLM_MFG_AAF`, and one forecast with 200 facts for the account `Acme`. Its last quarter with orders is loaded as the org's current quarter; a second load keeps the quarters the org has. With `ux` on, the Revenue Cloud app has an Advanced Forecasts tab | Nothing for a default build. To use it, set `mfg_aaf` with `mfg` and `mfg_core` on the `ent-mfg` shape, then open the Advanced Forecasts tab. To add the tab to an org already built with the flag: set in `cumulusci.yml` every flag it was built with, then run `assemble_and_deploy_ux`, which also overwrites the pages, layouts and apps you changed in the org (as in the `mfg_core` pages row above). For a guide or demo that names quarters, choose them with [`last_orders_quarter`](../../datasets/sfdmu/mfg/en-US/mfg-aaf/README.md#the-quarters-move-at-load) |
| The sample forecast of the `mfg_aaf` flag has new figures. Quantities were in the hundreds of thousands against revenues in the thousands; now they are 27 to 1,155, and each revenue is the quantity times the product's list price. The 2026 facts also show the 2025 orders as the previous year's | Nothing for a new build. An org that already has the forecast stops at its next forecast load, in `prepare_manufacturing` and in the reload test too, and loads nothing. Load once with [`last_orders_quarter`](../../datasets/sfdmu/mfg/en-US/mfg-aaf/README.md#an-org-that-has-other-figures) to get the new figures. The message works out which quarter; check it, because a wrong one is not stopped |
| The new `mfg_rebates` flag, off by default, deploys the rebate calculation job and loads one sample rebate program into a manufacturing build. The program has no calculated rebates until a test journal is added and the job has run. With `ux` on, a quote (on a new Incentives tab) and a sales agreement show the rebates that apply, and there is a Rebates app, open to administrators | Nothing for a default build. Set it beside `mfg_core`, with `analytics` on as by default, then follow [the steps](../../unpackaged/post_manufacturing_rebates/README.md#calculate-rebates-for-the-sample-program). To add the card and the app to an org already built with the flag: set in `cumulusci.yml` every flag it was built with, then run `assemble_and_deploy_ux`, which also overwrites the pages, layouts and apps you changed in the org (as in the `mfg_core` pages row above) |
| The new `mfg_guidedselling` flag, off by default, adds guided selling for the manufacturing generators and chemicals: eight questions, two scripts, and eight product fields that hold the answers each product fits | Nothing for a default build. The flag needs `guidedselling`, `mfg` and `index_and_search`; the flag check stops a build without them. Guided selling reads the product fields only with product search on, so QuantumBit's also finds no product in a default build. Product search changes how every product is listed and searched, and may not turn off again. See [the bundle's README](../../unpackaged/post_manufacturing_guidedselling/README.md) |
| The harness profile `ent-badger` now builds every manufacturing feature: it also turns on `mfg_docgen`, `mfg_aaf`, `mfg_rebates`, `mfg_guidedselling` and `index_and_search`, which guided selling needs. Product search changes how every product in that org is listed and searched | Nothing for a default build. For the smaller build `ent-badger` made before, copy `scripts/build_harness/scenarios.json`, take those five flags out of `ent-badger` in the copy, and pass it with `--scenarios-file`. An org built with the profile before this change does not have the five: leave them off when you run a flow on it |
| There are step-by-step runbooks for the manufacturing demo: sales agreement, service contract and invoice, product configurator, guided selling, forecast and rebates, and documents. They were walked on new orgs; the index says which | Start at [Manufacturing Demo Runbooks](manufacturing-demo-runbooks.md); the [picture guide](manufacturing-demo-guide.md) shows the screens |
| The flag check stops a build with `sample_data` on and neither data set (unless `refresh` is on), whose sample accounts failed for want of their currencies, and one with `mfg` and `dro` on and `mfg_core` off. Two rules have new names: `billing-needs-qb` is now `billing-needs-data` and `search-needs-qb` is `search-needs-data`, because `mfg` satisfies them too | Set `sample_data: false` for a build with no product data. If `flag_rules_allow` names `billing-needs-qb`, change it to `billing-needs-data`. `search-needs-data` is a warning, and `flag_rules_allow` takes only rules that stop a build, so there is nothing to change for it |
| `configure_product_discovery_settings` no longer changes the discover-products flow setting. Run on an org that had another Default Catalog set, it removed that flow from Product Discovery Settings (`RLM_DiscoverProducts`, or your own) instead of the old catalog, and the setting has held the platform's flow since. A build of a new org was not affected: no catalog is set there yet | If you ran it on such an org, read `discoverProductsFlowNameOrgValue`; where it is not your flow, deploy a settings file with only `RLM_DiscoverProducts`, or your flow, in that field ([steps](../../skills/product-catalog-loading/references/browsing-setup.md#select-the-flow-and-the-procedure)). Running the task again does not bring it back |
| `prepare_billing` now stops when a billing treatment has no billing policy, before it activates the billing records (step 9, `validate_billing_structure`; with `qb` or `mfg` on, not on `refresh`). `qb-billing` and `mfg-billing` also set the policy on a new treatment when that policy is already Active; before, such a load left it empty and succeeded | On an org loaded that way, run `cci task run validate_billing_structure` and set the policy by hand on the Active treatments it names. The check reads every treatment in the org, so one of your own without a policy stops the flow too: give it a policy first ([steps](../../skills/troubleshooting/references/usage-and-billing-errors.md#billingtreatment-missing-billingpolicyid)) |
| Administrators can open the app Billing - Receivables Management (`RLM_Receivables_Management`, with `collections` on, as by default). It has legal entities and their accounting periods, general ledger accounts, assignment rules, period summaries and transaction journals. Builds deployed the app before, but gave nobody access to it | A new build has the access. On an org already built, assign the app to the System Administrator profile in Setup. Or set in `cumulusci.yml` every flag the org was built with and run `cci task run assemble_and_deploy_ux -o metadata_name "Admin.profile-meta.xml" --org <cci_alias>`. It deploys that profile only, and replaces the layout assignments and app settings it holds. For other users, assign the app in Setup |
| Steps moved inside three flows; `prepare_rlm_org` keeps its numbers. In `prepare_billing`, the steps from 4 on: 4 is now 5, 5 and 6 are now 7 and 8, and 7 to 20 are now 10 to 23. In `prepare_tax`, 4 and 5 are now 5 and 6. In `prepare_pricing_discovery`, 3 and 4 are now 4 and 5 | If you skip or configure one of them by number in your own copy of the flow, change it |
| `prepare_ux` is now step 31 of `prepare_rlm_org`, not step 30. Step 30 is `prepare_manufacturing`, which does nothing with `mfg_core`, `mfg_docgen`, `mfg_aaf` and `mfg_rebates` off. The other steps keep their numbers | If you skip or configure `prepare_ux` by its number in your own copy of the flow, change 30 to 31 |
| The **New Quote** button on an opportunity now works for the sales rep persona. With `prm` and `prm_pricing` on, as by default, it failed for that user on every account with "An unhandled fault has occurred in this flow", because the user could not read the account's reseller and distributor or set the quote's distributor. The build now gives the persona the new set `RLM_PRM_QuoteCreation`: read on an account's reseller and distributor, and edit on a quote's distributor. When the button cannot make a quote, it now says why | Nothing for a new build. On an existing org built with `prm` and `prm_pricing`, run `deploy_post_prm_pricing_flows` and `deploy_post_prm_pricing_permissionsets`, then assign `RLM_PRM_QuoteCreation` to the persona user and to anyone else who makes quotes without `RLM_PRM_Pricing`. An org built without them gets only the message, by deploying the flow `RLM_Create_New_Quote` from `force-app` |
| The sales rep persona can now open and run the guided selling scripts. **Guide Me** told that user "No guidance is available yet", because OmniScripts are private and the build shared none. **A default build now gives its sales rep one seat of the Omnistudio license (`OmniStudioDesigner`), the permission sets `OmniStudioExecution` and `RLM_Guided_Selling_Seller`, and membership of the public group `RLM_Guided_Selling_Sellers`,** because `personas`, `guidedselling` and `qb` are all on by default. The scripts and questions are shared with that group | Nothing for a new build. The scripts still find no product, for any user, until product search is on (`index_and_search`, off by default). With no seat free, the build warns and leaves guided selling out for that user. With `personas` off and `guidedselling` on, a build that has a script still deploys the group, empty, with its two sharing rules and the seller's permission set, and gives them to nobody. For an existing org, or another seller, see [Access for sellers](../../unpackaged/post_guidedselling/README.md#access-for-sellers) |
| The QuantumBit guided selling script **Solution Explorer** no longer offers **Save for later**. Guided product selection does not support it, and the sales rep persona got an error and nothing was saved | Nothing for a new org. For an org already built, redeploy the one script: `sf project deploy start --metadata OmniScript:QuantumBit_GuidedSelling_English_1 --target-org <sf_alias_or_username>`. The button can stay for about half an hour: [why](../../unpackaged/post_qb_guidedselling/README.md#save-for-later) |
| The two QuantumBit guided selling scripts and their questions moved from `unpackaged/post_guidedselling` to `unpackaged/post_qb_guidedselling`, which deploys when `guidedselling` and `qb` are on. A build without the QuantumBit data offered them in **Guide Me**, for products it does not have. With `qb` and `mfg_guidedselling` both off a build now has no script, and it leaves out the access for sellers | Nothing for a default build. If you call `deploy_post_guidedselling` yourself, run `deploy_post_qb_guidedselling` after it to get the scripts. `prepare_guidedselling` has one more step: `deploy_post_guidedselling_access` is now step 11. On an existing org without the data, [deactivate them](../../unpackaged/post_qb_guidedselling/README.md) |
| The flag check now stops a build with `billing_ui` on and `billing` off, which failed at `deploy_post_billing_ui` | For a build without billing, set `billing_ui: false` as well as `billing: false` and `ux: false` |
| The two manufacturing constraint models are now named `RLM_MFG_GeneratorSet` and `RLM_MFG_Fuel_Cell`, and labeled `RLM MFG GeneratorSet` and `RLM MFG Fuel Cell` | Nothing for a new org. An org that has `GeneratorSet_V1` and `Fuel_Cell_V1` active must deactivate them before the next run of `prepare_constraints`, or that flow stops at step 15 ([steps](../../datasets/constraints/README.md#move-an-org-to-the-renamed-manufacturing-models)) |
| The generator set model has four faults fixed. A 277/480 V generator now gets a low-voltage breaker, not a medium-voltage one. With Use Assets on, a switchgear no longer gets breakers for generators nobody owns. Generators can be configured for an account that already owns one. And a switchgear for two or more generators numbers its own bays, where the configurator found no solution. The model differs from its source in these places ([details](../../datasets/constraints/README.md#where-the-model-differs-from-its-source)) | Nothing for a new org. On an org that has the model, run `prepare_constraints` again with `mfg` on, after the step in the row above if it applies. A saved quote keeps its breakers until it is configured again |
| The generator set model now picks a generator's terminal housing by its voltage, its right-entry housing arrangement enters on the right, and a generator line of quantity 2 or more becomes one generator line per generator. Before, a generator could take a terminal housing of either class at any voltage, and at every voltage from 220/380 to 7976/13800 the medium- and high-voltage top housing was chosen. A generator whose control is placed on the right could not take the right-entry arrangement, and a generator line of quantity 2 had no solution, or was refused when the quote was saved through the API ([details](../../datasets/constraints/README.md#where-the-model-differs-from-its-source)) | Nothing for a new org. On an org that has the model, run `prepare_constraints` again with `mfg` on. A saved quote keeps its housing until it is configured again. To add a generator to an amendment, add a new generator line; raising the quantity of the owned line is now refused, where it solved before |
| A constraint model import (`import_cml`) that cannot finish now fails the step: a missing model file or context definition stops it before it writes anything, and after that it stops at the first step the org refuses. Before, several of these logged an error and the build went on without the model. In the same way, activating a list of versions (`manage_expression_sets` with `activate_versions`, `activate_expression_sets`, `activate_prm_expression_sets` and `activate_procedure_plan_expression_sets`) now fails when the org lacks one of them, unless it comes from a file `.forceignore` keeps out of every deploy; `deactivate_versions` still skips it | Nothing for a default build. If your own step names a version some orgs do not have, give that step a `when:` or take the name off its list |
| `update_currency_rates_csv` now refreshes the `qb`, `q3` and `mfg` data together: the three rate files, and every price, cost, adjustment and usage rate converted from USD. Before, it wrote qb's rate file only, and the rest was done by hand. It stops, writes nothing and names the currency when the service has no rate for one; before, it kept the old rate with a warning. This change alone alters no rate | Run it with `-o dry_run true` first. A script that relied on it writing one file passes `-o csv_path <file>`; a file that is not USD-based is refused. A built org takes new prices and costs from [a reload and a refresh of the pricing decision tables](../../skills/pricing-wiring/references/multicurrency-build.md#refreshing-exchange-rates-in-the-plans), but [not new usage rates](../../datasets/sfdmu/qb/en-US/qb-rates/README.md#reloading-rates-outside-a-full-build--refresh-the-decision-tables) |
| Three costs of `QB-SUPP-2000` in the default `qb` data now follow the exchange rates like every other converted cost: AUD 1544.6 is now 1544.5, CAD 1521.7 is now 1521.5, CHF 878.9 is now 879 | Nothing. An existing org uses them once `qb-pricing` is loaded again and `refresh_dt_default_pricing` has finished |
| A build from nothing with `index_and_search` on now gets past step 27, where the build sets up product discovery. Before, it did not: since the flag's first day the build turned on Index and Search before it had started any index, and the org refuses that. The flag worked only on an org that already had an index. A build with the flag on now starts a first index after the prices load (`start_first_search_index`) and waits for it before the setting (`wait_for_search_index`) | Nothing for a build with the flag off: it has no new step. If a build of yours stopped there, run `rebuild_search_index`, wait until it finishes and resume the build, or start a new one from this version. With the flag on, `prepare_pricing_data` run by itself also starts a full index build |
| A person can open the product configurator on a new default build again. From 21 December 2026 until this change the scratch shapes turned on the setting `enableGlobalPromotionsForRevenueCloud`, and Configure then stopped with "We couldn't show promotions because there's no active Promotions Rule Library." The shapes no longer turn it on. So the standard permission set `RevPromotionsManagement` is no longer on a new default build, and promotions are not shown on its quotes. The flow `prepare_promotions` still turns the setting on, and after it a person cannot open the configurator | Nothing for a new org. For an org already built, see [the settings deploy below](#open-the-configurator-on-an-org-you-already-built). Before you run `prepare_promotions`, read the warning in the [promotions](../../skills/promotions/SKILL.md) skill |
| An activated order still reaches fulfillment when the flow's own asset request fails, for example when none of its products is assetizable. Before, `RLM_Submit_Order_on_Activation` stopped at that error, which also undid the submit, so the order had no fulfillment request and an empty `OrchestrationSbmsStatus`. The failure is no longer a flow error, and the flow does not retry it. It writes a row in the order's Revenue Transaction Error Logs list instead, and fulfillment asks for the assets again when its plan completes. The row belongs to the order's owner; administrators and fulfillment admins and designers see it too, other colleagues normally do not. It usually goes when the assets are made but can stay, so check the order's assets first. If the platform refuses the row, for example because a queue that can't own such rows owns the order, the order is still submitted and there is no row. If fulfillment's own request fails too and `OrchestrationSbmsStatus` stays `AssetizationFailed`, correct the cause and call the `createOrUpdateAssetFromOrder` action. An order whose product was wrongly not assetizable now ends `Completed` without an asset: correct the product and call the same action. Large deals with `large_stx` on work as before: they are not submitted, and an asset request that fails after the platform has queued it is an error record on the order, which the [build guide](prepare-rlm-org-build-guide.md) describes | Nothing for a new build. On an existing org, first correct any product that should become an asset and isn't assetizable, then deploy that one flow from `force-app`; with `large_stx` on, run `deploy_post_large_stx` instead; otherwise large deals are submitted too. An activated order whose flow run failed earlier may then be submitted by itself, and with `billing` on also get its billing schedules, because the platform runs a failed flow run again. Three more runs were seen, the last not quite two hours after the activation; whether more follow is not known. If the `OrchestrationSbmsStatus` of such an order stays empty, submit it by hand as the [troubleshooting entry](../../skills/troubleshooting/references/feature-and-transaction-errors.md#an-activated-order-never-reaches-fulfillment-and-orchestrationsbmsstatus-is-empty) describes; a later automatic run is then refused and leaves a rejected fulfillment request |
| The zip is attached only to releases tagged `skills-v<version>` | If no such release is listed yet, use another route |
| Two outdated guides are gone: `docs/guides/cci-sf-cli-token-workaround.md`, about an error that CumulusCI 4.10.1 fixed, and `docs/features/headless-configurator-context-plan.md`, a plan for something this repository does not ship | Remove bookmarks to them. For `INVALID_AUTH_HEADER` on a new scratch org, and to remove an `SF_TEMP_SHOW_SECRETS` setting you added for yourself, read the [setup guide](dev-environment-setup.md#invalid_auth_header--expired-session-on-cci-org-info-or-scratch-creation) |

### Open the configurator on an org you already built

For an org built from one of this repo's scratch shapes between 21 December 2026 and this change, or any org where you ran
`prepare_promotions`: if Configure stops with "We couldn't show promotions because there's no active Promotions Rule
Library.", one settings deploy opens it. If Configure hangs behind a spinner instead, read about the default library
below first. What was measured, and how to turn the setting on again: the
[promotions runbook](../../skills/promotions/references/post-spin-runbook.md#open-the-configurator-again).

**You get the configurator or promotions on quotes, not both.** Skip this deploy on an org that needs its
promotions, also where `prepare_promotions` set them up. While the setting is off, the org has no permission set
`RevPromotionsManagement`, so nobody can use it, and promotions are not shown on quotes. If the default pricing
procedure has a Promotion Execution step, pricing itself may fail.

**Not enough for an org where someone set a default promotions library.** The default stayed stored, and the next save
of the default pricing procedure was still refused [Measured: 2026-12-27, 264, one scratch org]. On such an org,
switch **Promotions for Transactions** off on the Revenue Settings page instead. A default build has no default promotions library.
[How to check for one](../../skills/promotions/references/promotion-execution-and-side-panel.md#what-the-default-does-to-pricing-and-revenue-settings).

Make a folder `promotions-off` with these two files. The settings file names only that one setting, and the deploy
left the other promotions settings as they were, whether true or false. Not measured: an org with
`enableUnifiedPromotions` false or `enableGlblPrmtConstraintModel` true.

`promotions-off/package.xml`:

```xml
<?xml version="1.0" encoding="UTF-8"?>
<Package xmlns="http://soap.sforce.com/2006/04/metadata"><types><members>IndustriesUnifiedPromotions</members><name>Settings</name></types><version>68.0</version></Package>
```

`promotions-off/settings/IndustriesUnifiedPromotions.settings`:

```xml
<?xml version="1.0" encoding="UTF-8"?>
<IndustriesUnifiedPromotionsSettings xmlns="http://soap.sforce.com/2006/04/metadata">
    <enableGlobalPromotionsForRevenueCloud>false</enableGlobalPromotionsForRevenueCloud>
</IndustriesUnifiedPromotionsSettings>
```

Retrieve the settings first, so that you can compare:

```bash
sf project retrieve start -m Settings:IndustriesUnifiedPromotions --target-metadata-dir <folder> --unzip --target-org <sf_alias_or_username>
```

Deploy the folder:

```bash
sf project deploy start --metadata-dir promotions-off --target-org <sf_alias_or_username> --wait 15 --json
```

Retrieve the settings again, into another empty folder: `enableGlobalPromotionsForRevenueCloud` is `false` and the
others are unchanged. Then reload the quote and choose Configure.

[Measured: 2026-12-27, 264, one default Enterprise scratch build]

### Before you run `prepare_promotions` on a new org

A new org starts with the setting off, and the permission set `RevPromotionsManagement` appears only once step 1 of the
flow has turned it on. In three complete runs the set was there when step 2 asked for it, and the user got it: on two
default builds created without the setting, one Enterprise and one Developer, and on a built org whose setting had been
turned off first [Measured: 2026-12-27, 264, three scratch orgs, one run each]. On the two Enterprise orgs the margin was
about one second: a timing, not a guarantee. If step 2's summary line shows a number above 0 before "not on this org",
[run that step again](../../skills/promotions/references/post-spin-runbook.md#setup-flow-prepare_promotions).

### Moved expression set commands

| Old path | New path |
|---|---|
| `scripts/expression_sets/activate_expression_set.py` | `skills/expression-sets/scripts/activate_expression_set.py` |
| `scripts/expression_sets/apply_expression_set_overlay.py` | `skills/expression-sets/scripts/apply_expression_set_overlay.py` |
| `scripts/expression_sets/delete_expression_set.py` | `skills/expression-sets/scripts/delete_expression_set.py` |
| `scripts/expression_sets/describe_expression_set.py` | `skills/expression-sets/scripts/describe_expression_set.py` |
| `scripts/expression_sets/diff_expression_set.py` | `skills/expression-sets/scripts/diff_expression_set.py` |
| `scripts/expression_sets/export_expression_set.py` | `skills/expression-sets/scripts/export_expression_set.py` |
| `scripts/expression_sets/export_expression_set_overlay.py` | `skills/expression-sets/scripts/export_expression_set_overlay.py` |
| `scripts/expression_sets/import_expression_set.py` | `skills/expression-sets/scripts/import_expression_set.py` |
| `scripts/expression_sets/list_expression_sets.py` | `skills/expression-sets/scripts/list_expression_sets.py` |
| `scripts/expression_sets/relabel_expression_set.py` | `skills/expression-sets/scripts/relabel_expression_set.py` |
| `scripts/expression_sets/run_headless_pricing.py` | `skills/expression-sets/scripts/run_headless_pricing.py` |
| `scripts/expression_sets/set_step_formula.py` | `skills/expression-sets/scripts/set_step_formula.py` |
| `scripts/expression_sets/trace_expression_set.py` | `skills/expression-sets/scripts/trace_expression_set.py` |

The old `scripts/expression_sets/README.md` is now
[`toolkit-scripts.md`](../../skills/expression-sets/references/toolkit-scripts.md). Python that imported
`scripts.expression_sets` puts `skills/expression-sets/scripts` on `sys.path` and imports `expression_sets`; a command is a
module of its own there, such as `describe_expression_set`.

## 264.14

Scope: everything since the `264.4.11` tag (Release 264, Winter '27).

### Highlights

- **The skills library grew by more than half.** 21 new skills (53 skills now, up from 32) cover
  approvals, billing, collections, contracts, DRO, pricing, product catalog modeling, ramps,
  rate management, MCP, headless operations and implementation planning.
- **Quote-to-cash is testable end to end.** The transaction data harness can now carry a quote
  through order, invoice, credit memo, payment, refund and write-off, and verify each stage.
- **Billing and collections got operating surfaces.** A Billing console, a Collections Dashboard,
  seeded billing samples and the specialist personas behind them.
- **MCP servers on a built org.** An opt-in `mcp` flag and `prepare_mcp` flow stand up the org side
  of the MCP surface.
- **Data plans reload in place.** The qb and q3 rates, rating and DRO plans no longer delete
  and reinsert on a rerun; they upsert. New gates catch plans that disagree with each other or with
  the release's schema.
- **Fresh builds are more reliable.** Readiness checks, a build harness with resume, a toolchain
  updater and sturdier browser-driven setup steps.
- **New guides for people, not just agents.** An outcome guide, example prompts, a partner
  workshop prep page, a quote-to-cash runbook, a contract pricing guide and a known-limitations page.
- **Promotions are a runbook, not a default.** A skill and an on-demand task set one up on an
  existing org; no flow runs it.

### New and expanded skills

At `264.14` the skills lived under `.cursor/skills/`; the links below point to `skills/`, where they are now.
**New** means not present at `264.4.11`.

| Skill | What it covers | Status |
|---|---|---|
| [advanced-approvals](../../skills/advanced-approvals/SKILL.md) | Approval workflows, matrices, Smart Approvals, headless testing | New |
| [apex-authoring](../../skills/apex-authoring/SKILL.md) | Sharing, bulk-safe SOQL and DML, test patterns | New |
| [asset-lifecycle-changes](../../skills/asset-lifecycle-changes/SKILL.md) | Amend, swap, cancel, renew and roll back sold assets | New |
| [billing-operations](../../skills/billing-operations/SKILL.md) | Invoices, tax, payments, credits, refunds, ledger (payments, credits, refunds and the ledger are now in [billing-payments](../../skills/billing-payments/SKILL.md)) | New |
| [billing-setup](../../skills/billing-setup/SKILL.md) | Billing frequency, policies, treatments, milestones, payment terms | New |
| [collections](../../skills/collections/SKILL.md) | Collection plans, promises, dunning, disputes, persona access | New |
| [dro-plans](../../skills/dro-plans/SKILL.md) | Order fulfillment decomposition and plan authoring | New |
| [headless-org-operations](../../skills/headless-org-operations/SKILL.md) | Paste-ready Apex to operate a built org without a checkout | New |
| [implementation-planning](../../skills/implementation-planning/SKILL.md) | Plan an implementation from a customer's commercial source | New |
| [lwc-authoring](../../skills/lwc-authoring/SKILL.md) | Lightning web components: accessibility, errors, Jest | New |
| [mcp-integration](../../skills/mcp-integration/SKILL.md) | MCP servers, client app, gateway endpoints, client tooling | New |
| [overlay-pack](../../skills/overlay-pack/SKILL.md) | Layering a private build's data and metadata on a base build | New |
| [pricing-debug](../../skills/pricing-debug/SKILL.md) | Why a price is wrong: symptoms, waterfall, price logs, headless checks | New |
| [pricing-procedures](../../skills/pricing-procedures/SKILL.md) | Pricing procedure elements, ordering, versions and plans | New |
| [pricing-setup](../../skills/pricing-setup/SKILL.md) | Pricing enablement, price books, recipes, revision policies | New |
| [product-catalog-modeling](../../skills/product-catalog-modeling/SKILL.md) | Turning offerings into a catalog model | New |
| [promotions](../../skills/promotions/SKILL.md) | Create, activate, apply and revert a Unified Promotion (on demand) | New |
| [quote-negotiation-rounds](../../skills/quote-negotiation-rounds/SKILL.md) | Quote negotiation rounds | New |
| [rate-management](../../skills/rate-management/SKILL.md) | Rate cards and rate management | New |
| [salesforce-contracts](../../skills/salesforce-contracts/SKILL.md) | Salesforce Contracts (CLM) | New |
| [toolchain](../../skills/toolchain/SKILL.md) | Set up, audit and update a local developer toolchain | New |
| [transaction-line-editor](../../skills/transaction-line-editor/SKILL.md) | The transaction line editor | New |

Skills that grew materially:

| Skill | What was added |
|---|---|
| [constraint-models](../../skills/constraint-models/SKILL.md) | Authoring and diagnosis guidance |
| [ramped-quotes](../../skills/ramped-quotes/SKILL.md) | Group ramps versus line ramps, a UI runbook, uplift checks |
| [cci-orchestration](../../skills/cci-orchestration/SKILL.md) | Evidence-gated cleanup of CCI and `sf` orgs and aliases |
| [decision-tables](../../skills/decision-tables/SKILL.md) | Freshness checks, Manager filtering, refresh guidance |
| [troubleshooting](../../skills/troubleshooting/SKILL.md) | More build and runtime failure patterns |
| [txn-data-harness](../../skills/txn-data-harness/SKILL.md) | Billing verification and settlement commands (see below) |
| [sfdmu-data-plans](../../skills/sfdmu-data-plans/SKILL.md) | Layering rules, release audit, current bug status |
| [expression-sets](../../skills/expression-sets/SKILL.md) | Submit-then-wait handling for long-running tools |
| [document-generation](../../skills/document-generation/SKILL.md) | Template and output guidance |
| [rlm-business-apis](../../skills/rlm-business-apis/SKILL.md) | Backdated asset lifecycle and more API coverage |

### Build and org setup

New and changed flows and flags (all in `cumulusci.yml`):

| Name | Kind | What it does |
|---|---|---|
| `prepare_mcp` | flow | Builds the org side of MCP (behind the `mcp` flag) |
| `prepare_promotions` | flow | On-demand promotion setup; never part of a default build |
| `prepare_approvals_pricing` | flow | Approval-flags pricing overlay |
| `check_org_readiness` | flow | Read-only post-spin check of decision-table freshness, the search index and, with `billing` and either `qb` or `mfg`, the filtered ledger rules |
| `load_clm_data_prod` | flow | Loads CLM data and clause sets on a non-scratch org |
| `empty_recycle_bin` | task | Empties the recycle bin during the build |
| `wait_for_org_readiness` | task | Waits for the org to settle before later steps |
| `manage_promotions` | task | On-demand promotion create, activate and revert; in no flow |
| `quote_est_tax` | flag | Estimated tax on quotes and orders; now off by default (it was always on) |
| `index_and_search` | flag | Product search on, SKU and code searchable; off by default |
| `asset_lifecycle_actions` | flag | Amend Assets, Add Filtered Assets, Amend/Renew/Cancel on the Asset record, Renewal Quantity; off by default |
| `qbrix` | flag | Takes New Opportunity, New Case, New Lead and Share off the Asset page's buttons; off by default |
| `procedureplans_active` | flag | Activate the quote pricing procedure plan after build; off by default |
| `mcp`, `mcp_custom_server` | flags | MCP servers; `mcp` is opt-in, the custom server is on when `mcp` is on |

Other build changes:

- The default Product Configurator flow now ships with the build.
- Context Service is turned on for Salesforce Contracts when `clm` is on.
- Account reset has scopes, full and transactional, with reset checkboxes carrying help text.
- Agents: the build includes an Approval Agent and a reduced Quote Management agent. Some
  quoting agents are excluded from publish for now; see
  [known limitations](known-limitations-264.md).
- A [build harness](build-harness.md) profiles builds, checkpoints steps and resumes after a
  failure. A terminal UI helps create scratch orgs.
- `validate_setup` checks the toolchain, including the SFDMU floor, with no org needed.
- The [toolchain skill](../../skills/toolchain/SKILL.md) and `scripts/bash/update-toolchain.sh`
  set up and update a workstation. Browser-driven suites use Chrome for Testing; see
  [robot testing](../../skills/robot-testing/SKILL.md).
- The [Docker README](../../docker/README.md) was corrected after a container assessment.
- Browser-driven setup steps now fail on a login page instead of passing, and wait out
  spinners and in-app prompts.

### Data plans and catalog

- **Reload in place.** The qb and q3 rates, rating and DRO plans no longer delete and
  reinsert; reruns upsert. Each qb and q3 plan has an idempotency test.
- **New plans.** `qb-rating-entitlements` and `qb-price-revision` (with `q3-rating-entitlements`),
  each with extract and idempotency tasks.
- **q3 and qb layer.** q3 builds reuse qb's shared reference records and load qb tax and billing;
  qb `ja` follows `en-US`.
- **New gates.** A layering check flags plans that write the same field differently; a release
  audit compares plans with the release's schema; a product-view check covers layered loads.
- **Samples.** Weekly selling model, N-term billing, inactive invoice schedulers, a billing
  arrangement and invoice grouping sample, a field-token sequence policy example, CPI index rates
  and price revision policies.
- **Contract pricing.** Contract prices flow into quotes through the pricing contract; see
  [contract pricing](contract-pricing.md).

### Features by area

| Area | What changed |
|---|---|
| Approvals | Approval-flags pricing overlay, a standard Approval Agent, the approvals skill |
| Billing | Billing console and sample portal user, forecast support, a delete-invoices permission set, a default invoice email template |
| Collections | Collections Dashboard, a collection plan case flow, a collections permission set, collections-only access to plan pages |
| DRO | Reusable plan authoring skill, fallout and jeopardy decision tables created in the build, the tenant callout step loads only when its named credential exists |
| Ramps | Group-ramp build and backdated-change verification; see the ramped-quotes skill |
| Contracts | CLM clause sets task, contract creation by sales reps, Context Service for Contracts |
| Usage and rating | Overage resolved against the entitlement's own policy period; bucket readers pick the covering bucket; rating entitlements data plans |
| MCP | Opt-in `mcp` flag, client app, hosted server activations, optional custom server; see [mcp-integration](../../skills/mcp-integration/SKILL.md) |
| Headless operations | Paste-ready Apex for decision-table refresh, default app and Einstein settings |
| Promotions | An on-demand runbook and task; never in a default build |
| Documents | Sales rep quote documents fill totals and line names; billing personas generate invoice PDFs |
| Renewals | One renewal opportunity per account and contract |
| Quote | Sync to Opportunity actions |

### Transaction data harness

`scripts/txn_data_harness` gained verifiers and commands for the billing side of a transaction.
See the [harness guide](txn-data-harness.md) and the
[quote-to-cash runbook](quote-to-cash-runbook.md).

- `cli quote-to-cash` and a matching verifier run one transaction from quote to applied payment.
- Commands for invoice runs, payment schedules, credit memos, refunds without a gateway,
  write-offs, rule-based application and unapply, each with a verifier.
- A bundle can be placed with a saved composition.

### Documentation and guides

| Guide | Purpose |
|---|---|
| [Outcome guide](outcome-guide.md) | Start from the result you want, find the skill |
| [Example prompts](example-prompts.md) | Starter prompts for your coding agent |
| [Partner workshop prep](partner-workshop-prep.md) | Workshop preparation with no install |
| [Quote-to-cash runbook](quote-to-cash-runbook.md) | One transaction, stage by stage, with checks |
| [Contract pricing](contract-pricing.md) | How contract prices reach quote lines |
| [Known limitations for 264](known-limitations-264.md) | What a default build does not set up |
| [Context definitions reference](../references/context-definitions/README.md) | Shipped context definitions |

Also: Help and developer-guide snapshots for 264 were recaptured from the published site source,
and the schema (ERD) was recaptured from a fresh 264 build and split per domain.

### Quality and safety

- Apex entry points were hardened with `USER_MODE` and self-sufficient permission sets; see
  [apex-security-hardening](../../skills/apex-security-hardening/SKILL.md). A run-as probe
  shows what one user can see and write.
- The pre-merge gate (`scripts/ai/pr_gate.py`) grew: skill staleness, the safety guards, offline
  release audit, layering, and LWC Jest suites.
- CI fails the required check when a PR contains an unverified commit.
- Test suites share one harness.

### Behavior changes and things to know

| Change | What to do |
|---|---|
| SFDMU 5.6.4 or later remains required (unchanged since 264.4.11) | `validate_setup` checks it |
| The `inapp` flag, In-App Learning plan and `prepare_inapp` flow are removed | Remove the flag from your own `cumulusci.yml` |
| The `inapp-framework` skill is removed with the flag | None |
| The qb product-image plan and its tasks are removed | Image URLs now load with `qb-pcm`; drop references in custom flows |
| `deploy_post_payments` (never wired into a flow) and `deploy_post_inapp` are removed | Use `prepare_payments` for payments setup |
| Dead tasks that pointed at missing paths are removed (`deploy_context_definitions`, `deploy_decision_tables`, `deploy_permissions`, `deploy_post_procedureplans_*`, `insert_qb_constraints_*_data`) | Drop references in custom flows |
| UX drift tasks and flows (`retrieve_ux_from_org`, `diff_ux_templates`, `writeback_ux_templates`, `capture_ux_drift`, `apply_ux_drift`) are removed | Use `python scripts/ux/ux_tool.py` (`capture-drift`, `apply-drift`, `writeback`) |
| `exclude_active_decision_tables` and `restore_decision_tables` are replaced | Use `deactivate_changed_decision_tables` |
| `snapshot_*` Help tasks are removed from `cumulusci.yml` | Use `scripts/doc_snapshot` |
| The Delete Assets option of account reset is removed | Use the full or transactional reset scope |
| The quote pricing procedure plan builds inactive | Set `procedureplans_active: true` if you need it active (PRM distributor pricing does) |
| Estimated tax on quotes and orders was on in every 264.4.11 build and is now off (`quote_est_tax: false`) | Set `quote_est_tax: true` (with `tax`) to keep it; a price-lowering amendment fails with it on |
| The sample Avalara tax adapter, its callout classes and `scripts/bash/createTax.sh` are removed | Use the mock tax adapter (`RLM_MockTaxAdapter`), which still ships |
| The `tfid` scratch org shape is removed | Use another `tfid-*` shape (`tfid-cdo`, `tfid-sdo`, `tfid-pde` and others) |
| The `qb-accounting` data plan is removed (no task loaded it) | Ledger accounts, assignment rules and the legal entity load with `qb-billing`; its journal entry rules and billing batch filter criteria have no plan now |
| The QuantumBitComplete and QuantumBitPCM constraint models (imported inactive, never active) and `scripts/cml/` are removed | None; the models the build activates are kept |

### Upgrading from 264.4.11

1. Run `cci task run validate_setup` (SFDMU 5.6.4 or later is required).
2. Update your toolchain with the [toolchain skill](../../skills/toolchain/SKILL.md).
3. Replace any removed task, flow or flag in your own flows, `cumulusci.yml` and harness profiles (table above).
4. Build a new org with `python scripts/build_harness/harness.py run --scenario ent-default --keep-orgs` (a stopped build can be resumed), or run `cci flow run prepare_rlm_org --org <alias>` again on an org you keep, where qb and q3 data reload in place.
5. Check [known limitations](known-limitations-264.md) before promising a feature in a demo.
