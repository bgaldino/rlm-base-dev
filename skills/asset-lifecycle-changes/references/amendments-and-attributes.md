# Asset Lifecycle Changes — Amendments, attributes, bundle components and constraints

> Sub-file of `skills/asset-lifecycle-changes/SKILL.md`. Full detail for Quick Rules 2, 3 and 7: what an amendment does to attributes and CML answers, what acts on a bundle's top-level asset, how rules behave on amendments, and linking a child's `AssetActionSource` row to its parent's.
> The numbered rules keep the numbers SKILL.md's Quick Rules cite.

## Rule 2: read attributes as well as prices

> The 2026-11-05 reset did not reproduce on current builds with node status present; blanking node status reproduces it [Measured: 2026-11-26, 264, ent-sb0 harness build; again 2026-12-27, 264, scratch, one org, on a bundle root and a standalone product]. An amendment with **order** output resets too on an org without the repo's `OrderItem` trigger: [Order output and saved answers](#order-output-and-saved-answers). See [cancel-swap-and-linking.md](cancel-swap-and-linking.md#attribute-reset-on-amendment-not-reproduced). The configurator also restores a reset attribute (same section).

2. **Read attributes as well as prices.** A quantity change on an amendment line, placed
   with configuration rules on (the UI's inline quantity edit did this on the 2026-11-05 build), reset the
   line's attributes to the product defaults. Activation keeps them on the asset, and the
   next amendment inherits them. The price stays right [Measured: 2026-11-05, 264, QuantumBit build]. Add
   quantity with `initiateAmendment` and `quantityChange`, which kept them. A current build with node status
   present did not reset (note above).
    - **Changing one CML answer on an amendment reset the others.** When a Place request on
      an amendment quote changed one root answer with rules on, every answer the request
      didn't change went back to its CML default on the solve, and the children those
      answers size came back as delta lines toward the defaults (negative in the measured
      runs, where the answers were above their defaults). Re-sending an answer at its current
      value didn't protect it: Place drops an unchanged value. A change to lines only, with
      no answer in the request, kept every answer [Measured: 2026-11-11, 264, fresh `ent-sb0`
      scratch org]; which line it edited isn't recorded. A quantity edit on the configured line itself, with a blank
      status, did reset its answers [Measured: 2026-12-27, 264, scratch, one org].
    - **Why:** the repo's quote-line trigger gives each amendment line the configurator node
      status from its source asset's action source rows (`AssetActionSource.RLM_ConstraintEngineNodeStatus__c`): the newest,
      by `ActionDate`, whose status lists attributes [Repo:
      `unpackaged/post_constraints/classes/RLM_ConstraintNodeStatusHandler.cls`]. Before 2026-12-27 it read the latest
      action's rows only, so a blank there gave a blank line. The node status
      records which answers the user set, not their values; with none on the root line, a
      solve that changes an answer treats every answer the request doesn't change as a
      default. An answer edit keeps the other answers only when those rows carry it.
      Activation fills them only when the context definition has an order-to-asset rule
      (`AssetActionSource` ⇐ `SalesTransactionItem` in `AssetToSalesTransactionMapping`), and
      never fills rows made from order product detail rows: the cancel-and-reprice pair an
      answer-change amendment writes on the root [Measured: 2026-11-11, 264, scratch org]. The missing
      status decides it: on the same assets the same edit kept the answers with the status and reset them without it, and
      kept them without it when rules were off [Measured: 2026-12-27, 264, scratch, one org]. That the 2026-11-05 builds had blank rows is
      [inferred].
    - **Why detail rows stay blank.** Activation writes one asset action source row per
      order line, or one per order line detail when the line has details; a detail-sourced
      row takes its quantity and prices from the detail, and its `ReferenceEntityItemId` is
      the detail's Id. Nothing in activation writes node status. A custom field reaches
      these rows only through the order-to-asset custom-field mapping: an item-sourced row
      reads the mapped tags on the line's node, a detail-sourced row reads only the mapped
      tags on the detail's own node. A rule mapping from the line therefore fills item rows
      and leaves detail rows blank, and no native step copies status from line to detail.
      This holds for any mapped custom tag, not just node status [Platform behaviour,
      traced]. An answer-change amendment reprices the line as a cancel-and-add pair, and the
      next amendment copies the saved status from the first row of the selected
      action-source set (the filtered set for an attribute-change amendment, all rows sorted
      by date for a normal renew); if that row is a detail-sourced row with no status, the status is
      blank and the answers reset. Which row sorts first wasn't verified [Platform behaviour,
      traced in part]. One measurement conflicts: on one org the field was empty on every
      row, item-sourced ones included, while the order line's was filled (verification.md).
      The trace expects item rows to fill when the rule exists, so the cause (detail rows
      only, a different field name, the rule or tag absent) isn't established: **Open**, a
      live check.
    - So the repo ships both halves: the
      rule in its context plan [Repo: `datasets/context_plans/ConstraintEngineNodeStatus`],
      and a before-insert trigger that fills a blank row from its order product, directly
      or through the detail row [Repo:
      `unpackaged/post_constraints/triggers/RLM_AssetActionSourceTrigger.trigger`]. With
      both, answers held through two answer-change amendments in a row on a fresh build
      [Measured: 2026-11-11, 264, fresh `ent-sb0` scratch org]. On another fresh build they
      held through three answer-change amendments, a line-only amendment and a renewal:
      after each activation every root asset action source row carried the node status,
      every answer at user status [Measured: 2026-11-17, 264, fresh `ent-sb0` scratch org].
      Configurator side: `constraint-models` → `quantities-from-attributes.md` → open item 12.
    - **Check and work around.** After every activation in a multi-step replay, read the
      root's asset action source rows (verification.md step 6). A row protects the answers only if its status **lists its
      attributes**: with the repo's handler any row will do, on an org with a trigger that reads only the latest action it must be on that
      one. Where none does, either restate every answer that differs from its CML default (in a second Place
      request after the reset, where it counts as a change), or before amending copy each
      row's node status from its order product (`ReferenceEntityItemId`, directly or
      through the detail row's `OrderItemId`). The reference item may be the order line or its detail row, and the
      platform doesn't copy node status between line-sourced and detail-sourced rows
      [Platform behaviour, traced]. **Check first that the org takes the write:** on every 264 scratch org checked that
      holds the manufacturing licenses, `AssetActionSource` was not updateable for an administrator (describe); on those without them it
      was [Measured: 2026-12-27, 264, five orgs]. Where it isn't updateable, restate the answers or fill the new quote or order lines instead. Blank rows are expected on an org built
      before the rule and trigger shipped, and on assets activated before they were
      deployed: the trigger acts only on new rows. On an org without the `OrderItem` trigger, the order product of an amendment
      with order output can be blank too: [Order output and saved answers](#order-output-and-saved-answers). Read every line's delta before ordering.

### Order output and saved answers

An amendment can output an order with no quote (`amendOutputType` Order). The platform makes its lines with a blank node status, so the repo
ships a second trigger, on `OrderItem`, which Help lists as a setup step
[Help: `ind.product_configurator_set_up_constraint_engine_prerequisites`]. Both triggers copy the asset's newest status that lists
attributes, passing over a blank row or an empty list; when no row lists any (a product without attributes), the newest status of any
kind [Repo: `unpackaged/post_constraints/classes/RLM_ConstraintNodeStatusHandler.cls`].

Same steps through the API on `QB-COMPLETE` (three root answers) and `QB-API` alone (one), sold at values other than the defaults. *Before*: only the
quote trigger, reading the latest action's rows. *After*: both triggers on the shared handler [Measured: 2026-12-27, 264, scratch, one org]:

| Step, order output | Before | After |
|---|---|---|
| Node status on the new lines | **Blank on every line** | Filled |
| Quantity 0 to 1, rules on | **Every answer on the edited line reset to its default**; activation wrote the defaults to the asset | Kept, through activation |
| One answer changed, rules on (bundle) | **The other two reset** | The other two kept |
| `quantityChange: 1` activated with no edit, then a quote amendment with a quantity edit | **Reset on the second amendment**: the asset's newest source row was blank | Kept |
| Rules-off order activated, then a quote amendment with a quantity edit (`QB-API`) | **Reset**: the newest row read `Changed` with an empty list | Kept |

- **An org without the `OrderItem` trigger gives no warning:** Place answers success. Use Quote output there, or copy each line's status onto `OrderItem`
  before the first edit from the asset's newest source row that lists its attributes, which kept them too.
- **Deploy the handler and both triggers, not an `OrderItem` trigger alone.** The handler passing over a blank or an empty list is what repairs an
  asset already amended by an order: two `QB-API` assets, one of each kind, kept their answers on a quote amendment. A trigger that reads
  only the latest action, as Help's does, doesn't.
- **Unchanged by the trigger:** a new sale, a quote-output amendment, and an order made from an amendment quote, which keeps the quote
  line's status even where the asset's differs.
- **A status that lists its attributes protects them, even at `Default` or `Engine`.** A Place of the order header alone, rules on,
  wrote such a status; a quantity edit and then an answer change kept the other answers.
- **Don't use Order output for a bundle with a usage product, trigger or not.** It "is currently not supported" for usage products and can make
  activation fail [Dev guide: `actions-obj-amend-assets`]. Here an unedited order was refused at activation with
  another message: "You can't make any other changes to the Asset … if it is being renewed or cancelled", naming the untouched
  `QB-DB` line (usage model type Anchor), though nothing was being renewed or cancelled. The same bundle without that child
  activated. That this message comes from the documented limit is [inferred]. An order whose bundle quantity was edited through
  Place did activate; that doesn't make the path supported.

**Renewals and cancellations with order output keep the answers too, with both triggers deployed.** Each new line carried the asset's status. A renewal kept
every answer through activation, unedited or after a quantity edit with rules on, and so did the next quote amendment. As a control, on one `QB-API`
renewal with the status blanked by hand first, the same edit reset `Type` from Gov to Flex. Cancellation orders activated, and the assets ended the day
before the cancel date. The bundle with its usage child `QB-DB` activated both as an unedited renewal order and as a cancellation order; Order output is
still documented as unsupported for usage products on an amendment [Measured: 2026-12-27, 264, scratch, one org, by API].

Not run: the order page in the browser, and a product whose attributes changed after its status was written (an older status lists the attributes as they were).

## Rule 3: amend, renew and cancel act on top-level assets

3. **Amend, renew and cancel act on top-level assets.** Help's amend, renew and cancel
   procedures each say to select a bundle's parent asset, not the child [Help:
   `ind.qocal_amend_assets`, `ind.qocal_renew_assets`, `ind.qocal_cancel_assets`].
   Cancelling or renewing a bundle component alone is refused: "the asset is a bundle
   component. Provide the top-level asset" [Measured: 2026-11-05, 264].
    - **Usage-based renewals.** To carry negotiated rates and grants into the renewal quote,
      set the asset's Pricing Source to Last Transaction before renewing; blank or catalog
      pricing gives active catalog rates and grants [Help: `ind.qocal_renew_assets`] (not
      measured here). Early renewal of usage-based assets needs a term-defined selling model
      (not one-time or evergreen) and the Revenue Cloud Advanced license without Billing
      [Help: `ind.qocal_renew_usage_based_assets_early`]. Every scratch shape in this repo has
      the Revenue Cloud Billing license [Repo: orgs/*.json], and on it usage-based assets can't be renewed early
      or late [Measured: 2026-11-29, 264, fresh default ent-sb0 build of 2026-11-26]:
      - An early renewal (Override Renewal Term with a start before the asset's end) is
        refused with "Renewal Not Allowed. Early renewal for usage-based assets on the org
        with the Agentforce Revenue Management Billing license aren't supported", from the
        Managed Assets viewer, `initiateRenewal` and the Connect renew resource alike. The
        Set Renewal Term dialog still offers Override Renewal Term; the refusal comes on
        submit.
      - Renewing an expired usage asset from any date later than the day after its end
        (past, today or future) is refused with "Expired assets for usage products can't be
        renewed while the Agentforce Revenue Management Billing add-on is enabled".
      - On-time renewal works through order activation. So does renewing an expired usage
        asset from the day after its lifecycle end date, even when that day is past. It
        appears to be treated as on time, since no zero-quantity state period was created
        [inferred].
      - A backdated renewal that starts before the asset's end is refused ("Operations with
        dates in the past aren't supported for usage-based products"). Once a usage asset has
        an activated future-dated renewal, a further renewal is refused ("The asset has a
        pending renewal…").
      - The `billing` flag doesn't change the license. A demo of early or late usage renewal
        needs an org without the Billing license, which no repo scratch shape provides
        (the TSO and TFID shapes' license mix was not checked).
    - **Removing a Term Defined component through an amendment of the top-level asset
      works.** Amend the root with `quantityChange` 0, then set the component line's `Quantity` to −n with a
      Place request, rules on. On an amendment quote `Quantity` is the delta, and
      `StartQuantity` and `EndQuantity` are the totals before and after. The component asset
      stays, with a 0 state period from the amendment date, a "Change / Downsells" action, and
      the credit in detail rows [Measured: 2026-11-11, 264, fresh `ent-sb0` scratch org]. Only
      a Term Defined component was removed; an evergreen component's credit on removal to 0 is
      **Open**; a partial reduction (one lot) is measured (Quick Rule 6).
    - **An optional component can be cancelled alone, inside an amendment of the top-level asset.** Uncheck it in
      the configurator, or through Place (measured with configuration `Skip` and a quantity of 1) set the component
      line's quote action to Cancel with quantity −n and the root's to Amend. After activation the component's asset had a "Cancel / Cancellations"
      action and ended the day before the change, its sibling was untouched, and the next amendment
      no longer listed it; the line carried a prorated credit. Without the Cancel action, −n on the line (or
      typing quantity 0 in the configurator) gives the downsell above: the asset stays at 0 and comes back on later amendments [Measured: 2026-12-13 to 2026-12-14, 264.15.3, ent-r1
      harness build; two-level bundle, optional Term Annual components]. A required component wasn't
      tried, nor was an evergreen one or one with children of its own. Sell such a component as its own
      line if it may need cancelling alone [inferred].
      Deleting the component's line from the amendment quote through Place writes no Cancel either [Measured: 2026-12-13, 264.15.3, ent-r1 harness build].
    - **Replacing one component with another** is a removal plus an add on the same amendment. The old component's asset goes to 0 at the
      amendment date and the new one is a new asset. A component minimum quantity of 1 raised a bundle validation warning on the -n line, and the
      order was refused; with the minimum blank (0 is refused) it went through [Measured: 2026-12-14, 264.15.3, ent-r1 harness build; by API,
      moving one product from the root to a nested bundle, so two different products weren't tried]. Expect no swap link between the two assets
      [inferred], so add your own lookup if reports need the pair.
    - `quantityChange` is the quantity to add to or reduce from the asset's existing
      quantity, and the amend inputs take no attribute values [Dev guide:
      `actions-obj-amend-assets`, `connect-requests-amend-input`]. On a bundle sized by a
      root attribute (locations, seats), "add 5 locations" is therefore not `quantityChange: 5`,
      which changes the root's own quantity and leaves the sizing attribute as it was.
    - **Changing the root's sizing answer on an amendment re-derives the children.** Amend
      the root with `quantityChange` 0, then set the answer with a Place request, rules on.
      Each CML-sized child came back as a delta line at its price. The root line took a
      cancel-and-reprice pair of detail rows at 0.00, so Help's cancel and reprice of an
      attribute amendment [Help: `ind.qocal_fdo_examples_of_amendment_types_and_results`]
      applied to the root line only. Activation wrote new state periods and
      "Change / Upsells" actions [Measured: 2026-11-11, 264, fresh `ent-sb0` scratch org].
      The cancel-and-reprice decision is made per line, from whether that line's own asset
      shows an attribute change, so a changed root can reprice while an unchanged child
      takes the plain delta path: expect mixed pricing shapes inside one bundle amendment.
      How a root answer change is mapped onto the child assets' attributes wasn't read
      [Platform behaviour, traced in part]. Quick Rule 2 has the reset of the other answers that comes with it.
    - An amendment that changes a component's plan or price is an amendment of the
      top-level asset too. Help describes a price amendment, which changes price without
      changing quantity, attributes or bundle configuration and works on bundles [Help:
      `ind.qocal_field_and_pricing_amendments`,
      `ind.qocal_field_and_price_amend_important_considerations`]. It does sit on a
      component's line: a new `UnitPrice` on the component line of a root amendment gave
      the quote action Amend / FieldAmendment, delta quantity 0, detail rows crediting each
      earlier lot at the old price and charging the full quantity at the new one, and, after
      activation, a new state period MRR and a "Change / Upsells" action [Measured:
      2026-11-11, 264, fresh `ent-sb0` scratch org]. **Only configuration `Force` priced a
      price change on a component line.** `Skip` saved the new `UnitPrice` but left the line
      No Change at total 0. `Skip` with a `QuoteAction` PATCH to Amend turned the line Amend,
      still with no detail rows and total 0, under System and then Force pricing. `Force`
      wrote the credit and charge rows; it also turned a sibling component at quantity 0 to
      Amend, with one 0.00 detail row (Quick Rule 7) [Measured: 2026-11-17, 264, fresh
      `ent-sb0` scratch org; two Evergreen component lines]. On a standalone monthly Evergreen line `Skip`
      also saved the price and left the line No Change, and `Force` priced it; no other configuration
      value was tried [Measured: 2026-12-14, 264.15.3, ent-r1 harness build]. A line that would have been No Change
      is promoted to Amend / FieldAmendment when a price or other mapped field differs from
      the latest state period's, checked only for assets with no attribute change; the
      priced result is a cancel-and-reprice pair with delta quantity 0 [Platform behaviour,
      traced in part]. Only line
      values are compared, so a change made only on the header (a payer, for example) leaves the lines No Change
      [Platform behaviour, traced in part]. To record one on the asset, hold it in a line field mapped to the state period and copy the header value to every
      amendment line [Open: build it and read the state period]. Legal Entity is already a supported line field [Help: `ind.qocal_field_and_price_amend_important_considerations`]. How the change's date relative to existing or future state periods
      (a renewal's start, say) affects which period it is compared with wasn't isolated. A plan held as a root answer moved all
      of the component's units when the answer changed; moving part of them was refused in
      a model whose component group allows one plan
      ([change-policy-mapping.md](change-policy-mapping.md)). A plan held as an attribute
      on the component's line is **Open**. A swap of a component asset is refused [Measured: 2026-11-26, 264, ent-sb0 harness build].

## Rule 7: constraints apply to amendments too

7. **Constraints apply to amendments too.** A rule such as "a premium add-on only with the top plan"
   decides the order in which changes can run. Test each change sequence with
   configuration rules on. Help warns that an amendment of a future-dated order with
   CML products "doesn't conform to all the rules" [Help:
   `ind.qocal_future_dated_order_amendments_important_considerations`].
    - The measured rules did run on future-dated amendments: refusals and re-derivation
      matched a current-dated amendment's [Measured: 2026-11-11, 264, fresh `ent-sb0`
      scratch org]. Still assert each refusal's message rather than trusting a pass.
    - A rule can remove a line without a message. Changing a root answer so that an
      optional add-on's requirement (the add-on has a lower bound of 0) no longer held
      removed the add-on on the amendment silently, with `configure` success and no error
      log [Measured: 2026-11-11, 264]. Read the deltas of an answer change for lines the rep
      didn't touch.
    - **Why it is silent.** A line the caller doesn't fix is only a candidate for the solve,
      not a built component. That is the solver's general mechanism; in a context definition
      that tracks node status, a line with user status (kept from an earlier rep entry) is a
      real component; whether New or Changed lines count at that point wasn't shown. A requirement rule fires only
      when its condition holds, and a violated condition counts as satisfied, so the solver
      can satisfy the rule by choosing add-on count 0 and not instantiating the candidate:
      the line vanishes from the result, which becomes deltas, with success and no message.
      The rule's own message appears only when the count can't reach 0: the line is a real
      component (user status on the line, a user-set descendant or attribute, or a
      read-only/asset relation; a Changed line has a fixed quantity, but whether it is a real
      component wasn't shown), or the relation's minimum is above 0. Lines sourced from
      assets are fixed and conflict instead of dropping. To make a rule refuse rather than
      remove, give the relation a minimum above zero or tie the add-on to the answer the
      other way. Exclude rules refuse with their own message when the condition holds at
      satisfy time and a matching line exists; they remove matching lines silently when
      propagation decides the condition true before that (order-dependent). Removal
      considers matching lines of any origin, but a fixed line was seen to conflict instead,
      so whether a user-set line can be removed this way wasn't established. In the line-form copy the measured
      refusal named another rule's message: a failure on a constraint with no message of its
      own reports the first rule that failed or related rules' messages (inferred, not
      traced). Which status Place assigns an amendment add-on line wasn't read [Platform
      behaviour, traced in part].
    - Edit amendment lines through Place with `configurationMethod: Force`, as the earlier
      measured runs did (on a bundle quote, where Force flips other lines, `Skip` plus a
      `QuoteAction` Amend edit is the route that stayed scoped to one line, but it also let an incomplete bundle through to an order; see below). On a No Change amendment line (`quantityChange` 0), `Skip` with a non-zero
      quantity was refused (`isSuccess` false, INVALID_INPUT "Specify 0 in Quantity of the
      Quote Line Item record with the action of type No Change") and the line was unchanged;
      `Skip` with 0 succeeded and changed nothing. `Force` accepted the same edit and turned
      the line's `QuoteAction.Type` from No Change to Amend (`Quantity` the delta,
      `EndQuantity` = `StartQuantity` + delta). `Force` with quantity 0 also turned it to
      Amend, so a Force PATCH on a No Change line you meant to leave alone makes it an Amend
      line. A sibling at quantity 0 that a `Force` price edit flipped to Amend (one 0.00
      detail row) was ordered and activated with no error, and its state period stayed 0
      [Measured: 2026-11-17, 264, fresh `ent-sb0` scratch org]; a line flipped
      with Skip plus the `QuoteAction` Amend edit was ordered and activated, see Quick Rule 6. `Skip` with a `QuoteAction` PATCH setting `Type` Amend in the same request
      accepted the edit with the same end state [Measured: 2026-11-12, 264, scratch; one
      standalone Term Defined asset, System pricing, configuration rules at default; single-line
      amendment quotes, so whether Force also changes No Change lines not in the PATCH was not
      measured on those quotes (bundle runs below)]. On a three-line bundle amendment quote (root and two components, all No Change),
      `Skip` with quantity 1 on the Evergreen component was refused the same way, and `Force` with
      quantity 1 on the Term Annual component turned that line and both siblings (root included) to
      Amend, while `Force` on the Evergreen component (a separate quote, a -2 edit) turned only that line and the root, and its order was refused because the quote carried a bundle-validation Warning log (the test bundle lacked a required group's child, a test-setup gap; that the Force run wrote the log is inferred, since Force runs the configurator). `Skip` plus the
      `QuoteAction` Amend PATCH on the Term Annual component turned only that line [Measured:
      2026-11-12, 264, scratch, one org; why Force flipped siblings differently by component
      is unknown]. A Force edit can therefore change lines you didn't touch. On that same
      incomplete bundle, the `Skip` plus `QuoteAction` quote was ordered and activated while the
      `Force` quote was refused [Measured: 2026-11-12, 264, scratch, one org], so `Skip` let an
      incomplete bundle through to an order, and CML-sized children may not be re-derived
      [inferred].
      Use it for line-only quantity edits and check rules and bundle validation separately.
      It doesn't price a `UnitPrice` change on a component line; use `Force` for that (Quick
      Rule 3). `Force` edits on a complete bundle (a component's quantity, a root answer, a
      component's price) were each ordered and activated [Measured: 2026-11-17, 264, fresh
      `ent-sb0` scratch org]. The message is a save-time quantity check that fires only while
      the action type is No Change and reads no configuration method; how `Force` changes the
      action type is not traced [Platform behaviour, traced in part]. On a new-business line
      `Force` and `Skip` both accepted non-zero edits and refused 0 (see constraint-models →
      quantities-from-attributes.md). Read every line's `QuoteAction.Type` back, not only the one you edited.
    - **A rule that counts a virtual container's lines needs those lines on the amendment.**
      Where the top-level lines were absent from a root-only amendment, the container's count
      rule fired (its message implied no matching lines) and logged an Error-severity entry,
      which blocks ordering (any configurator error-log row blocks ordering, Warning included;
      see change-policy-mapping.md; ordering wasn't attempted here). Amending the top-level assets at `quantityChange` 0 along with the
      root cleared it [Measured: 2026-11-12, 264, scratch org; one org]. The container counts
      only lines on the quote whose source matches the node it declares [Platform behaviour,
      traced]; that the added amendment lines bound to it is inferred from the cleared error,
      not read. Constraint side: `constraint-models`.
    - **The reverse, top-level lines without the root, raised no rule message.** An amendment of
      the top-level assets alone (one plan's line reduced, a new top-level line of the other
      plan added, no root) priced, ordered and activated with rules on, with 0 messages and no
      error log [Measured: 2026-11-12, 264, scratch, one org]. The container check that
      compares those lines with the root's answer didn't apply with no bundle on the quote, so
      those lines went unchecked [inferred, consistent with the no-bundle result in constraint-models]. A split rule that
      must hold on that path would need a quote-level validation that reads the assets (a
      custom build) [inferred].
    - **A root renewal carrying the held lines raised no rule message.** A renewal request for
      the root together with the container-held top-level evergreen support assets (they came
      back as "No Change" lines at quantity 0 with the assets untouched, Quick Rule 5) was
      ordered and activated with 0 messages and no error log [Measured: 2026-11-12, 264,
      scratch, one org]. A renewal of the root without the held lines wasn't run; by the
      root-only amendment result above, include them in the renewal request [inferred].
    - **A split line: add a line, do not raise the owned one.** On the manufacturing generator set model, whose
      generator type carries `@(split = true)` (each unit its own line), raising the quantity of an owned line with `quantityChange`
      was refused at `configure`: "Something went wrong while running configuration rules.Child already has a
      parent." (`PARENT_EXIST`). A second line of the product on the same amendment solved [Measured: 2026-12-26,
      264, scratch, one org]. Without the annotation the raise solved there, but a
      new line of quantity 2 was refused: see constraint-models →
      [A top-level line type that needed `split = true`](../../constraint-models/references/quantities-from-attributes.md#a-top-level-line-type-that-needed-split--true).

## Linking a child's source row to its parent's (custom lookups)

The standard fields on `AssetActionSource` hold the asset action, the originating order or work order line,
dates and amounts, and pricing and tax references; none points at a parent line's source row
[Dev guide: `sforce_api_objects_assetactionsource.htm`]. Bundle structure sits on the assets:
`Asset.ParentId` and `RootAssetId` give the hierarchy, and `AssetRelationship` relates assets
([domains/transactions.md](../../revenue-cloud-data-model/references/domains/transactions.md)). On the order, bundle
children link to their parent line through `OrderItem.ParentOrderItemId`
[Repo: `skills/txn-data-harness/references/contracts-sales-txn-order.md`]. The object accepts custom fields
[Repo: `unpackaged/post_constraints/objects/AssetActionSource/fields/RLM_ConstraintEngineNodeStatus__c.field-meta.xml`],
and a before-insert trigger can fill one at creation: that trigger already resolves `ReferenceEntityItemId` to
its `OrderItem`, through `OrderItemDetail.OrderItemId` when it holds a detail Id (Rule 2), but only for rows
whose node status is blank. The dev guide says "The fields can't be edited." and lists no `create()` or
`update()` call [Dev guide: `sforce_api_objects_assetactionsource.htm`], yet a backfill of a custom field on
existing rows was accepted (the write path is as M39 ran it)
[Measured: 2026-11-11, 264, fresh ent-sb0 scratch org; M39 in
[quantities-from-attributes.md](../../constraint-models/references/quantities-from-attributes.md#answers-on-an-amendment)],
so on that org both limits applied to the standard fields only [inferred]. On orgs with the manufacturing licenses the whole object was
not updateable for an administrator [Measured: 2026-12-27, 264, by describe on three scratch orgs]; the repo's
before-insert trigger still filled the field at activation there, on rows made from detail rows [Measured: 2026-12-27, 264, scratch, one org]. An after-insert trigger that updates rows inside the
activation transaction is untested. Which lookups the object takes is not in the Help or dev guide
[Open: on `AssetActionSource`, Setup > New Field > Lookup; record whether `OrderItem` and `AssetActionSource`
itself are in the related-to list (positive control: `Asset` appears), and whether a lookup to each saves].
Options until that is known, none measured:

- **Parent order line, stamped before insert.** Extend the before-insert trigger to resolve every row with a
  `ReferenceEntityItemId` to its order line the way it does now (directly, or through
  `OrderItemDetail.OrderItemId`), but outside its blank-node-status check, since rows the context rule fills
  would otherwise be skipped. Add `ParentOrderItemId` to its `OrderItem` query and copy it into a Text(18)
  field (a lookup to `OrderItem` if the check above allows one). The stamp needs no DML after insert; rows
  inserted before the trigger change stay unstamped and need a backfill. The parent's source rows are those
  whose resolved order line is that Id, not those whose raw `ReferenceEntityItemId` is, so stamp each row's
  own resolved line as well. Two queries joined in Apex, or a CRM Analytics recipe, can join them; SOQL and
  reports can't join on a Text field [inferred].
- **Direct source-row link.** A Text(18) Id or a self-lookup holding the parent's source row, filled by an
  after-insert trigger that finds that row in the same activation. It depends on the untested after-insert
  update; the Text form has no referential integrity and cannot be traversed in reports [inferred].
- **Asset level.** Walk the bundle with `Asset.ParentId` or `RootAssetId`, then join each asset's action and
  source rows by `AssetActionId` in a report or recipe [inferred].

[Open: deploy the before-insert stamp, run a bundle new sale and an amendment, and confirm each child source
row carries its parent order line's Id, including on an attribute-change amendment whose rows are
detail-sourced; then the same for the after-insert direct link.]

## Managed Asset Viewer: what an admin can change

- **Buttons.** One flow behind all three of Amend, Renew and Cancel is chosen for the org on the Revenue
  Settings page [Help: `ind.qocal_set_up_flow_for_managing_assets`], in the section named Set Up Flow for
  Managing Assets [Help: `ind.qocal_backdate_asset_transactions`]. The viewer properties the Help lists are
  the side panel and display columns [Help: `ind.qocal_set_up_asset_lifecycle_viewer`]; that those are all, so
  the button labels are fixed and no admin setting hides one, is [inferred]. Permission matrix: only Amend, Renew and
  Cancel have their own permission; Swap, Rollback and Transfer follow Amend. Withholding Cancel hides only Cancel;
  withholding Amend hides Amend and the actions menu; withholding all three empties the viewer with error toasts
  [Measured: 2026-12-16, 264.15.x, ent-r1 harness build]. A muting permission set in the role's group works like removing the set. Test non-admin roles with a
  copy of the role's permission-set group, not by editing the shared one. Repointing the Revenue Settings flow at a
  clone changes the modal's wording and screens, not the button label [Measured: 2026-12-16, 264.15.x, ent-r1 harness build]. A button shows only when the user
  has the matching permission, so withholding it hides the button per user [Platform behaviour, traced]. For
  cancel the viewer's check is the Cancel Assets permission [Platform behaviour, traced]; that the API and the
  invocable action are gated the same way, and that the other actions follow the same pattern, is [inferred]
  [Open: as a user without Cancel Assets, call the cancel Connect API and the invocable and read the error;
  repeat for Amend and Renew with their permissions withheld]. Swap is in the viewer's actions menu; Help calls
  Upgrade and Downgrade API-only [Help: `ind.qocal_swap_upgrade_downgrade_amendments`], but in this repo's build the
  viewer's flow, `RLM_ARC_Assets`, offers both and calls their actions
  ([backdated-asset-lifecycle.md](../../rlm-business-apis/references/backdated-asset-lifecycle.md#ui-path-rlm_arc_assets)).
- **Editing.** Users edit data in the viewer or in its side panel
  [Help: `ind.qocal_set_up_asset_lifecycle_viewer`]. The component properties in
  [Help: `ind.qocal_set_up_asset_lifecycle_viewer`] include none that makes chosen fields read-only for viewer
  users only [inferred]. Field-level security and validation rules apply to Asset as to any object [inferred].
  Whether order-to-asset writes respect field-level security is unproven [Open: set a custom Asset field
  read-only by field-level security for a standard user; check that inline edit and the side panel refuse it;
  then activate an order that fills it as that user].
- **Child rows.** Select the parent of a bundle, not a child [Help: `ind.qocal_amend_assets`]. The header
  checkbox selects only the assets loaded so far [Help: `ind.qocal_view_and_manage_assets`]. Whether it also
  ticks a bundle's children when expanded is unproven (see the Open below); ticked child rows are passed to
  the action unfiltered [Platform behaviour, traced]. Cancelling or renewing a component alone is refused
  [Measured: 2026-11-05 and 2026-11-26, 264] ([Quick Rule 3](../SKILL.md#quick-rules)). The flow can drop child
  rows before it calls the asset action [inferred] [Open: expand a bundle, tick the header, start Amend, and
  read what the flow receives and whether the action is refused].
- **Swap shape.** The swap group input takes a `swapAssets` list going out (`outGroup`) and one graph for what
  comes in (`inGroup`), whose `records` is a list of QuoteLineItem or OrderItem lines [Dev guide:
  `connect-requests-swap-group`]; the example swaps one for one, as does the Help example [Help:
  `ind.qocal_asset_swap_example`]. In the 264 schema `ReplacementGroupId` is on QuoteLineItem and OrderItem, a
  lookup to `QuoteLineGroup` or `OrderItemGroup` that is neither createable nor updateable [Repo:
  `scripts/erd/schema_diff/264-schema.json`], so the platform sets it: a one-for-one swap put the same value on both lines
  ([cancel-swap-and-linking.md](cancel-swap-and-linking.md#swaps)). The API also accepts
  several assets out and several lines in per group (same section).
