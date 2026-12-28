# Asset Lifecycle Actions

Opt-in actions for changing sold assets, deployed by `deploy_post_asset_lifecycle_actions` at the end of `prepare_quantumbit` when both `quantumbit` and `asset_lifecycle_actions` are on. `asset_lifecycle_actions` is off by default, so a default build ships none of this. Each one covers something the standard UI does not (the Asset-record actions fill the gap of acting from the asset's own page, with a choice of opportunity, rather than from the Managed Asset Viewer); the gap and the measurements behind it are in the VOC batch evidence (todo 451) and todo 565.

| Action | Where | What it does |
|--------|-------|--------------|
| **Amend Assets** | Opportunity record page | Amends root assets into a quote linked to that opportunity |
| **Add Filtered Assets** | Quote record page | Adds the account's assets that can still be amended, and only those, to the quote |
| **Amend Asset**, **Renew Asset**, **Cancel Asset** | Asset record page (root assets) | Each creates an amendment, renewal or cancellation quote for the asset being viewed |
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

## Amend, Renew and Cancel on the Asset record

**Entry points:** QuickActions `Asset.RLM_AmendAsset`, `Asset.RLM_RenewAsset`, `Asset.RLM_CancelAsset` → Flows `RLM_AmendAsset`, `RLM_RenewAsset`, `RLM_CancelAsset` → standard actions Initiate Amendment, Initiate Renewal, Initiate Cancellation.

Three small screen flows, one per action, each run from the asset's own record page. Each reads the asset, asks for its inputs, calls the standard action with output Quote and opens the quote with the quote redirect component. Pricing is left at the default, so the quote is priced on creation.

| Flow | Inputs | Action input set |
|------|--------|------------------|
| `RLM_AmendAsset` | Start date (default today), quantity change (default 0) | `amendStartDate`, `quantityChange` |
| `RLM_RenewAsset` | Optional start date, optional end date | `renewStartDate`, `renewEndDate` (blank passes null) |
| `RLM_CancelAsset` | Cancellation date (default today) | `cancelStartDate` |

Each also offers an optional **Opportunity**: the open opportunities of the asset's account. Leave it blank to follow the org's Create Quotes Without Opportunity setting.

- **The sales rep persona can run all three**, also on an asset someone else owns. The screens show the asset's `CurrentQuantity`, which `RLM_RenewalQuotes` (`unpackaged/post_utils`) lets that user read; a user without read on it gets the error screen. As the rep, each button made a priced quote in the rep's name, for a plain product and for one configured with an answer other than its default, which every quote kept [Measured: 2026-12-28, 264, scratch org, with only the three flows and quick actions of this bundle deployed]. The screens offer that user only opportunities the user can see: a renewal opportunity belongs to the user whose order activation created it, so [hand it over first](../../skills/troubleshooting/references/permissions-and-context-errors.md#the-sales-rep-does-not-see-a-renewal-opportunity). The rep [cannot activate the order](../../skills/troubleshooting/references/permissions-and-context-errors.md#the-sales-rep-cannot-activate-an-order-or-open-a-service-contract) made from such a quote.
- **An org built earlier may need two things redeployed before the rep can use the three buttons**: `RLM_RenewalQuotes`, for the read above, and, where `constraints` is on, the classes and triggers of `unpackaged/post_constraints`. With the first alone, the buttons opened for the rep but made no quote; the last screen said "No such column 'RLM_ConstraintEngineNodeStatus__c' on entity 'AssetActionSource'", because the org's older `RLM_QuoteItemTrigger` read that field as the user. With both, the buttons made their quotes [Measured: 2026-12-28, 264, scratch org].
- **Root assets only.** The platform amends, renews and cancels top-level assets; a component alone is refused. The flexipage patch places the three actions first in the Asset page's highlights panel, after Edit, each with a visibility rule that the parent asset's name is blank (`Record.Parent.Name` equal to nothing), so they show on a root asset and not on a component. For a user who cannot read the parent asset this was not measured.
- **A past date asks first.** With a date before today, each flow shows a confirmation screen that says what it does to billing, in the words of the managed assets list. Previous goes back to the date.
- **A renewal that starts before the term is over asks first too.** Such a quote refunds the rest of the term from the start date and charges the new one. This holds for an expired asset as well, for the days that overlap. The Renew screen shows the last day of the current term, which includes any renewal already activated; a start date up to and including that day counts as early. The day is the GMT day the platform stores.
- **Do not count on a refusal for an asset already renewed.** A termed asset was renewed again (table below). An earlier run on another org refused it, and a usage-based asset with an activated renewal to come is refused ([Renewal stacking](../../skills/asset-lifecycle-changes/references/cancel-swap-and-linking.md#linking-a-renewal-or-amendment), [usage](../../skills/asset-lifecycle-changes/references/amendments-and-attributes.md)). Where it is accepted, without dates the quote is for the term after the renewed one; with a start date inside the renewed term the early-renewal confirmation shows. A renewal quote whose order is not activated yet has not changed the asset, so nothing on the screen tells you of it.
- **An expired asset needs a start date**, and the Renew screen says so. With the Billing license a usage-based one renews only from the day after its term ended. Its current quantity is 0, so the screen leaves that out; the quote proposes the quantity of its last period. Without a start date the platform refuses with "Select Override Renewal Term to renew expired or future-dated assets.", a control this screen does not have: enter a start date. The message also names assets whose term has not started; that case was not run.
- **A cancelled asset cannot be renewed.** The Renew screen does not detect it: it shows the last day before the cancellation as the end of the term, and says beside it, before and after that day, that a cancelled asset cannot be renewed. The platform refuses the renewal: "We couldn't renew the asset because it's already been canceled." No quote was made, for a termed asset cancelled from a future date and for one whose cancellation date had passed, even with a start date typed [Measured: 2026-12-28, 264, scratch org]. Sell the product again as a new asset.
- **One usage-based component decides for the whole bundle.** On an org with the Billing license, an amendment or a cancellation with a past date, and an early renewal, were refused for a bundle that contains one; the message starts with that component's record id, not the bundle's. A renewal without dates was accepted [Measured: 2026-12-28, 264, scratch org].
- **An asset with no end date has no term to renew.** The screen says so, and the quote made for a single evergreen asset holds a No Change line. A root without an end date whose components have one was not run.
- **An asset sold on a contract** can have a blank Renewal Term and Renewal Term Unit; a renewal is refused until both are set on the asset. The flow has no contract input.
- What the platform refuses is shown as its own message on the flow's last screen. The flows check nothing else.
- The renewal quote proposes the asset's own quantity. If the asset has a [Renewal Quantity](#renewal-quantity), it is applied to the quote's line after the quote is priced, so the quantity can change shortly after the quote opens. For an expired asset it is not expected to apply: see [Renewal Quantity](#renewal-quantity). The Renew screen does not show it.
- An end date needs a start date; the screen stops an end date alone.
- The default for "today" is the running user's date; an asset created today in a Pacific org can show a Lifecycle Start of the previous evening, so a start date before the asset's own start is refused.
- Do not reprice a renewal or cancellation quote after its order is activated.

Each run in this table went through the screens as an administrator, and the quotes were read back [Measured: 2026-12-27, 264, scratch org]. The assets: one product alone, a bundle of a root and four components, an evergreen asset and a usage asset.

| Run | Result |
|-----|--------|
| Amend, today, quantity +1 or +2, on each of the four | Priced draft quote with an Amend line for the change; a component whose quantity does not follow the root's gets a No Change line |
| Renew, both dates blank, single asset and bundle | Priced draft quote starting the day after the term ends, for one year |
| Renew, evergreen asset, with and without a start date | Quote of 0 with a No Change line |
| Renew, start inside the term | Confirmation, then a priced draft quote that refunds the unused part. On the usage asset the platform refused it: "Early renewal for usage-based assets on the org with the Agentforce Revenue Management Billing license aren't supported." |
| Renew, start on the last day of the term, and the day after | The last day asks; the day after does not |
| Renew, asset expired | Refused without a start date; with a past one, confirmation and a priced draft quote; one inside the old term refunded the overlapping days |
| Renew again, one termed product, after the first renewal's order was activated | No refusal: without dates, a quote for the year after; with a start inside the renewed year, the early-renewal confirmation |
| Renew, end date only | Stopped on the screen: "Enter a renewal start date when you set an end date." |
| Cancel, today, on each of the four | Priced draft quote with Cancel lines at negative quantities, components included |
| Amend and Cancel, date in the past | Confirmation, then a priced draft quote from that date. On the usage asset the platform refused the cancellation: "Operations with dates in the past aren't supported for usage-based products." |
| Amend outside the lifecycle, or to below zero | Refused with the platform's reason |
| Each action with an opportunity chosen | The quote is linked to it |

After each successful run the quote opened by itself. Not run: a renewal with a Renewal Quantity on the asset through these buttons, and the billing effect of a backdated quote once ordered.

The shared shape (read asset, input screen, date check, standard action, redirect, fault screen) is meant to be copied for further actions such as swap or rollback; none is built here.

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
- `CurrentQuantity` is the asset's quantity today, while the renewal proposes its quantity at the renewal start. If the two differ (an amendment dated between today and the renewal start, or an expired asset, whose quantity today is 0), no line matches: the quote's flag is set and the renewal quantity is never applied, so edit the line on the quote. This follows from the field's meaning and was not measured.
- The flag is set even when nothing differs, so the flow runs once per quote. Clearing it on a priced quote runs the flow again right after that save, but only lines still at their asset's current quantity change; edit the others on the quote. A quote with no Renew lines is left alone.
- Measured only on a build with estimated tax off (the default), where `CompletedWithPricing` is the end state. With `quote_est_tax` on, tax is still running at that status, and how the step behaves then was not measured.
- If Place Sales Transaction returns an error or throws, the quote's flag stays off, so its next pricing tries again, and the class records the error in that quote's action result rather than stopping the batch, but the flow does not read the result, so the failure is silent: no failed flow run, no error email, nothing on the quote. The only sign is that the quote's flag stays off. A governor-limit error can't be caught and fails the whole batch. No failed call was measured.
- The asset's value is not cleared when it is applied, since a second renewal quote for the same asset should get it too. It therefore applies again at the asset's next renewal: clear it once the renewal is done. The field's help text says the same.

Verified live (264, ent-sb0 build, 2026-11-30): a component asset at quantity 100 with Renewal Quantity 50 renewed at 50, repriced from 4,500 to 2,250; the other lines, with no value, kept their quantities; the flag was set.

**Who it runs as.** The flow runs as the user whose change priced the renewal quote, and the class reads and writes in user mode. That user needs permission set `RLM_AssetLifecycleActions`; the build gives it to the running user only. It is deliberately not given to the `personas` sales rep: on a persona build Asset is Read/Write org-wide and the rep can edit assets, so with the set one rep could set Renewal Quantity on another rep's asset and change that rep's renewal quote, which Opportunity sharing (Private) otherwise keeps from them. Give the set only to users who should decide renewal quantities. Without it the step returns an error and changes nothing: the quote keeps the renewal's quantities and its flag stays off, with no message on the quote (measured: the step ran for an admin without the set and left the quote as it was).

## Permission set

`RLM_AssetLifecycleActions` grants read and edit on the two fields (deployed through the Metadata API, so no profile has them), class access to `RLM_ApplyRenewalQuantity`, and Asset read with the Account and Contact read the platform requires for it. The actions otherwise run with the user's own access to quotes and the amend, renew and cancel actions.

None of the quick actions needs a set of this bundle. All five read `Asset.CurrentQuantity`, so a user who is not an administrator needs read on it, which `RLM_RenewalQuotes` (`unpackaged/post_utils`) grants; the `personas` sales rep has that set. With it that user ran Amend Assets and Add Filtered Assets to a saved quote [Measured: 2026-12-27, 264, scratch, with only the two flows and their quick actions deployed], and the three on the Asset record too ([above](#amend-renew-and-cancel-on-the-asset-record)).

## Components

| Component | Purpose |
|-----------|---------|
| Flow `RLM_AmendFromOpportunity` + QuickAction `Opportunity.RLM_AmendFromOpportunity` | Amend Assets |
| Flow `RLM_AddFilteredAssets` + QuickAction `Quote.RLM_AddFilteredAssets` | Add Filtered Assets |
| Flows `RLM_AmendAsset`, `RLM_RenewAsset`, `RLM_CancelAsset` + QuickActions `Asset.RLM_AmendAsset`, `Asset.RLM_RenewAsset`, `Asset.RLM_CancelAsset` | Amend, Renew and Cancel from the Asset record |
| Field `Asset.RLM_Renewal_Quantity__c` | The quantity to renew at; blank renews at the current quantity |
| Field `Quote.RLM_Renewal_Quantity_Applied__c` | Set once the renewal quantities were applied to the quote |
| Flow `RLM_Apply_Renewal_Quantity` | Async after-save Quote flow that calls the class once per priced renewal quote |
| Apex `RLM_ApplyRenewalQuantity` + `RLM_ApplyRenewalQuantityTest` | The invocable that applies the quantities |
| Permission set `RLM_AssetLifecycleActions` | See above |

Amend Assets (`RLM_AmendFromOpportunity`) and the three Asset flows use the quote redirect component from `post_utils`, so this bundle also needs `utils` on (the default): with it off, the deploy fails naming `c:rlmQuoteRedirect`. `prepare_quantumbit` deploys `post_utils` first. On the pages, the patches place Amend Assets and Add Filtered Assets after actions the `utils` patches insert.
