# Constraint model utilities

CML models are imported and exported by the CCI tasks in `tasks/rlm_cml.py`.
Their `.ffxblob` files are **plain-text CML** and are uploaded verbatim. Edit the
blob in the model's dataset directory; a `.cml` example does not deploy to an org.

## Shipped models

| Model | Directory | Type tags | Port tags | Imported and activated by `prepare_constraints` with |
|---|---|---:|---:|---|
| QuantumBitBundle | `qb/QuantumBitBundle/` | 33 | 28 | `qb` |
| Server2 | `qb/Server2/` | 41 | 40 | `qb` |
| RLM_MFG_GeneratorSet | `mfg/genSet/` | 236 | 231 | `mfg` |
| RLM_MFG_Fuel_Cell | `mfg/fuelCell/` | 15 | 14 | `mfg` |

All four also need `constraints_data`. Bundle provides the software bundle and
virtual-quote cart rules; Server2 provides hardware configuration for QB-QRack-750.
RLM_MFG_GeneratorSet configures `FESBA-FRD` and the switchgear, and has a cart rule: more than one
generator set on a quote needs a switchgear. RLM_MFG_Fuel_Cell configures `FUCEL`. With `qb` and
`mfg` both on, all four are active together, and QB-QRack-750 and QB-COMPLETE, configured
again after the manufacturing import, gave the same lines and attributes as before it
[Measured: 2026-12-25, 264, scratch]. The build has no import, export, activation, deactivation, or compatibility
steps for retired models, and no task of their own for the manufacturing ones: the generic
tasks below take their directories. An org that has the manufacturing models under their first
names needs [one manual step](#move-an-org-to-the-renamed-manufacturing-models).

## Data layout

Each model directory contains:

```text
ExpressionSet.csv
ExpressionSetConstraintObj.csv
ExpressionSetDefinitionContextDefinition.csv
ExpressionSetDefinitionVersion.csv
Product2.csv
ProductClassification.csv
ProductRelatedComponent.csv
blobs/ESDV_<Model>_V1.ffxblob
```

CSV IDs belong to the authoring org. Import remaps Product2 and
ProductClassification by name and ProductRelatedComponent by its composite key:
parent product, child product, child classification, relationship type, and
**Sequence**. Copy the Sequence from the actual catalog relationship; inventing one
prevents a Port association from resolving. `dataset_dirs` supplies additional
candidate names for org queries; it does not replace the model's reference maps.

A bundle component needs a catalog ProductRelatedComponent, a CML type and
relation, a Type association, and a Port association. Cart-level types need no
Port. Bundle has 29 relations but 28 Ports because the virtual Quote's `lineitems`
relation is cart-level.

## CCI integration

Use the generated [`prepare_constraints` flow reference](../../skills/cci-orchestration/references/flows-reference.md#prepare_constraints)
for current ordering, task options, and guards. The `constraints` flag controls
metadata, permissions, and context setup. The `constraints_data` flag, which needs `constraints`,
controls Robot settings, validation, import, and activation; model operations also
require `qb` (QuantumBitBundle, Server2) or `mfg` (RLM_MFG_GeneratorSet, RLM_MFG_Fuel_Cell). The
transaction-processing seed runs after the metadata, whose settings add its rule engine field.
With `constraints_data` on and `constraints` off, the flag check stops the build
([details](../../docs/guides/constraints-setup.md#constraints_data-needs-constraints)).

Load the catalog and its product relationships before importing the model maps: `qb-pcm`
for qb's models, `mfg-pcm` for the manufacturing ones. A build loads both at step 8 of
`prepare_rlm_org`, before this flow. The import needs nothing from the manufacturing core
(`mfg_core`, step 30): the two manufacturing models imported and activated in an org
without it [Measured: 2026-12-25, 264, scratch].

Uploading into an active version stores the blob without rebuilding its runtime.
The deactivate/reactivate pair therefore includes **every** model of its data set on
every rerun: Bundle and Server2 in one pair, the manufacturing two in another. `manage_expression_sets` runs that pair through the constraint-version
resource, which deploys to the solver; a plain `ExpressionSetVersion.IsActive` update
does not. A standalone `import_cml` does not cycle the version.

The flags live in `project.custom` in `cumulusci.yml`; they are not flow options.
Both constraint flags are normally enabled, but the current metadata and sample-data
steps retain their separate guards.

## Validate

```bash
cci task run validate_cml \
    -o data_dirs "datasets/constraints/qb/Server2,datasets/constraints/qb/QuantumBitBundle"
cci task run validate_cml \
    -o data_dirs "datasets/constraints/mfg/genSet,datasets/constraints/mfg/fuelCell"
```

`data_dirs` validates the exact blob named by each directory's
ExpressionSetDefinitionVersion.csv against that directory's own ESC rows. Missing,
extra, or misnamed blobs and missing/empty required CSVs are errors. Each data
set's models are validated before the first of them is imported. Require zero
errors, and compare the warnings with the shipped models' [Measured: 2026-12-26, offline]:

| Warnings | qb: 294 | mfg: 403 |
|---|---:|---:|
| Unsupported annotation, on an attribute, relation or rule | 292 | 383 |
| Annotation expects true/false, on a relation | 0 | 16 |
| Missing association for the cart-level type (`Quote`, `System`) or its relations | 2 | 4 |

For standalone `.cml` files, explicitly pass `-o cml_dir <directory>` and optionally
`-o data_dir <model-dataset>` for association checks. There is no default reference
directory. These options do not replace shipped-blob validation.

`validate_cml` does not read the catalog, so it can't see a value the model names and no
picklist option stores, or an option its list lacks. The engine compares an option's
**Value**, not its Name or Code. For the manufacturing models, `python tests/metadata/test_mfg_model_values.py`
checks both against the plan's file.

`validate_cml` warns on the two shapes of an `Asset`-sourced relation that refused owned accounts in the
[measured runs](../../skills/constraint-models/references/measured-cml-behavior.md#owned-assets-and-numbering):
an upper bound on the relation, and a target type, or a base or subtype of it, with a relation of minimum 1
or more. Each is a warning, since the text cannot know what the accounts own. The tracked models draw neither.

## Import and activate

```bash
cci task run import_cml --org <cci_alias> \
    -o data_dir datasets/constraints/qb/QuantumBitBundle \
    -o dataset_dirs "datasets/sfdmu/qb/en-US/qb-pcm" \
    -o dry_run true
```

Remove `-o dry_run true` to apply. Import:

1. Upserts the ExpressionSet by ApiName. Creating a Constraint ExpressionSet
   auto-provisions its backing definition and V1 versions; no ESD metadata is needed.
   Its Name must also be new to the org: the platform refuses a second set with a Name
   already in use (`DUPLICATE_VALUE`) [Measured: 2026-12-26, 264, scratch].
2. Resolves the ExpressionSetDefinitionVersion and upserts its context association.
3. Resolves polymorphic references and creates the new ESC associations.
4. Deletes old ESC rows and uploads the blob **only when the new association set succeeds**.

A non-dry-run import that cannot finish raises. A missing blob file or context definition is
found before the first write; after that the run stops at the first step the org refuses.
Association creation is not atomic: a failed run can leave new rows beside old ones. Fix the
error and rerun; a clean import replaces the complete previous set.

For an active-version rerun, cycle the imported version:

```bash
# Pass the same --org to all three steps.
cci task run manage_expression_sets --org <cci_alias> -o operation deactivate_versions \
    -o version_full_names "QuantumBitBundle_V1"
cci task run import_cml --org <cci_alias> \
    -o data_dir datasets/constraints/qb/QuantumBitBundle \
    -o dataset_dirs "datasets/sfdmu/qb/en-US/qb-pcm"
cci task run manage_expression_sets --org <cci_alias> -o operation activate_versions \
    -o version_full_names "QuantumBitBundle_V1"
```

Use the same sequence for the other models with their directory and version name
(`Server2_V1`, `RLM_MFG_GeneratorSet_V1`, `RLM_MFG_Fuel_Cell_V1`). The manufacturing two need no
`dataset_dirs`: their own files name every product and component. To run the build's own
steps, set the flags in `cumulusci.yml` and run `cci flow run prepare_constraints --org <cci_alias>`.

## Move an org to the renamed manufacturing models

The manufacturing models were named `GeneratorSet` and `Fuel_Cell` at first. An import under the
new names adds two models beside the old ones, and a product can be in only one active model. In
an org that has the old ones, deactivate them first, then run the build's steps with the org's
flags:

```bash
cci task run manage_expression_sets --org <cci_alias> -o operation deactivate_versions \
    -o version_full_names "GeneratorSet_V1,Fuel_Cell_V1"
cci flow run prepare_constraints --org <cci_alias>
```

Between the two commands these products have no rules. If you skip the first command, the flow
stops at step 15: the platform refuses to activate the new versions and names the active model to
deactivate. The old rules stay in force. Run both commands to recover.

The old models are then inactive and unused. To remove one, delete its ExpressionSet; its version,
definition, context link and association rows go with it:

```bash
sf data delete record --sobject ExpressionSet --where "ApiName='GeneratorSet'" --target-org <sf_alias_or_username>
```

Do the same for `Fuel_Cell`. The build does not bring a deleted model back. [Measured: 2026-12-26, 264, scratch, all of this section]

## Export

```bash
cci task run export_cml --org <cci_alias> \
    -o developer_name QuantumBitBundle -o version 1 \
    -o output_dir datasets/constraints/qb/QuantumBitBundle

# The two manufacturing models
cci task run export_cml --org <cci_alias> \
    -o developer_name RLM_MFG_GeneratorSet -o version 1 \
    -o output_dir datasets/constraints/mfg/genSet
cci task run export_cml --org <cci_alias> \
    -o developer_name RLM_MFG_Fuel_Cell -o version 1 \
    -o output_dir datasets/constraints/mfg/fuelCell
```

Export writes model metadata, polymorphic reference CSVs, and the blob over the files in
`output_dir`; review the diff before committing. Check the source org's actual
DeveloperName before exporting.

## Runtime verification

Reading `ConstraintModel` back proves storage, not execution. Query the model's
active version and associations, compare the expected Type/Port set with the org,
and execute configuration rules for a quote line using that model:

```text
POST /services/data/v68.0/connect/cpq/configurator/actions/configure
{
  "transactionLineId": "<configurable bundle QuoteLineItem Id>",
  "transactionId": "<Quote Id>",
  "correlationId": "<uuid>",
  "configuratorOptions": {
    "executeConfigurationRules": true,
    "validateProductCatalog": true
  }
}
```

Require a successful model solve without model errors, then repeat after importing
into already-active versions and cycling them. `configure` needs a saved line, and Place can refuse a
line before that: on `RLM_MFG_GeneratorSet` without `@(split = true)` on its generator type, a line of
quantity 2 was refused by Place and no line was saved [Measured: 2026-12-26, 264, scratch]. For a product a buyer may take more than once, place
lines of quantity 1, 2 and 3 with configuration rules on and read the saved lines back. See the
[constraint-model skill](../../skills/constraint-models/SKILL.md) for
association failure diagnosis and verification details.

## QuantumBitBundle rules

The shipped blob contains the full QB-COMPLETE configuration rules plus a virtual
Quote container. Cart rules require QuantumBit Database with API Access Requests
and recommend Essentials/Fundamentals Training. A product has one Component Type,
so the model uses LineItem types throughout. It has no AssetLineItem facet or
recommendation based on an existing Complete Solution asset.

## RLM_MFG_GeneratorSet rules

A switchgear gets one bay for the load and one generator breaker for each generator on the quote: a
low-voltage breaker up to 600 V, a medium-voltage one above that. With **Use Assets** on it also
gets one for each generator the account owns.

### Where the model differs from its source

This model came from another org, and its text was at first the same as there. Twelve lines now
differ, because each of these faults showed on an org [Measured: 2026-12-26, 264, scratch, all of this section]:

| Fault with the source's text | What the model says now |
|---|---|
| A 277/480 V generator got a medium-voltage breaker: `277/480` was missing from both low-voltage counts | Both counts name it |
| The count of owned medium-voltage generators started from the quoted ones, so a quote with Use Assets on got breakers for generators nobody owns | It starts from the owned ones |
| On an account that owns a generator, no generator could be configured. An owned generator arrives without its parts, so rules such as "exactly one general model" failed on it. More than ten owned would have failed too | The model reads each owned generator's voltage connection, which needs no parts. The engine may not add any (`closeRelation`), and there is no upper limit |
| With two or more generators, the engine did not number the bays: no solution, no bays, and Save & Exit disabled in the configurator. The rule was `distinct()` over the bay numbers | One rule that counts each number from 1 to 9 at most once. A repeated number gives one message: "Two bays share a number. Give each switchgear bay its own number." |
| A generator could take a terminal housing of either class at any voltage. At each of nine voltages from 220/380 to 7976/13800 the medium- and high-voltage top housing (`KS58-2`) was chosen, also for low-voltage generators | Four `exclude` rules choose the class by voltage: up to 600 V the low-voltage housings, above it the medium- and high-voltage ones |
| The right-entry housing arrangement (`KU94-2`) had the entrance type "Left". A generator whose control is placed on the right could not take it, and one whose control is placed on the left could | Its entrance type is "Right" |
| A generator line of quantity 2 or more had no solution, and once the other faults were fixed it was refused when the quote was saved through the API ("Cannot have a fractional quantity"). `SwitchgearBay` carries `@(split = true)` and `GeneratorSet` did not | `GeneratorSet` carries `@(split = true)` too |

When you export this model from an org that still has the source's text, these lines come back.
`python tests/metadata/test_mfg_model_values.py` catches the first three faults and the last three, not the fourth.

### Limits

- **The power of owned generators is a fixed 1,250 kW.** With Use Assets on, the model adds that to
  Total Power Required, whatever the account owns, also when it owns nothing. The source does the
  same. Do not size equipment from that total.
- A switchgear has nine bays, one of them for the load. With more than eight generators, quoted and
  owned together with Use Assets on, there is no solution.
- **A line of quantity above 1 becomes one generator line per generator.** `GeneratorSet` is split, as
  `SwitchgearBay` is, so a line of quantity 2, 3 or 8 is placed as that many lines of
  quantity 1, each configured on its own. Without the annotation the same line was refused when the
  quote was saved through the API: "Cannot have a fractional quantity". [Measured: 2026-12-26, 264, scratch]
- **On an amendment, add a generator as a new line; do not raise the owned line's quantity.** Raising it is refused with
  "Something went wrong while running configuration rules.Child already has a parent." (`PARENT_EXIST`). Without the
  annotation the raise solves, but a line of quantity above 1 is refused, so no text tried (the annotation true, false or absent) allowed both. A second
  generator line added to the amendment solves, as does a change of voltage on the owned line. [Measured: 2026-12-26, 264, scratch]
- An owned generator is counted by its voltage connection. The catalog also lets that part be sold and
  owned on its own, and by its data it then counts as a generator: on an account that owns only a voltage
  connection, with Use Assets on, one quoted generator gets two low-voltage breakers. [Measured: 2026-12-26, 264, scratch]

## Adding new models

Export into `datasets/constraints/<vertical>/<Model>/`, verify the reference maps,
edit the blob, and run `validate_cml -o data_dirs <directory>`. Import explicitly
with `data_dir` and appropriate `dataset_dirs`. If adding a model to the build,
include it in validation, import, and both lifecycle lists, preserving feature
prerequisites and verifying its runtime through the configurator.
