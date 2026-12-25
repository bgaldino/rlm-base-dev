# The Org-Truth Probe

Read this when running [`org_truth.py`](../scripts/org_truth.py) (step 4), when a section prints `unreadable`, or before relying on what its
output does and does not show. Moved from [SKILL.md](../SKILL.md) unchanged; step and rule numbers are that file's.

**Read the org first.** Before a plan relies on what an org has, read it:
`python3 "<skill_dir>/scripts/org_truth.py" --target-org <sf_alias_or_username>`
(`--json` for a file, `--only org,procedures` for sections). It reports the org and API version,
every permission set license with a total above zero and its used count, expression set counts by usage type
and every active version with its parent expression set, usage type and rank, context definitions, decision table counts by status,
product catalog, category and product counts, constraint models, the catalog search index
snapshots and the last completed build among the index logs returned (up to 100 per index, flagged when capped) on any snapshot that is not expired, and MCP server definitions and access rows. Every call is
`sf data query -q <soql> --target-org <org> --json` (optionally with `--use-tooling-api`) or
`sf api request rest <path> --target-org <org>` (the default GET). It accepts only those flags and
one path, and refuses every other flag, argument or command before `sf` starts. A section it cannot read, whose query came back truncated or whose response has the wrong shape or carries errors,
prints `unreadable` with the reason, which is not "none" (a failed API-version read shows as `latestApiVersion: null` with `latestApiVersionUnreadable`); an unreadable org section or unreachable org exits 2, and exit 3 means the read-only guard refused a call the script built (a bug). It does not judge freshness or index readiness: run
`check_decision_table_freshness` and `check_search_index_readiness` for those, and read an MCP
row as configured, not served (`mcp-integration`; its `configure_mcp_servers -o operation list` is the fuller read-only MCP audit).
[Measured: 2026-12-18, 264.15.6 (USA1016), ent-r1 harness build: all nine sections read; on a fresh build `ExpressionSet` has `ApiName`, not `DeveloperName`, and constraint models are the `ExpressionSet` rows with `UsageType = 'Constraint'` (see `constraint-models`).]

Saved probe output (`--json` to a file) holds the org id: do not commit it.
