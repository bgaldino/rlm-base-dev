# Sales Transaction (Order) — Contracts

> ✅ VERIFIED LIVE end-to-end [Measured: 2026-06-25, 262, scratch org], API v67.0.
> The direct-Order kind (`sales_txn_order`) reaches a
> **Posted invoice** ($450) via PST place → activate
> → BillingSchedule + Asset → generate → post, **provided** the harness
> creates the `AppUsageAssignment` "RevenueLifecycleManagement" row before
> activating. Without that row, activation no-ops silently and produces no
> downstream artifacts. With it, the activation path is identical to the
> quote kind.
>
> **Request examples below read `v68.0` (the Release 264 target) but every capture
> was taken at `v67.0`** — the verification org's maximum, so a v68.0 call was not
> merely untried there, it was impossible. Treat `VERIFIED LIVE` as attesting to
> the body, response shape, and sequencing, *not* to the version in the path. Any
> version appearing inside a captured *response* is what the server returned and is
> left as recorded. Re-verification on a fresh 264 org is tracked in
> [`followups.md`](followups.md#release-264-re-verification).
> Partial fresh-264 re-exercise: profile and no-profile direct-order controls
> reached Posted invoices. An initial no-profile probe needed its existing
> contact and Account billing fields copied onto the test Order before
> activation; a later ordinary one-line no-profile smoke passed with current
> harness auto-fill. Both paired
> Posted invoices read 450 pre-tax plus 45 tax, with `TotalAmountWithTax` and
> `Balance` 495, null `BillingProfileId`, and the Account in `BillingAccountId`.
> Each had one InvoiceLine linked to its manifested schedule and product, and
> both invoices linked to their Orders. These results do not validate every
> direct-order request/response shape.
>
> The order-path lifecycle drives `opportunity_created → order_draft →
> order_activated → usage_upload → invoice_draft → invoice_posted`. Shared
> foundations (environment, object describes, terminal-state detection,
> timing / sequencing rules, permissions) live in
> [`contracts-shared.md`](contracts-shared.md); the activation, BillingSchedule
> polling, generate, post, and AssetActionSource queries are unchanged from
> the quote path documented in [`contracts-sales-txn-quote.md`](contracts-sales-txn-quote.md).
> This file captures what's **different** about the place step and the
> activation-gating record.

## Lifecycle steps — endpoints, bodies, responses

### 1. Opportunity (NOT SUPPORTED on this kind)

The direct-Order PST chain has no Opportunity step. **The R262 `Order` sobject
has no `OpportunityId` field** — verified via describe
[Measured: 2026-06-25, 262, scratch org]:

```
$ sf sobject describe --sobject Order --target-org <sf_alias> \
    | jq '[.fields[] | select(.name | test("[Oo]pportunity"))]'
[]
```

Sending `OpportunityId` on the PST Order graph returns
`INVALID_FIELD` ("No such column 'OpportunityId' on sobject of type Order")
and rejects the entire place call. The harness pins this at the config layer:
`with_opportunity: true`, `opportunity_stage: <…>`, and
`target_stage: opportunity_created` are all rejected at parse time when
`kind: sales_txn_order`. To link a transaction to an Opportunity, use
`kind: sales_txn_quote` instead — `Quote.OpportunityId` IS writable on R262.

### 2. Order — Place Sales Transaction (PST) — ✅ VERIFIED LIVE

- **Endpoint:** `POST /services/data/v68.0/connect/rev/sales-transaction/actions/place`
  (same endpoint as the quote graph; the discriminator is the graph shape).
- **Body:** Order header + `OrderAction(Type=Add)` + N OrderItem children,
  with each child's `OrderActionId` pointing at the action.
  Minimum working payload, live-verified:
  ```json
  {
    "pricingPref": "System",
    "taxPref": "Skip",
    "graph": {
      "graphId": "createOrderDirect",
      "records": [
        { "referenceId": "refOrder",
          "record": { "attributes": {"method":"POST","type":"Order"},
                      "Name": "<name>",
                      "AccountId": "<accountId>",
                      "Pricebook2Id": "<standardPbId>",
                      "EffectiveDate": "<ISO>",
                      "Status": "Draft",
                      "Description": "<runTag>" } },
        { "referenceId": "refOrderAction",
          "record": { "attributes": {"method":"POST","type":"OrderAction"},
                      "OrderId": "@{refOrder.id}",
                      "Type": "Add" } },
        { "referenceId": "refOrderLine0",
          "record": { "attributes": {"method":"POST","type":"OrderItem"},
                      "OrderId": "@{refOrder.id}",
                      "OrderActionId": "@{refOrderAction.id}",
                      "Product2Id": "<prodId>",
                      "PricebookEntryId": "<pbeId>",
                      "Quantity": "1",
                      "ServiceDate": "<ISO>",
                      "SubscriptionTerm": 1 } }
      ]
    }
  }
  ```
- **Response:** `{ isSuccess, salesTransactionId, errorResponse:[ {errorCode,message,referenceId} ], contextDetails }`.
  On success `salesTransactionId` = the **Order id** (`801…`), parallel to
  how the quote graph returns a Quote id (`0Q0…`).
- **Async:** synchronous; the response carries the Order id directly.
- **GOTCHAS (verified live, all important):**
  1. **`OrderItem.StartDate` does NOT exist** on R262 — use **`ServiceDate`** for
     the line start date. (`OrderItem` has `ServiceDate`, `EndDate`, and a
     few other date columns; not `StartDate`.)
  2. **`OrderItem.SubscriptionTermUnit` does NOT exist** — only
     `SubscriptionTerm` (int). The unit is inherited from the PBE-bound
     `ProductSellingModel` (same rule as the quote path's "selling model
     comes from the PBE"). EndDate is auto-derived as
     `ServiceDate + SubscriptionTerm − 1 day` (inclusive convention,
     parallel to the quote path).
  2a. **`OrderItem.BillingFrequency` does NOT exist** — the field is
     **`BillingFrequency2`** (`QuoteLineItem` has `BillingFrequency`). The
     harness writes `BillingFrequency2` on order lines. `PeriodBoundary` exists
     on both objects [Repo: scripts/erd/schema_diff/264-schema.json]. A Place
     that sets `BillingFrequency` on an OrderItem is refused (`INVALID_FIELD`)
     and fails the whole Place [Measured: 2026-11-30, 264, fresh default scratch build].
  3. **`OrderItem.Discount` (percent input) round-trips on readback.**
     This DIVERGES from `QuoteLineItem.Discount`, which reads back `0` even
     when applied. Verified live: `Discount = 25` on qty 2 produced
     `NetUnitPrice = 337.50`, `NetTotalPrice = 675`, and `Discount = 25`
     persisted on the OrderItem row.
  4. **`OrderAction(Type=Add)` is REQUIRED; each `OrderItem.OrderActionId` is optional.**
     With an OrderAction in the graph, OrderItems that omit `OrderActionId`
     are linked to it automatically. With no OrderAction, the lines get none
     and the RLM AppUsageAssignment is refused ("OrderActionId is required for
     this Order") [Measured: 2026-11-30, 264, fresh default scratch build]. The harness still sets
     it on each line [Repo: scripts/txn_data_harness/lifecycle.py].
  5. **PST commits the Order header even when `isSuccess:false`** for
     pricing-engine failures (e.g. `END_DATE_MISSING`) — same orphan rule as
     the quote path. Parse-time failures (e.g. `INVALID_FIELD` for unknown
     columns) return `salesTransactionId=""` and commit nothing.
  6. **`Order.ShippingCity/Street/State/PostalCode/Country` are null** after
     PST place. The engine does NOT auto-copy from `Account.ShippingAddress`.
     Activation requires shipping address to be set first (see step 3 below),
     identical to the quote-path requirement.
  7. **Bundle expansion** works identically to the quote path. Sending one
     flat OrderItem whose `Product2Id` is a `ProductClass='Bundle'` SKU
     resolves the bundle server-side and returns N OrderItems (1 root +
     children) linked via `ParentOrderItemId`. Verified live:
     `QB-COMPLETE` → 5 OrderItems, `Order.TotalAmount = $91,000`.

### 2a. AppUsageAssignment — the activation gate — ✅ VERIFIED LIVE (REQUIRED)

**Without this row, the Order activates as a no-op:** `Status` flips to
`Activated`, `ActivatedDate` is stamped, but **no `BillingSchedule`, no
`Asset`, no `AssetActionSource`, no `AsyncOperationTracker`** is produced.
The activation pipeline doesn't error — it doesn't fire at all. There is
no `RevenueTransactionErrorLog` entry, no failed `FlowInterview`, no
trace. From the platform's perspective, the Order is not a Revenue
Lifecycle Management order until this row is written.

`createOrderFromQuote` creates this row implicitly as part of its
invocable-action commit; PST place against the Order graph does not.

- **Endpoint:** `POST /services/data/v68.0/sobjects/AppUsageAssignment`
- **Body (verified):**
  ```json
  {
    "AppUsageType": "RevenueLifecycleManagement",
    "RecordId": "<orderId>"
  }
  ```
- **Response:** standard sObject create `{ id, success, errors:[] }`.
- **When to call:** after PST place succeeds, **before** PATCHing
  `Order.Status = 'Activated'`. Once the row exists, activation engages the
  Revenue Cloud pipeline and produces BillingSchedule + Asset + the
  matching `AsyncOperationTracker` JobTypes (`AssetizationAsyncJob`,
  `ContextPersistence`) on the same schedule as the quote path.
- **Createable fields:** `AppUsageType` (writable, picklist) and `RecordId`
  (writable, polymorphic id). `Name` is system-managed (reads back as
  "Revenue Lifecycle Management"). The row is **not updateable** — every
  field except those two has `IsCreatable=false`, `IsUpdatable=false`.
- **Already present on quote-path artifacts:** Quote, Order, and Asset
  records all receive `AppUsageAssignment` rows with
  `AppUsageType=RevenueLifecycleManagement` and `RecordId` pointing at
  them, all written automatically by `createOrderFromQuote`'s
  invocable-action plumbing.
- **Why we believe this is the gate:** the assetization async hook
  appears to fan out off the OrderAction commit event but **filter on
  `AppUsageAssignment` membership for the Order id**. Direct PST place
  never wrote that row, so the filter excluded every direct-place order
  and the activation flip was a no-op. Inserting the row before
  activation closes the gap end-to-end.

### 2b. Set shipping address — ✅ VERIFIED LIVE (REQUIRED post-AppUsageAssignment)

Once `AppUsageAssignment` exists, the platform applies the same activation
gate as the quote path: `FAILED_ACTIVATION "Enter the shipping address
associated with the account, and try again."` PST place does not copy the
address from the Account; the harness must PATCH the Order with the
account's shipping fields before flipping `Status`.

This is the same step as
[`contracts-sales-txn-quote.md` § 4 — Activate Order, including the shipping-address PATCH](contracts-sales-txn-quote.md#4-activate-order---verified-live-mechanism-corrected).
The PATCH body, response (204 No Content), and fields are identical.

> **Design rule (per direction, 2026-06-25):** keep the
> `set_shipping_address()` call in the order-kind flow even on releases
> where the platform may relax the requirement. Consistency with the
> quote path keeps demo data uniform and protects against future
> tightening of the gate.

### 3. Activate Order — ✅ VERIFIED LIVE (mechanism identical to quote path)

- **Endpoint:** `PATCH /services/data/v68.0/sobjects/Order/<id>` body
  `{ "Status": "Activated" }`. Returns 204 No Content on success.
- **PRECONDITIONS** (both REQUIRED, both verified live):
  1. `AppUsageAssignment` row exists for the Order id (see § 2a).
  2. Order shipping fields populated (see § 2b).
  Shared quote-path re-probe on 2026-06-25 confirmed `Order.BillToContactId`
  and `Order.Billing*` address fields are not activation / invoice-post
  preconditions on this R262 org; the direct-order path therefore mirrors the
  same shipping-only address write unless a future org/release proves otherwise.
  On 264 this harness path (which writes shipping only) still reached a Posted invoice
  [Measured: 2026-11-25, 264, scratch org, Line Level]. A manually built direct-Place
  order with no address fields, on an account with no addresses or contacts, was refused
  ("Enter the billing address, shipping address, and bill to contact associated with the
  account"); on an account with addresses and a contact the same Place activated with
  shipping only,
  shipping plus `BillToContactId`, or shipping plus billing. Those orders had no
  `AppUsageAssignment` and activated as plain orders, so this does not test the RLM
  activation gate or billing schedules
  [Measured: 2026-11-30, 264, fresh default scratch build]. The harness's guard already
  refuses an account with no shipping address. A separate API v68 fresh
  Enterprise scratch probe compared existing US/USD accounts with and without a
  `BillingAccount` row. The no-profile direct Order first failed activation
  without `BillToContactId` or billing address fields; adding only the existing
  contact still failed. Populating the Order's `BillToContactId` and copying the
  Account's existing Billing* fields allowed activation; the Order also had the
  required shipping fields. With the `AppUsageAssignment`, activation produced
  a schedule and asset. This shows the profile row alone does not explain
  activation; the Order's bill-to/contact/address inputs also matter. Both
  profile controls reached Posted invoices, with one line tied to the manifested
  BillingSchedule. See
  [`contracts-shared.md`](contracts-shared.md#billing-profile-schema-and-probe-preflight).
- **Effect:** identical to the quote-path activation — fires
  `AssetizationAsyncJob` (`AsyncOperationTracker.ReferenceEntityId =
  <orderId>` reaches `Status=Completed`), creates one `BillingSchedule`
  per OrderItem in `Status=ReadyForInvoicing`, and creates the
  `AssetActionSource → AssetAction → Asset` chain with
  `AssetAction.CategoryEnum = 'Initial Sale'`.
- **Harness checkpoint rule:** `reached_stage = "order_activated"` means
  the activation PATCH succeeded and the derived BillingSchedule + Asset
  barriers have completed. Polling logic from
  [`contracts-sales-txn-quote.md` § 4](contracts-sales-txn-quote.md#4-activate-order---verified-live-mechanism-corrected)
  is reused as-is.

### 4. Usage consumption, BillingSchedule polling, Asset attribution

Identical to the quote-path contracts. See
[`contracts-sales-txn-quote.md` § 4b / 4c / 4d](contracts-sales-txn-quote.md#4b-usage-consumption--transactionjournal-create-sobject-collections---documented-needs-live-verification).
The `AssetActionSource` query (`ReferenceEntityItemId IN (SELECT Id FROM
OrderItem WHERE OrderId = '<orderId>')`) returned the expected single
Asset row on the direct-Order probe.

### 5. Invoice generate → post — ✅ VERIFIED LIVE

Identical to
[`contracts-sales-txn-quote.md` § 6](contracts-sales-txn-quote.md#6-invoice-generate--post---verified-live-full-chain-to-posted).
The probe ran:

- `POST .../invoicing/invoices/collection/actions/generate` with the
  activation-produced `BillingSchedule.Id` → `success=true`,
  `requestIdentifier`. Draft invoice appeared
  within ~15 seconds with `TotalAmount = 450`.
- `POST .../invoicing/invoices/collection/actions/post` →
  `statusURL → AsyncOperationTracker(JobType='InvoiceDraftToPosted')`
  reached `Completed`. Invoice landed `Status=Posted`,
  `InvoiceNumber` set, `TotalAmount = 450`.

Correlation strategy (`InvoiceLine.BillingScheduleId IN (<all submitted
bsIds>)`) returned the InvoiceId on the first try — same path as the
quote kind.

## Cleanup — ✅ VERIFIED LIVE

- **Draft Order:** `DELETE /services/data/v68.0/sobjects/Order/<id>` →
  HTTP 204. Cascades to child OrderItems.
- **Activated Order:** must be reset to Draft first. Activated direct
  attempt returns
  `[{ "errorCode": "DELETE_FAILED", "message": "unable to modify
  activated or superseded order: cannot delete order, or add or remove
  order products" }]` (HTTP 400). PATCH `Status: "Draft"` (204) then
  DELETE (204).
- **AppUsageAssignment rows:** not user-deletable on a live audit org;
  on a scratch they tag-along with the parent Order record's deletion
  via cascade in most cases (verified for Draft-deleted orders).
- **Activated + Posted invoice probe artifact:**
  The order of the `PHASE0-PROBE-AUA` probe was left intact at the
  end of the probe — Posted invoices on Activated Orders are
  non-deletable through the standard sObject DELETE. The harness's
  normal cleanup task will pick it up via its `DEMO-<run_id>` tag
  convention; the probe artifact is left as evidence that the chain
  works.

## Final implementation contract for `place_order_transaction()`

`lifecycle.place_order_transaction()` MUST do the following in order:

1. Build the PST graph with `Order` root + `OrderAction(Type=Add)` + N
   `OrderItem` children, each child's `OrderActionId` pointing at the
   action's referenceId.
2. POST to `connect/rev/sales-transaction/actions/place`. On
   `isSuccess:false`, raise `LifecycleError("order", …)` with the returned
   `salesTransactionId` (which may be populated on pricing-engine failures
   for cleanup tracking).
3. Extract the Order id from `salesTransactionId`.
4. Immediately POST `AppUsageAssignment {AppUsageType:
   "RevenueLifecycleManagement", RecordId: <orderId>}`. Raise
   `LifecycleError("order", "AppUsageAssignment create failed: …", record_id=orderId)`
   on failure. **This is the critical step that no documentation surfaces.**
5. Return `(order_id, order_number)` — `order_number` is read from the
   readback (`SELECT OrderNumber FROM Order WHERE Id = <id>`), since the
   PST response doesn't include it.

`steps.run_order_direct()` then proceeds: `set_shipping_address(order, account)`
→ `activate_order(order)` → `poll_billing_schedules` + `poll_assets` — all
reused as-is from the quote-path implementation.

## Probe inventory (2026-06-25, Release 262 scratch org)

| Tag | Outcome |
| --- | ------- |
| `PHASE0-PROBE-3` | Direct-place succeeded; activation no-op (deleted) |
| `PHASE0-PROBE-BUNDLE` | Bundle expansion verified (5 lines, $91k); deleted |
| `PHASE0-PROBE-DISC` | Discount round-trip verified; deleted |
| `PHASE0-PROBE-ORPHAN` | Pricing-engine failure orphan verified; deleted |
| `PHASE0-PROBE-ACT` | OrderAction-in-graph alone insufficient; deleted |
| `PHASE0-PROBE-TYPE` | `Order.Type=New` no effect; deleted |
| `PHASE0-PROBE-DIAG` | Diagnostic — null `BillToContactId` confirmed not the gate; deleted |
| `PHASE0-PROBE-AUA` | **Full success: BillingSchedule, Asset, Posted invoice, $450.** Retained as evidence. |
