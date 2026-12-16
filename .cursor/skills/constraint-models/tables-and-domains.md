# SalesforceTable and domain computation (264)

Depth behind the parent [SKILL.md](SKILL.md). `[M]` = `[Measured: 2026-12-15 to 2026-12-16, 264.15.x (USA1016), ent-r1 harness build]`.

## Table binding

- `define NAME SalesforceTable ...` loads no rows on 264, silently (platform defect candidate; a
  264 port is unscheduled). Use an inline table or one wide table. [M]
- Wide table beats many small ones: inline took 30.8 s against 10.9 s for one wide table in the
  measured model. [M]
- The table is a snapshot taken at activation and refreshed only by reactivation. The query is
  `LIMIT 10000` with no `ORDER BY`. [M]
- Table cycles are per model. A load during the Inactive window runs with no rules and no error. [M]
- To cycle from queued Apex, use the session-id pattern: a Remote Site Setting, no Named Credential. [M]
- The engine user needs Read on the custom objects behind a `SalesforceTable`. Grant it with a
  permission set for the Platform Integration User. [M]
- A `WHERE` third argument and `skipTableValidation` exist but are undocumented and gain little. The
  10-field cap was not enforced at 11. [M]

## domainComputation

- `domainComputation` on table-bound attributes stops widening after a user pick; the
  `SalesforceTable` filter alone does not. [M]
