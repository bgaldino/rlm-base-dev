# qb-billing Data Plan

SFDMU data plan for QuantumBit (QB) billing configuration. Creates accounting periods, legal entity accounting period mappings, payment terms, billing policies/treatments/items, general ledger accounts, GL assignment rules, sequence policies with selection conditions, and assigns billing policies to products. LegalEntity is owned by qb-tax (runs first) and resolved here as Readonly. Uses a 4-pass architecture with Apex activation for complex dependency ordering.

## CCI Integration

### Flow: `prepare_billing`

This plan is executed as **step 2** of the `prepare_billing` flow (when `billing=true`, `refresh=false` and `qb=true`). With `q3` on too, q3-billing (step 3) then maps the q3 products onto its policies (todo 210).

| Step | Task                                    | When               | Description                                                                             |
|------|-----------------------------------------|--------------------|-----------------------------------------------------------------------------------------|
| 1    | `deploy_post_billing`                   | billing            | Deploys billing settings/metadata from `unpackaged/post_billing` — **must run first** to enable `SequenceService` and `BillingSettings` so SequencePolicy SObjects are accessible |
| 2    | `insert_billing_data`                   | billing+qb+!refresh | Runs this SFDMU plan (4 passes)                                                         |
| 3    | `insert_q3_billing_data`                | billing+tax+qb+q3+!refresh | Maps the q3 products onto this plan's policies                                          |
| 4    | `insert_mfg_billing_data`               | billing+mfg+!refresh | Loads [mfg-billing](../../../mfg/en-US/mfg-billing/README.md) (off by default)            |
| 5    | `create_sequence_policies`              | billing+qb+!refresh | Creates `SequencePolicy` and `SeqPolicySelectionCondition` records via the Connect API |
| 6    | `create_sequence_policies`              | billing+mfg+!refresh | Creates the policies in mfg-billing's `SequencePolicies.json`; skips any that step 5 made |
| 7    | `activate_flow`                         | billing            | Activates `RLM_Order_to_Billing_Schedule_Flow`                                          |
| 8    | `activate_default_payment_term`         | billing            | Runs `activateDefaultPaymentTerm.apex`                                                  |
| 9    | `validate_billing_structure`            | billing+(qb or mfg)+!refresh | Fails and names any billing treatment that has no policy, before the next step activates it |
| 10   | `activate_billing_records`              | billing            | Runs `activateBillingRecords.apex` (BTI → BT → BP)                                     |
| 11   | `enable_timeline`                       | billing_ui+!tso    | Enables industries_common:timeline (required before billing_ui flexipages). Skipped on TSO builds (Timeline enabled via metadata). |
| 12   | `deploy_billing_id_settings`            | billing            | Deploys `post_billing_id_settings` — sets GL accounts, legal entity, treatment, tax IDs |
| 13   | `deploy_billing_template_settings`      | billing            | Re-enables Invoice Email/PDF toggles (cycled off in step 12 to avoid template ID errors) |
| 14   | `create_default_invoice_email_template` | billing            | Creates the Default Invoice Email Template, which Billing makes only from the Setup toggle (`createDefaultInvoiceEmailTemplate.apex`; skips if it exists) |
| 15   | `deploy_billing_email_template_settings` | billing           | Selects it as Billing Settings' default email template (`post_billing_email_template_settings`) |
| 16   | `deploy_post_billing_ui`                | billing_ui         | Deploys Billing UI LWC components, Apex, fields, permset from `unpackaged/post_billing_ui` |
| 17   | `assign_permission_sets`                | billing_ui         | Assigns the `RLM_BillingUI`, `RLM_BillingUIAssetAttributes` and `RLM_CollectionsDashboard` permission sets to the running user |
| 18   | `apply_context_billing_order`           | billing+billing_ui | Patches `RLM_BillingContext` Order node — maps `BillingArrangement__std` → `RLM_Billing_Arrangement__c` and `BillingProfile__std` → `RLM_Billing_Profile__c` |
| 19   | `activate_ledger_rule_filters`          | billing+(qb or mfg)+!refresh | With `param1: strict`, so a rule that is missing, or has another priority or other filter rows stops the build; any other edit, such as another posting account, is not checked. Runs `activateLedgerRuleFilters.apex`: gives the six filtered ledger rules their filter rows, activates them and reads them back; see [General Ledger](#general-ledger-objects-10-11) |
| 20   | `recalculate_billing_psg_after_settings` | billing           | Recalculates `RLM_RCB` after the billing settings add fields                            |
| 21   | `create_invoice_schedulers`             | billing+!refresh   | Creates the inactive sample invoice schedulers in `InvoiceSchedulers.json` via the Connect API; see [Sample invoice schedulers](#sample-invoice-schedulers-connect-api) |
| 22   | `seed_billing_arrangement_sample`       | billing+qb+tax+sample_data+!refresh | Runs `seedBillingArrangementSample.apex`: sample accounts, a 40/30/30 billing arrangement and three standalone schedules with custom invoice group keys; see [Split billing and invoice grouping samples](#split-billing-and-invoice-grouping-samples-apex-seed) |
| 23   | `prepare_billing_portal` (flow)         | see that flow      | Self-Service Billing Portal steps, after the step 22 sample accounts its sample user needs |
| 24   | `activate_ledger_rule_filters`          | billing+(qb or mfg)+refresh | Step 19 on a refresh, without `strict`: a rule that would stop step 19 is reported and the step passes |

### Task Definition

```yaml
insert_billing_data:
  class_path: tasks.rlm_sfdmu.LoadSFDMUData
  options:
    pathtoexportjson: "datasets/sfdmu/qb/en-US/qb-billing"
```

## Data Plan Overview

The plan uses **4 SFDMU passes** followed by **Apex activation**:

```
Pass 1: create all objects in Draft status, and assign BillingPolicy to Product2
   -> Pass 2: activate BillingTreatmentItem
   -> Pass 3: set BillingPolicyId on Draft BillingTreatment records
   -> Pass 4: set DefaultBillingTreatmentId on Draft BillingPolicy records
   -> Apex: activateDefaultPaymentTerm.apex, activateBillingRecords.apex (BTI -> BT -> BP)
```

### Pass 1 — Insert/Upsert with Draft Status

| #  | Object                       | Operation | External ID                                | Records |
|----|------------------------------|-----------|--------------------------------------------|---------|
| 1  | AccountingPeriod             | Upsert    | `Name;FinancialYear`                       | 84      |
| 2  | LegalEntity                  | Readonly  | `Name`                                     | 7       |
| 3  | LegalEntyAccountingPeriod    | Upsert    | `Name`                                     | 588     |
| 4  | PaymentTerm                  | Upsert    | `Name`                                     | 2       |
| 5  | PaymentTermItem              | Upsert    | `PaymentTerm.Name;Type`                    | 2       |
| 6  | BillingPolicy                | Upsert    | `Name`                                     | 3       |
| 7  | BillingTreatment             | Upsert    | `Name`                                     | 15      |
| 8  | BillingTreatmentItem         | Upsert    | `Name;BillingTreatment.Name`               | 18      |
| 9  | Product2                     | Update    | `StockKeepingUnit`                         | 316     |
| 10 | GeneralLedgerAccount         | Upsert    | `AccountingCode`                           | 51      |
| 11 | GeneralLedgerAcctAsgntRule   | Upsert    | `Name`                                     | 12      |
| 12 | PaymentRetryRuleSet          | Upsert    | `Name`                                     | 1       |
| 13 | PaymentRetryRule             | Upsert    | `PaymentGatewayErrorCategory;PaymentRetryRuleSet.Name;RetryIntervalType` | 6 |

**Note:** `SequencePolicy` and `SeqPolicySelectionCondition` are **not** SFDMU objects in this plan. They are created by the `create_sequence_policies` Connect-API task (`prepare_billing` step 5). See [Sequence Policies](#sequence-policies-connect-api) below.

**Note:** PaymentTerm, PaymentTermItem, BillingPolicy, BillingTreatment, and BillingTreatmentItem all use `skipExistingRecords: true` to avoid overwriting existing records. Product2 is Update-only (sets `BillingPolicyId`). LegalEntity uses `Readonly` — records are created by qb-tax (which runs first at step 12); qb-billing only resolves their IDs for FK relationships. See [Optimization Opportunities](#optimization-opportunities) for known issues with `skipExistingRecords`.

**Multicurrency billing (regional):** BillingTreatment/BillingTreatmentItem now provide Advance + Arrears treatments for all seven currency regions (USD, CAD, EUR, GBP, AUD, CHF, JPY), each bound to its `LegalEntity` and the shared, LegalEntity-selecting `Billing Policy - Advance` / `Billing Policy - Arrears` (no new billing policies required). The Canada treatments/items were corrected from USD to CAD. The `Milestone Billing Treatment` stays USD/region-less. ⚠️ Two live-org caveats: (1) the Canada USD→CAD correction applies only on a **fresh** org build and **cannot be back-applied by re-running the plan** on an org that already activated the USD records. `skipExistingRecords: true` skips them, and a targeted update is blocked by the platform itself: `BillingTreatment.CurrencyIsoCode` is locked once `Status=Active` (*"Can't edit Currency ISO Code when status is Active"* — live-verified), and `BillingTreatmentItem.CurrencyIsoCode` is **not updateable at all** (create-only, inherited from the treatment — `Field is not writeable` on any update). Correcting an already-activated org therefore requires rebuilding the billing treatments (delete + reload), i.e. a fresh build — consistent with this repo's fresh-build delivery model. (2) `GeneralLedgerAccount` records remain US-only (as they already were for EU/UK), so end-to-end invoice posting for the new regions needs regional GL accounts added separately. Verify on a live scratch org.

**FK ID pattern:** All parent-lookup fields include both the FK ID field (e.g. `PaymentTermId`, `BillingTreatmentId`, `BillingPolicyId`, `LegalEntityId`) in the SOQL SELECT and the traversal column (e.g. `PaymentTerm.Name`, `BillingTreatment.Name`) in the CSV header. SFDMU v5 requires the FK ID in the SELECT to know which field to write; the traversal column in the CSV provides the lookup value. Omitting the FK ID results in null FKs even when the traversal column resolves correctly.

### Pass 2 — Activate BillingTreatmentItem

| # | Object              | Operation | External ID                    | Records |
|---|---------------------|-----------|--------------------------------|---------|
| 1 | BillingTreatmentItem| Update    | `Name;BillingTreatment.Name`   | (Draft) |

Activates BillingTreatmentItem records that are still in Draft status.

### Pass 3 — Set the Policy on BillingTreatment

| # | Object           | Operation | External ID | Records |
|---|------------------|-----------|-------------|---------|
| 1 | BillingPolicy    | Readonly  | `Name`      | (all)   |
| 2 | BillingTreatment | Update    | `Name`      | (Draft) |

Sets `BillingPolicyId` on treatments that are still Draft. They stay Draft; `activateBillingRecords.apex` activates them.

### Pass 4 — Set BillingPolicy Defaults

| # | Object           | Operation | External ID | Records |
|---|------------------|-----------|-------------|---------|
| 1 | BillingTreatment | Readonly  | `Name`      | (all)   |
| 2 | BillingPolicy    | Update    | `Name`      | (Draft) |

Sets `DefaultBillingTreatmentId` on policies that are still Draft. BillingPolicy.csv includes a `DefaultBillingTreatment.Name` traversal column so SFDMU can resolve the FK at load time.

**Why two passes, each with a Readonly parent.** SFDMU finds a lookup's parent only among the records its own pass reads. When one pass updated both objects and read only the Draft ones, a new treatment whose policy was already Active got no policy, a Draft treatment that already had such a policy lost it, and the load still succeeded. With the parent read whatever its status, loading into an org whose two policies were Active gave all 15 treatments their policy, and a second load changed nothing (264, 2026-12-26).

## Sequence Policies (Connect API)

### `create_sequence_policies`

`SequencePolicy` and `SeqPolicySelectionCondition` records are **not** loaded by this SFDMU plan. The `create_sequence_policies` task (`tasks.rlm_billing.CreateSequencePolicies`) creates them via the Connect API as **step 5** of `prepare_billing`, reading the policy definitions from `SequencePolicies.json`.

From API 67.0 the dev guide also documents creating both objects through the sObject API [Dev guide: sforce-api-objects-sequencepolicy] [Dev guide: sforce-api-objects-seqpolicyselectioncondition]. This repo has not tried that on API 67.0 or later, so the task stays on the Connect API.

An earlier Apex script, `resolveSeqPolicyConditionRefs.apex`, resolved portable LegalEntity names in `SeqPolicySelectionCondition.FilterValue` to target-org IDs. It has been removed: the Connect-API task now creates the selection conditions directly, so `prepare_billing` needs no separate name→ID resolution step.

### Field tokens in a sequence pattern (264)

From 264 a pattern can include fields of the target object besides `{Date}` and `{SequenceValue}`. The token is the field's API name in braces, as stored in `SequencePattern`: `INV-FT-{Date}-{DocumentNumber}-{SequenceValue}`. The Connect API refuses a name that isn't a direct field of the target object (`{Invoice.Description}` and `{BillingAccount.Name}` are refused) and a lookup field such as `{BillingAccountId}`. On an invoice, `{CurrencyIsoCode}` resolved to the currency's name (`U.S. Dollar`) and `{TotalAmount}` to a formatted amount (`USD 1.00`) [Measured: 2026-11-28, 264, scratch, one org].

The example policy is loaded **inactive**: every legal entity already has an active invoice policy, and each invoice must resolve to one policy. To demo it, deactivate `US Invoice Numbering Policy` and activate the example, which uses the same US legal entity condition.

## Sample Invoice Schedulers (Connect API)

`create_invoice_schedulers` (`tasks.rlm_billing.CreateInvoiceSchedulers`, `prepare_billing` step 21) creates one invoice scheduler per 264 scheduler option from `InvoiceSchedulers.json`. `BillingBatchScheduler` and its `InvoiceBatchRunCriteria` are neither createable nor updateable through DML or a REST PATCH; `POST /commerce/invoicing/invoice-schedulers` creates both, and accepts the four options as request properties [Measured: 2026-11-28, 264, scratch, API 68.0].

| Scheduler | Option shown | Stored on |
|-----------|--------------|-----------|
| `Sample - Catch-Up Bill Run` | `shouldCatchUpBillRun` (Once) | `InvoiceBatchRunCriteria.ShouldCatchUpBillRun` |
| `Sample - Target Day of Month` | `targetDayOfMonth` -1 (last day), `targetMonthOffset` 0 (Monthly) | `InvoiceBatchRunCriteria.TargetDateDayOfMonth`, `TargetDateMonthOffset` |
| `Sample - Billing Period Count` | `billingCycleCount` 1, no target date (Monthly) | `InvoiceBatchRunCriteria.BillingCycleCount` |
| `Sample - Generate Invoice Documents` | `shouldGenerateInvoiceDocuments` (Monthly) | `BillingBatchScheduler.ShouldGenerateInvoiceDocuments` |

The object reference names the two target-date fields `TargetDayOfMonth` and `TargetMonthOffset`; a 264 org's describe names them `TargetDateDayOfMonth` and `TargetDateMonthOffset` [Measured: 2026-11-28, 264, scratch].

- **No build starts a bill run.** The task always sends `status` Inactive and never `shouldStartRunImmediately`, whatever the JSON says. No sample has filter criteria, so an activated one selects every billing schedule; the three invoice samples create draft invoices, and the catch-up sample creates none.
- **Start date.** The API refuses a start date before today, so the task sets it at run time (the next UTC day). The catch-up sample's target date is that same day; before activating it, set the target date to the last date the legacy system billed (Help: *Catch-Up Bill Runs*).
- **Catch-up rules.** The API refuses `invoiceStatus` and `invoiceDate` on a catch-up scheduler. The sample keeps the default job type (Invoice) with the catch-up flag set; the API also accepts `jobType` `Catchup`, and which of the two the UI creates was not checked.
- **Idempotent by name.** Existing names are skipped. A scheduler can't be deleted (the sobject DELETE is refused and the Connect resource allows only PUT and PATCH), so a sample is never replaced; change it in the UI, or with `PUT /commerce/invoicing/invoice-schedulers/{id}` while it is Draft or Inactive. A PUT replaces the whole scheduler, so send every property.
- **To demo:** App Launcher, Billing Batch Schedulers, open the sample. Before it is set Active, give it filter criteria (for example a billing account) so it invoices only demo data, and check its dates; editing in the UI was not checked here, so use the PUT above if the UI refuses. The UI path for a new scheduler is in Help: *Generate Invoices Automatically Based on Billing Schedules*. Don't start an invoice run while a catch-up run is in progress (Help: *Catch-Up Bill Runs*). Generate Invoice Documents needs batch document generation (deployed by `prepare_docgen`); a billing persona also needs the DocGen sets described in `docs/references/revenue-cloud-permissions.md` → *Billing personas and invoice documents*.
- **Not measured:** a run of any sample. Each was created and read back only.

## Split Billing and Invoice Grouping Samples (Apex seed)

`seed_billing_arrangement_sample` (`scripts/apex/seedBillingArrangementSample.apex`, `prepare_billing` step 22) creates the setup a demo of split billing (Help: *Manage Billing Arrangements*) and of custom invoice grouping (Help: *Define Invoice Grouping on a Billing Schedule*) needs. It creates no invoice and starts no run.

| Records | What the seed creates |
|---------|-----------------------|
| `Account`, `Contact` | `Sample Split Billing Owner`, `Sample Split Billing Partner A`, `Sample Split Billing Partner B` and `Sample Standalone Policyholder`, each with one contact |
| `BillingAccount` | One default billing account (the billing profile) per sample account, with that contact as bill-to and the Default Payment Term |
| `BillingArrangement` | `Sample Split Billing 40-30-30`, Active, attached to no order or schedule group |
| `BillingArrangementLine` | Owner 40% (also bills any remainder), Partner A 30%, Partner B 30%, as in the Help example *Shared or Split Billing Across Accounts* |
| `BillingSchedule` and its group | Three standalone schedules for the policyholder (`QB-API-FLEX`, 12 months at 100 a month, billed monthly in advance from the day of the build), Invoice Group Type Custom, keys `POLICY_1001` (two schedules) and `POLICY_1002` (one) |

- **Why Apex.** Arrangement lines are added while the arrangement is Draft, and then it is activated. Billing schedules come only from an order or from the Create Standalone Billing Schedules action, which the script calls (`createBillingSchedulesFromTrxn`). `BillingAccount`, `BillingArrangement` and `BillingArrangementLine` are createable by DML; on `BillingSchedule`, `InvoiceGroupType` and `CustomInvoiceGroupKey` are updateable and `GroupingKey` is computed [Measured: 2026-11-28, 264, scratch].
- **Why new accounts.** The shared sample accounts load later in the build (`prepare_scratch`), and the transaction harness relies on Global Media having no billing account.
- **Idempotent.** Accounts are found by name, contacts and billing accounts by account, the arrangement by name (an existing one is left as it is) and the schedules by their transaction reference (`SAMPLE-POLICY-…`). A rerun created nothing [Measured: 2026-11-28, 264, scratch].
- **Group key format.** A key may hold only letters, digits, underscores and periods; a hyphen is refused [Measured: 2026-11-28, 264, scratch].
- **Billing portal user.** With `billing_portal` and `billing_portal_deploy` on, as well as the flags this seed needs, `prepare_billing_portal` (`prepare_billing` step 23) makes the policyholder's bill-to contact a sample Self-Service Billing Portal user; see `unpackaged/post_billing_portal/README.md`.

### Demo: split billing

1. Create an order for `Sample Split Billing Owner`. With `billing_ui` on, set the order's **Billing Arrangement** field (`RLM_Billing_Arrangement__c`) to `Sample Split Billing 40-30-30` before activating it; `apply_context_billing_order` maps it onto the order's billing schedule group. Without `billing_ui`, open the schedule group after activation, then Billing Arrangements tab, Manage Billing Arrangements (Help: *Configure Billing Arrangements for Billing Schedule Groups*).
2. Activate the order and use Preview Invoices on the order, either partner account or the schedule group. An order of 900 previewed as three invoices of 360, 270 and 270 before tax, one per billing account, each to that account's bill-to contact. A preview for Partner B, which owns nothing, returned the same three invoices [Measured: 2026-11-28, 264, scratch].
3. Generate invoices for the order's billing schedule (or one of the accounts), then open one invoice. In the Billing Console its **Split Billing** tab (`rlmSplitInvoicesCards`) shows the other two; outside the console the platform's **Split Invoices** tab does. Posting, voiding or deleting one split invoice does the same to the others (Help: *Review Split Invoices Before Posting, Voiding, or Deleting*).

Headless, with the transaction harness (`docs/guides/txn-data-harness.md`): run a config with `account: "Sample Split Billing Owner"` and `target_stage: order_draft` (quote, then order), set `RLM_Billing_Arrangement__c` on the order, then continue with `python skills/txn-data-harness/scripts/txn_harness.py step --target-org <sf-alias> --manifest <run manifest> --account "Sample Split Billing Owner" --to-stage invoice_draft`. That run activated the order and generated three Draft invoices from its one billing schedule: 360, 270 and 270 before tax (396, 297, 297 with tax). Each carried its own account, billing profile, bill-to contact and the billing address of its billing account, and all three carried the order's shipping address and the arrangement. Both Split tabs listed the other two invoices [Measured: 2026-11-28, 264, scratch]. The harness records one of the three invoices in its manifest.

### Demo: invoice grouping

Preview the policyholder account, or the three schedules by id. The preview returned two invoices: `POLICY_1001` with two lines (200) and `POLICY_1002` with one line (100), each carrying its key in `customGroupingKey`. Before the keys were set, the same schedules previewed as one invoice. Generating Draft invoices for the three schedules (`POST /services/data/v68.0/commerce/invoicing/invoices/collection/actions/generate` with `billingScheduleIds`, `action` `Draft`, `invoiceDate` and `targetDate`) made the same two invoices [Measured: 2026-11-28, 264, scratch].

Headless preview: `POST /services/data/v68.0/commerce/invoicing/invoices/collection/actions/preview` with `billingTransactionId` (an order, account or schedule group id) or `billingScheduleIds` (a list of schedule ids), plus `numberOfBillingPeriods` and `previewDate`. The 264 dev guide's input page lists only `billingTransactionId`; the list was accepted [Measured: 2026-11-28, 264, scratch].

### Known limitations

- The grouping schedules are real and due from the day of the build: an invoice run with no filter criteria (an activated sample scheduler, for example) or Generate Invoices on the policyholder account invoices them. A schedule group that was never invoiced can be deleted, and its schedule went with it [Measured: 2026-11-28, 264, scratch].
- Preview and invoice differ on the billing address: every split invoice in the measured previews carried the order's billing address, while the generated invoices carried each billing account's own address (Help says the billing profile's address takes precedence). Not investigated.
- The four billing accounts make the sample accounts billing-ready for the transaction harness. With no `account:` pinned, the harness takes the first billing-ready account by account name, so Infinitech stays the default on a QB build that loads the sample data.
- Not measured here: posting the split invoices, a scheduled invoice run, and an amendment of an arrangement order.

## Apex Activation Scripts

### `activateDefaultPaymentTerm.apex`

Activates payment terms in order:
1. Activate "Default Payment Term" and set `IsDefault = true`
2. Activate all remaining Draft PaymentTerm records

### `activateBillingRecords.apex`

Activates billing records in strict dependency order:
1. **BillingTreatmentItem** -> `Status = 'Active'` (all non-Active)
2. **BillingTreatment** -> `Status = 'Active'` (only those with at least one Active BTI)
3. **BillingPolicy** -> `Status = 'Active'` (only when DefaultBillingTreatment is Active and belongs to this policy)

Both scripts are idempotent — all queries filter on non-Active status.

## Configuration

### Notable Settings

- **`excludeIdsFromCSVFiles: "true"`** — Portable, no raw Salesforce IDs in CSVs
- **`useSeparatedCSVFiles: true`** — SFDMU uses `objectset_source/` subdirectories for pass-specific CSV overrides
- **`skipExistingRecords: true`** on payment terms, billing policies, treatments and their items: a reload keeps the existing records (see [Idempotency](#idempotency) for the objects it does overwrite)
- **`BillingTreatment.CanChangeBillingFrequency: true`** on all 15 treatments — see below

### `CanChangeBillingFrequency` gates quote-line creation

`BillingFrequency` is **mandatory** on any quote or order line whose selling model
is `TermDefined` or `Evergreen`:

```
When the SellingModelType is Evergreen or Term-Defined, BillingFrequency can't be null
```

…but a frequency that differs from the pricing term can be set only when the line's
`BillingTreatment` has `CanChangeBillingFrequency = true`:

```
Update the Billing Treatment "<name>" to make sure that you can change the
Billing Frequency of its related Quote Line Item, and try again.
```

With the flag `false` these two rules deadlock for a frequency that differs from
the pricing term (Monthly on an annual entry, as `skills/usage-consumption/scripts/build_quote_to_asset.py`
sends by default): the frequency cannot be left null and cannot be set, so **no
such line can be created for a TermDefined product** by any route — direct DML
*or* the Place Sales Transaction API. Nothing supplies a default: neither
`BillingPolicy` nor `BillingTreatmentItem` carries a billing frequency to fall
back on.

That line also needs an explicit `BillingTreatmentId`; the reference **and** the
flag are both required. Omitting the reference produces the *"Add a Billing
Treatment…"* variant of the same error. A frequency that matches the pricing term
was later accepted with no treatment on the line (measured with the flag on; the
traced rule in the billing-setup skill, item 3, needs no treatment either way).

This is why every treatment ships with the flag enabled. It is exercised by
`skills/usage-consumption/scripts/build_quote_to_asset.py`, which builds a backdated quote → order →
asset chain for usage-rating tests.

## Key Object Groups

### Financial Infrastructure (Objects 1-3)

AccountingPeriod (84 monthly periods for 2024-2030), LegalEntity (7 entities: US, Canada, EU/France, UK/London, Australia, Switzerland, Japan — resolved as Readonly from qb-tax), and their mapping via LegalEntyAccountingPeriod (588 records = 84 periods × 7 entities).

### Payment Terms (Objects 4-5)

PaymentTerm records with PaymentTermItem definitions (linked via `$$PaymentTerm.Name$Type` composite key).

### Billing Policy Chain (Objects 6-8)

Three-level hierarchy: BillingPolicy -> BillingTreatment -> BillingTreatmentItem. The activation requires strict bottom-up ordering (BTI first, then BT, then BP with default treatment set).

### General Ledger (Objects 10-11)

Chart of accounts (51 GL accounts) with 12 assignment rules mapping transaction types to debit/credit accounts per legal entity.

Six of the rules split US invoice and credit memo lines by what the line sells. Each has one filter row on the formula field `RLM_Ledger_Class__c` (`unpackaged/post_billing`):

| Class | Invoice line rule | Debit / credit | Credit memo line rule (accounts swapped) | Priority |
|-------|-------------------|----------------|------------------------------------------|----------|
| `Subscription` | `USD Revenue Rule - Subscriptions` | 1100 / 2200 | `USD CML Charges - Subscriptions` | 0 |
| `Deferred Service` | `USD Revenue Rule - Deferred Services` | 1100 / 2210 | `USD CML Charges - Deferred Services` | 0 |
| `Service` | `USD Revenue Rule - Services` | 1100 / 4200 | `USD CML Charges - Services` | 0 |
| `Product` | `USD Revenue Rule` (no filter) | 1100 / 4100 | `USD CML Charges` (no filter) | 1 |

The lowest matching priority number posts, so each line gets one debit and one credit. `USD Intercompany Revenue Rule` (priority 2, no filter) matches the same lines and posts nothing [Measured: 2026-12-24, 264, scratch].

**The plan loads the six rules Inactive, and `prepare_billing` step 19 finishes them (step 24 on a refresh).** SFDMU can't load the filter rows (`BillingBatchFilterCriteria`): the object is not updateable, so SFDMU turns Upsert into Insert and adds the rows again on every load. `activate_ledger_rule_filters` adds only what is missing, then activates. **Don't activate one by hand without its filter row**: it would match every line.

What the classes mean, what the example does not show (it is not revenue recognition) and how to put it on an org built earlier: [accounting.md](../../../../../skills/billing-payments/references/accounting.md#the-filtered-rules).

`USD Invoice Line Hardware` and `USD Invoice Line Journal Entry Rule - SaaS Subscription Invoice (Deferred Revenue)` are no longer in the plan. An org that has them keeps them. The step sets them Inactive where they are Active, have no filter rows and are not behind an Active `USD Revenue Rule` on the same legal entity, because lines would then post twice or to the wrong account. The output names each one. To keep one, give it a filter row and a priority of its own ([how](../../../../../skills/billing-payments/references/accounting.md#the-filtered-rules)).

### Sequence Policies (Connect-API task, not SFDMU)

15 `SequencePolicy` records: 14 active ones (7 regions US/CA/EU/UK/AU/CH/JP × Invoice/CreditMemo) controlling invoice and credit memo number sequences, and one inactive 264 field-token example, `264 Field Token Example Invoice Policy` (see [Field tokens in a sequence pattern](#field-tokens-in-a-sequence-pattern-264)). Each has one `SeqPolicySelectionCondition` routing by LegalEntity. These are created by the `create_sequence_policies` Connect-API task (`prepare_billing` step 5) from `SequencePolicies.json`, **not** by this SFDMU plan — see [Sequence Policies (Connect API)](#sequence-policies-connect-api).

### Sample Invoice Schedulers (Connect-API task, not SFDMU)

4 inactive `BillingBatchScheduler` records, each with its `InvoiceBatchRunCriteria`, created by `create_invoice_schedulers` (`prepare_billing` step 21) from `InvoiceSchedulers.json` — see [Sample Invoice Schedulers (Connect API)](#sample-invoice-schedulers-connect-api).

### Split Billing and Invoice Grouping Samples (Apex seed, not SFDMU)

4 sample accounts with contacts and billing accounts, 1 billing arrangement with 3 lines, and 3 standalone billing schedules with custom invoice group keys, created by `seed_billing_arrangement_sample` (`prepare_billing` step 22) — see [Split Billing and Invoice Grouping Samples](#split-billing-and-invoice-grouping-samples-apex-seed).

## Composite External IDs

| Object                      | Composite Key                                                            | CSV `$$` Column |
|-----------------------------|--------------------------------------------------------------------------|-----------------|
| AccountingPeriod            | `Name;FinancialYear`                                                     | Yes             |
| PaymentTermItem             | `PaymentTerm.Name;Type`                                                  | Yes             |
| BillingTreatmentItem        | `Name;BillingTreatment.Name`                                             | Yes             |
| PaymentRetryRule            | `PaymentGatewayErrorCategory;PaymentRetryRuleSet.Name;RetryIntervalType` | Yes             |

GL assignment rules reference debit/credit accounts via `DebitGeneralLedgerAccount.AccountingCode` and `CreditGeneralLedgerAccount.AccountingCode` traversal columns in the CSV (resolved to `CreditGeneralLedgerAccountId`/`DebitGeneralLedgerAccountId` FK IDs in SELECT).

## Portability

All external IDs use portable, human-readable fields:

- **Name** fields: All human-readable (e.g., "Default Legal Entity - US", "Default Payment Term", "Billing Treatment Item - Advance - USA", "1100 Accounts Receivable - Trade")
- **LegalEntyAccountingPeriod.Name**: Descriptive composite strings (e.g., "Default Legal Entity - US-2024-January1-January31")
- **StockKeepingUnit** for Product2 references
- **No auto-numbered Name fields**

## Billing Context Plan (`apply_context_billing_order`)

Step 18 of `prepare_billing` patches the `RLM_BillingContext` context definition using the plan at `datasets/context_plans/Billing/contexts/billing_order_attributes.json`. It adds two attribute mappings to the `OrderEntitiesMapping` mapping on the `BillingTransaction` node:

| Context Attribute         | sObject | sObjectField               | Purpose |
|---------------------------|---------|----------------------------|---------|
| `BillingArrangement__std` | Order   | `RLM_Billing_Arrangement__c` | Maps billing arrangement lookup from Order to BillingTransaction context |
| `BillingProfile__std`     | Order   | `RLM_Billing_Profile__c`    | Maps billing profile lookup from Order to BillingTransaction context |

**Notes:**
- `SavedPaymentMethod__std` is intentionally excluded — the platform already has an inherited mapping for this attribute; adding a custom one fails with `INVALID_INPUT: An Inherited mapping for ContextAttribute: SavedPaymentMethod already exists.`
- Task verification logs `hasHydrationDetail: false` for both `__std` attributes — this is a **known false negative**. The Connect API GET does not expose hydration records for `__std` attributes in `contextAttrHydrationDetailList`; the records exist and are confirmed via Tooling API.
- This patch is `prepare_billing` step 18 → `apply_context_billing_order` — build step **13.18** — and it is the step gated by `billing AND billing_ui`. It needs both because `RLM_Billing_Arrangement__c` and `RLM_Billing_Profile__c` are Order fields deployed two steps earlier at `prepare_billing` step 16 → `deploy_post_billing_ui` (build step 13.16), which `billing_ui` alone gates. (`prepare_billing` step 17 → `assign_permission_sets`, also `billing_ui` only.)

## Dependencies

**Upstream:**
- **qb-pcm** — Product2 records must exist (matched by `StockKeepingUnit`)
- **qb-tax** — LegalEntity records; qb-tax is the authoritative source (runs first at step 12 of `prepare_rlm_org`); qb-billing resolves LegalEntity as `Readonly` only

**Downstream:**
- **qb-rating** — UsageResourceBillingPolicy may reference billing infrastructure
- Runtime billing/invoicing engine consumes this configuration

## File Structure

```
qb-billing/
├── export.json                          # SFDMU data plan (4 passes, 18 object entries)
├── README.md                            # This file
│
│  Source CSVs (Pass 1 - Draft status)
├── AccountingPeriod.csv                 # 84 records (2024–2030)
├── LegalEntity.csv                      # 7 names (Readonly — resolved from qb-tax)
├── LegalEntyAccountingPeriod.csv        # 588 records (84 periods × 7 entities)
├── PaymentTerm.csv                      # 2 records
├── PaymentTermItem.csv                  # 2 records
├── BillingPolicy.csv                    # 3 records
├── BillingTreatment.csv                 # 15 records (7 regions × Advance/Arrears + Milestone)
├── BillingTreatmentItem.csv             # 18 records (one per treatment)
├── Product2.csv                         # 316 records (Update only)
├── GeneralLedgerAccount.csv             # 51 records
├── GeneralLedgerAcctAsgntRule.csv       # 12 records (6 filtered rules, loaded Inactive)
├── PaymentRetryRuleSet.csv
├── PaymentRetryRule.csv
├── SequencePolicies.json                # 15 policies (7 regions × Invoice/CreditMemo, plus an inactive field-token example) with inline selection conditions
├── InvoiceSchedulers.json               # 4 inactive sample invoice schedulers, one per 264 scheduler option (Connect API task)
│
│  Source CSVs (Pass 2 - Activate BTI)
├── objectset_source/
│   └── object-set-2/
│       └── BillingTreatmentItem.csv     # BTI records (Status -> Active)
│
│  Source CSVs (Pass 3 - policy on each BT)
├── objectset_source/
│   └── object-set-3/
│       └── BillingTreatment.csv         # BT records (BillingPolicy; Status stays Draft)
│
│  Source CSVs (Pass 4 - BP defaults)
├── objectset_source/
│   └── object-set-4/
│       └── BillingPolicy.csv            # BP records (DefaultBillingTreatment; Status stays Draft)
│
│  SFDMU Runtime (gitignored)
├── source/                              # SFDMU-generated source snapshots
├── target/                              # SFDMU-generated target snapshots
└── reports/                             # SFDMU reports
```

## Idempotency

Pass 1 uses `skipExistingRecords: true` on PaymentTerm, PaymentTermItem, BillingPolicy, BillingTreatment and BillingTreatmentItem, so re-runs skip those records when they exist. The other Pass 1 Upserts, GeneralLedgerAcctAsgntRule included, and the Product2 Update set matched records back to the CSV values, where the platform allows it. On a ledger rule it refuses to change the accounts while the rule is Active [Measured: 2026-12-24, 264, manufacturing scratch org, `mfg-billing` reload], and `LegalEntityId` and `TransactionType` are not updateable [Repo: scripts/erd/schema_diff/264-schema.json]. Passes 2, 3 and 4 update only records with `Status = 'Draft'`: pass 2 activates the treatment items, pass 3 sets each treatment's policy and pass 4 each policy's default treatment. They are no-ops on already-activated records, so a treatment that is Active without a policy keeps none on a reload: set it by hand, which the platform accepts (264, 2026-12-25).

The Apex activation scripts filter on `Status != 'Active'`, making them idempotent.

**Every load sets the six filtered ledger rules Inactive**, `test_qb_billing_idempotency` included, and leaves their filter rows in place. Run `cci task run activate_ledger_rule_filters --org <cci_alias>` afterwards; until then their lines post to 4100. After a reload it added no rows and activated the same six rules [Measured: 2026-12-24, 264, scratch].

**Validated** — `test_qb_billing_idempotency` passes on Release 260. Pass 1 has 13 objects (12 idempotent; LegalEntity is Readonly).

## Schema Notes

Checked against the 264 org describe (`scripts/erd/schema_diff/264-schema.json`). Field existence, required fields and picklists are re-checked by `python scripts/audit_data_plans.py audit`; this section records only what that audit does not.

- **Polymorphic fields:** none other than the standard `OwnerId` (`Group`, `User`), which the plan does not load [Repo: scripts/erd/schema_diff/264-schema.json]. Every other reference field on the plan's objects is a single-target lookup.
- **Self-referencing fields:** none [Repo: datasets/sfdmu/qb/en-US/qb-billing/export.json].
- **`BillingTreatment.CanChangeBillingFrequency`** (boolean, updateable) is loaded in pass 1 [Repo: datasets/sfdmu/qb/en-US/qb-billing/export.json].
- **Fields the plan does not load:** `LegalEntyAccountingPeriod.ClosureStage`, and the `LegalEntity` email and geo fields (see the qb-tax README; qb-tax owns `LegalEntity`, this plan reads it `Readonly`). `AccountingPeriod` `Total*Amount` fields are omitted because they are zero in a new org [inferred] [Open: query `AccountingPeriod` `Total*Amount` on a freshly built org]. The unloaded fields exist in 264 [Repo: scripts/erd/schema_diff/264-schema.json].

### Cross-Object Dependencies

| Lookup Target           | Source        | Operation here                  |
|-------------------------|---------------|---------------------------------|
| Product2                | qb-pcm        | Update only (`BillingPolicyId`) |
| LegalEntity             | qb-tax        | Readonly (qb-tax authoritative) |
| AccountingPeriod        | This plan     | Upsert                          |
| PaymentTerm             | This plan     | Upsert                          |
| BillingPolicy           | This plan     | Upsert, then Update             |
| BillingTreatment        | This plan     | Upsert, then Update             |
| GeneralLedgerAccount    | This plan     | Upsert                          |

## External ID / Composite Key Analysis (Confirmed via Org Describe)

### Schema-Enforced Unique Fields

| Object               | Field            | isUnique | isIdLookup | ExternalId |
|----------------------|------------------|----------|------------|------------|
| GeneralLedgerAccount | `AccountingCode` | **Yes**  | Yes        | `AccountingCode` ✅ |

### ExternalId Assessment

| Object                      | ExternalId                                                               | Name Auto-Num | Assessment |
|-----------------------------|--------------------------------------------------------------------------|---------------|------------|
| AccountingPeriod            | `Name;FinancialYear`                                                     | No            | ✅ 2 fields necessary (period name + year) |
| LegalEntity                 | `Name`                                                                   | No            | ✅ Human-readable (Readonly — qb-tax owns) |
| LegalEntyAccountingPeriod   | `Name`                                                                   | No (read-only)| ✅ Descriptive composite string |
| PaymentTerm                 | `Name`                                                                   | No            | ✅ Human-readable |
| PaymentTermItem             | `PaymentTerm.Name;Type`                                                  | **Yes**       | ✅ Composite from parent + type |
| BillingPolicy               | `Name`                                                                   | No            | ✅ Human-readable |
| BillingTreatment            | `Name`                                                                   | No            | ✅ Unique within org |
| BillingTreatmentItem        | `Name;BillingTreatment.Name`                                             | No            | ✅ Composite from parent |
| GeneralLedgerAccount        | `AccountingCode`                                                         | No (read-only)| ✅ Schema-enforced unique |
| GeneralLedgerAcctAsgntRule  | `Name`                                                                   | No            | ✅ Names are unique in this dataset |
| PaymentRetryRule            | `PaymentGatewayErrorCategory;PaymentRetryRuleSet.Name;RetryIntervalType` | No            | ✅ Composite uniqueness |
| Product2                    | `StockKeepingUnit`                                                       | No*           | ✅ Platform-enforced unique when RLM enabled |

## Large-deal billing — known limitation with `LegalEntity` treatment selection

`BillingPolicy.BillingTreatmentSelection = LegalEntity` (used by
"Billing Policy - Advance" and other region-keyed policies here) is reported
**not** to resolve reliably for large-deal orders (`IsLargeDeal = true`) at high
line counts during preprocess (`preProcessSalesTransaction`) [Open: not measured
here]. A `Default`-selection billing policy reads `DefaultBillingTreatmentId`
directly, so it is expected to resolve the same order [inferred].

**Guidance for large-deal demos/tests:** assign products to a `Default`-selection
billing policy (a large-deal order targets a single legal entity anyway).

**Automated workaround (large_stx builds).** When
`large_stx` + `billing` are on, `prepare_large_stx` runs
`seed_large_deal_billing_treatment`
(`scripts/apex/seedLargeDealBillingTreatment.apex`), which seeds a
`Default`-selection **`RLM Large Deal Policy`** + an `ExcludeFromBilling = Yes`
treatment **`RLM Large Deal - Exclude from Billing`** (no legal entity, no
treatment items — nonbillable treatments can't have items). At activation, the
"Prepare for Activation" action (`RLM_PreProcessOrderController.startPreprocess`)
sends that treatment inside the reprice it starts: one order-item record per
large-deal order item that has no `BillingTreatmentId` (or already has this one),
so the reprice's own save writes it, and preprocessing
(`preProcessSalesTransaction`) sets no other treatment on those lines [inferred]. A
line with another treatment is not sent. On a large order of 10 lines, 5 of which had
been given the products' billing-policy default treatment by a record update before
the action, those 5 carried it when read after the reprice, after preprocessing and
after activation; the other 5 got the exclude treatment, and the order's totals did not
change [Measured: 2027-01-01, 264, scratch, 10 lines at quantity 1, a custom list-price
pricing procedure]. That treatment is also the products' billing-policy default, so the
run does not show whether the reprice's save kept it or resolved it again from the
policy [Open: a large order with lines on a billable treatment
outside the products' billing policy, read after the reprice]. The 5 lines got no
billing schedules either: on 264 billing refuses the whole large order, so the run does
not show whether a billable line on a large order would get them otherwise. Standard orders
(`IsLargeDeal = false`) are not repriced and get no treatment from the action. After
preprocessing and after activation, every line of a large order that had no treatment
of its own carried the exclude treatment (the platform refuses billing schedules for a large order on 264 anyway, see
below); a standard order kept its own
treatment and got its schedules [Measured: 2027-01-01, 264, scratch, harness build
without the `LargeTransactionPilot` feature, 10 lines at quantity 1 through the action's Apex]. (An order gets this far only with a
pricing procedure that can price a large deal; the shipped default can't.) Orders
activated without the action go through preprocessing's own treatment
resolution [inferred]: follow the guidance above
for them.

- The treatment sent inside the reprice request stayed on every line (none had a
  treatment of its own) after the
  reprice, preprocessing and activation [Measured: 2026-12-24, REST form of
  the request, one-time products at quantity 1: two large orders of 10 lines on 264,
  a build without the `LargeTransactionPilot` feature, and one order of 1,001 lines
  on 264 with it]. Those runs used a custom pricing procedure, not the shipped
  default: a pricing setting, a List Price element, and assignments that copy the
  list price into `NetUnitPrice` and `TotalLineAmount`.
- Through the action's own Apex, with a custom pricing procedure of the same kind, a
  1,001-line order got one reprice; its graph took about 112 KB of heap and under
  40 ms of CPU to build, and `startPreprocess` used about 260 ms of CPU, 4 queries
  and no DML. All 1,001 lines carried the exclude treatment after preprocessing and
  after activation [Measured: 2027-01-01, 264, scratch, harness build without the
  `LargeTransactionPilot` feature]. The edit-access check adds one query
  [Repo: unpackaged/post_large_stx/classes/RLM_PreProcessOrderController.cls], and a 10-line
  order used 5 [Measured: 2027-01-01, 264, scratch, harness build without the
  `LargeTransactionPilot` feature]. 1,001 lines is the largest order measured [Open: an
  order of several thousand lines, where the reprice may cap the request's size].
- Written apart from the reprice, the exclude treatment does not stay: written before it, the
  reprice's save clears it and preprocessing sets the ordinary treatment; written
  after pricing, it sets the order's `ValidationResult` to `TransactionIncomplete`,
  and preprocessing and activation are refused [Measured: 2026-12-24, 264, one scratch
  build without the `LargeTransactionPilot` feature, 10 lines at quantity 1].
- On 264 the platform refuses `createBillingSchedulesFromBillingTransaction` for a
  large order anyway: "We can't process billing for such large transactions."
  [Measured: 2026-12-24 and 2027-01-01, 264, scratch builds, 10 lines at quantity 1]

What else works and fails for large deals is in the
[build guide](../../../../../docs/guides/prepare-rlm-org-build-guide.md) (Large
deals with and without the `LargeTransactionPilot` feature).

## Optimization Opportunities

1. **Simplify activation**: The 4-pass SFDMU load + 2 Apex activation scripts is complex — consider whether the Apex scripts alone could handle all activation, reducing to a simpler 1-pass SFDMU plan
2. **LegalEntity field gap**: Same missing geo/email fields as qb-tax — coordinate update across both plans
3. **Corrections behind `skipExistingRecords`**: PaymentTerm, PaymentTermItem, BillingPolicy, BillingTreatment, and BillingTreatmentItem use `skipExistingRecords: true`. SFDMU skips only a CSV row that matches a record in the org, so a new row still loads: on an org with two of the policies and treatments, a load added the other one and the other 13 (264, 2026-12-26). A correction to a record that already exists does not land in Pass 1, so apply it another way.
