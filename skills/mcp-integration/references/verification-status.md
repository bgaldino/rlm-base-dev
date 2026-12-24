# MCP Integration: What Was Verified and What Each Failure Means

Sub-file of [SKILL.md](../SKILL.md). Read this when `configure_mcp_servers` warns, a hosted server is refused, the
gateway answers 500, the clone class does not compile, or a scratch org comes up without its Revenue settings.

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
`prepare_rlm_org` sets both through `unpackaged/pre/1_settings/RevenueManagement.settings-meta.xml`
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
