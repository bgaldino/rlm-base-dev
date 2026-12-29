# Transaction Data Harness — Follow-ups & Open Questions

Companion to `../CONTRACTS.md`. **The contract docs are the source of
live-verified truth** — only behaviors that have been probed against
a live org belong there. This file is the inverse: known gaps, things
that *look* like they work but haven't been live-verified, anomalies
spotted in passing, and probes that would generalize a finding.

This is an evidence notebook, not an operator guide. Evidence is given as neutral
`[Measured: date, release, scratch org, Level]` tags; the repo is public, so real
org aliases, run ids, record ids and order and invoice numbers stay out of it.
User-facing docs should use placeholders or explicitly labeled QB example data.

## How to use this file

- **Adding an item.** When you spot a gap or anomaly while working on
  the harness — anywhere — add an entry here rather than asserting
  the answer in the contract docs. Include: what's open, why it matters,
  what would prove it, and a back-link to whichever contract / README /
  scenarios section the question relates to.
- **Resolving an item.** When a probe lands a definitive answer:
  1. Write the finding into the relevant contract doc (with a `[Measured: date,
     release, scratch org, Level]` tag).
  2. Move this entry to the [Resolved](#resolved) section below
     with a one-line summary and the contract anchor.
  3. Update any user-facing doc (`../scenarios/README.md`,
     `../AI_TOOLS.md`) that pointed at the now-resolved gap.
- **Status legend.** Use these prefixes so the open list scans
  quickly:
  - `[gap]` — behavior is unspecified / untested; the harness
    currently sidesteps it.
  - `[anomaly]` — a readback surprised us; need to characterize
    before generalizing.
  - `[probe]` — a specific experiment that would resolve a gap
    or anomaly. Usually one PST call + one SOQL.
  - `[verify]` — something the contract docs *assert* but that hasn't
    been re-verified after a relevant change (release upgrade,
    schema change, etc).

---

## Open

### Release 264 re-verification

- `[verify]` **Captured endpoint examples are mostly API v67.0; selected paths
  have API v68.0 re-exercise.** The original contract captures came from a
  Release 262 scratch org with a maximum API version of 67.0, so the v68.0
  requests shown in those captures could not be issued there. Fresh Enterprise
  API v68.0 scratch probes have since exercised the case-9 quote path with and
  without a BillingAccount profile through Posted, a one-line no-profile quote
  through the ordinary harness, paired direct-order controls through Posted
  after populating the no-profile Order's contact and billing fields, an
  ordinary one-line no-profile direct-order smoke through Posted with current
  harness auto-fill, and simple non-taxable invoice ingestion
  (one Draft and one direct-Posted invoice per profile shape). The banners in
  `contracts-sales-txn-quote.md`, `contracts-sales-txn-order.md`, and
  `contracts-invoice-ingestion.md` say so explicitly and point here.
  - The original request bodies, response shapes, async barriers, and sequencing
    rules remain documented as measured on the v67.0 capture org. Do not infer
    that every one has the same wire shape at v68.0 from the selected path
    re-exercises below.
  - What remains unverified: captured request/response shapes and returned
    `statusURL` versions have not all been re-captured at v68.0. The newer probes
    establish only the exercised path and payload shapes listed above; they do
    not verify every contract endpoint or scenario variant.
  - What this entry does **not** cover: that every documented *scenario* behaves
    identically on 264. The quote contract separately records discounts, bundles,
    selling-model rules, proration, and end-date fan-out, and ingestion has Draft,
    taxable, and non-taxable variants — a happy-path run exercises none of those,
    so it cannot establish that their request/response shapes are unchanged.
    Re-verifying the scenario matrix is a larger job and belongs in its own entry
    if 264 turns out to move any of it.
  - `[probe]` Re-capture remaining request/response shapes on a **fresh** 264
    scratch org (not a 262 org upgraded to 264). Prioritize tax-on and multi-line
    ingestion, and special quote
    variants. Reaching a stage establishes only that tested path; record changed
    response shapes and the `statusURL` version before broadening a contract.
  - Captured **responses** keep the `v67.0` paths the server actually returned
    (e.g. the post `statusURL` in `contracts-sales-txn-quote.md` and
    `contracts-invoice-ingestion.md`). Those are evidence, not instructions —
    leave them alone. If 264 returns a `v68.0` `statusURL`, that is a finding to
    record here, not a value to pre-emptively edit.
  - Partial evidence [Measured: 2026-11-25, 264, scratch org, Line Level]
    (API v68.0): while verifying the settlement stages, `sales_txn_quote`,
    `sales_txn_order` and `invoice_ingestion` (Posted, non-taxable) each reached
    a Posted invoice through the harness at `v68.0` (runs in
    [`contracts-billing-settlement.md`](contracts-billing-settlement.md#live-runs-2026-11-25-line-level)).
    Response shapes (for example the post `statusURL` version) were not
    captured, so this entry stays open.
  - Additional fresh-scratch evidence [Measured: 2026-12-29, API v68.0, fresh
    Enterprise scratch]: the paired case-9 quote path reached Posted with a
    default profile and with no profile (the latter via the isolated diagnostic);
    an ordinary one-line no-profile quote also reached Posted. Paired direct-order
    controls reached Posted; the no-profile Order needed its existing contact
    and Account billing fields populated before activation. Each Posted Invoice
    had one line linked to its manifested BillingSchedule and product. Four
    independent ingestion records covered Draft and direct-Posted, one of each for both
    profile shapes. These probes narrow the open question to remaining endpoint
    response captures and untested variants; they do not close the entire matrix.

### Standalone-billing Posted ingestion

Posted ingestion is live-verified end-to-end against both non-taxable
and tax-on payloads [Measured: 2026-06-25, 262, scratch org]. Remaining gaps
below.

- `[probe]` **Composite Batch / multi-invoice per request.** The ingest action
  accepts an `invoices[]` array (`"invoices": [...]`); today the harness ships
  one invoice per POST and parallelises scenarios in the thread pool. Open:
  - What's the per-request invoice cap (the dev guide notes a Graph record count
    of 500 across the whole `invoices[]` payload — so the cap is per-graph, not
    per-invoice)?
  - Are Composite Graph errors per-invoice (one bad payload doesn't abort the
    batch) or whole-batch (one bad payload rejects all)? Live verify with a 2-
    invoice payload where one references a bogus account.
  - If per-invoice rollback is real, batching N small invoices into one POST is
    the throughput win for high-volume demos (cuts N-1 round-trips and N-1
    AsyncOperationTracker polls).
  - Ref: dev guide → "Invoice ingestion supports a Graph record count of 500."

- `[probe]` **Account.bill_to_contact_id pinning.** The current `_resolve_default_contact_id`
  picks the most-recently-created Contact per account. A scenario may want to
  pin a specific Contact (e.g. the "AP" contact for finance demos). Design knob
  on `InvoiceIngestionScenarioSpec.invoice.bill_to_contact_name` (resolved at
  the same discovery phase as the account).

- `[probe]` **InvoiceAddressGroup address overrides.** Both addresses derive from
  the Account's Billing/Shipping fields today. Open: should the scenario allow
  per-invoice address overrides (different ship-to per line for the same
  invoice)? The dev guide allows distinct `InvoiceAddressGroup` records per
  line, so the API supports it.

### Billing & invoicing

- `[anomaly]` **Monthly-Advance short-span proration denominator.**
  Two `BillingSchedule` rows from `scenarios/sales_txn_quote/14-end-date-overrides.yaml`
  scenarios #3 (Aug 31 → Sep 30, 30 days) and #4 (Jan 31 → Feb 28,
  28 days) both produced `TotalAmount = 1548.39` against
  `BillingPeriodAmount = 1500` — the engine prorated **up** on both,
  using a fixed internal day denominator (~30.97) rather than
  calendar-month days. We do not yet know:
  - Whether the denominator is exactly 30.97 or some other
    constant (`365/12 = 30.4166…`; `1500 × 31/30 = 1550`; neither
    matches 1548.39 cleanly).
  - Whether the over-bill caps at one period or continues linearly
    past `BillingPeriodAmount` as the span grows.
  - Whether the same math applies to Quarterly / Semi-Annual SOMs
    with short spans.
  - `[probe]` Place three Monthly-SOM lines: one at exactly 31 days
    (e.g. 2026-07-01 → 2026-07-31), one at 60 days, one at 365
    days; read back `TotalAmount` and back-solve the denominator.
  - Ref: `contracts-sales-txn-quote.md` → *BillingSchedule fan-out across
    `end_date` scenarios*, observation 4.

- `[gap]` **Per-period BillingSchedule fan-out timing.** At
  activation, every scenario emits exactly **one** `BillingSchedule`
  row spanning the full deal. We assume periodic rows are an
  invoicing-time artifact (driven by `NextBillingDate` advancing),
  but haven't observed the fan-out actually happening — every harness
  flow ends at the first Posted invoice per activation (the settlement
  stages after it credit and pay that invoice; they create no further
  invoices). Open:
  - Do periodic rows ever materialize as separate `BillingSchedule`
    records, or is the single activation-time row the only
    schedule object that ever exists for the deal?
  - If periodic rows do appear, when (next billing cycle?
    explicit re-billing?), and what triggers them?
  - `[probe]` Activate a 3-year Annual deal, post the first invoice,
    advance `NextBillingDate` (or wait/mock), and re-query
    `BillingSchedule` to see if a second row appeared.
  - Ref: `contracts-sales-txn-quote.md` → *BillingSchedule fan-out*,
    observation 1.

- `[gap]` **Quarterly / Semi-Annual activation-time fan-out.** All 9
  scenarios we verified were Annual or Monthly SOMs. We assert in
  the contract docs that "one BillingSchedule per OrderItem at activation"
  generalizes, but Quarterly / Semi-Annual were not exercised.
  - `[probe]` Place a 4-Quarterly and a 2-Semi-Annual line, activate,
    confirm one schedule row each.

- `[gap]` **Per-line `end_date:` override coverage.** Scenario #9 in
  `14-end-date-overrides.yaml` puts two SKUs in a `products:` pool —
  one pins `end_date: "6mo"`, the other inherits the scenario
  default. The pool randomizes per transaction, so a `count: 1`
  scenario sometimes draws only one of the two. We have not yet
  observed both lines landing on the same quote with their
  divergent `EndDate`s.
  - `[probe]` Re-run scenario #9 with `count: 5` (or pin the pool
    to always emit both) and read back both `OrderItem.EndDate`
    rows on a single order.
  - Ref: `contracts-sales-txn-quote.md` → *BillingSchedule fan-out*,
    scenario #9 note.

### Subscription terms

- `[gap]` **"EndDate wins" generalization beyond Annual.** Both
  `EndDate`-disagreement probes (`contracts-sales-txn-quote.md` →
  *Probed edge cases*, table 2) used `QB-API-FLEX` (Term Annual SOM).
  We haven't confirmed the same `(EndDate − StartDate) / 365` rule on
  Monthly, Quarterly, or Semi-Annual SOMs — the denominator could shift
  on non-Annual cadences.
  - `[probe]` Repeat the disagreement matrix on a Monthly SOM
    (e.g. `QB-API` with `selling_model: "Term Monthly"`) and a
    Quarterly SOM; check whether `PricingTermCount` is still
    days/365 or switches to days/30 (Months) / days/91.25
    (Quarterly).

- `[gap]` **`SubscriptionTermUnit` silent coercion.** Probe row 3 of
  the disagreement matrix sent `Term=6 Months` with an
  `EndDate` 3 months out against an Annual PSM — the platform
  stored `SubscriptionTermUnit = Annual` (coerced from `Months`).
  The harness's `runner._resolve_term` consistency guard prevents
  this through the normal config path, but we don't know:
  - Is coercion always to the PBE's PSM unit, or could it pick
    something else?
  - Does coercion happen if `SubscriptionTermUnit` matches the
    PSM and `SubscriptionTerm` disagrees with `EndDate`? (Probe
    row 3 conflated both.)
  - `[probe]` Send `Term=6 Annual` with a 3-month `EndDate`
    against an Annual PSM (matching unit, mismatched count) and
    see whether `SubscriptionTerm` reads back as `6` or gets
    coerced.

### Quote / order placement

- `[verify]` **`QuoteLineItem.Discount` reads as `0` post-place.**
  `contracts-sales-txn-quote.md` records this on the original probe;
  Workstream 2 of the polished-babbage plan flagged that the UI
  may persist the discount % via a different call. The harness
  exposes `discount:` and we've live-verified it flows through to
  net price + posted invoice — but the `Discount` field readback
  has **not** been re-probed since the original entry. Worth
  re-confirming on a Release 262 org.
  - `[probe]` Place a single-line QB-API-FLEX with 25% discount
    via the harness, then via the UI on the same org, and diff
    the `QuoteLineItem` rows + captured UI network call. (This is
    the W2 probe from the polished-babbage plan, which was not
    executed in the end-date workstream.)

- `[gap]` **Bundles with mandatory user-input slots.** The contracts
  confirm `QB-COMPLETE` (default-configured bundle) places end to
  end. We assume bundles with mandatory attributes or required
  slots without defaults fail to place but haven't enumerated the
  failure mode — error code, error message, partial state — so
  consumers can't catch and explain it.
  - `[probe]` Identify a bundle in the QB catalog with at least
    one mandatory-no-default slot, attempt to place via PST, and
    record the exact error response shape.

### Lifecycle async behavior

- `[gap]` **`AsyncOperationTracker` failure-path coverage.**
  The contracts note the tracker is real and surfaces failures;
  the harness retries on transient classifications. We have not
  systematically exercised:
  - Terminal `BillingSchedule.Status = Failed` and what
    `AsyncOperationTracker` carries in that case.
  - Whether `Status = Canceled` ever appears for a schedule we
    created (vs. only the row-locking transient path).

### Deferred from /code-review (2026-06-23)

A high-effort review surfaced these on the `feat/txn-data-harness`
branch. Three findings (silent `Months` fallback in
`runner._resolve_term`, `parse_retention` duplication, and the
`_coerce_*` range duplication) were fixed in the same pass; the rest
land here because each needs either live verification or a wider
design decision.

- `[verify]` **`EndDate` override anchors on `date.today()` when
  `start_date` is None.** `lifecycle.py:192-194` resolves
  `line.end_date` against `start_date or date.today()`. The
  `StartDate` written to the QuoteLineItem (`line 154`) defaults the
  same way, so a single call lands consistently — but on a resumed
  scenario where `start_date` was None at original-place time and
  the resume happens across a date boundary (or the manifest
  carries a serialized override with no anchor recorded), the
  override and StartDate could disagree by a day. The class of bug
  is subtle and easy to miss in CI.
  - `[probe]` Resume an `end_date=mo:12` scenario across midnight
    UTC and confirm the EndDate readback matches StartDate + 12mo
    from the original-place day, not the resume day.
  - **Implemented guard:** `LineItem.resolved_end_date` is now stamped
    during place and persisted on the manifest, so retries/resumes reuse
    the resolved ISO date instead of re-resolving the offset.
  - Remaining live check: run the cross-midnight resume probe once a
    convenient long-running test window exists, then move this to Resolved.
  - Ref: `lifecycle.py:154,192-194`; `models.py:115-205`
    (`LineItem` serialization).

- `[gap]` **Shipping-address copy is still the five standard address
  fields.** `discovery.PostalAddress` carries
  `Street/City/State/PostalCode/Country` and `set_shipping_address`
  copies those values to the Order. Non-US address layouts or custom
  address fields are not modeled by the harness; if a future org makes
  activation depend on additional fields, the current diagnostic will
  still point at a missing standard shipping address.
  - **Possible fix:** make `PostalAddress` / `discovery.OrgContext`
    configurable (e.g. include any custom shipping field discovered on
    Account's schema), or derive the copied field set from describe.

- `[gap]` **`_BILLING_SCHEDULE_SUCCESS` enum set hardcoded.**
  `lifecycle.py:44` pins
  `{"ReadyForInvoicing", "CompletelyBilled"}`. A schema rename or
  new picklist value (e.g. `"PartiallyBilled"` becoming terminal)
  would make every activation poll time out after 180s with a
  generic `"fewer than N ready BillingSchedule(s)"` error pointing
  at activation rather than at the harness's stale enum list.
  - **Possible fix:** derive from `BillingSchedule.Status` picklist
    describe (cache per-run), or expose as config.
  - Ref: `lifecycle.py:44,323`.

### Billing settlement

Contract: [`contracts-billing-settlement.md`](contracts-billing-settlement.md).
Line Level and Header Level are live-verified on 264; everything below is not.

- `[probe]` **Header Level beyond the measured runs** (the settlement stages,
  `cli unapply` and `cli apply-rules`). Open: the
  credit action without `invoiceLines`; `ShouldCaptureTaxesAtHeader` on the
  tax engine (header tax, `TotalTaxesCapturedAtHeader`, which `cli verify`
  still skips); switching the level over existing invoices.
- `[anomaly]` **`CopyFromInvoiceLine` copied the whole line tax onto a partial
  credit** (45 credited on a 450 + 45 tax line → memo 45 + 45 tax). Measured
  once, on a quote-path invoice whose tax sits on `TaxAmount` while
  `ChargeTaxAmount` reads 0 and `ChargeAmountWithTax` equals `ChargeAmount`.
  - `[probe]` Repeat on an ingested tax-on line (explicit `InvoiceLineTax`)
    and with a full-line credit; if the copy is always whole, keep `auto` as
    the default and say so in the scenario docs.
- `[gap]` **`Calculate` on ingested taxable lines.** `auto` sends `Calculate`
  for any line with `TaxAmount > 0`. Measured only on a quote-path line taxed
  by the org's engine; ingested tax-on lines (explicit `InvoiceLineTax`, no
  engine call) were not tried.
- `[probe]` **Which invoice absorbs an open balance at post, and when.** The
  post action applied an account's unapplied payment and credit balances to
  the invoice being posted; ingesting as Posted did not; a payment created
  after posting stayed unapplied for 60 s. Open: with several open invoices,
  does the rule set (`{"first":"Payments","rules":["EA","OI","HI"]}` on the
  verification org; the rule-based apply call reported Match Balance and
  Prioritize Oldest Invoices, taken to be EA and OI) pick the newly posted one or an
  older one? Does a
  scheduled invoice or payment run apply a standalone payment later (Help:
  standalone processed payments apply "during an invoice run")? Does
  Draft-ingest-then-post (`promote_to_posted`) trigger it like the PST post?
- `[gap]` **Over-payment rest and parallel processes.** An `over` payment (or
  any memo left with a balance) is absorbed by the account's next invoice
  posted through the post action (measured). Within one batch the runner
  refuses `--concurrency > 1` for settlement on a shared account; two separate
  harness processes against one account are not guarded.
- `[gap]` **Multi-currency and zero-decimal currencies.** The payment copies
  `Invoice.CurrencyIsoCode` and every computed or sent amount rounds to
  `CurrencyType.DecimalPlaces` (JPY reads 0 on the verification org; 3-place
  currencies such as KWD are covered offline). Only USD invoices were settled
  live.
  - `[probe]` Ingest a JPY invoice and settle it with percent credit and
    payment; confirm the credit and apply actions accept whole-yen amounts and
    the memo carries no fractional tax under `Calculate`.
- `[gap]` **Recovering a failed credit needs a new run.** At most one
  credit and one payment per run: a memo in `Error`/`Canceled`/`Voided`, or
  two records under a tag, fail the stage for good; a refused write is resent
  by a rerun and normally refused again. The unknown-outcome paths and the
  `NetCreditsApplied` check are covered offline only.
- `[gap]` **Reversals in the settlement stages.** Line-level unapply is
  measured and `cli unapply` does it, header-level too;
  void is not measured. `cli unapply` takes only a finished settlement, which no `cli step`
  can advance; the run's own stages never reapply (`cli apply-rules` can, by
  the account's rules). The stages' read-backs fail on an `Unapplied`
  row or an unapplied flag among the rows they read.
- `[gap]` **Rule-based application beyond the measured cases.** `cli
  apply-rules` rests on raw calls with payments and two `cli
  apply-rules` runs on a freed payment and credit memo pair (one on an
  earlier read by source Id, one on the current account-wide read), on responses that reported Match Balance and Prioritize
  Oldest Invoices, at Line Level
  ([contract](contracts-billing-settlement.md#rule-based-application)). Not
  measured: Credits First, Match ID, Prioritize Highest Balance Invoices
  reached, ties on Match Balance, a credit memo alone, and
  `areAllInvoicesConsidered` false. The default target date is inferred
  ("today, UTC") from one evening's calls. Which rule places an unmatched
  payment is open: every candidate in the probes was posted the same UTC day,
  and each went to the highest-balance one, while the response reported
  Prioritize Oldest Invoices.
  - `[probe]` Call it twice around 00:00 UTC, and once more near midnight
    in the org's time zone, to pin the default.
  - `[probe]` With `--target-date` before two open invoices posted on
    different days, the older one with the lower balance, apply a payment
    that matches neither: oldest or highest decides it.
- `[gap]` **Changing settlement options means a new run.** The block is
  fixed once recorded (whole, so a run that stopped at `credit_applied`
  continues to `payment_applied` with the payment it was configured with),
  and refused options cannot be corrected on the same invoice.
- `[gap]` **Standalone credit memo beyond one line.** `cli credit-memo`
  was measured on a one-line invoice at Line Level
  ([contract](contracts-billing-settlement.md#standalone-credit-memo)).
  - `[probe]` Apply a memo by invoice id to a three-line invoice whose first
    line's balance is smaller than the amount: which lines take it, in what
    order (Help: descending).
  - `[probe]` Post an invoice on the account while a standalone memo is open:
    does posting absorb it, as it does a freed memo?
- `[gap]` **Negative lines beyond the measured shape.** Conversion was measured
  on untaxed −50.00 lines, automatic and by the action
  ([contract](contracts-billing-settlement.md#negative-invoice-lines)).
  - `[probe]` A taxed negative line: do `ConvertedNegAmount` and
    `ChargeConvertedNegAmount` split charge and tax, and does the balance
    formula still add back `ConvertedNegAmount`?
  - `[probe]` A negative line larger than the invoice's positive lines: where
    does the converted memo's rest go?
- `[gap]` **Write-off beyond the measured shapes.** `cli write-off`
  was measured at Line Level ([contract](contracts-billing-settlement.md#invoice-write-off)).
  - `[probe]` Header Level: does the memo apply at the invoice
    (`CreditMemoInvApplication`), and do the write-off fields read the same?
  - `[probe]` A payment unapplied after a write-off reopened the invoice and a
    second write-off overwrote `WriteOffTotalChargeAmount`: is that intended,
    and what do journals record? `cli verify` skips such an invoice.
- `[gap]` **Refunds beyond the measured shapes.** `cli refund`
  records External refunds at Line Level
  ([contract](contracts-billing-settlement.md#refunds-without-a-gateway)).
  - `[gap]` Gateway refunds (the Refund button's `ConnectApi.Payments.refund`,
    and the unreferenced-refunds process action, which needs a
    `SavedPaymentMethod`) wait for a payment gateway.
  - `[probe]` Header Level: does a `CreditMemoRefund` row move the memo's
    `NetRefundsApplied` the same way? `cli refund --credit-memo` refuses there and
    `cli verify` skips a memo with one.
  - `[probe]` Unapply a `CreditMemoLineRefund` (`RelatedCreditMemoLineRefundId`),
    as measured for `RefundLinePayment`.
  - `[probe]` A taxed credit memo line: does a refund reduce charge and tax
    balances in proportion?
  - `[gap]` The platform accepts a 0 refund, a 0 apply, and a Referenced refund
    applied to another payment; `cli refund` avoids them but `cli verify` does
    not flag them.
- `[gap]` **Payment runs and invoice runs beyond the measured shapes.** `cli
  invoice-run` and `cli payment-schedule`
  ([invoice runs](contracts-billing-settlement.md#invoice-scheduler-runs),
  [payment schedules](contracts-billing-settlement.md#payment-schedules)).
  - `[gap]` A payment batch run that processes an item: Ready for Processing needs
    a `SavedPaymentMethod`, so a payment gateway and merchant account.
    Then measure the payment, its application rows, the item and schedule statuses
    and rollups, and the Failed and Apply Failed paths; `cli verify` skips a
    schedule whose items left Draft or Canceled.
  - `[probe]` `PaymentRunMatchingValue` routing: the picklist had no values; a
    payment scheduler with matching criteria was not run.
  - `[probe]` Why did an invoice posted alone get its own payment schedule under
    Grouping Source Account, with another Draft schedule of the same due date open
    on the account? Measure two invoices posted in one post call.
  - `[probe]` A payment schedule for an invoice in another currency: the harness
    sends the invoice's `CurrencyIsoCode`; only USD was measured.
  - `[probe]` Invoice runs with billing period count, target day of month, catch-up
    or Generate Invoice Documents, and Header Level.
  - `[gap]` `InvoiceBatchRun.TotalInvoicedAmount` and `TotalDraftInvoiceAmount`
    read 0 for runs that invoiced 1,100 [Measured: 2026-11-28, 264, scratch org,
    Line Level]; the harness checks counts, not those amounts.
- `[gap]` **Settlement cleanup.** No delete, payment cancel or credit memo
  void was probed (unapply is measured: see above); settlement records are
  treated as leftovers like Posted invoices.

### Cleanup

- `[gap]` **Activated → Draft revert side effects on
  BillingSchedule.** Reverting an activated Order to `Status=Draft`
  is documented as the precondition for deletion, but we haven't
  characterized what happens to the auto-generated
  `BillingSchedule` rows. Do they stay (orphaned)? Get marked
  Canceled? Become deletable?
  - `[probe]` Activate one scenario, revert to Draft, query
    `BillingSchedule WHERE ReferenceEntityId = <orderId>`, observe
    `Status` and whether a delete succeeds.

### Harness improvement proposals

- **[P1] Billing-profile comparison preflight.** Add a read-only preview that
  compares profile presence/default, currency, account contacts and billing /
  shipping completeness with the actual Order contact/address/profile/term
  fields; include effective invoice-delete permission access. Keep it read-only
  and report missing prerequisites before a transaction starts.
- **[P1] Persisted lineage and async receipt verifier.** Add automated checks
  for manifest ids, source QLI to OrderItem mapping, quantities, terms, schedule
  groups, AssetActionSource lineage, Invoice profile/account/term, and async
  receipts. Include invoice `TotalAmount`, `TotalAmountWithTax`, line-level tax,
  and balance checks conditioned on status and applied credits/payments; preserve
  Estimated versus Posted tax states and do not assume one universal tax rate.
  A serial matrix runner should use dry-run first, isolate output per case, and
  resume each case only from its persisted manifest checkpoint.
- **[P2] Multi-org matrix runner.** Gate each existing org against its registered
  Dev Hub scratch id and a passed existing build; use unique output roots and
  reject overlapping writes to one org.
- **[P2] Manifest cleanup impact preview.** Show exactly which manifest ids are
  eligible for deletion and which platform-managed records remain; default to
  preview only, with no deletion.

---

## Resolved

> Move entries here when the contract docs get the live-verified answer.
> Keep the one-line summary + contract anchor so future readers
> can trace the lineage.

- **A BillingAccount profile is not required for the tested no-profile paths.**
  Fresh API v68.0 Enterprise scratch measurements reached Posted on the case-9
  quote and direct-order paths, plus Draft and direct-Posted ingestion, without
  creating a profile for the no-profile Account. The direct-order path passed
  both a controlled Order with its existing contact/billing fields set and an
  ordinary one-line smoke with current harness auto-fill.
  This does not cover every account shape, address/contact combination, or
  transaction variant. Contract anchors: `contracts-shared.md` → *Billing
  profile schema and probe preflight*; `contracts-sales-txn-order.md` → *Activate
  Order*; `contracts-invoice-ingestion.md` → *Billing profile comparison*.

- **The build ships the write-off reason code.** The Credit Memo Reason Code
  picklist is empty on a fresh org, so a write-off (the repo's
  `RLM_WriteOffInvoices` flow included) failed until a value was added. With
  `collections` on, the build now deploys the `CreditMemoReasonCode` standard
  value set with "Bad Debt" (on a fresh 264 build, deploying it let a
  "Bad Debt" write-off succeed, 2026-11-28).
  An org built earlier, or without collections, still needs the value added.
  Contract anchor: `contracts-billing-settlement.md` → *Invoice write-off*.

- **Order activation does not require `BillToContactId` / `Billing*`
  address fields on the current R262 org.** Live re-probe
  [Measured: 2026-06-25, 262, scratch org] reached Posted
  with `Order.BillToContactId` and every `Order.Billing*` address field
  still null. Contract anchor:
  `contracts-sales-txn-quote.md` → *Activate Order* and
  `contracts-shared.md` → *Mandatory pre-activation ordering*.
  On 264 a direct-Place order without `AppUsageAssignment`, on an account with addresses
  and a contact, activated with shipping only
  [Measured: 2026-11-30, 264, fresh default scratch build];
  see `contracts-sales-txn-order.md` → Activate Order.

- **`poll_assets` stable-count convergence was hardened and bundle
  re-probed.** The default now requires two stable comparisons (three
  identical observations total). Live bundle re-probe
  [Measured: 2026-06-25, 262, scratch org] returned all
  five `QB-COMPLETE` component assets; all five `AssetActionSource` rows had
  the same `CreatedDate` second. Contract anchor:
  `contracts-sales-txn-quote.md` → *Asset attribution*.

- **Asset-poll timeout visibility is implemented.** `manifest.asset_poll_status`
  records `converged`, `timeout_empty`, or `timeout_partial`, and batch reports
  surface non-converged statuses under poll warnings. Contract anchor:
  `contracts-sales-txn-quote.md` → *Harness checkpoint rule*.

- **`set_shipping_address` no longer re-queries Account shipping fields per
  order.** Discovery populates `Account.shipping_address`, and activation copies
  that cached value. Contract anchor:
  `contracts-shared.md` → *Mandatory pre-activation ordering*.

- **`poll_assets` is parameterized by asset action category.** The activation
  path still defaults to `AssetAction.CategoryEnum = 'Initial Sale'`, but the
  helper accepts a `category_enum` argument for future amendment / renewal
  callers. Contract anchor:
  `contracts-sales-txn-quote.md` → *Asset attribution*.

- **Tax-on Posted ingestion via `InvoiceLineTax` graph records.** Live-verified
  [Measured: 2026-06-25, 262, scratch org]: 4 Posted
  invoices, 7 related `InvoiceLineTax` rows, taxable + exempt + mixed +
  per-line override shapes. Three API-shape surprises uncovered and pinned:
  (1) the dev-guide Table 3 field name `invoiceLine` is wrong on the wire --
  the live ingest endpoint requires `invoiceLineId`; (2) `Invoice` has no
  queryable `TaxCalculationStatus` column despite the field being writable on
  ingest; (3) `taxTransactionNumber` / `taxDocumentNumber` default
  to `{run_id}-tx{idx}` / `{run_id}-doc` and must be stamped in lifecycle
  (not in the handler's `resolve()`, which runs before the per-scenario
  run-id ContextVar is set). Contract anchor:
  `contracts-invoice-ingestion.md` → *Tax-on Posted Path*. Reference scenario:
  `scenarios/invoice_ingestion/15-standalone-billing-taxable.yaml`.

---

## See also

- `../CONTRACTS.md` — contract index.
- `contracts-sales-txn-quote.md`, `contracts-sales-txn-order.md`, and
  `contracts-invoice-ingestion.md` — live-verified lifecycle contracts.
- `../README.md` → *Known limitations* — productized gaps that are
  scoped out rather than open questions (concurrency, JWT,
  composite batching, etc).
- `../scenarios/README.md` — user-facing rules; any open anomaly mentioned there
  should point back to this file.
