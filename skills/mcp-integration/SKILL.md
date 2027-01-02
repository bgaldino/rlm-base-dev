---
name: mcp-integration
description: >-
  The MCP surface on a Foundations-built org and the clients that talk to it: the GA
  Salesforce MCP Server (platform/headless, 264.15+) with the Headless Toolkit and registered
  agents, reading an org and the one measured create through its connector with no local
  toolchain (mcp-door.md), and the build's pre-264.15 surface: the mcp_api External Client Application
  (RLM_McpClient), hosted server activations, the custom rlm-sales-transactions server with
  its tool bindings and clone invocable, gateway URLs, and the login, proxy and
  connector-config tools. Use when asked what MCP servers an org has, how to connect a
  client or stand the surface up, why a gateway call returns 401,
  why the clone invocable needs a 264 org, why server activation (McpServerAccess) is a Tooling API record
  instead of metadata, how to design or bind a tool (one intent, confirm input, API_CATALOG
  `aa:apex-` binding), why an org or a Trialforce spin lacks the Headless Toolkit, or when a
  server or tool is missing after a rebuild.
metadata:
  area: builds
  title: "MCP Integration"
  router: "Reach an org through the Salesforce MCP Server connector (`references/mcp-door.md`), or stand up / inspect / debug the build's MCP surface (hosted + custom servers, ECA, proxy)"
  writes_org: "true"
  min_door: "knowledge"
  full_doors: "build"
  org_needs: "none"
---

# MCP Integration

<!-- BEGIN GENERATED: needs -->
**Needs:** To read and plan: these skill files. To run every step: a full clone with the build toolchain (the `toolchain` skill). Other paths: from the plugin's or clone's root, else <https://github.com/bgaldino/rlm-base-dev/tree/main/>.
<!-- END GENERATED: needs -->

An agent reaches an org over MCP by one of two paths, and this skill covers both:

- **The Salesforce MCP Server (`platform/headless`, GA from 264.15)** is the
  registered-agent path (Quick Rule 10). A person with a connector on a prepared org and no local
  toolchain uses it as [mcp-door.md](references/mcp-door.md) describes. "Prepared" means the org has
  the Headless Toolkit, a registered agent and the server activated. The skill router labels that setup `mcp`; it is not the `mcp` build flag below, which
  with `tso` off activates this server and assigns `HeadlessToolkitManage` (Quick Rule 3) but registers no agent. Measured through the connector so far: SOQL reads and one
  record create, on one scratch org with one client; update and delete unmeasured.
- **The build's `mcp` flag surface**, off by default, is the pre-264.15 path plus the server above: the
  org-side artifacts (`unpackaged/post_mcp`, `unpackaged/post_mcp_custom`,
  `tasks/rlm_mcp.py`, the `prepare_mcp` flow) and the client tooling in this skill's
  `scripts/` ([client-tooling.md](references/client-tooling.md) describes each script). Standing it up needs a full
  clone (`build`); the client scripts need this skill's folder and the `sf`
  CLI. Layers: [build-surface.md](references/build-surface.md). From *Standing It Up* on, the sections are
  about this path unless they name the Salesforce MCP Server.

## Quick Rules

1. **`cci flow run prepare_mcp --org <alias>` stands up the build's org-side surface**;
   with `tso` off it activates the Salesforce MCP Server, not its agent (Quick Rules 3 and 10).
   `prepare_mcp` is step 36 of `prepare_rlm_org` (37 steps, numbered 1-38; `stamp_git_commit` and
   `wait_for_org_readiness` follow), gated on the `mcp` feature flag, default
   **off**: the hosted `revenue-cloud` server needs the Revenue Cloud MCP pilot permission
   (or Slack for Revenue), not in every org shape, and each person still logs in
   with browser OAuth.
   On an org created on 264.15+, `deploy_post_mcp` is refused and rolls back: no new
   ECA can take the `mcp_api` scope (Quick Rule 7) [Measured: 2026-12-18, 2027-01-01, 264.15,
   scratch]. CCI logs it, and any failure of its two OAuth dependents, as one
   `[Failed]` error; the task passes with a warning only if nothing else failed. [Repo: tasks/rlm_mcp.py]
2. **`prepare_mcp` is six steps: two deploys, two assignments, two Tooling API steps.**
   `deploy_post_mcp` deploys the ECA; `deploy_post_mcp_custom` the clone invocable and
   `RLM_McpSalesTransactions`, assigned to the running user; `configure_mcp_servers` activates
   the servers; with `tso` off `configure_salesforce_mcp_server` and a `HeadlessToolkitManage`
   assignment (no such set: a warning) follow (Quick Rule 3). Only `McpServerDefinition` (tools and
   bindings inline) is deployable metadata; activations (`McpServerAccess`) are Tooling-only.
3. **`configure_mcp_servers` is idempotent and reports what it did.** Every write checks
   first and logs `already`. Use `-o operation list` to audit an org without writing,
   `-o dry_run True` to preview, and `-o platform_servers True` to also activate
   `sobject-all` and `headless-360` (off by default: `sobject-all` grants
   read/write on every object). `headless-360` (Beta) retires 2027-03-08;
   `-o salesforce_mcp_server True` activates its GA replacement `platform_headless`,
   `platform_sobject_reads` and `industries_pricing_ngp`, never `metadata_experts` or
   `salesforce_api_context`. A rerun read all 3 Active and the step 6 assignment held (not first
   creation) [Measured: 2027-01-01, 264.15, scratch]. On 264 pre-264.15,
   "McpServerId is required" on these rows only is `NOT OFFERED`.
   [Repo: tasks/rlm_mcp.py] [inferred]
4. **The clone invocable is one class at API 68.0.** `unpackaged/post_mcp_custom` carries the
   async-capable copy (tracker contract), with no version gate or overlay. It does not compile on
   an org older than 264. History: [build-surface.md](references/build-surface.md#release-skew--history-of-the-clone-invocable).
5. **`configure_mcp_servers` resolves prerequisites before writing.** A missing clone
   invocable fails the task with nothing modified, and an `McpServerAccess` linked to the
   wrong server (`McpServerId` must be null for hosted, the definition id for custom)
   fails rather than passing as `already`.
6. **Ordering is load-bearing.** The `CLASSIC` binding references the invocable by action
   path, so `prepare_mcp` deploys the Apex before it configures the custom server.
7. **Auth is per person, not per package.** PKCE against the ECA, with a public consumer
   key read from the org: no secret to distribute or commit. Through `mcp_auth.py` and the proxy, the token cache is keyed per org, ECA
   and the sf alias's user, and a login as anyone else is refused. Tools run as the
   authenticated user, so CRUD/FLS/sharing apply. `prepare_mcp` grants the clone tool's
   `RLM_McpSalesTransactions` to the running user only; assign it to every other MCP user (*Standing It Up*).
   `RLM_McpClient` carries the `mcp_api` scope, which a new ECA cannot add from 264.15 (Quick Rule 1) and
   an existing one keeps only until 2027-12-08; the Salesforce MCP Server authenticates a
   registered agent instead (Quick Rule 10).
8. **The custom server is optional and temporary.** It exists because no hosted server
   covered place and clone. Check the Salesforce MCP Server before
   adding a custom tool, and don't drop the custom server's tools until it covers each one
   (what its discover offered: [salesforce-mcp-server.md](references/salesforce-mcp-server.md#access-billing-and-revenue-cloud-tools)).
   `mcp_custom_server: false` builds without it, and does not delete one an earlier build
   created ([what changes](references/build-surface.md#without-the-custom-server)).
9. **A rebuilt org keeps only what is in source.** Activations are org records. A server
   switched on by hand in Setup is gone at the next rebuild unless it is in
   `CORE_HOSTED`, `CORE_HOSTED_PRE_264`, `PLATFORM_HOSTED` or `SALESFORCE_MCP_SERVER` in
   `tasks/rlm_mcp.py`. A TSO gets no `SALESFORCE_MCP_SERVER` row or `HeadlessToolkitManage`, and
   no flow runs on a spin: run `configure_salesforce_mcp_server` by hand (`tso` stops it only
   in a flow) and assign the set if it has one.
10. **From 264.15 the Salesforce MCP Server (`platform/headless`) is the hosted path, and
    it needs a registered agent and the Headless Toolkit.** The toolkit comes with the
    edition licence on an org created on 264.15 or later; there is no scratch feature to
    add. A Trialforce spin can lack it (one did), so check the TSO for `HeadlessToolkitManage`
    before capturing a template. Nobody has `HeadlessToolkitManage` by
    default; with `mcp` on and `tso` off the build assigns it to the build user (Quick Rule 3). Agent registration is app-only; no API or metadata route is known. For
    setup and use, see *The Salesforce MCP Server* below.

## DO NOT

1. **DO NOT** reintroduce a 67.0 copy, an `unpackaged/post_mcp_264` overlay, or a
   version-gated deploy. The baseline is 264 / v68.0 and `unpackaged/post_mcp_custom` is
   the single source.
2. **DO NOT** treat `cloneSalesTransaction` as complete when it returns. It may return a
   tracker id, and then the clone is *not* complete; `isAsync` says which.
3. **DO NOT** hand-activate a server in Setup and consider it done. Add it to
   its list in `tasks/rlm_mcp.py` (Quick Rule 9) in the same change, or it dies at the next rebuild.
4. **DO NOT** give a hosted server's namespaced `DeveloperName` form to a **custom**
   server's `McpServerAccess`. For a custom server, `McpServerAccess.DeveloperName` must
   **equal** the definition's `DeveloperName`; the namespaced form fails
   `FIELD_INTEGRITY_EXCEPTION`.
5. **DO NOT** commit a consumer key, consumer secret, or token. The ECA's key is read
   from the org at run time by design.
6. **DO NOT** use a classic Connected App; the MCP gateway needs an External Client
   Application.
7. **DO NOT** use the My Domain host as the MCP endpoint; the gateway is
   `api.salesforce.com`.
8. **DO NOT** commit a re-retrieved ECA without stripping `OrgId`, `consumerKey` and
   `oauthLink` first.
9. **DO NOT** treat an active `McpServerAccess` row as proof a server is served (see
   *Connecting a Client*).
10. **DO NOT** leave a custom-server tool without a binding. The gateway then fails the
    whole server with a 500, not just that tool ([verification-status.md](references/verification-status.md#verification-status)).
11. **DO NOT** write new client code or tools that depend on `headless-360` (retires
    2027-03-08), on the hosted `revenue-cloud` server (Revenue Cloud MCP pilot, being withdrawn), or
    on a new ECA with the `mcp_api` scope (refused from 264.15). Target the Salesforce MCP Server
    and a registered agent. Keep running the existing
    `RLM_McpClient` and `revenue-cloud` tooling where they exist; don't extend it.
12. **DO NOT** add a scratch feature to request the Headless Toolkit, or look for one in
    internal support tooling. Its org permission opts out of scratch features and is set by the edition
    licence.

## The Salesforce MCP Server (264.15 and later)

- **Setting it up, or finding out why an org lacks it:** [salesforce-mcp-server.md](references/salesforce-mcp-server.md): the
  timeline, how an org gets the Headless Toolkit, billing, agent registration, client connection and the server lists.
- **Using it, with the connector and no `sf` or `cci`:** read [mcp-door.md](references/mcp-door.md) before a read or a
  write: tool order, SOQL when discovery offers no tool, what to confirm before a write, the read-back, and what was measured. No skill is labelled with an `mcp` door on
  the strength of it.

## Writing a Tool

`references/tool-design.md` covers how to design an invocable as a tool (one intent, a confirm input
for destructive writes, readable errors), the three binding styles (`CONNECT`, `CLASSIC`,
`API_CATALOG` with `aa:apex-<Class>`), and the tool flags a server definition can set.

## Standing It Up

This section is the build path, from a full clone (`build`). Its ECA deploy is refused on an org
created on 264.15 or later (Quick Rule 1); one already deployed works until 2027-12-08. For the Salesforce MCP Server,
steps 5-6 (Quick Rule 2) activate its rows and assign `HeadlessToolkitManage` (Quick Rule 3); register the agent in the
Headless Toolkit app.

```bash
# Org side, from this repo. The flow needs the mcp flag on:
cci task run deploy_post_mcp --org <cci-alias>            # refused on an org created on 264.15+ (Quick Rule 1)
cci task run deploy_post_mcp_custom --org <cci-alias>      # custom server only
cci task run configure_mcp_servers --org <cci-alias>       # -o custom_server False: hosted only
cci task run configure_mcp_servers --org <cci-alias> -o platform_servers True

cci task run configure_salesforce_mcp_server --org <cci-alias>
# Or the whole flow, flag on (its steps: Quick Rule 2):
cci flow run prepare_mcp --org <cci-alias>

# Custom server only: the flow assigns the clone permission set to the running user. Others:
sf org assign permset --name RLM_McpSalesTransactions --on-behalf-of <username> --target-org <sf_alias_or_username>
```

The client side (sign-in, connector file, proxy), its environment variables and the steps without the custom server are in
[`build-surface.md`](references/build-surface.md#client-environment). Nothing here seeds demo data; that needs judgement
about the existing catalog, since a QuantumBit-loaded org already has most of it.

## Connecting a Client

The endpoint is on `api.salesforce.com`, never the My Domain host, and needs an ECA token with the
`mcp_api` scope: a Salesforce CLI token gets **401**. An active `McpServerAccess` row does not mean the server is
served; verify with an MCP `initialize` plus `tools/list`. **Before connecting a client, or when an endpoint refuses one, read
[`build-surface.md`](references/build-surface.md#gateway-endpoints)**: endpoint forms, ECA settings and each client's
callback URL.

## Validation Checks

```bash
# Audit an org without changing it. Flags servers activated by hand.
cci task run configure_mcp_servers --org <cci_alias> -o operation list

# Raw org state
sf data query -q "SELECT DeveloperName, MasterLabel, Active FROM McpServerAccess" \
  --target-org <sf_alias_or_username> --use-tooling-api
sf data query -q "SELECT ToolName, McpServerId FROM McpServerToolDefinition" \
  --target-org <sf_alias_or_username> --use-tooling-api

# ECA OAuth scopes: retrieve the settings outside the repo and read commaSeparatedOauthScopes
sf project retrieve start --metadata ExtlClntAppOauthSettings:RLM_McpClient_oauth \
  --target-org <sf_alias_or_username> --target-metadata-dir <tmp> --unzip
```

`configure_mcp_servers` fails fast on an org with no `McpServerDefinition` entity (no MCP feature).

**Read [`verification-status.md`](references/verification-status.md) when** a run warns about an unresolved identifier or
lists a server as `NOT OFFERED`, the gateway answers 500, the clone class fails with `Type is not visible`
(`enableCoreCPQ` or `enableTransactionCloning` is off, not a permission problem), or `sf org create scratch` on a
264 dev hub reports `ProblemDeployingSettings` (it still exits 0, with the whole `RevenueManagementSettings` block dropped).

### Org read-back

A task that exits 0 is not the check: an identifier the org cannot resolve is a warning, and the
task then removes that tool and serves the rest. Wait for: none (synchronous). Use the SF alias
(`--target-org <sf_alias_or_username>`) with `sf`, and the CCI alias (`--org <cci_alias>`) with `cci`.

- **Servers, tools and bindings** (`configure_mcp_servers`, `prepare_mcp`). Run
  `cci task run configure_mcp_servers --org <cci_alias> -o operation list` with the same
  `-o platform_servers` and `-o custom_server` values as the write (it writes nothing). Expect every
  server you meant to activate listed `active=True`, none `UNMANAGED`, no "Missing ... expected
  server" warning (`list` cannot tell a refused hosted server from an absent one: only the ensure run logs
  `NOT OFFERED`; until then a missing one is "unverified"), and under the custom server both
  tools, none `NO BINDING`. The list omits `Operation`, so also query
  `sf data query --use-tooling-api -q "SELECT ToolId, ApiSource, ApiIdentifier, Operation FROM McpServerToolApiDefinition" --target-org <sf_alias_or_username>`
  and compare with `CUSTOM_TOOLS` in `tasks/rlm_mcp.py`: exactly `CONNECT revenue-transactionmanagement
  placeSalesTransaction` and `CLASSIC /actions/custom/apex/RLM_CloneSalesTransaction RLM_CloneSalesTransaction`,
  one binding per tool and no `industries-revenue` leftover. Missing tools or duplicate rows show as a count
  other than the two tools. A tool the task dropped for an unresolved identifier logged a warning:
  read it.
- **Deploys and assignments** (`deploy_post_mcp`, `deploy_post_mcp_custom`, `sf org assign permset`).
  `SELECT Id, DeveloperName FROM McpServerDefinition WHERE DeveloperName = 'RLMSalesTransactions'` (Tooling API) and
  `SELECT Id, Name FROM ApexClass WHERE Name = 'RLM_CloneSalesTransaction'` return one row each, the
  second only for the custom server. On an org created before 264.15 the `RLM_McpClient_oauth.ecaOauth` retrieved under
  `<tmp>` lists `commaSeparatedOauthScopes` equal to the shipped file (`Api, RefreshToken, SFApiPlatform, MCP`), or label
  the scopes "unverified: human must read back"; on 264.15+ it is expected absent (the tolerated refusal, Quick Rule 1).
  `SELECT Assignee.Username FROM PermissionSetAssignment WHERE PermissionSet.Name = 'RLM_McpSalesTransactions'`
  lists each user you assigned.
- **Salesforce MCP Server rows** (`configure_salesforce_mcp_server`, `prepare_mcp` step 5).
  `sf data query --use-tooling-api --target-org <sf_alias_or_username> -q "SELECT DeveloperName, MasterLabel, Active, McpServerId FROM
  McpServerAccess WHERE DeveloperName IN ('platform_sobject_reads','platform_headless','industries_pricing_ngp')"`
  returns each with `Active` true and `McpServerId` null, or the ensure run logged `NOT OFFERED`. Match `DeveloperName`; labels may differ.
- **`force__HeadlessToolkitManage`** (step 6). `SELECT Assignee.Username FROM PermissionSetAssignment WHERE
  PermissionSet.Name = 'HeadlessToolkitManage' AND PermissionSet.NamespacePrefix = 'force'` lists the running
  user (or the `user_alias` users), or the step warned "Not assigned" and `SELECT NamespacePrefix FROM
  PermissionSet WHERE Name = 'HeadlessToolkitManage'` has no `force` row (no other set of that Name is
  assigned).
- **Gateway behaviour** (`tools/list` returns the tools, a call succeeds): not readable from the task
  or these queries. It needs a signed-in client; report it as unverified: human must read back.

## Related

- [build-surface.md](references/build-surface.md) — read before editing the `mcp` flag surface or connecting a client: artifacts, record types, building without the custom server, client environment, endpoints, ECA settings
- [verification-status.md](references/verification-status.md) — read when a run warns, or a server or the clone class fails
- [tool-design.md](references/tool-design.md), [salesforce-mcp-server.md](references/salesforce-mcp-server.md), [mcp-door.md](references/mcp-door.md) — their sections above
- `skills/pmos-integration/SKILL.md` — the cross-repo manifest mechanism
- [client-tooling.md](references/client-tooling.md) — client tooling reference
- `skills/cci-orchestration/references/tasks-reference.md` — generated entries for the five MCP tasks
