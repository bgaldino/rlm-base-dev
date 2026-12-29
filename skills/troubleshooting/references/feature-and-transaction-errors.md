# DocGen, UX, PRM, Constraints, DRO and Quote/Order Errors

Failures in the feature bundles, in place, quote-to-order and order API calls, and in asset creation at activation (steps 10, 22, 24, 31). Quick Rules, the step table and the diagnostic commands stay in [SKILL.md](../SKILL.md).

## DocGen Errors

### DocumentTemplate binary mismatch

**Symptom:** A DocumentTemplate's binary does not match its `.dt` file after deploy (for example every template holds the same content, or a generated document has another template's layout).

**Cause:** A batch deploy seen in or before March 2026 left templates with the
wrong binary, matching the first template alphabetically (cause not isolated; the
repo's own `RLM_QuoteProposal_1.dt` was also once wrong) [Repo: commit 4566619a7,
2026-03-13]. A 264.15.6 deploy keeps
each binary ([Measured: 2026-12-18, 264.15.6 (USA1016), ent-r1 harness build];
see `document-generation/references/template-lifecycle-and-testing.md`), so on that release
a mismatch has another cause, such as a wrong `.dt` file in the repo.

**Fix:** Compare each template's `ContentVersion.Checksum` with the MD5 of its
`.dt` file. The `fix_document_template_binaries` task uploads the repo `.dt`
binary for each template whose latest checksum differs, and fails when no `.dt` file is found or a `.dt` cannot be matched to a template; run it after the
templates are deployed, before or after activation: `deploy_post_docgen` and `activate_docgen_templates` for the shared
templates. For the manufacturing templates set `templates_dir`.

### EmailTemplatePage deploy fails

**Cause:** `EmailTemplatePage` flexipages cannot be deployed via Metadata API
(permanent platform restriction).

**Fix:** These are in `.forceignore`. The templates are created at runtime by
`create_approval_email_templates` via the REST API. Do NOT add
`EmailTemplatePage` files to `templates/flexipages/`.

---

### DocGen output empty but status Success

**Symptom:** A section of a Context Service document has no rows, and the process says `Success`.

**Cause:** Usually the transformation joins on something other than the record id, or the template names a section that
the JSON does not have (`relatedRecords` is the name).

**Fix:** See
[data-processing-engine](../../data-processing-engine/references/context-service-transforms.md#when-the-document-is-wrong).

---

## UX Assembly Errors

### AppSwitcher deploy blocked

**Symptom:** AppSwitcher excluded from deploy; warning logged.

**Cause:** Org's AppMenu contains managed ConnectedApp or Network entries that
the Metadata API can't validate.

**Fix:** This is by design. The `reorder_app_launcher` task (step 2 of
`prepare_ux`) handles App Launcher ordering via Aura XHR. No action needed.

### Assembled UX has wrong content

**Cause:** Editing `unpackaged/post_ux/` directly instead of `templates/`.

**Fix:** Edit the source templates, then re-assemble:
```bash
cci task run assemble_and_deploy_ux -o deploy false
```
Inspect `unpackaged/post_ux/` to verify, then deploy.

---

## PRM & Community Errors

### Network deploy fails (emailSenderAddress)

**Cause:** The committed `rlm.network-meta.xml` holds a placeholder sender address.
`deploy_post_prm` reads the Network's own address from the org and puts it in the
deploy package; the repo file is never written. The address cannot change once the
Network exists, so the deploy has to send the value the org already has.

**Fix:** The deploy stops before sending anything when the Network is missing, has no
sender address, or the repo file no longer holds the placeholder exactly once. Check
the Network exists:
```bash
sf data query -q "SELECT Id, Name, UrlPathPrefix FROM Network" --target-org rlm-base__beta
```

### Real sender address in a Network file

**Cause:** Not the build: no step writes an org's address to a repo file. A build from
before this changed that failed mid-deploy could leave one, as could a hand edit.

**Fix:** Reset the file: `git checkout -- unpackaged/post_prm/force-app/main/default/networks/rlm.network-meta.xml`

---

## Constraints / CML Errors

### Unresolved ESC associations

**Cause:** The model's product catalog (qb-pcm, or mfg-pcm for the manufacturing
models) not loaded before constraint model import.

**Fix:**
1. Load PCM data: `cci task run insert_quantumbit_pcm_data --org beta` (or
   `insert_mfg_pcm_data`)
2. Retry import: `cci task run import_cml -o data_dir <path> --org beta`

### A non-admin's quote fails: "Something went wrong while running configuration rules"

**Example:** on an org spun from a template, the sales rep's first quote with configuration rules on
(the default) fails with `UNKNOWN_EXCEPTION`, for any product, on every retry. The admin's
quote succeeds, and after that the rep's do too.

**Cause:** the constraint-solver cache is keyed by org, so a template-spun org always starts
with it empty. So does an org whose models were activated by an `ExpressionSetVersion.IsActive`
update instead of through the constraint-version resource (builds before todo 064's fix). The first configuration-rules run catches `MODEL_NOT_FOUND` and
redeploys the active models as the **running user**. Part of that redeploy reads the
constraint-model `ExpressionSet` records in user mode. `ExpressionSet` sharing is
Private, so a user who can't see those rows fails, and the error surfaces as the generic
message. The admin can see them, so the admin's run fills the cache for everyone.

**Diagnose:** in the user's debug log, `RLM_CONFIGURATOR_END` shows
`MODEL_NOT_FOUND_EXCEPTION` "Found no constraint models" while `RLM_CONFIGURATOR_BEGIN`
reports `activeModelCount` > 0. As the user,
`SELECT COUNT() FROM ExpressionSet WHERE UsageType = 'Constraint'` returns 0.

**Fix:** the build shares constraint-model Expression Sets Read with all internal users
through the criteria sharing rule `ExpressionSet.RLM_Constraint_Models_Read`
(`unpackaged/post_constraints/sharingRules/`). Pricing procedures and other Expression Sets
stay Private. The rule covers internal users only; external (Experience Cloud) users get no
access from it. On an org built before that change, deploy only the rule, not the whole
`post_constraints` bundle (that bundle re-applies the repo's IndustriesConstraints and
ProductDiscovery settings over any later org changes, and redeploys `RLM_QuoteItemTrigger`,
`RLM_OrderItemTrigger`, `RLM_AssetActionSourceTrigger`, their handler and test classes; a deploy that contains Apex runs all local Apex tests on a production-type org):

```bash
sf project deploy start --source-dir unpackaged/post_constraints/sharingRules --target-org <sf_alias>
```

As a one-off, an admin quoting one configured product also fills the cache, and so does
cycling any one constraint model with `manage_expression_sets` (`deactivate_versions`, then
`activate_versions`): one activation deploys every active model (todo 313). Do **not** turn
off `executeConfigurationRules`: that skips the rules.

### `manage_expression_sets` fails: "Constraint version status update failed"

**Cause:** the constraint-version resource refused to deploy (or remove) the model and said
so in its response body; HTTP was still 200. `manage_expression_sets` activates constraint
models through that resource, so `prepare_constraints` step 10 (step 15 for manufacturing) fails instead of reporting
success while the solver keeps the old model. The `errors` in the message come from the
platform. Typical causes: the model doesn't compile (check it with `validate_cml`), a product
in it has no `Type`/`Port` association (see *Unresolved ESC associations*), or the context
definition the model uses is inactive.

**Fix:** correct the model or its associations, re-run `import_cml`, then cycle the version
again (deactivate, then activate).

A cold solver (a template-spun org, or one built before todo 064's fix) is not a cause.
Checked live on 2026-10-29 (todo 313) on an org whose solver held no models, with both
versions still Active: step 9's deactivate returned `success: true` for both, and step 10 left
the solver warm (the sales rep's next quote needed one configurator pass, with no
`MODEL_NOT_FOUND`). Cycling only `QuantumBitBundle_V1` also succeeded, and the next quote,
for a `Server2` product, solved in one pass; cycling only `Server2_V1` did the same for a
`QuantumBitBundle` product. Activating one constraint model deploys every active one, so a
single-model cycle is enough.

---

## DRO Errors

### ProductFulfillmentDecompRule missing ExecuteOnRuleId

**Cause:** the rule has no condition, or its condition did not save. An empty
`ExecuteOnRuleId` is right for a rule without `ConditionData`, which is every
rule `qb-dro` and `mfg-dro` ship. On 264 the platform creates the ruleset at
insert; the 260 bug that needed a second save is gone.

**Fix:** read `ConditionData` on the rule. If it is empty, load or set it; the
JSON shape and the validator messages are in
[conditions and rule libraries](../../dro-plans/references/authoring-and-deployment.md#3-conditions-and-rule-libraries).
If the condition is there and the lookup is still empty, the rule may date from 260 in an org
that was upgraded since: save the rule once more and read it again [inferred].

---

## Quote and Order API Errors

### "Could not find product with ID ..."

**Cause:** the product id a line carries was not returned for that account, price book and context
(not in the transaction's price book or catalog), or the id is empty ("ID: null") [Platform
behaviour, traced in part]. A qualification procedure excluding the product would plausibly do the
same (inferred, not traced). Product details are cached per session context, so a catalog change
after the first configure in the same context may not show until a new context is used [Platform
behaviour, traced].

**Fix:** check the line's product id and its price book entry first. After a load that adds
products, the error was measured to stop once the decision-table refresh and search index rebuild
finished (`product-catalog-loading/references/plan-loading.md` fact f). Straight after a build or a load
the error persists until both finish; the catalog cannot be browsed before then [Owner, 2026-11-29].
`prepare_rlm_org` waits for both at its last step; after a load, run `refresh_all_decision_tables`
and `rebuild_search_index`, then `cci task run wait_for_org_readiness --org <cci_alias>`, and retry
once it passes.

**Variant: `ProductDetailsNotFound`** (shown as `__MISSING LABEL__ ... NearCoreConfiguratorAPIErrorMessages`)
on Place, a deep clone or the first Configure of a product created after the last sync. The
Price Book Entry decision table (`Price_Book_Entry_Decision_Table_v2`) predates the product; an
incremental refresh clears it, while a Force reprice or turning the clone's validation options off
does not. A clone that fails this way can leave an empty Copy header
[Measured: 2026-12-16, 264.15.4 (USA1016), ent-r1 harness build].

### `createOrdersFromQuote` refuses: "currently syncing ... uncommitted changes"

**Cause:** with Asynchronous Opportunity Sync on, order creation refuses a quote that is marked
syncing and was modified after the opportunity's last sync time [Platform behaviour, traced]. Which
saves count (for example flow or pricing saves) was not established. Measured on two quotes
[Measured: 2026-11-12, 264, scratch]. `createOrdersFromQuote` after a successful
`syncQuoteOpportunity` refused with this message. On the quote whose steps were logged, a Status: Accepted
write came between the sync and the order. A retry on that quote about 15 s later, with no second
sync, created the order; the traced rule doesn't explain that. The other quote was ordered later,
after another sync. Which other saves moved the quote was not identified.

This repo's `post_utils` bundle (flag `utils`) turns the setting on [Repo: `unpackaged/post_utils/settings/RevenueManagement.settings-meta.xml`]. It read true after the build
[Measured: 2026-11-12, 264, scratch]. It is declared with no default-on attribute, so it is
expected off until set [Platform behaviour, traced]; the fresh-org value is not measured,
because the build sets it.

**Fix:** set the status (and make any other change) before syncing, sync last, then order
[inferred from the traced rule; this order was not run]. If it refuses, retry about 15 s later, or
sync again; the retry with no second sync created the order [Measured: 2026-11-12, 264, scratch; one quote;
the sync-again step follows from the traced rule]. See
`quote-negotiation-rounds` → Final round to order.

### Place on an Order fails with "couldn't fetch the data for ... context definition"

Seen with `pricingPref` System or Force while Skip succeeded [Measured: 2026-11-12, 264, scratch; one org]; that org's pricing procedure was customised. It hit a plain reprice of an existing order, not only amend, cancel or renew with Order output, and the order had priced when `createOrdersFromQuote` created it.
A quote-only custom mapping is one known cause but did not explain this case. There the cause was
a stock procedure tag with no attribute row on the Order lens, found by bisecting the declared tags
(Apex tag query on the Order lens) and fixed by a field-less Order-lens row [Measured: 2026-11-12, 264,
scratch; one org]. Query the procedure's declared tags on the Order lens, halving the set to find the
offender. See `rlm-business-apis/references/backdated-asset-lifecycle.md` and `context-service`.

### An activated order logs `AssetizationFailed`: "another request to create or update assets is in progress"

**Symptom:** a `RevenueTransactionErrorLog` row on the order, category `OrderToAsset`, code `AssetizationFailed`: "We couldn't
process the request because another request to create or update assets is in progress. Try again later."

**Cause:** the flow `RLM_Submit_Order_on_Activation` submits the order to fulfillment and then asks for the assets
itself [Repo: `force-app/main/default/flows/`]. Fulfillment also creates the assets when its plan completes [Help:
ind.dro_assetization_in_dynamic_revenue_orchestrator]. If the plan has nothing to wait for, the two requests can meet, and fulfillment's
is refused [inferred from its status]. The flow's request creates the assets, and the fulfillment status corrects itself. The `large_stx`
version of the flow doesn't submit large deals, so there this isn't the cause [Repo: `unpackaged/post_large_stx/flows/`].

New-sale orders activated one after the other, six of the 21 with an error path added to the flow [Measured: 2026-12-27, 264, default scratch build]:

| Order | Activations | Refused | Assets |
|---|---|---|---|
| One line, plan completes at once | 21 | 10 | One per line |
| One or three lines whose fulfillment steps wait for a person | 8 | 0 | One per line, while the plan was still in progress |

Don't swap the two actions to cure it: with the asset request first, 5 of 20 one-line orders were still refused. Don't drop the flow's
asset request either: with `submitOrder` alone, an order whose steps wait had no asset a minute later (one run) [Measured: 2026-12-27, 264, default scratch build].

**Fix:** none is needed when both of these hold; they held for all ten refused orders:

1. `SELECT OrchestrationSbmsStatus FROM Order WHERE Id = '<order>'` reads `Completed`. While fulfillment steps wait it reads
   `Decomposed`, so judge again when they are done. If it stays `AssetizationFailed`, correct the cause and then call
   `createOrUpdateAssetFromOrder` for the order; submitting it again is always rejected [Help: ind.dro_retry_assetization_for_an_order].
   If it is empty, see the next entry.
2. Every line that should have an asset has one. While fulfillment steps wait, a line can still have none: if the flow's own request
   failed, fulfillment asks again when its plan completes [Measured: 2026-12-27, 264, default scratch build]. For a new sale:
   `SELECT ReferenceEntityItemId, AssetAction.AssetId FROM AssetActionSource WHERE ReferenceEntityItemId IN (SELECT Id FROM OrderItem WHERE OrderId = '<order>')`.
   This semi-join does return rows, although the lookup can point to several objects [Measured: 2026-12-27, 264, default scratch build]. A standalone product that isn't assetizable has
   none, and in a bundle the root's setting decides for its components
   ([when a product becomes an asset](../../product-catalog-modeling/references/selling-models-and-lifecycle.md)); a ramp's segments can share one asset or have one each
   ([shapes](../../ramped-quotes/references/bundle-children-lifecycle.md#assetization-shape)), and a line with detail rows is listed under its
   `OrderItemDetail` Id ([group-continuity.md](../../asset-lifecycle-changes/references/group-continuity.md#finding-an-assets-group)).

   If the order is `Completed` and a line has no asset because its product was wrongly not assetizable, correct the product and call
   `createOrUpdateAssetFromOrder` once for the order: two of two orders with that product only got their asset and stayed
   `Completed` [Measured: 2026-12-27, 264, default scratch build].
   For a large deal this did not work: see the [build guide](../../../docs/guides/prepare-rlm-org-build-guide.md).

**A row that starts "The order activation flow could not create this order's assets"** comes from this repo's flow, not from the platform.
The order was still submitted. It can outlive the problem: if the order's assets exist (point 2), or its products are not meant to become
assets, nothing needs doing. If the plan still waits, first correct the cause if there is one,
for example a product that should be assetizable ("another request to create or update assets is in progress" needs no correction), then finish the plan's steps: fulfillment asks for the assets again. If the plan is finished and an asset is still missing,
follow point 1 (`AssetizationFailed`) or the end of point 2 (`Completed`). The row belongs to the order's
owner; administrators and fulfillment admins and designers see it too, and other colleagues,
billing staff included, normally do not [Measured: 2026-12-27, 264,
default scratch build; for fulfillment and billing staff the permissions were read, not tried]. Details, and when there is no row:
[the error row of the activation flow](../../dro-plans/references/updates-and-runtime.md#the-error-row-of-the-activation-flow).

The platform deletes most of the `AssetizationFailed` rows of a refused second request within seconds, so only `sf data query --all-rows` shows them; a few stay [Measured: 2026-12-27, 264, default scratch build].

Same message on a swap: [cancel-swap-and-linking.md](../../asset-lifecycle-changes/references/cancel-swap-and-linking.md).

### The managed assets list refuses an action

**See:** after the last step of Amend, Renew, Cancel, Transfer, Rollback, or Swap (also as Upgrade or Downgrade), a screen says "No quote was created.", gives the platform's reason and names the asset, when the platform says that exactly one was refused. Read it before you close it:
Finish takes you back to the list, which marks the refused asset's row; click the mark to read the reason again. For a bundle the mark can
be on a component, which shows only when the bundle's row is open. Closing the screen with the X leaves no mark
[Measured: 2026-12-27, 264, scratch, as an administrator, with Amend, Renew and Cancel; 2026-12-28 for the screen of the other actions, as an administrator and for Transfer and Rollback as a sales rep].

**If the dialog just closes,** the org has the flow `RLM_ARC_Assets` from before this screen, or from when only Amend, Renew and Cancel had it: the message at the top only counts the refused
assets, so look for the mark on the row or inside the bundle. Get the screen with `cci task run deploy_post_utils --org <cci_alias>`.
With the screen in the org, a dialog that just closes means that the list's own check of the assets (`RLM_ARC_AssetValidator`) failed; the check's refusals, for example of a swap of a ramped asset, have a screen of their own [Repo: RLM_ARC_Assets.flow-meta.xml].

**Reasons seen:** a date before the asset's start (amend, renew and cancel), and a new start date for the renewal of a bundle with a
usage-based component [Measured: 2026-12-27, 264, scratch]; an expired asset renewed without *Override Renewal Term* [Measured: 2026-12-27, 264, scratch]; a transfer, swap, upgrade or downgrade
dated before the asset's start (a swap's reason speaks of amending the asset), and a rollback of an asset that has nothing to roll back,
or whose last change has already started [Measured: 2026-12-28, 264, scratch].
A date after every selected asset's end gives "doesn't have an associated asset state period", with a record ID and no name [Measured: 2026-12-27, 264, scratch].

### The managed assets list renews an asset a second time without a remark

**See:** Renew makes a new quote for a termed asset that already has a renewal. Nothing in the list or the dialog says so. It is a known limit of the
list and its flow; a remark would need a reliable way to tell that an asset is already renewed, and nothing here builds one.

| The first renewal is | What the second one gives, for a termed asset that is not usage-based |
|---|---|
| still a draft quote | another draft for the same period and amount [Measured: 2026-12-27, 264, scratch] |
| ordered and activated, and no dates are entered | a quote for the period after it [Measured: 2026-12-27, 264, scratch] |
| ordered and activated, and the entered start date is in the renewed period | a renewal line for the same period, at a total of 0 [Measured: 2026-12-27, 264, scratch; with the same renewal action, not from the list] |

Not every asset takes one. A usage-based asset whose first renewal is activated is
[refused](../../asset-lifecycle-changes/references/amendments-and-attributes.md), and Help allows a second renewal for termed assets and
regular bundles of them only, not for ramped, usage-based or derived-price ones. One org refused a termed asset too ("already renewed"), so test the
org ([Renewal stacking](../../asset-lifecycle-changes/references/cancel-swap-and-linking.md#linking-a-renewal-or-amendment)).

**Check before you renew,** with the asset's ID. The first query finds renewals still on a quote, the second those already ordered:

```sql
SELECT Quote.QuoteNumber, Quote.Status FROM QuoteAction WHERE SourceAssetId = '<assetId>' AND Type = 'Renew'
SELECT Id, ActionDate FROM AssetAction WHERE AssetId = '<assetId>' AND CategoryEnum = 'Renewals'
```

The second query also returns renewals that have already started and rolled-back ones; how to leave those out is in
[Finding assets that are already renewed](../../asset-lifecycle-changes/references/cancel-swap-and-linking.md#finding-assets-that-are-already-renewed).

**Fix:** delete the draft quote you don't need before anyone orders it.

### An activated order never reaches fulfillment, and `OrchestrationSbmsStatus` is empty

**Cause:** the run of `RLM_Submit_Order_on_Activation` for that order ended in an error, which undoes the submit. The order has no
`SalesTransactionFulfillReq` and often no `RevenueTransactionErrorLog` row.

- **The org has the flow from before its error path.** There a failed asset request stops the flow just after the submit. Seen with an
  order whose only product isn't assetizable, and in a test copy of the flow with a second asset request sent by hand during the
  activation [Measured: 2026-12-27, 264, default scratch build]. The flow in this repo now keeps the submit when that request fails: eight orders with no
  assetizable line and 18 with a second asset request, over several runs, all reached fulfillment [Measured: 2026-12-27, 264, default scratch build].
- **The submit itself failed.** That is still a flow error in both versions [Repo: the two versions of the flow].

**Check:** `SELECT Error, CurrentElement, CreatedDate FROM FlowInterview WHERE InterviewStatus = 'Error' AND InterviewLabel LIKE 'RLM Submit Order on Activation%' ORDER BY CreatedDate DESC`,
near the activation time. Rule out two orders that are not submitted by design, and don't submit those by hand: a large deal on a
`large_stx` build (`Order.IsLargeDeal` is true; for its missing assets see "A failed asset request on a large order
is an error record on the order" in the [build guide](../../../docs/guides/prepare-rlm-org-build-guide.md)), and an order with no `RevenueLifecycleManagement` row in `AppUsageAssignment` [Repo: the
two versions of the flow].

**Fix:**

1. If `CurrentElement` is `Assetize_Order` (not a large deal), deploy the current flow from `force-app`, or run `deploy_post_large_stx` on a `large_stx` build. If a product
   should become an asset and isn't assetizable, correct it before you deploy: otherwise the next automatic run completes the order without that asset
   (then see point 2 of the entry above). For any other element, correct what `Error` names.
2. The platform runs a failed run again by itself, with the flow version active then. Two of two stranded orders were submitted and completed at the next
   run after the error path was active [Measured: 2026-12-27, 264, default scratch build]. Three runs were seen on an order that
   kept failing, about 15, 31 and 61 minutes after the failure before each; when it stops trying is not known.
3. If the status stays empty, submit the order by hand: `submitOrder` with the order Id, and read `OrchestrationSbmsStatus` until it is `Completed`, or
   `Decomposed` while its steps wait for a person. Two of two such orders recovered. A later automatic run is then refused ("Order Already
   Submitted") and leaves a fulfillment request with status Rejected; the completed order is not changed [Measured: 2026-12-27, 264, default scratch build].

Don't send `createOrUpdateAssetFromOrder` while an order is being activated.
