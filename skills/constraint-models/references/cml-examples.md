# CML examples: where to learn each pattern

Read this when you know what a model has to do and want the published example closest to it. The
264 developer guide has many small examples and one worked model; none is indexed by business use
case, so this file is that index. Every page named here is in the 264 snapshot under
`docs/salesforce/264/dev-guide/articles/`.
Rules for writing and deploying a model are in [`SKILL.md`](../SKILL.md); this file only points.

Tags: `[Dev guide: <page>]`, `[Help: <id>]`, `[Repo: <path>]`, `[Measured: <date>, 264, <org>]`, `[inferred]`, `[Open: <check>]`.

## Start here

| If you need | Read |
|---|---|
| What CML is, its parts | [Dev guide: `cml-what-is-constraint-modeling-language`, `cml-cml-core-concepts`, `cml-appendix-model-structure`] |
| One worked model end to end (global properties, types, variables, relationships, constraints) | [Dev guide: `cml-constraint-model-example-modeling-a-generator-set`] |
| Which rule type to use | The rule pages in the table below |
| Performance and style | [Dev guide: `cml-cml-best-practices`] and its child pages |
| A working model you can import and read, with its catalog data | [Repo: `datasets/constraints/README.md`] (QuantumBit bundle, Server2, RLM_MFG_GeneratorSet, RLM_MFG_Fuel_Cell) |

## Core concept examples

[Dev guide: `cml-core-concept-examples`] has nine numbered examples on the generator-set theme.

| Example | Teaches |
|---|---|
| 1 Regex global variable | A global pattern used to validate and parse a value (for example splitting a voltage string into parts). |
| 2 `groupBy` virtual group | One virtual group per distinct value of an attribute, each aggregating its own members from the quote lines (`sourceContextNode`). |
| 3 `sharingCount` | Letting the engine reuse an instance across many relations (needs `split` and a sharing relation) so large option counts stay tractable. |
| 4 `contextPath` and `tagName` | Binding an external variable to a header field or a Context Definition tag so the model reads transaction data. |
| 5 Format specifiers and dates | `%s` and `%d` (or `{}`) in messages, and comparing dates in constraints. |
| 6 Arithmetic and aggregates | Calculations and relation aggregates; calculated variables need explicit domains and the calculation sits in a constraint, not an inline declaration. The page's `ceil()` line is not a safe pattern: do not put `ceil()` inside `constraint(...)`; see the DO NOT in [`quantities-from-attributes.md`](quantities-from-attributes.md#do-not) and [Rounding up](quantities-from-attributes.md#rounding-up) for measured failures and the bracket that rounds up. |
| 7 Asset-based constraints | A second relation sourced from `Asset` with `closeRelation=true`, so a rule counts both the quote and the installed base. |
| 8 Asset scope drives an auto-add | A `require()` conditioned on the installed base: owning a type adds a product to the quote, and not owning it enforces a prerequisite product; the asset relation needs `closeRelation=true`. |
| 9 Type hierarchy with require and exclude | A bundle with several relations of different types, subtypes (`Heater : Accessory`) taking part in relations typed to their parent, and `require()` and `exclude()` in one model. |

## Business-centric examples

[Dev guide: `cml-business-centric-cml-examples`] (with `cml-business-centric-cml-guidelines-quantity-and-aggregation-fun`):

| Example | Teaches |
|---|---|
| 1 Derived aggregates | A total quantity or sum over a relation, then enforced in a constraint. |
| 2 Circular dependencies | Breaking a loop between derived values. |
| 3 Grouped aggregation | Summing users across regions with a group. |

Quantities derived from attributes (per-unit, per-N rounded up, zero unless chosen) are measured in this repo:
[`quantities-from-attributes.md`](quantities-from-attributes.md).

## Rule types

| Rule | Page | Use it to |
|---|---|---|
| Require | [Dev guide: `cml-require-rule`, `cml-require-rule-vs-constraint`] | Force components in when a condition holds, with quantities and attributes. |
| Exclude | [Dev guide: `cml-exclude-rule`] | Remove a type from a relationship when a condition is true. |
| Hide or disable | [Dev guide: `cml-hide-disable-rule`] | Remove an option from the selection menu or leave it visible but unselectable. |
| Message | [Dev guide: `cml-message-rule`] | Show a message under a condition. |
| Preference | [Dev guide: `cml-preference-rule`] | Ask the solver to satisfy a condition if it can; failure is an Info message. |
| Set default | [Dev guide: `cml-setdefault-rule`] | Preselect components with attributes and quantity, triggered, not enforced. |
| Recommend | [Dev guide: `cml-recommendation-rule`] | Suggest a type or relation; the engine returns it but the UI must show it. See [product-catalog-modeling discovery](../../product-catalog-modeling/references/discovery-and-clone.md#recommendations). |
| Action | [Dev guide: `cml-action-rule`] | Emit an action string for external code. |
| Table constraint | [Dev guide: `cml-table-constraints`] | Allow only listed combinations of attribute values. |
| Selling model | [Dev guide: `cml-set-product-selling-model-constraint`] | Set a type's product selling model; it cannot change an existing quote line's model. |
| Ramp and quote groups | [Dev guide: `cml-quote-group-ramp-segment-constraints`] | Target quote groups and ramp segments; see [`ramp-groups.md`](ramp-groups.md). |

## Annotation examples

[Dev guide: `cml-annotation-examples`] indexes eleven annotations, each with a short example:

| Annotation | Page | Teaches |
|---|---|---|
| `closeRelation` | `cml-annotation-example-closerelation` | The engine may not add lines to this relation. |
| `configurable` | `cml-annotation-example-configurable` | Whether a model element can be configured. |
| `defaultValue` | `cml-annotation-example-defaultvalue` | Starting value of a variable. |
| `domainComputation` | `cml-annotation-example-domaincomputation` | Fixed or dynamically computed domain. |
| `guardrails` | `cml-annotation-example-guardrails` | Stop the solver changing named attributes or relations. |
| `peelable` | `cml-annotation-example-peelable` | Soft selections the engine may modify to satisfy a rule. |
| `productField` | `cml-annotation-example-productfield` | Load a Product2 field from the catalog at activation. |
| `propagateUp` | `cml-annotation-example-propagateup` | Control aggregation between child and parent. |
| `relatedAttributes` | `cml-annotation-example-relatedattributes` | Reset a domain to its original for `domainComputation`. |
| `sequence` | `cml-annotation-example-sequence` | Execution and configuration order. |
| `split` | `cml-annotation-example-split` | Whether instances of the type are split. |

## Structure and debugging

- Type hierarchies, inheritance and overriding: [Dev guide: `cml-type-hierarchies`].
- External variables read from the transaction header: [Dev guide: `cml-external-variables`].
- Proxy variables reach a parent, root or sibling type: [Dev guide: `cml-using-proxy-variables-constraints`].
- Best-practice pages worth reading before a large model: cardinality, domains, calculations in constraints, combining relationships,
  `sequence`, adding a product as its own constraint, virtual quote root for cross-bundle logic, dependent logic and relation aggregates
  [Dev guide: `cml-cml-best-practices`]. Size limits: [`size-and-limits.md`](size-and-limits.md).
- Debugging and the Apex debug log: [Dev guide: `cml-debugging-cml`, `cml-use-the-apex-debugging-log-file`].

## Gaps and caveats

- The examples are per-feature snippets; they are not deployable models tied to PCM data. The repo's shipped models are, see above. [Repo: `datasets/constraints/README.md`]
- Whether every 264 example compiles as written was not run here. One is a known failure: the core concept example 6 `ceil()` line (see the DO NOT linked in its row above). [Repo: constraint-models/references/quantities-from-attributes.md, M4 and M7]
  [Open: compile and activate each example model (core concept examples, business-centric examples, generator-set model) against matching PCM data on a fresh 264 org and record which, if any, fail]
- The asset-based examples are core concept examples 7 and 8; none covers amendment or renewal flows. [inferred]

## Deriving a configuration code

Nothing in 264 generates a product code from a configuration (no Help or dev guide page in the 264 snapshot). [inferred]
Product variants give each attribute combination its own pre-built product and SKU; they do not derive a code at configuration time and do not cover
bundles whose code depends on selected components. [inferred] [Help: `ind.product_catalog_create_product_variants_in_revenue_cloud`]

There are two routes.

**1. Apex queueable after commit (measured); a Flow variant is open.** [Measured: 2026-11-26, 264, scratch]

- Add a text field on the quote line and on the order line, and a context attribute on the sales transaction item mapped on both the quote and order entity
  mappings (an insert-only extension of the context definition), so the value travels to the order line. [Repo: `skills/context-service/references/authoring-and-lifecycle.md`] [Repo: `skills/context-service/references/data-model-and-api.md`]
- A trigger on `QuoteLineItem` enqueues a queueable per quote. The queueable reads `QuoteLineRelationship` for each root, sorts the child product codes, and writes
  `rootCode:child-child-...` to the root line. A delete trigger recomputes the root when a child is removed.
- The hierarchy lives in `QuoteLineRelationship`, which does not allow triggers (an Apex trigger is refused: "SObject type does not allow triggers"; the same holds for
  `QuoteLineItemAttribute`). On a Place create the relationships are written after the lines, so a synchronous line trigger runs first and sees no hierarchy and the code stays empty.
  Compute it after commit.
- Results: the code was set on first save, after adding a child, after deleting a child, and survived a reprice with Force; the order line carried the same code, with child order lines empty.
- Limits: the code appears a moment after the save; an edit to attributes only does not fire it, so refresh needs a line update. Positional pattern fields as in CPQ were not built;
  the measured code sorts child product codes.
- [Open: a record-triggered Flow with an asynchronous path instead of the queueable; configurator UI save and amend or renew paths; the carry to the order without the context mapping]

**2. CML string functions (not measured).** CML can read `Product2.ProductCode` with `productField`, and has `strconcat`, `join` and `strformat`.
[Dev guide: `cml-annotation-example-productfield`, `cml-string-variable-functions-and-operators`] A string derived by the engine persisted to each child's attribute record only under a bundle
root that is a type in the model; under a root that is not, the children kept their default. [Repo: `constraint-models/references/quantities-from-attributes.md`, M27 and M28]
[Open: `strconcat` or `join` over `productField` ProductCode on a modelled bundle root, with a `parent()` positive control, and a free-text attribute domain; the measured string used a fixed picklist domain]
