# DocGen, UX, PRM, Constraints, DRO and Quote/Order Errors

Failures in the feature bundles and in place, quote-to-order and order API calls (steps 10, 22, 24, 31). Quick Rules, the step table and the diagnostic commands stay in [SKILL.md](../SKILL.md).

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
`RLM_AssetActionSourceTrigger` and their test classes; a deploy that contains Apex runs all local Apex tests on a production-type org):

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

**Cause:** Salesforce 260 platform bug — `ExecuteOnRuleId` not created on
INSERT.

**Fix:** The `update_product_fulfillment_decomp_rules` task re-saves the
records to trigger ruleset generation. If it still fails, manually re-save
in Setup.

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
ind.dro_assetization_in_dynamic_revenue_orchestrator]. If the plan has nothing to wait for, the two requests meet and one is
refused [inferred from their times]. The other creates the assets. The `large_stx` version of the flow doesn't submit large deals, so
there this isn't the cause [Repo: `unpackaged/post_large_stx/flows/`].

Orders activated one after the other [Measured: 2026-12-27, 264, default scratch build]:

| New-sale order | Activations | Refused | Assets |
|---|---|---|---|
| One line, plan completes at once | 5 | 2 | One per line |
| One or three lines whose fulfillment steps wait for a person | 8 | 0 | One per line, while the plan was still in progress |

Neither request can be dropped for every order: with `submitOrder` alone, the one-line order got its asset, but an order whose steps
wait had none a minute later (one run each) [Measured: 2026-12-27, 264, default scratch build].

**Fix:** none is needed when both of these hold; both refused orders above passed:

1. `SELECT OrchestrationSbmsStatus FROM Order WHERE Id = '<order>'` reads `Completed`. `Assetization Failed` that stays means
   the assets or the fulfillment assets were not made: retry [Help: ind.dro_retry_assetization_for_an_order]. While fulfillment
   steps wait it reads `Decomposed`, so judge again when they are done.
2. Every line that should have an asset has one. For a new sale:
   `SELECT ReferenceEntityItemId, AssetAction.AssetId FROM AssetActionSource WHERE ReferenceEntityItemId IN (SELECT Id FROM OrderItem WHERE OrderId = '<order>')`.
   Lines of a product that isn't assetizable have none, a ramp's lines share one asset, and a line with detail rows is
   listed under its `OrderItemDetail` Id ([group-continuity.md](../../asset-lifecycle-changes/references/group-continuity.md#finding-an-assets-group)).

The platform deleted both refused rows within a second, so only `sf data query --all-rows` shows them [Measured: 2026-12-27, 264, default scratch build]; in one of
three earlier runs the row stayed on the order [Measured: 2026-12-26, 264, default scratch build].

Same category, other messages: no assetizable line on the order
([updates-and-runtime.md](../../dro-plans/references/updates-and-runtime.md)). Same message on a swap:
[cancel-swap-and-linking.md](../../asset-lifecycle-changes/references/cancel-swap-and-linking.md).
