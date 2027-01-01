# Permission, PSG and Context Definition Errors

Moved from `SKILL.md`. Permission set group, field-visibility and context-definition failures (step 1). Quick Rules, the step table and the diagnostic commands stay in [SKILL.md](../SKILL.md).

## Permission & PSG Errors

### Permission Set Group stuck in "Outdated"

**Cause:** PSG needs recalculation after PSL changes or deploy.

**Fix:** The `recalculate_permission_set_groups` task handles this
automatically — it touches the PSG Description field to trigger recalc,
then polls. If it times out:
1. Check PSG status in Setup → Permission Set Groups
2. Manually trigger recalculation
3. Increase `timeout_seconds` option (default 300s)

### Core group refused: "The user license doesn't allow the permission: UseTemplatedApp"

**Symptom:** `core_groups` logs `2 refused` for `RLM_RCB` and `RLM_RMI` and the build stops at
`prepare_core` step 10. A build from before that step failed on a refusal went on, and stopped at
`deploy_post_billing` because an action such as `createBillingSchedulesFromBillingTransaction`
cannot be found.
**Cause:** the user had no license that allows `UseTemplatedApp`, which the platform adds to both
groups. `assign_feature_psls` step 3 assigns `EinsteinAnalyticsPlusPsl` for this on every build; a
build from before that change skipped it with `analytics` off.
**Fix:** `cci task run assign_org_access -o access_set analytics_licenses --org <alias>`, then the same
with `-o access_set core_groups`, and check that the second reports 0 refused.

### PSG reads "Updated" but its users lack fields a member set grants

**Cause:** a group's aggregate is recomputed when its *components* change, not when a
member permission set's own permissions grow. `RLM_RCB` is deployed in `deploy_pre`;
its managed Billing Admin set gains the Dispute/DisputeItem billing fields only when
`post_billing` turns on dispute management, so the group can read **Updated** while the
admin lacks `DisputeItem.ApprovedAmount` (Dispute Details save fails: "Approved Amount
field not found"). Timing-dependent: some builds aren't stale.

**Diagnose:** compare the group's aggregate (`SELECT Field FROM FieldPermissions WHERE
ParentId IN (SELECT Id FROM PermissionSet WHERE PermissionSetGroup.DeveloperName =
'<PSG>')`) with its components' grants. `FieldDefinition` and describe hide fields the
user can't read, so a missing field there is not proof the field doesn't exist.

**Fix:** a Description edit does NOT recalculate an Updated group. A component change
does: `recalculate_permission_set_groups` with `force_recalc: true` adds and removes an
empty probe permission set (`RLM_PSG_Recalc_Probe`) and, with `verify_fields`, fails if
the fields are still absent. The build runs it for `RLM_RCB` as `prepare_billing` step 20
(`recalculate_billing_psg_after_settings`); on an older org, run that task once. The
empty `RLM_PSG_Recalc_Probe` permission set it creates stays in the org by design: it
grants nothing and is safe to leave (or delete; the task recreates it).

### PSG recalculation fails with "Failed" status

**Cause:** Conflicting permissions in the PSG's member permission sets.

**Fix:** Check Setup → Permission Set Groups → the failing PSG for conflict
details. Remove conflicting permission set members.

### A standard field is on the layout but missing from the form, describe and SOQL

**Example:** in a fresh 264 org, New Billing Account shows only Primary Billing
Address, with no Shipping Address, Bill Day of Month or Payment Term.
`SELECT ShippingStreet FROM BillingAccount` fails with "No such column".

**Cause:** missing FLS, not missing schema. Describe, data-API `FieldDefinition`
and SOQL all hide fields the running user can't read. That makes a hidden field
look as if it doesn't exist. The standard Billing permission sets don't grant
these three fields, and fresh orgs don't always give profiles FLS on fields a
release adds. Opening the object in Setup → Object Manager was seen to
back-fill profile FLS, so an org you've browsed in Setup is no longer evidence.

**Diagnose:**
- Check the schema without the FLS filter: run
  `sf data query --use-tooling-api -q "SELECT QualifiedApiName FROM FieldDefinition WHERE EntityDefinition.QualifiedApiName='BillingAccount'"`.
- Then compare `FieldPermissions` for the user's permission sets.

**Fix:** grant FLS through a permission set, never a custom field. For
BillingAccount the build does this with `RLM_BillingAccountFieldAccess` (in
`RLM_RCB` and the billing persona PSGs). On an org built before that change,
set the field's FLS in Setup, then hard-refresh Lightning.

### The sales rep persona sees no usage records (`TransactionJournal`), but `UserRecordAccess` says Read

**Example:** on the Account page's View Usage, the sales rep persona gets "No records found" in
the **Usage** table, even for usage it uploaded itself. The admin sees the rows.

**Cause:** without View All on `TransactionJournal`, the persona sees none of its rows. The object
has no owner field. Its org-wide default reads Read/Write, and `UserRecordAccess` reports Read, but
the user's SOQL returns nothing and a retrieve by Id returns `NOT_FOUND` (checked live on 264, todo
315). Object Read, FLS, the usage licenses and a `LegalEntityId` don't change it; the admin sees
the rows through its profile's View All.

**Fix:** none in the build, by design: View All exposes every account's usage records, so the
persona keeps an empty Usage table (see `docs/references/revenue-cloud-permissions.md` → *Record
sharing*). Don't re-check OWD, FLS or PSLs for this symptom. For a user who should see all usage,
the standard Accounts Receivables Admin permission set (`RevenueLifecycleManagementAccountingAdmin`,
Billing license) includes View All on the object.

### The sales rep cannot activate an order, or open a service contract

Both are limits of the build's sales rep persona by design, not faults [Measured: 2026-12-27, 264, scratch, as that user].

- **Activating an order** is refused: "You don't have permission to activate Orders." The build does not give the persona
  the user permission Activate Orders, because orders are open to every internal user, so it would cover every order in
  the org, and activating one starts its billing and changes assets. The rep makes the order and someone else, such as the
  build's administrator, activates it. With only that permission added (it needs Read and Edit on Order), the rep's activation worked.
- **A service contract** (a build with `mfg_core`) that someone else owns is not found. Service contracts are private, and
  the administrator owns those the sample steps make. The rep can read entitlement records but not which contract each
  belongs to, because that user cannot read `Entitlement.ServiceContractId`; so the contract's Entitlements list is left out too.
  Showing a contract with its entitlements takes both: access to the records (measured with View All on the object; a
  read-only sharing rule should do, not tried) and read on that field. Either one alone did not. Don't assign
  `RLM_MFG_RCA` for this: it also lets the user create and edit service contracts.

### The sales rep does not see a renewal opportunity

**Cause:** opportunities are private, and a renewal opportunity belongs to the user whose order activation created it. The
sales rep persona cannot activate orders (above), so that is someone else, and the rep gets "not found" for the
opportunity [Measured: 2026-12-27, 264, scratch, on accounts the administrator owns].

**Fix:** the owner or an administrator changes the opportunity's owner to the rep. Then Generate Renewal Quote and
Consolidate Renewals work for the rep. Consolidate Renewals offers only the renewals the rep can see, so hand over each one.

---

## Context Definition Errors

### `INSUFFICIENT_ACCESS` on context plan apply

**Cause:** recorded, with no date or release, for a Connect API PATCH that carried a
relationship-traversal hydration rule. On 264 the `context-node-mappings` PATCH accepted both
hops of an existing two-hop mapping in the right shape
(`docs/references/context-service-patch-shapes.md`) [Measured: 2026-12-24, 264, scratch].

**Fix:** This is handled automatically by the task — it falls back to
direct SObject REST API calls for `ContextAttributeMapping` and
`ContextAttrHydrationDetail` records. If it still fails, verify the running
user has the correct PSLs assigned.

### Context definition not found

**Cause:** `developer_name` doesn't match any existing context definition.

**Fix:** Context definitions are extended at runtime by `extend_context_*`
tasks in `prepare_core` (step 1). Ensure `prepare_core` ran successfully
before the failing step.


### Configure stops with "there's no active Promotions Rule Library"

**Cause:** the setting `enableGlobalPromotionsForRevenueCloud` is on and the org has no default promotions library.

**Fix:** give the org a default library, or switch promotions off:
[both ways](../../promotions/references/post-spin-runbook.md#open-the-configurator-again).

### Promotions tab shows "Something went wrong"

The tab is there only while the setting `enableGlobalPromotionsForRevenueCloud` is on. A default build no longer
turns it on, because with it on and no default promotions library a person cannot open the product configurator.
With it off the side panel has no Promotions tab. [Measured: 2026-12-26, 264, one default Enterprise scratch build]

**Cause:** the build assigns the licence `RevPromotionsManagementPsl` but not the standard permission
set `RevPromotionsManagement` ("Apply Promotions on Sales Transactions"). Field read on the coupon and
applied-date fields fixes only the GraphQL query; `getPromotionDetails` still errors.

**Fix:** assign the permission set to the agent. After it, the tab loads [Measured: 2026-12-16,
264.15.x, ent-r1 harness build]. If it then says "This page has an error", as it did on four scratch orgs without a
default promotions library [Measured: 2026-12-27, 264], run
[`prepare_promotions_default`](../../promotions/references/post-spin-runbook.md#setup-flow-prepare_promotions). With that
kind of default the tab listed a promotion and applied it [Measured: 2026-12-28, 264, one Enterprise scratch org].

### Custom app cannot be created

**Cause:** the org hit its custom-app limit. A new app also needs a permission set with
`applicationVisibilities` assigned.

**Fix:** repoint an existing test app to the new page instead of adding one [Measured: 2026-12-16,
264.15.x, ent-r1 harness build].
