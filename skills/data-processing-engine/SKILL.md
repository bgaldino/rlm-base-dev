---
name: data-processing-engine
description: >-
  Data Processing Engine (DPE) definitions, the BatchCalcJobDefinition metadata: read a node
  graph, author, deploy, activate, run and monitor one, and compute document totals, counts
  and groups with a context transformation. Use when a definition must filter, join, aggregate
  or write back data, a DPE run fails, or a DocGen template needs ContextTransformationName.
  Use context-service for the context definition and its saved filters, and
  document-generation for the .docx template.
metadata:
  area: configuration
  title: "Data Processing Engine"
  router: "Read, author, deploy, run and monitor **DPE definitions** (BatchCalcJobDefinition); compute document totals and groups with a context transformation"
  writes_org: "true"
  destructive: "true"
  org_needs: "dpe-license"
  min_door: "knowledge"
  full_doors: "workstation"
---

# Data Processing Engine — Definitions, Runs and Context Transformations

<!-- BEGIN GENERATED: needs -->
**Needs:** To read and plan: these skill files. To run every step: the `sf` CLI or Python, and the repository files a step names (plugin or clone). Paths outside this folder: <https://github.com/bgaldino/rlm-base-dev/tree/main/> (the current release line).

**Org needs:** run the queries in [org-needs.md](references/org-needs.md) before the first command.
<!-- END GENERATED: needs -->

A **Data Processing Engine (DPE) definition** is a graph of nodes: data sources feed filter, join, append, formula,
aggregate and hierarchy nodes, which end in writebacks to an object or to JSON. It runs as a batch job, on demand, or,
with `processType` `ContextService`, inside document generation, where it turns a context's records into totals and
groups. Any AI agent can use this skill.

`<skill_dir>` is the absolute path of this folder. Its scripts need Python and the `sf` CLI, and take the SF CLI alias
or username, never the CCI alias.

## Quick Rules

1. **The XML is the source.** Author or retrieve it, edit it, deploy it and read it back. Nodes are wired by `name`;
   [node-reference.md](references/node-reference.md) has every element.
2. **An active definition cannot be edited** [Help: ind.dpe_activate]. Deactivate, deploy, activate. `deploy_dpe.py`
   does all three, saves the org's version first and puts it back when the new one is refused: a definition left
   inactive stops whatever runs it.
3. **Test the file with `<status>Active</status>`.** An inactive deploy finds a bad formula or an unknown field. A node
   that nothing uses, or several JSON writebacks without a composite, is refused only on activation
   [Measured: 2026-12-27, 264, Enterprise scratch org].
4. **Choose how it runs first**: batch, on demand, or a context transformation. The choice sets the platform, the
   limits and the permission: [execution-platforms.md](references/execution-platforms.md).
5. **Only an active definition can run.** The action of an inactive or missing one answers `Invalid Action Name`
   [Measured: 2026-12-27, 264, Enterprise scratch org].
6. **`Completed` is not the check.** Query the records the writebacks target, or read the generated document.
7. **For a document, join on record ids and keep empty groups.** Use a `LeftOuter` join and `BLANKVALUE(x, 0)`:
   [context-service-transforms.md](references/context-service-transforms.md).

## DO NOT

- **DO NOT** run `run_dpe.py --confirm` before you know what the definition writes: a writeback can insert, update or
  **delete** records. Read the graph with `describe_dpe.py` first, and get the user's word for a delete.
- **DO NOT** run or edit a platform definition (such as `Create_Usage_Summary_v4`) to try something out: it writes
  real usage data. Use a definition you made.
- **DO NOT** treat a `Success` document or a `Completed` job as proof: a section can be empty without an error.
- **DO NOT** pass an access token to `sf` or to a script.

## Entry Conditions

| I need to | Do this |
|---|---|
| See which definitions an org has, and which are active | `list_dpe.py` |
| Understand a definition | `describe_dpe.py`, from the org or a file |
| Write or change one | [node-reference.md](references/node-reference.md), then `deploy_dpe.py` |
| Choose batch, on demand, Core, CRM Analytics or Data 360, or check a limit | [execution-platforms.md](references/execution-platforms.md) |
| Run one and wait for it | `run_dpe.py`; a failed job prints its failed parts |
| Compute totals, counts or groups for a document | [context-service-transforms.md](references/context-service-transforms.md); try the [sample](examples/README.md) first |
| Define the context, or only select, sort or limit rows (a saved filter) | [context-service](../context-service/SKILL.md) |
| Build the `.docx` template, or format values with an Apex plug-in | [document-generation](../document-generation/SKILL.md) |
| Import a data set into an org | [sfdmu-data-plans](../sfdmu-data-plans/SKILL.md) |

## Commands

```bash
python3 "<skill_dir>/scripts/list_dpe.py" --target-org <sf_alias_or_username>
python3 "<skill_dir>/scripts/describe_dpe.py" --target-org <sf_alias_or_username> --name <Name>
python3 "<skill_dir>/scripts/describe_dpe.py" --file <Name>.batchCalcJobDefinition
python3 "<skill_dir>/scripts/deploy_dpe.py" --target-org <sf_alias_or_username> --file <Name>.batchCalcJobDefinition --dry-run
python3 "<skill_dir>/scripts/run_dpe.py" --target-org <sf_alias_or_username> --name <Name> --list-inputs
python3 "<skill_dir>/scripts/run_dpe.py" --target-org <sf_alias_or_username> --name <Name> --input <variable>=<value>
```

- `deploy_dpe.py` deploys without `--dry-run`; `--keep-inactive` stops before activation. It takes both file names
  (`.batchCalcJobDefinition` and `-meta.xml`). Backups go to `.metadata-backups/` in the output folder: the repository
  root inside a clone, otherwise the folder you run it from.
- `run_dpe.py` prints the request; `--confirm` sends it. It cannot run a context transformation, which needs the
  context instance that document generation creates.
- By hand, a run is `POST /services/data/v<NN.0>/actions/custom/dataProcessingEngineAction/<Name>` with
  `{"inputs": [{"<variable>": "<value>"}]}`; a `GET` lists the inputs [Dev guide: dpe-actions-run-data-processing-engine].

## Examples

- "Which definitions are live?" `list_dpe.py`; a row that says `Inactive` cannot run.
- "The quote document needs a recurring total." A context transformation: filter, aggregate, `LeftOuter` join, JSON
  writeback. [The sample](examples/README.md) is that definition, with its context, data and template.
- "The run says it completed, but nothing changed." Look at the writeback's `operationType` and filters with
  `describe_dpe.py`, then at the job: `run_dpe.py` prints the record count and the failed parts.
- "I need to group by an amount." Group-by takes Text, Date and Date/Time fields [Help: ind.dpe_group_aggregate]: make
  a text bucket in a formula node and group by that.

## Validation Checks

- Offline: `describe_dpe.py --file` on the changed file shows the graph you meant, and `deploy_dpe.py --dry-run`
  shows what a deploy would do to the org's version.

### Org read-back

- **Deploy or activate.** Wait for: the deploy to end (the script waits). `deploy_dpe.py` reads `IsActive` and the
  nodes back and compares them with the file; by hand, run `list_dpe.py` and `describe_dpe.py --name <Name>`. Expect
  the status you set and every node of the file.
- **Run.** Wait for: a final `Status` on the job (`SELECT Status, ErrorDescription FROM BatchJob WHERE Id = '<id>'`;
  `run_dpe.py` polls it): `Completed`, `CompletedWithFailures`, `Failed` or `Canceled`
  [Dev guide: sforce-api-objects-batchjob]. Then query the fields the writeback targets and compare them with values
  you computed from the source rows before the run.
- **Context transformation.** Wait for: the document's status. Then download it and compare its totals and row counts
  with a SOQL `SUM` and `COUNT` over the same records.
