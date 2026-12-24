---
name: mcp-integration
description: >-
  The MCP surface on a Foundations-built org and the clients that talk to it: the GA
  Salesforce MCP Server (platform/headless, 264.15+) with the Headless Toolkit and registered
  agents, reading an org and the one measured create through its connector with no local
  toolchain (mcp-door.md), and the build's pre-264.15 surface: the mcp_api External Client Application
  (RLM_McpClient), hosted server activations, the custom rlm-sales-transactions server with
  its tool bindings and clone invocable, gateway URLs, and the scripts/mcp/ login, proxy and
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
---

# MCP Integration

<!-- BEGIN GENERATED: needs -->
**Needs:** To read and plan: these skill files. To run every step: a full clone with the build toolchain (the `toolchain` skill). Paths outside this folder: <https://github.com/bgaldino/rlm-base-dev/tree/main/> (the current release line).
<!-- END GENERATED: needs -->

An agent reaches an org over MCP by one of two paths, and this skill covers both:

- **The Salesforce MCP Server (`platform/headless`, GA from 264.15)** is the
  registered-agent path (Quick Rule 10). A person with a Salesforce MCP Server connector
  on a prepared org and no local toolchain uses it as [mcp-door.md](references/mcp-door.md)
  describes. That setup is the one the skill router labels `mcp`; the label is not the
  `mcp` build flag below, which does not set this server up. "Prepared" means the org has
  the Headless Toolkit, a registered agent and the server activated. How an
  org gets it, agent registration and client connection are in
  [salesforce-mcp-server.md](references/salesforce-mcp-server.md). The build does not activate this
  server or register an agent. Measured through the connector so far: SOQL reads and one
  record create, on one scratch org with one client; update and delete are not measured
  (`references/mcp-door.md`).
- **The build's `mcp` flag surface** is the pre-264.15 path, off by default: the
  org-side artifacts (`unpackaged/post_mcp`, `unpackaged/post_mcp_custom`,
  `tasks/rlm_mcp.py`, the `prepare_mcp` flow) and the client tooling in `scripts/mcp/`
  (`mcp_org.py` org/env resolution, `mcp_auth.py` PKCE login, `mcp_multiplex_proxy.py`,
  `write_connector_config.py`). See `scripts/mcp/README.md`. Standing it up needs a full
  clone with the build toolchain (`build`); the client scripts need a clone and the `sf`
  CLI. What it ships, layer by layer, is in
  [build-surface.md](references/build-surface.md). Its ECA deploy is refused on an org
  created on 264.15 or later (Quick Rule 1). From *Standing It Up* on, the sections are
  about this path unless they name the Salesforce MCP Server.

Gateway-endpoint research credit: the `feature/mcp-servers` branch.

## Quick Rules

1. **`cci flow run prepare_mcp --org <alias>` stands up the build's org-side surface,
   not the Salesforce MCP Server** (Quick Rule 10), which no flow or task here activates.
   `prepare_mcp` is step 36 of `prepare_rlm_org` (36 steps, numbered 1-38; `stamp_git_commit` and
   `wait_for_org_readiness` follow), gated on the `mcp` feature flag, which defaults to
   **off**: the hosted `revenue-cloud` server needs the Revenue Cloud MCP pilot permission
   (or Slack for Revenue), which not every org shape has, and the flow cannot finish the
   job, because each person still runs their own browser OAuth login.
   On an org created on 264.15 or later, `deploy_post_mcp` is refused and rolls back,
   because it creates a new ECA with the `mcp_api` scope (Quick Rule 7). [Measured:
   2026-12-18, `ent-r0` scratch org] So turning `mcp` on fails the build there.
   [Repo: cumulusci.yml, no `ignore_failure` on the step]
2. **`prepare_mcp` is metadata deploys, a permission set assignment and one Tooling API
   step.** `deploy_post_mcp` deploys the ECA; `deploy_post_mcp_custom` deploys the clone
   invocable and its permission set (`RLM_McpSalesTransactions`); `assign_permission_sets`
   grants it to the running user; `configure_mcp_servers` is the non-metadata step. Of the MCP server record types, only `McpServerDefinition`
   is deployable metadata, and it carries its tools and their bindings inline (see
   `references/tool-design.md`); the platform stores them as `McpServerToolDefinition` and
   `McpServerToolApiDefinition` Tooling records. The activations (`McpServerAccess`) are
   Tooling-only, which is why `configure_mcp_servers` exists at all. It writes the custom
   server's tools through the Tooling API by choice; metadata deploys of `API_CATALOG`,
   `CLASSIC` and `CONNECT` tools were each measured to work (`references/tool-design.md`).
3. **`configure_mcp_servers` is idempotent and reports what it did.** Every write checks
   first and logs `already`. Use `-o operation list` to audit an org without touching it,
   `-o dry_run True` to preview, and `-o platform_servers True` to also activate
   `sobject-all` and `headless-360` — off by default, because `sobject-all` grants
   read/write across every object in the org. `headless-360` (Beta) retires 2027-03-08;
   its GA replacement, `platform_headless`, is not in that list yet
   (`references/salesforce-mcp-server.md`).
4. **The clone invocable is one class at API 68.0.** `unpackaged/post_mcp_custom` carries the
   async-capable copy (tracker contract); the baseline is release 264, so there is no
   version gate or overlay. It does not compile on an older org. The pre-264
   history is in [build-surface.md](references/build-surface.md#release-skew--history-of-the-clone-invocable).
5. **`configure_mcp_servers` resolves prerequisites before writing.** A missing clone
   invocable fails the task with nothing modified, and an `McpServerAccess` linked to the
   wrong server (`McpServerId` must be null for hosted, the definition id for custom)
   fails rather than passing as `already`.
6. **Ordering is load-bearing.** The Apex must exist before the custom server, because
   the `CLASSIC` binding references the invocable by action path. `prepare_mcp` runs
   deploy → configure for that reason.
7. **Auth is per person, not per package.** PKCE against the ECA, with a public consumer
   key the tooling reads from the org — so there is no secret to distribute and nothing
   to commit. Through `mcp_auth.py` and the proxy, the token cache is keyed per org, ECA
   and the sf alias's user, and a login as anyone else is refused. Tools run as the
   authenticated user, so CRUD/FLS/sharing apply. That includes the clone tool's Apex
   class access: `prepare_mcp` grants `RLM_McpSalesTransactions` to
   the running user only, so assign it to every other MCP user (see *Standing It Up*), or
   their `cloneSalesTransaction` call fails while the rest of the server works.
   `RLM_McpClient` carries the `mcp_api` scope, which a new ECA cannot add from 264.15 and
   an existing one keeps only until 2027-12-08; the Salesforce MCP Server authenticates a
   registered agent instead (Quick Rule 10).
8. **The custom server is optional and temporary.** It exists because no hosted server
   covered place and clone. The hosted `revenue-cloud` server (Revenue Cloud MCP pilot) is being
   withdrawn. To a user with both `RevAgenticApiAccess` and `RevAgenticApiAdminAccess`
   (the `ent-r0` scratch admin had neither), the Salesforce MCP Server's discover offered
   `sor://sales-transaction-management` for creating, pricing or placing a quote, or
   placing a sales transaction; catalog, configurator, usage and price-waterfall queries
   still found no Revenue Cloud tool. Discover only: the tool was not called, and clone
   was not checked. [Measured: 2026-12-18, `ent-r0` scratch org] Check that server
   before adding a custom tool, and don't drop the custom server's tools until it
   covers each one (`references/salesforce-mcp-server.md`).
   `mcp_custom_server: false` builds only the ECA and the hosted activations: steps 2–3 of
   `prepare_mcp` skip and `configure_mcp_servers` defaults to `custom_server False`. On the
   client, `RLM_MCP_CUSTOM_SERVER=0` drops the custom server, and `write_connector_config.py`
   then points the client straight at `revenue-cloud`, without the multiplex proxy. Turning
   the flag off does not delete a custom server an earlier build created.
9. **A rebuilt org keeps only what is in source.** Activations are org records. A server
   switched on by hand in Setup is gone at the next rebuild unless it is in
   `CORE_HOSTED`, `CORE_HOSTED_PRE_264` or `PLATFORM_HOSTED` in `tasks/rlm_mcp.py`.
   `platform_headless` is the known exception for now: it is activated in Setup, shows as
   `UNMANAGED` in `-o operation list`, and must be activated again after a rebuild until
   it joins `PLATFORM_HOSTED`.
10. **From 264.15 the Salesforce MCP Server (`platform/headless`) is the hosted path, and
    it needs a registered agent and the Headless Toolkit.** The toolkit comes with the
    edition licence on an org created on 264.15 or later; there is no scratch feature to
    add. One measured Trialforce spin, from a TSO that was a scratch org created before
    264.15, lacked it; that a spin copies the template's org permissions is inferred, not
    traced. Check the TSO for `HeadlessToolkitManage` before capturing a template. Nobody has `HeadlessToolkitManage` by
    default. Agent registration is app-only; no API or metadata route is known. See
    `references/salesforce-mcp-server.md` for setup, and `references/mcp-door.md` for using the connector once
    it is set up.

## DO NOT

1. **DO NOT** reintroduce a 67.0 copy, an `unpackaged/post_mcp_264` overlay, or a
   version-gated deploy. The baseline is 264 / v68.0 and `unpackaged/post_mcp_custom` is
   the single source.
2. **DO NOT** treat `cloneSalesTransaction` as complete when it returns. It may return a
   tracker id, and then the clone is *not* complete; `isAsync` says which.
3. **DO NOT** hand-activate a server in Setup and consider it done. Add it to
   the list `core_hosted()` returns for that release (`CORE_HOSTED` or `CORE_HOSTED_PRE_264`), or to `PLATFORM_HOSTED`, in the same change, or it dies at the next
   rebuild. `-o operation list` flags anything unmanaged. Exception: `platform_headless`
   until it joins `PLATFORM_HOSTED` (Quick Rule 9).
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
    and a registered agent. The existing `prepare_mcp` and `scripts/mcp/` tooling still
    targets `RLM_McpClient` and `revenue-cloud` for orgs that have them: keep running it
    there, but don't extend it.
12. **DO NOT** add a scratch feature to request the Headless Toolkit, or look for one in
    internal support tooling. Its org permission opts out of scratch features and is set by the edition
    licence.

## The Salesforce MCP Server (264.15 and later)

`references/salesforce-mcp-server.md` covers the timeline (264.15 GA, `headless-360` retirement on
2027-03-08, the 266.4 tool rename, registered agents only from 2027-12-08), how an org gets
the Headless Toolkit and why a Trialforce spin can lack it, the billing rule for production
orgs, agent registration and client connection, and what it means for `RLM_McpClient` and
the server lists.

`references/mcp-door.md` is for the person on the other side of that setup: an agent with the
connector and no `sf` or `cci`. Read it before a read or a write through the connector.
It covers the order of the server's tools, running a SOQL query when discovery offers no
tool for the task, what to tell the person and wait for before a write, the read-back,
and which of these were measured. No skill is labelled with an `mcp` door on the
strength of it.

## Writing a Tool

`references/tool-design.md` covers how to design an invocable as a tool (one intent, a confirm input
for destructive writes, readable errors), the three binding styles (`CONNECT`, `CLASSIC`,
`API_CATALOG` with `aa:apex-<Class>`), and the tool flags a server definition can set.

## Standing It Up

This section is the build path, from a full clone with the build toolchain (`build`). A
new `RLM_McpClient` deploy is refused on an org created on 264.15 or later [Measured:
2026-12-18, `ent-r0` scratch org], and from 264.15 a new ECA cannot add the `mcp_api`
scope [Platform roadmap, not measured]; where the ECA is already deployed it works until
2027-12-08 (`references/salesforce-mcp-server.md`, *Timeline*). The Salesforce MCP Server has no repo step to run: its agent
is registered in the Headless Toolkit app and the server is activated in Setup
(`references/salesforce-mcp-server.md`, *Registering an agent and connecting a client*).

```bash
# Org side, from this repo. Needs the mcp feature flag on for the flow path:
cci task run deploy_post_mcp --org <cci-alias>            # refused on an org created on 264.15+ (Quick Rule 1)
cci task run deploy_post_mcp_custom --org <cci-alias>      # custom server only
cci task run configure_mcp_servers --org <cci-alias>       # -o custom_server False: hosted only
cci task run configure_mcp_servers --org <cci-alias> -o platform_servers True

# Or the whole flow (deploy, assign RLM_McpSalesTransactions, configure), gated on the flag:
cci flow run prepare_mcp --org <cci-alias>

# Custom server only: the flow assigns the clone permission set to the running user. Each other MCP user:
sf org assign permset --name RLM_McpSalesTransactions --on-behalf-of <username> --target-org <sf_alias_or_username>

# Client side, from this repo:
eval "$(python3 scripts/mcp/mcp_org.py env <sf-alias>)"   # RLM_MCP_ORG / RLM_MCP_ECA / ...
python3 scripts/mcp/mcp_auth.py login
python3 scripts/mcp/mcp_multiplex_proxy.py --prime
```

Client environment variables, and the steps without the custom server, are in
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

`configure_mcp_servers` fails fast with a legible message when the org has no
`McpServerDefinition` entity at all, which means it lacks the MCP feature.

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
  server you meant to activate listed `active=True`, none `UNMANAGED` (except `platform_headless`
  activated in Setup, Quick Rule 9), no "Missing ... expected
  server" warning (the `list` run warns "Missing ... expected server" for an absent hosted server
  and cannot say whether the org refuses it: only a write run logs `NOT OFFERED`, so a hosted server
  that stays missing is "unverified" until the ensure run reports it), and under the custom server both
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
  second only for the custom server; the `RLM_McpClient_oauth.ecaOauth` retrieved under `<tmp>` lists `commaSeparatedOauthScopes` equal to the shipped
  file (`Api, RefreshToken, SFApiPlatform, MCP`), or label the scopes "unverified: human must read back";
  `SELECT Assignee.Username FROM PermissionSetAssignment WHERE PermissionSet.Name = 'RLM_McpSalesTransactions'`
  lists each user you assigned.
- **Gateway behaviour** (`tools/list` returns the tools, a call succeeds): not readable from the task
  or these queries. It needs a signed-in client; report it as unverified: human must read back.

## Related

- [build-surface.md](references/build-surface.md) — read before editing the `mcp` flag surface or connecting a client: artifacts, client environment, endpoints, ECA settings
- [verification-status.md](references/verification-status.md) — read when a run warns, or a server or the clone class fails
- [tool-design.md](references/tool-design.md) — designing and binding a server tool
- [salesforce-mcp-server.md](references/salesforce-mcp-server.md) — the Salesforce MCP Server, the Headless Toolkit and registered agents
- [mcp-door.md](references/mcp-door.md) — reading and writing an org through the connector alone, with no local toolchain
- `skills/pmos-integration/SKILL.md` — the cross-repo manifest mechanism
- `scripts/mcp/README.md` — client tooling reference
- `skills/cci-orchestration/references/tasks-reference.md` — generated entries for the three MCP tasks
