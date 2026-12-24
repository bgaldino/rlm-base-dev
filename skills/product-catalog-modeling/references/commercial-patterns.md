# Commercial modeling patterns

Read this when a customer's commercial rule has no single Revenue Cloud setting and you must
pick a model. Each pattern states what 264 gives you, the recommended build, and what is not
proven. Lifecycle numbers (what an amendment, cancellation or renewal produces) live in
[asset-lifecycle-changes](../../asset-lifecycle-changes/SKILL.md); this file links there and does not repeat them.

Tags follow [`SKILL.md`](../SKILL.md) and the canonical set in [skill-authoring](../../skill-authoring/SKILL.md). `[Platform behaviour, traced]` marks traced platform behaviour, and `[Open: ...]` names the check that settles a claim.

## Tier or edition: attribute or separate products

The rule of thumb is in [Product vs attribute vs component](../SKILL.md#product-vs-attribute-vs-component).
The tier case adds a lifecycle consideration: what the rep does when the customer changes tier.

| | Tier as an attribute (one product) | Tier as separate products |
|---|---|---|
| Change at quote time | Change the answer on the same line | Product variation Change action deletes and recreates the line without discounts, promotions or adjustments. Not available on bundle components, ramped groups, supplemental order items, or amendment, renewal or cancellation orders. Variations can sit in static bundles, not configurable ones. [Help: `ind.qocal_product_variation_use_in_transaction_management`, `ind.qocal_product_variation_important_considerations`] |
| Change after the sale | Attribute amendment on the same asset; Help describes upgrading from a basic to an enterprise edition this way. [Help: `ind.qocal_fdo_examples_of_amendment_types_and_results`] Help states that changing a price-impacting field on an amendment performs a cancel and reprice for the remainder of the term [Help: `ind.qocal_field_and_pricing_amendments`]; that an attribute change follows the same pair is [inferred]. | Swap or Upgrade/Downgrade: a SwapOut line and a SwapIn line, relationship kept; Help calls Upgrade and Downgrade API only [Help: `ind.qocal_swap_upgrade_downgrade_amendments`]; this repo's asset flow offers both. [Repo: `rlm-business-apis/references/backdated-asset-lifecycle.md`] |
| Not supported | Per-tier SKU, price book entry or category placement; those need products | Swaps of ramp, expired, usage-based or derived-price assets; no rollback of swaps. [Help: `ind.qocal_swap_upgrade_downgrade_important_considerations`] That page also rules out swaps with Dynamic Revenue Orchestrator, but Help's swap example runs through it [Help: `ind.qocal_asset_swap_example`], and swap orders created fulfillment plans on one org (not followed to completion) [Measured: 2026-12-11, 264.15.2, ent-r0 harness build]: test it. |

- A plan held as a root answer moved all of the component's units to the other plan on amendment. [Repo: `asset-lifecycle-changes/references/change-policy-mapping.md`]
  A root answer change re-derived the children. [Repo: `constraint-models/references/quantities-from-attributes.md`]
- Choose the attribute model when tiers differ only in components, quantities or price and the customer switches often. Choose
  separate products when tiers need their own SKU, price book entry, revenue mapping, category or fulfillment. [inferred]
- Attribute model costs: a catalog redesign, reporting by tier moves from product to attribute, and node-status tracking must be set up for amendments. [inferred]
- [Open: sell a configurable bundle whose tier is a root attribute driving components in CML; amend with a tier change and confirm the line is kept,
  children re-derive and the asset updates without a swap; control: an amendment with no answer change leaves the children unchanged. Separately swap a
  bundle root between two tier products and record the lines produced.]

## Temporary price

There is no generic time-bound price or auto-revert in 264. Promotions can be applied on amend and renew too [Help: `release-notes.rn_revenue_increase_sales_with_promotions`]; on an amendment of an asset that isn't ramped, its pricing source decides whether one is carried or evaluated again ([promotions](../../promotions/references/promotion-execution-and-side-panel.md#amend-renew-and-cancel)). No promotion expiry is stated, so none is assumed. [inferred]
Whether term promotions with a benefit duration and commitment end date exist, and for which use cases, is not stated in the 264 Help snapshot. The create API's `termBasedRewards` block has a reward duration, but it is refused without the Communications term-based promotions feature ([promotions](../../promotions/references/create-apply-verify.md#step-1--create-request)). [Open: search the target org's promotion setup for a commitment end date field]

Recommended pattern, two price amendments. On monthly evergreen and term assets it gave three state periods (original, reduced, restored) and
billing schedules to match [Measured: 2026-12-12, 264.15.2 (USA1000, R0), ent-r0 harness build]:

1. Amend now to the reduced price (a Price Amendment: delta 0, credit the old price and charge the new from the effective date). [Help: `ind.qocal_field_and_pricing_amendments`]
   Needs the Sales Price Amendments setting. [Help: same article] Estimated tax on quotes and orders was off in the measured run; with it on, a
   price-lowering amendment failed with `AmountNegative` on 264.7 ([ramped-quotes](../../ramped-quotes/references/verify-and-discover.md#status)).
2. Once activated, book a future-dated price amendment at the period end that restores the original price. [Help: `ind.qocal_future_dated_order_amendments`]
   Both sit on the asset's state periods, so billing follows each effective date. On a product with a volume schedule, read
   [how a price amendment is banded](../../asset-lifecycle-changes/references/prices-renewals-credits.md#price-book-and-entry-price-on-an-amendment) first; this pattern wasn't measured with one.
3. Approvals by offer type or size: [advanced-approvals](../../advanced-approvals/SKILL.md). Guardrails (contract-end window, past-due) are validation rules or approval entry conditions on quote fields.

A later price amendment (one evergreen asset) or an early renewal (one term asset) dated before the restore replaced it, so book the restore again
[Measured: 2026-12-12, 264.15.2 (USA1000, R0), ent-r0 harness build]. The stacked price amendment also left two prices together on the billing schedules
(no invoice was run): [lifecycle-recipes.md](../../asset-lifecycle-changes/references/lifecycle-recipes.md) has the check.

Limits: you cannot amend, renew or cancel before a future asset state period on ramp deals, cannot amend a usage product with both future-dated and back-dated changes, and cannot use a rollback amendment to roll back a future-dated amendment change. [Help: `ind.qocal_future_dated_order_amendments_important_considerations`]
The rollback page says future-dated transactions that have not started can be rolled back [Help: `ind.qocal_rollback_important_considerations`], and the org followed that page:
two activated future-dated quantity amendments were rolled back before their start date [Measured: 2026-12-14, 264.15.3, ent-r1 harness build].
Help reads both ways on a change dated before an already scheduled one. [Repo: `asset-lifecycle-changes/references/change-policy-mapping.md`]
Externally billed accounts need the outside bill to honour both dated changes. [inferred]

Alternative: a scheduled Flow that creates the revert amendment at each offer's end date; it avoids the future-dated limits but fails silently if unmonitored. [inferred]

[Open: run invoices across the restore date and confirm they return to the original price]

## Early-termination fee

A case-insensitive search of the 264 snapshot under docs/salesforce/264 finds no page for "penalty" or "termination fee". [Repo: docs/salesforce/264]
Searching "early termination" and "cancellation fee" finds only debit memo pages, which name cancellation fees as an example of an extra charge [Help: ind.billing_debit_memo; ind.billing_debit_memo_explain], and contracts AI pages that extract or summarize early termination terms from contract documents [Help: ind.sf_contracts_use_case_extract_key_terms_from_contracts_using_ai; ind.sf_contracts_use_case_customize_the_contract_agent_experience].
None of those configures a fee in pricing, promotions or cancellation, so 264 appears to have no early-termination-fee feature; this rests on absence from the snapshot. [inferred]
Standard cancellation credits the remainder (see [cancel-swap-and-linking.md](../../asset-lifecycle-changes/references/cancel-swap-and-linking.md)); it does not charge a remaining obligation. [inferred]
The 264 Help snapshot does not describe a commitment end date on promotions for this use. [inferred]

Recommended pattern [inferred]:

1. Record the commitment (end date or months) in a custom field on the promotion, adjustment or asset.
2. On a cancellation quote, a record-triggered Flow or Apex computes remaining months, looks up the fee in a decision table keyed by promotion and remaining term
   ([decision-tables](../../decision-tables/SKILL.md)), and adds a one-time fee product line (or raises a separate one-time quote or order) billed once.
3. Expose the same Flow as an Agent action if an agent will quote the fee.
4. Do not price the fee inside the cancellation line: cancellation lines carry negative amounts for the remaining term, so a positive fee conflicts with credit logic.

[Open: on a fresh 264 org, create a cancellation quote for an evergreen asset and add a one-time fee product line priced from a decision table; confirm it saves, prices, orders and
bills once; fallback if refused is a separate one-time quote.]

## One-time charges when a bundle renews

One-time lines have no term to renew; Term Defined bundles renew in place. [Repo: `asset-lifecycle-changes/references/prices-renewals-credits.md`]
Removing a one-time line on a renewal counts as a cancellation with full credit, a desk-researched claim still open. [Repo: `asset-lifecycle-changes/references/cancel-swap-and-linking.md`]
Do not restate the numbers here; follow those two files.

## Usage rate or grant revert leaves the line on Amend

Reverting a negotiated rate in Manage Usage Resources to the original value leaves the quote action at Amend, because the revert stamps the catalog value while the asset
holds a blank, and change detection treats null against a value as a change. A grant quantity revert is expected to return to No Change; that is read from the change-detection code and was not run. [Platform behaviour, traced]
Candidate workarounds, unproven [inferred]: blank the quote-line negotiated rate so it matches the asset, or a post-pricing Apex step that resets the action when every rate and grant equals the asset's.
[Open: whether a fix ships in the next release; check the next release's notes for change detection on usage rates]
[Open: with a usage-product asset, amend, change then revert the rate in Manage Usage Resources and confirm Amend sticks (control: grant revert returns No Change); then blank the
negotiated rate instead of re-typing and confirm No Change after reprice.]
