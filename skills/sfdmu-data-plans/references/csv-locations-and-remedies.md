# Where a Plan's CSVs Live, Empty-CSV Remedies and the Scratch Area

Moved from `SKILL.md`. Which CSV set a plan reads, how values and headers are written, how to choose an empty-CSV remedy, the gitignored developer scratch area, and how composite key values and variant plans are written.

## Where a plan's CSVs live

Two locations, and which one a plan owes a file in depends on the **pass**, not on the object:

| Location | Read when |
|----------|-----------|
| `<plan>/<Object>.csv` | the default for any pass that writes the object from a file |
| `<plan>/objectset_source/object-set-N/<Object>.csv` | overrides the root file **for pass N only**, and only when the plan's top-level `useSeparatedCSVFiles` is `true` (`object-set-N` is 1-based; pass indexes are 0-based) |

Two prerequisites, not one. `useSeparatedCSVFiles: true` at the plan's top level is what makes SFDMU
substitute `objectset_source/object-set-N/` at all — without it, every pass reads the plan root
regardless of what that directory holds, so a plan whose only CSV for an object lives under
`object-set-2/` and never sets the flag silently never loads it. And even with the flag set, pass 1
is never substituted: `Script.ts`'s `rawSourceDirectoryPath` returns the plan root whenever
`objectSetIndex` is falsy (index 0), flag or no flag — `object-set-1/` becomes readable only through
this repo's opt-in `sync_objectset_source_to_source` step, which copies it onto the root before SFDMU
runs. `_objects_owing_root_csv` checks the flag before crediting a pass-2+ override as coverage.

This is also the behaviour a plan sees when it repeats an object to get a second load. Seen on a PCM
plan without the flag: pass 2 re-read the plan-root CSV of the same name, so the repeat gave pass 2 no
data of its own. [Measured: 2026-11, 264, PCM plan load] Re-measure after a SFDMU upgrade. To run a plan
twice for a platform reason (for example PCM's classification-attribute second pass, owned by
`product-catalog-loading` -> `plan-loading.md` step 5, which says when to run it; one pass is enough for QuantumBit [Measured: 2026-11-23, 264]), run the whole plan again rather than add a
second object set.

An object declared in several passes needs a file for **each** writable pass. `BillingPolicy` in
`qb-billing` is `Upsert` in pass 1 and `Update` in pass 4 with an override for pass 4 only, so it
needs *both* its root CSV and its per-pass one — 16 objects across 7 plans have that shape. A CSV
placed in an `object-set-N/` whose pass does not declare the object is **never read**; the validator
reports it (High) rather than loading it.

Two shapes owe no root CSV at all:

- **no live writable declaration in any pass** — `excluded: true`, plain `Delete`, and `Readonly`
  (except a `Readonly` anchor reached through a `$$` column, below) are all source-free, for
  different reasons: an `excluded` declaration is skipped entirely; a `Delete` one is skipped by the exact same runtime gate as `Readonly`
  (`MigrationJobTask.updateRecordsAsync`'s early return for `operation === Readonly ||
  === Delete`, verified against the installed `sfdmu@5.8.0` source); and a `Readonly` one is
  queried from the *target org* instead. None of the three needs a source file for a single-field
  traversal, and a mix
  across passes counts too — an object `excluded` in pass 1 and `Delete` in pass 2 still owes
  nothing. Do not add an empty CSV to satisfy a checker. **The `Readonly` case is verified live,
  not inferred**,
  because the inference cuts the other way and a reviewer raised it: every load runs
  `--sourceusername CSVFILE`, so it looks as though a Readonly object's rows must come from a CSV
  too. They do not. `procedure-plans` declares `ExpressionSetDefinition` as `Readonly` with **no
  CSV at either location**, while `ProcedurePlanOption.csv` traverses it
  (`ExpressionSetDefinition.DeveloperName`) — and `ProcedurePlanOption.ExpressionSetDefinitionId`
  is populated with real ids in both fresh 264 orgs. The traversal resolved against the target org
  with no source rows in existence.

  That verification is a single-field traversal. A `$$` composite lookup behaved the other way on a
  PCM plan: a `Readonly` anchor that children reached through a `$$` column, with no CSV for the
  anchor, left those lookups silently unresolved. [Measured: 2026-11, 264, PCM plan load]
  [Open: load a `$$` lookup against a CSV-less `Readonly` parent in a plan with no other change, to
  settle whether the two results differ by lookup shape.]
  Until then, keep a CSV with the `$$` column for any `Readonly` anchor reached that way. `product-catalog-loading` links here for this fact.
  - Convention (todo 151), because the count column used to mean two different things by sight: a
    Readonly object's record count is **org records, not file rows** — it is resolved from the target
    org, and a Readonly CSV that *does* exist is maintained; one is not required for a single-field traversal, and for a `$$` lookup see the open
    check above. So `generate_plan_readme.py` renders a Readonly row's count as **`—`**:
    it runs offline with no org access, and labeling the optional CSV's row count as an org count
    would bake in a number that is never validated and silently wrong whenever the org and the CSV
    differ. `check_plan_readme_consistency.py` never file-matches a `—` row, so deleting an optional
    Readonly CSV stays correctly silent. The checker cannot tell a `$$`-reached anchor's CSV (above)
    from an optional one either, so it stays silent there too, and `generate_plan_readme.py`'s
    *Required source CSVs* list omits it like any Readonly CSV: keep that CSV by hand. When a human **does** have a real org count and wants to
    document it, write it **`N (org)`** in the Records column: the checker reads the marker
    (`ORG_COUNT_RE`) and **skips file-count matching** for that row, and **rejects** an `(org)`
    marker (numbered or bare) on any row that matches a *live-writable* declaration, whose count
    genuinely is file rows. The generator never mints `(org)` — it is only ever hand-authored. **Keep
    the optional CSVs** (they document what the plan expects to find in the org): their presence is
    *intent, not a load requirement* — except a `$$`-reached anchor's CSV, which is provisionally a
    load requirement (above). A bare, unmarked count stays accepted for backward
    compatibility. The same shape is how `procedure-plans/README.md` documents
    `ExpressionSetDefinition` (`Readonly`, no file).
- **every writable pass supplied per-pass** — the root path is an alternative location for the same
  file, not an additional requirement.

`validate_sfdmu_v5_datasets.py` enforces exactly this (`_objects_owing_root_csv`), except the
provisional CSV for a `$$`-reached `Readonly` anchor (above), which no validator or checker gates, and
`tests/sfdmu/test_sfdmu_csv_expectation.py` pins both directions. Read the operation from the pass, never
from the merged config: the validator's own `_parse_object_configs` keeps only the **first**
declaration, so an object Readonly or `excluded` in pass 1 and `Upsert` in pass 2 looks exempt when
it is not — SFDMU itself processes each pass independently at runtime.

### Decision record — `excluded`/`deleteOldData` are read with **JS** truthiness, not Python's

`excluded`, `deleteOldData`, and top-level `useSeparatedCSVFiles` are booleans SFDMU reads with a
plain JS truthiness test (`if (object.excluded) …`). The validator therefore reads them through
`sfdmu_export.is_js_truthy`, **not** a bare `if cfg.get("excluded")` — the two disagree on
containers. `[]` and `{}` are *falsy* in Python but *truthy* in JS, so a declaration like
`"excluded": []` is skipped by SFDMU (JS sees it as live-excluded) while a naive Python read would
treat the object as still writable and demand a CSV — a false missing-CSV Critical. `is_js_truthy`
returns `True` for any list/dict and defers to `bool()` otherwise, matching what SFDMU actually does
at runtime. Do not "simplify" a call site back to a plain Python truthiness check; the divergence is
the whole point (pinned in `tests/sfdmu/test_sfdmu_export.py`). By the same rule the validator does **not**
trust value *types* elsewhere either: a present-but-wrong-type `apiVersion` (`null`, a number, a
list) is reported like a missing one, since SFDMU needs the `"68.0"` **string** to build query URLs.

---

## Values and headers

These are rules for a new or edited file. A few shipped files differ: three cells hold `True`, and six files are empty.

- Write booleans in lowercase: `true` or `false`.
- Write a date as `YYYY-MM-DD` and a date and time as `YYYY-MM-DDThh:mm:ss.SSSZ`, where `Z` is the offset: the
  shipped plans write `+0000`.
- Fill a lookup column (`Parent.Field`) with the value of the parent's external key, never with a Salesforce Id.
- A CSV with no rows keeps its header row and the line break after it, so an empty second line follows. It also needs
  `excluded: true` ([why, and the other remedies](#which-empty-csv-remedy)).

---

## Which empty-CSV remedy

A zero-byte or header-only CSV has three possible fixes, and the validator's own message ("Add
header row with fields from query") is only one of them. Pick by *why* the file is empty:

| Situation | Remedy |
|-----------|--------|
| The object should load, but the CSV lost its header | Add the header row — the validator's advice, and the only one that preserves intent |
| The object genuinely has no data for this dataset, in a **wired** plan | `excluded: true` — prevents a destructive wipe on a `deleteOldData` plan, and is why rule 4 exists |
| The whole plan is unwired and unmaintained | Delete the plan — `excluded: true` would make a checker green while leaving a plan nobody loads |
| The CSV names an object **no pass declares** (validator Medium "Empty tracked CSV names no object…") | Delete the file. An empty file and a missing one both read as zero rows (`Common.readCsvFileAsync` returns `[]` for a missing path), so nothing changes at runtime (todo 386) |

A **non-empty** CSV for an undeclared object is only Info. SFDMU adds any lookup parent the plan
doesn't declare to the job by itself (`MigrationJob._collectMissingParentLookupObjects`), so the file
may be the source rows for that parent; the validator can't tell without an org describe. Keep it if
a declared object looks up that parent; otherwise it's dead weight. A CSV for an `excluded: true`
object counts as declared, and SFDMU's fixed-name files (`UserAndGroup.csv`, `ValueMapping.csv`,
`FieldMapping.csv`) are never reported.

The third row's precedent is `q3-multicurrency`, an unwired plan with zero-byte `CostBook`/
`CostBookEntry` CSVs, resolved by removal in `dab545ab`. `mfg/en-US/mfg-multicurrency` carried the
identical finding (zero-byte `Upsert` CSVs, all unwired) and was removed the same way (todo 110)
rather than `excluded: true`-ing the seven — `excluded: true` **would** have turned the validator
green in one line and matched rule 4's letter, but it changes load semantics on a plan that may
later be wired (an excluded object silently does not load), suppressing the signal rather than
removing its cause.

---

## Developer scratch area

`datasets/sfdmu/test/` is a developer-local scratch area for experimental and throwaway plans. It is:

- **Gitignored** — `datasets/sfdmu/test/**` in `.gitignore`; never committed or pushed
- **Excluded from validation** — `validate_sfdmu_v5_datasets.py` skips `test/` (and
  `objectset_source/`, `processed/`, `source/`, `logs/`) when *discovering* plans, via
  `_SKIP_SEGMENTS` (which also holds `extractions` and `reconcile`, the gitignored local output
  directories; a name matches at **any** path depth, so never ship a plan under a directory so
  named — `tests/sfdmu/test_sfdmu_csv_expectation.py` fails if one is tracked), plus `*.bak` via a
  separate suffix branch in `_is_skippable_export` — named
  because grepping `_SKIP_SEGMENTS` for the `.bak` behavior does not find it. Note that `objectset_source/` is skipped only as a plan root: within a plan the
  validator reads it as a first-class CSV location — see [*Where a plan's CSVs live*](#where-a-plans-csvs-live)
- **Not referenced** by any shipped task, flow, CI job, or test

To clean up local scratch plans: `rm -rf datasets/sfdmu/test/`

**Convention:** Never commit anything under `datasets/sfdmu/test/`. Never add a shipped plan there. For real plans, use `datasets/sfdmu/qb/`, `mfg/`, `q3/`, `procedure-plans/`, or `scratch_data/`.

---

## Composite key values and variant plans

- **A `$$` value drops every empty part:** `A;B;0`, not `A;B;0;` for a blank
  `UpperBound`, and `QB-API;PCG`, not `;QB-API;;PCG`.
  - On the target, SFDMU 5.8.0 builds the key with the empty parts filtered out
    (`MigrationJobTask._getRecordFieldValue`).
  - A source value that keeps one never matches, so `Upsert` inserts a duplicate on
    every reload (todo 298: qb-rates RABT, qb-pcm `ProductRelatedComponent`).
  - `post_process_extraction.py` (`join_composite_parts`) and the validator's
    `--fix-composite-keys` write values this way.
- A variant plan (q3, mfg, qb/ja) is aligned to its qb/en-US sibling's CSV columns on extraction. If the plan keys an object, or a parent the object references, differently from qb, list the object in the plan's top-level `"$ownSchemaObjects": [...]` (with a `$comment_ownSchemaObjects` saying why). Otherwise qb's headers drop the extra key part and distinct rows collapse on reload (q3-rates, q3-pricing; todo 319)
