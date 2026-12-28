# Sizing a Bundle from Answers — Component Quantities from Attributes

Sub-file of the [constraint-models skill](../SKILL.md). Read it when a constraint model has to
set component quantities from answers on the bundle, for example one badge per seat,
two kiosks per 25 seats rounded up, or service hours computed from other quantities.

The parent skill covers file layout, wiring, deployment and the headless `configure`
check. This file covers only the CML that sizes a bundle and how to test it.

**Claim tags.** `[Dev guide: <article>]` is the 264 developer guide snapshot under
`docs/salesforce/264/dev-guide/articles/`, cited by file name without `.md`.
`[Help: <article>]` is the 264 Help snapshot under `docs/salesforce/264/help/articles/`,
cited the same way. `[Platform behaviour, traced]` is a rule read from the platform's own behaviour, not
measured here; where it explains a measured row, both tags appear. `[Platform behaviour, traced in part]` is the same, but only the mechanism was read in source; its scope, path or consequence isn't established. `[Repo: <file>]` is this repository. `[Measured: M<n>]` is row M<n> of
[Measured on 264](#measured-on-264), a live run on a 264 (API v68.0) scratch org. Claims
tagged `[Measured: <date>, …]` come from separate lifecycle runs, scoped as stated. Questions
none of these settle are listed once, under [Open items](#open-items). The worked example
as a whole has not been run, but a model built on its patterns has (rows M22 to M33).
Where the dev guide and the org disagree, this file follows the org and says so.

---

## Contents

- [Quick Rules](#quick-rules)
- [DO NOT](#do-not)
- [Cardinality vs reading quantity](#cardinality-vs-reading-quantity)
- [One line per component: `@(split = false)`](#one-line-per-component-split--false)
- [Raising the 9,999 cap: `maxRelationSize`](#raising-the-9999-cap-maxrelationsize)
- [Deriving quantities from attribute values](#deriving-quantities-from-attribute-values)
- [Rounding up](#rounding-up)
- [Chained derivations](#chained-derivations)
- [Scope: read quantity per instance](#scope-read-quantity-per-instance)
- [Exclusions](#exclusions)
- [Checks across top-level lines: a virtual `Quote` container](#checks-across-top-level-lines-a-virtual-quote-container)
- [Answers on an amendment](#answers-on-an-amendment)
- [Warnings that don't block](#warnings-that-dont-block)
- [Testing it headlessly](#testing-it-headlessly)
- [Examples](#examples)
- [Measured on 264](#measured-on-264)
- [Open items](#open-items)
- [Validation Checks](#validation-checks)

## Quick Rules

1. **Create and remove components with cardinality: `relation[Type] == <expression>`.**
   A cardinality constraint makes the engine add or remove instances to satisfy it
   `[Dev guide: cml-best-practice-access-quantity]`.
2. **Treat `lineItemQuantity`, `ItemEndQuantity` and `this.quantity` as read-only.** Use
   them only in calculation or evaluation rules, never to create components
   `[Dev guide: cml-best-practice-access-quantity]`
   `[Dev guide: cml-using-proxy-variables-constraints]`.
3. **Stage every derived number in an `int` variable with an explicit, small domain,** set
   by a `constraint(...)`, then drive the cardinality from that variable. Derived values
   without explicit domains can fail to initialize
   `[Dev guide: cml-core-concept-examples]`
   `[Dev guide: cml-business-centric-cml-guidelines-quantity-and-aggregation-fun]`.
   Round up with the integer bracket in [Rounding up](#rounding-up), never with `ceil()`
   inside a constraint (see [DO NOT](#do-not)).
4. **Use `int`, not `decimal`, for anything that becomes a line quantity.** `decimal` isn't
   supported for the quote line quantity field `[Dev guide: cml-variable-data-types]`. A
   `decimal(2)` product of 1.50 × 2 did set a cardinality of 3; a fractional result wasn't
   tested `[Measured: M15]`.
5. **Keep data flowing one way:** answers → derived variables → cardinalities. A loop
   through `total()` back into the same relation leaves the aggregate unbound if the loop
   isn't broken
   `[Dev guide: cml-business-centric-cml-guidelines-quantity-and-aggregation-fun]`. The
   dev guide breaks such a loop with `@(sequence = n)` (see
   [Chained derivations](#chained-derivations)); this file avoids the loop instead.
6. **Give every constraint that sizes or derives a quantity its own message,** so a test
   can tell which rule rejected a configuration `[Dev guide: cml-logical-constraints]`.
   Rules that a choice switches on and off share their relation's message; see
   [Zero for a component a choice excludes](#zero-for-a-component-a-choice-excludes).
7. **Test with configuration rules on,** and assert each expected rejection by its own
   message (see [Testing it headlessly](#testing-it-headlessly)).
8. **Annotate each component type a rule sizes `@(split = false)`,** unless its lines must
   carry different attribute values. Without it, a downward hand edit split the line
   instead of being rejected `[Measured: M22]`. See [One line per component](#one-line-per-component-split--false).
   On `RLM_MFG_GeneratorSet`, the top-level generator type needed `@(split = true)`; `false` also refused
   quantity 2 and had no solution for two lines of quantity 1; with `true`, amend by adding a line, not by raising the owned one. See
   [A top-level line type that needed `split = true`](#a-top-level-line-type-that-needed-split--true).
9. **Set `property maxRelationSize` when any relation can exceed 9,999.** That is the
   default cap on every relation, whatever its declared bounds `[Measured: M25]`
   `[Dev guide: cml-relationships]`.
10. **Leave `IsQuantityEditable` on, and `QuantityScaleMethod` blank, on the
    `ProductRelatedComponent` of every component a rule sizes.** With the flag off, no quote
    that sized the component could be ordered; a `Proportional` scale method refused
    answer-change amendments. See
    [Cardinality vs reading quantity](#cardinality-vs-reading-quantity).

## DO NOT

- **DO NOT** write `constraint(x[X].lineItemQuantity == 3)` to create or size components.
  Write `constraint(x[X] == 3)` `[Dev guide: cml-best-practice-access-quantity]`.
- **DO NOT** read `lineItemQuantity` or `ItemEndQuantity` at a parent or aggregate scope
  when the product can have several instances. Read it per instance; at an aggregate scope
  it can be unbound or ambiguous `[Dev guide: cml-best-practice-access-quantity]`.
- **DO NOT** write several `setdefault` rules that target the same `relation[Type]`. Only
  the last one evaluates reliably. Combine the conditions into one derived variable and
  one `setdefault` `[Dev guide: cml-best-practice-consolidate-defaults]` (*Consolidate Multiple Default
  Configurations*).
- **DO NOT** use `Warning` severity for a note that must not hold the rep up. `Warning`
  blocks the next step until the rep acts; `Info` doesn't
  `[Dev guide: cml-message-rule]`.
- **DO NOT** leave relation cardinality open (`relation x : X;`). Without bounds the
  engine tries quantities up to 9,999 `[Dev guide: cml-best-practice-cardinality]`
  `[Dev guide: cml-relationships]`.
- **DO NOT** declare a bound above 9,999 and expect it to hold. 9,999 is the default
  `maxRelationSize`, and it caps a bounded relation too: a cardinality constraint asking
  for more failed with the sizing rule's message, which reads like a rule rejection, not
  a limit `[Measured: M25]`. Raising the PCM `MaxQuantity` didn't lift it; a top-level
  `property maxRelationSize = <n>;` did `[Measured: M26]`.
- **DO NOT** put `ceil()` inside `constraint(...)`. There it returned its argument
  unchanged, and an `int` set equal to `ceil()` of a non-integer constant made the model
  fail to activate `[Measured: M4, M7]`. Round up with the bracket in
  [Rounding up](#rounding-up). The dev guide's own `ceil()` example,
  `constraint calculateCeil(requiredCrates == ceil(totalItems / itemsPerCrate));` with
  `int` operands, is written this way `[Dev guide: cml-core-concept-examples]`.
- **DO NOT** use `^` for powers inside a constraint. The math-functions page lists `^` as
  power and the Constraints page lists it as XOR
  `[Dev guide: cml-mathematical-functions-numerical-derivation]` `[Dev guide: cml-constraints]`.
  Used as a power inside a constraint, `p == 2 ^ 3` compiled to a false constraint and the
  model failed to activate `[Measured: M12]`. Multiply instead.

---

## Cardinality vs reading quantity

| You want to… | Write | Engine behaviour |
|---|---|---|
| Add or remove instances so the quantity matches | `relation[Type] == n` | Configures: adds or removes instances `[Dev guide: cml-best-practice-access-quantity]` |
| Read a line's quantity in a calculation | `int q = this.quantity;` in that type | Read-only, calculation rules only `[Dev guide: cml-using-proxy-variables-constraints]` |
| Validate a quantity already on the line | `lineItemQuantity` / `ItemEndQuantity`, per instance | Validates, doesn't configure `[Dev guide: cml-best-practice-access-quantity]` |
| Count the instances in a relation | `cardinality()` or `count(<condition>)` | `cardinality()` includes the quantity of every instance of that type `[Dev guide: cml-using-proxy-variables-constraints]` |

`relation[Type] == n` sets a **quantity**. The dev guide's `count()` example satisfies
`warranties[Warranty] == 2` by adding one warranty product with quantity 2, not two
products `[Dev guide: cml-relationship-variable-functions]`. The org did the same `[Measured: M14]`.
A line already on the quote can change that; see
[One line per component](#one-line-per-component-split--false).

**Check the component's PCM quantity settings.** With `IsQuantityEditable = false` on the
component's `ProductRelatedComponent`, a CML-set quantity drew a `bundlevalidation`
warning `[Measured: M16]`, and a hand edit of that line wrote an error log that blocked
the order `[Measured: M31]`. The hand edit isn't needed:

- **Leave `IsQuantityEditable` on.** With it off, a plain new-sale Place, with no hand edit,
  wrote one error-log row of severity Warning per sized line ("The Quantity of the line item
  containing product … can't be edited."), `configure` reported `solverStatus: "success"`, and
  `createOrdersFromQuote` refused the quote. With the flag on, the same answers placed with no
  rows and ordered `[Measured: 2026-11-16, 264, scratch, two orgs]`. A rule-owned component
  with the flag off can never be ordered. `@(split = false)` still refuses a hand edit with the
  flag on ([One line per component](#one-line-per-component-split--false)).
- **Leave `QuantityScaleMethod` blank.** A PRC inserted with `IsQuantityEditable = false`
  stored `QuantityScaleMethod = Proportional`; one inserted editable stayed blank. The
  default-added line took `AssociatedQuantScaleMethod = Proportional`, the asset relationship
  kept it (`AssetRelationship.RelatedAssetQtyScaleMethod`), and the next amendment that changed
  a sizing answer was refused by Place: `PROPORTIONAL_QUANTITY_MANUAL_UPDATE_NOT_ALLOWED`,
  "Cannot manually change the quantity of a proportional quantity line in amendment
  transactions." Clearing `AssociatedQuantScaleMethod` on the amendment quote's
  `QuoteLineRelationship` let that request through, but the next amendment copied
  `Proportional` back from the asset, so assets sold that way stay affected. Assets sold with a
  blank scale method amended with no workaround. Updating the PRC's scale method to blank was
  accepted `[Measured: 2026-11-16, 264, scratch, one org]`.

Read both fields back on the org before the first sale.

### `sum()` and `total()` aren't the same

`sum(attr)` multiplies each instance's value by its line quantity; `total(attr)` doesn't
`[Dev guide: cml-relationship-variable-functions]`. When you derive one quantity from
another component's per-unit attribute (hours per kiosk, say), choose deliberately.
Using `sum()` on an attribute that is already a line total multiplies it by the quantity a
second time.

---

## One line per component: `@(split = false)`

The `split` type annotation decides how the engine reaches a relation's quantity. Unset,
a relation can hold several instances of the type with different quantities; `false`
keeps one instance and adds quantity to it; `true` makes every instance quantity 1
`[Dev guide: cml-annotation-example-split]` `[Dev guide: cml-type-annotations]`.

| Case | Unset (default) | `@(split = false)` |
|---|---|---|
| A default component, added at 1 by Place with defaults on | Kept at 1; the solver added a line for the rest (1 + (n − 1) for a rule of n) `[Measured: M22]` | One line at the rule's quantity `[Measured: M23]` |
| A rep adds an optional add-on at quantity 1 | Kept; a second line for the rest `[Measured: M22]` | One line, raised to the rule's quantity `[Measured: M23]` |
| A hand edit of a sized line, down | Kept; a second line for the difference (n edited to m became m + (n − m)). No rule message; at most a `bundlevalidation` group-range warning (see below) `[Measured: M22]` | Rejected with the rule's message `[Measured: M23]`; its Error log row refused the order, with `IsQuantityEditable` on `[Measured: 2026-11-16, 264, scratch, two orgs]` |
| A hand edit of a sized line, up | Not measured | Rejected with the rule's message `[Measured: M23]` |
| A rep deletes a default line the rule sizes (Place `DELETE`) | Not measured | The delete succeeded, then the solver recreated the line at the rule's quantity as a new line: no message, no log row, and the quote ordered `[Measured: 2026-11-16, 264, scratch, two orgs]` |
| The configurator UI | A default component split into two instances (1 + the rest); non-default children stayed one instance `[Measured: M24]` | One line per component at the rule's quantity, defaults kept, no warning; a changed answer resized each line `[Measured: M24]` |

Where the PCM component groups had a quantity range, each split group drew a
`bundlevalidation` group-range warning `[Measured: M22]`; don't rely on it to detect a
split, assert the line count. "Rejected" means flagged, not undone: Place saved the edit (read back
for one downward edit) `[Measured: M23]`; read the message as in [Reading a result](#reading-a-result).
A rule-owned line can't be taken to 0 by hand: Place refuses quantity 0 (see
[Reading a result](#reading-a-result)), and a deleted line comes back. To test a rule that
forbids 0, use a hand edit to a non-zero value that breaks it.

When defaults are added, each default (or required, qualified) component goes in at its
configured component quantity, 1 when unset, not always 1. With `split` unset, that line
is fixed at its quantity, so a rule asking for more adds a separate line for the remainder.
With `split = false` the line's quantity is a variable the solver sets up to the relation's
maximum, so it reuses the line. With `split = true` each unit is its own line
`[Platform behaviour, traced]`. Group ranges count lines, so a split product counts once per
line `[Platform behaviour, traced]`.

Put the annotation on each leaf type that is a sized component (in the worked example,
every type but the abstract `Finish`). Leave it off a type whose lines must carry
different attribute values: `split = false` allows only one instance
`[Dev guide: cml-annotation-example-split]`. Each root
solves separately `[Platform behaviour, traced in part]`; in a group ramp a single-line type got one line per
component in each segment `[Measured: M43]`. The types a virtual `Quote` container holds are a different
case: see [Checks across top-level lines](#checks-across-top-level-lines-a-virtual-quote-container).

### A top-level line type that needed `@(split = true)`

Quick Rule 8 is for a component a rule sizes. The generator in `RLM_MFG_GeneratorSet` is a different case: no
rule sets its quantity, it is held by the virtual `System` container (see
[Checks across top-level lines](#checks-across-top-level-lines-a-virtual-quote-container)), its lines differ by
`Voltage`, and the switchgear's breaker bays (`SwitchgearBay`, which carries `@(split = true)`) are counted one
for one against the generators. Which of these traits makes `split = true` necessary was not isolated. Measured
with configuration rules and Constraint Instance Quantity on, each quote read back after Place, for every cell of
the `GeneratorSet` column `[Measured: 2026-12-26, 264, scratch, one org]`:

| `split` on the type | A component a rule sizes | `GeneratorSet` |
|---|---|---|
| Unset | A second line for the remainder `[Measured: M22]` | Two lines of quantity 1 solved; one line of quantity 2 was refused at Place and no line was saved |
| `false` | One line at the rule's quantity `[Measured: M23]` | Worse than unset: quantity 2 was still refused, and two lines of quantity 1 had no solution ("You can't add more than one of the same … product", as for container-held types in M41) |
| `true` | Each unit is its own line `[Platform behaviour, traced]` | A line of quantity 2, 3 or 8 placed as one line per generator, with one breaker bay per generator on the switchgear |

**Reading the refusal.** At Place it reads "Something went wrong while validating the configured bundle. : Cannot
have a fractional quantity", and it names no type. On this model the cause was the missing `@(split = true)` on
`GeneratorSet` `[Measured: 2026-12-26, 264, scratch, one org]`. If a top-level type refuses a line above quantity 1 with that message, try `split = true` on it, then
place lines of quantity 1, 2 and 3 and read the saved lines back.

**On an amendment, add a line; do not raise the owned one.** On the same model with `split = true`, raising the
quantity of an owned line on an amendment was refused at `configure` with "Something went wrong while running
configuration rules.Child already has a parent." (`PARENT_EXIST`). Without the annotation the raise solved, but a
line of quantity 2 was refused, so none of the three annotations tried (unset, `false`, `true`) allowed both a
line of quantity 2 and that raise. A second line on the amendment solved `[Measured: 2026-12-26, 264, scratch, one org]`.
More on that model: [measured-cml-behavior.md](measured-cml-behavior.md#owned-assets-and-numbering).

---

## Raising the 9,999 cap: `maxRelationSize`

`maxRelationSize` is the largest cardinality of any single relation in the model. Its
default is 9,999 and its maximum 1,073,741,823 (the dev guide says 1073741824) `[Platform behaviour, traced]` `[Dev guide: cml-relationships]`. It is a clamp on every relation's upper bound, and on the quantity of a line in a single-line type. It is a model-level `property`, written
before the types `[Dev guide: cml-relationships]` (*Set Maximum Relationship Size*):

```
property maxRelationSize = 20000;

type LineItem;
type Root : LineItem {
    int hours = [0..20000];
    relation services : ServiceHours[0..20000];
    constraint(services[ServiceHours] == hours, "Service hours: expected {}.", hours);
}
@(split = false)
type ServiceHours : LineItem;
```

Set it to the largest upper bound you declare, not higher. The dev guide warns that an
overly high limit lets the engine backtrack through the whole range on a conflict
`[Dev guide: cml-relationships]`. The cap applies to relations only: a CML-only `int` of
more than 9,999 solved without it `[Measured: M25]`. Test the answer that produces the
largest quantity; nothing below the cap shows the problem.

---

## Deriving quantities from attribute values

The answers (seats, areas) are attributes on the bundle's root product. A
PCM attribute imported into CML takes the attribute's developer name as its variable name
`[Dev guide: cml-best-practice-attribute-name]`.

| Pattern | CML | Source |
|---|---|---|
| One per answer unit | `constraint(badges[Badge] == seats, "One badge per seat: expected {}.", seats);` | `[Dev guide: cml-logical-constraints]` (message with `{}` arguments) |
| Per N, rounded up | `constraint(kioskQty * 25 >= 2 * seats && (kioskQty - 1) * 25 < 2 * seats, "<message>");` | See [Rounding up](#rounding-up) |
| Zero unless a choice is made | `constraint(mounting != "Floor" -> standQty == 0, "<message>");` | `[Dev guide: cml-logical-constraints]` |
| One per answer unit, only if the rep adds it | `relation banners : BannerKit[0..200];` with `constraint(banners[BannerKit] > 0 -> banners[BannerKit] == seats, "<message>");` | `[Dev guide: cml-annotation-example-sequence]` (Examples 4 and 5). See the note below the table |
| Equal to another component's quantity | `constraint(stands[FloorStand] == kiosks[Kiosk], "<message>");` | `[Dev guide: cml-best-practice-access-quantity]`. When both follow one answer, derive both from one variable instead of equating component quantities, as the worked example does (`standQty` from `kioskQty`; see [Chained derivations](#chained-derivations)) |
| A default the rep can change | `setdefault(<condition>, rel[Type] == defaultQty, "<message>");` | `[Dev guide: cml-setdefault-rule]` `[Dev guide: cml-cml-best-practices]` |

The "only if the rep adds it" row takes the dev guide's form
`constraint(alternators[Alternator] > 0 -> alternators[Alternator] == alternatorsQty, ...)`
`[Dev guide: cml-annotation-example-sequence]`; the `mouse` example has the same form
`[Dev guide: cml-best-practice-sequence-configurable]`. Those relations have a lower bound
of 1; the row's bound of 0 lets the add-on be absent. The implication holds at 0 and at
`seats`, so the rule alone doesn't require the add-on. What happens when a rep adds it
depends on `split`; see [One line per component](#one-line-per-component-split--false).

`constraint()` makes the quantity a rule; `setdefault()` makes it a default. The Logical
Constraints page says the engine never overrides a value the user selected, except through
`exclude`, so a user value that breaks a `constraint` produces an error, not a correction
`[Dev guide: cml-logical-constraints]`. On the org, that depends on `split`; see
[One line per component](#one-line-per-component-split--false). Two other pages qualify that: the solver doesn't
override user input "unless no other solution exists" `[Dev guide: cml-cml-best-practices]`
(*Sequence and Configurable*), and the engine changes a variable annotated `Peelable` true,
when that finds a valid configuration, rather than reporting an error; the default is
false `[Dev guide: cml-variable-annotations]`.

`setdefault` tries to satisfy its expression only when part of its condition changes or
the parent is new; otherwise it only evaluates `[Dev guide: cml-setdefault-rule]`. The
dev guide calls such defaults "dynamic, overridable" `[Dev guide: cml-cml-best-practices]`.

---

## Rounding up

Use an integer bracket inside a constraint. It pins the one integer `q` with
`N*(q-1) < x <= N*q`, the ceiling of `x / N` for `x >= 0`:

| Need | Constraint | Measured |
|---|---|---|
| `x / N`, rounded up | `constraint(q * N >= x && (q - 1) * N < x, "<message>");` | `x` = 27, `N` = 10 → 3 `[Measured: M9]` (inputs illustrative; the run used other values with the same rounding behaviour) |
| `p` percent of `x`, rounded up | `constraint(q * 100 >= p * x && (q - 1) * 100 < p * x, "<message>");` | `x` = 630, `p` = 8 → 51 `[Measured: M10]` (inputs illustrative; the run used other values with the same rounding behaviour) |

Give `q` an explicit domain and drive the cardinality from it (Quick Rule 3). The bracket
keeps the calculation inside a constraint, as the dev guide asks
`[Dev guide: cml-best-practice-calculations]`. An inline `int q = ceil(x / N);` also
rounded up `[Measured: M5]`, but its variable can't have an explicit domain, which the dev
guide warns against `[Dev guide: cml-core-concept-examples]` (*Key Considerations for
Calculations and Aggregations*). For `ceil()` inside a constraint, see [DO NOT](#do-not).

---

## Chained derivations

When one quantity depends on others (training hours as a share of setup
hours), compute in stages:

1. Each base quantity in its own `int` variable with an explicit domain, set by its own
   `constraint` `[Dev guide: cml-core-concept-examples]` (*Key Considerations for
   Calculations and Aggregations*).
2. The dependent quantity from those **variables**, not from the relations' cardinalities
   or aggregates. When preferences act on the same relation, staging its aggregates in
   local variables reduces solver oscillation
   `[Dev guide: cml-best-practice-relation-aggregates]`. This file applies the same staging
   to constraint chains.
3. Every cardinality from its variable, last.

Where a quantity must depend on an aggregate of its own relation, the dev guide breaks the
loop with a read-calculate-write chain ordered by `@(sequence = n)` on constraints, lower
first `[Dev guide: cml-business-centric-cml-examples]` (*Resolving Circular
Dependencies*). This file avoids such loops instead (Validation check 4).

Size domains from the answer domains. With `areas = [0..10]` and `kioskQty = [1..16]`, `2 * kioskQty + areas + 6`
runs from 8 to 48, so `[8..48]` is the domain, not `[0..99999]`. A smaller domain gives the
engine fewer values to test `[Dev guide: cml-cml-best-practices]` (*Variable Domains*).

The dev guide says to calculate inside constraints, not with inline expressions, for
performance `[Dev guide: cml-best-practice-calculations]` and so that derived domains
initialize `[Dev guide: cml-core-concept-examples]` (*Key Considerations for Calculations
and Aggregations*), though some of its own examples are inline
`[Dev guide: cml-cml-best-practices]` (*Dependent Logic*). Inline and in-constraint
arithmetic don't evaluate the same way; compare the inline and in-constraint rows of
[Measured on 264](#measured-on-264).

---

## Scope: read quantity per instance

- `this.quantity` is the quantity of the instance it appears in. Use it only in a
  calculation rule `[Dev guide: cml-using-proxy-variables-constraints]`.
- `cardinality()` is the size of the relation, across instances
  `[Dev guide: cml-using-proxy-variables-constraints]`.
- Size the bundle from the **answers** on the root, not from quantities read back off
  child lines. Reading `lineItemQuantity` at the bundle scope when a child has several
  instances can be unbound or ambiguous `[Dev guide: cml-best-practice-access-quantity]`.
- A component inside a product component group (Group Type) is reached through the group
  variable, `group.relation[Type]` `[Dev guide: cml-group-type]`. The dev guide disagrees
  about `parent()` there: the Group Type page reaches the root with `parent(attribute, 1)`
  `[Dev guide: cml-group-type]`; the best-practices page says `parent` isn't supported with
  Group Type `[Dev guide: cml-cml-best-practices]`. Sizing from the root through the group
  variable doesn't need `parent()`.
- `parent(<attr>)` with no level looks at the owners of the component's parent ports and
  takes the first that has the attribute; otherwise it walks up the ancestors and takes the
  nearest one that has it. `parent(<attr>, n)` goes exactly n levels (nothing if the chain
  is shorter), and `parent(<attr>, Type)` the nearest ancestor of that type. Add a level or a
  type when the attribute name exists at more than one level. If group types are modelled
  as components, a group is a parent step, and the attribute resolves at that level only if
  the group type declares it; otherwise the walk continues to the bundle. Group nesting in
  the shipped CML is not established, and the dev guide pages above disagree about `parent()`
  with Group Type, so this part is partial `[Platform behaviour, traced in part]`.
- **Copying a root answer down to the children.** When the components sit in PCM product
  component groups and the model declares no group types, `parent(<attr>)` with no level
  reached the root `[Measured: M27]`:

  ```
  type Root : LineItem {
      string hall = ["North", "South"];
      relation badges : Badge[0..200];
  }
  @(split = false)
  type Badge : LineItem {
      string hall = parent(hall);
  }
  ```

  The child product must carry the same attribute (the same attribute definition, so the
  same CML name), for example through a second classification. Only the root's answer was
  sent; the engine wrote it to each child's attribute record, so a price-impacting child
  attribute could price from it, and editing the root's answer re-derived the children.
  With no parent in the model to read, nothing was copied: under a bundle root that isn't
  a type in the model, the children kept their attribute default; a child placed alone got
  no attribute record. Both solved with no message `[Measured: M28]`. A top-level line that a
  virtual `Quote` container relation holds (with `sourceContextNode`, see
  [Checks across top-level lines](#checks-across-top-level-lines-a-virtual-quote-container))
  did receive the bundle root's answer through `parent()`; a quote with no bundle kept the
  default `[Measured: M42]`. In a build with a regional price-impacting attribute, such a held
  top-level support line took the root's answer, and its own net unit price took the regional
  adjustment in each of two regions and matched its expected value `[Measured: M44]`. Check it at
  the catalog gate.

---

## Exclusions

### Exactly one of a choice group

| Tool | Behaviour | Source |
|---|---|---|
| Relation cardinality `[1..1]` over a base type with subtypes | Bounds the relation; a subtype is then picked with `rel[Subtype] == 1` | `[Dev guide: cml-relationships]` (*skipTypeGeneration* example) |
| A sum of subtype cardinalities | `constraint(finishes[MatteFinish] + finishes[GlossFinish] + finishes[SatinFinish] == 1, "<message>");`, which carries a message a test can assert | `[Dev guide: cml-core-concept-examples]` (the dev guide's example adds two cardinalities) |
| Group Type `@(minInstanceQty=1, maxInstanceQty=1)` | Limits **unique instances** chosen from the group. The chosen component can still have a high quantity. The solver counts lines: a line of quantity N counts 1 for a `split = false` type and N for `split = true` | `[Dev guide: cml-group-type]` `[Platform behaviour, traced]` |

Tie the choice to an answer with one implication per subtype, as in the dev guide's
warranty example, each with its own message (here with this file's finish example):
`constraint(finish != "Gloss" -> finishes[GlossFinish] == 0, "<message>");`
`[Dev guide: cml-logical-constraints]`.

This picks one option for the whole bundle. It can't express a mixed split, with some seats
on one option and the rest on another. The dev guide has no such example; one route was run
end to end, below. The others are [open item 13](#open-items).

### A mixed split per seat: an answer per option

Add one answer on the root for the seats on the second option (default 0), derive the first
option as the rest, and size each option from its derived `int`. Every seat then has exactly
one option, and moving some seats is an answer change:

```
type Booth : LineItem {
    int seats = [1..200];
    int counterSeats = [0..200];
    int floorQty = [0..200];
    int counterQty = [0..200];
    relation floorMounts : FloorMount[0..200];
    relation counterMounts : CounterMount[0..200];
    constraint(counterSeats <= seats, "Counter seats can't be more than seats.");
    constraint(floorQty == seats - counterSeats, "Every seat needs exactly one mount.");
    constraint(counterQty == counterSeats, "Every seat needs exactly one mount.");
    constraint(floorMounts[FloorMount] == floorQty, "Floor mounts: one per seat without a counter mount.");
    constraint(counterMounts[CounterMount] == counterQty, "Counter mounts: one per counter seat.");
}
@(split = false)
type FloorMount : LineItem;
@(split = false)
type CounterMount : LineItem;
```

Raise the maximum of the PCM component group that holds both options to 2, and set the PCM
quantity fields as in [Cardinality vs reading quantity](#cardinality-vs-reading-quantity).
Measured with a model of this shape `[Measured: 2026-11-16, 264, scratch, one org; names and values illustrative]`:

- A new sale with the split answer at 0 sized the first option (a default component) to every
  seat, with no line for the second. Solver success, no log row; it ordered and activated.
- A root amendment at `quantityChange` 0 that moved 10 of 45 seats changed the first option
  by −10 (Amend) and added the second at +10 as a new component line. The order activated it
  as a new asset under the same root. Every other answer held, and the root's latest
  `AssetActionSource` node status kept both answers at `cfgStatus` User.
- An add-on whose rule needs every seat on the first option (`addOn > 0 -> counterSeats == 0`),
  carried from the asset, refused the same change: Place saved the answer, no line moved, an
  Error log row and `configure` carried the rule's message, and the order was refused.

With the split answer equal to `seats`, the quote held no line for the first option
`[Measured: 2026-11-16, 264, scratch, one org]`. Not run: this route in the configurator UI.

### Exactly one option when each option is sized per seat

The first two rows of the choice-group table above count quantity, not distinct
components. `rel[Type]` and `cardinality()` include the quantity of every instance
`[Dev guide: cml-using-proxy-variables-constraints]`, and a relation's bounds are a
quantity range `[Dev guide: cml-relationships]`. M14 set a cardinality of 3 as one line of
quantity 3 `[Measured: M14]`. So with each option at `seats`, the sum `== 1` and a `[1..1]`
bound can't hold once `seats` is above 1; that failure itself wasn't run.

| Tool | What the dev guide says it counts | Source |
|---|---|---|
| `rel.count(<condition>)` | "the number of component instances" that match the condition. Another page says that when the condition covers every instance it returns the same value as `cardinality()`. Lines or quantity: [open item 14](#open-items) | `[Dev guide: cml-relationship-variable-functions]` `[Dev guide: cml-using-proxy-variables-constraints]` |
| Group Type `@(minInstanceQty=1, maxInstanceQty=1)` | Unique instances chosen from the group; the chosen component can still have a high quantity. The annotation reference calls it the maximum cardinality for a component in a group. The solver sums the relations' instance counts, so a line of quantity N counts 1 for `split = false` and N for `split = true`; a conflict reads "Group Cardinality must be greater than or equal to X and less than or equal to Y". The solver refuses only when the CML group declares the bounds; bundle validation is a separate check that also counts lines and reports a group minimum it can't meet ([open item 14](#open-items)) | `[Dev guide: cml-group-type]` `[Dev guide: cml-type-annotations]` `[Platform behaviour, traced]` |

**When an answer picks the option,** nothing needs counting. Size the chosen option from the
answer, zero the other, and drop the sum:

```
relation mounts : Mount[1..200];
constraint(mounting == "Floor" -> mounts[FloorMount] == seats, "<message>");
constraint(mounting == "Counter" -> mounts[CounterMount] == seats, "<message>");
constraint(mounting != "Floor" -> mounts[FloorMount] == 0, "<message>");
constraint(mounting != "Counter" -> mounts[CounterMount] == 0, "<message>");
```

`mounting` holds one value, so one mount type carries `seats` and the other 0. The dev guide
sets a subtype's cardinality behind an implication
(`DutyRating == ... -> engine[PrimePowerEngine] == 1`) `[Dev guide: cml-relationships]`;
here the right side is `seats`, as in the "One per answer unit" row of
[Deriving quantities](#deriving-quantities-from-attribute-values). The sketch itself was not run. Implications
of a related kind were (an answer picks one of two options): a line of the option the answer didn't pick was
rejected with the rule's message, found in the configurator error log while a later `configure` reported success
`[Measured: M45]`. Sizing the picked option from the answer in the same pair was not measured.

**When the rep picks the option by adding it,** with no answer behind it, neither row of the
table settles it: `count()`'s unit is unclear, and Group Type needs the options in a product
component group, while the Relationships page says not to include product component groups
when importing product relationships from PCM `[Dev guide: cml-relationships]`. This case
is [open item 14](#open-items).

### Zero for a component a choice excludes

| Rule | When to use it | Source |
|---|---|---|
| `constraint(choice != "X" -> rel[Type] == 0, "<message>");` | The quantity is already rule-owned. A conflicting user value raises the message | `[Dev guide: cml-logical-constraints]` |
| `exclude(<condition>, rel[Type], "<message>");` | A rep may add the item by hand and you want it removed. `exclude` overrides user input; the type must be a leaf | `[Dev guide: cml-exclude-rule]` |

Pick one per relation; using both is an [open item](#open-items).

**An optional line the caller did not fix is only a candidate.** A line is a real,
fixed component the rules must hold once its status is user-set or changed, or when it comes
from an owned asset or a read-only relation. Any other optional line (a default, a
rule-derived one, one re-sent as new; a rep's add in the request that makes it arrives as
new, see below) is a
candidate the solver builds only if a rule or cardinality needs it. A `require` treats a violated condition as satisfied, so when
its condition fails, the solver can satisfy it with the add-on absent: the line vanishes and
the result is a success with no message. A fixed line, or a relation whose minimum is above
0, is refused with the rule's message instead. To make a rule refuse rather than remove,
raise the relation's minimum or state the rule on the answer too
`[Platform behaviour, traced]`. This is a mechanism consistent with the silent removal seen on
amendments, where the answer form of a rule removed an optional line and the line form named
a different rule; which status Place gives those amendment lines is not traced. That the
line form's message comes from another rule is an inference; why the line form lacks its own
message is not established `[Platform behaviour, traced]`.

**A default add-on is removed; a rep's add-on is refused.** Measured with an optional,
default add-on and the rule `addOn > 0 -> answer == 0`, with its own message
`[Measured: 2026-11-16, 264, scratch, two orgs]`:

| The add-on came from | The answer broke the rule | Result |
|---|---|---|
| The defaults (`addDefaultConfiguration`) | On the new sale, or by a later answer change | Add-on line removed. No message, no log row; the quote ordered |
| The rep, sent in the same Place as the root | On the new sale | Refused: the rule's message in `configure` and an Error log row; the order refused. While in conflict, every sized line stayed at its PCM quantity (1) |
| The rep, then a later answer change | By the change | Refused the same way; no line moved |
| An owned asset, on a root amendment | By the amendment's answer change | Refused the same way; nothing removed `[Measured: 2026-11-16, 264, scratch, one org]` |

The second row doesn't fit the trace above, under which a rep's add in the request that makes
it arrives as new and is a candidate; this file follows the org.

To make the removal visible without blocking, add an `Info` message on the answer side, such as
`message(answer > 0, "<add-on> isn't available when <condition>.", "Info");`. The removal then
showed the note in `configure`, with no log row, and the quote ordered. When the rule refused a
rep's add-on, `configure` listed only the Error, not the note
`[Measured: 2026-11-16, 264, scratch, two orgs]`. To refuse instead, make the add-on
non-default, so it is on the quote only when a rep added it `[inferred]`.

`exclude` differs: with a fixed or existing instance when its condition holds, it fails with
its own message rather than removing the line. It removes a line silently only when the
condition is decided true during propagation, before the rule is solved, so that depends on
order `[Platform behaviour, traced]`.

**A choice that switches rules on and off is fixed or free depending on how its stored
answer reaches the solve.** With `mode == "A" -> rel[T] == n` and `mode == "B" -> rel[T] == 0` on several
relations, the solver can explain a conflict in an A configuration with a B rule: one
B rule zeroing every relation, with a message of its own, was reported for breaches of
two unrelated sizing rules while the stored answer was A `[Measured: M40]`.

Whether the solver may change a stored answer depends on its node status, which only a
context that tracks node status (the node-status tag in the context definition, with the
constraints permission) carries. On such a context a rep-entered answer is fixed once its status is user-set or changed:
a rep update arrives as changed, and a rep add in the same request arrives as new. A new
line is a candidate line in the solver `[Platform behaviour, traced]`; how a new line's
attributes are treated is not traced. That sits oddly with the refusal of a hand-added
line in the mode B case below (M40): consistent only if the line was fixed another way, which
isn't established. A new line becomes user-set once the engine has run after it. The solver
re-derives an answer when the context has no node-status tag, when the value came from a
default or from a value the model computed (an engine value), or when the line is re-sent as
a fresh add `[Platform behaviour, traced]`. One measurement differs: on an amendment order, answers marked `Default`
or `Engine` held through a quantity edit and an answer edit
([measured-cml-behavior.md](measured-cml-behavior.md#saved-answers-and-node-status)). This repo's context plan has the tag
(`RLM_ConstraintEngineNodeStatus__c`). Which of those cases M40 and M41 measured is not
established; the measured message and argument facts below hold regardless.

On a conflict the reported message is the first rule that failed, kept for the whole
solve. When the failing rule has no message of its own, the messages of related failed
rules are joined, so a flipped branch can surface as the other branch's rule. A message
argument prints its value only if every argument is already set at that moment; if any is
not, the text keeps a raw `{}`. A value that does not match the current rule may come from an
earlier attempt in the same request; cause not established
`[Platform behaviour, traced]`. So:

- **Give each relation its own pair of branch rules, both carrying that relation's message**
  (an exception to [Quick Rule 6](#quick-rules)). That named the right rule
  `[Measured: M40]`.
- **Take message arguments only from ints the other answers fix,** never from an int set
  per branch. Those printed the rejected line's own quantity, or a raw `{}` `[Measured: M40]`.

The cost: in mode B, a line the rep adds by hand is refused with the relation's normal
message, which states the quantity mode A would set, not 0 `[Measured: M40]`. Measured with
`constraint(...)` branches, not `exclude`.

---

## Checks across top-level lines: a virtual `Quote` container

A rule that spans lines with no parent in common (an extension kit sold as its own line beside the
bundle, say) goes on a virtual container that holds each of them as a relation
`[Dev guide: cml-best-practice-virtual-quote-root]`. The shipped QuantumBit bundle model has
one `[Repo: datasets/constraints/qb/QuantumBitBundle/blobs/ESDV_QuantumBitBundle_V1.ffxblob]`.
Container relations have no `ProductRelatedComponent`, so no `Port` association
([SKILL.md → Ports are per bundle relation](../SKILL.md#ports-are-per-bundle-relation-not-per-type)).

```
@(virtual = "true")
type Quote {
    @(sourceContextNode = "SalesTransaction.SalesTransactionItem")
    relation kit : BoothKit[0..1] {
        kitSeats = total(seats);
    }
    @(sourceContextNode = "SalesTransaction.SalesTransactionItem")
    relation extension : ExtensionKit[0..200];

    int qSeats = [0..200];
    constraint(qSeats == kit.kitSeats);

    message(qSeats > 0 && extension[ExtensionKit] > qSeats,
            "At most one extension kit per seat.", "Error");
}
```

- **Give every container relation
  `@(sourceContextNode = "SalesTransaction.SalesTransactionItem")`.** The annotation names
  the context path of a virtual container's instances
  `[Dev guide: cml-relationship-annotations]`; the dev guide's virtual-root example omits
  it. Without it no line attached to the container: Place and `configure` succeeded, the
  container's own rules ran, and every rule on the line types silently stopped
  `[Measured: M34]`. A container relation accepts only a line whose source matches its
  `sourceContextNode`, and whose type is the relation's type or a subtype; a line with no
  matching relation passes through untouched, outside the container
  `[Platform behaviour, traced]`.
- **Lines the container attaches are real components of the solve.** They are written back
  to the quote, including lines the solver created, which is why a constraint on a container
  relation can resize a line or add one `[Platform behaviour, traced]`.
- **The container is handed the whole transaction.** The configurator receives every line
  of the quote, across all ramp segments and groups, as one set; nothing partitions it per
  group before the model runs. A relation on the container therefore counts lines across
  segments. No scoping by group was found other than a `groupBy` container; how the engine
  handles a container in a group ramp isn't determined `[Platform behaviour, traced in part]`.
- **Check across lines with `message(..., "Error")`, not constraints.** Constraints on a
  container relation to top-level lines didn't refuse a rep's lines: the solver rewrote
  them and added instances, once a second bundle root, to satisfy the rule. An `Error`
  message refused without moving anything: an error log row with its text, as in
  [Reading a result](#reading-a-result) `[Measured: M35]`. Bound the bundle relation
  `[0..1]`, unless the quote can be a group ramp (next point).
- **In a group ramp, the container sees every segment's lines at once:** a bundle root and
  its top-level lines in each segment. With the bundle relation `[0..1]` and
  `@(split = false)` on the types of the top-level lines, the ramp was refused with
  "You can't add more than one of the same '<product>' product to the '<type>' product
  class" and the configurator couldn't save `[Measured: M41]`. Widen the bundle relation to
  the most segments a ramp can have, widen the line relations and the ints that hold
  their summed totals (`qSeats` in the example) to their total across segments, and leave
  `split = false` off the types the container holds. Write each check as a comparison of
  totals across segments `[Measured: M41]`; `total()` and the cardinalities in the example
  above already sum every instance. Read from the solver's cardinality
  check, not run: a single-line type (`split = false`) is capped at one instance per
  relation, and a container over all segments shares one relation. A one-instance type on a
  container shared across segments should fail the solver's one-instance check (its text is
  "Can't have more than one instance of <type>") `[Platform behaviour, traced in part]`. Whether
  that check produced the measured refusal, whose text differs, isn't established. Don't put
  a one-instance type in a quote-level container shared across ramp segments; size it per
  bundle instead. What Place does with a cloned segment line (status, quantity) isn't
  traced. Which of the
  two settings alone refuses the ramp wasn't isolated. For the ramp itself, see the [ramped-quotes skill](../../ramped-quotes/SKILL.md) and
  [SKILL.md → Ramp groups and segments](../SKILL.md#ramp-groups-and-segments).
- **Don't add `closeRelation = true` to a relation the container aggregates.** With it,
  `total()` and `max()` on that relation failed with "There's a goal execution error in
  your CML code" instead of the rule's message `[Measured: M36]`. `closeRelation` pins the
  relation's count to the components that already exist (plus any the solver is still to
  instantiate), so the solver can't search a larger count `[Platform behaviour, traced]`.
  Why that produces the goal error with `total()` or `max()` is not established.
- **Read a bundle's child quantity through the relation path** (`kit.addOns[AddOn]`)
  rather than staging it in an `int` on the bundle set equal to the cardinality. In one
  model, that `int` changed how the solver met an add-on rule: it dropped a default
  add-on instead of raising it. Seen twice in that model only `[Measured: M37]`. A default
  add-on is a try-first preference the solver may drop: it tries to add the default and
  falls back to no line if anything after it fails, and it accepts the first consistent
  solution. Values are tried low first, so an `int` tied to the relation count can settle low
  and leave the default dropped `[Platform behaviour, traced]`. Why the `int` binding flipped
  the outcome from raised to dropped in that model is not established. To keep a count,
  state it: a relation minimum, or a required line.
- A quote that holds the extension lines but not the bundle (an amendment of the extension
  assets alone, say) has nothing in `kit`, so this check doesn't compare the extension kits
  with `seats` there.
- `validate_cml` warns "Missing port association" for each container relation and
  "Missing type association" for the container type `[Repo: tasks/rlm_cml.py]`
  `[Measured: M37]`. Those warnings are expected.

---

## Answers on an amendment

An amendment that changed a root answer re-derived the children: the amendment lines
carried the quantity changes `[Measured: M38]`. What it keeps of the other answers depends
on the engine's node status, which records which answers the rep set (per answer,
`cfgStatus` `User`, `Default` or `Engine`); the values themselves come from the line
attributes `[Measured: M39]`. The Constraint Rules Engine setup copies the node status
from the source asset's latest asset action source onto new quote or order lines
`[Help: ind.product_configurator_set_up_constraint_engine_prerequisites]`; this repo ships
both triggers and the node-status fields, and takes the newest status that lists attributes
`[Repo: unpackaged/post_constraints/classes/RLM_ConstraintNodeStatusHandler.cls]`.

Measured on 264 `[Measured: M39]`:

- Activation filled `AssetActionSource` node status only when the context definition had
  an order → asset rule: `AssetActionSource` node status from `SalesTransactionItem` node
  status, in `AssetToSalesTransactionMapping`. Help's Constraint Rules Engine
  context-definition article lists only the asset → transaction rule
  `[Help: ind.product_configurator_set_up_constraint_engine_context_definitions]`. This
  repo's plan adds the order → asset rule
  `[Repo: datasets/context_plans/ConstraintEngineNodeStatus]`.
- Even with that rule, rows made from an order item detail stayed blank. An answer change
  activates as a cancel-and-reprice pair whose rows reference order item details, so the
  next amendment started blank again. Traced: activation writes one row per order item, or
  one per order item detail when the item has details; a detail-sourced row takes mapped
  custom-field values only from the detail, a line-sourced row only from the line. A mapping
  from the line alone therefore fills line-sourced rows and leaves detail-sourced ones blank,
  and the platform doesn't copy node status between them; this holds for any mapped
  custom field. An answer-change amendment takes the cancel-and-reprice path, which writes
  those detail lines `[Platform behaviour, traced]`.
- With a blank node status, an amendment that edited one answer reset every answer it
  didn't change to its CML default, and re-derived the children from those defaults.
  Sending an unchanged value didn't help: Place drops it. An
  amendment that changed only a line quantity, with no answer in the request, was
  unaffected; which line isn't recorded. A quantity edit on the configured line itself did reset its answers
  ([measured-cml-behavior.md](measured-cml-behavior.md#saved-answers-and-node-status)).

So, before amending a CML bundle's answers:

1. **Check** that one of the root's `AssetActionSource` rows carries a node status that lists its
   attributes (`RLM_ConstraintEngineNodeStatus__c` in this repo). This repo's handler finds it on any row; a trigger that
   reads only the latest action, as Help's does, needs it there. It's a long-text field: read it,
   since SOQL can't filter on it. Check again after each activation in a multi-step
   replay.
2. **If none does,** backfill it from the order item's value before amending
   `[Measured: M39]`. An org with the manufacturing licenses may refuse the write: [check first](../../asset-lifecycle-changes/references/amendments-and-attributes.md#rule-2-read-attributes-as-well-as-prices). Re-sending the unchanged answers doesn't work around it. Without the `OrderItem` trigger, the order
   item of an amendment with order output can be blank too: [what to do then](../../asset-lifecycle-changes/references/amendments-and-attributes.md#order-output-and-saved-answers).

This repo ships the fix: the order → asset context rule above, plus a before-insert trigger
on `AssetActionSource` that fills a blank row from its order item, directly or through the
detail `[Repo: unpackaged/post_constraints/triggers/RLM_AssetActionSourceTrigger.trigger]`.
With both, answers held through two answer-change amendments in a row on a fresh build
`[Measured: 2026-11-11, 264, fresh ent-sb0 scratch org]`. An org built before the fix, and
assets activated before it was deployed, still have blank rows: the trigger acts only on new
rows, so check and backfill there, where the org allows it.
On another build with the repo's node-status tracking (rule and trigger) deployed, every
one of the root's `AssetActionSource` rows carried node status after each of seven activations (a new sale, four amendments, a renewal, then a fifth
amendment; three of the amendments on the root, two of those changing an answer), and unchanged answers held
`[Measured: 2026-11-12, 264, scratch]` (one org). The run didn't split line-sourced from
detail-sourced rows, though the cancel-and-reprice activations wrote detail rows. With the
trigger in place, it can't show whether the rule alone fills line-sourced rows. An earlier run saw line-sourced rows filled by the rule alone `[Measured: M39]`. One other
org saw the field blank on every row, new-sale rows included. It was built before the
order → asset rule shipped, so it probably lacked the rule, which would match M39's
without-the-rule result. Its context definition wasn't checked for the rule, so the cause is
inferred and still open (see asset-lifecycle-changes Quick Rule 2).

---

## Warnings that don't block

| Severity | Runtime behaviour | Source |
|---|---|---|
| `Info` (the default) | Gray banner; no action needed to continue | `[Dev guide: cml-message-rule]` |
| `Warning` | Yellow banner; the rep can continue the current task but is blocked from the next step until they act | `[Dev guide: cml-message-rule]` |
| `Error` | Red banner; blocks the task, **except** in the Transaction Line Editor, where the rep can still save | `[Dev guide: cml-message-rule]` |

A review note for a combination that is allowed but unusual is an `Info` message:

```
message(kioskQty > 12,
        "Review: {} kiosks for this booth. Consider splitting the order.",
        kioskQty, "Info");
```

Syntax: `message(condition, string, arg, …, severity)`
`[Dev guide: cml-message-rule]`. A `preference(...)` that can't be met also reports at
`Info` severity `[Dev guide: cml-preference-rule]`, but a preference also moves the
solver; a `message` only reports.

`"warning"` and `"Warning"` both came back as `warning`, and a headless `configure`
response reports the severity per line in `messages` `[Measured: M18, M19]`.

---

## Testing it headlessly

Run the parent skill's headless `configure` check
([Validation check 7](../SKILL.md#validation-checks)) once per answer set, with a Place step
in front of it (step 1 below).

1. **Place with configuration rules on:** `configurationMethod: Force` with
   `configurationOptions.executeConfigurationRules: true` (both in `configurationPref`). `configurationMethod` defaults to `Skip`
   `[Dev guide: connect-requests-configurator-preference-input]`, and
   `executeConfigurationRules: true` alone runs nothing at Place
   `[Repo: skills/constraint-models/references/ramp-groups.md]`. With rules off, `configure`
   returned `success` for an invalid combination `[Measured: M21]`. `Force` and `System`
   both run the rules and let Place save the result with errors; `Skip` runs none, so
   nothing is logged; a quote-placement request that omits the choice is `Skip`. A quote-placement request with a "run and
   block errors" choice refuses the save instead `[Platform behaviour, traced]`.
2. **Send each answer so it binds, then check that it did.** In a Place graph, a
   `QuoteLineItemAttribute` with `AttributeDefinitionId` and `AttributeValue` (plus
   `AttributePicklistValueId` for a picklist) bound to the CML variable named by the
   definition's developer name, with no `AttributeName`. The definition id is what
   identifies the attribute; the name is optional, and the platform looks it up from the
   definition when it is missing. A row with neither can't resolve
   `[Platform behaviour, traced]`. A number stored with a decimal
   (`"12.0"`) still bound to an `int` `[Measured: M30]`. Product Configurator API requests are different:
   there, an attribute created or updated without `AttributeName` isn't matched to its CML
   variable and the engine applies the CML default
   `[Dev guide: cml-best-practice-attribute-name]`. Either way, use answers that differ
   from the CML defaults: an answer that didn't bind sizes the bundle from the default,
   which can still pass a weak assertion.
3. **Send a `BillingFrequency` on every Term-defined and Evergreen line in the Place
   graph.** Without it, a configuration the rules rejected came back as
   `FIELD_INTEGRITY_EXCEPTION`, "When the SellingModelType is Evergreen or Term-Defined,
   BillingFrequency can't be null", on the root line, which hides the rule. Valid
   configurations placed without it `[Measured: M32]`.
4. **Call `configure` with `executeConfigurationRules: true`,** then read the result as
   in [Reading a result](#reading-a-result).
5. **Assert every component's quantity**, including the zeros, against a hand-computed
   table (see the worked example), and one line per `@(split = false)` component. Pick answers on
   each rounding boundary: exact multiples (`seats = 100`) and one past (`seats = 101`). Add
   the answers that produce the largest quantity, to test the 9,999 cap
   ([Raising the 9,999 cap](#raising-the-9999-cap-maxrelationsize)).
6. **For each rejection, submit the conflicting state and assert that the message of a
   rule it breaks appears** in either place [Reading a result](#reading-a-result) names,
   not merely that something failed. When a state breaks several rules, accept any of
   their messages and no other: one state that broke two rules reported only one
   `[Measured: M33]`. To get a particular rule's message, state that rule so it can fail
   alone, for example on the answer as well as on the line. That is why every constraint
   in the worked example has its own message.
7. **Check the activation result before reading any `configure` result.** A model that
   failed activation stayed inactive, and `configure` then returned `success: true` with
   no messages, which looks like a pass `[Measured: M20]`.

### Reading a result

For every answer set, check Place, then look for rule messages in two places, `configure`
and the error log, a few seconds after Place. Place Quote with `RunAndAllowErrors` writes no log row; see below the table.

| Where | Seen for a rejected configuration | Require for a valid one |
|---|---|---|
| Place | `isSuccess: true`; it saved what it was sent `[Measured: M29]` | `isSuccess: true` |
| `configure` | Usually `success: true`, `solverStatus: "error"`, `errors: []`, the rule's message in `messages` `[Measured: M29]` | `success: true`, `solverStatus: "success"`, `errors: []` `[Repo: skills/constraint-models/references/import-and-deploy.md]` |
| `RevenueTransactionErrorLog` on the quote | A row with the rule's message in `ConfiguratorErrorMessage` `[Measured: M29]` | No row with a constraint's failure message |

With `Force` or `System` on Place Sales Transaction, Place never
fails on a rule message, Error or Warning: the messages become error log rows
and a warning on the line. The rows are written after a successful save, the old ones for
that source are purged and recreated on every Place, and a bare `configure` neither writes
nor clears them, so a later `configure` can report success `[Platform behaviour, traced]`.
Place Quote with `RunAndAllowErrors` also saves the Error but writes no log row; only the line's
`ValidationResult` shows it, as `Warning` even for an Error rule, so read that too `[Measured: 2026-12-14, 264.15.3, ent-r1 harness build]`.
`Info` messages aren't logged. When a line save is refused, the refusal comes back and the
call writes no error logs, so the rule's message is not logged `[Platform behaviour, traced]`.

The save-time quantity check behind "Specify 0 in Quantity" fires only while a line's
action type is No Change and reads no configuration method
`[Platform behaviour, traced in part]`. On a new-business line `Force` accepted an edit to 8
and `Skip` an edit to 6; an edit to 0 was refused by both ("Quantity must be nonzero",
FIELD_INTEGRITY_EXCEPTION) with the line unchanged
`[Measured: 2026-11-12, 264, scratch; System pricing, configuration rules not sent]`. On a
No Change amendment line `Skip` refused a non-zero quantity (INVALID_INPUT, "Specify 0 in
Quantity..."), while `Force`
accepted it and turned the action type to Amend (at quantity 0 too)
`[Measured: 2026-11-12, 264, scratch; one standalone asset, single-line quotes, System pricing]`;
details in `asset-lifecycle-changes` Quick Rule 7. Read every saved line back after either method.

`success: true` and `isSuccess: true` prove nothing about the rules. Once, the rule's
message was only in the error log and a later `configure` returned
`solverStatus: "success"` `[Measured: M29]`. Assert expected `Info` or `Warning` notes
from `message(...)` separately, in `configure`'s `messages`; whether they also reach the
log wasn't measured. Bundle-validation rows can appear in the log too, and one made
`createOrdersFromQuote` refuse the quote `[Measured: M29, M31]`. Quote-to-order refuses on
any configurator error-log row, whatever its severity `[Platform behaviour, traced]` `[Measured: 2026-11-11, 264, Force with configuration rules off]` (see
[open item 1](#open-items)).

`configure` returns message text HTML-escaped (an apostrophe came back as `&#39;`); the error
log's text isn't. Unescape before comparing either to the expected text
`[Measured: 2026-11-16, 264, scratch]`.

---

## Examples

### Worked example — a fictional "Pop-up Booth Kit" bundle

**Fictional.** No product, catalog or customer in this repository has these names. Sized
by two numeric answers on the root product, plus two choices:

| Component | Quantity rule |
|---|---|
| Finish | exactly one of Matte, Gloss or Satin, by answer |
| Badge | one per seat |
| Kiosk | two per 25 seats, rounded up |
| Floor stand | two per kiosk when mounting is Floor; otherwise 0 |
| Signage | one more than the areas |
| Setup service (hours) | 2 × kiosks + areas + 6 |
| Training service (hours) | ceil(25% of the setup hours) |

```
type LineItem;

type BoothKit : LineItem {
    // Answers: PCM attributes on the root product
    int seats = [1..200];
    int areas = [0..10];
    string mounting = ["Floor", "Counter"];
    string finish = ["Matte", "Gloss", "Satin"];

    // Derived values: explicit, smallest domains; set only by constraints
    int kioskQty = [1..16];
    int standQty = [0..32];
    int signQty = [1..11];
    int setupHours = [8..48];
    int trainHours = [2..12];

    relation finishes : Finish[1..1];
    relation badges : Badge[1..200];
    relation kiosks : Kiosk[1..16];
    relation stands : FloorStand[0..32];
    relation signs : Signage[1..11];
    relation setup : SetupService[8..48];
    relation training : TrainingService[2..12];

    // Exactly one finish, chosen by the answer
    constraint(finish != "Matte" -> finishes[MatteFinish] == 0, "Matte finish needs the Matte answer.");
    constraint(finish != "Gloss" -> finishes[GlossFinish] == 0, "Gloss finish needs the Gloss answer.");
    constraint(finish != "Satin" -> finishes[SatinFinish] == 0, "Satin finish needs the Satin answer.");
    constraint(finishes[MatteFinish] + finishes[GlossFinish] + finishes[SatinFinish] == 1, "Choose exactly one finish.");

    // One per seat
    constraint(badges[Badge] == seats, "One badge per seat: expected {}.", seats);

    // Two per 25 seats, rounded up with the bracket
    constraint(kioskQty * 25 >= 2 * seats && (kioskQty - 1) * 25 < 2 * seats,
            "Kiosks: two per 25 seats, rounded up, for {} seats.", seats);
    constraint(kiosks[Kiosk] == kioskQty, "Kiosks: expected {}.", kioskQty);

    // Zero unless floor mounted; otherwise two per kiosk (chained from the derived kiosk count)
    constraint(mounting == "Floor" -> standQty == 2 * kioskQty, "Floor stands: two per kiosk when mounting is Floor.");
    constraint(mounting != "Floor" -> standQty == 0, "Floor stands: none unless mounting is Floor.");
    constraint(stands[FloorStand] == standQty, "Floor stands: expected {}.", standQty);

    // An offset from an answer
    constraint(signQty == areas + 1, "Signage: one more than the areas.");
    constraint(signs[Signage] == signQty, "Signage: expected {}.", signQty);

    // Chained: setup hours from the derived kiosk count and an answer, then training (25 percent, bracket)
    constraint(setupHours == 2 * kioskQty + areas + 6, "Setup hours: 2 per kiosk plus the areas plus 6.");
    constraint(trainHours * 100 >= 25 * setupHours && (trainHours - 1) * 100 < 25 * setupHours,
            "Training hours: 25 percent of setup hours, rounded up.");
    constraint(setup[SetupService] == setupHours, "Setup hours: expected {}.", setupHours);
    constraint(training[TrainingService] == trainHours, "Training hours: expected {}.", trainHours);

    // Non-blocking review note, triggered by a derived value
    message(kioskQty > 12,
            "Review: {} kiosks for this booth. Consider splitting the order.",
            kioskQty, "Info");
}

// One line per sized component (Quick Rule 8)
@(split = false)
type Badge : LineItem;
@(split = false)
type Kiosk : LineItem;
@(split = false)
type FloorStand : LineItem;
@(split = false)
type Signage : LineItem;
@(split = false)
type SetupService : LineItem;
@(split = false)
type TrainingService : LineItem;
type Finish : LineItem;
@(split = false)
type MatteFinish : Finish;
@(split = false)
type GlossFinish : Finish;
@(split = false)
type SatinFinish : Finish;
```

Notes on the model:

- No relation can exceed 9,999 (the largest bound is 200), so the model needs no
  `maxRelationSize` ([Raising the 9,999 cap](#raising-the-9999-cap-maxrelationsize)).
  Widen an answer domain and check again.
- The relation lower bounds follow the derived domains. `setup` can't be below 8
  because `setupHours` can't. Keep the two in step when you change an answer domain.
- Each component is a bundle member, so it still needs the four records in the parent
  skill ([The four records a bundle member needs](../SKILL.md#the-four-records-a-bundle-member-needs)),
  and the PCM quantity settings under
  [Cardinality vs reading quantity](#cardinality-vs-reading-quantity).
- The derived `int` variables could carry `@(configurable = false)`. The dev guide
  disagrees with itself about what that does. The annotation reference says the engine
  can't set the variable `[Dev guide: cml-variable-annotations]`
  `[Dev guide: cml-annotation-example-configurable]`. *Sequence and Configurable* and
  *Dependent Logic* say the solver sets it `[Dev guide: cml-cml-best-practices]`. The org
  sides with the second `[Measured: M17]`.

Expected quantities (hand-computed from the rules above; the whole model has not been run):

| Answers | Badge | Kiosk | Floor stand | Signage | Setup h | Training h | Finish | Review note |
|---|---|---|---|---|---|---|---|---|
| 60 seats, 3 areas, Floor, Matte | 60 | 5 (4.8, next whole number) | 10 | 4 | 19 (10 + 3 + 6) | 5 (19 × 25% = 4.75) | Matte 1, others 0 | no |
| 100 seats, 0 areas, Counter, Gloss | 100 | 8 (exact multiple) | 0 (Counter) | 1 | 22 (16 + 0 + 6) | 6 (22 × 25% = 5.5) | Gloss 1, others 0 | no |
| 101 seats, 10 areas, Floor, Satin | 101 | 9 (one past a multiple) | 18 | 11 | 34 (18 + 10 + 6) | 9 (34 × 25% = 8.5) | Satin 1, others 0 | no |
| 200 seats, 10 areas, Floor, Satin | 200 | 16 (exact, the maximum) | 32 | 11 | 48 (32 + 10 + 6) | 12 (48 × 25% = 12, exact) | Satin 1, others 0 | **yes, Info** (16 kiosks) |
| 1 seat, 0 areas, Counter, Matte | 1 | 1 | 0 (Counter) | 1 | 8 (2 + 0 + 6) | 2 (8 × 25% = 2, exact) | Matte 1, others 0 | no |

Rejections to assert by message. Where a state breaks more than one rule, accept any of
those rules' messages and no other:

| Submit | Expect one of |
|---|---|
| 40 seats, Floor, stand line set to 2 by hand | `Floor stands: expected 8.`, `Floor stands: two per kiosk when mounting is Floor.` |
| Matte answer, Matte and Gloss finishes both on the bundle | `Choose exactly one finish.`, `Gloss finish needs the Gloss answer.` |
| 10 seats, badge line set to 9 by hand | `One badge per seat: expected 10.` |

The "by hand" rows are rejected only because every component type is `@(split = false)`;
without it the edit would split the line instead
([One line per component](#one-line-per-component-split--false)). Read each message as in
[Reading a result](#reading-a-result).

When two finishes arrive together (X2 sent in one Place), the `finishes` relation's
`[1..1]` bound rejects first, with "Have 2 components, can't have more than 1 components
in Port finishes ..." instead of the answer rule's message
`[Measured: 2026-11-26, 264, fresh ent-sb0 scratch org]`. Add that message to X2's
accepted set, or drop the bound to `[0..1]`.

---

## Measured on 264

The 2026-11-10 rows come from a temporary probe model on a 264 (API v68.0) scratch org:
rules added to an active bundle model, imported and cycled, then read back through
`message(...)` values in a `configure` response after a Place with rules on. Row M21 is an
earlier headless test of a different model. The 2026-11-11 rows (M22 to M45) come from fresh
264 `ent-sb0` scratch orgs: a bundle model built on this file's patterns (more than a dozen
components sized from root answers, the largest relation above 9,999), probe models, the
shipped QuantumBit bundle model (part of M39), and the line editor and configurator UI. M37's
`validate_cml` result is a local run of the validator. Quotes went through Place with rules on (`Force`),
then `configure`, then a query of `RevenueTransactionErrorLog`. Apart from the dated
`[Measured: <date>, …]` claims, which come from separate lifecycle runs scoped as stated,
nothing else in this file was run. In rows M1 to M10 the inputs, and in all rows the identifiers, are illustrative; the runs used other values and names with the same behaviour.

| # | Run | Result | Date |
|---|---|---|---|
| M1 | `17 / 10` and `27 / 10` inside `constraint(...)` | 1, and 2.00 into a `decimal(2)`: `int / int` truncated | 2026-11-10 |
| M2 | `int q = 27 / 10;` inline | 2 | 2026-11-10 |
| M3 | `ceil(17 / 10)` inside `constraint(...)` | 1 | 2026-11-10 |
| M4 | `ceil(2.70)` inside `constraint(...)`, on a `decimal(2)` variable, a literal or a `double(2)`, in a named or unnamed constraint | 2.70 | 2026-11-10 |
| M5 | `ceil(<int variable> / 10)` inline, the variable holding 27 and set by a constraint in the same solve | 3 | 2026-11-10 |
| M6 | `ceil(2.70)` inline | 3.00, or 3 into an `int` | 2026-11-10 |
| M7 | `int == ceil(27 * 0.1)` inside `constraint(...)`; `int x = ceil(27 * 0.1);` inline | Inside: the model failed to activate, "couldn't find a solution … for the rule". Inline: 3 | 2026-11-10 |
| M8 | `((17 + 99) / 100) * 100` inside `constraint(...)` | 100 | 2026-11-10 |
| M9 | `q * 10 >= x && (q - 1) * 10 < x` inside `constraint(...)`, `x` = 27 | 3 | 2026-11-10 |
| M10 | `q * 100 >= 8 * x && (q - 1) * 100 < 8 * x` inside `constraint(...)`, `x` = 630 | 51 | 2026-11-10 |
| M11 | `int p = 2 ^ 3;` inline | 8 | 2026-11-10 |
| M12 | `constraint(p == 2 ^ 3)`, with and without parentheses | A false constraint; the model failed to activate, "extra variables [… FalseConstraint]". Whether `^` acts as XOR wasn't tested | 2026-11-10 |
| M13 | `int x = a * b;` inline, 15 × 10; `+` and `*` in constraints and inline | 150; both operators evaluated | 2026-11-10 |
| M14 | `softwaremaintenance[SoftwareMaintenance] == 3` | One line with `Quantity` 3 in the `configure` response | 2026-11-10 |
| M15 | A `decimal(2)` value of 1.50 × 2 driving a cardinality | Cardinality 3: one line, quantity 3 | 2026-11-10 |
| M16 | The component in M14, with `IsQuantityEditable = false` on its `ProductRelatedComponent` | `success: true`, plus a `bundlevalidation` warning on the line: "The Quantity of the line item containing product … can't be edited" | 2026-11-10 |
| M17 | A CML-only `@(configurable = false) int` set by `constraint(x == 7)`. A variable that maps to a PCM attribute wasn't tested | 7 | 2026-11-10 |
| M18 | `message(...)` severity `"warning"`, `"Warning"`, `"Info"` and none | `messageType` `"warning"`, `"warning"`, `"info"` and `"info"` | 2026-11-10 |
| M19 | Shape of `messages` in the `configure` response | An object keyed by line Id. Each entry carries `category` (`configurationrules` for CML, `bundlevalidation` for PCM bundle checks), `message`, `messageType`, `primaryRecordId` (the quote) and `relatedRecordId` (the line) | 2026-11-10 |
| M20 | `configure` after the models in M7 and M12 failed activation | The version stayed inactive; `configure` returned `success: true` with no messages | 2026-11-10 |
| M21 | A different model, placed with rules off, then `configure` | `success` for a combination the model rejects with rules on | 2026-11-03 |
| M22 | Sized component types with no `split` annotation: Place with `addDefaultConfiguration: true`; a rep's optional add-on at quantity 1; a sized line edited down | Every case kept the line as placed and added a second line for the rest (1 + (n − 1); m + (n − m)); quantities totalled right, no rule message. Each split group drew a `bundlevalidation` "number of child products … isn't in the specified range" warning | 2026-11-11 |
| M23 | The same with `@(split = false)` on every component type | One line per component at the rule's quantity; the add-on at 1 raised to `seats`. Edits of the add-on line and of an hours line, each down and up, rejected with the rule's message. The edited quantity stayed on the quote (read back for one downward edit) | 2026-11-11 |
| M24 | Configurator UI (two orgs). Without the annotation: a default sized child. With it: an existing root line reconfigured (add-on ticked at 1, `seats` changed) and a fresh bundle add from Browse Catalogs | Without: two instances (1 + the rest); in a group ramp, later segments kept a stale split that broke the constraint, with only a group-range warning; non-default children were one instance. With: one line per child at the rule's quantity, the add-on raised to `seats`, each line resized when `seats` changed, defaults kept, no warning | 2026-11-11 |
| M25 | A relation declared with an upper bound above 9,999, its cardinality set by a constraint from an `int` whose domain reaches the same bound, no `maxRelationSize` | A quantity just below 9,999 solved; one just above was rejected with the sizing rule's message, not a limit message. A CML-only `int` above 9,999 solved | 2026-11-11 |
| M26 | The M25 case with the PRC `MaxQuantity` above the needed quantity; then with `property maxRelationSize` set to the relation's upper bound | `MaxQuantity`: still rejected. The property: the bound itself solved | 2026-11-11 |
| M27 | `string hall = parent(hall);` in child types, no level; children in PCM component groups; no group types in the model; only the root's answer sent (two orgs) | Each child's attribute record held the root's value; editing the root's answer re-derived it and repriced; also in the configurator UI | 2026-11-11 |
| M28 | The M27 child types under a bundle root that isn't a type in the model; one child placed alone | Under that root: the children kept their attribute default. Alone: no attribute record written. Solver success, no message, both | 2026-11-11 |
| M29 | Place (rules on, `Force`) of configurations the rules reject | Place `isSuccess: true`, saving what it was sent. `configure`: `success: true`, `solverStatus: "error"`, `errors: []`, the rule's message in `messages` at type `error`; an error log of `Severity` Error with the message in `ConfiguratorErrorMessage`. Bundle-validation warnings in the same run were logged as a separate row of `Severity` Warning. In one case the message was only in the error log, and a later `configure` returned `solverStatus: "success"` | 2026-11-11 |
| M30 | Place graph answers as `QuoteLineItemAttribute` with `AttributeDefinitionId`, `AttributeValue` and, for picklists, `AttributePicklistValueId`; no `AttributeName` | Bound to the CML variables named by the definitions' developer names; a number stored with a decimal (`"12.0"`) bound to an `int` | 2026-11-11 |
| M31 | Place PATCH of a bundle child's quantity with `IsQuantityEditable = false` on its PRC (two quotes); then `createOrdersFromQuote`; then the quantity set back | `isSuccess: true`, the line saved and repriced; within seconds a `RevenueTransactionErrorLog` (BundleValidation: the quantity "can't be edited"); the order refused, "existing Revenue Transaction Error Logs". Setting it back deleted the log. The line editor saved the same edit with a warning icon and the same log | 2026-11-11 |
| M32 | Place of a rejected configuration without `BillingFrequency` on Term-defined and Evergreen lines | `FIELD_INTEGRITY_EXCEPTION` on the root, "… BillingFrequency can't be null", instead of the rule. Valid configurations placed without it | 2026-11-11 |
| M33 | One state breaking two rules: a line-form rule (add-on present → other option's quantity 0) and the answer-sized option rule | One message, the option rule's; the test targeted the first rule. With the first rule also stated on the answer (add-on present → the answer is the required option), its own message | 2026-11-11 |
| M34 | A virtual `Quote` container whose relations had no `sourceContextNode` (relations to the bundle and to top-level lines; also a single `relation lineitems : LineItem;`) | Place and `configure` succeeded; the bundle's rules didn't run (defaults at 1, nothing sized); a probe `message` on the container fired and one on the bundle didn't. Declaration order made no difference | 2026-11-11 |
| M35 | The container with `sourceContextNode`: constraints and preferences sizing top-level option lines from a bundle answer; then the same checks as `message(..., "Error")` with the bundle relation `[0..1]` | Constraints: two options placed at full quantity became n − 1 + 1; an option edited down got the other option added for the rest; a bundle add-on that the check forbade beside an option was dropped; with the bundle relation `[0..10]` a second bundle root was added. `Error` messages: lines unchanged, an error log row with the message; `configure` could report success | 2026-11-11 |
| M36 | `closeRelation = true` on the container's bundle relation, which carries `total()` and `max()` aggregates | "There's a goal execution error in your CML code: IntTotalAttrConstraint(…)" (and IntMinMaxAttrConstraint) instead of the rule's message | 2026-11-11 |
| M37 | An `int` on the bundle set equal to an add-on's cardinality, for the container to read; `validate_cml` on the model with the container | The default add-on was dropped instead of raised to its rule's quantity, with and without the container (two runs, one model); reading the cardinality through the container's relation path restored it. `validate_cml`: "Missing port/type association" warnings for the container | 2026-11-11 |
| M38 | Amendment changing a root sizing answer | The children re-derived; the amendment lines carried the changes as quantity deltas | 2026-11-11 |
| M39 | Node status through sell → activate → amend → activate → amend: the rule and trigger runs on the shipped bundle model; the re-sent answers, line-only amendment and backfill runs on the built model; context rule `AssetActionSource` ⇐ `SalesTransactionItem` added to `AssetToSalesTransactionMapping`; then a before-insert trigger on `AssetActionSource` | Node status holds `cfgStatus` per answer, not values. Without the rule: every asset action source blank; an amendment changing one answer reset every unchanged answer, sent or not, to its CML default (`cfgStatus` Default). With the rule: rows from order items filled; rows from order item details (the answer change's cancel-and-reprice pair) blank, so the next amendment reset again. With the trigger as well: both filled, answers held across two amendments. A line-only amendment was unaffected without either. A backfill of blank rows from the order item's value also kept the answers | 2026-11-11 |
| M40 | A choice answer switching several relations between a sizing rule and zero (`mode == A -> rel == n`, `mode == B -> rel == 0`), the stored answer A: one B rule for every relation with its own message; then a B rule per relation carrying that relation's message, arguments from ints set per mode; then arguments from ints the other answers fix | One B rule: configurations breaking two unrelated sizing rules were reported with its message. Per relation: the broken rule named, but its arguments printed the rejected line's own quantity or a raw `{}`. Answer-fixed arguments: the rule's normal text; on a quote with the B answer, a line placed by hand was refused with that text, stating the A quantity | 2026-11-11 |
| M41 | A virtual `Quote` container (relations with `sourceContextNode`) in a configurator group ramp, a bundle root and a top-level line in each segment: bundle relation `[0..1]` and `@(split = false)` on the top-level line types; then the bundle relation `[0..10]`, wider line relations, no `split = false` on those types, the check comparing totals across segments | First: "You can't add more than one of the same '<product>' product to the '<type>' product class"; the configurator couldn't save. Then, in three segments added with *Current and Subsequent Segments*: segments 1 and 2 configured and saved, segment 3 changed through propagation; no error log | 2026-11-11 |
| M42 | `parent(<attribute>)` in the types of top-level lines held by a virtual `Quote` container relation (with `sourceContextNode`), a bundle root carrying the answer; the same lines on a quote with no bundle | Held lines took the root's answer (two values tried, each reached the held lines); a quote with no bundle kept the attribute default. One org, illustrative attribute | 2026-11-11 |
| M43 | Configurator group ramp (Annual, three segments, suite added with *Current and Subsequent Segments*) of a bundle whose component types carried `@(split = false)` (the top-level support types in the container did not); segments 1 and 2 configured and saved, one segment's answer changed to switch some components off | Each segment held one line per component at the rule's quantity, no error log; the changed answer reached the later segment. Years that excluded the one-time children held only the root and the software lines (top-level lines aside). Two orgs; correcting a segment-1 split by hand was not run | 2026-11-11 |
| M44 | A top-level support line held by a virtual `Quote` container relation, its regional attribute taken from the bundle root's answer through `parent()` and priced by a regional adjustment on its classification; deals in two regions | The support line's own net unit price took the regional adjustment and matched its expected value in each region. One org, illustrative attribute | 2026-11-11 |
| M45 | Implications on a bundle answer that picks one of two options; a line of the option the answer didn't pick placed against it | That line rejected with the rule's message, present in the error log; a later `configure` reported success. One org | 2026-11-11 |
| M46 | The worked example's R1 to R5 and X1 to X3, headless | Every quantity matched the table, one line per component, `configure` success; X1 and X3 rejected with the expected messages; the R1 quote ordered and activated into 8 assets; X3's order refused ("config warnings in the quote") | 2026-11-26 |
| M47 | Two finishes sent in one new-sale Place, then a finish added by a later Place PATCH | Together: the relation bound's message, an error-log row, sized lines held at 1. Later: the answer rule's message | 2026-11-26 |
| M48 | An answer change on units (27, 41, 40) through Place PATCH and `configure`, `ceil(units/10)` inline | 3, 5, 4 per unit, lines resized, both `ceil` forms deployed | 2026-11-26 |
| M49 | `exclude`, `constraint` and both, with the line a default and with the rep sending it | Default: removed silently by all. Rep line: `exclude` removed it, `constraint` refused it, both removed it | 2026-11-26 |
| M50 | A Warning message (units 150, then 333 with an Error), an Info message (99) | Warning: error-log row, order refused; Info: no log row, order goes through | 2026-11-26 |
| M51 | A computed PCM attribute and one annotated `configurable = false`; caller sends a wrong value | Both written back to the line; the wrong value refused with the rule's message | 2026-11-26 |
| M52 | `setdefault` quantity after an unrelated answer change and after a change to the condition's own variable | The rep's value stayed in both cases; the rule's text appears as an Info message | 2026-11-26 |

---

## Open items

Each needs a live 264 org:

1. Settled for a component with `IsQuantityEditable = false`: a CML-set quantity alone, with
   no hand edit, wrote a Warning error-log row that refused the order, with configuration
   rules on, and setting the flag to `true` cleared it `[Measured: 2026-11-16, 264, scratch, two orgs]`
   (see [Cardinality vs reading quantity](#cardinality-vs-reading-quantity)). Still open:
   what Place does with such a row under a "run and block errors" choice. Background follows.
   Quote-to-order refuses on any configurator error-log row on the
   quote, whatever its severity or category (M29 saw such rows for bundle-validation
   warnings) `[Platform behaviour, traced]`. The rows come from placements in the
   allow-errors modes, and the bundle-validation row is written only when catalog
   validation is on and configuration is not `Skip`; a placement that skips configuration
   runs no check, so no row appears. Under a quote-placement "run and block errors" choice,
   Place refuses the save instead `[Platform behaviour, traced]`; the trace does not
   separate Error from Warning messages, so whether a warning alone refuses the save is not
   established, and what this check does under that choice is unmeasured. The trace
   classes this result as an Error, but a measurement reported it in `configure` as a
   warning; group-range results of the same validator are warning-type. A
   Warning-only bundle-validation row also refused the order in a `Force` run with configuration
   rules off (not `Skip`) `[Measured: 2026-11-11, 264, Force with configuration rules off]`.
2. Settled for a quantity of 200 (the largest tried): it displays as an ordinary quantity. 200 badges showed as 200.00 in the
   Transaction Line Editor and as 200 in an editable quantity box in the configurator
   [Measured: 2026-11-29, 264, fresh ent-sb0 scratch org].
3. Settled for `setdefault`, headlessly and in the configurator: a rep's quantity survived an unrelated answer
   change and also a change to the condition's own variable while the condition stayed true;
   it did not reset to the default [Measured: 2026-11-26, 264, fresh ent-sb0 scratch org]. In the configurator
   the rep's 6 stayed when the condition's own variable changed (41 to 50)
   [Measured: 2026-11-26, 264, fresh ent-sb0 scratch org; from the 11-26 run log, not repeated on 11-29]. In the configurator, the worked example's Badge line, which a `constraint`
   sizes on a `@(split = false)` type, showed an ordinary editable quantity box. Editing it (200 to 150) kept
   the rep's value, repriced it, listed the rule's message under Errors ("One badge per seat:
   expected 200.") and disabled Save & Exit; nothing reset the value
   [Measured: 2026-11-29, 264, fresh ent-sb0 scratch org]. Through Place the edit was saved and
   flagged (M23). In the line editor an inline edit of such a line to another invalid value saved
   with the success toast and no blocking prompt, and the root line kept its warning marker (item 7)
   [Measured: 2026-11-26, 264, fresh ent-sb0 scratch org].
4. Settled: an inline `ceil()` recalculates on an answer change in both forms
   (`ceil(unitsCopy/10)` and `ceil(units/10)` on the PCM attribute), including a true
   ceiling at the exact multiple (40 gives 4) [Measured: 2026-11-26, 264, fresh ent-sb0 scratch org]. In the
   configurator a Units change from 40 to 27 recalculated both `ceil()` forms (4 to 3) and the
   derived quantities live [Measured: 2026-11-26, 264, fresh ent-sb0 scratch org].
5. Settled: a default line is removed silently by `exclude`, by `constraint` and by both
   together. A rep's line is removed by `exclude`, refused by `constraint` (the message, an
   error-log row, and the order refused), and removed when both are present, so
   `constraint` plus `exclude` behaves like `exclude` alone [Measured: 2026-11-26, 264, fresh ent-sb0 scratch org].
6. Settled: a Warning `message` writes a Warning error-log row, and quote-to-order
   refuses through the API ("We can't create the order because there are config warnings in the quote."); an Info message is not logged and the order
   goes through [Measured: 2026-11-26, 264, fresh ent-sb0 scratch org]. In the line editor a Warning shows
   like an Error (a marker on the root line with the rule text) and disables no button; Create
   Order opens, and in the UI the order is refused with "We couldn't create an order from your quote because
   there are existing Revenue Transaction Error Logs. Resolve the errors and try again." In the
   configurator a Warning leaves Save & Exit enabled; an Error disables it
   [Measured: 2026-11-26, 264, fresh ent-sb0 scratch org].
7. Settled for the worked example: all four rejections appeared in `configure` twice
   (20 s apart, `solverStatus` error both times) and in the error log, keyed to the root
   line, not the edited child; the "log only, later `configure` success" case did not
   reproduce [Measured: 2026-11-26, 264, fresh ent-sb0 scratch org]. The line editor marks the **root** line
   with a warning icon; its popover ("Your attention, please.") shows the rule text. The edited
   child has no marker, and an inline edit of a sized child to another invalid value saved with
   the success toast [Measured: 2026-11-26, 264, fresh ent-sb0 scratch org].
8. Settled: the bound wins when both finishes arrive in one Place (message "can't have
   more than 1 components in Port finishes ..."); the answer rule's message appears when one
   finish is added later; "Choose exactly one finish." never appeared [Measured: 2026-11-26, 264, fresh ent-sb0 scratch org].
9. Settled, headlessly and in the configurator: a PCM attribute the model computes is written back to the line,
   including one annotated `configurable = false`; a caller's wrong value is refused with
   the rule's message [Measured: 2026-11-26, 264, fresh ent-sb0 scratch org]. In the configurator a
   model-computed attribute shows as an ordinary editable number input even with
   `configurable = false`; a wrong value gives Errors (1) with the rule's message and disables
   Save & Exit [Measured: 2026-11-26, 264, fresh ent-sb0 scratch org].
10. Settled: no measurable difference between 1 and 200 seats (Place and `configure` 3 to
    5 s against a 2 s CLI baseline; other runs shared the org, so an upper bound)
    [Measured: 2026-11-26, 264, fresh ent-sb0 scratch org].
11. Settled: a literal `%` in a message string passes through ("25% of 99 units")
    [Measured: 2026-11-26, 264, fresh ent-sb0 scratch org].
12. Whether an amendment that changes only a line quantity re-derives the quantities that
    depend on it (an answer change does, M38; see
    [Answers on an amendment](#answers-on-an-amendment)), and which rules run on an
    amendment. A future-dated order with CML products can be amended, but the amendment
    "doesn't conform to all the rules"
    `[Help: ind.qocal_future_dated_order_amendments_important_considerations]`.
    Configurator requests take a `validateAmendRenewCancel` option that runs amend, renew
    and cancel validations `[Dev guide: connect-requests-configuration-options-input]`.
    Without the repo's `OrderItem` trigger, an amendment with order output starts with a blank node status and resets the answers
    ([measured-cml-behavior.md](measured-cml-behavior.md#saved-answers-and-node-status)). With the repo's
    handler and both triggers, amendment, renewal and cancellation orders made by API kept them
    ([what was run](../../asset-lifecycle-changes/references/amendments-and-attributes.md#order-output-and-saved-answers))
    `[Measured: 2026-12-27, 264, scratch, one org]`.
13. How to model a mixed per-seat mount split, which
    [Exactly one of a choice group](#exactly-one-of-a-choice-group) can't express.
    Three routes, none in the dev guide: the options as top-level lines, an answer per mount type
    (a seat count for each but the first, which is derived as the rest of `seats`, each driving its
    mount type's cardinality), or per-seat child instances that each carry a mount type. The
    first two were run. Trade-offs:
    - *Top-level route* (run): the options as top-level lines, sized outside the configurator
      and checked on a virtual container
      ([Checks across top-level lines](#checks-across-top-level-lines-a-virtual-quote-container)).
      The configurator no longer owns the sizing (by design). Top-level assets had to be carried
      on root amendments at `quantityChange` 0, and a quote without the bundle raised no rule
      message [Measured: 2026-11-12, 264, scratch, one org]: an amendment of the top-level assets alone
      (one plan's line reduced, a new top-level line of the other plan added) priced, ordered
      and activated with rules on, 0 messages and no error log. The container's check against
      the root's answer didn't apply there, so the quote went unchecked [inferred, consistent with M42's no-bundle quote]; a
      split rule on that path would need a quote-level validation that reads the assets (a custom
      build) [inferred]. A renewal of the root that carried the held top-level lines ("No
      Change" at quantity 0) was ordered with 0 messages and no error log; one without them
      wasn't run [Measured: 2026-11-12, 264, scratch, one org]. See `asset-lifecycle-changes`
      Quick Rule 7.
    - *Answer-per-option route* (run): settled for headless Place, see
      [A mixed split per seat](#a-mixed-split-per-seat-an-answer-per-option). One answer per
      option but the first, which is derived as the rest; the derived ints and the per-option
      cardinalities held together through a new sale, an answer-change amendment, a refusal,
      ordering and activation [Measured: 2026-11-16, 264, scratch, one org]. The configurator
      owns the split; its UI behavior is measured in items 4, 6, 7 and 9 above.
    - *Per-seat child instances* (not run): untested, so neither the sizing rules nor the
      configurator behavior are known.
    CML has no documented signal for a new sale. A flow can read the quote's `OriginalActionType`,
    which was blank on a new-sale quote and set on an amendment or renewal
    [Measured: 2026-11-12, 264, scratch, one org]. It is also blank on swap, upgrade and downgrade
    quotes, so blank alone does not identify a new sale
    ([matrix-modeling.md](../../advanced-approvals/references/matrix-modeling.md)).
14. How to require exactly one option, each sized per seat, when the rep picks the option by
    adding it ([Exactly one option when each option is sized per seat](#exactly-one-option-when-each-option-is-sized-per-seat)).
    Unsettled: whether `count(<condition>)` counts lines or quantity. Traced: a Group Type
    `maxInstanceQty=1` admits one option line of quantity `seats` when the option type is
    `split = false` (the line counts 1), and not when it is `split = true`
    `[Platform behaviour, traced]`; the group still needs the options in a product component
    group. Bundle validation reports a count mismatch for a group minimum of 1 with
    0 lines `[Platform behaviour, traced]`; whether the solver range check applies to a PCM-only group minimum, and the effect on
    amend and assetize, are not established; once the mismatch is logged, quote-to-order
    refuses (open item 1; traced, not measured for an empty min-1 group). Also open: whether a PCM minimum reaches the
    model. A candidate in neither source: one exclusion per pair of
    options, such as `mounts[FloorMount] > 0 -> mounts[CounterMount] == 0`. None run.
15. Whether a split a rep or the converter already made in segment 1 is corrected in later group-ramp segments
    when `@(split = false)` is on the type. With the annotation, later segments held one line per component
    (M43). Each segment's root solves separately, so nothing carries a split decision or a reuse pool between
    segments `[Platform behaviour, traced in part]`; whether a cloned segment line is fixed or a candidate, and its
    quantity, are decided on the Place side, which isn't traced. A container over all segments is one solve
    (see [Checks across top-level lines](#checks-across-top-level-lines-a-virtual-quote-container); M41).

---

## Validation Checks

1. Every derived variable is `int`, has an explicit domain derived from the answer
   domains, and is set by its own `constraint`. Every round-up is a bracket.
2. No `constraint(...)` contains `ceil(`, or `^` used as a power. Run
   `grep -nE 'ceil\(|\^' <blob>` and confirm that no such hit is part of a
   `constraint(...)`, including one that continues onto later lines. Hits elsewhere, such
   as a `^` in a regular expression in a `define`, are fine.
3. Every component quantity is a cardinality (`relation[Type] == …`); no rule writes
   `lineItemQuantity`, `ItemEndQuantity` or `this.quantity`. Every sized component type is
   `@(split = false)`, unless its lines must carry different attribute values. Its
   `ProductRelatedComponent` reads `IsQuantityEditable = true` and a blank
   `QuantityScaleMethod` on the org.
4. No derived variable depends, directly or through an aggregate, on a cardinality it sets.
5. Each "per N" rule is checked at an exact multiple and one past it. If any relation's
   upper bound is above 9,999, the model sets `property maxRelationSize` equal to the
   largest declared upper bound, and the answers that produce the largest quantity are tested.
6. Review notes use `Info`; nothing meant as advice uses `Warning` or `Error`. Checks
   across top-level lines are `Error` messages on a virtual container whose relations all
   carry `sourceContextNode`.
7. Headless test: placed with rules on and a `BillingFrequency` on every recurring line,
   answers that bind (checked against non-default values), every quantity asserted as one
   line per `@(split = false)` component, every rejection asserted by the message of a rule it breaks, and
   every result read as in [Reading a result](#reading-a-result). Then the parent
   skill's [Validation Checks](../SKILL.md#validation-checks), including the configurator
   check that the deployed model is the one you changed.
