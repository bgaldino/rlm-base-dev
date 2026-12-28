# Asset Lifecycle Actions

Three opt-in actions for changing sold assets, deployed by `deploy_post_asset_lifecycle_actions` at the end of `prepare_quantumbit` when both `quantumbit` and `asset_lifecycle_actions` are on. `asset_lifecycle_actions` is off by default, so a default build ships none of this. Each one covers something the standard UI does not; the gap and the measurements behind it are in the VOC batch evidence (todo 451) and todo 565.

| Action | Where | What it does |
|--------|-------|--------------|
| **Amend Assets** | Opportunity record page | Amends root assets into a quote linked to that opportunity |
| **Add Filtered Assets** | Quote record page | Adds the account's assets that can still be amended, and only those, to the quote |
| **Renewal Quantity** | Asset field + Quote flow | Records the quantity an asset should renew at; a renewal quote's line is set to it once the quote is priced |

The `asset_lifecycle_actions` flexipage patches (`templates/flexipages/patches/asset_lifecycle_actions/`) place the quick actions, show Renewal Quantity on the Asset page after Current Quantity, and show Renewal Quantity Applied after Description in the Quote page's Quote Information section. They are gated in `scripts/ux/_flags.py` on the same two flags.

## Amend Assets

**Entry point:** QuickAction `Opportunity.RLM_AmendFromOpportunity` → Flow `RLM_AmendFromOpportunity` → standard action Initiate Amendment.

The standard Amend in the Managed Asset Viewer has no opportunity choice: it creates a quote with no opportunity, or a new one. This action starts from an opportunity record that already exists, so the deal can be opened before the quote:

- It refuses a closed opportunity, or one with no account.
- It lists the account's root assets under lifecycle management that still have quantity, for multiple selection, with an amendment start date and one quantity change.
- A start date in the past asks first: see [A start date in the past](#a-start-date-in-the-past).
- It calls Initiate Amendment with `amendOpportunityId` set to the opportunity and output Quote, then opens the quote.

The quantity change applies to every selected asset (Initiate Amendment takes one value per call). For different changes per asset, enter 0 and edit the lines on the quote. Select the bundle root; its components come with it.

Verified live (264, ent-sb0 build, 2026-11-30): on an open opportunity, one bundle root, quantity change 1, gave a quote linked to that opportunity with an Amend line +1 for the root and No Change lines for its components.

## Add Filtered Assets

**Entry point:** QuickAction `Quote.RLM_AddFilteredAssets` → Flow `RLM_AddFilteredAssets` → standard action Initiate Amendment.

The line editor's Add Assets modal has fixed columns and lists every account asset, including fully cancelled ones and assets already on the quote, which it shows disabled. This action lists only what can be added:

- assets of the quote's account under lifecycle management (`HasLifecycleManagement`);
- with quantity left (`CurrentQuantity > 0`), so fully cancelled assets are left out;
- root assets only (`ParentId` blank);
- not already the source asset of one of the quote's actions (`QuoteAction.SourceAssetId`).

It calls Initiate Amendment with `amendRecordId` set to the quote (quantity change 0, the chosen start date), which adds the assets to this quote rather than creating a new one. The dev guide lists `amendRecordId` only as an output, but as an input it adds to the given quote; the same is documented for the Connect amend resource as `outputRecordId`. Refresh the quote to see the new lines. A start date in the past asks first, as below.

Verified live (264, ent-sb0 build, 2026-11-30): on an empty quote it listed the account's bundle root, and adding it gave No Change lines for the root and its components; run again on the same quote, it said there were no eligible assets.

## A start date in the past

With a start date before the user's today, Amend Assets and Add Filtered Assets show a confirmation before they change anything. It names the date and says what it does to billing and revenue recognition, in the words of the managed assets list. **Next** goes on, **Previous** goes back to the date with the choices kept, and closing the dialog leaves everything as it was. Today or a later date is not asked about.

The confirmation does not check whether the platform will take the date; it names the two cases below, and the platform's reason then shows on the last screen, from where the action has to be opened again:

- a date before a selected asset's own start;
- any past date when a selected asset is [usage-based](../../skills/rlm-business-apis/references/backdated-asset-lifecycle.md). The managed assets list stops this one before its confirmation.

Both actions were run in the browser as an administrator with a past date, today or a later one, Previous, the dialog closed on the confirmation, and a bundle with a usage-based component; what they stored was read back [Measured: 2026-12-27, 264, scratch, with only the two flows and their quick actions deployed].

## Renewal Quantity

**Components:** field `Asset.RLM_Renewal_Quantity__c`, field `Quote.RLM_Renewal_Quantity_Applied__c`, Flow `RLM_Apply_Renewal_Quantity` (Quote, after save, async after commit), Apex `RLM_ApplyRenewalQuantity`.

Revenue Cloud has no renewal quantity on the asset: a renewal proposes the asset's own quantity. Record the quantity the customer will renew at on the asset, ahead of time. When a renewal quote for it is priced (`CalculationStatus` becomes `CompletedWithPricing` and the quote's flag is still off), the flow runs `RLM_ApplyRenewalQuantity` after the save:

- For each line whose quote action is Renew, that is still at its asset's `CurrentQuantity`, and whose asset has a renewal quantity above 0 that differs from it, one Place Sales Transaction call per quote sets the line's quantity, with configuration Skip and pricing Force, so the changed lines are repriced. The flag is set afterwards, only if the call succeeded (Place Sales Transaction can commit the quote while a line fails, so the flag is not part of the call).
- Lines whose asset has no value keep the quantity the renewal gave them. Set the value on each bundle component that should change, not only on the root.
- A line at any other quantity is left as it is: a rep changed it, a value was already applied, or it is on a deep clone of a renewal quote whose quantities were changed. A line a rep set back to the asset's current quantity can't be told from an untouched one, so it does change.
- `CurrentQuantity` is the asset's quantity today, while the renewal proposes its quantity at the renewal start. If the two differ (for example an amendment dated between today and the renewal start), no line matches: the quote's flag is set and the renewal quantity is never applied, so edit the line on the quote. This follows from the field's meaning and was not measured.
- The flag is set even when nothing differs, so the flow runs once per quote. Clearing it on a priced quote runs the flow again right after that save, but only lines still at their asset's current quantity change; edit the others on the quote. A quote with no Renew lines is left alone.
- Measured only on a build with estimated tax off (the default), where `CompletedWithPricing` is the end state. With `quote_est_tax` on, tax is still running at that status, and how the step behaves then was not measured.
- If Place Sales Transaction returns an error or throws, the quote's flag stays off, so its next pricing tries again, and the class records the error in that quote's action result rather than stopping the batch, but the flow does not read the result, so the failure is silent: no failed flow run, no error email, nothing on the quote. The only sign is that the quote's flag stays off. A governor-limit error can't be caught and fails the whole batch. No failed call was measured.
- The asset's value is not cleared when it is applied, since a second renewal quote for the same asset should get it too. It therefore applies again at the asset's next renewal: clear it once the renewal is done. The field's help text says the same.

Verified live (264, ent-sb0 build, 2026-11-30): a component asset at quantity 100 with Renewal Quantity 50 renewed at 50, repriced from 4,500 to 2,250; the other lines, with no value, kept their quantities; the flag was set.

**Who it runs as.** The flow runs as the user whose change priced the renewal quote, and the class reads and writes in user mode. That user needs permission set `RLM_AssetLifecycleActions`; the build gives it to the running user only. It is deliberately not given to the `personas` sales rep: on a persona build Asset is Read/Write org-wide and the rep can edit assets, so with the set one rep could set Renewal Quantity on another rep's asset and change that rep's renewal quote, which Opportunity sharing (Private) otherwise keeps from them. Give the set only to users who should decide renewal quantities. Without it the step returns an error and changes nothing: the quote keeps the renewal's quantities and its flag stays off, with no message on the quote (measured: the step ran for an admin without the set and left the quote as it was).

## Permission set

`RLM_AssetLifecycleActions` grants read and edit on the two fields (deployed through the Metadata API, so no profile has them), class access to `RLM_ApplyRenewalQuantity`, and Asset read with the Account and Contact read the platform requires for it. The actions otherwise run with the user's own access to quotes and the amend and renew actions.

Amend Assets and Add Filtered Assets need no set of this bundle. They list assets by `Asset.CurrentQuantity`, so a user who is not an administrator needs read on it, which `RLM_RenewalQuotes` (`unpackaged/post_utils`) grants; the `personas` sales rep has that set. With it that user ran both to a saved quote [Measured: 2026-12-27, 264, scratch, with only the two flows and their quick actions deployed].

## Components

| Component | Purpose |
|-----------|---------|
| Flow `RLM_AmendFromOpportunity` + QuickAction `Opportunity.RLM_AmendFromOpportunity` | Amend Assets |
| Flow `RLM_AddFilteredAssets` + QuickAction `Quote.RLM_AddFilteredAssets` | Add Filtered Assets |
| Field `Asset.RLM_Renewal_Quantity__c` | The quantity to renew at; blank renews at the current quantity |
| Field `Quote.RLM_Renewal_Quantity_Applied__c` | Set once the renewal quantities were applied to the quote |
| Flow `RLM_Apply_Renewal_Quantity` | Async after-save Quote flow that calls the class once per priced renewal quote |
| Apex `RLM_ApplyRenewalQuantity` + `RLM_ApplyRenewalQuantityTest` | The invocable that applies the quantities |
| Permission set `RLM_AssetLifecycleActions` | See above |

Amend Assets (`RLM_AmendFromOpportunity`) uses the quote redirect component from `post_utils`, so this bundle also needs `utils` on (the default): with it off, the deploy fails naming `c:rlmQuoteRedirect`. `prepare_quantumbit` deploys `post_utils` first. On the pages, the patches place Amend Assets and Add Filtered Assets after actions the `utils` patches insert.
