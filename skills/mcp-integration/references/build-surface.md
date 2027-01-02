# The Build's MCP Surface: Artifacts, Client Setup and Endpoints

Sub-file of [SKILL.md](../SKILL.md). Read this before editing the `mcp` flag surface or connecting a client to it.
The commands that stand it up are in SKILL.md, *Standing It Up*. This is the pre-264.15 path plus the build's two
Salesforce MCP Server steps (the `tso` off rows below); for the server itself read [salesforce-mcp-server.md](salesforce-mcp-server.md).

## The Surface

| Layer | Artifact | Where it lives | Applied by |
|---|---|---|---|
| Client identity | `ExternalClientApplication RLM_McpClient` + 4 OAuth/policy components | `unpackaged/post_mcp/` | `deploy_post_mcp` |
| Custom tool backing | `ApexClass RLM_CloneSalesTransaction` (+ `RLM_CloneSalesTransactionTest`), 68.0, with the tracker contract | `unpackaged/post_mcp_custom/classes/` | `deploy_post_mcp_custom` |
| Invocable access | `RLM_McpSalesTransactions` permission set | `unpackaged/post_mcp_custom/permissionsets/` | `deploy_post_mcp_custom` |
| Hosted servers | `McpServerAccess` activations | `tasks/rlm_mcp.py` → `CORE_HOSTED`, `PLATFORM_HOSTED` | `configure_mcp_servers` |
| Salesforce MCP Server (`tso` off) | `McpServerAccess` for `platform_headless`, `platform_sobject_reads`, `industries_pricing_ngp` | `tasks/rlm_mcp.py` → `SALESFORCE_MCP_SERVER` | `configure_salesforce_mcp_server` (`prepare_mcp` step 5); all three read back Active, no server link, on a rerun (stored rows, not first creation) [Measured: 2027-01-01, 264.15 scratch org] |
| Toolkit access (`tso` off) | `force__HeadlessToolkitManage` for the running user (the shipped options; an override retargets it), read back held; an org without the set logs a warning | `cumulusci.yml` → `prepare_mcp` step 6 | `assign_permission_sets_if_present` |
| Custom server (optional, `mcp_custom_server`) | `McpServerDefinition RLMSalesTransactions` (label `rlm-sales-transactions`) + 2 tools + 2 API bindings + its access | `tasks/rlm_mcp.py` → `CUSTOM_TOOLS` | `configure_mcp_servers` |
| Per-person auth | PKCE login | `mcp_auth.py` | one browser click |
| Connector | multiplex proxy + connector config (direct HTTP entry, no proxy, without the custom server) | `mcp_multiplex_proxy.py`, `write_connector_config.py` | local |

The custom server's two tools demonstrate both binding styles: `placeSalesTransaction`
binds `CONNECT` → `revenue-transactionmanagement`, and `cloneSalesTransaction` binds `CLASSIC` →
`/actions/custom/apex/RLM_CloneSalesTransaction`. A tool needs `@McpIntegration` to be
bound as `CONNECT`; clone does not carry it, which is why it goes through an invocable.

## Record types: metadata or Tooling

Of the MCP server record types, only `McpServerDefinition` is deployable metadata, and it carries its tools and their
bindings inline (see [tool-design.md](tool-design.md)); the platform stores them as `McpServerToolDefinition` and
`McpServerToolApiDefinition` Tooling records. The activations (`McpServerAccess`) are Tooling-only, which is why
`configure_mcp_servers` exists at all. It writes the custom server's tools through the Tooling API by choice; metadata
deploys of `API_CATALOG`, `CLASSIC` and `CONNECT` tools were each measured to work ([tool-design.md](tool-design.md)).

## Without the custom server

`mcp_custom_server: false` builds only the ECA, the hosted activations and (with `tso` off) steps 5–6: steps 2–3 of `prepare_mcp` skip and
`configure_mcp_servers` defaults to `custom_server False`. On the client, `RLM_MCP_CUSTOM_SERVER=0` drops the custom
server, and `write_connector_config.py` then points the client straight at `revenue-cloud`, without the multiplex proxy.
Turning the flag off does not delete a custom server an earlier build created.

## Client environment

```bash
# <skill_dir> is the absolute path of the folder that holds this skill's SKILL.md. mcp_org.py show prints the address:
eval "$(python3 "<skill_dir>/scripts/mcp_org.py" env --target-org <sf-alias>)"
python3 "<skill_dir>/scripts/mcp_auth.py" login --instance <address>
python3 "<skill_dir>/scripts/mcp_multiplex_proxy.py" --prime --instance <address>
# The connector file, in the folder that the agent opens:
python3 "<skill_dir>/scripts/write_connector_config.py" --target-org <sf-alias> <folder>
```

[client-tooling.md](client-tooling.md) describes each script and every variable.

Without the custom server, `export RLM_MCP_CUSTOM_SERVER=0` (before or after the `eval`;
`env` does not pin the server list) and skip the login and the proxy:
`write_connector_config.py --target-org <sf-alias>` writes a direct HTTP entry and the client logs in.

Env vars: `RLM_MCP_ECA`, `RLM_MCP_PROFILES`, `RLM_MCP_STATE`,
`RLM_MCP_AUTH_DIR`, `RLM_MCP_CUSTOM_SERVER`; `env` also exports `RLM_MCP_SETTINGS_FOR`, `SF_CID`
and `SF_USER_ID`. `mcp_auth.py` and the proxy take the org's address on every run, as
`--instance <address>` (`mcp_org.py show --target-org <sf-alias>` prints it). A `.mcp.json` that starts the proxy and was
written before the scripts moved into this skill has to be written again ([client-tooling.md](client-tooling.md#usage)). Relative `RLM_MCP_PROFILES`, `RLM_MCP_STATE` and `RLM_MCP_AUTH_DIR`
paths resolve against the clone's root; outside a clone, give absolute ones. `write_connector_config.py` replaces only the
`revenue-cloud` entry of an existing `.mcp.json`.

## Gateway Endpoints

Gateway-endpoint research credit: the `feature/mcp-servers` branch.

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
  `SF_MCP_BASE` (first) or `SF_MCP_BASES` overrides it, but only while `RLM_MCP_SETTINGS_FOR` names the same org (or neither it nor `SF_CID` is set), so an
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
