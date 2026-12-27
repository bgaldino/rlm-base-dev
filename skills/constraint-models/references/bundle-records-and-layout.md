# Constraint Model Files, Bundle Records and Their Failures

Read this before editing a model directory's CSVs, when a model refuses to activate for a missing association, when a
dry-run import resolved nothing, or when non-admins fail on their first configuration-rules run. Moved from
[SKILL.md](../SKILL.md) unchanged; "check" and "rule" numbers are that file's, and #1 to #4 are the rows of its table of
[four records](../SKILL.md#the-four-records-a-bundle-member-needs).

## Discovering what models exist

**Do not hardcode a model name from this or any other document.** The set of constraint
models differs per org and per feature flag, and grows as verticals are added. Three
sources, in the order you should consult them:

**1. What the org actually has** — authoritative for anything you are about to change:

```bash
# every constraint model and its active state
sf data query --target-org <sf_alias_or_username> -q "
  SELECT ExpressionSet.ApiName, ApiName, VersionNumber, IsActive
  FROM ExpressionSetVersion
  WHERE ExpressionSet.UsageType = 'Constraint'
  ORDER BY ExpressionSet.ApiName"
```

`ExpressionSet.UsageType = 'Constraint'` is the discriminator — that, not the name, is what
makes something a constraint model.

> **Two registries, two placeholders.** CCI and the `sf` CLI keep *separate* alias lists —
> a CCI alias `beta` is `rlm-base__beta` to `sf`. Recipes in this skill use `<cci_alias>` with
> `cci … --org` and `<sf_alias_or_username>` with `sf … --target-org`; they are not
> interchangeable. See `AGENTS.md` → *Org Identity: CCI vs SF CLI*.

**2. What the repo ships** — authoritative for a fresh build, and the inventory a build
will import:

```bash
ls -d datasets/constraints/*/*/          # one directory per model, grouped by vertical
find datasets/constraints -name '*.ffxblob'
```

The **blob** set is the model inventory and the only checked-in CML source.

**3. What the flow imports and activates** — authoritative for what a build will end up
with, and the list to edit when adding a model:

```bash
cci flow info prepare_constraints    # import_cml steps, then the deactivate/activate lists
```

Adding a model means adding it to the data dir, the import steps, **and** the
activate/deactivate lists — see `datasets/constraints/README.md` → *Adding New Models*.

## The file layout

```
datasets/constraints/<vertical>/<Model>/     # e.g. qb/QuantumBitBundle, mfg/fuelCell
├── ExpressionSet.csv                        # the Expression Set (UsageType=Constraint)
├── ExpressionSetConstraintObj.csv           # ESC: Type + Port associations  <- the wiring
├── ExpressionSetDefinitionContextDefinition.csv
├── ExpressionSetDefinitionVersion.csv
├── Product2.csv                             # legacy Id -> Name map for remapping
├── ProductClassification.csv
├── ProductRelatedComponent.csv              # legacy Id -> composite key map
└── blobs/
    └── ESDV_<Model>_V1.ffxblob              # THE MODEL. Plain text CML.
```

Ids in these CSVs are from the **authoring** org and are placeholders. `import_cml` remaps
them: `Product2` by **Name**, `ProductRelatedComponent` by **composite key**. So the
placeholder Id only has to be internally consistent, and mnemonic ones are conventional
(`01tWt000009CMTE` → Each, `...CMTF` → Flat, `...CMTB` → Bounded).

### What this repo ships today

With `constraints_data` and `qb` on, the 264 build imports and activates `QuantumBitBundle` and `Server2`, from their
respective directories under `datasets/constraints/qb/`. With `constraints_data` and `mfg` on, it does the same for
`RLM_MFG_GeneratorSet` and `RLM_MFG_Fuel_Cell` under `datasets/constraints/mfg/`. Discover live state
with the queries above; the blob and flow inventories supersede this snapshot.

## A missing `Type` association

**#3 is the one that bites.** With #1 present and #3 missing, the configurator offers the
product because the bundle says it is a component, then rejects it because the model has
no type for it. Nothing points at the constraint model.

## A missing `Port` stops activation

A model with a bundle `relation` and a `Type` association for the child but no `Port`
refuses to activate with `Model '<ApiName>' is invalid: Missing association for product(s)
[<ChildType>] of relation <relation> and parent type <ParentType>`. The `Port` row's
`ConstraintModelTag` is the relation name exactly as written in the CML. Inserting it
(`ConstraintModelTagType = Port`, `ReferenceObjectId` = the `0dS` PRC id) and pushing the
same model again activated it
`[Measured: 2026-12-18, 264.15.6 (USA1016), ent-r1 harness build]`
[Platform behaviour, traced].

## Ports are per bundle relation, not per type

Only types reachable as **bundle members** get a `Port`. The counts make the rule visible —
Port count tracks `relation` count, not `type` count:

| Model | Type | Port | `relation`s in the CML |
|---|---:|---:|---:|
| `Server2` | 41 | 40 | 40 |
| `QuantumBitBundle` | 33 | 28 | 29 |

Bundle's 29 relations against 28 Ports is the same distinction in miniature — the odd one
is `lineitems` on the `@(virtual = "true") Quote` container, a cart-level relation rather
than a bundle component, so it has no Port either.

## A dry run against an org without the model

Check 3 asks a dry run to resolve new rows to real org Ids.
A dry run can't do this for a model the org doesn't have yet: it creates no
`ExpressionSet`, so it stops before resolving any row (measured 2026-11-11, fresh 264
`ent-sb0` scratch org) and logs "Could not find ExpressionSetDefinitionVersion for <name>"
at error level. A dry run never raises for what it finds, a missing model file or context
definition included (`tasks/rlm_cml.py`), so read the log, not the exit code. For a new model the first
import is a real run: read its resolution warnings, then query the ESC rows
(check 6).

## A cold solver and the running user

**Runtime users must be able to see the model's `ExpressionSet` record.** On a cold
solver (every template-spun org, since the cache is keyed by org; also any org whose models
were activated by an `IsActive` update), the first configuration-rules run redeploys
the models as the running user and reads the `ExpressionSet` rows in user mode. The
criteria sharing rule `ExpressionSet.RLM_Constraint_Models_Read` in `post_constraints`
shares `UsageType = Constraint` sets Read with all internal users. Without it, every
non-admin fails with "Something went wrong while running configuration rules" until an
admin runs the rules once. See [troubleshooting → Constraints / CML Errors](../../troubleshooting/references/feature-and-transaction-errors.md#constraints--cml-errors).
