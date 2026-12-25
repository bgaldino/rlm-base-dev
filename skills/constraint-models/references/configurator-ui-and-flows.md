# Configurator UI and flows (264)

Depth behind the parent [SKILL.md](../SKILL.md). `[M]` = `[Measured: 2026-12-15 to 2026-12-16, 264.15.x (USA1016), ent-r1 harness build]`.

## Messages

- A message rule at Info severity shows behind an "Info (1)" tab; the message list opens on Errors.
  Card warning text is fixed; the reason shows only under the Warnings tab. [M]
- Help text is static catalog data. CML cannot set it. [M]
- A QLI validation-rule failure on configurator Save and Exit is a page toast that closes the modal
  and loses the edits. CML message rules stay in the Messages panel. [M]
- The post-pricing Apex hook (an Apex section on the quote's pricing plan) can raise a FAILED
  message that shows in the Messages panel and clears when the condition is raised. Redeploying CML
  goes through the constraint resource (deactivate, import, activate). [M]

## Flow properties

- The configurator flow carries `areMessagesFixed` (the repo flow sets it true), `disableProductNameEdit`
  (unset in the repo flow, so names stay editable), `layoutMode` (Compact resets on every open and
  does not persist), variant tabs or accordions, and `portion1/2SelectedFields`. A toggle bound to a
  property the flow does not pass through is dead; check the binding first. [M]
- **Read-only product names.** Per Help, a flow cloned from the default after Winter '27 shows product names read-only.
  To edit them, set the Read-Only Product Name flow attribute to false and give users edit access to Custom Product
  Name on the quote line and order product; only child product names are editable.
  [Help: `ind.product_configurator_make_product_names_editable`] The attribute is `disableProductNameEdit`. Set it explicitly:
  unset, the measured standard flow showed the edit pencil; set to true, a copy did not. [M]
- **Descriptions on option rows.** Standard mode opens the rows expanded with the description shown; Compact Mode
  collapses them, and expanding a row shows it. The root's description shows in both. [M]
- **Behave differently on an order.** `configuratorContext` carries `origin`, the object the configurator was opened from
  ("Quote", "Order"). [Help: `ind.product_configurator_flow_data_manager`,
  `ind.product_configurator_data_types_for_configurator_user_interface`] A cloned flow that branched on `origin` = Order
  and then on the order's `QuoteId` showed a no-save screen for orders made from a quote and the standard configurator
  for the source quote line and for an order created directly. Configure from Browse Catalogs on the locked order opened the no-save screen too.
  [Measured: 2026-12-14, 264.15.3 (USA1016), ent-r1 harness build] Branching on `origin` alone would also lock orders
  created directly. [inferred] The row menu's Configure action has no page or per-object setting that removes it
  [Platform behaviour, traced], so it stays visible and opens the locked screen.
- A pre-260 flow copy needs `areMessagesFixed` wired on Messages (Data Manager alone does nothing)
  plus the Header and Summary inputs per the shipped template. [M]
- Flow per product is by assignment record; a nested bundle uses the root's flow. Breadcrumbs
  `searchInfo` and probably the header price slot are gated by screen-component inputs [inferred], but the root header price
  stayed in all four flow variants tried, none with `showPrices` off [Measured: 2026-12-15, 264.15.3, ent-r1 harness build]. They are not flow input variables, since
  `configuratorContext` is the only `isInput` variable [Repo: force-app/main/default/flows/RLM_Product_Configurator_Flow.flow-meta.xml].
  Display Clone Option controls the Clone action. [M]
- Add and Select render rules, inline attributes (need `ConfigureDuringSale=Allowed`, read-only
  while unselected) and `CategorySequence` ordering: see
  [product-catalog-modeling](../../product-catalog-modeling/references/attributes-and-classifications.md).
  The line editor side panel does not honour `CategorySequence`; the configurator does. [M]
- Visual Builder "Import with Product Component Groups" defaults off. Off, the CML uses direct
  relations to the products. On, it uses group types with min and max 1. [M]
- The builders (`ruleBuilder.app`, `constraintBuilder.app`) are standalone apps with no exit;
  use browser Back or a new tab. [M]

## Dynamic Addition Flow (replaces the default add-products modal)

Assign a Product Configuration Flow with Assignment Type "Dynamic Addition Flow" to a
classification. One flow serves many classifications (the assignment object is a junction); a
classification with no assignment opens the default modal. [M]

1. An Apex controller lists the classification's products (Product Discovery or SOQL) with any
   columns and search fields.
2. A screen-flow LWC publishes `addedNodes` on the `lightning__productConfigurator_notification`
   channel. Each added line carries PricebookEntry, SellingModel, UnitPrice, Quantity and Product,
   plus a `QuoteLineRelationship` to the parent.
3. Pass any discovery context (`additionalContextData`) from the flow yourself.

Measured: priced lines persisted, and reconfigure of a saved quote with flow-added lines rendered
and saved. The default modal's column list is fixed. [M]

## Default Browse and Add modal

A purchasing option must be picked before a line prices and persists. A `ProductRelatedComponent`
`MinQuantity` of 0 is rejected. Browse Catalogs writes no catalog or category on the line; the
place-sales-transaction call (PST) is the extension point. [M]
