# Revenue Cloud Postman Collections

API collections for Salesforce Revenue Cloud. The downloadable Postman collection JSON and environment file below follow the Release 264 (Winter '27, API v68.0) developer guide: routes, path variables and request-body fields come from the same 264 snapshot as the per-domain reference guides under [`docs/`](../docs/api/) (see [Reference Guides](#reference-guides)). Exceptions: the six Commerce Payments requests take their routes from the 264 Billing overview, which documents their fields in the Salesforce Commerce Payments API reference instead; the runner steps use standard REST (an invocable action, an sObject update, a SOQL query) where the guide has no business API; and request bodies keep the article's example values, with record IDs replaced by `{{variables}}`, and where an example and its property table disagree, the request's description says which one the body follows. [What was run live](#what-was-run-live) says which requests were sent to a live org, and what is not confirmed. Treat a live org as ground truth.

---

## What was run live

The results below rest on two orgs this repository built on release 264, and the bodies carry the fixes those runs needed. Per-request results are in the private tracker. Sent does not mean confirmed.

**A fresh Enterprise org, never upgraded (2026-12-24)** was sent:

- The four runners, in order. They passed. The Setup Runner's Get Endpoint from User Info was left out.
- 25 of the 161 standalone requests:
  - PCM: Update Index Configuration, Update Index Setting
  - Pricing: Create Procedure Plan Definition
  - Transaction: Create Promotions (GET, POST and PUT), Get Eligible Promotions
  - Billing: Standalone Credit Memo, Create and Apply Credit Memo, Unapply Credit, Unapply Credit Memo Line, Ingest Invoice, Unapply Payment, Apply Refund, Refund Credit Memo, Create and Update Invoice Scheduler, Create and Update Payment Scheduler, Create and Update Sequence Policy, Assign Sequence Values
  - Context: Create Context Definition, Create Context Nodes, Create Context Mappings

All of these succeeded, and each write was read back. Some needed setup that a default build does not have, which their descriptions name: Get Eligible Promotions needed an org default promotions library on the sales transaction context, and Update Index Setting is sent once without `settingId` to create the setting and get its ID. Set a default promotions library on a disposable org first. A separate run on 2026-12-25, on a third org (fresh, 264, Enterprise) and not one of the results here, shows why: with that default set and this repository's default pricing procedure, the next save of the procedure on the Revenue Settings page was refused and left the org with no default pricing procedure, so pricing failed. The request's description says where the recovery steps are. Refund Credit Memo went through a mock gateway that approves every refund, so no real gateway has been tried.

**An earlier org (2026-12-07, while it was on release 264)** was sent the other 136. The bodies of 21 of them have been edited since. Any of those sent again went to that org after it had been upgraded, so their current bodies are not proven on an org that has only been on 264. Billing: Apply Payment is one of the 21, and was sent on its own only with an empty payment ID; the Billing Runner sent its route with real records on the fresh org, and passed.

**Not confirmed:**

- The client credentials token refresh in the pre-request script, and Get Endpoint from User Info, were not run: both need an OAuth app, and the run used the Salesforce CLI's session.
- Billing: Composite Collection Plan returned 201 on release 264 with no record IDs set, so no plan was confirmed there. The Billing Checkout body returned 201, but its result was not read; its description also cites an earlier check of a different body on a separate org. Generate and Retry Invoice Batch Documents reached the route only.
- Not every other request could succeed. One whose feature this repository does not build (a payment gateway for the Commerce Payments requests, a tax engine, Canonical Catalog access, product variants), or that needs records or runtime state those orgs lacked (a billing arrangement, rating executions, a request-scoped context, an asynchronous failure to read back), returns the org's own error, and its description says why.

---

## Collections

**`Agentforce Revenue Management APIs (v68.0).postman_collection.json`** — The primary, comprehensive collection, covering PCM, Product Discovery, Pricing (Core Pricing + Procedure Plan Definitions), Product Configurator, Rate Management, Transaction Management (including the deprecated v63 quote/order place actions), Usage Management, Billing, and Context Service. Includes a Setup Runner plus three pre-configured runners for end-to-end workflows: Quote-to-Cash, eCommerce, and Billing. This is the single canonical collection.

---

## Environment

**`Agentforce Revenue Management v68.0.postman_environment.json`** — Canonical environment file for the Agentforce collection with 301 variables covering all API domains. Configure `url` (and `site` for an Experience Cloud site login) and a way to get a token (see [Authentication](#authentication)), check the Setup Runner's name variables (see [Names the Setup Runner looks up](#names-the-setup-runner-looks-up)), then run the Setup Runner to populate the variables it looks up. The record-ID variables added for the 264 requests start empty: set them from your org before running those requests.

---

## Setup

1. Import `Agentforce Revenue Management APIs (v68.0).postman_collection.json` and `Agentforce Revenue Management v68.0.postman_environment.json` into Postman
2. Set `url` (defaults to `https://login.salesforce.com`; use your My Domain login URL for a client credentials flow) and, for an Experience Cloud site login, `site`
3. Get a token: set `clientId` and `clientSecret` for an External Client App or Connected App with the client credentials flow enabled, or get one interactively with the collection's OAuth 2.0 settings and copy it into `accessToken` (see [Authentication](#authentication))
4. Run the **⚙️ Setup Runner** folder using Postman's Collection Runner — this auto-discovers your org's products, catalogs, pricing procedures, and context definitions, populating the variables listed under [Auto-populated by Setup Runner](#auto-populated-by-setup-runner)
5. Start making API calls

---

## Reference Guides

Per-domain endpoint references are in [`docs/api/`](../docs/api/). Each guide covers HTTP method, URI path, full URL, request body fields, and environment variables.

- [Product Catalog Management (PCM)](../docs/api/pcm-business-apis-reference.md) — Catalogs, categories, products, index management, unit of measure (22 endpoints)
- [Product Discovery](../docs/api/product-discovery-apis-reference.md) — Context-aware catalog access, global search, guided selection, qualification (11 endpoints)
- [Product Configurator](../docs/api/product-configurator-apis-reference.md) — Configure bundles, manage saved configurations, node operations (14 endpoints)
- [Pricing](../docs/api/pricing-business-apis-v68.md) — Core pricing engine, price contexts, waterfall, API execution logs (21 endpoints)
- [Rate Management](../docs/api/rate-management-apis-reference.md) — Rate plans and rating waterfall for usage-based billing (2 endpoints)
- [Transaction Management](../docs/api/transaction-management-apis-reference.md) — Sales transactions, instant pricing, asset lifecycle, ramp deals (22 endpoints)
- [Usage Management](../docs/api/usage-management-apis-reference.md) — Asset/order/quote usage details, consumption traceability, usage product validation (7 endpoints)
- [Billing (Quick Reference)](../docs/api/billing-apis-quick-reference.md) — Billing quick reference cheat sheet
- [Billing (Full Reference)](../docs/api/billing-business-apis-reference.md) — Invoices, payments, credit memos, billing schedules, billing runs (51 endpoints)
- [Context Service](../docs/api/context-service-apis-reference.md) — Context definitions, nodes, and mappings that power pricing and entitlements (5 endpoints)

---

## Utilities

Located in `utilities/`:

- `validate_collection.py` — Validates all collections for structural integrity, API version compliance, request body validity, request structure, and coverage of the API viewer (`docs/api/index.html`): every endpoint the viewer lists must have a request in the collection, unless the validator records why it is left out. Validates every collection in `postman/` by default. Run with `python3 utilities/validate_collection.py`.

The checked-in collection JSON is the only source of truth. It is a Postman export (OAuth 2.0 collection auth, request scripts, bodies), edited in Postman or by hand and re-exported. There is no generator; a former Python builder was retired because it produced different output (bearer auth, different scripts, headers, bodies and descriptions) and had never been used after its initial import. Run `validate_collection.py` after every change.

---

## Reference Documentation

The legacy per-release PDF compendiums (Revenue Cloud Developer Guide, Salesforce
Industries Developer Guide, CML User Guide) have been replaced by the
**Salesforce Help snapshot** workflow — grep-friendly, diffable per-article
markdown captured per release.

- Snapshots live at `docs/salesforce/{release}/help/` (e.g. `docs/salesforce/262/help/`).
- Refresh them per release with `python -m scripts.doc_snapshot help --release {release} --area all`
  (see `scripts/doc_snapshot/README.md`).
- Authoring guidance: `skills/revenue-cloud-docs/SKILL.md`.

---

## Authentication

Every request sends its own `Authorization: Bearer {{accessToken}}` header, so `accessToken` must hold a valid token. There are two ways to get one:

1. **Client credentials (automatic).** When `clientId` and `clientSecret` are set, the collection pre-request script runs before every request. If `accessToken` is empty or `tokenExpiry` has passed, it posts a `client_credentials` grant to `{{url}}{{site}}/services/oauth2/token` and stores `accessToken`, `_endpoint` (the token response's `instance_url`) and `tokenExpiry`. The script assumes a two-hour session; a session that ends sooner shows up as a 401. A failed refresh logs `Token refresh failed (HTTP <status>)` in the Postman console and the request goes out with the old or empty token. The app must have the client credentials flow enabled with a run-as user, and `url` must be the org's My Domain login URL.
2. **Interactive (authorization code with PKCE).** The collection's OAuth 2.0 settings authorize against `{{url}}{{site}}/services/oauth2/authorize` with `clientId`. Get a new access token from the collection's Authorization tab, then copy it into `accessToken` (and the instance URL into `_endpoint`): every request sends `{{accessToken}}`. Leave `clientSecret` empty so the pre-request script doesn't replace it.

To force a new client credentials token, clear `accessToken` or `tokenExpiry`.

---

## Environment Variables

### Required (configure manually)

| Variable | Description | Example |
|----------|-------------|---------|
| `url` | Salesforce login URL | `https://login.salesforce.com` |
| `site` | Path prefix of an Experience Cloud site login, added after `url`; empty for the standard login | *(empty)* |
| `clientId` | Consumer key of the app that issues tokens | *(from your org)* |
| `clientSecret` | Consumer secret, for the client credentials refresh only | *(from your org)* |
| `accessToken` | Bearer token; set by the client credentials refresh, or by hand | *(empty)* |
| `tokenExpiry` | When the refresh treats the token as expired (epoch milliseconds); set by the refresh | *(empty)* |
| `_endpoint` | Salesforce org instance URL; set by the client credentials refresh and the Setup Runner | `https://your-org.my.salesforce.com` |
| `version` | API version | `68.0` |

### Set on every request

The collection pre-request script sets these local variables, in UTC, before each request. They override nothing stored and do not persist. The requests most likely to be refused for a past date read them: the invoice and payment schedulers, Ingest Invoice, Generate Account Statement, Apply Payment, Unapply Payment, Apply Refund, Create and Apply Credit Memo, Unapply Credit, Unapply Credit Memo Line, Composite Collection Plan, Place Sales Transaction, Place Quote, Instant Pricing, the asset amendment, cancellation, renewal, upgrade, downgrade and swap requests, and Usage Product Validation. Other bodies still carry fixed dates, among them Billing Checkout, Suspend/Resume Billing Schedule, Create Standalone Billing Schedules, Create Promotions, the eCommerce runner's pricing and quote steps, the Quote-to-Cash pricing step and others; check a body's dates before sending it, and set them by hand when one has passed. Because the dates are UTC, a request whose local date matters may need a hand-set date for part of the day. For example, the invoice scheduler sets `startDate` to `{{dateTomorrow}}` in the Asia/Kolkata timezone (UTC+5:30). After 18:30 UTC that is already today in Kolkata, and from 19:15 UTC its 00:45 start time has passed; a live org still accepted the Draft scheduler at 20:25 UTC, so check the time again before activating one.

| Variable | Value |
|----------|-------|
| `dateToday`, `dateTomorrow` | Today and tomorrow (`YYYY-MM-DD`) |
| `dateIn30Days`, `date30DaysAgo` | 30 days ahead and 30 days back |
| `dateOneYearOut` | The last day of a one-year term that starts today (today plus one year, less a day) |
| `dateTimeNow` | The current time (ISO 8601) |
| `effectiveDate` | Today, unless a value is set (Usage: Asset Usage Details and Usage: Binding Object Usage Details send it) |

The environment's `pricingSyncOrigin`, `entityName` and `executionType` ship with values for the pricing requests (`syncData`, `product2`, `Pricing_Line`).

### Names the Setup Runner looks up

The Setup Runner finds records by name, so these variables must name records in your org. The environment ships with the names in an org built by this repository with its QuantumBit data; change them for any other org.

| Variable | Shipped value |
|----------|---------------|
| `defaultAccountName` | Global Media |
| `defaultCatalogName`, `defaultCategoryName` | QuantumBit Software, Subscription |
| `defaultOneTimeProductName` | 16GB RDIMM |
| `defaultEvergreenMonthlyProductName`, `defaultEvergreenAnnualProductName` | QuantumBit Subscription |
| `defaultTermDefinedMonthlyProductName`, `defaultTermDefinedAnnualProductName` | Cloud License (Monthly), Additional API |
| `defaultContextDefinitionName`, `pdContextDefinitionName` | RLM_SalesTransactionContext, RLM_ProductDiscoveryContext |
| `defaultPricingProcedureDeveloperName`, `pdPricingProcedureDeveloperName` | RLM_DefaultPricingProcedure, RLM_ProductDiscoveryPricingProcedure |
| `qualificationProcedureDeveloperName` | RLM_ProductDiscoveryQualificationProcedure |

The context mappings are each definition's default mapping, whatever the mapping name variables say. The custom and cart context and procedure names ship empty; set them only if your org has those records. The lookups the runners depend on (the account, the standard pricebook, the one-time and Evergreen Monthly products and their pricebook entries, and the default context definition, mapping and pricing procedure) fail their test and clear the variable when nothing matches; the other lookups leave the variable unchanged. Placing a quote also needs a default pricing procedure set in the org's Revenue Settings.

### Auto-populated by Setup Runner

The Setup Runner queries your org and sets these variables:

| Category | Variables |
|----------|-----------|
| Org | `_endpoint`, `version`, `apiVersion` |
| Account | `defaultAccountId` |
| Catalog and category | `defaultCatalogId`, `defaultCategoryId` |
| Pricebook | `standardPricebookId`, `pbeId` |
| Selling models | `defaultOneTimePSM`, `defaultEvergreenMonthlyPSM`, `defaultEvergreenAnnualPSM`, `defaultTermDefinedMonthlyPSM`, `defaultTermDefinedAnnualPSM` |
| Products (by selling model) | `defaultOneTimeProductId`, `defaultEvergreenMonthlyProductId`, `defaultEvergreenAnnualProductId`, `defaultTermDefinedMonthlyProductId`, `defaultTermDefinedAnnualProductId` |
| Pricebook entries (by selling model) | `defaultOneTimePBE`, `defaultEvergreenMonthlyPBE`, `defaultEvergreenAnnualPBE`, `defaultTermDefinedMonthlyPBE`, `defaultTermDefinedAnnualPBE` |
| Context and procedure (default) | `defaultContextDefintionId` (the variable name keeps this spelling), `contextDefinitionId`, `defaultContextMappingId`, `defaultContextMappingName`, `defaultPricingProcedureId`, `defaultPricingProcedureName` |
| Context and procedure (custom) | `customContextDefinitionId`, `customContextMappingId`, `customContextMappingName`, `customPricingProcedureId`, `customPricingProcedureName` |
| Context and procedure (cart) | `cartContextDefinitionId`, `cartContextMappingId`, `cartPricingProcedureId`, `cartPricingProcedureName` |
| Context and procedure (Product Discovery) | `pdContextDefinitionId`, `pdContextMappingId`, `pdContextMappingName`, `pdPricingProcedureId`, `pdPricingProcedureName` |
| Qualification | `qualificationProcedureId`, `qualificationProcedureName` |
| Existing records (newest) | `quoteId`, `orderId`, `assetId` |

The runners set the IDs they create or look up as they go (`transactionId`, `quoteId`, `orderId`, `billingOrderId`, `ecomQuoteId`, `ecomOrderId`, `billingScheduleId`, `invoiceId`, `appliedToId`, `paymentId` and others), and the eCommerce Runner records the discovered product's selling model (`ecomSellingModelType`, `ecomPricingTermUnit`) and the Quote-to-Cash Runner its quote start date (`quoteStartDate`). Some standalone requests save an ID for the next: Context: Create Context Definition saves `newContextDefinitionId`, which Create Context Nodes and Create Context Mappings use (`contextDefinitionId` stays the Setup Runner's default definition); Config: Load Instance and Config: Set Instance save `configContextId`, which the other Config: actions send; Transaction: Instant Pricing and the ramp deal requests save `contextId`; Billing: Create Invoice Scheduler saves `invoiceSchedulerId`, which Update Invoice Scheduler uses, and Billing: Create Sequence Policy saves `sequencePolicyId`; Transaction: Create Promotions (POST) saves `promotionId`, which its GET and PUT use. Pricing: Price Context takes `pricingContextId`, a SESSION-scoped context you create and set by hand. A lookup step fails and stops the run rather than continue on a stale ID, after retrying an empty result when the record is written asynchronously; the steps that create a quote or an order, or activate one, also stop the run when they fail or return no ID. Every other record-ID variable starts empty; set it from your org before running the request that uses it.

---

## API Path Patterns

All endpoints follow this structure:

```
{{_endpoint}}/services/data/v{{version}}/[service]/[resource]
```

Services used in this collection:

| Service Path | Domain |
|-------------|--------|
| `/connect/pcm/`, `/revenue/product-catalog-management/` | Product Catalog Management |
| `/connect/cpq/`, `/revenue/product-discovery/`, `/revenue/product-configurator/` | Product Discovery and Configurator |
| `/connect/core-pricing/` | Pricing engine |
| `/connect/procedure-plan-definitions/` | Procedure plans |
| `/connect/core-rating/` | Rate Management |
| `/connect/rev/sales-transaction/`, `/connect/revenue/transaction-management/`, `/revenue/transaction-management/` | Transaction Management (place, read, ramp deals) |
| `/connect/revenue-management/` | Asset lifecycle |
| `/connect/advanced-approvals/` | Approvals preview |
| `/global-promotions-management/` | Promotions |
| `/commerce/quotes/`, `/commerce/sales-orders/` | Deprecated v63 quote/order place actions; quote and order usage details |
| `/industries/cpq/` | Instant pricing |
| `/asset-management/`, `/revenue/usage-management/` | Usage Management |
| `/commerce/invoicing/`, `/commerce/billing/`, `/revenue/billing/`, `/commerce/taxes/`, `/connect/sequences/`, `/connect/collections/` | Billing |
| `/commerce/payments/` | Commerce Payments |
| `/connect/context-definitions/` | Context Service |
| `/query`, `/sobjects/`, `/actions/` | Standard REST (Setup Runner lookups and runner steps) |

---

## Common Workflows

Request names below are as they appear in the collection.

### Discover → Price → Quote
1. Run the Setup Runner
2. Product Discovery → Discovery: List Products
3. Transaction Management → Transaction: Instant Pricing
4. Transaction Management → Transaction: Place Sales Transaction (creates a quote)
5. Or run the ▶️ Quote-to-Cash Runner, which chains price → quote → order → activation → assets

### Full Quote-to-Cash
1. Run the Setup Runner
2. Product Discovery → Discovery: Guided Selection, Discovery: Qualification
3. Product Configurator → Config: Configure, Config: Add Nodes / Config: Update Nodes
4. Salesforce Pricing → Pricing: Price Context, Pricing: Waterfall (GET)
5. Transaction Management → Transaction: Preview Approval, then Transaction: Place Sales Transaction
6. Or run the ▶️ Quote-to-Cash Runner end to end

### Asset Lifecycle
1. Transaction Management → Transaction: Asset Amendment / Asset Cancellation / Asset Renewal
2. Usage Management → Usage: Asset Usage Details
3. Rate Management → Rate: Get Rating Waterfall

### Billing End-to-End
The ▶️ Billing Runner chains these, reading each asynchronous result back with a SOQL lookup step. Run it after the Quote-to-Cash Runner. It bills the order in `billingOrderId`, which the Quote-to-Cash Runner clears when it starts and sets when it activates its order (the Setup Runner doesn't touch it); set it by hand to bill another activated order on `defaultAccountId`. Step 1 stops the run if `billingOrderId` or `defaultAccountId` is empty:
1. Step 1 finds a billing schedule of the order that is ready for invoicing, and records the org's time in `billingRunStart`. Activating the order creates its schedules, one per order product; the Create Standalone Billing Schedules API refuses an order that already has them, so the runner doesn't call it. It takes the newest ready schedule only, so an order with several order products is billed one schedule per run.
2. Billing → Billing: Generate Invoice, as a Draft; Step 2b finds the Draft invoice that carries the schedule and was created since `billingRunStart`, so a Draft left by an earlier run is not picked up. It stops the run if `billingRunStart` is empty.
3. Billing → Billing: Post Draft Invoice; Step 3b waits for the invoice to post and finds a line with at least 10 left.
4. Step 3c creates a processed payment of 10 for the account, recorded as taken outside Salesforce, in the invoice's currency in a multi-currency org. It is created after posting because an org with Application of Payments to Posted Invoices turned on applies an account's open processed payments during the invoice run.
5. Billing → Billing: Apply Payment, to that invoice line.

The lookups retry an empty result; any lookup that finds nothing, or a payment create that fails, stops the run.

---

## Troubleshooting

**401 Unauthorized**
- Check the Postman console for `Token refresh failed (HTTP <status>)` from the pre-request script
- Verify `clientId` and `clientSecret` are correct, and that the app has the client credentials flow enabled with a run-as user
- Confirm `url` (and `site`, if set) point at the org's login endpoint; the client credentials flow needs the My Domain login URL
- Check that the app has the OAuth scope `api`
- Clear `accessToken` or `tokenExpiry` and send again to fetch a fresh token
- If you got the token interactively, check that it is also in `accessToken`: every request sends that variable in its own header

**Missing Variables (blank `{{variable}}` in request)**
- Run the Setup Runner first — all product, catalog, and context variables are populated by it
- Check the Postman console for test script errors during the Setup Runner run
- Ensure the correct environment (`Agentforce Revenue Management v68.0`) is selected in the dropdown

**404 Not Found**
- Verify `_endpoint` is set to your org's instance URL (not the login URL)
- Confirm `version` is set to `68.0` (or the version your org supports)
- Check that the endpoint name matches a supported API path for your org edition

**400 Bad Request**
- Inspect the request body JSON for syntax errors (use the Postman console)
- Verify all required variables are populated (not empty strings)
- Check the Postman console > Response tab for the error message from Salesforce

**"Response body reports no errors" fails on a 2xx response**
- Some APIs return 200 or 201 with `success: false`, or with a non-empty `errors` array and no `success: true`; a collection-level test fails those instead of passing on the status code
- The failure message carries the start of the `errors` array; read the full body in the Postman console

**pn.execution / pm.execution errors in test scripts**
- The collection uses `pm.execution.setNextRequest(null)` — if you see `pn.execution` references, fix the reference by hand in the canonical collection JSON

---

*Collections: Winter '27 (Release 264, API v68.0), routes and fields from the 264 developer guide; with live results from two orgs built on 264 (see [What was run live](#what-was-run-live)). Reference guides: Release 264 (Winter '27, API v68.0).*
