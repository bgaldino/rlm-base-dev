---
name: constraint-models
description: >-
  Author, deploy, and diagnose Revenue Cloud Constraint Modeling Language (CML) bundle
  rules. Use when editing constraint .ffxblob artifacts, wiring bundle members,
  importing models, or investigating why configurator behavior did not change after
  deployment.
metadata:
  area: configuration
  title: "Constraint Models"
  router: "Edit/ship/debug Constraint models (CML) — configurator bundle rules, `.ffxblob`"
  writes_org: "true"
  min_door: "knowledge"
  full_doors: "build"
---

# Constraint Models (CML)

<!-- BEGIN GENERATED: needs -->
**Needs:** To read and plan: these skill files. To run every step: a full clone with the build toolchain (the `toolchain` skill). Paths outside this folder: <https://github.com/bgaldino/rlm-base-dev/tree/main/> (the current release line).
<!-- END GENERATED: needs -->

Revenue Cloud Constraint Modeling Language models: the rules that decide what a
configurator lets a user select inside a bundle. Tooling: `scripts/constraint_models/`.

**Related:** `datasets/constraints/README.md` (the `export_cml` / `import_cml` /
`validate_cml` utility reference) · `skills/expression-sets/SKILL.md` (constraint
models are Expression Sets with `UsageType=Constraint`).

## Quick Rules

1. **The `.ffxblob` is plain text and it IS the artifact.** `import_cml` uploads it
   verbatim. Edit the blob.
2. **Validate the dataset you will import.** Pass `validate_cml -o data_dirs <directory>`
   to check its shipped blob against its own associations. Standalone `.cml` files
   require an explicit `cml_dir`; they are not deployment artifacts.
3. **Importing into an ACTIVE version does not redeploy the model.** The version must be
   cycled — deactivate then reactivate — after the upload, **through the constraint-version
   resource**, which is what `manage_expression_sets` uses for constraint models. A plain
   `ExpressionSetVersion.IsActive` update (sObject API, `sf data update`) flips the record but
   never reaches the solver, so the org keeps running the old model. `prepare_constraints`
   cycles the models it names. **A standalone `import_cml` does not**, so cycle it yourself.
   [Commands and reruns](references/import-and-deploy.md#making-a-change-reach-an-org).
4. **Only the configurator proves deployment.** Reading `ConstraintModel` back proves the
   blob was *stored* — it is the same field `import_cml` writes. It cannot tell you the
   runtime rebuilt.
5. **A bundle member needs FOUR records, not one.** PRC row, `type` + `relation` in the
   model, an ESC `Type` association, and an ESC `Port` association.
6. **`Sequence` is part of the PRC composite key.** A Port association whose sequence
   disagrees with the PRC row **in the target org** fails to resolve. `import_cml` warns per row and raises —
   but **it half-applies first**: rows that did resolve are already created, the old
   ESC rows are not deleted and the blob is not uploaded. A clean rerun clears the mix,
   so fix the cause and run it again ([why](references/import-and-deploy.md#sequence-is-part-of-the-composite-key)).
7. **Do not activate overlapping models.** The shipped QB build uses Bundle for
   software and Server2 for hardware. Discover the org's active models before
   changing versions; unrelated model families can be active together.
8. **Runtime users must be able to see the model's `ExpressionSet` record.** On a cold
   solver (every template-spun org, since the cache is keyed by org; also any org whose models were activated by an
   `IsActive` update), the first configuration-rules run redeploys the models as the running user, who needs Read on those rows; the
   sharing rule `ExpressionSet.RLM_Constraint_Models_Read` in `post_constraints` gives it to all internal users.
   Without it, every non-admin fails with "Something went wrong while running configuration rules" until an
   admin runs the rules once. [Detail](references/bundle-records-and-layout.md#a-cold-solver-and-the-running-user).

## DO NOT

- **DO NOT** edit a standalone `.cml` file and expect an org to change. Edit the dataset blob.
- **DO NOT** treat `.ffxblob` as binary. It is ASCII CML source (`file` says
  "c program text").
- **DO NOT** report a model change as verified because `import_cml` succeeded, **or**
  because `ConstraintModel` reads back with your change in it, which only proves the upload was stored. Deployment is
  proved by selecting the product in the configurator.
- **DO NOT** add a **bundle member** without both its ESC `Type` **and** `Port`
  associations. A product with a PRC row but no `Type` association appears in the bundle
  and then fails Product Validation — the failure looks like a product problem, not a
  model problem. (`Port` is per bundle **relation**, not per type — a cart-level or
  virtual-quote type has no port.)
- **DO NOT** invent a `Sequence` for a new PRC row. Copy the one the SFDMU plan
  uses for that product — and if the Port still fails to resolve, check the **org**, which
  is what `import_cml` matches against.
- **DO NOT** activate a second QuantumBit model without deactivating the current one.
  `manage_expression_sets` toggles only the versions you name; it does not auto-deactivate
  others.

## Entry Conditions

Use this skill when you are:

- adding or removing a product from a configurable bundle's constraint model;
- editing CML types, relations, attributes or rules;
- debugging "product fails Product Validation when selected" in the configurator;
- debugging a model change that deployed but did not take effect;
- adding a whole new constraint model (see `datasets/constraints/README.md` →
  *Adding New Models*);
- sizing a bundle's component quantities from attribute answers (see
  [Sub-Files](#sub-files)).

## Discovering what you are working with

**Do not hardcode a model name from this or any other document.** The set of constraint
models differs per org and per feature flag, and grows as verticals are added. Three
sources, in order ([more](references/bundle-records-and-layout.md#discovering-what-models-exist)):

1. **What the org has**, authoritative for anything you are about to change.
   `ExpressionSet.UsageType = 'Constraint'`, not the name, is what makes something a constraint model:

   ```bash
   sf data query --target-org <sf_alias_or_username> -q "
     SELECT ExpressionSet.ApiName, ApiName, VersionNumber, IsActive
     FROM ExpressionSetVersion
     WHERE ExpressionSet.UsageType = 'Constraint'
     ORDER BY ExpressionSet.ApiName"
   ```

2. **What the repo ships**, authoritative for a fresh build: `find datasets/constraints -name '*.ffxblob'`. The **blob**
   set is the model inventory and the only checked-in CML source.
3. **What the flow imports and activates**, authoritative for what a build ends up with:
   `cci flow info prepare_constraints`. Adding a model means adding it to the data dir, the import steps, **and** the
   activate/deactivate lists; see `datasets/constraints/README.md` → *Adding New Models*.

`<cci_alias>` (for `cci`) and `<sf_alias_or_username>` (for `sf`) are not interchangeable (`AGENTS.md` → *Org Identity*).

## The file layout

Each model is one directory, `datasets/constraints/<vertical>/<Model>/`. `blobs/ESDV_<Model>_V1.ffxblob` is the model and
`ExpressionSetConstraintObj.csv` holds the ESC `Type` and `Port` associations, the wiring. Ids in its CSVs are placeholders that `import_cml` remaps: `Product2` by **Name**, `ProductRelatedComponent` by
**composite key**. Read [bundle-records-and-layout.md](references/bundle-records-and-layout.md#the-file-layout) before
editing those CSVs: every file, the placeholder Id convention, and what this repo ships today.

## The four records a bundle member needs

Missing any of these fails differently; only #4 is an activation error, and the others surface elsewhere or not at all:

| # | Record | Where | Symptom if missing |
|---|--------|-------|--------------------|
| 1 | `ProductRelatedComponent` | `datasets/sfdmu/qb/en-US/qb-pcm/ProductRelatedComponent.csv` | Product never appears in the bundle |
| 2 | `type` + `relation` | the `.ffxblob` | Model has no concept of the product |
| 3 | ESC association, `ConstraintModelTagType = Type` | `ExpressionSetConstraintObj.csv` | **Product appears, then fails Product Validation** |
| 4 | ESC association, `ConstraintModelTagType = Port`, for a product bundle member | `ExpressionSetConstraintObj.csv` | **Model refuses to activate**: `Missing association for product(s) [...] of relation ...` |

`Type` associations reference a **Product2** (`01t` prefix); `Port` associations reference
a **ProductRelatedComponent** (`0dS` prefix).

The `Port` row's `ConstraintModelTag` is the relation name exactly as written in the CML
([the activation error and its measured fix](references/bundle-records-and-layout.md#a-missing-port-stops-activation)).

### Ports are per bundle relation, not per type

Only types reachable as **bundle members** get a `Port`: Port count tracks `relation` count, not `type` count
([counts](references/bundle-records-and-layout.md#ports-are-per-bundle-relation-not-per-type)). For a cart-level or
virtual-quote type, records 1 and 4 (the PRC row and the `Port` association) do not apply.

## Ramp groups and segments

Rules that target quote groups, ramp groups and ramp segments: [ramp-groups.md](references/ramp-groups.md).

## Sub-Files

| File | Read this when... |
|---|---|
| [`bundle-records-and-layout.md`](references/bundle-records-and-layout.md) | You edit a model's CSVs, a model refuses to activate for a missing association, a dry run resolved nothing, or non-admins fail on the first rules run. |
| [`import-and-deploy.md`](references/import-and-deploy.md) | A model change did not take effect; you need the import, deactivate and activate cycle, the composite-key rules, downtime, moving a model between orgs, or writing models from a script. |
| [`size-and-limits.md`](references/size-and-limits.md) | A save fails with "size limit for this constraint model", or before importing a large catalog into CML: the org-value limit, the save-path-only check, other limits, how to stay under. |
| [`configurator-behavior.md`](references/configurator-behavior.md) | A rule is correct but the configurator or Place behaves differently: clear-on-hide, productField rules, PST defaults and validation, error logs, triggers. |
| [`computed-attribute-and-setup.md`](references/computed-attribute-and-setup.md) | A CML-computed value must reach a quote line field, a rule should cover a whole classification, or a new test product must reach Configure. |
| [`tooling.md`](references/tooling.md) | You want to check model size, push a model, or scaffold a test classification, products and model from a spec (`scripts/constraint_models/cml_tool.py`). |
| [`ramp-groups.md`](references/ramp-groups.md) | A group-ramp quote must obey a constraint model. |
| [`quantities-from-attributes.md`](references/quantities-from-attributes.md) | A model must set component quantities from answers on the bundle (per unit, per N rounded up, zero unless chosen, chained derivations), with `@(split = false)`, `maxRelationSize`, rounding, `parent()`, exclusions, cross-line `Quote` checks, amendments, `Info` messages and headless testing. Read it before writing `ceil()`, `/` or `^` in CML. |
| [`measured-cml-behavior.md`](references/measured-cml-behavior.md) | A rule, quantity, declaration or Place/gate behavior surprises you on 264: decimal quantities, hide/exclude effects, `productField` FLS, one-active-model, `maxRelationSize` clamping, date and message traps. |
| [`tables-and-domains.md`](references/tables-and-domains.md) | A model uses `SalesforceTable` or `domainComputation`: a table that loaded no rows, snapshot and cycle rules, engine-user permissions. |
| [`configurator-ui-and-flows.md`](references/configurator-ui-and-flows.md) | Messages, configurator flow properties, the Dynamic Addition Flow, or the default Browse and Add modal behave unexpectedly. |
| [`cml-examples.md`](references/cml-examples.md) | You know what a model must do and want the nearest 264 dev-guide example (rules, annotations, core and business examples), or you need a configuration code derived from the selected components. |

## Examples

### Add a product to a configurable bundle

Worked example — adding `QB-CMT-TKN-BND` to `QB-COMPLETE` in the `QuantumBitBundle` model. Substitute your own.

```bash
# 1. Confirm the PRC row exists and note its Sequence (here: 25)
grep QB-CMT-TKN-BND datasets/sfdmu/qb/en-US/qb-pcm/ProductRelatedComponent.csv

# 2. Edit the dataset BLOB: add a relation and a type next to the siblings
#      relation quantumbitdatabasetokencommitbounded : QuantumBitDatabaseTokenCommitBounded;
#      type     QuantumBitDatabaseTokenCommitBounded : LineItem;

# 3. Add Product2 + both ESC rows (Type and Port), reusing Sequence 25 on the PRC row
# 4. Validate the shipped blob, then deactivate -> import -> activate (check 4)
```

### Read the deployed model back out of an org

```bash
URL=$(sf data query --use-tooling-api --target-org <sf_alias_or_username> \
  -q "SELECT ConstraintModel FROM ExpressionSetDefinitionVersion WHERE DeveloperName='QuantumBitBundle_V1'" \
  --json | python3 -c "import json,sys; print(json.load(sys.stdin)['result']['records'][0]['ConstraintModel'])")
INST=$(sf org display --target-org <sf_alias_or_username> --json | python3 -c "import json,sys; print(json.load(sys.stdin)['result']['instanceUrl'])")
TOK=$(sf org auth show-access-token --target-org <sf_alias_or_username> --json | python3 -c "import json,sys; print(json.load(sys.stdin)['result']['accessToken'])")  # sf org display redacts it
curl -s -H "Authorization: Bearer $TOK" "$INST$URL" | grep "TokenCommitBounded"
```

## Validation Checks

Before calling a constraint-model change done:

1. `cci task run validate_cml -o data_dirs <dir>[,<dir>…]` → **0 errors** (an error
   fails the task). This checks each dir's shipped `.ffxblob` against its own ESC rows (warnings are largely
   pre-existing; the error count is the signal).
2. Check the shipped blob directly; there is no reference-copy sync step.
3. Dry-run import resolves your new rows to **real org Ids**, and you queried those Ids
   back to confirm they are the records you meant — not just that something resolved.
   For a model the org doesn't have yet, a dry run stops before resolving any row and does not raise: read the log, not
   the exit code ([detail](references/bundle-records-and-layout.md#a-dry-run-against-an-org-without-the-model)). The
   first import is then a real run: read its resolution warnings, then query the ESC rows (check 6).
4. Deactivate → import → activate actually run, in that order.
5. `ConstraintModel` reads back with your change in it (recipe above). It confirms the upload was
   stored, nothing more (Quick Rule 4).
6. Diff the **expected** set against the org rather than listing what is there — and
   **scope the query to the model you changed**. Model tags can overlap, so an unscoped query lets a tag missing from
   one model be masked by another model's row:
   ```bash
   sf data query --target-org <sf_alias_or_username> -q "
     SELECT ReferenceObjectId, ConstraintModelTag, ConstraintModelTagType
     FROM ExpressionSetConstraintObj
     WHERE ExpressionSet.ApiName = '<Model>'"
   ```
   then diff against the expected set (`ReferenceObjectId` or product code, tag, tag type). A shipped plan
   (`datasets/constraints/`) holds a `Type` row per product and a `Port` row per bundle-member relation (cart-level types have none);
   a model from `cml_tool.py scaffold`
   holds `Port` rows only for spec `components`, one child per relation ([tooling.md](references/tooling.md)).
7. **Exercise the configuration rules.** This is what proves the runtime model was
   rebuilt — nothing above distinguishes a deployed model from a stored one. It does
   **not** require the UI: POST the Product Configurator `configure` action with
   `executeConfigurationRules: true` against a quote line that uses the model. To prove a specific change, make it
   observable (for example a `message(true, "<marker>", "warning")` rule) and look for it in the response
   `messages`. Read the response **and** `RevenueTransactionErrorLog`: a configuration the rules reject can still return
   `success: true`, with its message only in the error log.
   [What each result looks like](references/import-and-deploy.md#proving-the-runtime-model);
   [full recipe](../../datasets/constraints/README.md#runtime-verification).

### Org read-back

Checks 1 and 2 are offline; checks 3 to 7 read the org. Together they are the read-back for these writes:

- **Import into a model** (`import_cml`, `cml_tool.py push`, `prepare_constraints` steps 7-8). Wait for:
  none (synchronous). Run the `ConstraintModel` read
  [above](#read-the-deployed-model-back-out-of-an-org), save the output (`curl ... > $TMPDIR/deployed.cml`, without the
  `grep`, which only finds a marker) and `diff` it against the shipped
  `.ffxblob`. Equal text shows stored only, not that the model is running (check 7).
- **Deactivate and activate** (`manage_expression_sets`, `prepare_constraints` steps 9-10). Wait for:
  none documented. Query
  `SELECT ApiName, VersionNumber, IsActive, Rank FROM ExpressionSetVersion WHERE ExpressionSetId IN (SELECT Id FROM ExpressionSet WHERE ApiName = '<Model>')`
  with `--use-tooling-api` if refused, and expect the version you changed to be the one with
  `IsActive` true. This shows the flag, not a deployed model (check 7 does).
- **Bundle member rows** (`ExpressionSetConstraintObj` from a data plan or `cml_tool.py scaffold`). Run the scoped query in check 6 and compare the `Type` and `Port` sets separately with the CSV or spec, as
  check 6 describes: no missing, no duplicate for the same tag and type, and none for a product you did not add, with the
  composite key from [import-and-deploy.md](references/import-and-deploy.md).
- **Runtime**: check 7 is the only proof the solver has the new rule. If you cannot run it, label
  the change "unverified: human must read back".

## Known gaps

Read [known-gaps.md](references/known-gaps.md) before gating on `validate_cml` output, after an `import_cml` failed
part-way, or before relying on the builder's `Sync` button. In short: the **error** count of `validate_cml` is the
signal, not its warnings; nothing passive distinguishes "stored" from "deployed" (Validation check 7); and never write
back text read from the constraint-version GET: it is HTML-escaped.
