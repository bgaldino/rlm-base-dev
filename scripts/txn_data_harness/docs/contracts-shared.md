# Shared Contracts

## Environment verified

- **Org:** Revenue Cloud R262 scratch org with the QB demo dataset loaded.
- **API version:** `67.0` is present (org max == `67.0`); the tool defaults to `68.0`.
- **Auth (verified):**
  - Token → `sf org auth show-access-token --target-org <alias> --json` returns
    **only** `{ result: { accessToken } }` (no instanceUrl).
  - Instance URL → `sf org display --target-org <alias> --json` returns
    `result.instanceUrl` (non-secret). Two calls; see plan Auth section.

## Transaction currency (R264 / API 68.0, verified 2026-09-14)

Verified on a fresh `ent-sb0` scratch org after the full `prepare_rlm_org`
build completed through the build harness, with QuantumBit multi-currency data:

- Account-default USD resolved the USD PBE and created a USD Opportunity and
  Quote. SOQL confirmed the QuoteLineItem referenced that USD PBE.
- An explicit EUR pin on the same USD account created an EUR Quote without
  an Opportunity and an EUR direct Order. SOQL confirmed both headers and
  their line-item PBEs were EUR.
- Resuming the EUR Quote to `order_draft` with its manifest and account name,
  without the original currency config, retained the exact EUR PBE. The
  resulting Order and OrderItem PBE were EUR.
- Single-currency discovery omits `CurrencyIsoCode` after the org rejects that
  field. Payload omission is covered offline; this R264 write verification
  used a multi-currency org.

**QuantumBit Opportunity constraint:** `RLM_Default_Opportunity_Currency` is
an existing before-create flow that overwrites the requested Opportunity
currency with the Account currency. An EUR quote with `with_opportunity: true`
on a USD account therefore failed PST placement with
`FIELD_INTEGRITY_EXCEPTION`; the created Opportunity remained USD. Currency
selection does not disable or bypass this flow. Use the account currency when
including an Opportunity on these builds, or omit the optional Opportunity
for a cross-currency quote. The failed placement also left a Quote header,
consistent with the partial-write contract below. These checks stopped at
Quote placement / draft Order; they do not certify cross-currency billing.

## Object describes — polling FK fields (VERIFIED live)

| Object | `createable` | Polling FK | `referenceTo` | Notes |
|--------|--------------|------------|---------------|-------|
| **Invoice** | **false** (system-generated — confirms premise) | **`ReferenceEntityId`** | `CreditMemo, Opportunity, Order, OrderSummary, Quote` | Poll by `ReferenceEntityId = '<orderId>'`. ✓ |
| **BillingSchedule** | **false** | **`ReferenceEntityId`** | `Order, OrderSummary, Quote` | Also `ReferenceEntityItemId` → `OrderItem` for line-level. |
| **Asset** | true | **none** (no `ReferenceEntityId`) | — | Has `AccountId` + `Product2Id`, but those are not unique enough for harness attribution. **Poll via `AssetActionSource → AssetAction.AssetId` by OrderItem**, filtered to `AssetAction.CategoryEnum = 'Initial Sale'`. |
| **Order** | true | — | `QuoteId`, `AccountId`, `LegalEntityId`, `PaymentTermId` | Custom tag-field candidate present: **`RLM_Billing_Profile__c`** → `BillingAccount`. Standard `Description` field used for run_id tag. |

## Terminal-state detection (VERIFIED live — picklists + error log)

This resolves the plan's "async failure detection" open item.

- **Invoice.Status** values:
  `Draft`, `Draft In Progress`, `Pending`, `Posting In Progress`, `Posted`,
  `Canceled`, `Error`, `Void In Progress`, `Voided`, `Split In Progress`, `Split`,
  `Split Draft`, `Split Posting In Progress`, `Split Posted`, `Split Canceled`,
  `Split Error`, `Split Void In Progress`, `Split Voided`, `Processing`.
  - **Generate success:** terminal `Draft` (transient `Draft In Progress` / `Processing`).
  - **Post success:** terminal `Posted` (transient `Posting In Progress`).
  - **Failure:** **`Error`** (and `Split Error`).
- **BillingSchedule.Status** values:
  `ReadyForInvoicing`, `CompletelyBilled`, `Processing`, `Error`,
  `WaitingForMilestoneEventAccomplishment`.
  - **Success:** `ReadyForInvoicing` / `CompletelyBilled`. **Failure:** `Error`.
- **`RevenueTransactionErrorLog`** — exists, `queryable: true`. Relevant FKs:
  `PrimaryRecordId`, `RelatedRecordId`, **`AsyncOperationTrackerId`**,
  `BillingScheduleGroupId`. → `AsyncOperationTracker` is real on this org; failures
  correlate via `PrimaryRecordId` / `AsyncOperationTrackerId`.

**Polling rule (locked):** poll the target object's `Status` by validated FK until
it reaches a success state; treat `Error` (or timeout) as failure and query
`RevenueTransactionErrorLog` (by `PrimaryRecordId` / `AsyncOperationTrackerId`) for
the reason. Never treat a poll timeout as success.

### Billing profile schema and probe preflight

[Measured: 2026-12-29, 264 fresh Enterprise scratch, read-only describe and
scenario preflight] `BillingAccount.AccountId` references `Account`,
`BillingAccount.IsDefaultBillingProfile` exists, and
`Order.RLM_Billing_Profile__c` references `BillingAccount`.
`BillingScheduleGroup.BillingAccountId` references `Account`, and its
`PaymentTermId` references `PaymentTerm`. `BillingSchedule.BillingAccountId`
also references `Account`; `Invoice.BillingAccountId` is required and references
`Account`; `Invoice.BillingProfileId` is nullable and references
`BillingAccount`.
`AssetActionSource` has `AssetActionId` and `ReferenceEntityItemId`; it does
not have `AssetId`, `OrderItemId`, or `CategoryEnum` fields. Asset lookup and
category are through its related `AssetAction` record.

The read-only preflight compared one requested `invoice_posted` transaction for
the shipped Infinitech and Global Media examples: both accounts resolved to
USD and had billing/shipping addresses and a contact; the former had a default
BillingAccount profile and the latter had no BillingAccount row. The standard
harness plan capped only Global Media at `order_draft` for the two PST paths;
invoice ingestion remained at `invoice_posted`. No lifecycle writes were made
for that comparison. These facts establish schema and plan behavior only, not
activation, schedule, asset, invoice, or fallback behavior. The paired scratch
experiment is documented in
[`billing-profile-diagnostic.md`](billing-profile-diagnostic.md).
Global Media is in Canada, so it was not a close geographic match for
Infinitech. The paired quote and direct-order comparison used Apex Dynamics as
the no-profile account after confirming it was USD, had US billing/shipping
addresses and a contact, and resolved the same eligible SKU.

[Measured: 2026-12-29, API v68, fresh Enterprise scratch] Sanitized paired
results:

| Path / account shape | Preview and execution evidence | Billing readback |
|---|---|---|
| Quote, default BillingAccount profile | Case 9 planned to `invoice_posted`; ordinary run reached `order_draft`, then ordinary steps reached activation, Draft, and Posted. Two OrderItems, two ready schedules, and two asset sources. | Order profile and explicit term were null. Posted Invoice used the Account in `BillingAccountId`, `BillingProfileId` null, and the default PaymentTerm. Two InvoiceLines linked to the two schedules. |
| Quote, no BillingAccount row | In the initial pre-0B plan, case 9 capped at `order_draft`; the isolated diagnostic continued that same manifest to activation, Draft, and Posted. After 0B, an ordinary one-line quote smoke passed the current guard and reached Posted. | Case 9 schedule groups used Account and default PaymentTerm. The two-line Posted Invoice used the Account in `BillingAccountId`, `BillingProfileId` null, and the same PaymentTerm. The ordinary smoke Posted Invoice used 450 pre-tax, 45 tax, and 495 with tax. |
| Direct Order + AppUsageAssignment, profile and no-profile controls | The initial no-profile activation probe failed without Order bill-to/contact/address fields; contact alone still failed. Copying the existing contact and Account billing fields onto that Order allowed activation. Both controls produced a schedule and asset, then reached Posted. A later ordinary one-line no-profile direct-order smoke passed with the current harness auto-fill. | Both paired Posted invoices read 450 pre-tax, 45 tax, `TotalAmountWithTax = 495`, `Balance = 495`, null `BillingProfileId`, and Account `BillingAccountId`. Each had one InvoiceLine linked to its manifested schedule and product; invoices linked to their Orders. The ordinary smoke read the same one-line 450 + 45 = 495 result. |
| Invoice ingestion, with / without profile | Four independent API v68 Draft and direct-Posted ingests on fresh Enterprise scratch (one of each status per account); no BillingAccount profile was created. | All four were External, had the matching Account as `BillingAccountId`, null `BillingProfileId`, total 10, and one Charge InvoiceLine for 10 with zero tax. |

Both quote accounts were USD with US billing and shipping addresses, a contact,
and the same eligible SKU. These results establish success for the tested
quote-path cases under the diagnostic; they do not establish a universal
fallback chain for accounts missing contact/address prerequisites. See the
[`billing-profile-diagnostic.md`](billing-profile-diagnostic.md) for the probe
scope and readback fields. For quote invoices, the two-line case-9 Posted
invoices read `TotalAmount = 936.98`, line `TaxAmount` sum `93.70`, and
`TotalAmountWithTax = 1030.68`; the one-line ordinary smoke read 450 pre-tax,
45 tax, and 495 with tax. Direct Draft invoices read 450 pre-tax, 45 estimated
tax, `TotalAmountWithTax = 495`, and `Balance = 495`. Treat these as observed values for the tested settings,
not a fixed tax rate.

---

## Timing & Sequencing (live-verified — read before writing `lifecycle.py`)

The chain is **sequential with hard barriers**, not a fire-and-forget batch. Each
of these is a real ordering hazard observed on a live R262 scratch org:

1. **Synchronous spine, async tail.** PST place → createOrderFromQuote → Order
   `Status` PATCH all return their result inline (no polling). The billing tail
   (BillingSchedule generation, invoice generate, invoice post) is **asynchronous** —
   a `success:true` response means *accepted*, **not** *done*. The tool must poll
   after every billing step.

2. **Mandatory pre-activation ordering — set shipping address BEFORE activate.**
   `createOrderFromQuote` does **not** copy the account's shipping address onto the
   Order, and activation hard-fails `FAILED_ACTIVATION` without it. Sequence is
   strictly: create order → **PATCH order shipping address** → PATCH `Status=Activated`.
   Reversing the last two fails. Live re-probe [Measured: 2026-06-25, 262, scratch org]
   confirmed the current R262 org does **not** require
   `Order.BillToContactId` or `Order.Billing*` address fields for activation,
   BillingSchedule generation, invoice generation, or posting: those fields remained
   null while the invoice reached `Posted`.
   On 264 a direct-Place order without `AppUsageAssignment`, on an account with addresses
   and a contact, activated with shipping only
   [Measured: 2026-11-30, 264, fresh default scratch build];
   see `contracts-sales-txn-order.md` → Activate Order.

3. **Activation is the billing trigger — don't poll for BillingSchedule before it.**
   BillingSchedule (and Asset) are generated *as a consequence of* activation. They
   do not exist between create-order and activate; only start polling for them after
   the activate PATCH returns 2xx.

4. **Invoice generate lag: ~10–15s, and NO `statusURL`.** The generated invoice row
   was absent at +5s and present (Draft) by ~+15s. Generate returns only
   `{requestIdentifier, success, errors}` — there is **no tracker URL to GET** (and
   generate emits no AsyncOperationTracker at all). Must poll by query — deterministically
   via `InvoiceLine.BillingScheduleId = <bsId>` (see correlation note) — with backoff;
   do not read-after-write immediately.

5. **Generate vs. post async asymmetry.** Post **does** return a `statusURL` →
   AsyncOperationTracker (deterministic completion signal); generate does not. The
   poller therefore needs two modes: query-poll after generate, tracker-GET after
   post. (Field is spelled `statusURL`.)

6. **Don't post until the draft is queryable.** Because generate is laggy, posting
   immediately after a `success:true` generate can race the draft's existence. Gate
   post on having actually found the Draft invoice id via poll — not on the generate
   response alone.

7. **PST commits the Quote header even on failure (`isSuccess:false`).** A failed
   place still leaves a real orphan Quote. Sequencing implication: a mid-chain
   failure does not roll back upstream artifacts — the manifest must record each id
   at the stage it's created so cleanup can find partials.

8. **PATCH returns 204 (empty body).** Activation/tagging PATCHes succeed with an
   empty 2xx — the client must treat empty-body 2xx as success and not JSON-parse it.

9. **Concurrency model.** The per-record spine is serialized by these barriers, so
   the throughput win is running **independent scenarios in parallel** (overlapping
   each other's poll waits), not parallelizing within one record's chain.

## Required permission sets

Probes ran as an org admin and all calls succeeded. The harness is designed to
run as an admin; the minimal PSL/PS for a non-admin integration user is out of
scope for this contract (likely the RLM/Billing permission sets the build
assigns).

## Composite Batching Decision

Composite is intentionally skipped because CRUD round-trips are not the
meaningful wall-clock cost:

- The lifecycle spine is **async-poll-bound**, not request-bound. Wall-clock is
  dominated by the generate (~10–15s) and post (~12s) polling barriers, plus
  BillingSchedule/Asset waits — not by HTTP round-trip count. Batching the handful
  of non-Connect CRUD calls (Opportunity create, tag/link PATCHes) into one
  Composite request saves a few hundred ms against ~30s of unavoidable polling.
- The Connect **action** endpoints (PST place, createOrderFromQuote, activate,
  invoice generate/post) **cannot** be Composite-merged anyway — Composite is for
  the sObject/connect-record REST API, and each action has a polling barrier before
  the next. The spine stays sequential regardless.
- The real throughput win — **scenario-level concurrency** with a
  session-per-worker thread pool — overlaps those poll waits across independent
  scenarios. That is where the parallelism budget belongs.

Revisit only if a future profiling run shows CRUD round-trips are a measurable
fraction of wall-clock (they are not today). `SfRestClient` is the single place a
`composite()` verb would land if that ever changes.
