# Revenue Cloud Postman Collections

API collections for Salesforce Revenue Cloud. The downloadable Postman collection JSON and environment file below follow the Release 264 (Winter '27, API v68.0) developer guide: routes, path variables and request-body fields come from the same 264 snapshot as the per-domain reference guides under [`docs/`](../docs/api/) (see [Reference Guides](#reference-guides)). Exceptions: the six Commerce Payments requests take their routes from the 264 Billing overview, which documents their fields in the Salesforce Commerce Payments API reference instead; the runner steps use standard REST (an invocable action, an sObject update, a SOQL query) where the guide has no business API; and request bodies keep the article's example values, with record IDs replaced by `{{variables}}`, and where an example and its property table disagree, the request's description says which one the body follows. Every request was run against a live 264 org built by this repository (todo 573), except five write calls the test session could not complete, and the bodies carry the fixes those runs needed; the per-request results are in the private tracker. Not every request could succeed there: one whose feature this repository does not build (a payment gateway for the Commerce Payments requests, a tax engine, promotion templates, Canonical Catalog access, product variants), or that needs records or runtime state the org lacked (a billing arrangement, rating executions, a request-scoped context, an asynchronous failure to read back), returns the org's own error, and its description says why. Each of the five write calls carries a "Not confirmed live" note: Billing: Unapply Payment, Apply Refund and Refund Credit Memo, and PCM: Update Index Configuration and Update Index Setting. Treat a live org as ground truth.

---

## Collections

**`Agentforce Revenue Management APIs (v68.0).postman_collection.json`** — The primary, comprehensive collection, covering PCM, Product Discovery, Pricing (Core Pricing + Procedure Plan Definitions), Product Configurator, Rate Management, Transaction Management (including the deprecated v63 quote/order place actions), Usage Management, Billing, and Context Service. Includes a Setup Runner plus three pre-configured runners for end-to-end workflows: Quote-to-Cash, eCommerce, and Billing. This is the single canonical collection.

---

## Environment

**`Agentforce Revenue Management v68.0.postman_environment.json`** — Canonical environment file for the Agentforce collection with 292 variables covering all API domains. Configure `url`, `clientId`, and `clientSecret` for your org, check the Setup Runner's name variables (see [Names the Setup Runner looks up](#names-the-setup-runner-looks-up)), then run the Setup Runner to populate the variables it looks up. The record-ID variables added for the 264 requests start empty: set them from your org before running those requests.

---

## Setup

1. Import `Agentforce Revenue Management APIs (v68.0).postman_collection.json` and `Agentforce Revenue Management v68.0.postman_environment.json` into Postman
2. Set `clientId` and `clientSecret` for your Connected App (client_credentials flow)
3. Set `url` (defaults to `https://login.salesforce.com`)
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
- Authoring guidance: `.cursor/skills/revenue-cloud-docs/SKILL.md`.

---

## Authentication

All requests use OAuth 2.0 client credentials flow. The collection-level pre-request script handles token acquisition and automatic refresh:

1. The pre-request script checks whether the cached token is expired
2. If expired, it calls `{{url}}/services/oauth2/token` with your `clientId` and `clientSecret`
3. The token is stored in the environment and injected as a Bearer header
4. All endpoints inherit authentication from the collection level — no per-request configuration needed

On first run, provide `clientId`, `clientSecret`, and `url`. Subsequent requests refresh automatically. A `401 Unauthorized` response means the credentials are invalid or the token endpoint URL is incorrect.

---

## Environment Variables

### Required (configure manually)

| Variable | Description | Example |
|----------|-------------|---------|
| `url` | Salesforce login URL | `https://login.salesforce.com` |
| `clientId` | Connected App consumer key | *(from your org)* |
| `clientSecret` | Connected App consumer secret | *(from your org)* |
| `_endpoint` | Salesforce org instance URL | `https://your-org.my.salesforce.com` |
| `version` | API version | `68.0` |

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

The runners set the IDs they create or look up as they go (`transactionId`, `quoteId`, `orderId`, `billingOrderId`, `ecomQuoteId`, `ecomOrderId`, `billingScheduleId`, `invoiceId`, `appliedToId`, `paymentId` and others), and the eCommerce Runner records the discovered product's selling model (`ecomSellingModelType`, `ecomPricingTermUnit`) and the Quote-to-Cash Runner its quote start date (`quoteStartDate`). A lookup step fails and stops the run rather than continue on a stale ID, after retrying an empty result when the record is written asynchronously; the steps that create a quote or an order, or activate one, also stop the run when they fail or return no ID. Every other record-ID variable starts empty; set it from your org before running the request that uses it.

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
1. Step 1 finds a billing schedule of the order that is ready for invoicing. Activating the order creates its schedules, one per order product; the Create Standalone Billing Schedules API refuses an order that already has them, so the runner doesn't call it.
2. Billing → Billing: Generate Invoice, as a Draft; Step 2b finds the Draft invoice that carries the schedule.
3. Billing → Billing: Post Draft Invoice; Step 3b waits for the invoice to post and finds a line with at least 10 left.
4. Step 3c creates a processed payment of 10 for the account, recorded as taken outside Salesforce, in the invoice's currency in a multi-currency org. It is created after posting because an org with Application of Payments to Posted Invoices turned on applies an account's open processed payments during the invoice run.
5. Billing → Billing: Apply Payment, to that invoice line.

The lookups retry an empty result; any lookup that finds nothing, or a payment create that fails, stops the run.

---

## Troubleshooting

**401 Unauthorized**
- Verify `clientId` and `clientSecret` are correct for your Connected App
- Confirm `url` is set to the correct login endpoint
- Check that the Connected App has the OAuth scopes `api` and `refresh_token`
- Try running the first request again to trigger a fresh token fetch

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

**pn.execution / pm.execution errors in test scripts**
- The collection uses `pm.execution.setNextRequest(null)` — if you see `pn.execution` references, fix the reference by hand in the canonical collection JSON

---

*Collections: Winter '27 (Release 264, API v68.0), routes and fields from the 264 developer guide; every request but five write calls run against a live 264 org. Reference guides: Release 264 (Winter '27, API v68.0).*
