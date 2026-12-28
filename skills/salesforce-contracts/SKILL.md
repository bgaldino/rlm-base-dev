---
name: salesforce-contracts
description: >-
  Set up, configure, query, author, or troubleshoot Salesforce Contracts (CLM)
  in Revenue Cloud orgs and this Foundations repository. Use for contract types,
  lifecycle state models, clause libraries, document templates, Context Service,
  permissions, and CLM data migration. Read the release-matched Help and
  Salesforce Contracts guide snapshots before asserting product behavior.
metadata:
  area: knowledge
  title: "Salesforce Contracts"
  router: "Set up, query, author, or troubleshoot Salesforce Contracts CLM"
  writes_org: "true"
  min_door: "knowledge"
  full_doors: "build"
  org_needs: "contracts-license"
---

# Salesforce Contracts — Setup and Content Workflows

<!-- BEGIN GENERATED: needs -->
**Needs:** To read and plan: these skill files. To run every step: a full clone with the build toolchain (the `toolchain` skill). Other paths: from the plugin's or clone's root, else <https://github.com/bgaldino/rlm-base-dev/tree/main/>.

**Org needs:** run the queries in [org-needs.md](references/org-needs.md) before the first command.
<!-- END GENERATED: needs -->

Use this skill for Salesforce Contracts, Salesforce's CLM capability. It covers
org setup, clause and template content, lifecycle configuration, and diagnosis
in Salesforce orgs and the Revenue Cloud Foundations repository.

## Quick Rules

1. Establish the target Salesforce release and org type before relying on a
   feature or field; a fresh 264 org and an upgraded org can differ.
2. Read the matching release's Contracts Help snapshot for admin behavior and
   Contracts developer-guide snapshot for APIs, deployment, and object details.
3. Use the Revenue Cloud data-model skill for known relationships, then describe
   objects in the target org before writing or running SOQL.
4. Treat setup prerequisites as a dependency chain: feature/license access,
   settings and permissions, contract type/state configuration, then content
   and workflow verification.
5. Keep clause category configuration, clause sets, clause records, and clause
   content tokens aligned; migration order and lifecycle validations are significant.
6. Route document-template and ODT implementation details to
   `document-generation` and `odt-authoring`; use `context-service` for Context
   Definitions and mappings.
7. Distinguish Salesforce-documented behavior, what this repo deploys, and what
   a target org actually contains. Label any live verification with its org,
   release, and date.

## DO NOT

- Do not treat Revenue Cloud transaction-mgmt articles (`ind.qocal_*`) as the
  complete Salesforce Contracts Help corpus; CLM has its own `ind.sf_contracts_*`
  Help tree.
- Do not infer current availability or field legality from a different release's
  schema, permission sets, or org configuration.
- Do not invent field or relationship names. Run `sf sobject describe` against
  the target org and select only fields it reports.
- Do not change Active or Archived clause records as if they were ordinary
  mutable text. Follow documented clause lifecycle and version rules.
- Do not assume template metadata migration also migrates clause records or
  referenced files. Follow the target release's migration guide and validate
  dependencies first.
- Do not modify an org, activate content, send contracts for signature, or move
  lifecycle state unless the user requested that action.

## Entry Conditions

| Use this skill when… | Also read… |
|---|---|
| Enabling CLM or diagnosing missing setup | `references/setup-and-diagnostics.md` |
| Who can see or edit a contract (sharing, Restriction Rules, read-only) | `references/sharing-and-access.md`; check a user with `scripts/run_as_probe.py` (`apex-security-hardening`) |
| Contact roles, signature status, quote-to-contract start date | `references/contract-record-behaviors.md` |
| Querying contract, state, clause, or template configuration | `references/data-model-and-queries.md` and `revenue-cloud-data-model` |
| Creating or changing clauses or templates | `references/content-and-migration.md` |
| Editing document templates, tokens, or ODTs | `document-generation` and/or `odt-authoring` |
| Changing Context Definitions or mappings | `context-service` |
| Loading or extracting the shipped sample plan | `sfdmu-data-plans` |
| Grounding release-specific product behavior | `revenue-cloud-docs` |
| Expanding or certifying fields and relationships in the repository ERD | `schema-validation` |

## Workflow

1. **Scope the request.** Record release/API version, org type, feature/license
   availability, and whether the request concerns core Revenue Cloud contracts,
   Salesforce Contracts CLM, or both.
2. **Inspect sources.** Search the snapshot indexes and manifests for the relevant
   Help topics and developer-guide pages. Read the article/page, not only its
   title. If missing, use `revenue-cloud-docs` to assess snapshot coverage before
   relying on an external source.
3. **Inspect the repo and org.** Follow relevant build/data configuration in
   `cumulusci.yml`, the CLM data plan, metadata, and the data-model skill. In an
   org, use `sf sobject list` and `sf sobject describe`; then issue read-only SOQL
   using only confirmed fields and relationships. For repository ERD changes,
   use the release-matched schema-validation workflow and its platform schema checks;
   don't promote one org's field list directly into the canonical ERD.
4. **Work through dependencies.** Verify licenses, permissions, settings, sharing,
   contract types/record types, state models, context mappings, clause sets,
   clause content, and templates as applicable to the requested use case.
5. **Validate at the right level.** Check repository artifacts offline first.
   Confirm org-specific configuration and behavior in a compatible sandbox when
   the question depends on live state or the docs are inconclusive.
6. **Report evidence and gaps.** Cite snapshot paths and identify the release.
   Separate repository state from target-org state. State when missing access,
   licensing, or a thin/preview source prevents a conclusion.

## Examples

### Find guidance for a clause lifecycle question

Search `docs/salesforce/264/help/manifest.json` for clause topics, read the
matching article under `help/articles/`, and compare it with the relevant page in
`docs/salesforce/264/dev-guide-contracts/articles/`. Use the Help article for
admin steps and the Salesforce Contracts guide for schema, migration, or API
details.

### Diagnose a missing clause or template

Confirm the object and fields exist in the target org, query the clause category,
set, clause, and template records, and check status/version and referenced file
relationships. Then compare the findings with the documented lifecycle and
template prerequisites. See `references/data-model-and-queries.md` for SOQL patterns.

### Trace what Foundations seeds

Inspect `datasets/sfdmu/qb/en-US/qb-clm/README.md` and `export.json`. The shipped
plan upserts clause category configurations, state definitions and state action
definitions; state values, transitions and transition actions are insert-only
(`skipExistingRecords`, so an edited CSV row never updates an existing org row). The
`insert_clm_clause_sets` step then inserts the missing document clause sets (always
as Draft, leaving existing sets alone). Neither provides complete clause bodies or
document templates.
A non-scratch (prod) load runs the `load_clm_data_prod` flow: `insert_clm_data_prod` alone skips clause sets.
The `clm_data` flag is separate from the `clm` feature flag.

## Validation Checks

- Confirm every Salesforce product claim against a release-matched snapshot or
  clearly identify the external source and its date.
- Confirm each object, field, lookup, and relationship in the target org before
  using SOQL or recommending a data plan.
- Confirm clause category/set/clause/content-token migration order and clause lifecycle
  constraints before planning a content migration.
- Check CLM license and permission prerequisites against the target org, not only
  the permission-set group shipped in this repo.
- For repository changes, follow `doc-consistency` and the relevant document,
  Context Service, or SFDMU skill.

### Org read-back

Run these only for a write the user asked for (see DO NOT). Record the row counts you
need before the write.

- **Setting `Order.ContractId` on a Draft order, then activating** ([contract-record-behaviors.md](references/contract-record-behaviors.md)). Wait for the order `Status` to be Activated and the asset to exist. Read back `SELECT AssetId, ContractId FROM AssetContractRelationship WHERE AssetId IN ('<asset>')`; expect one row per new asset pointing at the contract. The asset's renewal fields stayed null even with `RenewalTerm2` and `RenewalTermUnit` on the contract (see contract-record-behaviors.md). A contract without an AppUsageAssignment for RevenueLifecycleManagement yields none.
- **CLM sample data** (`insert_clm_data`, `insert_clm_clause_sets`, `load_clm_data_prod`).
  Wait for: none (synchronous), but the platform creates the `Legal` state definition
  inactive, so a second `insert_clm_data` run is needed to activate it. For each object of
  the `qb-clm` plan query the org (`sf data query --target-org <sf_alias_or_username> --query "..."`) and compare
  with the plan CSV on the plan's key, not the name alone (state, transition and action names repeat
  across the `Legal` and `Contract LifeCycle Management` definitions):
  - `SELECT Name, IsActive, ReferenceObject, ReferenceField, VersionNumber, AdditionalField, AdditionalFieldValue FROM ObjectStateDefinition`;
  - `SELECT Name, ObjectStateDefinition.Name, ReferenceRecordAccessType FROM ObjectStateValue`, key (`Name`, definition);
  - `SELECT Name, ObjectStateDefinition.Name, FromState.Name, ToState.Name FROM ObjectStateTransition`, key (`Name`, definition), and the from and to states must equal the CSV's (a wrong parent lookup loads blank or is rejected);
  - `SELECT Name, ObjectStateDefinition.Name, ObjectStateTransition.Name, ObjectStateActionDefinition.Name, IsActive, DisplaySequence FROM ObjectStateTransitionAction`, key (`Name`, definition);
  - `SELECT Name, ActionType, DisplayLabel FROM ObjectStateActionDefinition` and `SELECT DeveloperName, MasterLabel, UsageType FROM ClauseCatgConfiguration` (keyed by `DeveloperName`, the CSV has no `Name`).

  A key missing from the org is a missing row, a key twice is a duplicate, an extra row (the platform also
  seeds some) is not a failure by itself. The three `skipExistingRecords` objects keep the org's values, so
  for them compare keys and lookups, not edited values.
  For `insert_clm_clause_sets` query `SELECT Name, Status, Category FROM DocumentClauseSet`
  (the task writes the `Category` picklist, not `CategoryReference`; map it via `ClauseCatgConfiguration`;
  no `LIMIT`): each CSV row appears once with its category, and
  `Status` is Draft whatever the CSV says.
- **Clause library writes** (insert Draft clauses and tokens, activate, deploy a `ClauseCatgConfiguration`, insert
  `QuoteClause`). Wait for: none (synchronous). Run the clause, token, `QuoteClause` and category queries in
  `references/content-and-migration.md` (*Clause lifecycle writes*): clause status as written (`Draft` after a Draft insert, `Active` after activation), `IsEligibleForTerms` as the token type
  predicts on an `Active` clause, set `Active` once a clause in it is, one token row per content token, one `QuoteClause` row per clause. Query for the token
  before retrying a failed token insert.
- **Restriction Rule** (Tooling `POST .../tooling/sobjects/RestrictionRule` or a deployed
  `.rule`). Wait for: none (synchronous). Query
  `SELECT Id, DeveloperName, IsActive FROM RestrictionRule WHERE DeveloperName = '<name>'`
  with `--use-tooling-api`: one row, `IsActive` as intended. Then `sf api request rest`
  GET of `/services/data/v68.0/tooling/sobjects/RestrictionRule/<Id>` and compare
  `Metadata` (`recordFilter`, `userCriteria`, `targetEntity`, `enforcementType`, `active`) with the body sent.
  Enforcement is a separate result: run `scripts/run_as_probe.py` as a user inside and one
  outside the criteria and compare the user-mode and system-mode counts with the intended
  filter (`apex-security-hardening`). After deleting a rule, the query returns no row.
- **Context Service for contracts** (`enable_clm_context_service`). The toggle has no API
  (`references/setup-and-diagnostics.md`): label it "unverified: human must read back" on the
  General Settings page. Its effect is readable: after `extend_context_contracts`,
  `SELECT DeveloperName FROM ContextDefinition WHERE DeveloperName LIKE '%ContractsContext%'`
  lists the base and `RLM_ContractsContext` definitions, and
  `SELECT ContextDefinitionId, ContextDefinition.DeveloperName, IsActive FROM ContextDefinitionVersion WHERE ContextDefinition.DeveloperName = 'RLM_ContractsContext'`
  shows exactly one active row; the `__stdctx` definitions have no version rows, so for those existence is the check.

## Sub-files

- Read [`setup-and-diagnostics.md`](references/setup-and-diagnostics.md) for setup and
  troubleshooting paths.
- Read [`content-and-migration.md`](references/content-and-migration.md) for clause and
  template workflows.
- Read [`data-model-and-queries.md`](references/data-model-and-queries.md) for schema
  discovery and safe, reusable SOQL examples.
- Read [`sharing-and-access.md`](references/sharing-and-access.md) for Contract sharing, the
  Contract-only permission-set and Restriction Rule controls, and their limits.
- Read [`contract-record-behaviors.md`](references/contract-record-behaviors.md) for
  `ContractContactRole`, e-signature status mapping and the quote-to-contract start date.
