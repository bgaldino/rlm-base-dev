---
name: headless-org-operations
description: >-
  Produce paste-ready, self-contained anonymous Apex (or sf CLI where Apex cannot) to operate Revenue Cloud
  orgs this repo already built, from a runner that has no checkout of the repo: a fleet or event-org
  execution runner, a support console, a one-off session. Covers discovering names from the target org,
  governor and bulk safety, and three worked operations: refresh Active decision tables, set the System
  Administrator default app, and enable Einstein and Agentforce platform settings with the scriptable
  Coworker permissions. Use when CCI tasks and repo scripts are unavailable. Decision table refresh
  internals: decision-tables. Workshop clone preparation: df-workshop-setup. With only a Salesforce MCP
  Server connector and neither a runner nor sf: mcp-integration (mcp-door.md).
metadata:
  area: builds
  title: "Headless Org Operations"
  router: "Run Apex or sf CLI against repo-built orgs from a runner with no repo checkout (refresh decision tables, default app, Einstein and Agentforce enablement)"
  writes_org: "true"
  min_door: "knowledge"
  full_doors: "workstation"
---

# Headless Org Operations — Apex snippets for repo-built orgs without the repo

<!-- BEGIN GENERATED: needs -->
**Needs:** To read and plan: these skill files. To run every step: the `sf` CLI or Python, and the repository files a step names (plugin or clone). Paths outside this folder: <https://github.com/bgaldino/rlm-base-dev/tree/main/> (the current release line).
<!-- END GENERATED: needs -->

Use this skill when a **repo-built org must be operated from a place that does not have this repository**:
CCI tasks, `scripts/`, the decision-table toolkit and `assemble_and_deploy_ux` are not on the machine, and the
only tools are **anonymous Apex** and the **`sf` CLI**, often run against many orgs at once. It teaches the
shape of a snippet that survives that: self-contained, discovers names from the org it runs in, and fails
softly on orgs that differ. Any agent can consume it; the snippets paste into any anonymous-Apex runner.

A third route to a built org exists for a person with neither a runner nor the `sf` CLI: an agent with a
Salesforce MCP Server connector on a prepared org (the setup the skill router labels `mcp`, which is not
the build's `mcp` feature flag). This skill's snippets and operations were not
run through it. See **A third route: the Salesforce MCP Server connector** for how far it reaches.

This skill owns the **no-repo, paste-into-runner** shape only. It routes, and does not restate, decision
table refresh internals ([decision-tables](../decision-tables/SKILL.md)) or workshop clone preparation
([df-workshop-setup](../df-workshop-setup/SKILL.md)).

## Quick Rules

1. **Discover, then act.** Query the target org for the names an operation needs (tables, apps, permission
   sets, licenses) at run time. A name in this skill is a dated snapshot, never the instruction. See
   **Discovery**.
2. **One snippet, no repo types** beyond what a built org already carries: standard and setup objects, the
   `RLM_DecisionTableManagerController` class, and the `RLM_Refresh_Decision_Tables_Bulk` flow
   [Repo: unpackaged/post_build_support/classes/RLM_DecisionTableManagerController.cls,
   unpackaged/post_build_support/flows/RLM_Refresh_Decision_Tables_Bulk.flow-meta.xml].
3. **Skip missing objects with a WARN; throw only when the operation's own core step fails.** A fleet differs
   org to org (Coworker on or off, an app present or not). A snippet that throws on a missing optional object
   fails the whole fleet.
4. **Log at `LoggingLevel.ERROR`.** A runner's default log level hides `DEBUG` and `FINE`. Print one summary
   line per operation with counts, so a fleet report can be read by `grep`.
5. **Accepted is not done.** An async refresh that returns `queuedCount` has been accepted, not completed.
   Give the reader a separate **verify** snippet and run it after a wait.
6. **Bulk safe by construction:** one query per object, collect into lists and maps, one DML per object, and
   no SOQL or DML inside a loop. The only loops that touch the platform are the callouts in
   **Governors and bulk safety**.
7. **Apex cannot do everything.** Metadata writes (Profile, Settings) go over a same-org SOAP callout; a few
   steps are UI only. See **When sf CLI or the UI is needed**.
8. **Re-runs must be safe.** Query current state first and write only the difference.

## DO NOT

- **DO NOT** call `refreshDecisionTable` from Apex (`Invocable.Action.createStandardAction` answers "isn't a
  valid action type"). Use the controller and its bulk flow, or REST
  `POST /actions/standard/refreshDecisionTable`
  [Repo: unpackaged/post_build_support/flows/RLM_Refresh_Decision_Tables_Bulk.flow-meta.xml].
- **DO NOT** DML `DecisionTable` from Apex to refresh it; the refresh is a flow or REST action only
  [Repo: skills/decision-tables/SKILL.md].
- **DO NOT** set `UserAppInfo.AppDefinitionId` from `AppMenuItem.ApplicationId`. That id can be a Connected
  Application (`02u…`) and the DML fails with `FIELD_INTEGRITY_EXCEPTION ... incorrect type`
  [inferred; recorded 2026-09-13 on an event org built by this repo, release not recorded]. Use
  `AppDefinition.DurableId`.
- **DO NOT** identify a decision table by `MasterLabel`; it is the constant `Decision Tables`. Use
  `DeveloperName` [Repo: skills/decision-tables/references/discovery.md].
- **DO NOT** hardcode a legacy app name such as a QBranch API name; resolve it from `AppMenuItem`, and
  tolerate its absence.
- **DO NOT** treat Coworker **Turn On / Confirm** as a Settings deploy or an Apex step. It is a Setup wizard
  with no public Apex or Metadata action [Help: Agentforce Coworker, Turn On Infrastructure]. Enabling
  `enableAgentPlatform` is the Agentforce platform setting, not Coworker infrastructure.
- **DO NOT** assign a license or permission set the org does not have, and do not assume `MySearchPsl` is
  required for Coworker; it is not part of the Coworker admin set in the recorded shape.
- **DO NOT** pass `access_token` to `sf` CLI commands; use `--target-org <sf_alias_or_username>`
  [Repo: AGENTS.md].
- **DO NOT** paste org URLs, usernames, aliases or fleet inventories into a public issue, pull request or
  this skill. Keep a runner's target list outside the repository.
- **DO NOT** run a destructive or fleet-wide write before running the discovery snippet on one org and
  reading its output.

## Entry Conditions

| Task | Use this skill? | Notes |
|------|-----------------|-------|
| Operate many repo-built orgs from an Apex or `sf` runner with no checkout | Yes | The reason this skill exists. |
| Read or change one built org with only a Salesforce MCP Server connector, no runner and no `sf` (`mcp`) | No | [mcp-door.md](../mcp-integration/references/mcp-door.md) in `mcp-integration`; see **A third route: the Salesforce MCP Server connector** below for what was measured. |
| Refresh decision tables where CCI is available | No | `cci task run` per [decision-tables](../decision-tables/SKILL.md). |
| Why a refresh or freshness reading is wrong | No | [decision-tables](../decision-tables/SKILL.md) `lifecycle-and-refresh.md`. |
| Prepare one clone for a Hands-On workshop | No | [df-workshop-setup](../df-workshop-setup/SKILL.md). |
| Write Apex that ships in the repo | No | [apex-security-hardening](../apex-security-hardening/SKILL.md) and `cci-orchestration`. |
| A build step fails | No | [troubleshooting](../troubleshooting/SKILL.md). |
| Choose CCI versus `sf` aliases | No | [cci-orchestration](../cci-orchestration/SKILL.md). |

## Discovery

Run the discovery snippet in [operations.md](references/operations.md) (**Discovery snippet**) on one target org first,
or the equivalent `sf data query` commands. Every operation below is written against these live answers, not
against the snapshot table:

| Need | Query | Why |
|------|-------|-----|
| Decision tables to refresh | `DecisionTable` where `Status = 'Active'` and `DataSourceType` in `SingleSobject`, `MultipleSobjects` | Counts and names differ per release and feature flag [Repo: skills/decision-tables/references/discovery.md]. |
| The target app | `AppDefinition` by `DeveloperName` | Gives the `DurableId` (`06m…` for a custom Lightning app). |
| Admin profile name | `Profile` where `Name = 'System Administrator'`; the Metadata `fullName` is `Admin` | The API name differs from the label [Repo: templates/profiles/base/Admin.profile-meta.xml]. |
| Coworker licenses | `PermissionSetLicense` by `DeveloperName` | Present only when Coworker is provisioned. |
| Coworker permissions | `PermissionSet` and `PermissionSetGroup` by `DeveloperName` or `MasterLabel` | Same. |
| Free license seats | `PermissionSetLicense.TotalLicenses` minus `UsedLicenses` | An assign fails when none are free. |

**Snapshot, not instruction** [inferred; recorded 2026-09-13 on orgs built by this repo and workshop clones,
release not recorded, so not a `Measured` tag]: the Coworker names seen on an org where Coworker was actually
on were permission sets
`AISearchAdmin` (Agentforce Coworker Admin) and `AISearchUser`, the group `Access_Ai_Search`, and the licenses
`AISearchAdminPsl`, `AISearchUserPsl`, `EinsteinGPTCopilotPsl`, `EinsteinAgentPsl`, `EinsteinAgentCWUPsl`. An
org where Coworker was off, and a fresh repo-built org, had none of the `AISearch*` objects or
`Access_Ai_Search`, but did have `EinsteinGPTCopilotPsl`. Re-run discovery; do not trust this list.
[Open: re-measure the Coworker object names on the active release; the 2026-09-13 record names no release]

## Governors and bulk safety

- **One transaction per anonymous run.** Limits are the synchronous ones: 100 SOQL queries, 150 DML
  statements, 100 callouts, 10,000 DML rows, 120 seconds of callout time in total [Dev guide: Apex Developer
  Guide, Execution Governors and Limits]. Count callouts, not just queries.
- **Callouts first, DML after.** A callout after an uncommitted DML in the same transaction throws, so order
  every snippet: queries, then callouts (Metadata SOAP), then DML.
- **Setup and non-setup DML do not mix.** `PermissionSetAssignment` and `PermissionSetLicenseAssign` are
  setup objects; do them in one transaction apart from non-setup DML on other objects [inferred; Dev guide:
  Apex Developer Guide, DML Operations, Mixed DML].
- **Use `Database.insert(list, false)`** and read each `SaveResult`, so one duplicate does not roll back the
  rest; log the failures once at the end.
- **Hourly refresh pools.** A full decision table refresh draws on an hourly pool, 40 Standard and 60
  Advanced per org, with CSV tables in the Advanced pool
  [Repo: skills/decision-tables/references/lifecycle-and-refresh.md].
  A built org holds roughly 40 to 45 tables, so an all-tables refresh can exceed one pool. Do not loop it.
  [Open: whether tables past the pool are rejected or deferred; run the refresh snippet with `maxTables` of 5
  on one org, then read `DTVERIFY`, and count Standard and Advanced tables before a fleet run]
- **Run level.** `refreshTables` is `with sharing` and refuses a user without Modify All Data and Customize
  Application [Repo: unpackaged/post_build_support/classes/RLM_DecisionTableManagerController.cls]. Run as a System
  Administrator.
- **Same-org callout shape.** Anonymous Apex can call its own org's Metadata SOAP endpoint with
  `URL.getOrgDomainUrl()` and `UserInfo.getSessionId()`. `scripts/apex/deactivateDecisionTables.apex` shows only
  that a same-org callout with those two works; it makes a Tooling REST PATCH with a Bearer header, not SOAP
  [Repo: scripts/apex/deactivateDecisionTables.apex]. The repo ships no Remote Site Setting or Named
  Credential, so that script is no evidence either way on whether the callout needs one.
  [Open: on one org, run the Settings snippet in operations.md and read the HTTP status; a Remote Site error
  means the endpoint must be allowed first. Whether a runner's session id is accepted is runner-specific]
  Before any Profile or Settings write, retrieve `Profile:Admin` and the Settings members with `sf` as the
  rollback copy; the SOAP snippets are [inferred, not run].

## When sf CLI or the UI is needed

| Step | Apex anonymous | `sf` CLI | UI |
|------|----------------|----------|----|
| Query and DML on standard or setup objects | Yes | `sf data query`, `sf data update record` | |
| Start a refresh of tables | Yes, through the controller | Not needed | |
| Profile or Settings metadata | Yes, same-org SOAP callout | `sf project deploy start` or `sf project retrieve start` with a sparse manifest | |
| Read a Metadata member list | Awkward | `sf org list metadata --metadata-type Settings --target-org <sf_alias_or_username>` | |
| Run a long script across orgs | Per org | `sf apex run --file <file> --target-org <sf_alias_or_username>` | |
| Coworker Turn On and Confirm | No | No | Setup, Get Started with Agentforce Coworker |
| Data Cloud activation | No | No | Setup |

Choose `sf` over Apex when the runner already holds an authenticated alias per org and the step is a
metadata deploy or retrieve; choose Apex when the runner can only execute anonymous Apex.

### A third route: the Salesforce MCP Server connector

An agent that has a Salesforce MCP Server connector on a prepared org (`mcp`) can reach that one org with
no runner and no `sf` CLI. "Prepared" means the org has the Headless Toolkit, a registered agent and the
server activated; the build's `mcp` feature flag does none of that. How to use it, and every measurement behind it, are in
[mcp-door.md](../mcp-integration/references/mcp-door.md); setup is in
[salesforce-mcp-server.md](../mcp-integration/references/salesforce-mcp-server.md). This skill links to them and
does not restate them. As far as `mcp-door.md` supports, on one scratch org with one client:

| Step | Through the connector | Source |
|------|-----------------------|--------|
| SOQL read (the **Discovery** queries are of this kind) | Measured for three other queries (one count, and two from another skill's discovery section), which matched `sf`; none of this skill's queries was run this way | `mcp-door.md`, *Reads: SOQL on the REST query path* |
| Create one record | Measured once | `mcp-door.md`, *Writes* |
| Update or delete a record | Not measured | `mcp-door.md`, *Writes* |
| Anonymous Apex, the refresh controller, Profile or Settings metadata, permission and license assignment | Not measured; use a runner or `sf` | Not covered by `mcp-door.md` |

A connector talks to exactly one org, so it is not a fleet route. Before any write through it, follow
`mcp-door.md`, *Writes* and *Org read-back*; its preconditions are not repeated here. The setup this
skill's steps need is still the `sf` CLI or Python and the repository files a step names
(`workstation`); the skill is not labelled for the connector route (`mcp`).

## Sub-files

- [operations.md](references/operations.md): read when writing the snippets: the discovery snippet and the three worked
  operations (refresh Active decision tables and verify; set the Administrator default app; enable Einstein
  and Agentforce platform and assign the scriptable Coworker permissions), each with its caveats.

## Examples

**Example 1 — a new operation.** "Run X on 300 event orgs." Run the discovery snippet on one org, write the
operation as queries then callouts then one DML per object, log one `ERROR`-level summary, add a verify
snippet, run on one org, then fan out.

**Example 2 — routing.** "Decision tables look stale after the load." Not this skill when the repo is
available: use `cci task run check_decision_table_freshness` per decision-tables. This skill applies when the
only tool is a runner.

**Example 3 — an optional object is missing.** The Coworker snippet finds no `AISearchAdmin`: it logs a WARN
and continues with the platform settings; the run does not throw.

## Validation Checks

- Each snippet parses as Apex: no SOQL or DML inside a loop, queries before callouts, callouts before DML.
- Names come from a query; the only literals are API names the operation sets, and each is checked for
  existence first.
- Logs use `LoggingLevel.ERROR`, with one summary line per operation.
- The snippet is idempotent: run it twice on one org; the second run changes nothing.
- A verify snippet or query confirms the end state after the async wait.
- No org URL, username, alias or fleet list appears in anything committed.
- Run `python scripts/ai/skill_manifest.py --check`, `python scripts/ai/check_skill_staleness.py` and
  `python scripts/ai/analyze_agent_tooling.py check`.

### Org read-back

Each snippet's `System.debug` summary is acceptance, not the stored state: read the state with a
separate query, from the runner or `sf data query --target-org <sf_alias_or_username>`, after any
async work. Record `T0` (UTC) before the write; each snippet's own verify is in
[operations.md](references/operations.md).

- **Decision table refresh.** Wait for: the queued refresh. Run the `DTVERIFY` snippet with `since` = `T0`
  until `notYet` is empty, for up to about 10 minutes. Of the names `DTREFRESH` requested, one in `failed` once it
  has left `notYet` or still there at the limit is a failure, and so is `notYet` still listing tables at the limit when
  all are requested (between batched runs, `notYet` that stops shrinking is the cue for the next run). It reads the later of
  `LastSyncDate` and `LastIncrementalSyncDate`, so it catches a table that never queued; it names only
  `Failed` and `CompletedWithWarnings` tables, not one still running, so query
  `SELECT DeveloperName, RefreshStatus, RefreshFailureReason FROM DecisionTable WHERE Status = 'Active' AND DataSourceType IN ('SingleSobject', 'MultipleSobjects')`
  (the tables `DTREFRESH` requests; CSV-upload and context tables never refresh). Read only the names
  `DTREFRESH` has requested so far: past `maxTables` a table waits for the next run and shows only its
  previous refresh status (blank if never refreshed) until then. Expect `Completed`
  (`CompletedWithWarnings` is finished but not a pass: report its `RefreshFailureReason`; `Initiated`,
  `InProgress` or any other non-blank value is still running; `Failed` is a failure). It checks refresh, not the lookup's stored values: that is
  `decision-tables` → **Org read-back**.
- **Default app.** Wait for: none (synchronous). Profile: retrieve `Profile:Admin` with
  `sf project retrieve start` and read its `applicationVisibilities`: the app has `default` and
  `visible` true (`DEFAULTAPP profile ok=true` shows acceptance only). Last-used app:
  `SELECT UserId, AppDefinitionId FROM UserAppInfo WHERE UserId IN (<admin ids>)` must return no row
  whose `AppDefinitionId` differs from `SELECT DurableId FROM AppDefinition WHERE DeveloperName = '<app>'`.
  A user with no `UserAppInfo` row, and what a user sees at next login, is unverified: human must
  read back.
- **Einstein and Agentforce settings.** Wait for: none (synchronous). Retrieve the three Settings
  members as for the rollback copy and read `enableEinsteinGptPlatform`, `enableEinsteinGptCopilot` and
  `enableAgentPlatform`: all true.
- **Coworker assignments.** Wait for: none (synchronous). For the administrator ids the snippet logged,
  query `PermissionSetLicenseAssign` (`AssigneeId`, `PermissionSetLicense.DeveloperName`) and
  `PermissionSetAssignment` (`AssigneeId`, `PermissionSet.Name`, `PermissionSetGroupId`): each admin
  holds each license and permission set discovered, directly or through the group. A `permFailed`
  count is not by itself a miss (the *Group-derived access* note), so compare the rows, not the count.
  That Coworker is turned on (Setup, Turn On and Confirm) is unverified: human must read back.
