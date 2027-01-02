# The Salesforce MCP Server and the Headless Toolkit

Sub-file of [SKILL.md](../SKILL.md). The GA hosted server `platform/headless` (264.15 and
later): how an org gets the Headless Toolkit that it needs, how a client authenticates
through a registered agent, and what that means for the repo's `RLM_McpClient` and server
lists. The build does not register an agent; see *What this means for the repo*.

Standard tag for the spike measurements below: [Measured: 2026-12-18, 264, `ent-r0` scratch
org (USA1000) unless another org is named]. Permission probes across pods: [Measured:
2026-12-18, 264 orgs on USA840 and USA1016, 266 orgs on USA794 and USA796].

## Timeline

| When | Change | Source |
|---|---|---|
| 264.15 (GA 2026-12-08) | The Salesforce MCP Server (`platform/headless`, API v68.0) is GA. The Headless Toolkit app comes with the edition licence. A **new** External Client App can no longer add the `mcp_api` scope, and a package version that carries the scope is rejected [Platform roadmap, not measured]. | [Public docs: hosted MCP servers, read 2026-12-18] |
| 2027-03-08 | The Headless 360 MCP Server (Beta, `platform/headless-360`) retires. | [Public docs: hosted MCP servers, read 2026-12-18] |
| 266.4 | MCP tools unification: tools are merged and renamed; the new names are not yet measured. [Open: list tools on a 266.4 org] | [Platform roadmap, not measured] |
| 2027-12-08 | The org accepts MCP requests only from registered agents. An ECA that already has `mcp_api`, such as `RLM_McpClient`, works until then. | [Measured: Setup banner "Beginning 2027-12-08, this org will accept MCP requests only from registered agents."] |

Re-check any tool name written into a prompt, a connector config or a skill once the org is on 266.4.

## How an org gets the Headless Toolkit

1. **There is no scratch feature, add-on or permission set licence to request.** The
   Toolkit is an org permission provisioned from API 264, which scratch org definitions
   are deliberately not allowed to request, so no `features:` entry exists or is needed in
   a scratch definition. [Platform behaviour, traced]
2. **The edition licence turns it on.** Enterprise, Unlimited, Developer, Performance,
   Professional and the Government and China variants, among others, include it. Access
   also needs an internal release switch; the access check requires both.
   [Platform behaviour, traced] [Open: whether the switch is on for every production org]
3. **When the org was created decides it.**
   - An org created on 264.15 or later gets the permission when it is created.
   - Existing production orgs get it from a background licence job, which **skips**
     scratch orgs, internal orgs and orgs without a valid edition licence.
     [Platform roadmap, not measured]
   - So a scratch org created before 264.15 reached its pod never gets it. [inferred]
   - Every other org probed on 2026-12-18 had `HeadlessToolkitManage` and the
     `PermissionsHeadlessToolkitAccess` field: TSOs, trials and dev hubs on 264 and 266,
     and the `ent-r0` scratch org created on 264.15. The workshop org in item 4 is the
     exception; the template-based `tfid-cdo` had both but no AppMenuItem row (item 5).
     [Measured]
4. **A Trialforce spin can lack it (copy mechanism inferred).** A workshop org spun on 2026-12-08
   from a template whose source org (TSO) was an `ent-r1` scratch org had no
   `HeadlessToolkitManage`, no `PermissionsHeadlessToolkitAccess` field and no app, on
   264.15.6. [Measured: 2026-12-18, workshop trial org, USA1016] The reading is that a
   signup copies the template's org permissions, and that the TSO, a scratch org created
   before 264.15 and skipped by the background licence job, never had the permission.
   [inferred] The workshop template's TSO was not among the orgs probed. [Open: query `HeadlessToolkitManage` on the workshop template's TSO; trace how a Trialforce signup copies org permissions]
   - **Fix:** build a new TSO from a scratch org created on 264.15 or later, confirm
     `HeadlessToolkitManage` exists on it, then capture a new template and TFID.
     Re-capturing from the old TSO helps only if the TSO already has the permission set.
     Internal support tooling cannot set the permission.
5. **A template-built scratch org can have the Toolkit without an AppMenuItem row.** A
   scratch org built from a template (`orgs/tfid/*`, `template:` instead of `edition:`) is
   read to take its org permissions from that template. [inferred] `tfid-cdo` had the
   permission set, assigned to the admin, and `SetupEntityAccess` rows for the app's tab
   set on System Administrator and about 50 other profiles, yet no `HeadlessToolkit`
   AppMenuItem row. The app still loaded by address on the `<My Domain>.scratch.lightning.force.com`
   host, and showed "This app couldn't load" on the `<My Domain>.scratch.my.salesforce.com`
   host. [Measured: 2026-12-18, `tfid-cdo` scratch org, USA1000] Open the app by address on
   the Lightning host; a missing AppMenuItem row does not mean the org lacks the Toolkit.
   [Open: why the AppMenuItem row is missing on a template-built org]

## Access, billing and Revenue Cloud tools

- **Assign `HeadlessToolkitManage`** ("Manage Headless Toolkit"). It grants
  `HeadlessToolkitAccess`, `ManageAgenticIdentity` and `ViewAgentObservability`, is
  tied to the Salesforce user licence, and is assigned to nobody by default; Setup assigns it to
  the admin who turns on the Claude card. [Platform behaviour, traced] [Measured: 0 assignments on every org
  probed] With `mcp` on and `tso` off, `prepare_mcp` step 6 assigns it to the build user, the CCI
  org's default user (`org_config.username`). [Repo: cumulusci.yml] A rerun read it back held: see the `headless-360` item below.
- **The app is `/lwr/application/eah-app`**, the AppMenuItem's `StartUrl`.
  `/lightning/app/standard__HeadlessToolkit` shows "This app doesn't have any navigation
  items". An `AppMenuItem` query returns no row for a user without
  `HeadlessToolkitAccess`. [Measured] On the measured template-built org it returned none
  even with it, and the app loaded on the `.lightning.force.com` host but not on
  `.my.salesforce.com` (item 5). [Measured: 2026-12-18, `tfid-cdo` scratch org]
- **Production orgs need usage-based billing** (Flex Credits, Digital Wallet) to register
  an agent or activate the server; Developer Edition and sandboxes do not.
  [Help: `platform.headless_toolkit_app_org_prep`] A scratch org registered and activated
  with no billing prompt. [Measured] A known defect greys out "Register an agent" with
  "Actions restricted"; a fix is in a 264 patch. [Platform notice, not measured]
  [Open: whether a Trialforce trial counts as production for this check]
- **Revenue Cloud tools on this server** need `RevAgenticApiAccess`, and
  `RevAgenticApiAdminAccess` for the admin tools. They come with the Revenue Cloud user
  licence but are granted through a permission set. [Platform notice, not measured]
  No platform permission set grants either. A build with `agents` on deploys
  `RLM_AgentAccess` and `RLM_AgentAccessAdmin` (`unpackaged/post_agent_access`) and assigns
  both to the build user, and the first to the `salesrep` persona when `personas` is on.
  The `ent-r0` scratch admin had neither. Without them, discover queries returned mostly
  other products' actions for Revenue Cloud tasks. With both assigned
  through a custom permission set, queries to create, price or place a quote, or place a
  sales transaction, returned `sor://sales-transaction-management`; queries for products,
  selling models and price book entries, bundle configuration and usage rating still
  returned other products' actions, and a price-waterfall query found no pricing tool.
  Only `discover` was run; the sales transaction tool was not called. [Measured:
  2026-12-18, `ent-r0` scratch org] [Open: which permission or server
  (the pricing server is not activated there) closes the catalog, configurator, usage and
  pricing gaps]

## Registering an agent and connecting a client

1. **Register in the app:** Register an agent. [Measured]
   - **Name and platform.** "On a provider's server" gives a confidential client, "On a
     user's local machine" a public one.
   - **Authentication.** Salesforce OAuth with **one** redirect URL, or a third-party
     identity provider (ID-JAG). [Platform notice, not measured]
   - **Permission set**, optional. With none, users authorize themselves. The agent's ECA
     cannot take a standard or managed-package permission set, so use a custom one.
     [Platform notice, not measured]
   - **Scoped access**, optional.
   - **For Claude Code on your own machine**, pick "On a user's local machine" and give its callback
     as the one redirect URL: `http://localhost:8080/callback`, to match `--callback-port 8080`
     in item 5. [inferred] [Open: whether a registered agent accepts
     `http://localhost:*/callback`, as `RLM_McpClient`'s list does] This skill's scripts are not a
     measured client of a registered agent (client-tooling.md, *Registered agents*). For the
     permission set, leave the field blank to let each user authorize the agent at sign-in. Use
     the placeholder `<Agent ID>`, not the real ID, in anything you commit or share.
2. **What registration creates:** a managed ECA `AiAgent_<Name>` (`DistributionState`
   `Managed`), a user of type `AiAgentUser` with no profile, and an `AiAgent` record. The
   Agent ID it shows is the ECA's consumer key. [Measured]
3. **No API or metadata route is known.** The app posts to
   `/services/data/v68.0/connect/identity/externalaiagentsetup/config`, but every path under
   `externalaiagentsetup` returned NOT_FOUND to an `sf` CLI session. [Measured] The resource
   admits only requests from the Lightning UI, checks Manage Agentic Identity and an
   internal switch, and is hidden from Apex. [Platform behaviour, traced]
   So it is a UI-only API, not an integration route. No public metadata type describes a registered agent, and an earlier
   attempt to deploy one on a 68.0 trial org returned `INVALID_TYPE`. [Measured] A build
   cannot ship a registered agent today. [Open: whether a public metadata type for agent
   registration arrives, and which field links it to the managed ECA]
4. **Activate the server.** Setup's Activate writes a Tooling `McpServerAccess` row
   `DeveloperName=platform_headless`, `MasterLabel=headless`, `Active=true`, `McpServerId`
   null: the shape `configure_mcp_servers` writes for a hosted server. [Measured] It is in
   `SALESFORCE_MCP_SERVER` [Repo: tasks/rlm_mcp.py], which `prepare_mcp` activates with
   `tso` off (its rerun read-back: *What this means for the repo*). A TSO deliberately gets none of these rows nor `HeadlessToolkitManage`, and no flow
   runs on an org spun from it: run `cci task run configure_salesforce_mcp_server` and assign
   `HeadlessToolkitManage` by hand, which the spin may lack (item 4 of *How an org gets the
   Headless Toolkit*; SKILL.md Quick Rule 9). The detail page showed "This server no
   longer accepts requests" before and after activation, yet the server answered.
   [Measured] The page shows that banner when the server is end-of-life, when activation
   is blocked on an active server, **or** when a GA server runs in an org without Flex
   Credits consumption billing. [Platform behaviour, traced] On a scratch org it is the
   billing case, and it does not stop the server.
   [inferred, from the measured answer]
5. **Connect.** The endpoint is
   `https://api.salesforce.com/platform/mcp/v1/d/<My Domain prefix>/platform/headless`.
   - An unauthenticated call gets 401 "JWT Token is required", with no `WWW-Authenticate`
     header. [Measured]
   - `/.well-known/oauth-protected-resource/<path>` on `api.salesforce.com` names the org's
     My Domain as authorization server, with scopes `mcp_api` and `refresh_token`. [Measured]
   - Claude Code: `claude mcp add --transport http --client-id <Agent ID> --callback-port 8080 <name> <url>`,
     then `claude mcp login`. The server exposed `discover`, `describe`, `dispatch`,
     `dispatch_readonly` and `display_widget`. A `dispatch_readonly` SOQL count matched
     `sf`. [Measured] The public reference lists a sixth, `salesforce_home`, which this 264.15 org
     did not list. [Public docs: hosted MCP servers reference, read 2027-01-01] How to use the tools for reads and writes once
     connected, and what was measured through them: [mcp-door.md](mcp-door.md).

## What the activated servers expose

Only `platform_headless` was listed by a client (item 5 above); the other tool names come from the
public reference and traced source. `McpServerToolDefinition` held only the custom server's tools
[Measured: 2027-01-01, 264.15, scratch], so hosted tools cannot be listed from Tooling. [inferred]

- **`platform_headless` (`headless`)**: a client listed `discover`, `describe`, `dispatch`,
  `dispatch_readonly` and `display_widget` (item 5, a 264.15 org); the public reference adds
  `salesforce_home`, which that org did not list [Open: whether a later patch lists it]. `dispatch` is the only write path; on the app's Governance tab
  an admin can turn it off and choose "Don't require consent" or "Require consent every 15 minutes"
  (when consent is required, reads need it too). A `dispatch_readonly` call that attempts DML gets
  `INVALID_OPERATION`. [Public docs: hosted MCP servers reference, read 2027-01-01]
- **`platform_sobject_reads` (`sobject-reads` [inferred])**: read-only: `getObjectSchema`, `soqlQuery`, `find`,
  `getUserInfo`, `listRecentSobjectRecords`, `getRelatedRecords`. [Public docs: SObject Reads
  reference, read 2027-01-01]
- **`industries_pricing_ngp` (`pricing-ngp` [inferred])**: Salesforce Pricing, targeted at sandbox, scratch
  and Developer Edition orgs; access requires Salesforce Pricing. [Platform behaviour, traced] Reads:
  `get_price_waterfall` (the persisted waterfall), `get_pricing_recipe`, `get_api_execution_logs`,
  `get_pricing_execution_line_item_details`, `get_pricing_process_execution`. Pricing calls:
  `salesforce_headless_pricing` (creates and hydrates a context instance and prices it in one request)
  and `salesforce_pricing` (prices an existing context instance). Two tools change the org:
  [Platform behaviour, traced]
  - `sync_pricing_data` refreshes the data in the pricing lookup tables, the same job as the
    repo's `sync_pricing_data` task [inferred] and the Pricing Data Sync Connect resource, which
    syncs the default recipe's tables or those of a given `pricingRecipeId`. [Dev guide:
    connect-resources-pricing-data-sync] [Repo: tasks/rlm_sync_pricing_data.py] Read back with the
    decision-tables skill's *Org read-back*, for the tables that recipe maps (the
    `PricingRecipeTableMapping` query in pricing-setup): each table's later sync stamp must pass the
    time of the call, with the other checks that section lists. Without `cci`, run its `DecisionTable`
    query through `dispatch_readonly`. A Fresh result from `check_decision_table_freshness`
    alone does not show that the call ran: the tables may have been Fresh before it. [inferred]
  - `create_pricing_recipe` maps lookup tables (each with a pricing component type) and a procedure
    onto an **existing** recipe, through the Pricing Recipe Mapping resource; it does not create the
    recipe. It needs the pricing admin user permission. [Platform behaviour, traced] [Dev guide:
    connect-resources-price-recipe-mapping] Read back with the `PricingRecipeTableMapping` query in
    pricing-setup, run before and after the call: the mappings you asked for must be the new rows,
    and the rows from before unchanged (one row per type can already be there from the build). A mapping made this way is not in
    `datasets/tooling/PricingRecipeTableMappings/`, so a rebuilt org likely does not have it. [inferred]
- [Open: `tools/list` on `sobject-reads` and `pricing-ngp`, whether a registered agent's token
  reaches them, and their endpoint paths; only `platform/headless` was called]

### Never activated: `metadata_experts` and `salesforce_api_context`

The task drops any DeveloperName containing either (`NEVER_ACTIVATED`); the bullets use the
servers' labels [inferred]. [Repo:
tasks/rlm_mcp.py] The repo records no reason; the one below is [inferred] from what each serves.

- **`metadata-experts`** (production-targeted, with its own org opt-in) has one tool that runs a
  metadata type's own invocable actions for `CustomApplication`, `CustomTab`, `FlexiPage` and
  Experience sites (LWR, React), to generate supported metadata. [Platform behaviour, traced] With an
  admin's token it can change apps, tabs, pages and sites with that admin's reach. [Open: which of
  its actions write] A change made through it is not in the repo's sources, so a rebuild does not
  carry it unless it is captured (UX drift: repo-integration). [inferred]
- **`salesforce-api-context`** (declared Preview) has six read tools that describe Data, Tooling and
  metadata types and their fields. [Platform behaviour, traced] It is an authoring aid, not an org
  surface, and the build has no use for a Preview server. No task in this repo activates either.

## What this means for the repo

- **`RLM_McpClient` is the pre-264.15 auth path.** It keeps working where it is already
  deployed until 2027-12-08 [Measured: Setup banner], and it does not authenticate the
  Salesforce MCP Server, which needs a registered agent [Public docs: hosted MCP servers]. On an org
  created on 264.15 or later, the `RLM_McpClient` deploy is refused and rolls back:
  `ExtlClntAppOauthSettings RLM_McpClient_oauth`: "You can't add the MCP OAuth scope to
  this external client app." [Measured: 2026-12-18, `ent-r0` scratch org] In the same deploy
  `RLM_McpClient_glbloauth` and `RLM_McpClient_oauthPlcy` can fail for want of the refused OAuth
  settings. CCI logs the refusal and any of those failures as one `[Failed]` error message
  [Measured: 2027-01-01, 264.15, scratch]; when nothing else failed, `deploy_post_mcp` then logs a
  warning and succeeds. Any other deploy failure fails the task, and the flow with it. [Repo: tasks/rlm_mcp.py] `prepare_mcp` step 6
  passes `force__HeadlessToolkitManage`: it logs a warning when the org has no `HeadlessToolkitManage`
  set in the `force` namespace, and assigns only that set by its Id (an un-namespaced or other
  package's set of that Name never); any other assignment failure fails the step. The running user
  and that set are the shipped options; a `user_alias` or `api_names` override retargets the
  assignment and its read-back, and the passing line names the alias (or "running user") and the
  set it compared. [Repo: tasks/rlm_mcp.py]
- **`headless-360` in `PLATFORM_HOSTED` retires 2027-03-08.** Its replacement,
  `platform_headless`, is in `SALESFORCE_MCP_SERVER` (`-o salesforce_mcp_server True`), so
  `-o platform_servers True` activates `sobject-all` and `headless-360` only. On a rerun of
  `configure_salesforce_mcp_server` all three rows read back Active with no server link, and the
  `prepare_mcp` step 6 assignment read back held [Measured: 2027-01-01, 264.15 scratch org]: that
  shows stored rows and an existing assignment, not their first creation.
  On an org that does not register these names (a 264 patch before 264.15), the create is
  read as a custom server ("McpServerId is required"); for these three rows only, the task
  reports that as NOT OFFERED and skips it, so the build goes on. [Repo: tasks/rlm_mcp.py] [inferred]
- **The Revenue Cloud hosted servers check product licences.** `revenue-cloud` needs
  Revenue Cloud quoting and either the Revenue Cloud MCP pilot permission or Slack for
  Revenue, and targets production orgs; `revenue-configurator` needs the configurator
  and the pilot permission, and targets sandboxes; `revenue-cloud-billing` needs
  invoicing and the pilot permission, and targets internal orgs only. The pricing server is
  `industries_pricing_ngp` (above): it needs Salesforce Pricing and targets sandbox, scratch and Developer
  Edition orgs.
  [Platform behaviour, traced]
- **The hosted `revenue-cloud` server (Revenue Cloud MCP pilot) is being withdrawn.**
  Revenue Cloud tools are on the Salesforce MCP Server [Platform roadmap, not measured];
  sales transactions were found there, with the gaps in *Access, billing and Revenue
  Cloud tools* still open. Don't write new client code
  on `revenue-cloud`; `CORE_HOSTED` and this skill's client scripts keep it for orgs that still have
  the pilot.
- **The custom `RLMSalesTransactions` server** still authenticates through `RLM_McpClient`.
  [Open: whether a registered agent's token can call a custom server, and the client path
  after 2027-12-08]

## Validation Checks

```bash
# Does the org have the Toolkit? One row (the platform's set is namespace force; another
# package's set of that Name is not it, and step 6 skips it), and the field exists.
sf data query -q "SELECT Id, Name, NamespacePrefix FROM PermissionSet WHERE Name = 'HeadlessToolkitManage' AND NamespacePrefix = 'force'" \
  --target-org <sf_alias_or_username>
sf sobject describe --sobject PermissionSet --target-org <sf_alias_or_username> --json \
  | jq -e '.result.fields[] | select(.name == "PermissionsHeadlessToolkitAccess") | .name'

# Who has it (the platform's set is namespace force; another package's set of that Name is not it)
sf data query -q "SELECT Assignee.Username FROM PermissionSetAssignment WHERE PermissionSet.Name = 'HeadlessToolkitManage' AND PermissionSet.NamespacePrefix = 'force'" \
  --target-org <sf_alias_or_username>

# The app (no row without HeadlessToolkitAccess; a template-built org can return none even
# with it, so open /lwr/application/eah-app on the Lightning host before concluding;
# Name = 'HeadlessToolkit' is the measured AppMenuItem name)
sf data query -q "SELECT Name, StartUrl, IsAccessible FROM AppMenuItem WHERE Name = 'HeadlessToolkit'" \
  --target-org <sf_alias_or_username>

# Server activation
sf data query --use-tooling-api -q "SELECT DeveloperName, MasterLabel, Active, McpServerId FROM McpServerAccess WHERE DeveloperName IN ('platform_headless', 'platform_sobject_reads', 'industries_pricing_ngp')" \
  --target-org <sf_alias_or_username>
```

Check a TSO before capturing a template from it: the first query must return a row.

### Org read-back

- **Permission set assignment** (`sf org assign permset --name HeadlessToolkitManage`):
  synchronous. The assignment query lists every user you assigned.
- **Activation in Setup or by `prepare_mcp`**: synchronous. The `McpServerAccess` query returns
  each row you activated with `Active = true` and `McpServerId` null.
- **Agent registration** (in the app; there is no API route): synchronous.
  `sf data query -q "SELECT DeveloperName, DistributionState FROM ExternalClientApplication WHERE DeveloperName LIKE 'AiAgent_%'" --target-org <sf_alias_or_username>`
  (standard API) returns one row per registered agent, `DistributionState` `Managed`. That the client signs in and lists tools is
  not readable from a query: report it as "unverified: human must read back".
