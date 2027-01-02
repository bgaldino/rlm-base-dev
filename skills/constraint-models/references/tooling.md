# Writing and checking models from a script

This skill's `cml_tool.py` is a small CLI over the same REST routes the
constraint tasks use. It takes one `--target-org <sf_alias_or_username>`, sends every request
through the sf CLI, and holds no org ids. In the commands, `<skill_dir>` is the folder that holds
this skill's `SKILL.md`.

| Command | Does | Writes? |
|---|---|---|
| `size` | Byte length of each constraint model version, or of one model's with `--api-name`, and its share of a limit; exit 1 if any is over or the org has no model of that name | No |
| `push --api-name <Name> --file <model-file>` | Cycles the active version (else the latest): saves the model in service to `<file>.previous` (active version only), deactivates if active, writes `ConstraintModel`, activates, reads the blob back and fails on a mismatch or an inactive version | Yes, with `--confirm` |
| `scaffold --spec <spec.json> [--out <ids.json>]` | Creates a classification, picklist attributes, products, selling model option, price book entries, an Expression Set with its version and the constraint rows, from a spec | Yes, with `--confirm` |

Mutating commands print a preview unless `--confirm` is given. `scaffold` prints the ids it
created, including `groups`, `components` and `ports` for spec `components`; without `--out`, a failure part-way prints none.
Nothing here removes what `scaffold` created: read [the clean-up](#clean-up-after-scaffold) before you run it with
`--confirm`, and keep the ids. The `--out` file must be a new one, in a folder that exists and can be written:
the tool checks that before it creates anything, so a second run can't replace the ids of the first.

Exit codes: 0 done or previewed; 1 a call failed, a check did not hold, the org has no such model, or `size` found one
over `--limit` (`push` only prints it); 2 wrong options, a file that cannot be read or written, a spec with errors, a picklist code too long for
the org, no `sf` CLI, or no connection or sign-in to the org. After a write was sent a failure is always 1. Each command prints its org to stderr.

```bash
python3 "<skill_dir>/scripts/cml_tool.py" size --target-org <sf_alias_or_username>
python3 "<skill_dir>/scripts/cml_tool.py" scaffold --spec "<skill_dir>/assets/example-spec.json" --target-org <sf_alias_or_username>
python3 "<skill_dir>/scripts/cml_tool.py" scaffold --spec "<skill_dir>/assets/example-spec.json" --target-org <sf_alias_or_username> --confirm
```

A spec without a `context` key links the model to the context definition `RLM_SalesTransactionContext`, this
repository's extended sales transaction context, which the org must already hold.

## The spec

[`example-spec.json`](../assets/example-spec.json) shows the shape: a `prefix` (names, codes and the model ApiName
`CM_<prefix>` derive from it, so reruns in one org need a new prefix), `attrs` (each with
a developer name and picklist `values`) and `products` (a name and a tag, plus optional `components`: `{"child": "<other product name>", "relation": "<relation in the CML>"}`, each of which creates a `ProductComponentGroup` (one per parent), a `ProductRelatedComponent` and its `Port` row). Only a single component under one parent was verified live; multiple relations under one parent and nested bundles are unmeasured, and the tool allows one child per relation (more than one is unmeasured). The tool refuses a spec it cannot build before it creates or reads anything (a preview checks too). Rules: unknown keys are refused at every level (spec, attr, product, override, component); `prefix`, product names, attr `label` and attr `values` are non-empty with no leading or trailing whitespace and no control, format (such as a zero-width space or soft hyphen) or line or paragraph separator characters, because they become record names and values and those characters can make one look blank (other look-alikes, such as a no-break space or unnormalized accents, are not caught; the format-character rule also refuses text that needs a zero-width joiner or non-joiner or a direction mark); a product `tag` and a component `relation` are ASCII CML identifiers (letters, digits and `_`, no leading digit, not the reserved word `total` in any case, a precaution: only lowercase was measured), stricter than the Help text's unicode letters; product tags may repeat on purpose (shipped data shares a Type tag across products); the names of products that are a parent or child of a component cannot contain `.`; product names, attr `dev` values, each attr's `values` and the relations under one parent are unique ignoring case (full Unicode case folding, so `Straße` and `STRASSE` collide, a precaution: how Salesforce compares them was not measured); `price` is a number from 0 up to (not including) 1e15, `context` (a lookup key) a non-empty string under the same rule as names, and an attr or override `default` is one of that attr's `values`. Apart from the picklist `Code` below, the tool checks the length (limits unmeasured) of no name, code or value it writes, whether derived from the prefix or passed through from the spec (picklist values and attr labels), so keep the prefix, names and values short. Product
`Code`, the attribute `Name`, `DeveloperName` and `Code`, and picklist value codes are
unique per org, which is why they carry the prefix (attribute `<prefix>_<dev>`, product
`<prefix>_<name>`; in `DeveloperName` and the ApiName, characters other than letters and
digits in the prefix become `_`). Two
scaffolds with the same attributes and different prefixes both completed, and the same
prefix twice failed with a duplicate `Code`
`[Measured: 2026-11-27, 264, scratch org]`.

An org with B2B Commerce also has `AttributePicklist.Code` and requires it; a default build does not have the
field. Before it creates anything, `scaffold` reads the object's fields and sends `<prefix>_<dev>` as that `Code`,
the attribute's own code and so the same on every run, only where the field is there. It stops with exit 2, with
nothing created, if a code is longer than that field takes. Without a `Code` such an org answers `REQUIRED_FIELD_MISSING`, `Required fields are
missing: [Code]` `[Measured: 2026-12-28, 264, scratch org]`.

## Clean up after scaffold

By hand, by id. **Look up all ids before you delete anything:** the output has no picklists, attribute rows, selling model
options or price book entries, and after a failed run it can miss the last records too. The classification, picklists and
attributes have names that start with the prefix, products a `ProductCode` that does; the rest hang on those.

This order removed everything, each record once `[Measured: 2026-12-28, 264, scratch org with B2B Commerce]`:

1. **Make the model inactive:** a PATCH of `{"status": "Inactive"}` to
   `/services/data/v<api>/industries/constraints/{expressionSetId}/versions/{versionId}`.
2. **Delete the model** with the `expression-sets` skill's command, which previews without `--confirm`:
   `python3 skills/expression-sets/scripts/delete_expression_set.py --target-org <sf_alias_or_username> --expression-set CM_<prefix>`.
   The set, its version, definition, context link and constraint rows go together. The Help says "Deleting or restoring
   constraint models isn't currently supported" `[Help: ind.product_configurator_create_a_constraint_model, 264]`; the
   org did it all the same.
3. **The product:** `ProductAttributeDefinition`, `PricebookEntry`, `ProductSellingModelOption`, `Product2`. The price book
   entry goes before the option: the org refuses to remove the option while an active entry has the same product and
   selling model.
4. **The attributes:** `ProductClassificationAttr`, `AttributeDefinition`, `AttributePicklistValue`, `AttributePicklist`,
   and last the `ProductClassification`.

Not measured: a spec with `components`, whose `ProductRelatedComponent` and `ProductComponentGroup` records go with the
product by the org's own description of `Product2`, and an org without an active `OneTime` selling model, where `scaffold` also creates
`<prefix> One Time`.

## What to use it for

- Check a model against the save limit before importing it
  ([size-and-limits.md](size-and-limits.md)).
- Build a throwaway classification-based test product and model in a scratch org, then
  read the product back through Configure ([computed-attribute-and-setup.md](computed-attribute-and-setup.md)).
- For shipped models under `datasets/constraints/`, keep using `import_cml`,
  `export_cml`, `validate_cml` and `prepare_constraints`; they remap record ids through
  CSVs, which this tool does not.

## Gotcha: write the model through the data API, not Tooling

`push` writes `ExpressionSetDefinitionVersion.ConstraintModel` with a data-API sobject
PATCH (base64 body) and reads it back through the data-API blob GET. A Tooling PATCH of
the same field is refused: without `Metadata` it returns `REQUIRED_FIELD_MISSING`, and with
`Metadata` plus `ConstraintModel` it returns `FIELD_INTEGRITY_EXCEPTION`, `Only the Metadata
and FullName fields may be specified on ExpressionSetDefinitionVersion, or else Metadata
must be excluded. Invalid field(s): [ConstraintModel]`. The Tooling GET of
`.../ExpressionSetDefinitionVersion/<id>/ConstraintModel` returns the raw text and is a valid
read-back
`[Measured: 2026-12-18, 264.15.6 (USA1016), ent-r1 harness build]`.

## Gotcha: never round-trip the Connect read

`GET industries/constraints/{expressionSetId}/versions/{versionId}` returns `constraintModel`
HTML-escaped (`"` as `&quot;`, `&` as `&amp;`). Its length is wrong, and writing it back
stores escaped text that fails to parse on activation
`[Measured: 2026-11-26, 264 (USA796), ent-sb0 harness build]`. Read the stored blob
(`ExpressionSetDefinitionVersion.ConstraintModel`) for sizes and read-backs; the tool does,
and `push` reads the blob back after activation and fails if it differs from the file or
the version is not active. `QuantumBitBundle` reads 8,774 bytes and `Server2` 21,541, the same as their repo files.

## When a push fails

A failed activation leaves the new blob stored and the version inactive; the old model is
no longer the stored one `[Open: seen on the model that lacked the LineItem type; the stored
blob was not read back after that failure]`. Before writing, `push` saves the model in service to `<file>.previous`, but only when
the version is active. A rerun after a failed activation finds the version inactive, so
it leaves `.previous` alone; pushing that file restores the old model
`[Open: restore from .previous not run against a live org]`. The backup is
gitignored (`*.previous`). A connection reset during the
cycle left a model inactive once `[Measured: 2026-11-26, 264 (USA796), ent-sb0 harness build]`;
rerunning the same command works, because `push` skips the deactivate step for an
inactive version. With no active version `push` targets the latest one, which on a
model with several versions may not be the one the first run used: read the version in
the preview line before `--confirm`. A model must declare `type LineItem;` before its subtypes, as every shipped
model does; a test model without it did not activate
`[Measured: 2026-11-26, 264 (USA796), ent-sb0 harness build]`.

## Status

The unit test (`tests/skills/constraint-models/test_cml_tool.py`) covers size arithmetic, the push call order
against a fake transport, a read-back that comes back escaped, the `.previous` backup (made
for an active version, left alone for an inactive one, and holding the old text in a full
`cmd_push` run), and spec validation.
Run against a full 264 build `[Measured: 2026-11-26, 264 (USA796), ent-sb0 harness build]`:
`size` (read-only); `scaffold`, which created the classification, attributes, product and
Expression Set with its association; and `push` of a one-product model with `type LineItem;`
declared, cycled once from inactive and once from active, with the read-back identical and
the version active. Run again on an org with B2B Commerce, from the skill's folder: `scaffold`, the same spec a second
time (refused with `DUPLICATE_VALUE` on the classification's `Code`, nothing created), and `push` from inactive and from
active, each read back identical `[Measured: 2026-12-28, 264, scratch org]`.

### Port rows, verified on a 264 org

`scaffold` with a `components` entry creates, in order, the `ProductComponentGroup` (a group is mandatory for a
configurable parent: "Group is mandatory for configurable parent product."), the `ProductRelatedComponent`
(`Name` is not writable) and the `ExpressionSetConstraintObj` `Port` row. Read back with
`SELECT ConstraintModelTagType, ConstraintModelTag, ReferenceObjectId FROM ExpressionSetConstraintObj WHERE ExpressionSetId = '<id>'`:
two `Type` rows (the product tags) and one `Port` row tagged with the relation name whose `ReferenceObjectId` equals
the `ProductRelatedComponent` id. `push` of a model declaring that relation then activated. The same model on a scaffold
without `components` failed to activate with `Missing association for product(s) [...] of relation parts and parent type ...`
`[Measured: 2026-12-24, 264.15.6, harness-built scratch org]`.
