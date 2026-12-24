# Procedure plans and overlays

> Sub-file of `skills/pricing-wiring/SKILL.md`. Plan concepts, orchestration setting, what a plan
> runs: [`../../pricing-procedures/references/operations-and-troubleshooting.md`](../../pricing-procedures/references/operations-and-troubleshooting.md).

## Overlay contract

Repo examples: `tasks/rlm_create_procedure_plan_def.py`, `tasks/rlm_apply_procedure_plan_overlay.py`,
`datasets/procedure_plan_overlays/`.

Procedure-plan overlays should be JSON-driven and reusable across feature
packs. Treat the JSON as the behavioral contract and keep the task generic.

Runtime contract:

1. deactivate plan version inside the same task that applies the overlay
2. create or patch declared sections
3. compute final section order from the current org state
4. resequence sections through a collision-safe temporary range
5. resolve parent IDs with SOQL instead of relying on traversal upsert keys
6. create or patch options, then criteria if present
7. verify exact overlay invariants
8. in a guarded `finally` path, reactivate the plan version if it was active before, or activate it if `activate_after_apply` is true

When an overlay changes section order and adds a new section into an existing
sequence, declare placement by anchor (`placement.afterSubSectionType`) rather
than hard-coding the final numeric sequence:

```json
{
  "subSectionType": "MyFeatureSection",
  "placement": {
    "afterSubSectionType": "DefaultPricing"
  }
}
```

The task verifies dynamically from the JSON:

- sections: exactly one row per declared `subSectionType`
- placement: placed sections appear immediately after their declared anchor
- options: exactly one row per resolved section ID plus `priority`, with the
  expected expression set
- criteria: exactly one row per resolved option ID plus `sequence`, `fieldPath`,
  and `operator`

Criteria are optional. Omit the `criteria` array, or set it to `[]`, for
overlays that only add sections/options.

Avoid SFDMU relationship-traversal upserts for procedure-plan children unless
that exact traversal key has already been validated as idempotent in target
orgs.

Independent overlays that target the same anchor still need an ordering
convention if their relative order matters. Without a shared ordering key or a
single combined overlay declaration, run order is the only available signal.
If order matters across independently shipped overlays, add a stable ordering
model before relying on arbitrary execution order.

Repo examples:

- `tasks/rlm_create_procedure_plan_def.py`
- `tasks/rlm_apply_procedure_plan_overlay.py`
- `datasets/procedure_plan_overlays/`

## Testing your own plan

- **A second Quote/Default plan cannot be created.** The shipped definition allows one version (the
  error reads "a procedure plan version already exists for the procedure plan definition"). A new
  definition with ProcessType `RevenueCloud` saves, but its version is refused; without a SubType it
  fails "Specify a valid subtype". [Measured: 2026-11-26, 264 (USA796), ent-sb0 harness build, one org] To test your own plan on quotes, add sections to the shipped
  inactive Quote plan version, activate it, and set `skipOrgSttPricing=true`. With the repo default
  `false`, the Revenue Settings default procedure runs again after an active plan and re-prices (see
  `datasets/sfdmu/procedure-plans/README.md` -> *Activation*), so your sections' effect is overwritten.
  A 2026-11-26 run on the same build saw the default procedure alone, with a full waterfall, with
  the setting false, which does not match the Activation measurements.
  [Open: which behaviour holds with the setting false; settle by repeating the run and reading the waterfall against the Activation measurements]
- With two added sections the line waterfall held only the last section's execution. Two sections that
  both re-read the price book are last-wins. A trailing distribution section kept the earlier price
  and showed a one-step waterfall. [Measured: 2026-11-26, 264 (USA796), ent-sb0 harness build, one org] A later procedure with no price-book step compounds on the earlier
  section (9,400 became 4,700): a plan chains prices when later procedures continue from the price
  rather than re-price. Restore afterwards: remove your sections, deactivate the version, set the
  setting back to `false`. [Measured: 2026-11-26, 264 (USA796), ent-sb0 harness build, one org]
- Do not repoint a shipped plan option to a clone to test; build your own section instead.

## Moving a plan between orgs (retrieve and deploy)

A `ProcedurePlanDefinition` retrieves and deploys through the `sf` CLI in metadata format
(`sf project retrieve start -m ProcedurePlanDefinition:<name>`). On 264.15 the retrieve keeps `subType`
[Measured: 2026-12-15, 264.15.3 (USA1016), ent-r1 harness build; the omission was fixed in 264.14].
Rules measured on a retrieve, rename and deploy in one org:
- One definition per primary object, process type and subtype: a renamed copy of the same combination fails ("a procedure plan definition with this primary object, process type, and subtype combination already exists"). Deploy over the existing name, or change the primary object.
- A criterion path must stay within two levels of the primary object, so a Quote path (for example through `PartnerAccount`) fails on another primary object; rewrite it.
- The deploy resolves procedures, context definition and mappings by API name; deploy those dependencies first.
- A redeploy over an inactive plan keeps the version Id but recreates every section, option and criterion with new Ids. Do not hold Ids of the children across a redeploy. A redeploy over an active plan was not run.
- A file with no `subType` still deploys on 264.15 and creates a plan with a null subtype whose record page does not open in Lightning ("You can't view this item"); retrieve again rather than hand-editing.
[Open: activate and price a quote through a deployed copy; a pair of orgs below 264.14.]

## An Apex section (post-pricing hook)

A plan can carry a section of type Apex whose class runs after the pricing sections, as a hook that reads and writes line values without a pricing element [Measured: 2026-12-15, 264.15.3 (USA1016), ent-r1 harness build]:
- Add a `ProcedurePlanSection` (SectionType Apex) plus its `ProcedurePlanOption` to the shipped inactive Quote plan version, then activate the plan. A second definition or version is refused (see above), so the hook lives on the shipped version; guard the class (for example by a quote filter) so it stays inert for other quotes.
- ⚠ **Activating the plan changes pricing for every quote, not only the ones the hook acts on.** The class guard keeps the hook inert; it does not keep the plan's pricing sections from running. With the shipped plan active, a 10% header discount was distributed twice (19%) when `skipOrgSttPricing` was on, and a renewal price revision compounded when it was off [Repo: skills/transaction-line-editor/references/runtime-behavior.md → *5. Header adjustments*; skills/pricing-wiring/references/price-revision-cpi.md → *Gotchas*; datasets/sfdmu/procedure-plans/README.md → *Activation*]. The repo builds the plan inactive for that reason. Before activating it for a hook, price a quote with a header discount and a renewal with a price revision on the same org and compare with the plan inactive; if either doubles, the hook needs another home or the plan's sections need changing first. The hook measurement above did not include a header discount or a renewal [inferred: the doubling was measured on other orgs, not on the hook's org].
- Sequence must be greater than 0 (0 is refused).
- The class is a signaling processor that reads the line's attribute tags and writes an attribute mapped to a field; the field needs a context attribute, mapping rows on the lens in use and a tag, or the write has no target.
- A value written this way did not set the quote's `ValidationResult` to TransactionIncomplete, unlike a record-triggered flow writing the same field on the line, which did; with the plan inactive the value goes stale on the next attribute change. A hook that raises an error shows as `APEX_FAILED : <message>` in the configurator Messages panel at pricing time, disables Save & Exit, and clears once the input no longer raises; the line stays at its saved value [Measured: 2026-12-16, 264.15.4 (USA1016), ent-r1 harness build, browser run].

## An Order plan

No shipped Order plan exists. A custom Order plan (version active) made every Place order fail with
"couldn't fetch the data for RLM_SalesTransactionContext" (3 of 3); with the plan inactive the same order
priced. [Measured: 2026-11-26, 264, org kind not recorded] The cause was the procedure content, not the plan, the two-section sequencing, the custom
attribute, or an Order mapping rule with no `sObjectField` (shipped Order rules also have none):

- A clone of the default procedure in both sections priced.
- A procedure whose list-group filter included the criteria `ItemSubscriptionTerm IsNotNull` and
  `ItemSubscriptionTermUnit IsNotNull` failed with the generic message. The same procedure with only
  `NetUnitPrice IsNotNull`, or with criteria on `SellingModelType`, `PricingTermUnit`,
  `ItemPricingSource` and `NetUnitPrice`, priced.
- A malformed filter returns the rule engine's real message instead, so the generic text points to
  hydration.

Rule: a procedure that prices Orders must not read a declared tag whose attribute has a Quote-lens row and no
Order-lens row. The one such tag found, on two orgs, is `ItemSubscriptionTermUnit` (attribute `SubscriptionTermUnit`):
it is mapped on `QuoteEntitiesMapping` and not on `OrderEntitiesMapping`, and `OrderItem` has no such field.

- **Reprice of an existing Order.** A 2026-11-12 bisection found that tag. It failed a reprice of an existing Order
  (Place, System or Force) with the generic "couldn't fetch the data" message, while `createOrdersFromQuote` priced
  the same order. A field-less Order-lens row for `SubscriptionTermUnit` cleared the tag-query failure; a Force reprice (which had failed) and an Order-output amend (not run without the row) then succeeded (System pricing was not rerun after the fix). A declared tag whose attribute had no row on
  either lens passed [Measured: 2026-11-12, 264, scratch, one org]
  ([`../../context-service/references/authoring-and-lifecycle.md`](../../context-service/references/authoring-and-lifecycle.md) → the Order lens;
  [`../../rlm-business-apis/references/backdated-asset-lifecycle.md`](../../rlm-business-apis/references/backdated-asset-lifecycle.md)).
- **A new Order created by Place.** The same tag failed it, consistent with that finding. The mapping read:
  `SubscriptionTermUnit` on the Quote lens only, while `SubscriptionTerm`, `PricingTermUnit`, `SellingModelType`
  and `PricingSource` are mapped on both [Measured: 2026-11-29, 264, fresh scratch, one org; mappings by SOQL on
  `ContextAttributeMapping`, the `OrderItem` field list by describe]. Each term criterion was priced alone on a new
  Order created by Place with pricing (System), through a clone of the default procedure named in Revenue Settings,
  not through an Order plan [Measured: 2026-11-29, 264, fresh scratch, one org]:
  - A group filtering `ItemSubscriptionTermUnit IsNotNull` failed the Order with the same generic "couldn't fetch
    the data for RLM_SalesTransactionContext", and the Order read `PriceCalculationFailed`. The same clone priced a
    quote line through that group (a new quote by Place, `pricingPref` System).
  - A group filtering `ItemSubscriptionTerm IsNotNull` priced the Order through the group.

A custom header field mapped on both the Quote and Order mappings was read on Orders ([`../../pricing-procedures/references/elements/commitment-term-discount.md`](../../pricing-procedures/references/elements/commitment-term-discount.md#line-inputs-on-real-quotes)
→ the header-level total-term gate). Check a tag's attribute rows on both lenses before filtering on it.

A field-less Order-lens row makes the attribute resolvable but leaves it empty on Orders
([`../../context-service/references/authoring-and-lifecycle.md`](../../context-service/references/authoring-and-lifecycle.md) → the Order lens),
so an `ItemSubscriptionTermUnit IsNotNull` filter would still not match on an Order. Filter an order-capable
procedure on `ItemSubscriptionTerm` instead [inferred from the empty mapping]. A commitment-term group that filters
on `ItemSubscriptionTermUnit`
([`../../pricing-procedures/references/elements/commitment-term-discount.md`](../../pricing-procedures/references/elements/commitment-term-discount.md))
needs an Order variant without the unit criteria, keyed on `ItemSubscriptionTerm` and `PricingTermUnit` [inferred].
[Open: whether a field-less SubscriptionTermUnit Order-lens row lets a new Order created by Place price with an
ItemSubscriptionTermUnit filter] The same result on an active Order plan is expected but was not run [inferred].
[Open: price an Order through an active Order plan with ItemSubscriptionTerm alone]
A two-section Order plan (`RLM_DefaultPricingProcedure` + `RLM_Price_Distribution_Procedure`, procedures with no
`ItemSubscriptionTerm`/`ItemSubscriptionTermUnit` filters) activated and a Place priced (4 `PricingApiExecution`
rows, against 2 without the plan). The final waterfall was the default procedure's last run, consistent
with the Revenue Settings default re-running when `skipOrgSttPricing` is false [inferred], so this does not
show the plan set the price. [Measured: 2026-11-30, 264, fresh default scratch build]
[Open: the same Place with `skipOrgSttPricing=true`; control: the run without the plan]
