# Selling Models and Lifecycle Flags

> Sub-file of [`SKILL.md`](SKILL.md). Release 264. Read when choosing how a product is
> sold over time and which lifecycle flags it carries, and for product images (`DisplayUrl`). Proration *setup* is in
> [`../pricing-setup/proration-and-selling-models.md`](../pricing-setup/proration-and-selling-models.md);
> this file covers the modeling choice. Source tags follow the parent skill's convention.

## Choose the selling model from the pricing basis

Selling models are optional in PCM; a product can have several. [Help: ind.product_catalog_product_selling_model.htm] [Dev guide: sforce-api-objects-productsellingmodel.md]

| The charge… | `SellingModelType` | `PricingTerm` / `PricingTermUnit` | Lifecycle consequence |
|---|---|---|---|
| happens once (hardware, a setup fee, a course) | `OneTime` | must be null | **Cannot be renewed**: renewing a bundle with one-time children sets them to No Change, quantity 0. [Help: ind.qocal_asset_lifecycle_considerations.htm] |
| recurs for a contracted term with an end date | `TermDefined` | required, e.g. 1 Annual | Has an end date to renew against; `DoesAutoRenewAssetByDefault` copies to quote/order lines and then to assets. [Help: ind.product_catalog_create_a_product_selling_model.htm; ind.qocal_view_and_edit_orders.htm] |
| recurs until cancelled | `Evergreen` | required, e.g. 1 Months | No end date; cancel ends it. [Help: ind.product_catalog_product_selling_model.htm] |

`SellingModelType` defaults to `OneTime` and `Status` to `Draft`; a model cannot return to
Draft once Active or Inactive. [Dev guide: sforce-api-objects-productsellingmodel.md] [Repo: pricing-setup/proration-and-selling-models.md]

**Pricing basis.** The Subscription price element multiplies unit price × quantity ×
pricing term count; the Proration element supplies the count. So a list price is *per
pricing term unit*: a Term Annual model with 1 Annual prices per year. [Repo: pricing-setup/proration-and-selling-models.md]
Pick the term unit you want to quote in, not the billing frequency.

**Trade-off of offering several models on one product:** each model needs its own price
book entry per price book and currency, and a PBE's selling model cannot be changed once
set. More models, more PBEs, and more rows to keep in step. [Repo: pricing-setup/price-books.md]

## Product selling model options

`ProductSellingModelOption` is the junction that says "this product can be sold on this
model". [Dev guide: sforce-api-objects-productsellingmodeloption.md]

| Field | Use |
|---|---|
| `IsDefault` | At most one per product; optional |
| `ProrationPolicyId` | Term-defined and evergreen options only; with no policy a partial period is charged in full [Repo: pricing-setup/proration-and-selling-models.md → Troubleshooting] |
| `Minimum`, `Maximum`, `Increment` | Bounds and step for the subscription term, in pricing term units |

[Dev guide: sforce-api-objects-productsellingmodeloption.md] [Help: ind.product_catalog_assign_a_product_selling_model_to_a_product.htm]

`ProrationPolicyId` is create-only: an option first inserted without its policy keeps it
blank on reload. [Repo: [sfdmu-data-plans/reload-and-status-objects.md](../sfdmu-data-plans/reload-and-status-objects.md#reloading-a-plan-into-a-live-org) → *Reloading a Plan Into a Live Org*]

## Selling models inside bundles

`ProductRelatedComponent` carries `ParentSellingModelId` and `ChildSellingModelId`.
[Repo: scripts/ai/query_erd.py describe ProductRelatedComponent]

- **Configurable bundle:** do not set a component selling model. [Help: ind.product_catalog_product_relationships.htm]
- **New static bundle:** parent selling model None, and no component selling model. [Help: ind.product_catalog_add_components_to_a_static_product_bundle.htm]
  The shipped q3 plan's static bundle `CERT007` sets Term Annual as both parent and component
  selling model on its two children. [Repo: datasets/sfdmu/q3/en-US/q3-pcm/ProductRelatedComponent.csv]
  An insert of rows of that shape (static parent, both selling models set) was accepted when
  both products had their selling model options (an inactive test bundle on 2026-11-10; inactive
  and active test bundles on 2026-11-24), so the both-set case was not refused on insert
  [Measured: 2026-11-10, 264, existing org]
  [Measured: 2026-11-24, 264, fresh ent-sb0 scratch org] (see
  [Measured component rules](#measured-component-selling-model-rules)); `CERT007`'s own rows
  were not the ones inserted. The 2026-11-24 static test bundle (Evergreen Monthly root; One-Time and Term Annual children) priced, each child at 0 inside the bundle price, and its Place and `configure` calls returned no message [Measured: 2026-11-24, 264, fresh ent-sb0 scratch org] (see [Measured component rules](#measured-component-selling-model-rules)). A static kit with a Term Annual root invoiced each child on its own line, an included child as a 0.00 charge line ([bundles-and-cardinality.md](bundles-and-cardinality.md#static-kit-or-locked-configurable-bundle-when-children-recur)) [Measured: 2026-11-29, 264, fresh ent-sb0 scratch org]; [Open: invoice a static kit with an Evergreen root and one with a One-Time root, and read each child's invoice lines].
  Whether `CERT007`'s own matched Term Annual pairs price, order and renew correctly was not run (the equivalent shape on a test bundle was) [Open: load the plan's own rows on a fresh org, then price, order and renew a quote and read each line]; do not copy the pattern into a new model.
- **Bundle-based adjustments** need three selling models: the product's, its parent
  product's and its root bundle's. Help lists all three as prerequisites, and all three
  products must be in a price book. [Help: ind.pricing_create_bundle_based_adjustments.htm]
  See [Selling model of the bundle root](#selling-model-of-the-bundle-root).

Configurator validation of component selling models [Platform behaviour, traced in part]: for a Term Defined or Evergreen parent, each child must carry the **same** selling model and subscription term; a blank or different model, or a different term, draws a message. A parent model of None is treated as One Time: its children must then have no model or a One Time model, and term is not compared. In this step, a model on a line that is not one of that product's own options draws a message (a Term Defined line is also checked against the option's Minimum, Maximum and Increment). These are non-blocking messages on the configurator response. So a One Time (or no-model) root expects One Time (or no-model) children, and a term-based child under it draws a child selling-model mismatch message. [Platform behaviour, traced in part] The QuantumBit Starter bundle (One Time root, Term Annual child) is the shape the rule says would draw it, but it drew no message when measured (below); `CERT007` (Term Annual on both parent and children) matches the parent's model, so only a term difference could flag it, and it has not been checked live. A Term Defined root with Term Defined, Evergreen and One Time children, placed with rules on and then configured, drew no message and no error-log row [Measured: 2026-11-12, 264, scratch]. For the 2026-11-24 static test bundle ([below](#measured-component-selling-model-rules)), Place returned an empty `errorResponse`, a `configure` call returned no message, and no `RevenueTransactionErrorLog` row was written [Measured: 2026-11-24, 264, fresh ent-sb0 scratch org]. A configurable root with component rows that had no selling models placed with both children on their own models, and `configure` returned success with no message and no error-log row [Measured: 2026-11-26, 264, fresh ent-sb0 scratch org], so the traced mismatch message did not show on a configurable root either. Whether the step runs on the Place path at all was not traced. A configurable Term Annual root with a Term Monthly, a One-Time or a Term Annual child, and the Starter bundle (One Time root, Term Annual child), also drew no message through Place, `configure` and `createOrdersFromQuote`, and none of them blocked [Measured: 2026-11-28, 264, scratch]. So in every shape measured the message did not show and nothing blocked; no shape that draws it was found, so whether the step runs on the Place path, and whether the message would block, is untested [Open: on a repo build, place a configurable bundle by API with rules on, adding a child line whose selling model is not one of that child product's own options (the untested branch), then read the saved line's `ProductSellingModelId` (Place may refuse or change a model that is not one of the product's options before the configurator runs, so no message does not show the step ran), call `configure` and read the response messages and the error-log rows; the control is the same bundle with the child on its own option]. A configurable bundle also refuses a selling model on a component row at creation (the platform says the component selling model is unsupported for configurable product bundles); a static bundle accepts them [Measured: 2026-11-28, 264, scratch].

Children keep their **own** options, which may differ from the root's. In the QuantumBit
Starter bundle the root is One-Time while a maintenance child is Term Annual.
[Repo: datasets/sfdmu/qb/en-US/qb-pcm/ProductSellingModelOption.csv] How a mixed-model bundle
renews is measured for Term and Evergreen roots ([below](#selling-model-of-the-bundle-root)). A mid-term amendment raising a Term child by 1 got a prorated line from the amendment date to the root's end date under a Term root [Measured: 2026-11-26, 264, fresh ent-sb0 scratch org]; under an Evergreen root the line ran to the child's own term end [Measured: 2026-11-26, 264, fresh ent-sb0 scratch org]; One-Time, Evergreen and root lines stayed at 0 [Measured: 2026-11-26, 264, fresh ent-sb0 scratch org]. Other shapes [Open: repeat the amendment on a static kit of each other root and child mix and read the lines].

### Measured component selling-model rules

What an insert of a `ProductRelatedComponent` row did with `ParentSellingModelId` and
`ChildSellingModelId`, through the standard record API. Help only says not to select them
(above); this is what the platform enforced through API 68.0, with the Bundle to Bundle
Component Relationship type. First measured on an existing org (configurable parent a shipped
QuantumBit bundle; static parent a new, inactive test bundle)
[Measured: 2026-11-10, 264, existing org]. Repeated on 2026-11-24 on a fresh ent-sb0 build with new test products:
an inactive configurable bundle with one component group, an inactive static bundle and an
**active** static bundle (each child active when its parent was). Each row gave the same result
as on the existing org, on each parent of its type; the messages below are quoted from the
2026-11-24 run, every refusal with error `INVALID_INPUT`.
[Measured: 2026-11-24, 264, fresh ent-sb0 scratch org] The configurable-bundle refusal was also
seen on a scratch load ([`bundles-and-cardinality.md`](bundles-and-cardinality.md#quantity-scaling-and-lifecycle)).

| Parent product | Insert | Result |
|---|---|---|
| Configurable bundle (`ConfigureDuringSale` Allowed) | A parent selling model | Rejected (`INVALID_INPUT`, "The parent selling model is unsupported for configurable product bundles. Delete the parent selling model and try again.") |
| Configurable bundle | A component selling model | Rejected (`INVALID_INPUT`, "The component selling model is unsupported for configurable product bundles. Delete the component selling model and try again.") |
| Configurable bundle | Any row without a component group | Rejected (`INVALID_INPUT`, "Group is mandatory for configurable parent product.") |
| Static bundle (`ConfigureDuringSale` Not Allowed) | `IsDefaultComponent` false (or omitted, 2026-11-24 run) | Rejected (`INVALID_INPUT`, "Child component must be added by default for a Static Parent Product.") |
| Static bundle | One selling model set, the other blank | Rejected (`INVALID_INPUT`, "The parent and child product selling models must both have values or both be empty.") |
| Static bundle | Both set, a selling model option missing on either product | Rejected (`INVALID_INPUT`, "To create a Product Related Component, first add a product selling model option to the related product and product selling model.") |
| Static bundle | Both set, each product has the option | Accepted. |
| Static bundle | Both blank | Accepted. |

- **No type-compatibility check on insert.** An Evergreen parent with a One Time, a Term Defined or
  an Evergreen child was accepted once each product had the selling model option [Measured: 2026-11-10, 264, existing org]; on
  2026-11-24 the parent was Evergreen Monthly, with child selling models One-Time, Term Annual and Evergreen
  Monthly on one child product per parent [Measured: 2026-11-24, 264, fresh ent-sb0 scratch org]. A
  row with both models blank was also accepted. Being accepted on insert does not show that a
  mismatched pair is valid.
- **The 2026-11-24 static test bundle priced, and its `configure` call returned success with no
  message.** The 2026-11-24 static test bundle: Evergreen Monthly root; one child whose only
  option is One-Time and one whose only option is Term Annual; component rows set to those models
  (parent model Evergreen Monthly on both rows). It was active and built for this check, not
  reused from the insert tests. Prices: Standard Price Book; price book entries of 100 for the
  root (Evergreen Monthly), 50 for the One-Time child and 120 for the Term Annual child, and the
  quote lines' list prices read back as 100, 50 and 120. Inputs: Place Sales Transaction on a new quote with only the root
  line (quantity 1, `BillingFrequency` Monthly, which the Evergreen root line needed),
  `pricingPref: System`, `taxPref: Skip`, `configurationMethod: Force`, and configuration options
  `validateProductCatalog`, `validateAmendRenewCancel`, `executeConfigurationRules` and
  `addDefaultConfiguration` all true; then a `configure` call on the root line with
  `validateProductCatalog`, `validateAmendRenewCancel`, `executeConfigurationRules`,
  `addDefaultConfiguration`, `executePricing`, `returnProductCatalogData` and
  `qualifyAllProductsInTransaction` all true. Place returned `isSuccess: true` with an empty
  `errorResponse` and added both children, each on the child selling model of its row (the Term
  Annual line got a one-year term and billing frequency Annual), each linked to the root by a
  `QuoteLineRelationship` with pricing `IncludedInBundlePrice`. The quote priced
  (`CompletedWithPricing`) with the root at its price book entry and each child at 0; both
  component rows, inserted without `DoesBundlePriceIncludeChild`, stored that field as true (and
  `IsQuantityEditable` as false). The `configure` call returned `success: true`,
  `solverStatus: "success"`, no messages and a null `ValidationResult` on every line; no
  `RevenueTransactionErrorLog` row was written.
  [Measured: 2026-11-24, 264, fresh ent-sb0 scratch org]
  Follow-up runs: the active static bundle accepted `DoesBundlePriceIncludeChild` false and the children then priced at their price book entries [Measured: 2026-11-26, 264, fresh ent-sb0 scratch org], and no decision table went stale [Measured: 2026-11-26, 264, fresh ent-sb0 scratch org]; the static kit was ordered, activated and renewed [Measured: 2026-11-26, 264, fresh ent-sb0 scratch org]. [Open: invoice a static kit with an Evergreen root and one with a One-Time root, and read each child's invoice lines; only a Term Annual-root kit was invoiced, see above].
- **Several rows for one parent and child pair are allowed** (each with a different model pair;
  identical rows not tried). Four such rows coexisted [Measured: 2026-11-10, 264, existing org]; on 2026-11-24, four rows for one
  child under each static parent (Evergreen Monthly with One-Time, Term Annual or Evergreen
  Monthly, and both blank) [Measured: 2026-11-24, 264, fresh ent-sb0 scratch org].
- **The bulk product view repeats a child once per row.** `/connect/pcm/products/bulk` for the
  parent listed the child once for each row, and each entry's `productRelatedComponent` carried
  `parentSellingModelId` and `childSellingModelId` (omitted when blank). Its
  `productSellingModelOptions` lists the product's own options, not the component's model. So another row for the same parent and child pair shows up as another child entry in the view. On 2026-11-24 the bulk read of the inactive static parent listed its one child four times,
  once per row [Measured: 2026-11-24, 264, fresh ent-sb0 scratch org].

Do not add component selling models to a new model (see the DO NOT in SKILL.md). If an
existing plan already carries them, as `CERT007` does, load both selling model options before
the component row, and set both models or neither. Under a configurable
bundle, leave both blank and put the choice on the child's own options.

### Selling model of the bundle root

Before choosing the root's model, list each child the source names with how its charge
recurs (One Time, Term Defined or Evergreen), then check the source for these:

| If the source… | Then for the root |
|---|---|
| prices a child differently because it is sold inside this bundle | The root needs a selling model. Each Bundle Based Adjustment row carries `RootProductSellingModelId`, `ParentProductSellingModelId` and `ProductSellingModelId`, and the Bundle-Based Price element matches rows on the line's root and parent selling models. Help's worked example uses One Time for all three; a Term Defined Annual root, parent and child also priced the child [Measured: 2026-11-11, 264, scratch]. [Help: ind.pricing_create_bundle_based_adjustments.htm; ind.pricing_calculate_bundle_based_discounts.htm] [Repo: scripts/ai/query_erd.py describe BundleBasedAdjustment] |
| renews the bundle as a unit | A One Time root does not renew: renewing a bundle sets its one-time products to No Change, quantity 0. [Help: ind.qocal_asset_lifecycle_considerations.htm] A one-time root with an evergreen component renewed as a $0 quote with quantity 0 on every line ([`asset-lifecycle-changes` Quick Rule 5](../asset-lifecycle-changes/SKILL.md#quick-rules)); that skill models a renewable commitment as Term Defined. |
| ramps the bundle, or renews it early | Early renewal of ramped assets takes a term-defined bundle whose children are all term-defined: a ramped bundle renewed early cannot contain one-time or evergreen child assets. [Help: ind.qocal_early_renewal_of_ramped_assets.htm] Measured amend limits for mixed children are in [`../ramped-quotes/bundle-children-lifecycle.md`](../ramped-quotes/bundle-children-lifecycle.md#amend-and-cancel-limitation). |

One Time children renew as No Change, quantity 0, whatever the root's model. [Help: ind.qocal_asset_lifecycle_considerations.htm]
Early renewal of a usage-based asset needs a Term Defined selling model; it is not available for One Time or Evergreen. [Help: ind.qocal_renew_usage_based_assets_early.htm] It is also refused on an org with the Revenue Cloud Billing license, which every repo scratch shape has [Measured: 2026-11-29, 264, fresh scratch] ([`asset-lifecycle-changes/amendments-and-attributes.md`](../asset-lifecycle-changes/amendments-and-attributes.md)).
No snapshot article says how a Term Defined or Evergreen root renews its Evergreen
children. One shape is measured, a locked configurable bundle with a Term Defined root: its
Evergreen child came through at quantity 0 ([`bundles-and-cardinality.md`](bundles-and-cardinality.md#static-kit-or-locked-configurable-bundle-when-children-recur)).
A Term root renewed root 1, Term child 1, One-Time child 0, Evergreen child 0 [Measured: 2026-11-26, 264, fresh ent-sb0 scratch org]. An Evergreen root renewed 0, with its Evergreen and One-Time children 0 [Measured: 2026-11-26, 264, fresh ent-sb0 scratch org] and its Term child 1 [Measured: 2026-11-26, 264, fresh ent-sb0 scratch org] (the Term child renews though the root does not; on the Evergreen-root static kit its renewal total was 0 [Measured: 2026-11-26, 264, fresh ent-sb0 scratch org]); other bundle shapes [Open: renew a static kit of each other root and child selling-model mix and read the quantities]. Help's ramp-deal considerations list mixed root/child shapes
(a term-defined parent with one-time or evergreen children; "a one-time evergreen parent,
and a term-defined child"), but the snapshot drops the column that marks which are supported
[Help: ind.qocal_considerations_ramp_deals.htm]. Measured on group ramps built in the quote UI: a configurable bundle with Term Annual, Evergreen and One-Time children carried every child in every segment with ramp identity [Measured: 2026-11-11, 264, fresh ent-sb0 scratch orgs] ([`../ramped-quotes/bundle-children-lifecycle.md`](../ramped-quotes/bundle-children-lifecycle.md#what-a-ui-built-bundle-ramp-carries)); on 2026-11-29, on a second fresh scratch org, a different, shipped model-referenced bundle (`QB-COMPLETE`, an editable One-Time child, no Evergreen child) stamped the same way, which settles it only in part (below). Built by API, a one-time or evergreen child added with `AddProducts` got no ramp identity, so an API-built shape is not evidence of ramp support. An API-built Quantity Scale Method Proportional shape ramped but its amend returned a 500 ([`../ramped-quotes/bundle-children-lifecycle.md`](../ramped-quotes/bundle-children-lifecycle.md#amend-and-cancel-limitation)). A group-ramped bundle with one-time or evergreen products refuses early renewal, so early renewal is not a check for Term-root shapes [Help: ind.qocal_early_renewal_of_ramped_assets.htm] ([`../ramped-quotes/bundle-children-lifecycle.md`](../ramped-quotes/bundle-children-lifecycle.md#renewal)). A component row inserted by REST stores a Quantity Scale Method only when its quantity is not editable: with `IsQuantityEditable` false, blank was stored as Proportional and Constant or Proportional as sent; with it true, the stored value was blank whatever was sent, Constant and Proportional included [Measured: 2026-11-29, 264, fresh scratch]. So, through a REST insert, a Constant or Proportional shape needs a non-editable quantity, and blank (Help's None) needs an editable one [inferred]; the PCM UI was not checked, and Help describes Proportional as editable with Allow quantity changes on [Help: ind.product_catalog_product_relationships.htm]. Built in the quote UI on a 3-year Annual group ramp (Browse Catalogs from segment 1, *Current and Subsequent Segments*), every bundle shape put its root and all its children in every segment: a One-Time root, an Evergreen root, a nested bundle, and Term roots whose One-Time or Evergreen children mixed a blank (editable) row with Constant and Proportional rows. No line, root or child, got a `RampIdentifier` or `SegmentIdentifier`. A simple Term product with `CanRamp` true added the same way was stamped in every segment. The four shipped QB products with `CanRamp` true are those with `ProductRampSegment` rows; `CanRamp` was not writable, and the platform refused a ramp segment on a bundle ("You can associate only simple products with ramp segments.") and on a One-Time or Evergreen product ("You can associate a product ramp segment only with term-defined product selling model."). A rampable child (`CanRamp` true) inside a bundle did not get the bundle stamped [Measured: 2026-11-29, 264, fresh scratch; one org; bundles with no constraint model]. Ordered and activated, each segment's lines became separate assets with one state period each (One-Time and Evergreen ones open-ended, so an Evergreen root became one open-ended asset per segment). Each segment's root then amended (+1) and cancelled without error when dated inside its own period; a date outside it was refused ("... doesn't have an associated asset state period"). On the +1 amendment, Proportional children moved with the root, the nested bundle's children included, and Constant and blank (editable) children did not; a cancellation took every child out with the root. None hit the API-built amend 500 [Measured: 2026-11-29, 264, fresh scratch; one org]. So these shapes were supported only as repeated, unlinked bundles per segment, not as ramped lines [inferred]. On a second fresh scratch org, `CanRamp` did not decide stamping: simple Term products with `CanRamp` false were stamped through the same dialog. A Term root with editable Term and One-Time children, and the model-referenced `QB-COMPLETE` (editable One-Time child), were stamped in every segment, One-Time children included; a Term root with both a Term and a One-Time child non-editable (stored Proportional) was not. The shapes that separate the child's selling model are two single-child Term roots: one whose only child was a non-editable (stored Proportional) One-Time child was not stamped, and one whose only child was a non-editable (stored Proportional) Term child was [Measured: 2026-11-29, 264, second fresh scratch] ([`../ramped-quotes/ui-group-ramp.md`](../ramped-quotes/ui-group-ramp.md), step 4). So a non-editable (stored Proportional) One-Time child is enough to leave a Term-root bundle unstamped [inferred]; a REST insert stores Proportional whenever the quantity is not editable, so whether the scale method or the fixed quantity does it is not separable, and whether an editable One-Time child alone stamps was not separated. The One-Time and Evergreen roots above had only non-editable children (unstamped on both orgs), and the Term root with Evergreen children had Constant and Proportional ones beside an editable one; that a non-term root alone, or a non-editable Evergreen child, leaves a bundle unstamped is inferred from those shapes [inferred] [Open: build a One-Time root and an Evergreen root with editable children, a Term root with only an editable One-Time child, and Term roots with only a non-editable and only an editable Evergreen child, and read the ramp identifiers; build component rows in the PCM UI (an editable Proportional row, or a non-editable blank one if the UI allows it) to separate the scale method from the fixed quantity]. Early renewal of the One-Time and Evergreen root ramps (all children non-editable, stored Proportional): a ramped early renewal of segment 1's root was refused with the platform's "group ramped bundle containing evergreen or one-time products" message, though no line carried ramp identity; a plain early renewal went through (renewal quote created, not ordered), the root and its One-Time and Evergreen children at No Change, quantity 0, and the Term child renewed [Measured: 2026-11-29, 264, second fresh scratch] ([`../ramped-quotes/bundle-children-lifecycle.md`](../ramped-quotes/bundle-children-lifecycle.md#renewal)). Line ramps take no bundle products [Help: ind.qocal_considerations_ramp_deals.htm], so a line-ramp test says nothing about these shapes.

A bundle-based adjustment under a new static bundle (One-Time root, Term Annual child, component row with no selling models): a row that left the parent and root selling models blank did not apply, and the child priced at list. A row carrying the parent and root selling model that matched the root line (One-Time) applied, and a 10 percent adjustment took the child from 200 to 180 [Measured: 2026-11-28, 264, scratch]. The shipped `Bundle_Based_Adjustment_Decision_Table` takes the parent and root selling models as required `Equals` inputs, so a row without them never matched, with no error ([`../pricing-procedures/elements/root-answer-child-price.md`](../pricing-procedures/elements/root-answer-child-price.md)); that explains the blank-row miss. Give a bundle-based adjustment row the parent and root selling models of the lines it should match.

## Ramps

`Product2.CanRamp` and `ProductRampSegment` model per-period price and volume. Only static or
configurable **simple** products can have ramp segments; the segment needs a term-defined
selling model on the product; one segment per segment type per product; Ramp Deals for
Lines must be on. [Help: ind.product_catalog_product_ramp_segments.htm] Ramped products
cannot be added to a quote or order on a contract flagged for cotermination. [Help: ind.qocal_coterminate_contract_important_considerations.htm]
Group ramps on quotes are the `ramped-quotes` skill.

## `IsAssetizable`

"Select Is Assetizable if the product instance must persist and become a customer asset
after the customer purchases it." Default `true`. **On a bundle root, the root's value
applies to every child**, whatever the child's own flag. [Help: ind.product_catalog_create_bundled_products.htm; ind.product_catalog_create_simple_products.htm]

| Set true when… | Set false when… |
|---|---|
| The customer will amend, renew, cancel, transfer or swap it later | It is consumed once and has no ongoing state (a one-off fee) |
| Usage grants hang off it (anchor and pack products create entitlement buckets after assetization) | Nothing downstream reads its asset |

On order activation the root's flag decides: a non-assetizable component under an assetizable root still becomes an asset and gets lifecycle actions like its siblings; amend, renew and cancel set the flag true on the items they touch. [Platform behaviour, traced in part] A live run confirmed the root decides in both directions: an assetizable root made its non-assetizable child an asset that appeared on the renewal and the root amendment [Measured: 2026-11-26, 264, fresh ent-sb0 scratch org], and a non-assetizable root produced no asset for any line, including an assetizable child [Measured: 2026-11-26, 264, fresh ent-sb0 scratch org]. To keep a component out of the asset base, sell it as a separate line, not a bundle child. A standalone non-assetizable product creates no asset.

Amend, renew and cancel act on assets. [Help: ind.qocal_asset_lifecycle.htm] So a product
that never becomes an asset has no asset to amend or renew (inferred; true of a standalone product, not of a child of an assetizable root). Usage buckets are
created after the pack is bought and assetized. [Help: ind.qocal_understanding_rate_on_packs.htm]
A technical (fulfillment) product marked assetizable, with a Custom decomposition scope, needs
an assetizable custom fulfillment scope configuration. [Help: ind.dro_creating_a_technical_product.htm]

**Trade-off:** `true` everywhere is the safe default for lifecycle, at the cost of asset
rows for things nobody amends. Because the root wins, a bundle that mixes one-off and
ongoing children cannot make only some children assetizable; split the one-off part out, or
accept assets for it. (The QuantumBit plan has 161 assetizable and 153 non-assetizable
products. [Repo: datasets/sfdmu/qb/en-US/qb-pcm/Product2.csv])

## `IsSoldOnlyWithOtherProds`

Help: select *Sell only with other products* "if you can only sell this product when it's
combined with other products". [Help: ind.product_catalog_create_simple_products.htm] The
flag is exposed on product representations returned by the catalog APIs.
[Dev guide: apex-class-runtime-industries-cpq-productdetailsrepresentation.md]

Help does not say what enforces it. Three write paths refuse, each on its own object: (1) assigning a category to a product whose flag is true (insert or update of the product-category link; a link with no category is not refused); (2) setting the flag from false to true on a product that already has a category assignment (a non-specific input error; true to false is never checked); (3) a Product Set with the flag true. [Platform behaviour, traced] No refusal was found when the flagged product is added as a bundle component, or in Place, quote-to-order or activation, where the flag is only read into product details [Platform behaviour, traced in part]; a live run found none (below). The flag is also returned to catalog API clients, which may filter on it. Treat it as a catalog-hygiene flag, not a reliable sales rule. Measured [Measured: 2026-11-11, 264, fresh ent-sb0 scratch org]:

| Step | Result |
|---|---|
| Assign it to a catalog category | **Refused**: `INVALID_OPERATION`, "This product can't be assigned to the category because the Sell only with other products checkbox is selected on the product." |
| Product Discovery search; the line editor's Quick Add search | Not found |
| Make it a bundle component | Accepted |
| Place it alone on a quote (rules on, `validateProductCatalog: true`), then order and activate | All accepted |

**Modeling advice:** set the flag, make the add-on a bundle component, and keep it out of
categories (the platform requires that). To make "only with X" real, require it through a bundle
component or add your own check: a configuration rule, or a trigger (a validation rule can't; see below): the
refusals found are all on catalog writes (category assignment, switching the flag on for a product that already has a category, a Product Set); none was found at sale time.
A quote line validation rule can't tell a bundle child from a standalone line: `ParentQuoteLineItemId` can't be read in a formula, and a rule on insert saw the engine's own children without
it. The rule refused those children; limiting it to update let a standalone line through. An after-insert trigger on `QuoteLineItem` that looks
for the bundle's root line on the same quote refused a standalone line while Place still placed bundles; Place
returned `FIELD_CUSTOM_VALIDATION_EXCEPTION` with its message [Measured: 2026-11-16, 264, scratch]. The trigger checks the
quote, not the line, so a quote that already holds the root passes a standalone line, and removing the root afterward leaves the line standalone, since the trigger runs only when the line is inserted. [inferred]

Search hides a flagged product that has no category, and an unflagged product with no category is hidden the same way, so the missing category explains the hiding and the flag was not shown to filter search [Measured: 2026-11-26, 264, fresh ent-sb0 scratch org]. The searches were with and without a catalog id and by text, and the category listing hid the same products [Measured: 2026-11-26, 264, fresh ent-sb0 scratch org]. With the companion cancelled, the flagged asset alone amended (+1) with no refusal [Measured: 2026-11-26, 264, fresh ent-sb0 scratch org] and renewed with no refusal [Measured: 2026-11-26, 264, fresh ent-sb0 scratch org]. Get Product returned the flagged and the unflagged products, flag included [Measured: 2026-11-26, 264, fresh ent-sb0 scratch org]. The
QuantumBit plan sets the flag on no product. [Repo: datasets/sfdmu/qb/en-US/qb-pcm/Product2.csv]

## Other lifecycle fields on `Product2`

| Field | Decision | Owner skill |
|---|---|---|
| `UsageModelType` | Anchor (main subscription), Pack (add-on that grants usage), or a commitment type. Help lists one Commit value; the dev guide lists Monetary, Quantity and Token commitments, and `usage-consumption` names the API values. [Help: ind.product_catalog_create_simple_products.htm] [Dev guide: usage-management-fields-on-product2.md] | `usage-consumption` |
| `DecompositionScope`, `FulfillmentQtyCalcMethod` | How many fulfillment lines; Always One vs Aggregate. [Help: ind.product_catalog_create_simple_products.htm] | `dro-plans` |
| `AvailabilityDate`, `DiscontinuedDate`, `EndOfLifeDate` | No enforcement; measured (see note below) | see note below |

**Help describes the end dates in opposite ways.** The simple-product article ties
`DiscontinuedDate` to sale and `EndOfLifeDate` to support; the bundled-product article says
the reverse.
[Help: ind.product_catalog_create_simple_products.htm;
ind.product_catalog_create_bundled_products.htm]
Availability, discontinued and end-of-life dates are returned with product data and must be in
the order availability <= discontinued <= end of life, but no date stopped
browsing: products with a past Discontinued date, a past End of Life date and a future Availability date were found by search and the category listing [Measured: 2026-11-26, 264, fresh ent-sb0 scratch org]. They were placed, ordered and activated into assets [Measured: 2026-11-26, 264, fresh ent-sb0 scratch org]. With all three dates in the past, an amendment (+1) was ordered and activated and a renewal ordered [Measured: 2026-11-26, 264, fresh ent-sb0 scratch org]. The save check refuses Discontinued after End of Life and Availability after Discontinued (`FIELD_INTEGRITY_EXCEPTION`) [Measured: 2026-11-26, 264, fresh ent-sb0 scratch org]. The three fields have no inline help text [Measured: 2026-11-26, 264, fresh ent-sb0 scratch org]. Treat them as informational and
use `IsActive` or a rule if a product must be blocked.

### Product images

`Product2.DisplayUrl` holds the image shown for a product, and Connect product responses return it
as `displayUrl`. [Dev guide: connect-responses-recommended-products-output.md,
connect-responses-guided-selection-output.md, connect-responses-configurator-product-catalog-output.md]
In this repo:

- **QuantumBit uses static-resource paths.** The qb plan stores `/resource/<name>`,
  with the files shipped as static resources in two places: most in
  `unpackaged/post_quantumbit/staticresources/`, and six (`powersupply`, `liquidcooler`,
  `nvexpand`, `RAIDController`, `cacheboost`, `cpuheatsink`) in
  `force-app/main/default/staticresources/`. A product with no art of its own points at one
  shared logo, and most do. Every path names a resource that ships in one of the two places;
  point a product at an existing image rather than at a name that does not ship
  (`PROD-455868158` reuses `powerswerve`). [Repo:
  datasets/sfdmu/qb/en-US/qb-pcm/Product2.csv; unpackaged/post_quantumbit/staticresources/;
  force-app/main/default/staticresources/] An org built with `qb` on before that fix
  keeps `/resource/omniserver`, which does not resolve, on `PROD-455868158`. Fix that one record:
  `sf data update record --sobject Product2 --where "StockKeepingUnit='PROD-455868158'" --values "DisplayUrl=/resource/powerswerve" --target-org <sf_alias>`
  [Measured: 2026-11-25, 264, existing org]. No follow-up step is needed: a `DisplayUrl` change
  made this way, with no search-index rebuild, showed at once on Browse Catalogs cards and in the
  configurator header (`PROD-455868158` on a qb org; `LLMCERT001` and `CERT007` on a q3 org)
  [Measured: 2026-11-24, 264, fresh ent-sb0 scratch org]. Reloading qb-pcm also works, but its Upsert resets
  every qb-pcm record to the plan's values, overwriting edits made on the org; after a reload, run
  [`catalogs-and-loading.md`](catalogs-and-loading.md) step 6 (the `refresh_all_decision_tables`
  flow, then `rebuild_search_index`).
- **Keep `DisplayUrl` in the product plan's own `Product2.csv`.** An image-only plan that ran
  after the product plan blanked the images whenever the product plan was reloaded alone; the
  URLs now live in the product CSV. [Repo: datasets/sfdmu/qb/en-US/qb-pcm/README.md]
- **Deploy the resource before the plan that points at it.** `prepare_rlm_org` deploys
  `force-app` (`deploy_full`, step 5) and the QuantumBit metadata (`prepare_quantumbit`, step 7)
  before the product plan (`prepare_product_data`, step 8), so the paths resolve when the first
  quote opens. Both flags default on, but the `post_quantumbit` resources (all but the six in
  `force-app`) deploy only when `quantumbit` is on, while the qb product plan loads when `qb` is on;
  a build with `qb` on and `quantumbit` off loads paths whose resources were never deployed. A new image is two changes in one PR: the resource,
  and the CSV row. [Repo: cumulusci.yml, prepare_rlm_org steps 5, 7 and 8]
- **Decide the fallback on purpose.** Choose a shared placeholder for products without art,
  or accept a blank; do not leave the choice to whichever rows were filled in.
- **The q3 plan uses one shipped placeholder for every product.** All 78 rows of
  `datasets/sfdmu/q3/en-US/q3-pcm/Product2.csv` point at `/resource/RLM_product_placeholder`, a
  neutral image in `force-app/main/default/staticresources/`, so q3 follows the rule above: one
  deliberate fallback, not a split by whichever rows happened to have an address. Half of them
  used to hotlink third-party hosts, which break without notice and which the repo has no license
  to use; do not reintroduce such addresses. The dev guide's example responses still show
  external `https` addresses. An org built with `quantumbit` on before that change (most qb
  builds too) keeps the 16 `img-src` trusted sites added for those hosts until they are removed
  in Setup → Trusted URLs; the list is in `datasets/sfdmu/q3/en-US/q3-pcm/README.md`. Remove
  them only after that org's q3 `DisplayUrl` values point at the placeholder: removed first, the
  q3 images that still use those hosts disappear without an error (the fallback below). An org
  where the q3-pcm plan was never loaded can delete the 16 sites at once.
- **An external `https` address loads only from an allowed host.** In Lightning, the page's
  `img-src` policy is the org's `img-src` CSP Trusted Sites plus Salesforce's built-in list
  (`*.ctfassets.net`, `*.cloudinary.com`, `*.salesforce.com`, `*.force.com` and others), with no
  `https:` wildcard; a host in neither is blocked by the browser. Method: the policy was read off
  a Lightning Product2 record page in Chrome, and each address was loaded in that page as a test
  image (`new Image()` with a `securitypolicyviolation` listener): `images.ctfassets.net` loaded
  with no trusted site, a `gstatic` host loaded through its trusted site (deployed by the build
  of that day; the repo no longer ships it, so a fresh build has none), and hosts in neither list
  were blocked. A record page does not render the product image itself; its Details tab
  shows `DisplayUrl` as text. [Measured: 2026-11-24, 264, fresh ent-sb0 scratch org] So ship
  images as static resources rather than adding a trusted site per host.
- **Catalog cards and the configurator header follow the same rule, and fail silently.** Browse
  Catalogs product cards and the configurator header render `DisplayUrl`; an allowed host
  (`images.ctfassets.net` with no trusted site) and a static resource (`/resource/powerswerve`,
  `/resource/RLM_product_placeholder`) both render. A host outside `img-src` shows no error: the
  card falls back to Salesforce's own `/img/industriesCpq/plp-image-placeholder.svg`, the image a
  blank `DisplayUrl` gets, and the configurator leaves the image block out. Seen on test quotes in
  Chrome. [Measured: 2026-11-24, 264, fresh ent-sb0 scratch org] So a bad or disallowed external `DisplayUrl` goes
  unnoticed in a demo until someone looks for the picture.

In the qb plan, all but one of the 314 products carry a `DisplayUrl`, in 53 distinct values,
and one logo covers 220 of them. [Repo: datasets/sfdmu/qb/en-US/qb-pcm/Product2.csv]
