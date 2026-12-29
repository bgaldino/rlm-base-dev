# Billing Domain

72 objects covering invoicing, payments, credits, tax, general ledger, collections, and billing policies.

## Billing Policy Objects

| Object | Purpose | Key Fields |
|--------|---------|-----------|
| `BillingPolicy` | Top-level billing policy | Name, DefaultBillingTreatmentId |
| `BillingTreatment` | Treatment within a policy | Name, BillingPolicyId, LegalEntityId |
| `BillingTreatmentItem` | Detail item within a treatment | Name, BillingTreatmentId |

## Billing Schedule Objects

| Object | Purpose | Key Fields |
|--------|---------|-----------|
| `BillingSchedule` | Schedule linking orders to billing | ReferenceEntityId (polymorphic: Order, OrderSummary, Quote), BillingAccountId (→ Account), BillingTreatmentItemId, TaxTreatmentId, OriginalBillingScheduleId |
| `BillingScheduleGroup` (BSG) | Groups billing schedules | BillingArrangementId, BillingTreatmentId, LegalEntityId, PaymentTermId, TaxTreatmentId |
| `BillingPeriodItem` | Period within a billing schedule | BillingScheduleGroupId, InvoiceBatchRunId, InvoiceId, InvoiceLineId |
| `BillingArrangement` | Arrangement container | — |
| `BillingArrangementLine` | Lines within an arrangement | — |
| `BsgRelationship` | Relationships between BSGs | AssociatedBsgId |
| `BillingMilestonePlan` | Milestone-based billing plan | BillingTreatmentId |
| `BillingMilestonePlanItem` | Items within a milestone plan | BillingMilestonePlanId, BillingScheduleGroupId |

## Invoice Objects

| Object | Purpose | Key Fields |
|--------|---------|-----------|
| `Invoice` | Invoice record | BillingAccountId (required → Account), BillingProfileId (→ BillingAccount), LegalEntityId, PaymentTermId, InvoiceBatchRunId |
| `InvoiceLine` | Line item on an invoice | InvoiceId, Product2Id, BillingScheduleId, BillingScheduleGroupId, LegalEntityId, TaxTreatmentId |
| `InvoiceLineTax` | Tax detail on an invoice line | — |
| `InvoiceAddressGroup` | Address grouping for invoices | — |
| `InvoiceLineRelationship` | Relationships between invoice lines | MainInvoiceLineId, AssociatedInvoiceLineId, InvoiceId |
| `InvoiceDocument` | Generated invoice document | — |
| `InvoiceBatchRun` | Batch invoice generation run | BillingBatchSchedulerId |
| `InvoiceBatchRunCriteria` | Criteria for batch runs | — |
| `InvoiceBatchRunRecovery` | Recovery for failed batch runs | — |
| `InvBatchDraftToPostedRun` | Draft-to-posted batch run | — |

## Credit/Debit Memo Objects

| Object | Purpose | Key Fields |
|--------|---------|-----------|
| `CreditMemo` | Credit memo | BillingAccountId (→ Account), LegalEntityId, ReferenceEntityId (polymorphic: Invoice, Order, OrderSummary) |
| `CreditMemoLine` | Line on a credit memo | CreditMemoId |
| `CreditMemoLineTax` | Tax on a credit memo line | LegalEntityId |
| `CreditMemoAddressGroup` | Address grouping | — |
| `CreditMemoInvApplication` | Application of credit to invoice | CreditMemoId, InvoiceId |
| `CreditMemoLineInvoiceLine` | Junction: credit memo line ↔ invoice line | CreditMemoLineId, InvoiceLineId, InvoiceLineTaxId, LegalEntityId |
| `DebitMemo` | Debit memo | — |
| `DebitMemoLine` | Line on a debit memo | LegalEntityId, TaxTreatmentId, BillingAddressId |
| `DebitMemoLineTax` | Tax on a debit memo line | BillingAddressId |
| `DebitMemoAddress` | Address for debit memos | — |

## Payment Objects

| Object | Purpose | Key Fields |
|--------|---------|-----------|
| `Payment` | Payment record | AccountId |
| `PaymentLineInvoice` | Payment applied to an invoice | LegalEntityId |
| `PaymentLineInvoiceLine` | Payment applied to an invoice line | — |
| `PaymentBatchRun` | Batch payment run | BillingBatchSchedulerId |
| `PaymentSchedule` | Payment schedule (may link to collection plan or invoice) | CollectionPlanItemId, ReferenceEntityId |
| `PaymentScheduleItem` | Items within a payment schedule | PaymentBatchRunId, PaymentId |
| `PaymentSchedulePolicy` | Policy for payment schedules | DefaultTreatmentId |
| `PaymentScheduleTreatment` | Treatment for payment schedules | — |
| `PaymentScheduleTreatmentDtl` | Detail within a payment treatment | — |
| `PaymentTerm` | Payment terms (Net 30, etc.) | Name |
| `PaymentTermItem` | Items defining payment term schedule | PaymentTermId, Type |
| `PaymentRetryRule` | Rules for retrying failed payments | — |
| `PaymentRetryRuleSet` | Set of retry rules | — |
| `PymtSchdDistributionMethod` | Distribution method for payment schedules | — |
| `Refund` | Refund record | — |
| `RefundLinePayment` | Refund applied to a payment | — |

## Tax Objects

| Object | Purpose | Key Fields |
|--------|---------|-----------|
| `TaxPolicy` | Tax policy (linked to Product2.TaxPolicyId) | Name, DefaultTaxTreatmentId, Status, TreatmentSelection |
| `TaxTreatment` | Treatment within a tax policy | Name, LegalEntityId, TaxEngineId, TaxPolicyId |
| `TaxEngine` | External tax engine config | TaxEngineName, TaxEngineProviderId, MerchantCredentialId, Status |
| `TaxEngineProvider` | Tax engine provider | DeveloperName |
| `TaxEngineInteractionLog` | Interaction log for tax engine calls | — |
| `TaxRate` | Tax rate record | LegalEntityId |

## GL and Accounting Objects

| Object | Purpose | Key Fields |
|--------|---------|-----------|
| `LegalEntity` | Legal entity for billing/tax | Name |
| `AccountingPeriod` | Accounting period | Name, FinancialYear |
| `LegalEntyAccountingPeriod` | Junction: LegalEntity ↔ AccountingPeriod | LegalEntityId, AccountingPeriodId |
| `GeneralLedgerAccount` | GL account | AccountingCode, LegalEntityId |
| `GeneralLedgerAcctAsgntRule` | GL assignment rule | CreditGeneralLedgerAccountId, DebitGeneralLedgerAccountId, LegalEntityId |
| `GeneralLedgerJrnlEntryRule` | Journal entry rule | CreditGeneralLedgerAccountId, DebitGeneralLedgerAccountId, GeneralLedgerAcctAsgntRuleId |
| `GeneralLdgrAcctPrdSummary` | GL period summary | LegalEntityAccountingPeriodId |
| `BillingBatchFilterCriteria` | Filter criteria for batch billing | BatchCriteriaId |
| `BillingBatchScheduler` | Batch billing scheduler | RunCriteriaId |

## Billing Account and Collections

| Object | Purpose | Key Fields |
|--------|---------|-----------|
| `BillingAccount` | Billing account record associated with an Account | AccountId, PaymentTermId, IsDefaultBillingProfile |
| `AccountBillingAccount` | Junction: Account ↔ BillingAccount | — |
| `CollectionPlan` | Collections plan | — |
| `CollectionPlanItem` | Items within a collection plan | — |

## Error and Audit Objects

| Object | Purpose |
|--------|---------|
| `RevenueTransactionErrorLog` | Error log for revenue transactions (references many billing objects) |
| `Dispute` / `DisputeItem` | Billing dispute management (requires specific license) |
| `SequencePolicy` / `SeqPolicySelectionCondition` / `SequenceGapReconciliation` | Sequence numbering policies (requires specific license) |

## Key Cross-Domain Relationships

```
LegalEntity ← TaxTreatment, BillingScheduleGroup, GeneralLedgerAccount, Invoice, CreditMemo (LegalEntityId)
Product2 ← InvoiceLine (Product2Id)
Product2.BillingPolicyId → BillingPolicy
Product2.TaxPolicyId → TaxPolicy
Order ← BillingSchedule (ReferenceEntityId)
Order ← Invoice, CreditMemo (ReferenceEntityId)
Account ← BillingSchedule, Invoice, CreditMemo (their `BillingAccountId` fields reference Account); Account ← Payment, BillingAccount (`AccountId`). The harness uses presence of a `BillingAccount` row as a conservative eligibility check before order activation; that guard does not establish that the platform requires such a row for activation. See the [billing profile diagnostic](../../../../scripts/txn_data_harness/docs/billing-profile-diagnostic.md).
BillingSchedule ← InvoiceLine (BillingScheduleId)
PaymentTerm ← Invoice, BillingAccount, BillingScheduleGroup (PaymentTermId)
TaxTreatment ← BillingScheduleGroup, InvoiceLine, BillingSchedule (TaxTreatmentId)
```

## Measured profile and invoice behavior

[Measured: 2026-12-29, API v68.0, fresh Enterprise scratch] Four independent
non-taxable ingestion records (Draft and directly Posted for one account with a
default BillingAccount profile and one with no BillingAccount row) were External.
Each used the Account in `Invoice.BillingAccountId`, had null
`Invoice.BillingProfileId`, `TotalAmount = 10`, and one Charge InvoiceLine with
`ChargeAmount = 10` and zero tax. No BillingAccount profile was created.

The same fresh-scratch comparison exercised case-9 quote invoices through Posted.
Both profile shapes used the Account in `Invoice.BillingAccountId` and null
`Invoice.BillingProfileId`; the profile-bearing Order still had no explicit
profile or PaymentTerm. The two-line Posted invoices had `TotalAmount = 936.98`,
sum of line `TaxAmount = 93.70`, and `TotalAmountWithTax = 1030.68`. A one-line
ordinary no-profile quote smoke had a Posted invoice with 450 pre-tax plus 45
tax, for `TotalAmountWithTax = 495`. Direct Draft invoice readbacks had 450
pre-tax plus 45 estimated tax, `TotalAmountWithTax = 495`, and `Balance = 495`.
The paired direct-order controls also reached Posted: both invoices had null
`BillingProfileId`, the Account in `BillingAccountId`, and one line linked to the
manifested schedule and product. These are observed amounts for the tested
products and org settings, not a universal tax rate or calculation rule. Read
tax and balance by invoice status and account for credits and payments before
comparing.

## Formulas on InvoiceLine

[Measured: 2026-11-26, 264.12.x (USA796), ent-sb0 harness build]:

- On 264 the `BillingSchedule` and `BillingScheduleGroup` lookups on `InvoiceLine` are
  formula-visible. The Insert Field picker lists them, and formulas through them deployed and
  returned the schedule's values, including through the schedule to its group and for a custom
  field on the schedule.
- `Category` is a picklist, so use `TEXT(BillingSchedule.Category)`.

Not measured:

- In 262 source the two lookups were not formula-visible [Platform behaviour, traced]
  [Open: check the Insert Field picker on a pre-264 org].
- Filling a custom field on a schedule through the billing context mapping; the formula read
  above used a value set by direct update [Open: extend BillingContext, select the custom
  intracontext mapping in Billing Settings, and read the field after a billing run].

## CustomInvoiceGroupKey on BillingSchedule

Setting `CustomInvoiceGroupKey` is refused when the schedule's group type isn't custom ("Remove the
custom invoice group key as the group type isn't custom"); the error also says values may contain
only letters, numbers, underscores and periods
[Measured: 2026-11-26, 264.12.x (USA796), ent-sb0 harness build]. The key can be changed only on
a schedule that is Ready for Invoicing, Error or Waiting For Milestone Event Accomplishment [Platform behaviour, traced].
Two custom-type schedules with one key made one invoice:
[Grouping](../../../billing-operations/references/scheduler-and-invoice-measured.md#grouping).

## SFDMU Data Plans

- `qb-billing` — 13 distinct objects (18 entries) across 4 passes (draft upsert → activate treatment items → set each treatment's policy → set each policy's default treatment). Upstream: `qb-pcm`
- `qb-tax` — 7 distinct objects (9 entries) across 2 passes. Upstream: `qb-pcm`, metadata (tax adapter)
