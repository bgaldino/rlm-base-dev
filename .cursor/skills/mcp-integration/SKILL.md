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
  router: "Reach an org through the Salesforce MCP Server connector (`mcp-door.md`), or stand up / inspect / debug the build's MCP surface (hosted + custom servers, ECA, proxy)"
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
  on a prepared org and no local toolchain uses it as [mcp-door.md](mcp-door.md)
  describes. That setup is the one the skill router labels `mcp`; the label is not the
  `mcp` build flag below, which does not set this server up. "Prepared" means the org has
  the Headless Toolkit, a registered agent and the server activated. How an
  org gets it, agent registration and client connection are in
  [salesforce-mcp-server.md](salesforce-mcp-server.md). The build does not activate this
  server or register an agent. Measured through the connector so far: SOQL reads and one
  record create, on one scratch org with one client; update and delete are not measured
  (`mcp-door.md`).
- **The build's `mcp` flag surface** is the pre-264.15 path, off by default: the
  org-side artifacts (`unpackaged/post_mcp`, `unpackaged/post_mcp_custom`,
  `tasks/rlm_mcp.py`, the `prepare_mcp` flow) and the client tooling in `scripts/mcp/`
  (`mcp_org.py` org/env resolution, `mcp_auth.py` PKCE login, `mcp_multiplex_proxy.py`,
  `write_connector_config.py`). See `scripts/mcp/README.md`. Standing it up needs a full
  clone with the build toolchain (`build`); the client scripts need a clone and the `sf`
  CLI. Its ECA deploy is refused on an org created on
  264.15 or later (Quick Rule 1). From *The Surface* on, the sections are about this
  path unless they name the Salesforce MCP Server.

Gateway-endpoint research credit: the `feature/mcp-servers` branch.

## Quick Rules

1. **`cci flow run prepare_mcp --org <alias>` stands up the build's org-side surface,
   not the Salesforce MCP Server** (Quick Rule 10), which no flow or task here activates.
   `prepare_mcp` is step 36 of `prepare_rlm_org` (37 steps, numbered 1-38; `stamp_git_commit` and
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
   `tool-design.md`); the platform stores them as `McpServerToolDefinition` and
   `McpServerToolApiDefinition` Tooling records. The activations (`McpServerAccess`) are
   Tooling-only, which is why `configure_mcp_servers` exists at all. It writes the custom
   server's tools through the Tooling API by choice; metadata deploys of `API_CATALOG`,
   `CLASSIC` and `CONNECT` tools were each measured to work (`tool-design.md`).
3. **`configure_mcp_servers` is idempotent and reports what it did.** Every write checks
   first and logs `already`. Use `-o operation list` to audit an org without touching it,
   `-o dry_run True` to preview, and `-o platform_servers True` to also activate
   `sobject-all` and `headless-360` — off by default, because `sobject-all` grants
   read/write across every object in the org. `headless-360` (Beta) retires 2027-03-08;
   its GA replacement, `platform_headless`, is not in that list yet
   (`salesforce-mcp-server.md`).
4. **The clone invocable is one class at API 68.0.** `unpackaged/post_mcp_custom` carries the
   async-capable copy (tracker contract); the baseline is release 264, so there is no
   version gate or overlay. It does not compile on an older org. See *Release Skew*
   below for the pre-264 history.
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
   covers each one (`salesforce-mcp-server.md`).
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
    `salesforce-mcp-server.md` for setup, and `mcp-door.md` for using the connector once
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
   *Gateway Endpoints*).
10. **DO NOT** leave a custom-server tool without a binding. The gateway then fails the
    whole server with a 500, not just that tool (*Verification Status*).
11. **DO NOT** write new client code or tools that depend on `headless-360` (retires
    2027-03-08), on the hosted `revenue-cloud` server (Revenue Cloud MCP pilot, being withdrawn), or
    on a new ECA with the `mcp_api` scope (refused from 264.15). Target the Salesforce MCP Server
    and a registered agent. The existing `prepare_mcp` and `scripts/mcp/` tooling still
    targets `RLM_McpClient` and `revenue-cloud` for orgs that have them: keep running it
    there, but don't extend it.
12. **DO NOT** add a scratch feature to request the Headless Toolkit, or look for one in
    internal support tooling. Its org permission opts out of scratch features and is set by the edition
    licence.

## The Surface

| Layer | Artifact | Where it lives | Applied by |
|---|---|---|---|
| Client identity | `ExternalClientApplication RLM_McpClient` + 4 OAuth/policy components | `unpackaged/post_mcp/` | `deploy_post_mcp` |
| Custom tool backing | `ApexClass RLM_CloneSalesTransaction` (+ `RLM_CloneSalesTransactionTest`), 68.0, with the tracker contract | `unpackaged/post_mcp_custom/classes/` | `deploy_post_mcp_custom` |
| Invocable access | `RLM_McpSalesTransactions` permission set | `unpackaged/post_mcp_custom/permissionsets/` | `deploy_post_mcp_custom` |
| Hosted servers | `McpServerAccess` activations | `tasks/rlm_mcp.py` → `CORE_HOSTED`, `PLATFORM_HOSTED` | `configure_mcp_servers` |
| Custom server (optional, `mcp_custom_server`) | `McpServerDefinition RLMSalesTransactions` (label `rlm-sales-transactions`) + 2 tools + 2 API bindings + its access | `tasks/rlm_mcp.py` → `CUSTOM_TOOLS` | `configure_mcp_servers` |
| Per-person auth | PKCE login | `scripts/mcp/mcp_auth.py` | one browser click |
| Connector | multiplex proxy + connector config (direct HTTP entry, no proxy, without the custom server) | `scripts/mcp/mcp_multiplex_proxy.py`, `write_connector_config.py` | local |

The custom server's two tools demonstrate both binding styles: `placeSalesTransaction`
binds `CONNECT` → `revenue-transactionmanagement`, and `cloneSalesTransaction` binds `CLASSIC` →
`/actions/custom/apex/RLM_CloneSalesTransaction`. A tool needs `@McpIntegration` to be
bound as `CONNECT`; clone does not carry it, which is why it goes through an invocable.

## The Salesforce MCP Server (264.15 and later)

`salesforce-mcp-server.md` covers the timeline (264.15 GA, `headless-360` retirement on
2027-03-08, the 266.4 tool rename, registered agents only from 2027-12-08), how an org gets
the Headless Toolkit and why a Trialforce spin can lack it, the billing rule for production
orgs, agent registration and client connection, and what it means for `RLM_McpClient` and
the server lists.

`mcp-door.md` is for the person on the other side of that setup: an agent with the
connector and no `sf` or `cci`. Read it before a read or a write through the connector.
It covers the order of the server's tools, running a SOQL query when discovery offers no
tool for the task, what to tell the person and wait for before a write, the read-back,
and which of these were measured. No skill is labelled with an `mcp` door on the
strength of it.

## Writing a Tool

`tool-design.md` covers how to design an invocable as a tool (one intent, a confirm input
for destructive writes, readable errors), the three binding styles (`CONNECT`, `CLASSIC`,
`API_CATALOG` with `aa:apex-<Class>`), and the tool flags a server definition can set.

## Release Skew — History of the Clone Invocable

Before the baseline reached 264 the class existed in two copies, because 262 / v67.0
lacks the async members (`input.contextId`, `output.trackerId`, `output.trackerUrl`)
and ConnectApi **input** representations reject `JSON.serialize` and
`JSON.deserialize`, so no single source compiled on both. The copies were collapsed
into the single 68.0 class, now in `unpackaged/post_mcp_custom/`; the overlay directory,
`DeployMcpOverlay`, `deploy_post_mcp_264` and the parity test are gone. The class
therefore needs a 264 org. Do not backport it to 262 by adding a second copy without
a caller who still needs one — a null `trackerId` invites a caller, especially an LLM
driving this as an MCP tool, to poll a handle that will never exist.

## Standing It Up

This section is the build path, from a full clone with the build toolchain (`build`). A
new `RLM_McpClient` deploy is refused on an org created on 264.15 or later [Measured:
2026-12-18, `ent-r0` scratch org], and from 264.15 a new ECA cannot add the `mcp_api`
scope [Platform roadmap, not measured]; where the ECA is already deployed it works until
2027-12-08 (`salesforce-mcp-server.md`, *Timeline*). The Salesforce MCP Server has no repo step to run: its agent
is registered in the Headless Toolkit app and the server is activated in Setup
(`salesforce-mcp-server.md`, *Registering an agent and connecting a client*).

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

Without the custom server, `export RLM_MCP_CUSTOM_SERVER=0` (before or after the `eval`;
`env` does not pin the server list) and skip the login and the proxy:
`write_connector_config.py <sf-alias>` writes a direct HTTP entry and the client logs in.

Env vars: `RLM_MCP_ORG`, `RLM_MCP_ECA`, `RLM_MCP_PROFILES`, `RLM_MCP_STATE`,
`RLM_MCP_AUTH_DIR`, `RLM_MCP_CUSTOM_SERVER`; `env` also exports `SF_INSTANCE`, `SF_CID`
and `SF_USER_ID`. Relative `RLM_MCP_PROFILES`, `RLM_MCP_STATE` and `RLM_MCP_AUTH_DIR`
paths resolve against the repo root. `write_connector_config.py` replaces only the
`revenue-cloud` entry of an existing `.mcp.json`. Nothing here seeds demo data; that needs judgement about the
existing catalog, since a QuantumBit-loaded org already has most of it.

## Gateway Endpoints

Default (org-pinned), verified 2026-10-17 on a production My Domain for
`platform/headless-360`, `industries/revenue-cloud` and `custom/<name>`:

```
https://api.salesforce.com/platform/mcp/v1/d/<My Domain prefix>/<namespace>/<server>
# custom server: .../d/<prefix>/custom/RLMSalesTransactions
```

- Legacy forms: `/v1/<ns>/<server>` and `/v1/sandbox/<ns>/<server>`.
- Enhanced domains add an org-type label (sandbox, scratch, develop, demo,
  trailblaze, ...) that is **not** part of the prefix. Scratch orgs use either
  `.scratch.` or `.sandbox.`.
- Non-production types fall back to the legacy base (sandbox/scratch to `/sandbox`)
  because pinned routing is unverified there. `mcp_org.gateway_bases` implements this;
  `SF_MCP_BASE` (first) or `SF_MCP_BASES` overrides it, but only while `SF_INSTANCE` names the same org, so an
  override eval'd for one org does not follow the shell to another (`SF_CSEC` is scoped
  the same way). Re-run `mcp_org.py env` after changing orgs; it unsets an `SF_MCP_SERVERS`
  or `SF_MCP_BASE` left from the previous org.
- A Salesforce CLI token gets **401**; an ECA token with the `mcp_api` scope is required,
  and for the Salesforce MCP Server the ECA is the one agent registration creates.
- A Tooling `McpServerAccess` row with `Active=true` does **not** mean the server is
  served. Some servers need org permissions (for example the Revenue Cloud MCP pilot permission, for `revenue-cloud`).
  Verify with an MCP `initialize` plus `tools/list`.

## ECA Settings and Client Connections

ECA settings that matter: PKCE required; consumer secret optional; JWT-based access
tokens for named users **on**; client credentials, auth-code-and-credentials, device,
JWT bearer and token exchange **off**; refresh token rotation on. `client_credentials`
in the scripts is explicit opt-in (`SF_AUTH_MODE=client_credentials`) and needs that
flow enabled on the ECA.

| Client | Callback / how |
|---|---|
| Claude Code | `claude mcp add --transport http --client-id <consumer key> --callback-port <port> <name> <url>`; callback `http://localhost:<port>/callback` |
| Claude Desktop / claude.ai | `https://claude.ai/api/mcp/auth_callback` |
| Cursor | `cursor://anysphere.cursor-mcp/oauth/callback` |
| MCP Inspector | `http://localhost:6274/oauth/callback/debug` |

The shipped ECA registers only the localhost `/callback`, `localhost:1717` and claude.ai
callbacks. Add others only for clients actually used.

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

## Verification Status

**`RLM_CloneSalesTransaction` passes its tests, 6/6, on a 264 demo org (2026-10-17).**
`RunSpecifiedTests` on the deploy ran 0 tests there, so they were run separately with
`sf apex run test`.

- `configure_mcp_servers` on that org created the `RLMSalesTransactions` server, both
  tools, both bindings and the access row, and the gateway's `tools/list` on
  `.../d/<prefix>/custom/RLMSalesTransactions` returned both tools. `tools/call` on
  `placeSalesTransaction` was not run (it writes a transaction).
- **A CONNECT identifier is the API's `<api-domain>-<api-sub-domain>`, lowercased**,
  and only operations whose OpenAPI `x-sfdc` block declares an MCP integration are
  listed. [Platform behaviour, traced] 264 re-catalogued place from
  `industries-revenue` to Revenue/TransactionManagement, so the binding is
  `revenue-transactionmanagement`. The old identifier now fails with
  `No "industries-revenue" identifier found for source "CONNECT"` — the pilot permission is not the
  cause (it gates the hosted `revenue-cloud` server, not this lookup). A wrong
  operation on a valid identifier fails differently, and lists the valid operations:
  `No operation "<op>" found for identifier "<id>" ... Valid operations ... [...]`.
  Use that to discover operations, as with `revenue-price` and
  `revenue-productcatalogmanagement`.
- **A tool with no binding makes the gateway answer 500 for the whole server**
  ("An error occurred while retrieving server ..."). For that reason the task deletes
  a tool whose binding it cannot create, and an unbound tool on the server that
  `CUSTOM_TOOLS` does not define; a bound one it does not define is kept, with a warning. `placeSalesTransaction` is the reason the
  server exists: the hosted `revenue-cloud` server exposes only a limited place
  operation, and the full Place Sales Transaction API is marked for MCP, which makes
  a CONNECT binding possible. [Platform behaviour, traced]
- **An identifier the org does not resolve is a warning, not a failure.** The task
  removes that tool, skips any other tool bound to the same identifier, and still
  serves the rest of the server, so `prepare_rlm_org` with `mcp` on is not stopped at
  step 36 by a catalog it cannot change. Any other binding failure still fails the
  task. Re-run it once the org resolves the identifier; it creates only what is missing.
- **An org bound under `industries-revenue` by an earlier run is rebound, not failed.**
  `LEGACY_BINDINGS` in `tasks/rlm_mcp.py` lists bindings that no longer resolve; the
  task deletes such a binding and creates the current one (`ToolId` is unique, so it
  cannot add a second). A binding to anything else not expected still fails the task.
- **Direct mode (custom server off) is not verified live.** Only the shape of the
  `.mcp.json` HTTP entry is tested; Claude Code's own OAuth (metadata discovery, the
  `mcp_api` scope, a public client) against the gateway has not been run. The verified
  client path is the proxy, with the custom server on.
- **A hosted server the org is not offered is reported, not fatal.** The platform refuses a
  registered one the org is not entitled to (`FUNCTIONALITY_NOT_ENABLED`, "isn't available
  to your org") and reads a `McpServerAccess` name it does not register as a custom server
  (`McpServerId is required for custom server access records`), which fails the task.
  [Repo: tasks/rlm_mcp.py] [Platform behaviour, traced]
  `configure_mcp_servers` lists the not-entitled ones under "NOT OFFERED on this org", configures the
  others and exits 0; any other rejection still fails. Reactivating a disabled record
  treats the same marks the same way. [Repo: tasks/rlm_mcp.py] Whether the platform refuses
  a reactivation with those marks is not measured. [inferred] `-o operation list` writes nothing, so it cannot tell a refused
  server from one not yet created: it names a missing hosted server as possibly not
  offered, and the default run settles which. [Repo: tasks/rlm_mcp.py] The registered standard names are
  `<apiDomainName>_<serverName>`: `revenue_revenue_cloud` (domain `revenue` on 264),
  `industries_revenue_cloud_billing`, `industries_revenue_configurator`.
  [Platform behaviour, traced] On 262 revenue-cloud is taken
  to register under domain `industries`. [inferred] [Open: create the industries_revenue_cloud
  access record on a 262 org and confirm it is accepted, not read as a custom server] A fresh 264 scratch org
  rejects all three registered names with FUNCTIONALITY_NOT_ENABLED "This MCP server doesn't
  exist or isn't available to your org" and a wrong name with "McpServerId is required".
  [Measured: 2026-11-28, 264, fresh scratch org] The rejection text does not show which check
  fired. [Measured: 2026-11-28, 264, fresh scratch org] The rejection is read to come from
  per-server org-access checks. [Platform behaviour, traced] The 264 Help, developer-guide and
  release-note snapshots carry no MCP content. [Measured: 2026-11-28, case-insensitive
  `rg "mcp|model context protocol" docs/salesforce/264/`, 0 matches] The `revenue-cloud`
  check needs Revenue Cloud quoting and either the Revenue Cloud MCP pilot permission or
  Slack for Revenue; `revenue-cloud-billing` needs invoicing and the pilot permission.
  [Platform behaviour, traced] `revenue-cloud-billing` also targets internal
  environments only, so a customer or scratch org is not offered it even with the pilot permission
  (`salesforce-mcp-server.md`). [Platform behaviour, traced]
- Upgraded orgs: lookup is by `DeveloperName`, so a 262 org upgraded to 264 keeps its old
  `industries_revenue_cloud` record and the default run creates `revenue_revenue_cloud`
  beside it. `-o operation list` labels the old record "pre-264 name; superseded by
  revenue_revenue_cloud". [Repo: tasks/rlm_mcp.py]
- [Open: gateway path of revenue-cloud on 264. Client tooling keeps `industries/revenue-cloud`
  (`HOSTED_SERVER` in `scripts/mcp/mcp_org.py`), verified only 2026-10-17 with no release
  named; if the path follows the registered domain it is `revenue/revenue-cloud`. Settle on a
  264 org with the pilot permission: activate `revenue_revenue_cloud`, then call
  `https://api.salesforce.com/platform/mcp/v1/d/<My Domain prefix>/revenue/revenue-cloud` and
  `.../industries/revenue-cloud` with a bearer token and compare status codes (401/200 vs 404);
  change `HOSTED_SERVER` and the README to the one that answers.]
- Pre-264 orgs: the `_preflight_custom` check refuses before any write, `dry_run`
  included, because the 68.0 class cannot exist there. Pass `-o custom_server False`
  to configure only the hosted servers, and `-o api_version <n>` for the org's release:
  the task registers `industries_revenue_cloud` below 68.0 and `revenue_revenue_cloud` at
  68.0 and above (`core_hosted` in `tasks/rlm_mcp.py`). [Repo: tasks/rlm_mcp.py] The
  pre-264 name is not read from 262 source or measured on a pre-264 org. [inferred]

The class does not compile until `RevenueManagementSettings.enableCoreCPQ` and
`enableTransactionCloning` are **on** — `ConnectApi.CloneSalesTransactionConnect` is
invisible otherwise, and it fails as `Type is not visible`, which reads like a permission
problem and is not one (`RevenueLifecycleManagementUserPsl` does not fix it).
`prepare_rlm_org` sets both through `unpackaged/pre/1_settings/RevenueManagement`
(deployed by `prepare_core`, step 1) and the scratch definitions under `orgs/`, so this
only bites a bare org. On a **264** org,
note that a scratch create from `config/project-scratch-def.json` currently leaves
`RevenueManagementSettings` entirely unapplied — see *Scratch Orgs on a 264 Dev Hub*.

## Scratch Orgs on a 264 Dev Hub

`sf org create scratch` against a 264 dev hub reports
`status: 68, code: ProblemDeployingSettings` and this error:

```
[Error] RevenueManagement : Error parsing file: Element {}enableScaleAttributes
        invalid at this location in type DeclarativeMetadataForSettings
```

The org is still created and **the shell exit code is 0**, so a harness that gates on the
exit code alone treats it as good. The failure is per settings file, not global —
`Order`, `Quote`, and `IndustriesPricing` all applied on the org used here — but the whole
`RevenueManagementSettings` block is dropped, which is what silently left `enableCoreCPQ`
false and produced the `Type is not visible` diagnosis above.

`enableScaleAttributes` is declared in `config/project-scratch-def.json`, 14 files under
`orgs/`, and `unpackaged/pre/1_settings/RevenueManagement.settings-meta.xml`. Deploying
that last file to a 264 org fails with the same parse error, so **build step 1 is exposed
too** — `cleanup_settings_for_dev` does not strip this field. The one 262-built org
checked is unaffected and does not carry the field in its retrieved settings at all,
consistent with 264 having dropped it. This is a 264-cutover item, not an MCP one; it is
recorded here because it is what the MCP Apex failure turned out to be.

## Related

- [tool-design.md](tool-design.md) — designing and binding a server tool
- [salesforce-mcp-server.md](salesforce-mcp-server.md) — the Salesforce MCP Server, the Headless Toolkit and registered agents
- [mcp-door.md](mcp-door.md) — reading and writing an org through the connector alone, with no local toolchain
- `.cursor/skills/pmos-integration/SKILL.md` — the cross-repo manifest mechanism
- `scripts/mcp/README.md` — client tooling reference
- `.cursor/skills/cci-orchestration/tasks-reference.md` — generated entries for the three MCP tasks
