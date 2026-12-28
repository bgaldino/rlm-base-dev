# Measured CML and solver behavior (264)

Depth behind the parent [SKILL.md](../SKILL.md). Each line was measured on a live 264 org unless
tagged otherwise. Tag used below: `[M]` = `[Measured: 2026-12-15 to 2026-12-16, 264.15.x (USA1016), ent-r1 harness build]`.
Re-measure on a different release before relying on a line.

## Quantities and numbers

- Quantities in (0,1) are promoted to 1 and larger decimals are truncated before the solver. A
  decimal line needs a unit of measure with a scale. [M]
- `message()` comparing an `int` to a `decimal` never fires. `decimal(n)` rounds half up into the
  context, and a save rounds number attributes to 2 decimal places. [M]
- `maxRelationSize` caps at 1073741823 (the dev guide is off by one). A line above the declared
  bound is silently clamped to 1; a line above the int max fails configuration even when the
  relation is unmodelled. [M]
- Pricing values in CML use the tag form `@(tagName="ItemNetTotalPrice") decimal(2) x;`, not `extern`. [M]

## Syntax and declaration traps

- Declare `boolean x = strcontain(a, b);` inside the type body, never inline in `constraint()`.
  No trailing `;` after a type body. `total` is a reserved word. [M]
- A relation with more than one type is rejected. [M]
- The dev guide's `split = false` merge wording contradicts the solver, which throws. A
  bundle-child option is a single tick box, so a duplicate add is unreachable in the configurator. [M]
- `noneLeafCardVar`: declare it to exclude intermediate abstract types; without it activation
  throws a null-pointer error. [M]
- An unknown `contextPath` or line tag activates and silently defaults; there is no design-time
  check. [M]
- An undeclared child breaks the model (Save is disabled). The 4-argument relation-only `hide`
  does nothing. [M]
- A model that omits a relation activates but fails at configure. Use `allowMissingRelations` for a
  shared component that some bundles omit. [M] The configure failure reads `Unable to find a
  relation in type '<instance name>' for product '<Name>' with referenceId '<PRC id>'. Please add
  relation within type.` With no matching port, VALIDATION and PROPAGATION mode always throw it.
  In other modes it is thrown for a bounded user-configured child, a child under a read-only
  or asset relation, and a default child, and in RESOLVE mode that child is dropped instead. [Platform behaviour, traced]
  `allowMissingRelations` is read once, before the solve. It removes every child whose port name is
  null, with its subtree, solves, then restores them. A child whose port name resolves but is
  missing on the type is not covered. [Platform behaviour, traced]
- Pair-column ranges for numeric bands are written `"[Min__c,Max__c]"` in a table filter. [M]

Activation results measured through `cml_tool.py push` on a bundle with one relation
(`[M2]` = `[Measured: 2026-12-18, 264.15.6 (USA1016), ent-r1 harness build]`):

- `boolean x = [true, false];` fails with `line <n>:<m> Statement [true,false] not supported for
  BOOLEAN` (the position varies with the model); declare `boolean x;`. [M2]
- `message(x, "text", Error)` with an unquoted severity fails with `Couldn't find attribute
  'Error' in <Type>`; quote the severity. [M2]
- A type declared twice fails with `Type <Name> is already defined in the model <ApiName>`. [M2]
- `message(child[T] > 0 && x, "text", "Error")` with an inline compound condition activated;
  staging the condition in a boolean was not required for activation; behaviour at configure was
  not measured. [M2]
- A model with no `type LineItem;` fails with `Could not find definition for following types:
  [LineItem]`. [M2]

The picklist-default behaviour measured on the same org is in
[Adding attributes to an existing product](../../product-catalog-loading/references/editing-in-an-org.md#adding-attributes-to-an-existing-product).

## Rules and what they do

- On 264, `hide`, `disable` and the relation-only `hide` have no visible effect on a class-based
  relation; only `exclude` and constraints act. A class-type `hide` errors with `domainType null`. [M]
- `exclude` renders as hide. `exclude` plus `disable` still hides. `exclude()` drops silently. A
  max-1 group does not auto-clear. A disabled-and-selected option cannot be deselected by the rep. [M]
- A hidden-but-ticked child stays selected under hide rules. Summary keeps a hidden item, and
  `hide` does not filter API adds. [M]
- Header-extern hide: `SalesTransactionName` works with no mapping change. A header-only extern
  change applies only on a line change or a configurator save. [M]
- The `filterExpression` annotation narrows static product relations over a `productField`, not
  classification relations. [M]
- An expression constraint flags only one child instance. [M]
- `this.isChanged` / `isUserConfigured(attr)` is true only in the changing call; rule consequences
  revert. `getPreviousAttributeValue` is refused. [M]
- Attribute default is soft: the solver moves it silently and refuses it on a pick. A PCM default
  on the configurator-only path needs CML `@(defaultValue)`. [M]
- Per-value require pattern: sum or count a relation attribute into an `int` variable; the
  `require` quantity must be a plain identifier. [M]
- Lines placed with configuration method `Skip` and then loaded under aggregate rules can be
  recolored or dropped. Place with `System`, or add through the configurator. [M]
- Do not edit lines a `require` added on 264 (a `require`-added line edited in the line editor
  loses the rule-set attribute and `require` adds a duplicate; an open defect, scheduled 268). [M]
- To remove B when A is deselected, use guardrails. [M]
- Two-pass pipeline (configure, price, configure) is the workaround when a rule reads a stale
  price. [M]
- Update-nodes on a picklist attribute needs the `AttributePicklistValue` id. [M]
- A picklist attribute is compared by the option's `Value`, not its Name, Code or DisplayValue. An option whose Value the
  model's list does not name fails with `Value '…' is not in domain [...]`, and none of the rules on it run
  [Measured: 2026-12-25, 264, scratch].

## Owned assets and numbering

Measured on `RLM_MFG_GeneratorSet`, whose [differences from its source](../../../datasets/constraints/README.md#where-the-model-differs-from-its-source)
come from these [Measured: 2026-12-26, 264, scratch]:

- **A relation from `Asset` to a type with required parts can block every configuration on the account.**
  The owned item loads without its parts, so its `[1]` relations fail ("Component Number for … need to be
  between 1 and 1"), even when the rule that uses the relation is off. `closeRelation`, `readOnly` and
  `disableCardinalityConstraint` did not help. Relate to a component that every owned item has once,
  needs no parts and carries the attribute you count, with `closeRelation = true`. `validate_cml` warns on
  this shape.
- A second type for the owned items is no way out: a product maps to one type in a model, and a type
  without an association does not activate.
- **An upper bound on an `Asset` relation refuses the accounts that own more.** With `[0..10]` and eleven
  owned: "Have 11 components, can't have more than 10 components in Port …". Leave the bound off;
  `validate_cml` warns on one.
- A cancelled asset (`CurrentQuantity` 0) is not counted.
- **`distinct(<relation>.<attribute>)` checks numbers but does not choose them.** With three or more
  children and no numbers sent, there was no solution. `split`, a default value, `peelable`, `strategy` and
  `domainComputation` did not help. One `constraint` that joins `<relation>.count(<attribute>==1) <= 1` for each
  number with `&&` was solved, up to nine children.
- **On `RLM_MFG_GeneratorSet`, a `GeneratorSet` line of quantity 2 failed Place with "Cannot have a fractional quantity"**,
  although two lines of quantity 1 solved. Constraint Instance Quantity (`enableConstraintInstanceQtyAccess`, which
  `post_constraints` deploys) was on. `SwitchgearBay` carried `@(split = true)` and `GeneratorSet` did not; with the
  annotation on `GeneratorSet`, quantity 2, 3 and 8 place as one line per unit. With `split = false` stated, a line of
  quantity 2 was refused as before, and two generator lines of quantity 1 on one quote had no solution. With the model's earlier text, which found no solution, the line was saved
  with a Warning instead.
- **On that model, raising the quantity of an owned `GeneratorSet` line on an amendment is refused** with "Something went
  wrong while running configuration rules.Child already has a parent." (`PARENT_EXIST`). Of the three texts tried
  (`split = true`, `split = false`, no annotation), none allowed both that raise and a line of quantity above 1: without
  the annotation the raise solves but the quantity-2 line is refused. Add the generator as a new line instead; a second
  line and a change of voltage on the owned line solve.
- Each failed `constraint` shows its own message: nine rules with one text showed it nine times. Join them.

## Saved answers and node status

[Measured: 2026-12-27, 264, scratch, one org], `QuantumBitBundle`, on amendment lines through Place with rules on:

- **When a line's quantity or an answer changes, its other saved answers hold only if its node status
  (`RLM_ConstraintEngineNodeStatus__c`) lists its attributes.** With a blank status, a changed quantity or answer set every answer the request didn't send to its
  default, with a success response. A status of `Changed` with no attribute list did the same (one product, a quantity edit). An answer sent in the same request as a change held.
- With a list, the answers held, also when the entries read `Default` or `Engine`, not `User`. This is on an amendment order's lines after a
  header-only Place wrote the status; new lines weren't tried.
- Only the changed line was reset. A bundle child with a blank status and no edit kept its answer.
- An amendment's new lines get the status from the repo's triggers on `QuoteLineItem` and `OrderItem`; an org without the second one starts
  order lines blank: [the runs and what to do](../../asset-lifecycle-changes/references/amendments-and-attributes.md#order-output-and-saved-answers).

## Dates

- Derive dates first; date values cannot be message arguments. `workdays` is off by one on a
  Sunday. Unassigned dates default to 2020-01-01. [M]

## productField

- Works on classification-associated types. Needs the engine integration user to have Product2
  Read and field-level read; otherwise a 500 ("could not validate and filter product fields").
  Name FLS and View All on Product2 are refused. A blank value is unbound. Reactivate the model
  after changing the field set. [M]

## Models, versions and association

- An active model does not pick up a product association added after activation until the version
  is cycled. [M]
- A product can be in only one active model; deactivate your previous model before testing variants.
  `Product2.StockKeepingUnit` is unique; carry a test key in `ProductCode`. [M]
- Header tags that exist only on the Quote mapping (for example `QuoteAccount`, `GrandTotal__std`)
  activate cleanly but break the Order call for every model in the library. Keep a model's tags on
  both mappings. [M]
- The constraint version activate path is `industries/constraints/...`, not `connect/industries/...`. [M]
- Inline attribute columns work up to 8 or 12, and inline attributes honour `IsReadOnly` and CML
  `disable`. [M]

## Static versus dynamic split

- A static split shows 1 instance and does not copy undeclared attributes. For N instances use a
  dynamic split. A child cannot be cloned in the configurator (refused). [M]

## Place and gate behaviour

- A `RunAndAllowErrors` Warning still sets line `ValidationResult = Warning`, which blocks
  `createOrdersFromQuote` ("config warnings in the quote"). `RunAndAllowErrors` and `RunAndBlockErrors` are
  Place values that PST rejects. PST `Force` and `System` write the RTEL row. [M]
- The order gate relies on validation rows. PST without `validateProductCatalog`, and plain DML
  header edits, bypass it. A Place Quote API fix leaves a stale RTEL row. [M]
- `ProductConfigurationRule` is UI-only (not creatable through the API); activate it from the list
  row menu, Edit Rule, Status. [M]
- Computed-attribute recipes: an async flow that updates the QLI makes order creation fail with
  "prices aren't updated"; write to a separate audit object. An attribute-only Place with pricing
  `Skip` does not save the line, so line flows do not fire. For async-path flows use an
  `IsChanged` operator in the entry condition (a start `filterFormula` fails to deploy); a
  checkbox formula field plus `LastModifiedDate` `IsChanged` works. [M]
- Saved configurations are per user: the REST resource acts for the running user, the entity cannot
  be queried with SOQL, and the cap is 80 per product. [M]
