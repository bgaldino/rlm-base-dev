---
name: data-processing-engine
description: >-
  Data Processing Engine (DPE) definitions: read, author, deploy, activate, run and monitor
  BatchCalcJobDefinition, and the Context Service transform that computes DocGen totals. Use
  when a definition must aggregate, join or write back data, a DPE run fails, or a DocGen
  template needs ContextTransformationName; use context-service for the context itself and
  document-generation for the .docx.
metadata:
  area: configuration
  title: "Data Processing Engine"
  router: "Read, author, deploy, run and monitor **DPE definitions** (BatchCalcJobDefinition); Context Service transforms that compute DocGen totals. Sub-files: `references/node-reference.md`, `references/context-service-transforms.md`, `references/execution-platforms.md`"
  writes_org: "true"
  min_door: "knowledge"
  full_doors: "workstation"
---

# Data Processing Engine — Definitions, Runs & Context Transforms

<!-- BEGIN GENERATED: needs -->
**Needs:** To read and plan: these skill files. To run every step: the `sf` CLI or Python, and the repository files a step names (plugin or clone). Paths outside this folder: <https://github.com/bgaldino/rlm-base-dev/tree/main/> (the current release line).
<!-- END GENERATED: needs -->

A **Data Processing Engine (DPE) definition** is a node graph: data sources feed filter, join,
append, formula, group-aggregate and hierarchy nodes, which end in writebacks (object or JSON).
It runs as a batch job, on demand, or, with `processType: ContextService`, inside DocGen to turn
a context's records into computed values. This skill is for any AI agent. Help text is captured
under `docs/salesforce/264/help/articles/ind.dpe_*`; the developer reference under
`docs/salesforce/264/dev-guide-industries/articles/` (`meta_batchcalcjobdefinition.htm.md`,
`dpe-actions-run-data-processing-engine.md`, `batch-*`, `sforce-api-objects-batchjob*.md`).

> Pinned to Release 264 / API v68.0. Details that are not yet measured carry `[Open: ...]`.

## Quick Rules

1. **Where a definition lives.** Metadata API type `BatchCalcJobDefinition` (file
   `batchCalcJobDefinitions/<Name>.batchCalcJobDefinition`, API 51+), Tooling `BatchCalcJobDefinition`
   (DeveloperName, ProcessType, DefinitionRunMode, no status), and the queryable sObject
   `BatchCalcJobDefinitionView` (Name, ProcessType, DefinitionRunMode, **IsActive**, IsTemplate).
   `<status>` in the XML is `Active` or `Inactive`. [Measured: 2026-12-17, 264, dev org]
   Deploying a definition whose `<status>` is Active activates it at once; redeploying over an
   active one fails with "You can't edit an active Data Processing Engine definition", so
   deactivate (deploy `Inactive`), edit, redeploy. A destructive deploy deletes an inactive one.
   [Measured: 2026-12-17, 264, dev org]
2a. **Only an ACTIVE definition is invocable.** `dataProcessingEngineAction/<Name>` answers
   "Action name not found" for an inactive or missing one. `run_dpe.py --inputs` lists the input
   variables; two concurrent runs of one definition both complete. A filter that matches no rows
   gives a Completed job with null record counts. [Measured: 2026-12-17, 264, dev org]
2. **Source control is the XML.** Author or edit the XML, deploy with `sf project deploy`, never rebuild
   a graph by hand in the UI and call it done. Node element names and wiring: `references/node-reference.md`.
3. **An active definition cannot be edited in place.** Deactivate (deploy with `<status>Inactive</status>`),
   change, redeploy active, then read back. The repo pattern is `tasks/rlm_patch_liable_summary_dpe.py`:
   it restores the original, active, if the patched deploy fails, because a left-inactive definition stops
   its consumers silently. For any definition use `scripts/dpe/deploy_dpe.py`: it retrieves a backup, deploys
   it Inactive, deploys the new file Active, restores the backup on failure and reads `IsActive` back.
   A formula or datasource error surfaces only on the **Active** deploy (an Inactive deploy of the same
   file succeeds), so never judge a file by an Inactive deploy. [Measured: 2026-12-18, 264, dev org]
4. **Pick the run path first.** Batch (`DefinitionRunMode: Batch`), on demand (`OnDemand`, needs the "Run
   Data Processing Engine Definitions On Demand" permission and fits 25 nodes, 10 s sync / 60 s async,
   50,000 input records, 14 MB JSON, 10,000 writeback records), or Context Service (see
   `references/context-service-transforms.md`). [Help: ind.dpe_on_demand_limits]
5. **Run with the invocable action** `POST /services/data/vXX.X/actions/custom/dataProcessingEngineAction/<Name>`;
   it returns a `batchJobId`. Two simultaneous runs with the same input variables are refused.
   [Dev guide: dpe-actions-run-data-processing-engine] Use `scripts/dpe/run_dpe.py`.
6. **Monitor with BatchJob, BatchJobPart, BatchJobPartFailedRecord.** `Status` is one of Submitted,
   QueueingInProgress, Queued, InProgress, Completed, CompletedWithFailures, Failed, Canceling, Canceled.
   Completed, CompletedWithFailures, Failed and Canceled end a run. [Dev guide: sforce-api-objects-batchjob]
7. **Group-by only on Text, Date or Date/Time fields.** Formula-derive a text bucket first when you need
   to group on anything else. [Help: ind.dpe_group_aggregate]
8b. **`processType` decides which nodes a definition can use.** The default (`DataProcessingEngine`) is general
   purpose; product-specific values belong to that product's team, which decides the custom nodes it ships. The
   Revenue Cloud ones to know: `ContextService` (API 67+; Context Service and DocGen transforms),
   `InvoiceGeneration` and `BillingSchedulesforInvoiceGeneration` (billing), `UsageManagement` (usage summaries),
   `RevenueTransactionManagement`, `ProductCatalogManagement`, `PriceProtection`, `Rebates`. A custom node (for
   example Invoice Generation's "Create Billing Period Items") appears only for the Process Type that registered
   it; customers can use these nodes but cannot add their own or plug in Apex. Hooks cannot bypass DPE's own
   checks (the writeback user still needs access to the target object). The full value list is the `processType`
   row of `meta_batchcalcjobdefinition.htm.md` in the 264 dev guide; no official per-type restriction list exists
   (ask the DPE team, Slack #dpe-queries). **Unverified, from internal Slack (2026-12-18); confirm before telling
   a customer:** from 266 batch DPE is included in Professional, Enterprise, Unlimited, Performance and Developer
   editions, while on-demand (Core) runs need an extra license (for example Revenue Management, Financial
   Services Cloud, CSV Data Management, or the DPE On Demand add-on).
8a. **Data Preview is Builder-only and does not cover Context Service DPEs.** No documented API exists for the
   Builder's Generate Data Preview button. Per the Help it skips Context data source nodes, data source subtype
   nodes and composite writebacks (every context transform uses all three), and group/aggregate and formula
   nodes with some functions; its results are not the real output. To see what a context transform produced,
   generate a document and read it, or use the debug plug-in in `references/context-service-transforms.md`.
   [Help: ind.dpe_data_preview, ind.dpe_on_demand_data_preview; no API found, 2026-12-18]
8. **A write is not done until read back.** See Validation Checks → Org read-back.

## DO NOT

1. **DO NOT** run a platform definition (`Create_Usage_Summary_v4`, `Create_Liable_Summary_v4`) to test
   tooling: it writes real usage data. Test on a definition you created.
2. **DO NOT** deploy over an active definition without the deactivate/redeploy cycle in Quick Rule 3.
3. **DO NOT** pass an access token to `sf` or the scripts; `--target-org` takes the SF CLI alias or
   username, never the CCI alias.
4. **DO NOT** treat `Completed` on a BatchJob as the read-back. Query the written records.
5. **DO NOT** hand-edit a captured Help article; recapture with `scripts/doc_snapshot`.
6. **DO NOT** interpolate an unvalidated name into SOQL or a path; the scripts reject non-identifiers.

## Entry Conditions

| I need to... | Do this |
|--------------|---------|
| See which definitions an org has, and which are active | `python scripts/dpe/list_dpe.py --target-org <sf_alias_or_username>` (`--all` adds platform templates) |
| Understand a definition's graph | `python scripts/dpe/describe_dpe.py --target-org <sf_alias_or_username> --name <Name>`; offline with `--file <x>.batchCalcJobDefinition` |
| Change a definition that may be active | `python scripts/dpe/deploy_dpe.py --target-org <sf_alias_or_username> --file <Name>.batchCalcJobDefinition` (`--dry-run` shows the plan; `--keep-inactive` stops short of activating) |
| Run one and wait for it | `python scripts/dpe/run_dpe.py --target-org <sf_alias_or_username> --name <Name> [--input k=v] --confirm` (previews without `--confirm`) |
| Write or change a definition | `references/node-reference.md`, then deploy the XML and read it back |
| Choose or migrate the platform (Core, CRM Analytics, Data Cloud); platform-only features and limits | `references/execution-platforms.md` |
| Compute totals, counts or groups for a DocGen template (working XML, context, seed and templates: `examples/README.md`, `examples/Sample_Context_Transform.batchCalcJobDefinition`; with a filter, aggregate and join: `examples/Sample_Context_Aggregate.batchCalcJobDefinition`; with a group writeback: `examples/Sample_Context_Group.batchCalcJobDefinition`) | `references/context-service-transforms.md`; template side: `skills/document-generation/SKILL.md` |
| Define the context a transform reads | `skills/context-service/SKILL.md` |
| Look up a node, limit or setup step | `docs/salesforce/264/help/articles/ind.dpe_*` (index: `docs/salesforce/264/help/index.md`) |
| A run failed | BatchJob `ErrorDescription`, then BatchJobPart and BatchJobPartFailedRecord; `run_dpe.py` prints the failed parts |

## Lifecycle

1. **Retrieve**: `sf project retrieve start --metadata BatchCalcJobDefinition:<Name> --target-metadata-dir <dir> --unzip`.
   A missing component exits 0 and writes only `package.xml`: check the file exists.
2. **Edit** the XML (nodes are order-independent; wiring is by `name` in `sourceName`, `sources`,
   `primarySourceName`, `secondarySourceName`).
3. **Deploy**, then **activate** by deploying `<status>Active</status>`. Activation is where wiring errors
   surface (for a context transform, an uncovered context node or a missing composite writeback).
4. **Run** with `run_dpe.py`; **monitor** BatchJob; **read back** the written records.

Repo instances: `unpackaged/post_quantumbit/batchCalcJobDefinitions/RLM_Import_Quote_Lines_With_Multi_Currency_Billing.batchCalcJobDefinition-meta.xml`
(on demand, deploys Inactive in an org that has not activated it), and the platform's usage and liable
summary definitions, patched by `tasks/rlm_patch_liable_summary_dpe.py`.

## Examples

- "Which DPEs are live?" → `list_dpe.py`; a row with `Inactive` will not run.
- "Why does my aggregate not group on Amount?" → group-by fields must be Text, Date or Date/Time; add a
  formula node that casts to text and group on its alias.
- "Totals for a DocGen report" → Context Service transform, not an Apex stamp:
  `references/context-service-transforms.md`.

## Validation Checks

- `python tests/test_dpe_scripts.py` (offline, fake `sf`).
- After editing the skill or its sub-files: `python scripts/ai/generate_skill_manifest.py` then
  `python scripts/ai/pr_gate.py --base origin/main`.
- `describe_dpe.py --file <xml>` on a changed definition, before deploying, to check the graph reads as intended.

### Org read-back

- **Deploy or activate a definition.** Wait for: the deploy to finish (`sf project deploy start --wait`).
  Run `python scripts/dpe/list_dpe.py --target-org <sf_alias_or_username>` and expect one row for the name
  with `IsActive` equal to the state you set; then `describe_dpe.py --name <Name>` and expect the node
  count and `<status>` you deployed.
- **Run a definition** (`run_dpe.py`). Wait for: BatchJob `Status` to be terminal (the script polls; still
  not terminal after its `--timeout` is a failure). Expect `Completed`, with no BatchJobPart in
  `Failed` or `CompletedWithFailures`. Then query the records the writebacks target
  (`sf data query -q "SELECT ... FROM <target object>" --target-org <sf_alias_or_username>`) and compare
  with the totals you computed independently from the source rows (a SOQL aggregate over the same data).
  The job status alone is not the read-back.
