# Data Load and Metadata Deploy Errors

SFDMU data-load failures, metadata deploy failures (steps 5, 8-9, 11, 30), a raw `sf` command that Claude Code refuses to run, and the default timeouts. Quick Rules, the step table and the diagnostic commands stay in [SKILL.md](../SKILL.md).

## SFDMU Data Loading Errors

### Load fails with non-zero exit code

Check the SFDMU stdout for the specific object and error. Common causes:

| Symptom | Cause | Fix |
|---------|-------|-----|
| `has no mandatory external Id field definition` | All-multi-hop externalId (v5 Bug 1) | **Fixed at the 5.6.4+ floor** — should not occur; if it does, verify the plugin is ≥5.6.4 (`validate_setup`) |
| Invalid SOQL generated | 2-hop traversal column in Upsert (v5 Bug 2) | **Fixed in 5.6.3** — should not occur on the 5.6.4+ floor; verify the plugin version |
| Duplicates on every run | Relationship-traversal externalId in Upsert (v5 Bug 3) | **Fixed in 5.6.4** — Upsert matches on the floor; verify the plugin version. (Do NOT switch to `Insert`+`deleteOldData` citing this bug.) |
| `REQUIRED_FIELD_MISSING` | Parent records not loaded yet | Check plan dependency order (PCM before pricing/billing) |
| `DUPLICATE_VALUE` | Composite key mismatch | Verify `$$` column in CSV matches `externalId` fields |

### Load task fails: "SFDMU reported success, but the org lacks fields that <plan> has values for"

**Cause:** the plan names a field the org lacks and at least one CSV row has a value for it. SFDMU
drops such a field, exits 0 and says so only in a warning (`{Object.Field} Missing in the Target and
will be excluded from the migration`), so the records would load without the value.

**Fix:** Find what gives the org the field: a setting, a license, a deploy that runs later in the
flow, or a permission set that lets the loading user see it. Move the load after it, then run the load again. Only if the org is meant to load without the
field, list it on the task as `ignore_dropped_fields: ["Object.Field"]` with a comment saying why.
`fail_on_dropped_fields: false` turns the check into a warning. A lookup is named by its Id field
(`ParentId`). A lookup the query reads only by path (`Parent.Name` without `ParentId`) gets no SFDMU
warning, so this check can't see it; `scripts/audit_data_plans.py` can. Nor does the check fail on a whole object the org lacks: SFDMU
skips it, and the only sign is its warning in the log (`{Object} is missing in the Target`). An extract, and the loads
inside an idempotency test, only log the warning.

### Load task fails: "SFDMU reported success, but Salesforce rejected N row(s)"

**Cause:** `LoadSFDMUData` read the plan's `target/*_target.csv` files after an exit-0
run and found rows whose `Errors` value is neither `#N/A` nor empty. SFDMU's own log said
`Inserted N` — that counts rows attempted, not created. The message names each
object, operation, the rejected-row count, the target file and the first errors.

**Fix:** Treat it as the load error it is — the platform message is in the target
file's `Errors` column (common ones are in the table above). Only if the rejection is
understood and harmless, add it to the task's `ignore_row_errors_for` as
`Object: "expected error substring"` with a comment saying why: those rows are then
logged as a warning, while a different error or any other object still fails. `fail_on_row_errors: false` turns the whole check into a warning.

### Idempotency test fails (record count increased)

(It also fails, before comparing counts, on rejected rows other than the task's
`ignore_row_errors_for`, and on a rejected insert in the second load: a rerun whose inserts
are rejected instead of matched leaves the counts flat and would otherwise read as
idempotent. The one exception is a listed insert rejection that the same target file already had
on the first load, at least as many times, such as qb-pcm's ProrationPolicy duplicating the platform default on
every load; that row never inserts, so it can't hide a missed match. A rejected update
can't create a record, so a known update rejection is tolerated on both loads.)

A count query that fails is retried twice. If an object's count still can't be read after a load,
the test fails with "count unavailable" and names the object, rather than reading the count as 0.
That is a query problem, such as a dropped connection or an org the `sf` CLI isn't authorised for,
not a duplicate: fix the connection and rerun the test.

**Cause:** Missing or mismatched `$$` composite key column in the CSV. The
second load inserts instead of matching.

**Fix:** Verify that `$$` column header in CSV matches the `externalId`
fields exactly (e.g., `externalId: "Field1;Field2"` → CSV header
`$$Field1$Field2`). Run `python scripts/validate_sfdmu_v5_datasets.py` to
check all plans.

### Dynamic `AssignedTo` user lookup fails

**Cause:** `dynamic_assigned_to_user: true` queries the org for a user, but
the org auth is token-only (no username).

**Fix:** Use `cci org connect` instead of JWT-only auth, or set the username
in the org config.

### `ProductRelatedComponent` rows fail: "bundle or set levels would exceed 3"

**Cause:** The `qb-pcm` plan's deepest bundle (**QuantumBit - OmniRack DC42
Series**, `PROD-455868158`) nests 6 products across 5 component links —
`PROD-455868158` → `PROD-1008704562` → `PROD-356310368` → `PROD-1472536093`
→ `PROD-384361183` → `PROD-1956857281` — but a fresh scratch org defaults the
PCM `MaxBundleDepth` org value to 3. SFDMU reports each failing row and the
build carries on, so the load finishes "successfully" with the deep bundle
cut off at level 3 and nothing else in the log calling it out [Measured: before the
fix below, scratch; PR #516]. The default of 3 is measured; where it comes from was not
traced.

**Fix:** Every scratch org definition with a `features` array
(`orgs/*.json`, `orgs/internal/*.json`, `config/project-scratch-def.json`)
carries `MaxBundleDepth:5` (the highest value used here; the platform ceiling was not
traced). Live-verified
in [PR #516](https://github.com/bgaldino/rlm-base-dev/pull/516): a fresh
scratch org built from an updated shape loaded all 234/234
`ProductRelatedComponent` rows with no depth error in the log. If you hit
this on an org *not* built from one of those files — a hand-rolled scratch
def, an org shape/sandbox outside this repo's provisioning, **or a
`tso`/`pde` build from an `orgs/tfid/*.json` template** (those are template
pointers only, with no `features` array, so this fix does not reach them;
whether the template's source org has `MaxBundleDepth` raised is a separate,
unverified question) — add the same feature value where a `features` array
exists, or raise the org value directly where it doesn't. Scratch orgs
otherwise default to depth 3, and this org value has no Setup UI or Metadata
API surface found to raise after the fact, so a persistent org without it
probably needs a Salesforce Support case rather than a repo change [inferred].

---

## Metadata Deploy Errors

### Deploy fails with component errors

Check the deploy result for specific component names. Common causes:

| Component Type | Likely Cause | Fix |
|---------------|-------------|-----|
| FlexiPage | References object/field not yet deployed | Ensure the referenced metadata is in `force-app/` or deployed in an earlier step |
| Layout | References field that doesn't exist | Add the field to the pre-deploy bundle |
| Profile | Contains `layoutAssignment` in `force-app/` | **Never** add layout assignments to `force-app/` profiles — use `templates/profiles/` |
| ExpressionSet | `__ATTRIBUTEPasID__` not replaced | XPath transform query failed — check `PriceAdjustmentSchedule` records exist |

### Deploy timeout (600s for UX, 300s for stamp)

**Cause:** Slow org response or large deploy payload.

**Fix:** Retry. If persistent, check org health and reduce deploy size by
using `metadata_type` or `metadata_name` options on `assemble_and_deploy_ux`.

### Source tracking corruption

**Symptom:** Deploy succeeds but `sf project deploy` complains about
conflicts on subsequent runs.

**Fix:**
```bash
rm -rf .sf/orgs/<org-id>/localSourceTracking
```

### Deleted Apex classes still on an already-built org

Classes deleted from the repo stay on orgs built before the deletion: `RLM_AssetInfoUtility` (#863),
`RLM_MockAppAdapter` and `RLM_MockAppAdapterTest` (#868) and `RLM_QuoteModelUtility` with its test. They are
unreferenced and harmless, and the repo ships no destructiveChanges file because force-app deploys to many
org types. Nothing in the repo references them or grants access to them, so deleting them is safe.

- **Setup:** Apex Classes, then Del on each class. On a production org Setup may not offer Del; use the
  deploy below.
- **CLI:** `sf project delete source` resolves components from local source, so it does not fit classes the
  repo no longer has. Deploy a destructive manifest instead, from a repo checkout (deploy needs a project
  directory). `--type destroy` writes `<tmp>/destructiveChanges.xml`; add `<tmp>/package.xml` holding only a
  `<version>` element. Validate with `--dry-run`, then rerun without it. On production the deploy runs tests.

  ```bash
  sf project generate manifest --metadata ApexClass:<name> --type destroy --output-dir <tmp>
  sf project deploy start --manifest <tmp>/package.xml \
    --post-destructive-changes <tmp>/destructiveChanges.xml \
    --target-org <sf_alias_or_username> --dry-run
  ```

  Flags as listed by each command's `--help`. [inferred]

---

## Claude Code Refuses a Raw `sf` Command

**Symptom:** a raw `sf` command from a skill here is refused before `sf` starts, and the message names one or
more `salesforce-development:` skills to load first.

**Cause:** Salesforce's `salesforce-development` plugin is installed. By default it refuses `sf data` writes,
`sf apex run`, `sf apex run test`, `sf project retrieve` and `sf project generate manifest` until one of its
own skills for that command is loaded. Loading a skill of this library does not count. The setting behind it is described in
[the install guide](../../../docs/guides/agent-skill-discovery.md#with-salesforces-own-plugin-installed).

**Not this section:** a refused `sf project deploy` or `sf project delete`. The plugin checks those
separately: it can stop them on a production org, or on an org it cannot reach or identify, and its message can name
a skill too. Tell the person what the message says, and do not run the command again until they answer [Read: 2026-12-23, the plugin's source].

**Fix:**

1. Load one skill the message names, by its full name (`salesforce-development:<skill>`), in the main session. A
   load by the bare name or in a subagent covers only the current prompt.
2. Run the refused command again as it was, against the same org, and go on with the skill you were following,
   its org read-back included. The load clears the plugin's check only: a write that needs the person's OK still needs it.
3. A later refusal for another kind of command names another skill. Do the same. What you loaded lasts for the
   session, a resumed one too; a new session, `/clear` or a compaction forgets it. A subagent does not have it in later
   prompts: there, load the skill in the subagent.

**Do not** change the plugin's setting, and do not rewrite the command or wrap it in a script to get it past the
check. If the named skill cannot be loaded, or the message still names the skill you loaded, stop and tell the person.
A line with several `sf` commands can be refused once for each kind, naming a different skill each time
[Read: 2026-12-23, the plugin's documentation].

[Measured: 2026-12-23, plugin 2.11.0, Claude Code `2.1.353`, no org signed in: once with a live model, for
`sf apex run`, which loaded the named skill when asked, reran the command unchanged and reached `sf`. The list of
commands and a load lasting into a resumed session come from the client with scripted replies; the bare name, subagent, new session, `/clear` and
compaction from the plugin's own check run alone.]
[Open: with a live model, a second kind of command in the same session, a run against a real org, and a skill of
this library going on with its own steps after the load.]

---

## Timeout Reference

| Operation | Default Timeout |
|-----------|----------------|
| Apex execution (`sf apex run`) | 300s (5 min) |
| UX metadata deploy | 600s (10 min) |
| Stamp commit deploy | 300s (5 min) |
| PSG recalculation (per attempt) | 300s |
| PSG retry delay between attempts | 120s |
| SFDMU record count query | 60s per attempt, 3 attempts, 5s apart |
| Pricing schedule repair | 6 × 10s polls |
| Row-lock retry backoff | 2s, 4s, 6s |
| GitHub Actions workflow | 120 min total |
