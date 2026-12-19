# The MCP Door: Reading and Writing an Org Through the Salesforce MCP Server

Sub-file of [SKILL.md](SKILL.md). For a person with no local toolchain (no `sf`, no
`cci`): an agent that has the Salesforce MCP Server connector (`platform/headless`) can
reach a prepared org through it. Setup, authentication and what the server finds are in
[salesforce-mcp-server.md](salesforce-mcp-server.md); this file is only how to use the
four tools once connected.

Standard tag for the measurements below: [Measured: 2026-12-19, release 264 (API v68.0),
one fresh scratch org, Claude Code as the client] unless another date is given. The
reads were measured 2026-12-18 [Measured: 2026-12-18].

## The tools

The server exposes `discover`, `describe`, `dispatch`, `dispatch_readonly` and
`display_widget` (`salesforce-mcp-server.md`, *Registering an agent and connecting a
client*). Order of use:

1. **`discover`** with the task in plain words ("create a single record"). It returns
   entries named like `sor://createRecord-createRecord` or
   `skill://standard/platform-soql-query/SKILL.md`.
2. **`describe`** on the entry. It gives the HTTP method, path, body shape and the
   `skillUri` to pass. Do not guess a path or body; read it from `describe`.
3. **`dispatch_readonly`** for reads, **`dispatch`** for anything that changes the org.

What `discover` finds for Revenue Cloud tasks, and which permissions it needs, is in
`salesforce-mcp-server.md`, *Access, billing and Revenue Cloud tools*. When `discover`
returns nothing useful for a read, use the plain query path below.

## Reads: SOQL on the REST query path

The connector talks to exactly one org, fixed when the connector was set up. Before
trusting any number, confirm with the person which org that is; this file does not name one.

When `discover` has no tool for the task, a SOQL query still runs through
`dispatch_readonly`: method `GET`, path `/services/data/v68.0/query`, `queryParams.q`
set to the query, and `skillUri` set to the `skillUri` of the SOQL skill entry
(`skill://standard/platform-soql-query/SKILL.md`) that `discover` returned. A count query
matched the `sf` result. [Measured: 2026-12-18]

- **Which path wins.** Use the path `describe` returns when it gives one. When it gives
  none, use the path above and treat its version (`v68.0`) as the org's API version.
  `describe` on the SOQL skill entry returned the skill text with no steps and no path, so
  the path came from this file. [Measured: 2026-12-19]
- **Which entry.** `discover` also returned another entry that describes itself as for
  counting and aggregating records. The measured route is the SOQL skill entry; the other
  entry was not measured.
- **Translating `sf`.** `sf data query -q "<SOQL>"` becomes `queryParams.q` set to the same
  SOQL; this worked as written. [Measured: 2026-12-19]
- **Read check.** A client session with only the connector's read tools and no command line
  followed this file and the "Discovery" section of
  [product-catalog-modeling](../product-catalog-modeling/SKILL.md), ran that section's
  grouped `Product2` count and its `ProductSellingModel` query through `dispatch_readonly`,
  and got results identical to `sf data query` on the same org (5 groups with the same
  counts; 10 rows). [Measured: 2026-12-19] This is a read check of one skill's discovery
  queries, not a claim that any skill runs fully through the connector; no skill is labelled
  with an `mcp` door.

### When a read fails

Report the HTTP status and the message to the person. Do not retry with a write tool
(`dispatch`). Do not guess another path more than once; if that also fails, stop and report.

## Writes

**Caution first: with only the connector, an agent can read and can create, and cannot be
assumed able to clean up what it creates.** Do not create test or probe records unless
you have another way to remove them.

- **Create.** `discover` for "create a single record" returned
  `sor://createRecord-createRecord`. `describe` showed it is an invocable action, not
  the REST sObject path. Call `dispatch` with method `POST`, path
  `/services/data/v68.0/headless/invocableaction`, `skillUri` `sor://createRecord-createRecord`,
  `writeMode` `"checked"`, and body
  `{"action":"createRecord-createRecord","inputs":{"objectApiName":"<Object>","recordData":{...}}}`.
  One Account was created (HTTP 200), and a separate query read back exactly one row.
- **Consent.** The server sent no consent, confirmation or elicitation prompt on the
  create. The connector's own instructions to the client model do ask it to get the
  person's confirmation before the first write, and a headless client session stopped and
  asked before writing. The org's consent setting in Setup was not re-read for this test.
  So: get the person's own yes before the first write; do not rely on the server to ask.
- **Update.** Not measured. Unverified.
- **Delete.** Not measured. Unverified. `discover` for "delete a single record" returned
  no generic delete-one-record entry, only object-specific delete actions for other
  products. The probe record was removed with the `sf` CLI, not through the connector.
  Do not guess a path for update or delete; if `discover` and `describe` do not offer a
  fit, tell the person and stop.

## Tool names change

On 266.4 the platform merges and renames MCP tools; the new names are not measured
(`salesforce-mcp-server.md`, *Timeline*). Do not write a tool name, `skillUri` or
`sor://` entry into a prompt, connector config or skill as fixed: run `discover` again on
the org in front of you, and re-check names once the org is on 266.4.

## Validation Checks

### Org read-back

A write through `dispatch` is not done until it is read back (`AGENTS.md` → "Writes to an
Org"). With only the connector:

1. Wait for any asynchronous work the write starts. The createRecord action ran
   synchronously (the read-back found the row at once); anything that starts a flow or a
   queued job needs the wait the owning skill names.
2. Query the stored values with `dispatch_readonly` on the REST query path above, using an
   equality filter on a field you set (name, or an external id).
3. Compare with what you intended: row count and each value you wrote. A 200 response from
   `dispatch` is not the check.
4. If the read-back cannot be run, report the write as "unverified: human must read back".
