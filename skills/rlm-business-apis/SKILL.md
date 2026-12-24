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
  version: "2.1.0"
  writes_org: "true"
  min_door: "knowledge"
  full_doors: "workstation"
---

# Revenue Cloud Business APIs

<!-- BEGIN GENERATED: needs -->
**Needs:** To read and plan: these skill files. To run every step: the `sf` CLI or Python, and the repository files a step names (plugin or clone). Paths outside this folder: <https://github.com/bgaldino/rlm-base-dev/tree/main/> (the current release line).
<!-- END GENERATED: needs -->

API v68.0 (Winter '27 / Release 264). The reference docs under `docs/api/` span 9 domains; endpoint counts, and
which entries are retained or external rather than re-extracted from the 264 developer guide, are in
[`docs/api/README.md`](../../docs/api/README.md).
Check `.claude/skill-manifest.yml` (`salesforce_release_active`) for the active release; while
that release is pre-GA, treat a live org as ground truth over the docs.

## Quick Rules

1. Paths are relative to `/services/data/v68.0/`. Endpoints span several resource families (`/connect/`, `/revenue/`, `/commerce/`, `/industries/`, `/global-promotions-management/`, `/asset-management/`) — use each endpoint's own path from the reference docs; do not assume a single `/connect/` prefix.
2. Auth: Bearer token from `org_config.access_token`.
3. Context Service: must activate context definition before use.
4. Pricing API computes prices — never write PBE records directly via API.
5. Load per-domain reference docs from `docs/api/` for full endpoint details.

## API Domain Index

> `Base Path` is relative to `/services/data/v68.0`: `/connect/pcm/` is `/services/data/v68.0/connect/pcm/`. A domain may have several.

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
The standard lifecycle:

```
Create Quote → Add Line Items → Configure → Price → Place Order → Create Assets
                                                         ↓
                                              Amend / Renew / Cancel
```

Key endpoints (request shapes: the reference doc):
- `POST /connect/rev/sales-transaction/actions/place` — Place Sales Transaction (the current quote/order entry point; supersedes the v63-deprecated `/commerce/quotes/actions/place` and `/commerce/sales-orders/actions/place`, which are retained only for backward compatibility and cap at 300 line items)
- `POST /connect/rev/sales-transaction/actions/clone` — Clone a sales transaction
- `POST /connect/revenue-management/assets/actions/amend` — Amend asset
- `POST /connect/revenue-management/assets/actions/renew` — Renew asset
- `POST /connect/revenue-management/assets/actions/cancel` — Cancel asset
- `POST /industries/cpq/quotes/actions/get-instant-price` — Instant pricing

The paragraphs below (except picklists and backdated changes) have sections of the same name, with messages, request shapes
and scope, in [transaction-request-details.md](references/transaction-request-details.md). Read them before you
build a Place request, when one is refused or saves something else, and when a renewal's price is not where you expect.

**Place PATCH request shape.** A graph with no `Quote` record is refused ("No quote found in the
record list"), so include the Quote record (a PATCH on it) alongside the line PATCHes
[Measured: 2026-11-12, 264, scratch]. `executeConfigurationRules` is documented under `configurationOptions`.

**Picklist attributes in a Place PATCH** (configuration rules off) applied only when the attribute carried `AttributePicklistValueId`; without it the value silently stayed at the default [Measured: 2026-11-29, 264, fresh scratch].

**Line discounts in a Place PATCH** (Force pricing, configuration Skip) [Measured: 2026-11-12, 264, scratch, customised
pricing procedures]:

- `DiscountAmount` is **per unit**: on a line with a quantity above 1 it lowered `NetUnitPrice`
  by the amount sent, not the line total by it.
- Send one discount field per line. To switch type, send the other as `null` in the same PATCH (`0` counts as a value
  and was refused), then read the line back. A quote line with both fields non-null is refused at save [Platform
  behaviour, traced].
- Check `isSuccess` in the response body: an unread refusal looks like a no-op.

**Other Place results.**

- Place does not derive `SubscriptionTerm` from dates [Platform behaviour, traced]. Send the
  term explicitly: dates-only creates on a Term Defined Annual line saved it as null, and a dates-only PATCH left the
  old term while the total repriced from the new dates [Measured: 2026-11-11 and 2026-11-12, 264, scratch].
- **Milestone Plan on bundle components.** With `configurationMethod: Force` and rules on, Place left
  `BillingFrequency` blank on component service lines (`billing-setup` → M11); a second PATCH with `Skip` set it
  [Measured: 2026-11-12, 264, scratch; one org].

**Backdated asset changes** (amend, cancel, renew, transfer, swap, upgrade, downgrade with a past
effective date; rollback's refusal): the invocable inputs, activation prerequisites, UI-flow (`RLM_ARC_Assets`)
behaviour, invoice/credit-memo verification and the verifier `scripts/backdated_arc/verify_backdated_billing.py` are in
[backdated-asset-lifecycle.md](references/backdated-asset-lifecycle.md).

**Place failures and line dates.** When the only line of a Place fails, the response
reports `isSuccess` false there, but the quote or order header was still committed, with no lines
[Measured: 2026-11-26, 264.12.x (USA796), ent-sb0 harness build]. Not every refusal leaves a header; with one failing line
of two, neither line was committed but the header was [Measured: 2026-12-18, 264.15.6 (USA1016), ent-r1 harness build;
in-process]. A direct order Place with a line starting before the order start is refused.

**Amend, renew and cancel inputs beyond the dev guide.** `initiateAmendment` also takes `amendOpportunityId`, and
`amendRecordId` as an input. A swap of a bundle child, or of a usage-based asset, is refused [Measured: 2026-11-26, 264,
ent-sb0 harness build]. More: `asset-lifecycle-changes` → `cancel-swap-and-linking.md`.

**Where an ARC line's price lives.** On a renewal, a cancel or a negative-quantity amendment, the
platform moves the unit price to the child **`QuoteLineDetail`** / **`OrderItemDetail`** rows and
leaves `UnitPrice` and `NetUnitPrice` **null** on the parent `QuoteLineItem` / `OrderItem`. Totals on the parent stay correct.

- Integrations, document templates, formulas and Apex must read the detail rows (or coalesce)
  and must never trust the parent's `NetUnitPrice` on these lines.
- New business and a positive-quantity amendment placed through the API keep the price on the parent, with no detail
  rows; one edited inline in the quote UI was measured on detail rows
  (`asset-lifecycle-changes` → Quick Rule 4).
- This repo keeps **as-is renewals on** (`enableAsIsRenewals=true`), so renewals behave this way too. Conditions for per-lot
  pricing, and the effect of turning it off: the reference file.
- Advanced Detail Line Pricing does not change any of it.

```bash
sf data query --target-org <sf_alias_or_username> -q "SELECT QuoteLineItemId, Quantity, UnitPrice, NetUnitPrice, \
    TotalPrice FROM QuoteLineDetail WHERE QuoteLineItem.QuoteId = '<quote>'"
sf data query --target-org <sf_alias_or_username> -q "SELECT OrderItemId, Quantity, UnitPrice, NetUnitPrice, \
    TotalPrice FROM OrderItemDetail WHERE OrderItem.OrderId = '<order>'"
```

**OrderItem body for Place Sales Transaction.** Send an
`Order` with an `OrderAction` (`Type=Add`). Use `ServiceDate`, not a quote-style start date, and
`BillingFrequency2`, which drives billing schedules after activation: `BillingFrequency` on an `OrderItem` is
rejected (`INVALID_FIELD`) and fails the whole Place. `OrderActionId` is optional: with an `OrderAction` in the graph,
lines without it are linked automatically; with none, the RLM AppUsageAssignment is refused.
`OrderItem.SubscriptionTerm` counts in the selling model's unit (12 on a Term Annual model is 12 years).
[Measured: 2026-11-30, 264, fresh default scratch build]

### Pricing APIs
- `POST /connect/core-pricing/pricing` — Calculate prices for a transaction
- `GET /connect/core-pricing/waterfall/{ref}/{executionId}` — Pricing waterfall (audit trail); `ref` is the
  `PriceWaterfallIdentifier` part before its last colon (a Place line's graph referenceId), not the line record id
  (`pricing-debug` -> runtime-and-observability.md)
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

Measured call shapes, limits and traps for Discovery listing, Place Sales Transaction, standard
actions and order creation: [measured-api-recipes.md](references/measured-api-recipes.md).

## Interactive Viewer

Open `docs/api/index.html` in a browser for a searchable, collapsible reference (dark/light toggle) of every documented
endpoint. It is hand-maintained, so the Markdown in `docs/api/` wins on any disagreement.

## Postman Collection

`postman/` holds the full Agentforce Revenue Management collection for hands-on API testing. It follows the
264 (v68.0) guide and has been run against a live 264 org, where four write calls could not be confirmed
(`postman/README.md` names them and says what else failed there).
