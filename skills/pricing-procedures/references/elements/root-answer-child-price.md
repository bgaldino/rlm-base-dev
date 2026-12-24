# Child price from a bundle-root answer

> Pattern file under `elements/`, like [`commitment-term-discount.md`](commitment-term-discount.md):
> it combines existing elements (and a constraint model) rather than documenting a new one.
> Release 264 / API v68.0. Sources: dev guide `cml-using-proxy-variables-constraints.md`
> (*Parent*), `cml-best-practice-parent-products.md`; Help
> `ind.pricing_attribute_based_pricing_limits.htm`,
> `ind.pricing_add_the_price_adjustment_matrix_element.htm`; shipped
> `RLM_PRM_DISTI_Pricing_Procedure` and `datasets/context_plans/PartnerAccount/contexts/partner_account.json`.
> Route 1 was built and measured end to end on a fresh 264 ent-sb0 scratch org on 2026-11-11,
> configuration rules on, and again on another on 2026-11-16 with more children, selling models
> and answer values. Routes 2 and 3 were built and measured on two fresh 264 scratch orgs on 2026-11-29.

The need: a child line's price depends on an answer given on the bundle root. Example: a kit
bundle asks for a ClimateZone on the root, and its Installation and Warranty child lines take a climate-zone
uplift. The documented routes move the answer to a place a pricing element reads: onto the child
line itself, or onto the header. Routes 1, 2 and 3 work live (routes 2 and 3 with the answer on a header field; route 3 worked over an SObject-sourced decision table and over a CSV table built and filled in Setup, not over CSV rows the toolkit uploader loaded before it sent a file-import version; see [open questions](#open-questions)).

## Route 1: CML copies the answer to a child attribute, then Attribute-Based Price

- **Configurator side.** `parent(<attribute>)` reads an attribute of the immediate parent type, and
  `parent(<attribute>, <level>)` an ancestor further up. Reusing the parent's variable name on the
  child is the documented way to cascade a bundle-level choice to every child; the dev guide's
  example does exactly that and notes the inherited value can affect price
  [Dev guide: cml-using-proxy-variables-constraints.md]. For the example, the child
  type declares `string ClimateZone = parent(ClimateZone);`. Under a Product Component Group the group is an
  intermediate parent, so reach the root with `parent(ClimateZone, 1)` or dot notation from the bundle
  [Dev guide: cml-best-practice-parent-products.md]; the dev guide contradicts itself here, see
  [`../../../constraint-models/references/quantities-from-attributes.md`](../../../constraint-models/references/quantities-from-attributes.md)
  → Scope. Live, `parent(ClimateZone)` with no level reached the root in a model that declares no
  group types ([Route 1 measured](#route-1-measured)). Authoring and deployment: [`../../../constraint-models/SKILL.md`](../../../constraint-models/SKILL.md).
- **Pricing side.** Make `ClimateZone` a price-impacting attribute on the child product's own
  classification, not an inherited one, and do not override it in the bundle context: the override
  stops the adjustment applying [Help: ind.pricing_attribute_based_pricing_limits.htm]. Then add
  an Attribute Based Adjustment per ClimateZone value on the child products. Matching, the
  whole-attribute-set rule and schedule setup are in [`attribute-based-price.md`](attribute-based-price.md);
  attribute placement in
  [`../../../product-catalog-modeling/references/attributes-and-classifications.md`](../../../product-catalog-modeling/references/attributes-and-classifications.md).

### Route 1 measured

Built on a Place Sales Transaction quote (`configurationMethod: Force`,
`configurationOptions.executeConfigurationRules: true` in `configurationPref`) and in the configurator UI [Measured: 2026-11-11, 264, fresh
ent-sb0 scratch org; attribute names illustrative]:

- **Only the root carries the answer.** The request set ClimateZone on the root line alone. The model
  wrote the child's `QuoteLineItemAttribute`, and Attribute-Based Price priced the child from it. So the value is saved on the line and
  hydrated into the pricing context before that step. In the configurator UI the children took
  the root's value too (with a value that has no adjustment row, so no uplift was priced there).
- **`parent(ClimateZone)` with no level reached the root** from children that sit in a product
  component group, in a model that declares no group types. Whether a model that declares group
  types needs the level argument was not measured.
- **Top-level lines.** A top-level line held by a virtual `Quote` container relation received the
  root's answer through `parent()`; on a quote with no bundle the line kept the attribute default, and a child
  under a root outside the model kept its default [Measured: 2026-11-11, 264, scratch] (one org, attribute
  illustrative). In a build whose top-level support line sat in that container (the line's product based on
  the regional classification, the region taken from the root's answer through `parent()`), that line's own net
  unit price took the regional adjustment in each of two regions and matched its expected value [Measured:
  2026-11-11, 264, scratch, one org]. That is consistent with a held top-level line being priced from the
  root's answer with no separate region input on it [inferred].
  A support-only quote (no bundle) kept the default. Assert it at the catalog gate; details in
  [`quantities-from-attributes.md`](../../../constraint-models/references/quantities-from-attributes.md) (M42).
- **Catalog set-up used:** each affected child is based on a classification that carries
  the attribute directly, with a Product Attribute Definition marking it price-impacting. So
  route 1 spans the catalog, the constraint model and the pricing data: plan and load them
  together.
- **The uplift is a negative Percentage.** An Attribute Based Adjustment of type Percentage with
  a negative `AdjustmentValue` −n is accepted on insert and applied as × (100 + n)/100 (−5 gives
  × 1.05); no Override is needed. Loading notes: [`attribute-based-price.md`](attribute-based-price.md) →
  Rules and limits.
- **Order in the waterfall:** list price, then the attribute-based uplift, then the bundle-based
  and volume discounts, each on the previous net, as the shipped phase order puts them
  ([`../procedure-anatomy-and-ordering.md`](../procedure-anatomy-and-ordering.md), phase 7).
  The 2026-11-16 run below reproduced it to the cent (list × uplift × bundle × volume).
- **Editing the root answer reprices.** A Place PATCH of only the root's `QuoteLineItemAttribute`
  (rules on) re-derived the child's attribute and repriced the child lines.

Measured again with a wider set-up [Measured: 2026-11-16, 264, scratch] (one org; names and
values illustrative):

- **Three children on two selling models.** Three children (one Term Defined Annual, two
  Evergreen Monthly) sat in one product component group, each with `string <Attr> =
  parent(<Attr>);` and no level, in a model that declares no group types. A fourth child in the
  same group, without the attribute, kept its list price.
- **Every answer value.** The attribute had three values: two with an adjustment row per
  product, one with none. A Place PATCH of only the root's answer, to each value in turn,
  re-derived every child's attribute and repriced the children in the same request. The value
  with no row priced at list. Every run: solver success, no error log.
- **A bundle-based row needs the parent's and root's selling models.** On the first run the
  uplift and the volume step applied, but the bundle discount didn't. The `BundleBasedAdjustment`
  row had its product selling model, parent and root bundle, but no `ParentProductSellingModelId`
  or `RootProductSellingModelId`. The shipped `Bundle_Based_Adjustment_Decision_Table` takes
  both as required `Equals` inputs, so the row never matched, with no error. Both fields are
  create-only (an update was refused, `INVALID_FIELD_FOR_INSERT_UPDATE`): insert a complete row,
  delete the incomplete one, and refresh the decision tables. Element detail:
  [`bundle-based-price.md`](bundle-based-price.md).
- **The copy beside sizing rules.** In a later build, the same `parent()` copy sat in one type
  with rules that size the bundle from other root answers. Every sizing case held, and the
  children carried the root's value in each. The children of a locked bundle took it too
  [Measured: 2026-11-16, 264, scratch, two orgs].
- **Reading the child attributes back.** Filter `QuoteLineItemAttribute` on
  `QuoteLineItemId IN (…)`. A filter through the relationship (`QuoteLineItem.QuoteId = …`)
  was refused in this run ("not yet supported by this sObject storage type"), and with
  `QuoteLineItem.Product2.*` in the same query another run's quote condition was silently
  dropped ([`asset-lifecycle-changes` → verification.md](../../../asset-lifecycle-changes/references/verification.md));
  which query shapes are refused isn't established.

## Route 2: Formula-Based Pricing reads a header tag

- A line formula reads the line's tags and the tags of its parent context nodes, header tags
  included ([`formula-based-pricing.md`](formula-based-pricing.md) → Placement, a [Platform behaviour, traced] note). The
  Help article for the element does not cover header tags [Help: ind.pricing_formula_based_pricing.htm].
- The answer has to be a header field mapped to a `SalesTransaction` node tag, the shape the shipped
  `PartnerAccount__c` tag uses (mapped from `Quote.PartnerAccountId`)
  [Repo: datasets/context_plans/PartnerAccount/contexts/partner_account.json]. A custom field must
  also be mapped into the context definition before a formula can read it
  ([`formula-based-pricing.md`](formula-based-pricing.md) → Rules and limits).
- Put the formula in a List Group whose filter keeps only the affected lines
  ([`list-group-and-list-operation.md`](list-group-and-list-operation.md)), write `NetUnitPrice`,
  and guard a null header value with `ISNULL` in the formula, or with an `IsNotNull` criterion in the List Group filter (the measured build used the filter criterion; a null header priced unchanged with no error [Measured: 2026-11-29, 264, fresh scratch]).

## Route 3: Price Adjustment Matrix over a custom table

- The element applies adjustments from custom decision tables whose criteria can be quote details,
  customer info or product attributes, linked to quote fields
  [Help: ind.pricing_add_the_price_adjustment_matrix_element.htm]. Recipe registration,
  single-row matching and refresh are in [`price-adjustment-matrix.md`](price-adjustment-matrix.md). Key the table on the
  climate zone and the product, so only the affected children match.
- The shipped PRM procedure already runs a Price Adjustment Matrix per line keyed on a header tag
  (`PartnerAccount__c`) [Repo: unpackaged/post_prm_pricing/expressionSetDefinition/RLM_PRM_DISTI_Pricing_Procedure.expressionSetDefinition-meta.xml] [Repo: datasets/context_plans/PartnerAccount/contexts/partner_account.json], so the
  climate zone can come from the header as in route 2. Keying on a line tag such as route 1's child
  attribute is marked [inferred] in that file.
- Choose this route when business users must maintain the uplifts as data.
- Measured live over an SObject-sourced table and over a CSV table built and filled in Setup. CSV rows
  loaded with the toolkit uploader returned none, because it posted them without a file-import version; the
  uploader now sends the version and its rows answer the lookup API (not re-priced through this route)
  ([`../../../decision-tables/references/authoring-and-data-model.md`](../../../decision-tables/references/authoring-and-data-model.md) → CSV Based tables).
  See [Open questions](#open-questions).

`AttributeAdjustmentMatrix` (Builder "Attribute Adjustment Price") is **unverified** for this:
it has no Help article and was never exercised
([`attribute-adjustment-matrix.md`](attribute-adjustment-matrix.md)).

## Open questions

- Routes 2 and 3 work on real quotes when the root answer is on a header field. Each was built as an overlay on
  a clone of the default pricing procedure with Revenue Settings pointed at the clone: a Quote Text field mapped
  into the sales transaction context as a `SalesTransaction` tag, a List Group filtered on the child's product and
  the header tag (with an `IsNotNull` guard), then a Formula (route 2) or a Price Adjustment Matrix keyed on the
  header tag and the product (route 3). After a header-only edit of the field (a sObject PATCH, not a Place PATCH), the lines did not reprice by
  themselves; Reprice All repriced them (a Place PATCH with `pricingPref` `Force` did too, see [`runtime-behavior.md`](../../../transaction-line-editor/references/runtime-behavior.md) section 4), and only the filtered child took the uplift (another child was unchanged; a header value with no matching row, or a blank one, priced at list with no error). The same
  quote under the default procedure priced at list [Measured: 2026-11-29, 264, fresh scratch, one org]. Route 3
  priced over an SObject-sourced zone + SKU decision table on two orgs: the uplift above on one, and on the other a
  saved quote (Place, `pricingPref` System, procedure set in Revenue Settings) priced an Override and a Percentage
  discount row [Measured: 2026-11-29, 264, fresh scratch, two orgs]. On the second org it also worked over a CSV table built and filled in Setup: on a saved
  quote (Place, `pricingPref` System, procedure set in Revenue Settings), a header value Hot and the child's SKU matched the row, and the bundle child priced × 1.05. A CSV table
  filled with the toolkit uploader matched nothing in the same request
  [Measured: 2026-11-29, 264, fresh scratch, one org]; its rows had no file-import version, which the uploader
  now sends [Measured: 264 scratch org, 2026-11-30]
  ([`../../../decision-tables/references/authoring-and-data-model.md`](../../../decision-tables/references/authoring-and-data-model.md) → CSV Based tables).
- How the root answer reaches the header: nothing in the 264 snapshot documents a copy, and the line attribute
  object allows no Apex trigger
  ([`../../../constraint-models/references/computed-attribute-and-setup.md`](../../../constraint-models/references/computed-attribute-and-setup.md)
  item 4; [`../../../constraint-models/references/configurator-behavior.md`](../../../constraint-models/references/configurator-behavior.md) →
  Triggers and derived values). A record-triggered flow on it was not tried; it is expected to be unavailable for
  the same reason [inferred]. [Open: whether Flow Builder offers `QuoteLineItemAttribute` as a
  record-triggered flow object] A synchronous copy built as an after-save
  trigger on `QuoteLineItem` read the root's answer and wrote it to the header field, which route 2 was keyed on.
  All through Place, on saved quotes [Measured: 2026-11-29, 264, fresh scratch, one org; route 2 only]:
  - A Place POST (`pricingPref` System, configuration Force, rules on) that created the bundle with the answer
    left the header blank.
  - A Place PATCH of only the root's answer (`pricingPref` System, configuration Force, rules on) set the header to
    the previous answer (it was blank after the POST).
  - After the first header-only Place PATCH with `pricingPref` `Force`, the header read the current answer and the
    child's price was unchanged; after the second, the child took the uplift.

  The first two bullets match the lag
  [`../../../constraint-models/references/computed-attribute-and-setup.md`](../../../constraint-models/references/computed-attribute-and-setup.md)
  records for flows on UI saves (2026-11-26 build) → *CML cannot write a custom context tag*: a before-save or
  synchronous after-save flow copied the previous save's value, and an async after-commit flow the current one. The
  Apex trigger measured here likely runs before the configurator writes the attribute rows for the same reason
  [inferred]. Two ways to get the answer onto the header: have the rep enter the
  header value, or copy it with an async after-commit `QuoteLineItem` flow. The second is untested for a header
  target: the measured flow wrote a field on the triggering line, and its recursion guard assumes that same record
  [inferred]. The third bullet is a different gap: the first Force reprice left the header on the current answer but the
  child at list, so that pricing likely read the header before the line trigger wrote it, and the uplift needed a
  second reprice [inferred]. [Open: build an async after-commit QuoteLineItem flow that writes the header; read the header after
  one save, then check whether one Force reprice gives the uplift] Route 3 reads the same header tag, so the same lag
  is expected [inferred].
- An uplift through a Price Adjustment Matrix: a row of type Percentage with value -5 was accepted and applied as
  x 1.05, the same convention as Attribute-Based Price [Measured: 2026-11-29, 264, fresh scratch]. An Override row
  set the net unit price to the row's value (Override 27,000 on a list of 30,000 priced 27,000, headless and on a
  saved quote placed with `pricingPref` System, procedure set in Revenue Settings; one matching row, Output Resolution off; under STACK an Override row errors, see [price-adjustment-matrix.md](./price-adjustment-matrix.md#rules-and-limits)) [Measured: 2026-11-29, 264, fresh scratch, one org; SObject-sourced table].
- Whether any element reads the root line's attribute directly from a child line.
