---
name: rlm-business-apis
description: >-
  Revenue Cloud Business API reference for RLM v68.0 (Winter '27 / Release 264). Use when working with
  Revenue Cloud REST APIs, building integrations, writing Apex callouts, or
  answering questions about RLM API endpoints. Covers PCM, Product Discovery,
  Configurator, Pricing, Rate Management, Transaction Management, Usage
  Management, Billing, and Context Service APIs.
metadata:
  area: knowledge
  title: "Business APIs"
  router: "Use Revenue Cloud REST APIs"
  version: "1.0.1"
  writes_org: "true"
  min_door: "knowledge"
  full_doors: "workstation"
---

# Revenue Cloud Business APIs

<!-- BEGIN GENERATED: needs -->
**Needs:** To read and plan: these skill files. To run every step: the `sf` CLI or Python, and the repository files a step names (plugin or clone). Paths outside this folder: <https://github.com/bgaldino/rlm-base-dev/tree/main/> (the current release line).
<!-- END GENERATED: needs -->

API v68.0 (Winter '27 / Release 264). The per-domain reference docs under `docs/api/`
span 9 domains; endpoint counts and which entries are retained or external rather than
re-extracted from the 264 developer guide are in
[`docs/api/README.md`](../../docs/api/README.md).
Paths are relative to `/services/data/v68.0/` but span several resource families
(`/connect/`, `/revenue/`, `/commerce/`, `/industries/`, `/global-promotions-management/`,
`/asset-management/`), not a single `/connect/` prefix.
Check `.claude/skill-manifest.yml` (`salesforce_release_active`) for the active release; while
that release is pre-GA, treat a live org as ground truth over the docs.
The downloadable Postman collection JSON under `postman/` follows the 264 (v68.0) guide and has
been run against a live org built on 264, where four write calls could not be confirmed (`postman/README.md` names them and says what else failed there). The viewer at `docs/api/index.html` is hand-maintained, so the
Markdown references win on any disagreement.

## Quick Rules

1. Paths are relative to `/services/data/v68.0/`. Endpoints span several resource families (`/connect/`, `/revenue/`, `/commerce/`, `/industries/`, `/global-promotions-management/`, `/asset-management/`) — use each endpoint's own path from the reference docs; do not assume a single `/connect/` prefix.
2. Auth: Bearer token from `org_config.access_token`.
3. Context Service: must activate context definition before use.
4. Pricing API computes prices — never write PBE records directly via API.
5. Load per-domain reference docs from `docs/api/` for full endpoint details.

## API Domain Index

> `Base Path` values below are relative to `/services/data/v68.0` — i.e. `/connect/pcm/` is actually `/services/data/v68.0/connect/pcm/`. Domains span multiple resource families; a domain may expose endpoints under more than one base path. Use each endpoint's own path from its reference doc.

| Domain | Base Path(s) | Key Operations | Reference Doc |
|--------|-----------|---------------|---------------|
| **PCM** | `/connect/pcm/`, `/revenue/product-catalog-management/` | Catalogs, categories, products, attributes, bundles, classifications | [pcm-business-apis-reference.md](../../docs/api/pcm-business-apis-reference.md) |
| **Product Discovery** | `/connect/cpq/`, `/revenue/product-discovery/` | Context-aware product search with pricing, entitlements, guided selling | [product-discovery-apis-reference.md](../../docs/api/product-discovery-apis-reference.md) |
| **Product Configurator** | `/connect/cpq/`, `/revenue/product-configurator/` | Configuration flows, rule validation, attribute resolution | [product-configurator-apis-reference.md](../../docs/api/product-configurator-apis-reference.md) |
| **Pricing** | `/connect/core-pricing/`, `/connect/procedure-plan-definitions/` | Calculate prices, waterfalls, adjustments, promotion evaluation | [pricing-business-apis-v68.md](../../docs/api/pricing-business-apis-v68.md) |
| **Rate Management** | `/connect/core-rating/`, `/connect/core-pricing/` | Rate plans, rating waterfalls, usage pricing | [rate-management-apis-reference.md](../../docs/api/rate-management-apis-reference.md) |
| **Transaction Mgmt** | `/connect/rev/sales-transaction/` (current place/clone/supplemental), `/revenue/transaction-management/` & `/connect/revenue/transaction-management/` (read, place tracker, promotions, asset upgrade/downgrade/swap), `/connect/revenue-management/` (asset amend/cancel/renew, ramp deals), `/connect/advanced-approvals/`, `/industries/cpq/`, `/global-promotions-management/`, `/commerce/` (deprecated v63 place only) | Quotes, orders, assets, amendments, renewals, cancellations, ramp deals, approvals, promotions | [transaction-management-apis-reference.md](../../docs/api/transaction-management-apis-reference.md) |
| **Usage Mgmt** | `/revenue/usage-management/`, `/asset-management/`, `/commerce/` | Usage events, summaries, entitlements, grants | [usage-management-apis-reference.md](../../docs/api/usage-management-apis-reference.md) |
| **Billing** | `/commerce/` (billing, invoicing, payments, taxes), `/revenue/billing/`, `/connect/sequences/` | Invoice generation, credit memos, payments, billing schedules | [billing-business-apis-reference.md](../../docs/api/billing-business-apis-reference.md) |
| **Context Service** | `/connect/context-definitions/` | Context definitions, mappings, context CRUD | [context-service-apis-reference.md](../../docs/api/context-service-apis-reference.md) |

## Common Patterns

### Authentication
All APIs use standard Salesforce OAuth. Use `Authorization: Bearer <access_token>` header.

### PCM vs Product Discovery
- **PCM APIs** (`/connect/pcm/`): Direct catalog CRUD with standard REST semantics (GET/POST/PUT/PATCH). Admin/integration use cases.
- **Product Discovery APIs** (`/connect/cpq/`, `/revenue/product-discovery/`): Context-aware, buyer-session-scoped catalog operations. Apply context filters, entitlements, and pricing rules. Storefront/CPQ use cases.

### Transaction Lifecycle APIs
The transaction management APIs follow a standard lifecycle:

```
Create Quote → Add Line Items → Configure → Price → Place Order → Create Assets
                                                         ↓
                                              Amend / Renew / Cancel
```

Key endpoints (see the reference doc for exact request shapes):
- `POST /connect/rev/sales-transaction/actions/place` — Place Sales Transaction (the current quote/order entry point; supersedes the v63-deprecated `/commerce/quotes/actions/place` and `/commerce/sales-orders/actions/place`, which are retained only for backward compatibility and cap at 300 line items)
- `POST /connect/rev/sales-transaction/actions/clone` — Clone a sales transaction
- `POST /connect/revenue-management/assets/actions/amend` — Amend asset
- `POST /connect/revenue-management/assets/actions/renew` — Renew asset
- `POST /connect/revenue-management/assets/actions/cancel` — Cancel asset
- `POST /industries/cpq/quotes/actions/get-instant-price` — Instant pricing

**Place PATCH request shape.** A graph with no `Quote` record is refused ("No quote found in the
record list"), so include the Quote record (a PATCH on it) alongside the line PATCHes. Sending
`executeConfigurationRules` inside `configurationPref` was rejected by the request parser
(a JSON parser error, nothing written); the requests were not kept, so the exact nesting is not
recorded (directly in `configurationPref` or under `configurationOptions`; the documented place
is under `configurationOptions`). Those PATCHes then ran with
`configurationMethod` only, so this says nothing about rules-on requests nested as documented
[Measured: 2026-11-12, 264, scratch].

**Picklist attributes in a Place PATCH.** A Place PATCH of a picklist attribute (configuration rules off) applied only when the attribute carried `AttributePicklistValueId`; without it the value silently stayed at the default [Measured: 2026-11-29, 264, fresh scratch].

**Line discounts in a Place PATCH.** On scratch orgs whose pricing
procedures were customised [Measured: 2026-11-12, 264, scratch], with Place PATCHes on existing `QuoteLineItem`s (`pricingPref: Force`,
`configurationMethod: Skip`):

- `DiscountAmount` is **per unit**: on a line with a quantity above 1 it lowered `NetUnitPrice`
  by the amount sent, not the line total by it. The shipped default procedure's Manual Discount
  step is per unit as well [Platform behaviour, traced].
- A PATCH sending `DiscountAmount: 0` with `Discount: 5` was refused, both on a fresh line and on
  one that carried a `DiscountAmount` (`isSuccess` false, FIELD_INTEGRITY_EXCEPTION "You can't
  specify a discount both as a percentage and an amount...") and the line was unchanged. `0` counts as a value, and `Discount: 5`
  alone was refused the same way while the stored amount remained. Sending `DiscountAmount: null`
  with `Discount: 5` cleared the amount and the 5 % applied [Measured: 2026-11-12, 264, scratch].
  Check `isSuccess` in the response body: an unread refusal looks like a no-op.
- Send one discount field per line. To switch type, send the other as `null` in the same PATCH, then
  read the line back. A quote line with both fields non-null is refused at save [Platform
  behaviour, traced].

**Other Place results.**

- Place does not derive `SubscriptionTerm` from dates [Platform behaviour, traced]. The trace shows
  Place filling a missing term context tag with the selling model's pricing term when the line's
  selling model option is Term Defined, but not that fill reaching the saved line. In the measured
  requests (price book entry only, no `ProductSellingModelId` in the request; the saved line's selling model was Term Defined) the saved unit was
  `Annual` but `SubscriptionTerm` stayed null: a dates-only Term Defined Annual line
  (System pricing, configuration method Force, rules on) was priced from its dates alone (a whole-year term count) and came out higher by exactly the missing commitment-term step, because the term-keyed discount never ran. That step is one the measured org's customised pricing procedure adds when a header switch is on (it was on; not a shipped step). The result held both standalone and as a bundle component, against a line sent with `SubscriptionTerm` and unit `Annual` instead of an end date
  [Measured: 2026-11-11, 264, scratch]. Why the term was not filled was not established. Send the
  term explicitly.
- A second dates-only create (configuration method not recorded) matched it on the saved fields:
  the line had `SubscriptionTerm` null, the unit filled from the selling model, and the term count taken from
  the dates [Measured: 2026-11-12, 264, scratch]. A dates-only PATCH on an existing line (one
  measurement; configuration method Skip, System pricing, a Term Defined Annual line created
  with a term) left `SubscriptionTerm` at its old value (stale), while the pricing term count
  followed the new dates and the total repriced from them [Measured: 2026-11-12, 264, scratch].
- **Milestone Plan on bundle components.** Place with `configurationMethod: Force` and
  configuration rules on left `BillingFrequency` blank on component service lines (`billing-setup` → M11). A second Place PATCH
  with `configurationMethod: Skip` setting `BillingFrequency` Milestone Plan and the milestone
  `BillingTreatmentId` on those lines kept both, moved no price, and both were on the order products
  after `createOrdersFromQuote` [Measured: 2026-11-12, 264, scratch; one org]. Why the first Place drops it is not
  established.

**Backdated asset changes** (amend, cancel, renew, transfer, swap, upgrade, downgrade with an
effective date in the past; rollback's refusal): the invocable inputs, activation prerequisites,
UI-flow (`RLM_ARC_Assets`) behaviour, and invoice/credit-memo verification are in
[backdated-asset-lifecycle.md](references/backdated-asset-lifecycle.md), with the end-to-end verifier
`scripts/backdated_arc/verify_backdated_billing.py`.

**Place failures and line dates** [Measured: 2026-11-26, 264.12.x (USA796), ent-sb0 harness build]:
when the only line of a Place Sales Transaction fails (for example on a validation rule), the
response reports `isSuccess` false at that line, but the quote or order header was still committed,
with no lines (in both measured cases: a validation-rule failure on a quote line and a platform
refusal on an order line). A direct order Place with a line starting before the order start is refused by the platform ("An
order product's Start Date can't be earlier than Order Start Date"). Whether a quote line can start before its quote was not
isolated [Open: with no validation rule, Place a quote line dated before its quote].

Not every refusal leaves a header [Measured: 2026-12-18, 264.15.6 (USA1016), ent-r1 harness build]: through the in-process
`PlaceSalesTransactionExecutor`, a place refused with `INVALID_API_INPUT` (a line field the user cannot write) or a wrong id
type on the quote record left none, while `FIELD_INTEGRITY_EXCEPTION` and `INVALID_FIELD_FOR_INSERT_UPDATE` on a line left one
with an empty `salesTransactionId` in the response. A two-line graph with one failing line (`FIELD_INTEGRITY_EXCEPTION`)
committed neither line and still left the header (`references/measured-api-recipes.md`). [Open: the same header and two-line outcomes
over REST]

**Amend, renew and cancel inputs beyond the dev guide** [Measured: 2026-11-26, 264, ent-sb0 harness build]:
`initiateAmendment` accepts `amendOpportunityId` (returns a linked, priced quote in one call) and `amendRecordId` as an
**input** (adds the selected assets to an open quote; the dev guide lists it as output only, duplicates are refused);
Generate Renewal Quote on a forecast record links the quote to that Opportunity. A swap of a bundle child, or of a
usage-based asset, is refused. `initiateCancellation` on a Term Defined asset counts periods from the asset start.
Numbers, refusals and the stacked-renewal gate: `asset-lifecycle-changes` → `cancel-swap-and-linking.md`.

**Where an ARC line's price lives.** On a renewal, a cancel or a negative-quantity amendment, the
platform moves the unit price to the child **`QuoteLineDetail`** / **`OrderItemDetail`** rows
("Order Product Detail") and leaves `UnitPrice` and `NetUnitPrice` **null** on the parent
`QuoteLineItem` / `OrderItem`. Totals on the parent stay correct.

- Integrations, document templates, formulas and Apex must read the detail rows (or coalesce)
  and must never trust the parent's `NetUnitPrice` on these lines (renewal, cancel, negative
  amendment).
- A positive-quantity amendment placed through the API and new business keep the price on the
  parent and have no detail rows. A positive amendment edited inline in the quote UI was measured
  with its price on detail rows (`asset-lifecycle-changes` → Quick Rule 4).
- This repo keeps **as-is renewals on** (`enableAsIsRenewals=true` in
  `unpackaged/pre/1_settings/RevenueManagement.settings-meta.xml`), so renewals behave this way
  too. Turning it off moves a plain renewal's price back to the parent, but leaves cancels and
  negative amendments unchanged (measured). Per-lot as-is pricing also needs a
  last-transaction pricing source on the renewal (a price book list price source does not qualify;
  which asset or line field supplies it for a renewal was not traced, so a blank `PricingSource`
  on the asset or line is not proof either way); no ramp; no derived-price product; no price or
  attribute change; and not an early renewal [Platform behaviour, traced]. Otherwise the line is not priced per lot. Early renewals get
  cancel-and-add detail rows [Platform behaviour, traced]; whether a renewal with a price or
  attribute change does is not settled [Platform behaviour, traced in part].
- Advanced Detail Line Pricing does not change any of it.

```bash
sf data query --target-org <sf_alias_or_username> -q "SELECT QuoteLineItemId, Quantity, UnitPrice, NetUnitPrice, \
    TotalPrice FROM QuoteLineDetail WHERE QuoteLineItem.QuoteId = '<quote>'"
sf data query --target-org <sf_alias_or_username> -q "SELECT OrderItemId, Quantity, UnitPrice, NetUnitPrice, \
    TotalPrice FROM OrderItemDetail WHERE OrderItem.OrderId = '<order>'"
```

**OrderItem body for Place Sales Transaction** (`/connect/rev/sales-transaction/actions/place`). Send an
`Order` with an `OrderAction` (`Type=Add`); an `OrderItem`'s `OrderActionId` is optional (below). Use
`ServiceDate`, not a quote-style start date. In the 264 schema snapshot (from describe) `OrderItem` has no
`SubscriptionTermUnit` and carries `BillingFrequency2`, where `QuoteLineItem` has `BillingFrequency`.
[Repo: scripts/txn_data_harness/docs/contracts-sales-txn-order.md, scripts/erd/schema_diff/264-schema.json]
A Place with `OrderAction` + `ServiceDate` + `BillingFrequency2` priced; `BillingFrequency2` is stored and
drives billing schedules after activation. `BillingFrequency` on an `OrderItem` is rejected
(`INVALID_FIELD`) and fails the whole Place. `OrderActionId` is optional: with an `OrderAction` in the graph,
lines without it are linked automatically; with none in the graph, lines get none and the RLM
AppUsageAssignment is refused ("OrderActionId is required for this Order"). `OrderItem.SubscriptionTerm`
counts in the selling model's unit (12 on a Term Annual model is 12 years).
[Measured: 2026-11-30, 264, fresh default scratch build]
An order with no address fields, on an account with no addresses or contacts, was refused ("Enter the
billing address, shipping address, and bill to contact associated with the account"); on an account that
has addresses and a contact, the same Place activated with only a shipping address on the order. Those
orders had no AppUsageAssignment and activated as plain orders, so this does not test the RLM activation
gate or billing schedules. [Measured: 2026-11-30, 264, fresh default scratch build]
The harness writes shipping only [Repo: scripts/txn_data_harness/lifecycle.py], and its direct order, with
an AppUsageAssignment, reached a Posted invoice on 264
(`scripts/txn_data_harness/docs/contracts-sales-txn-order.md`). [Measured: 2026-11-25, 264, scratch org,
Line Level]

### Pricing APIs
- `POST /connect/core-pricing/pricing` — Calculate prices for a transaction
- `GET /connect/core-pricing/waterfall/{ref}/{executionId}` — Pricing waterfall (audit trail); `ref` is the
  `PriceWaterfallIdentifier` part before its last colon, used as stored; for a line created by a Place
  graph it is the graph referenceId, and the line record id fails
  (`pricing-procedures` -> runtime-and-observability.md)
- Rate Management uses `/connect/core-rating/rate-plan` for usage-based pricing

### Billing APIs
- Invoice generation, credit/debit memos, payment application
- Billing batch operations for bulk processing

### Context Service
Context definitions store session state and configuration across API calls. Used by Product Discovery, Pricing, and Configuration APIs to maintain buyer context.

## Validation Checks

- Every endpoint you cite exists in the matching `docs/api/` reference (`rg -n '<path>' docs/api/`)
  or the Postman collection under `postman/`, with the v68.0 path prefix for its family.
- Request bodies match the reference's shape; a measured claim carries its
  `[Measured: date, release, org]` tag and one that was not run says so.
- Read the response body, not the HTTP status: a Place can return 200 with `isSuccess` false
  on a line, and the header may still be committed with no lines.
- `python scripts/ai/skill_manifest.py --check` resolves this skill and its sub-files.

### Org read-back

A write through these APIs is not done when the call returns, and `isSuccess` is not the
check. Read the stored rows with `sf data query` and compare them with the request body.

- **Place Sales Transaction** (`POST /connect/rev/sales-transaction/actions/place`, create or
  PATCH of a quote or order graph, clone). Record the line count before a PATCH. Wait for: the
  response returns synchronously, but pricing and save settle afterwards, so poll
  `Quote.CalculationStatus` (or `Order.CalculationStatus`) until it is a settled value (`ramped-quotes`
  verify-and-discover.md lists them; `CompletedWithPricing` is still in flight when tax runs); any
  value containing `Failed`, `QuoteRequestPartiallySaved` (`OrderRequestPartiallySaved`) or `PartialSaveSuccess` is a
  stop, and still unsettled after about 5 minutes is a failure. Query
  `SELECT Id, Product2Id, Quantity, UnitPrice, NetUnitPrice, TotalPrice, SubscriptionTerm, BillingFrequency, DiscountAmount, Discount, StartDate, EndDate FROM QuoteLineItem WHERE QuoteId = '<quote>'`
  (an `OrderItem` takes `ServiceDate`, `BillingFrequency2`, `OrderId`). Compare: the line
  count equals the lines sent for a create, the source's count for a clone, and the count before
  plus the lines added minus those deleted for a PATCH; each sent line matches a stored line: by its existing `Id`
  for a PATCH, by `Product2Id` plus the fields you sent for a create or clone (the response returns no
  per-line map and no stored field holds `referenceId`), with no missing line from a failed record and
  no duplicate on a rerun,
  and each field you sent equals the stored value. A silently ignored field (a picklist
  attribute without `AttributePicklistValueId`, a dates-only PATCH leaving `SubscriptionTerm`) shows
  only here. When the response `salesTransactionId` is empty (`FIELD_INTEGRITY_EXCEPTION`, `INVALID_FIELD_FOR_INSERT_UPDATE`) a header may still be stored, so there is no quote id to query: read it back with the orphan query in `references/measured-api-recipes.md` (`SELECT Id, Name, (SELECT Id FROM QuoteLineItems) FROM Quote WHERE Name LIKE '<prefix>%'`, using the name prefix you sent). On renewal, cancel and negative-amendment lines read the `QuoteLineDetail` or
  `OrderItemDetail` price rows queried under *Where an ARC line's price lives*, not the parent's null `NetUnitPrice`.
- **Asset actions** (`initiateAmendment`, `initiateCancellation`, `initiateRenewal`, transfer, swap,
  and their Connect `amend`, `renew`, `cancel` resources). Wait for: the returned record to be
  turned into an order and activated (you do both, and the activation update is synchronous), since the asset changes only then.
  A refused activation, or an order `CalculationStatus` containing `Failed` (`SaveFailedOrIncomplete` too),
  `OrderRequestPartiallySaved` or `PartialSaveSuccess`, is a stop. Then poll `AssetStatePeriod`
  and `Asset` for the change; still absent after about 5 minutes is a failure to investigate. Compare the returned quote
  or order lines with the request, then after activation the asset: the queries under *Verify the
  asset* in [backdated-asset-lifecycle.md](references/backdated-asset-lifecycle.md) (`AssetStatePeriod`
  periods and quantities, `Asset` `LifecycleStartDate`, `LifecycleEndDate`, `CurrentQuantity`) must
  equal the amount and effective date you sent, and no period overlaps another. Take the
  `AssetStatePeriod` covering the effective date as the authority for quantity; a stale
  `CurrentQuantity` after an Evergreen reduction is a known lag, so report it as such.
- **Invoice generate and post** (`.../invoices/collection/actions/generate`, `post`). Wait for:
  the invoice `Status` to read Posted; for an invoice with `TotalAmount` below 0 only, also
  the credit memo to appear and the invoice `Balance` to settle (it lags a moment after the
  post; a positive invoice gets no memo). Stop and report if `Posted` (and, for a negative invoice, the memo) has not appeared in about 5 minutes. Stop at once on an
  `InvoiceBatchRun` created after `T0` (UTC, recorded before the call) that reads `Failed`, `Stopped` or `Canceled`, or a credit memo `Status` of `Error` or `Canceled`. Run the `Invoice` and `CreditMemo` queries in
  [backdated-asset-lifecycle.md](references/backdated-asset-lifecycle.md) (*Billing*): `Status` is Posted and
  `TotalAmount` equals the sum of the invoiced schedules' `BillingPeriodAmount`, allowing half a
  currency unit per line because each line rounds to the currency's precision (JPY: a 44,033.42 period
  bills 44,033). This does not prove the price is right.
- **Other POST, PATCH, PUT or DELETE** (PCM, Rate Management and the rest). Query the object by
  the key you sent: one row per request record, each sent field equal, and zero rows after a DELETE.
  If the object is not queryable by SOQL, label the result "unverified: human must read back".

## Reference

The cross-domain API reference lives as per-area markdown under
[`docs/api/`](../../docs/api/) (PCM, Product Discovery, Product Configurator,
Pricing, Rate Management, Transaction Management, Usage Management, Billing, Context
Service). Endpoint counts, and the entries retained or external rather than re-extracted
from the Release 264 developer guide, are listed in
[`docs/api/README.md`](../../docs/api/README.md). While the active release (see
`.claude/skill-manifest.yml`) is pre-GA, treat a live org as ground truth over the guide.

Measured call shapes, limits and traps for Discovery listing, Place Sales Transaction, standard
actions and order creation: [measured-api-recipes.md](references/measured-api-recipes.md).

## Interactive Viewer

Open `docs/api/index.html` in a browser for a searchable, collapsible API reference with
dark/light theme toggle. It covers every documented endpoint; the per-domain Markdown in
`docs/api/` is authoritative.

## Postman Collection

The `postman/` directory contains the full Agentforce Revenue Management Postman collection for hands-on API testing.
