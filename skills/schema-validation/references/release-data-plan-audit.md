# Release data-plan audit

Read this at the start of a release, after a platform patch that changes schema, or before calling a
data plan "audited for <release>". A plan that loads isn't audited: a load succeeds while it selects a
field the release removed, carries a value a restricted picklist dropped, or writes a column the
platform silently ignores. `scripts/audit_data_plans.py` checks every tracked plan's written
declarations against `sobject describe`.

## When to run it

- **Start of a release:** on the first `prepare_rlm_org` build of the new release, capture a snapshot,
  run the audit, triage, and commit the snapshot with the triage.
- **A plan change:** nothing to do. `pr_gate`'s `data_plan_audit` check runs the audit against the
  committed snapshot whenever `datasets/sfdmu/` changes.
- **Bumping `salesforce_release_active`:** the same PR must add `<release>-plan-describe.json`. Without
  it the audit exits 2, so `pr_gate` (and `tests/sfdmu/test_audit_data_plans.py`) fail on that PR and on
  every data-plan PR after it.
- **A suspected platform change mid-release:** audit live against a fresh build and compare with the
  committed snapshot's result.

**Which plans.** The audit reads every tracked plan (qb, q3, mfg and the shared plans) against the
snapshot, but the snapshot comes from a qb build only: q3 and mfg are not built for the audit (owner
decision, 2026-11-30). A q3 or mfg field on an object the qb build has is audited like any other; an
object only q3 or mfg features add reads as `object-missing`, stays triaged, and its fields go
unaudited (on 264, seven mfg-aaf and mfg-rebates objects). qb/ja is audited with qb.

## Steps

1. **Build a feature-complete org.** Use the build harness on the usual shape with every optional data
   plan on (for qb: `clm_data`, `quote_est_tax` on top of the defaults), and pass `--keep-orgs`: the harness deletes a successful org by default, and the snapshot is captured from it. An object a feature
   doesn't enable is missing from the describe; it isn't audited and the run reports it as
   `object-missing` (gating; step 4 triages it).
2. **Capture the snapshot.** Read-only; it queries the API version in `api_version_active` and records it in the snapshot's metadata (a `--merge` base that isn't a snapshot (empty, null, a list, a field that isn't an object) or whose metadata records another release or version, or lacks them, is refused, and the `--out` file is left as it was; every field entry must carry each describe attribute the audit reads, correctly typed: the boolean flags as booleans, `referenceTo` as a list, and a picklist's `values` as a list of strings, with `orgValues` absent or a boolean and every object carrying at least one field; a capture records an omitted flag as false, and a live describe with no fields counts as the object missing). The snapshot is written to a temp file and renamed, and the plan objects the org has no describe for are listed on stderr (an object its user can't see looks the same as one the org lacks):
   ```bash
   python scripts/audit_data_plans.py snapshot --target-org <sf alias or username> \
       --out scripts/erd/schema_diff/<release>-plan-describe.json
   ```
   For objects that org lacks (a different edition or shape), capture a second org and
   add it: `snapshot --target-org <other> --merge <release>-plan-describe.json --out <same path>`. The
   merge adds objects, fields and picklist values; the first org's attributes win.
3. **Run the audit.**
   ```bash
   python scripts/audit_data_plans.py audit --out /tmp/<release>-plan-audit.md
   ```
   With no `--target-org` or `--snapshot` it reads the active release's snapshot
   (`salesforce_release_active` in `.claude/skill-manifest.yml`) and the newest
   `scripts/erd/schema_diff/*-vs-<release>-diff.json` for the release's new fields and values.
   `--plans qb/en-US` limits it to some plans (a prefix that names no plan exits 2); an allowlist entry is reported stale only for a plan it audited.
4. **Triage each gating finding.** Fix the plan, or add an entry to `KNOWN_FINDINGS` in the script with
   the reason it stands and the todo that owns it. A `picklist` entry also lists its offending values in `TRIAGED_VALUES`; a different bad value in the same field is a new finding. A triaged value that no longer appears makes the entry stale. The run fails on any finding not listed, and on any
   listed entry no longer found.
5. **Review the informational sections** (they never fail the run):
   - *Columns that never land*: values in fields that are neither createable nor updateable. Usually
     derived fields an extraction copied (`PricingTerm` on adjustments, `ChildProductRole`); check none
     is a value the plan means to set, and drop real dead columns when the plan is next touched.
   - *Values outside an unrestricted picklist's defined values*: they load. Decide whether the org's
     picklist should define them.
   - *Picklist values the release added*: values a plan could now use.
   - *Writable fields no plan writes*, with the release's new fields in bold: candidates for the
     release's enablement, not defects.
6. **Record the run.** Commit the snapshot and the `KNOWN_FINDINGS` triage together, and log the
   report's counts in the release's todo pack.
7. **Check the ERD against the same org.**
   ```bash
   python scripts/erd/validate_erd_against_org.py --org <sf alias> --report /tmp/<release>-erd-validation.md
   diff docs/erds/validation-report.md /tmp/<release>-erd-validation.md
   ```
   Read it as `docs/erds/README.md` → Maintenance, step 6 describes: the target is zero new gaps against
   the committed report, not zero gaps; refresh the committed report the way that page says. It stays a
   separate script rather than an audit section: it reads `docs/erds/erd-data.json`, not the plans; it
   covers ERD objects no plan declares; and it has its own baseline and its own `--patch`. Log its counts
   beside the audit's.

## Checks

| Check | Gating | Meaning |
|---|---|---|
| `unknown-field` | yes | The query selects, the CSV writes (every column the declaration writes: plain, `Rel.Field`, and each part of a composite `Rel.$$A$B`; under `SELECT all` that is every CSV header not in `excludedFields`), or the `externalId` names, a field the object doesn't have, or a relationship path that doesn't resolve; only `Id` is exempt, every other system field (`LastActivityDate`, …) must be in the describe (followed through `referenceTo` where the target is in the snapshot; a target that isn't is left unchecked). SFDMU drops it and the load still succeeds |
| `picklist` | yes | A CSV value outside a restricted picklist's active values. `CurrencyIsoCode` is skipped: it is the org's currency set, not the release's. Dead columns (neither createable nor updateable, and not a key) aren't value-checked |
| `required` | yes | A creating declaration leaves out, or blanks on the rows it creates, a field that is createable, not nillable and not defaulted on create. An Upsert row whose value for this declaration's `externalId` matches a row an earlier creating pass created is only patched, so it isn't re-checked; an Insert row is always checked. Booleans are skipped (they default to false) |
| `object-missing` | yes | A plan declares an object the describe lacks, so nothing on it is audited. Triage it in `KNOWN_FINDINGS` (field `""`) with the reason, or capture a snapshot from an org that has it |
| dead columns, undefined values, release values, unwritten fields | no | See step 5 |

## Gotchas

- **Org shape is not release.** A field or value missing from one org may be feature-gated or
  currency-set dependent. Before calling a finding a release change, check it on a second shape
  that has the feature on. The release diff (`scripts/erd/schema_diff/`) alone does not settle it: a field whose
  feature its target build had off is listed as removed there too
  ([`release-refresh.md`](release-refresh.md#tell-a-retired-field-from-one-the-capture-lacks)).
- **`required` reads describe, and describe can overstate it.** Some fields report not nillable and
  not defaulted yet are filled by the platform (qb-billing's `BillingTreatmentItem` fields load
  without them). Confirm on a load before adding the field; list it in `KNOWN_FINDINGS` with that
  evidence if it stands.
- **Custom fields are audited too.** A plan's `RLM_*__c` column is checked against the org it was
  captured on, so capture on an org with the plan's metadata deployed (the feature flags in step 1).
- **The snapshot holds no Ids or org identity**, only describe attributes. Some picklists list org
  records by Id (`DocumentClauseSet.Category`; `ProcedurePlanDefinitionVersion.ContextDefinition`
  lists custom context definitions by Id beside the standard ones). The snapshot drops those values
  (an 18-character Id is recognised by its case checksum, so object names such as
  `Pricebook2Share` stay), marks the field `orgValues`, and the audit doesn't value-check it.
- **`required` reads rows, not the org.** An Upsert row counts as already created when an earlier creating
  pass of the plan loaded the same `externalId` value, whatever the org holds, and a repeat of a key in
  one pass patches the first row that passes the required check, so row order inside a CSV can decide which row is checked.
  A declaration with no `externalId` is matched on the plan's first creating declaration's key. A pass
  whose CSV lacks one of the key's columns can't be matched, either side, so its rows count as created.
  A key value is matched as written: a later pass that rewrites a key field of an existing record
  doesn't retire the value an earlier pass wrote, so a third pass keyed on the old value still counts
  as patching. For a plan that does this, run the audit on its final pass alone.
  A pass with `deleteOldData: true` (on any operation) or a delete-family pass (`Delete`, `HardDelete`,
  `DeleteHierarchy`, `DeleteSource`) clears the object's earlier rows, so a later pass's rows are all
  treated as created; a creating pass's own rows are too. A `WHERE` or `deleteQuery` on that pass isn't
  evaluated: it clears everything, the same side the Upsert WHERE rule errs on (rows are checked as creates).
  A non-writable field's value is treated as persisted only when it is a declaration's key (an `Id` or
  auto-number `Name`), even for a creating pass whose key value the platform drops. A system field such as
  `SystemModstamp` follows its describe like any other, unless it is the key.
  A row that only patches persists only the values of updateable fields not in `excludedFromUpdateFields`
  (a created row, those of createable or updateable ones), so a later pass keyed on a value the patch
  couldn't write still creates. The patch is laid over the row it patches, and a lookup it writes replaces
  the columns an earlier pass set it through. A value a patch overwrites stays matchable (see above), and
  an `Update` pass persists nothing, so a later pass keyed on a value only it wrote counts as creating.
  A row the platform would reject for a required field (blank, or the pass doesn't load it) or for a
  value outside a restricted picklist isn't persisted, so a later pass on its key re-checks it; describe can overstate `required`, in which case
  the field is in `KNOWN_FINDINGS` and the later pass's finding is the same entry. A row that only patches is rejected for a
  bad picklist value too (its other columns don't land); a blank required value on a patch row isn't
  modeled as a rejection (whether SFDMU nulls an empty cell on update isn't verified here). Only those
  two rejections are modeled; a row the platform rejects for another reason (length, lookup target, a
  validation rule) still counts as created.
- **A `Rel.$$A$B` lookup cell of only separators or null tokens** (`;`, `#N/A;#N/A`) is blank, so a
  required lookup it fills is reported. A `required` entry in `KNOWN_FINDINGS` is per plan, object and field, not per row: a
  triaged instance can grow (more rows, another pass) without a new finding, so say how many rows
  the reason covers and recheck it when the plan changes.
- **A WHERE in an Upsert's query.** SFDMU matches against the target records the query returns, so
  the audit assumes such a pass patches nothing an earlier pass created and checks its rows as
  creates; it doesn't evaluate the clause. A value in a field the platform never writes (neither
  createable nor updateable) can't identify a record for a later pass either.
- **Option spellings.** `excludedFields` and `excludedFromUpdateFields` take a list or a `;`-separated
  string. A field in `excludedFromUpdateFields` isn't value-checked on an Update or Upsert pass, and on an
  Upsert it isn't written to inserts either (SFDMU 5.8.0 clones the insert payload from the update
  field list), so one that is required on create is a `required` finding and a created row doesn't
  carry it (a key field is exempt, including the lookup a `Parent.Code` key resolves through, and the plan's first key for a declaration with no `externalId`). A field an Update or Upsert excludes (a key is exempt) doesn't count as written, so it stays in the
  unwritten-field list and a new picklist value of it isn't reported as one the plans write, unless another
  declaration writes it. `check_sfdmu_layering.py` doesn't model `excludedFromUpdateFields`. A WHERE only inside a subquery doesn't count as one. A plan whose `export.json` has the wrong shape exits 2.
- **Written means selected.** A field counts as written when a declaration selects it, even if every cell is blank or
  every row is left alone by `skipExistingRecords`; option names match case-sensitively.
- **Not modeled, by design.** An omitted `externalId` falls back to the plan's first creating key,
  whereas SFDMU defaults to the object's name field (then an auto-number or unique field, then `Id`): give
  every creating declaration an `externalId`. Names and relationship paths match case-sensitively. The
  SFDMU SELECT keywords other than `all` (`all_true`, …) are reported as unknown fields. A restricted-picklist
  value is checked on every written column, whether or not the platform would drop it on that operation
  or trim it.
- **`skipExistingRecords` passes.** An Upsert row of such a pass whose key an earlier creating pass of the
  plan created is left alone by SFDMU, so its values aren't value-checked (picklist, dead columns)
  and it adds no key for later passes to match. Records that already exist in the org aren't modeled.
- **`required` assumes a creating declaration creates.** An Upsert that only fills a few
  fields on records another plan created is flagged for every required field it leaves out. List it
  in `KNOWN_FINDINGS` with that reason rather than adding columns.
- **A feature-complete build can fail on the plans you are auditing.** The 264 run's `clm_data`
  build failed at `prepare_clm` (qb-clm, todo 346). Record the failure as a finding, advance the
  harness checkpoint past the step (`checkpoint.json`: `failed_step` null, `last_successful_step`
  the failed step) and `harness.py resume --keep-orgs` (resume also deletes the org on success otherwise), so the remaining plans load and are audited.
- **mfg-only objects** (AAF, rebates) aren't on a qb build, and mfg isn't built for the audit (see
  **Which plans**), so they stay triaged as `object-missing` in `KNOWN_FINDINGS`; a new plan object the
  describe lacks fails the audit.
- **mfg-only custom fields** (the eight guided selling fields on `Product2`) aren't there either, so they stay triaged as
  `unknown-field`; `tests/metadata/test_flag_rules.py` compares the plan's values with the field files.
- **The snapshot must match the active release and API version.** `audit` exits 2 on a snapshot whose
  `metadata` records another `release` or `api_version`, or lacks either; recapture it with `snapshot`
  (a stale schema would pass plans the release breaks). A `--target-org` audit always describes at the
  active version.
- **Typed lookups are checked per path, not across the declaration.** A `$Type` must follow a lookup
  field and name a type; a SELECT of `Who$Contact.Name` and a CSV header `Who$Lead.Name` each pass if valid
  alone, and a type absent from the snapshot is left unchecked.
- **SFDMU's polymorphic `Rel$Type`** (`Who$Contact.Name`) is resolved through that target only; an untyped polymorphic path passes if any target has the rest; a typed lookup field (`WhoId$Contact`) must reference that type. Which columns a declaration writes ignores the type (a `Who$Lead.Name` header counts as written for a query selecting `Who$Contact.Name`), and the layering checker's shared-record merge treats `Who$Contact` and `Who` as different lookups.
- **An unsupported `sourceRecordsFilter`** (`Name IN (...)`) exits 2 rather than skipping the declaration; rewrite it as `[col] LIKE`, `=` or `<>`.
- **`--plans` and a feature-incomplete org:** an allowlist entry for an object the describe lacks is never reported stale, since it wasn't checked, and an object the plan declares but the org lacks is a new gating `object-missing` finding. Conversely, a live audit on an org that has the mfg objects reports their `object-missing` entries stale until they are removed.

## Release claims in skills and rules

The audit reads plans, not prose. For skills (`skills/**/*.md`), `pr_gate` checks what needs no
org on the PRs that touch them:
- `check_skill_staleness.py`: "Verified on" pins older than the active release, links into an older
  `docs/salesforce/<N>/` snapshot whose page the active snapshot also has, and Help ids no snapshot has
  or only an older snapshot has (unless the block names that release).
- `tests/test_doc_build_steps.py`: flow-step citations.
- `check_release_refs.py` (every tracked file, rules included): branches named by release number.
- `tests/erd/test_erd_doc_counts.py` (revenue-cloud-data-model and schema-validation only): the ERD object
  counts those skills quote, against `erd-data.json`.

A rule (`.cursor/rules/*.mdc`) quotes its lines from a skill page or `AGENTS.md`, and `check_rule_quotes.py` fails when one no
longer matches, so correct a release fact in the page first and then in the rule.

For plan READMEs, `pr_gate`'s `plan_readme_consistency` (`check_plan_readme_consistency.py --strict`,
run when `datasets/sfdmu/` changes) checks the README's object table and file listing (objects, operations,
externalIds, record counts) against its `export.json` and CSVs; a README with neither an object table
(with an `Operation` column) nor a file listing is skipped.

Checking that the `Object.Field` names a skill writes exist in the release was tried and left manual.
Counting each whole backtick span `` `Object.Field` `` with both parts capitalised, the skills held 417
names before this section added its own: 244 resolved against the committed `264-schema.json`; 124 named
an object the snapshot doesn't cover (standard objects such as Opportunity, Apex types) and 49 a field
it lacks, mostly the repo's own custom fields, placeholders and fields the text says the release
removed [Measured: 2026-11-30, 264, committed snapshot]. Nearly every miss would need a manual call.

A claim about how the release behaves can't be read off a describe either: the 264 upgrade found wrong
claims in a runbook only by running it. So when a skill or rule is next touched in a release, re-run
what it asserts on the step 1 org, or tag the claim with where it was measured
(`[Measured: <date>, <release>, <org shape>]`, per `skill-authoring`).

## 264 run (todo 321)

Fresh `ent-sb0` qb build with `clm_data`, `inapp` and `quote_est_tax` on; 135 objects. 16 gating
findings, all triaged into `KNOWN_FINDINGS`:
- `AttributePicklist.Code` in four pcm plans and the PRM deal fields (todo 345);
- qb-clm's `DocumentClauseSet.Category` and `ReferenceRecordAccessType` (todo 346; fixed since, no longer in `KNOWN_FINDINGS`);
- five in mfg-guidedselling (that plan has been removed since, so none is in `KNOWN_FINDINGS` now);
- qb-accounting's `BillingBatchFilterCriteria` externalId (`JournalEntryRuleName`, copied from the previous object; todo 341; retiring the plan removes it).

Seven mfg-aaf/mfg-rebates objects weren't in the describe; they are triaged as `object-missing` (23 known entries in all).

## Related

- `scripts/erd/schema_diff/` — the release schema snapshots and diffs this reads for new fields.
- `skills/sfdmu-data-plans/SKILL.md` — the plan rules; `validate_sfdmu_v5_datasets.py` checks
  them offline, without a describe.
- `scripts/ai/check_sfdmu_layering.py` — the cross-plan layering gate whose plan and CSV helpers the
  audit reuses.
