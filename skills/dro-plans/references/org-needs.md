# Org needs

<!-- BEGIN GENERATED: org needs (the whole file, by scripts/ai/generate_skill_manifest.py; edit the skill's org_needs key or config/org_needs.json) -->
This skill's commands and scripts read, call or depend on each thing below, so check them before the first one runs. Each query is a read and runs with plain `sf data query` (no Tooling API flag).

| Need | Query | When present | Where it comes from |
|---|---|---|---|
| the Dynamic Revenue Orchestrator objects | `SELECT QualifiedApiName FROM EntityDefinition WHERE QualifiedApiName = 'FulfillmentStepDefinition'` | 1 row | Dynamic Revenue Orchestrator; what brings its objects to an org is not measured, and on two scratch orgs its switches being on did not |

Fewer rows than shown, or `IsActive` false: the need is not met. Say which need and where it comes from, and do not run the steps that use it until the person chooses. A query that fails: could not tell; say so, and do not count it as present. Unless a row says otherwise, the queries were measured as an admin user; as another user, treat an empty result as could not tell. A met need shows the thing exists, not that the skill will work.
<!-- END GENERATED: org needs -->
