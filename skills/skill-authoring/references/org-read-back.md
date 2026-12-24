# Writing Validation Checks and an Org Read-Back

Read this before you write or change a skill's Validation Checks, or its `### Org read-back`. It has
the three things each read-back states, when to give one an expected-state check with
`scripts/verify_org_state.py`, a worked example, and what the generator checks. The short form is in
[`SKILL.md`](../SKILL.md#validation-checks-and-the-org-read-back); this text moved from there.

## Validation Checks and the org read-back

Validation Checks hold two kinds of check, and a reader must be able to tell them apart:

- **Offline checks** need no org: unit tests, validators, generators in `--check` mode,
  `git diff` review. List them first.
- **Org read-backs** prove that a write landed. `AGENTS.md` → **Writes to an Org** makes
  one mandatory after every write. A skill that guides writes (DML, `sf data`, deploys,
  SFDMU loads, Connect API calls, anonymous Apex, CCI tasks or flows that do any of
  these) sets `writes_org: "true"` in its metadata and puts them under
  `### Org read-back`.

Each org read-back states three things:

1. **The query**: a runnable `sf data query`, Tooling API or `GET` call, or a CCI task that
   only reads, with the fields that matter.
2. **What to wait for**: the asynchronous work the write starts (a flow, a queued job, a
   decision table refresh, a context persist, an activation) and how to tell it has
   finished. Write "none" when the write is synchronous.
3. **The comparison**: which stored values must equal what, so a mismatch is visible.

Where the comparison is field values on records found by equality filters, and the values
are known before the write, give the bullet an expected-state check: the agent writes the
values into a JSON file before the write, and after the wait runs
`python scripts/verify_org_state.py --target-org <sf_alias_or_username> --expect <file>`
(from a plugin install, the script's full path, run from your own folder).
The script makes the comparison, not the agent: exit 0 is verified, 1 a mismatch, 2
unverified, and each run leaves a receipt under `.readback/` of the output folder (the repository root when run
from inside a clone); the script prints the receipt's path. The file format and the limits
are in the script's docstring: the expected values are still the writer's intent, and a value
equal to the one before the write passes even if the write did nothing. Comparisons it cannot express (counts across related records, values
computed from a CSV, Tooling API or `GET` reads) stay as a query and a written comparison.

The write's own success response is never the read-back. Where no query can read the
value back, say so in the skill and tell the agent to label the result "unverified:
human must read back", as `AGENTS.md` requires. For example:

```markdown
### Org read-back

- After `insert_quantumbit_pricing_data` (wait for: none; the load is synchronous), run
  `sf data query -q "SELECT CurrencyIsoCode, ProductSellingModel.Name, UnitPrice FROM PricebookEntry WHERE Product2.StockKeepingUnit = 'QB-API' AND Pricebook2.IsStandard = true" --target-org <sf_alias_or_username>`
  and compare with `datasets/sfdmu/qb/en-US/qb-pricing/PricebookEntry.csv`: its first
  column is the key `<SKU>;<ProductSellingModel.Name>;<CurrencyIsoCode>`. Expect exactly
  one org row for each CSV row whose key starts with `QB-API;`, none extra, and each
  `UnitPrice` equal to its CSV row's.
```

This load does not refresh the decision tables that read these prices. That refresh is
a separate write with its own read-back (see `decision-tables`); a skill that guides
both gives one bullet for each.

A skill that only reads, plans or edits local files omits `writes_org` and has no
`### Org read-back`.

`python scripts/ai/generate_skill_manifest.py` (and `skill_manifest.py --check` in the PR
gate) enforces the structure, not the content: it fails a top-level skill with no
`## Validation Checks`, a `writes_org: "true"` skill with no `### Org read-back` under it,
and an `### Org read-back` without `writes_org`. Headings inside code fences or HTML
comments do not count. Whether the query, wait and comparison are right is the reviewer's check.
