# Deep Clone of a Quote — Routes and What Carries Over

Read this before cloning a quote to start a new negotiation round, or before writing
automation that clones. Parent: [quote-negotiation-rounds](../SKILL.md).

## Routes

| Route | How | Notes |
|---|---|---|
| UI | **Deep Clone** action on the quote or order record page [Help: `ind.qocal_clone_quotes_and_orders`] | Needs **Clone Quotes and Orders** on in Revenue Settings and the action on the page. The setting controls only the UI action [Help: `ind.qocal_clone_quotes_and_orders`]. This repo's base quote page lists `DeepCloneAction` in its highlights-panel actions [Repo: `templates/flexipages/base/RLM_Quote_Record_Page.flexipage-meta.xml`], and the build sets `enableTransactionCloning` [Repo: `unpackaged/pre/1_settings/RevenueManagement.settings-meta.xml`] |
| Connect API | `POST /services/data/v68.0/connect/rev/sales-transaction/actions/clone` with `recordIds` (exactly one id) and `salesTransactionId` [Dev guide: `connect-resources-clone-sales-transaction`] | Clones a Quote, Order, QuoteLineItem, OrderItem, QuoteLineGroup or OrderItemGroup. Optional `options` (v65+): `recordTypeId` and `lineScope` [Dev guide: `connect-requests-clone-options-input`]. Works with the Revenue Settings toggle off [Help: `ind.qocal_clone_quotes_and_orders`] |
| Invocable action | `deepCloneSalesTransaction`, API 67.0+; documented input `options`, output `newRecordId` [Dev guide: `actions-obj-deep-clone-sales-transaction`] | Flow only: REST and Apex invocation are blocked by design, so a REST `Invalid Action Type: deepCloneSalesTransaction` and an absent `/actions/standard` entry (seen on a 264 scratch org [Measured: 2026-11-10, 264]) do not show that Flow lacks it. In a flow (API 67.0+) the measured input is `cloneOptions` and the outputs are `clonedRecordId`, `trackerId`, `trackerUrl` [Measured: 2026-12-15, 264.15.3 (USA1016), ent-r1 harness build]; see Flow, Apex and ARC clones below. Use the Connect API from REST or Apex |
| Line or group in the editor | Select a line and **Clone**, or a group and **Clone Group** [Help: `ind.qocal_clone_quotes_and_orders`] | Copies inside the same quote; not a new round |
| Repo Apex | `RLM_CloneSalesTransaction` (invocable Apex behind the MCP `cloneSalesTransaction` tool) [Repo: `unpackaged/post_mcp_custom/`] | Deployed by `deploy_post_mcp_custom`, part of the `prepare_mcp` flow; see `mcp-integration`. In Apex, `ConnectApi.CloneSalesTransactionConnect` is not visible unless `enableCoreCPQ` and `enableTransactionCloning` are on (`mcp-integration`), so the toggle is not UI-only for Apex callers: keep it on |

`/connect/pcm/deep-clone` is a different API: it clones a `Product2` and its related catalog
records, not a quote [Dev guide: `connect-resources-deep-clone`].

To clone a whole quote, pass the quote id as both `recordIds[0]` and `salesTransactionId`.
That is the form measured below; the dev guide's examples show a line id in `recordIds`.

## Response and completion

- The dev guide documents `{ requestId, salesTransactionId, success, errors }`, with
  `success` covering only the synchronous part and `requestId` for the async status
  [Dev guide: `connect-responses-clone-sales-transaction-output`].
- Measured on two whole-quote clones: the response also carried `trackerId` and
  `trackerUrl` (as the `ramped-quotes` skill also records for group clones); `requestId`, `trackerId` and `trackerUrl` were all null;
  `salesTransactionId` was the **new** quote's id. After the first clone, the new quote read
  `CalculationStatus = CompletedWithPricing` on the first query, about 5 seconds later
  [Measured: 2026-11-10, 264].
- `Quote.CalculationStatus` has `QueuedForClone`, `CloneInProgress` and `CloneFailed`
  values on 264 [Measured: 2026-11-10, 264, describe]. Before reading or changing a
  clone, poll until it is no longer in a clone or saving state. The `ramped-quotes`
  skill does the same for group clones.
- Limits: up to 6,000 records per transaction; for more than 1,000 lines, contact
  Salesforce to raise the limit. `ISCLONE()` is not supported for these clones, so
  formulas, validation rules and flows can't use it to detect a deep clone
  [Help: `ind.qocal_clone_quotes_and_orders`].

## What carries over

Documented [Help: `ind.qocal_clone_quotes_and_orders`]:

- Field values, related records from standard and custom objects, bundles, standalone
  and grouped lines, and the actions on lines.
- Group ramp schedules keep their structure, and amendment and renewal quotes keep their
  ramp and segment relationships. Amendment, renewal and cancellation quotes can be cloned.
- The clone is created in **Draft** status. Approval work items aren't copied.
- "To clone custom objects and custom fields, configure the context definition for the
  sales transaction"; custom child objects need `ParentReference` mapped to the parent
  record id. Measured below, custom header fields that no context plan mapped did not
  behave alike: `RLM_Payment_Terms__c` copied on the 2026-11-10 org, while on the 2026-11-12
  org a picklist came back as its default and a checkbox came back false.

Traced mechanism [Platform behaviour, traced]: all three routes (UI action, Connect API,
invocable) end in the same clone service. It does not copy the quote row. It builds a context
from the source through the context definition's quote mapping, sets `Status` to the first value
of the Status picklist (normally Draft) and appends ` Copy` to the name, translates the context
back to records through the same mapping (restricted fields removed), restores the related-quote,
related-quote-type and original-action-type fields from the source, and saves the result through
Place Sales Transaction. The mechanism therefore predicts that a quote or line
field carries over only if the active context definition maps it, and that an unmapped custom
header field comes back at its default (a picklist at its default value, a checkbox `false`)
whichever route you use. That matches the measured picklist and checkbox, but one
unmapped-looking field copied, unexplained by the repo's plans (see below), and the org's active definition was not
read, so treat this as the expected rule, not a guarantee
[Platform behaviour, traced in part]. To make a field carry, add it to the context definition
and its quote mapping, or set it on the new quote after the clone. Line-side
rewrites: the metering field is nulled, ramp and segment identifiers are regenerated (an
action line other than Add may keep the originals when a platform gate is open), the action
lookup is re-pointed to new actions, and foreign keys are re-pointed to the cloned records.
The clone code reviewed has no reference to an approval status or `IsSyncing` (a keyword
search of the clone module; the save through Place Sales Transaction was not traced)
[Platform behaviour, traced in part]. Not traced: the large (async)
transaction path, which may carry fields differently, and whether a mapped field that is
non-editable, formula or output-only is dropped.

Measured on one org, from a source quote with one group, two evergreen lines of one
product (line discounts 20% and 10%), one attribute row on the 20% line, synced to its
opportunity and with an approval submission in progress [Measured: 2026-11-10, 264]:

| Item | On the clone |
|---|---|
| `Name` | Source name plus ` Copy` |
| `Status` | `Draft`, for a source in `Draft` and for one in `Presented` |
| `OpportunityId` | Same opportunity |
| `IsSyncing` | `false`; the opportunity's `SyncedQuoteId` stayed on the source |
| Group | Recreated, same name; both lines in it |
| Lines | Same `Quantity`, `Discount`, `UnitPrice`, `ListPrice`, `NetUnitPrice`, `TotalPrice`, `StartDate`, `BillingFrequency` |
| Attributes | One row on **each** line: the source line without an attribute row got one, holding the product's default value |
| `RLM_Payment_Terms__c` (custom, editable by the user) | Copied |
| `RLM_Approval_Status__c` (custom, read-only to the user through `RLM_Approvals`) | Blank (source: `Pending`) |
| `RLM_Approval_Level__c` (roll-up of the line level) | Same value, from the cloned lines |
| `Description`, `ExpirationDate` | Blank (source: set); blank again on another org [Measured: 2026-11-17, 264, scratch] |
| `ApprovalSubmission`, `ApprovalWorkItem` | None |
| `RelatedQuoteId` | Blank |

Measured again on a second org, cloning whole quotes of a multi-line deal with the
Connect API [Measured: 2026-11-12, 264]:

| Item | On the clone |
|---|---|
| A custom header picklist that no context plan mapped | The picklist's **default**, not the source's value. A source already holding the default looked as if it copied |
| A custom header checkbox that no context plan mapped (the internal-round flag) | `false` (source: `true`); on another org `false` again on a clone and on a clone of that clone [Measured: 2026-11-17, 264, scratch] |
| Two custom header fields the rounds compared (mapped in the context plan), and `StartDate` | Same as the source; the two custom fields held their defaults on every source, so this run doesn't show whether they copy |
| `RLM_Payment_Terms__c` | Same as the source, but every source held `Net 30`, the picklist default, so this run doesn't show whether it copies |
| Line `Discount` and a custom line field mapped in the context definition | Copied on every line |

A Connect deep clone of a configurable-bundle quote whose component quantities come from root
attribute answers carried every component line, its quantity, its line `Discount`, a mapped
custom line field and the root answers, on three clones [Measured: 2026-11-12, 264, scratch; one org].
Static and nested bundles were not measured.

Not measured: price adjustments other than the line `Discount` field (the source had no
`QuoteLinePriceAdjustment` rows), ramp segments, header discounts, custom child
objects, orders. `RLM_Payment_Terms__c` copied on the 2026-11-10 org although no context plan
maps it in this repo (one field copied, unexplained by the repo's plans); the org's active
definition was not read, so a mapping there is the first thing to check. On the second org
every source held its default, so that run doesn't tell. A custom picklist and a custom checkbox did not copy, nor did two
editable standard fields; the traced rule above explains these when the definition does not map
them. The mapped fields on the 2026-11-12 org held their defaults, so that run doesn't test
mapping. After each clone, compare every header field a round depends on with the source and
write back the ones that differ ([SKILL.md](../SKILL.md) → Validation Checks).

## Flow, Apex and ARC clones

[Measured: 2026-12-15, 264.15.3 (USA1016), ent-r1 harness build] unless tagged otherwise.

- **Invocable and Flow.** The documented names differ from the code: the Flow action takes `cloneOptions` and
  returns `clonedRecordId` (plus `trackerId`, `trackerUrl`), not `options` and `newRecordId`. A flow using it
  must be saved at API 67.0 or later (66.0 is refused at deploy). It needs `enableCoreCPQ` and
  `enableTransactionCloning`, but the action can be absent from `/actions/standard` even with both on, and that list cannot
  tell you whether Flow supports it. Check in Flow Builder on the target org, or deploy a minimal flow at API 67.0+, before building on it. REST and Apex invocation of this standard invocable
  action are blocked [Platform behaviour, traced: invocable blocklist]; only the Flow route is open for it. The
  Connect clone endpoint is a separate surface (`../../rlm-business-apis/references/measured-api-recipes.md`).
- **Ramp segments.** The Flow action's `cloneOptions` exposes only `recordTypeId`; without `lineScope` the
  processor fails (`CloneLineOptionsNotProvided`; open defect). Use the Apex route below.
- **Apex route.** `ConnectApi.CloneSalesTransactionConnect.cloneSalesTransaction` clones a whole quote or a
  ramp segment in process (no callout, no credentials), and an Apex class starting a flow through
  `Flow.Interview` also works. The ConnectApi class is undocumented in Help. A thin `@InvocableMethod` wrapper
  (record id, sales transaction id, `lineScope` as text) lets a flow clone ramp segments; the repo's
  `RLM_CloneSalesTransaction` is the same pattern. Both settings above must be on.
- **ARC matrix.** Amendment, renewal and ramped renewal quotes clone with quote actions, asset links and
  ramp ids kept; an ordered amendment clone acts on the original asset. Ramp preservation depends on a ramp
  hardening gate that was open on the measured pod; the all-org default is not established. A large-deal
  source of those kinds is blocked [Platform behaviour, traced].
- **Recipients.** Quote line item recipients are copied as new, clone-owned rows (components inherit the root's
  recipient); the old `FIELD_INTEGRITY_EXCEPTION` was fixed in 262.
- **Inactive products.** A line whose product or price book entry is inactive fails the clone and leaves a
  header named "... Copy" with no lines [Measured: 2026-12-16, 264.15.x (USA1016), ent-r1 harness build].
  A product added after the last decision table refresh gives `ProductDetailsNotFound` until the price book
  entry table is refreshed (`decision-tables`).

## Relating a clone to its source

- No documented field records "cloned from". `Quote.RelatedQuoteId` exists but is neither
  createable nor updateable, its type picklist `RelatedQuoteType` holds only
  `TransferQuote`, and a clone leaves it blank [Measured: 2026-11-10, 264, describe and run].
- What a clone does keep is the opportunity, so the opportunity is the natural parent of
  every round. Rename each clone to its round as soon as it settles: rounds sort by name and read in list views.

## Starting round 1: creating a quote from an opportunity (the deal)

[Measured: 2026-11-26, 264 (USA796), ent-sb0 harness build]
- The **Create quote from deal** path copies the opportunity's **one-time** products only, flattened (no bundle structure) and
  with no attributes, after the Quote save. Recurring or bundled products are not copied.
- Inserting a Quote through the API or a flow copies nothing from the opportunity; the repo's New Quote action
  creates a quote with no lines (its prefills are in [The repo's Opportunity New Quote
  action](#the-repos-opportunity-new-quote-action)).
- The UI clone and the Connect clone copy the full structure (bundle relationships and attributes), so for a deal that
  has bundles, start the first round from the UI or Connect clone of a seeded quote, not from the deal copy.
- **Start Sync** is UI-only: REST cannot call the standard sync action (use `syncQuoteOpportunity`, [SKILL.md](../SKILL.md) → Quick Rule 6).
- [Open: Stop Sync reportedly keeps the opportunity products and clears only their quote-line links; not measured here.]

### The repo's Opportunity New Quote action

The action is a Flow quick action (`New Quote`) that runs the `RLM_Create_New_Quote` screen flow
[Repo: `force-app/main/default/quickActions/Opportunity.RLM_New_Quote.quickAction-meta.xml`]
[Repo: `force-app/main/default/flows/RLM_Create_New_Quote.flow-meta.xml`]. The screen asks for Opportunity
Name, Quote Name, Start Date and Expiration Date; the Opportunity Name input is not written to the quote, and
the account comes from the opportunity, not from the screen's Account field. The flow then creates the Quote
with `Name` from Quote Name, the opportunity, the account as `QuoteAccountId`, an arbitrary Contact on the
account (first returned, no sort) as `ContactId` and `BillToContactId` with that contact's email and phone,
the account's billing and shipping address, `StartDate`, `ExpirationDate`, `RLM_TermMonths__c` = 12 and
`CurrencyIsoCode`. It does not open the new quote, and the prefills are fixed in the flow, so change the flow
to prefill more [Repo: `force-app/main/default/flows/RLM_Create_New_Quote.flow-meta.xml`]. The PRM bundle
ships a variant that sets `PartnerAccountId` to the account's primary reseller and
`RLM_Distributor_Account__c` to that reseller's primary distributor [Repo:
`unpackaged/post_prm_pricing/flows/RLM_Create_New_Quote.flow-meta.xml`]; the two are otherwise identical.
That variant runs with the user's own access, so its user needs `RLM_PRM_QuoteCreation` or `RLM_PRM_Pricing`
[Repo: `unpackaged/post_prm_pricing/README.md`]. When a quote can't be created, both show the reason.
[Open: whether Quote is offered as the target object of a standard Create a Record action on Opportunity.
Check Setup > Object Manager > Opportunity > Buttons, Links, and Actions > New Action, with Contact or Case as
the control; no Help article settles it.]
