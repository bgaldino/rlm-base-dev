# Billing profile activation diagnostic

This is an isolated, scratch-only experiment for comparing two otherwise
similarly provisioned Accounts: one with a `BillingAccount` profile row and
one without. It measures the quote conversion path, the direct Order path with
`AppUsageAssignment`, and invoice ingestion as a control. It leaves the normal
harness cap unchanged.

Use one Account, one SKU, one transaction, and one run at a time. Prefer
accounts with matching currency, addresses, contact, legal entity context,
product eligibility, and billing settings. Do not create or modify
BillingAccount/Profile records during this probe: that would confound profile
selection with profile creation.

For the current shipped examples, Infinitech has a default profile and Global
Media has none, but Global Media is in Canada. Prefer Apex Dynamics as the
no-profile comparison for Infinitech if the selected SKU and pricebook are
eligible there; verify the full account shape in preflight before writing.

## Preview and scratch guard

Confirm the chosen org with `sf org display`. The diagnostic command matches
its id to an active, unexpired row from `sf org list --all
--skip-connection-status`, then verifies the matching
`ActiveScratchOrg` row in that registration's Dev Hub and rechecks the live
org id before each stage. `Organization.IsSandbox` alone does not identify a
scratch org.

For each quote/direct-order path, use the ordinary harness to create one Order
and stop at `order_draft` for a shared baseline. Preview both this baseline and
the requested full target first. With the current policy, an account without a
profile can preview through billing when its contact and address prerequisites
are satisfied; a missing prerequisite can still cap the requested target.

```bash
python -m scripts.txn_data_harness.cli plan --target-org <scratch-sf-alias> \
  --account "<account-name>" --product <sku> --count 1 --target-stage order_draft
python -m scripts.txn_data_harness.cli plan --target-org <scratch-sf-alias> \
  --account "<account-name>" --product <sku> --count 1 --target-stage invoice_posted
python -m scripts.txn_data_harness.cli run --target-org <scratch-sf-alias> \
  --account "<account-name>" --product <sku> --count 1 --target-stage order_draft \
  --concurrency 1
```

The command uses the default quote path. To test the direct Order path, create
a temporary config outside tracked scenario examples:

```yaml
defaults:
  kind: sales_txn_order
  target_stage: order_draft
scenarios:
  - account: "<account-name>"
    count: 1
    products:
      - sku: "<sku>"
        quantity: 1
```

Then run `cli plan --target-org <scratch-sf-alias> --config <temporary-config>`
for both `order_draft` and `invoice_posted` target stages, and
`cli run --target-org <scratch-sf-alias> --config <temporary-config>
--concurrency 1`. The direct path writes
`AppUsageAssignment(RevenueLifecycleManagement)` before stopping. Both paths
must stop at `order_draft` before any comparison continues.

The plan applies the current standard harness policy. A no-profile account with
the required contact and address prerequisites may now preview through the
billing stages; an account missing those prerequisites can still cap at
`order_draft`. The cap is a harness guard, not proof that Salesforce cannot
activate an otherwise eligible Order.

## Capture pre-activation state

Record a UTC `T0`, run id, account id, order id, scenario kind, and SKU. Read
the values below by those ids. Remove an optional field from the query only if
the org's describe says it does not exist, and record that fact.

```sql
SELECT Id, Name, CurrencyIsoCode FROM Account WHERE Id = '<account-id>'
SELECT Id, AccountId, PaymentTermId, IsDefaultBillingProfile
FROM BillingAccount WHERE AccountId = '<account-id>'
SELECT Id, AccountId, RLM_Billing_Profile__c, PaymentTermId, Status, Description
FROM Order WHERE Id = '<order-id>'
```

`Order.RLM_Billing_Profile__c` references `BillingAccount`; the
`BillingAccount.AccountId` lookup references Account. Record both the Order
profile lookup and profile `PaymentTermId` where present. `Order.PaymentTermId`
is an explicit order value; its absence leaves profile/account/org fallbacks
available. Do not infer which fallback was used from the configured value
alone; compare the resulting schedule group and invoice values.

For direct orders, verify the assignment before activation:

```sql
SELECT Id, AppUsageType, RecordId FROM AppUsageAssignment WHERE RecordId = '<order-id>'
```

## Continue a single manifest through existing steps

The diagnostic command calls the harness's existing `cli step` implementation
and step registry, so normal checkpointing and the invoice-submission
checkpoint remain in effect. It verifies scratch identity through the org
list, Dev Hub registration, and Organization read-back. It temporarily permits
one named transition for the exact manifest's Account when that Account has no
BillingAccount row. It does not override other Accounts, scenario kinds, or
stages.

Run this block separately for `order_activated`, `invoice_draft`, then
`invoice_posted`. Stop and inspect the org if any stage fails or times out.

```bash
python -m scripts.txn_data_harness.billing_profile_diagnostic \
  --target-org <scratch-sf-alias> \
  --manifest scripts/txn_data_harness/out/<run-id>.json \
  --to-stage order_activated
python -m scripts.txn_data_harness.billing_profile_diagnostic \
  --target-org <scratch-sf-alias> \
  --manifest scripts/txn_data_harness/out/<run-id>.json \
  --to-stage invoice_draft
python -m scripts.txn_data_harness.billing_profile_diagnostic \
  --target-org <scratch-sf-alias> \
  --manifest scripts/txn_data_harness/out/<run-id>.json \
  --to-stage invoice_posted
```

The helper checks the immediately preceding stage before each invocation.
After a successful invocation, change only `to_stage` and rerun against the
same manifest. Keep the exact manifest path and alias fixed. Never invoke a
later stage after a failed or uncertain earlier stage. For the with-profile
control, continue from the same `order_draft` baseline using ordinary
`python -m scripts.txn_data_harness.cli step --target-org <scratch-sf-alias>
--manifest <manifest-path> --to-stage invoice_posted`.

## Read back each checkpoint

After activation, expect Order `Activated`, one success-state BillingSchedule
per OrderItem, and a converged asset poll. Asset linkage is
`AssetActionSource.ReferenceEntityItemId` to OrderItem and `AssetActionId` to
AssetAction; read the Asset through `AssetAction.AssetId`:

```sql
SELECT Id, Status, RLM_Billing_Profile__c, PaymentTermId FROM Order WHERE Id = '<order-id>'
SELECT Id, Status, ReferenceEntityId, ReferenceEntityItemId, BillingAccountId,
       BillingScheduleGroupId
FROM BillingSchedule WHERE ReferenceEntityId = '<order-id>'
SELECT Id, ReferenceEntityItemId, AssetActionId, AssetAction.AssetId,
       AssetAction.CategoryEnum
FROM AssetActionSource
WHERE ReferenceEntityItemId IN (SELECT Id FROM OrderItem WHERE OrderId = '<order-id>')
SELECT Id, BillingAccountId, PaymentTermId FROM BillingScheduleGroup
WHERE Id IN (<billing-schedule-group-ids>)
```

The parent fields are not interchangeable: `BillingSchedule.BillingAccountId`
and `BillingScheduleGroup.BillingAccountId` reference Account. The Order custom
lookup references BillingAccount. Save the groups' `PaymentTermId` values and
compare them to the Order and profile values.

At `invoice_draft`, query the Invoice and its lines by the manifest's
`invoice_id`; record `Status`, `BillingAccountId`, `BillingProfileId`,
`PaymentTermId`, `DueDate`, `TotalAmount`, and line `BillingScheduleId` values. At `invoice_posted`, repeat
the same read and require `Status = 'Posted'`. The harness step checkpoints the
Draft submission before the generate call; do not restart generation when its
response or poll is uncertain. Inspect the manifest's `invoice_generate_submitted`
and the InvoiceLine links first.

If activation returns an error, polling times out, or any schedule is `Error`,
stop. Query `RevenueTransactionErrorLog` by the Order or related tracker before
retrying. `Order.Status = 'Activated'` alone is not a pass. For a successful
write, wait for the async step to settle, then compare the ids and values above
with the manifest and the intended profile selection.

## Ingestion control

Ingestion is a control for invoice account/profile behavior only; it skips PST,
activation, BillingSchedules, and Assets. It uses `Account.Id` for
`Invoice.BillingAccountId`, so it can run without a BillingAccount row. Use a
one-account, one-line temporary `invoice_ingestion` config, preview with
`cli plan`, run to `invoice_draft`, and read back the manifest Invoice and
InvoiceLine ids. Posted ingestion also requires an active non-taxable
`TaxTreatment`.

## Record results

| Observation | Quote conversion | Direct Order + AUA | Ingestion control |
|---|---|---|---|
| Account has BillingAccount row | | | |
| `IsDefaultBillingProfile` / profile id | | | n/a |
| Order profile lookup / PaymentTermId | | | n/a |
| Order activated | | | n/a |
| Schedule count/status and group profile/term | | | n/a |
| Asset count / poll status | | | n/a |
| Draft Invoice / Posted Invoice status | | | Draft/Posted result |
| Invoice account / term / due date | | | |
| Invoice `BillingProfileId` | | | |
| Error log / tracker findings | | | |

Generalize only to the tested route and profile shape. A successful run with a
BillingAccount row does not establish behavior for one without it. Do not
change the normal cap or claim a platform prerequisite until paired live
measurements support that conclusion.
