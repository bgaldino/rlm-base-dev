# Contract Record Behaviors

Read this when a contract record, its roles or its signature status does something a builder
did not expect. Parent: [salesforce-contracts](../SKILL.md). Facts tagged `[Platform behaviour,
traced]` come from reading the 264 platform source and were not run.

## ContractContactRole

- Fields on a 264 org: `ContractId`, `ContactId`, `Role`, `IsPrimary` and system fields. The entity is not
  customizable, not Apex-triggerable and not workflow-enabled, so it takes no custom fields, triggers or
  record-triggered automation; the sales-side `OpportunityContactRole` is customizable and triggerable
  [Measured: 2026-11-26, 264 (USA796), ent-sb0 harness build]. If a model needs extra attributes per role (a lease role with its
  own access, say), keep them on a custom object related to the role's Contract and Contact.
- One contact can hold several roles on one contract: each is its own record. Contract, Contact and Role form
  the unique key [Open: the `ContractContactRole` object reference is not in the 264 snapshot; unique key not run].
- [Open: community users can create role records only through the API; not run.]
- There is no `ContractContactRelationship` object: an `EntityDefinition` query for `Contract%Relationship%` and `ContractContact%` returned only `ContractContactRole` [Measured: 2026-11-26, 264 (USA796), ent-sb0 harness build].

## E-signature status mapping

The Update Envelope Status action maps the envelope's final status to a contract state. Completed to Signed and Declined
to Signature Declined are in [Help: `ind.sf_contracts_default_contract_states_and_predefined_contract_actions_relationship`];
the Voided row is not in that article (only Revoke Signature returns a contract to Negotiating there):

| Envelope | Contract state |
|---|---|
| Completed | Signed |
| Declined | Signature Declined |
| Voided, whatever the reason | Negotiating [Platform behaviour, traced] |

An expired envelope is a void (its status changes to Voided) [Help: `ind.sf_contracts_default_electronic_signature_envelope_configurations_for_contracts`],
so the contract returns to Negotiating, not Contract Expired; the only path to Contract Expired is system expiration from
Activated [Help: `ind.sf_contracts_default_contract_states_and_predefined_contract_actions_relationship`, state transitions table]. On void the updater copies DocuSign's reason into `DocumentEnvelope.FinalStatusReason`
(a string) [Platform behaviour, traced]. `DocumentEnvelope.Status` values on a 264 org: Sent, Delivered, Declined, Voided,
Completed [Measured: 2026-11-26, 264 (USA796), ent-sb0 harness build]. There is no setting to change the target state [Platform behaviour, traced].
To separate expiry from a revocation, add a state and a transition and a flow keyed on `FinalStatusReason`
([content-and-migration.md](content-and-migration.md)) [Open: not built; whether a record-triggered flow on `DocumentEnvelope`
fires and whether the second status change in the same transaction is accepted. The object is customizable and Apex-triggerable
on a 264 org (measured); flow support is not].

## Quote-to-contract start date

`createContract`, called by the quote-to-contract flow override in Revenue Settings, defaults `StartDate` to the GMT calendar
date, not the user's or the org's. For a user east of UTC in the early hours the default is yesterday. The start date is the
earliest line start only when that is earlier than the GMT date [Measured: 2026-12-26, 264, ent-mfg scratch]. `StartDate`
stays editable on a Draft contract and `EndDate` recalculates when `ContractTerm` is set [Platform behaviour, traced]. To default to local
time, clone the quote-to-contract flow and correct the date after the action [Open: not built; whether a before-save flow on
Contract fires for `createContract` inserts].

## Quote state after contract creation

Creating a contract from a quote modifies the quote and all its lines in the same second and sets
`Quote.ValidationResult` to `TransactionIncomplete`, while `CalculationStatus` stays `CompletedWithPricing`.
Create Order then refuses the quote ("We couldn't create the order because the prices aren't updated. Click Reprice
All and try again."), and the quote page shows "The prices aren't up to date or the validation isn't complete."
One Force reprice (Place Sales Transaction, `pricingPref` Force, `configurationMethod` Skip) sets `ValidationResult`
to null, after which a single order creation from the quote succeeds. Reprice and wait on `ValidationResult`, not
only `CalculationStatus`, before ordering a quote that has a contract
[Measured: 2026-11-28, 264, scratch org built from main]. The same field on Order gates large-deal order activation:
[troubleshooting: large-deal-preprocess-reference](../../troubleshooting/references/large-deal-preprocess-reference.md).

## Order contract flow ships Draft

[Repo: force-app/main/default/flows/RLM_Order_Contract_Creation_and_Association.flow-meta.xml] is a
record-triggered after-save flow on Order (Update). Its entry filter fires when the order has no `ContractId`
and the prior `StatusCode` was not Activated. It reads the contract information (term, end date, action and
subscription counts) and skips orders with no subscriptions or with no new or renew actions, so amend-only
orders are skipped. Otherwise it creates a Contract (from the quote's opportunity when there is one),
activates it, links it to the order and adds an Application Usage Assignment. A failed contract-information
read ends in a Custom Error that rolls back the order save.

It ships `<status>Draft</status>`, and nothing in the build activates it ([Repo: cumulusci.yml] has no step
for it). It was Active until a bulk 2025-08-29 commit (a2c3d4e5f) set it to Draft with no recorded reason. A
built org therefore gets no contract from this flow on order activation. Do not activate it without the checks
below.

[Open: whether the flow is safe to activate. Control: on a disposable scratch org, activate it and confirm (1)
a Contract is created and linked on an order's Draft to Activated change, (2) a bulk save of several orders
creates one contract each with no governor error, (3) the Custom Error path blocks the save when the
contract-information read fails, and (4) order activation, including large-deal orders, still completes.]

## Asset Contract Relationship and contract creation gates

- ACR creation at activation: an Asset Contract Relationship is created only when the contract carries an
  AppUsageAssignment for RevenueLifecycleManagement; without it the assets are created and no ACR is.
  [Measured: 2026-12-15 to 2026-12-16, 264.15.3, ent-r1 harness build]
- `createContract` from an order, including with `NET_UNIT_PRICE_ONLY`, creates no ContractItemPrice; from the
  quote with that pricing method every product is priced. An order already linked to a contract is refused
  ("The record is already related to a contract"). [Measured: 2026-12-15 to 2026-12-16, 264.15.3, ent-r1 harness build]
- A contract made by `createContract` carries its AppUsageAssignment from creation. Setting `Order.ContractId` to
  such a contract on a Draft order, then activating, created the Asset Contract Relationship for the new asset,
  so setting the field directly needs no separate AppUsageAssignment step when the contract came from
  `createContract`. [Measured: 2026-12-18, 264.15.6 (USA1016), ent-r1 harness build]
  Read-back: wait for the order `Status` to be Activated and the asset to exist, then
  `SELECT AssetId, ContractId FROM AssetContractRelationship WHERE AssetId IN ('<asset>')`; expect one row per new
  asset pointing at the contract (it returned the one row, the contract used). [Measured: 2026-12-18, 264.15.6 (USA1016), ent-r1 harness build]
- `createContract` from a quote with `CONTRACT_HEADER_ONLY` sets `Quote.ContractId` to the new contract; its
  start date follows [Quote-to-contract start date](#quote-to-contract-start-date). On a bare `createContract` call,
  `SourceQuoteId`, `ContractTerm`, `RenewalTerm2` and `RenewalTermUnit` stay null. [Measured: 2026-12-18, 264.15.6 (USA1016), ent-r1 harness build]
  `SourceQuoteId` can differ by user: elsewhere the action filled it for an administrator with edit on the field, and
  not for a sales representative without it [Measured: 2026-12-26, 264, ent-mfg scratch]. With edit on the field it was
  filled for that representative too. [Measured: 2026-12-27, 264, ent-mfg scratch]
  The shipped `RLM_CreateContractFromQuote` flow sets `RenewalTerm2` (from `RenewalTermFormula`) and
  `RenewalTermUnit` [Repo: `unpackaged/post_utils/flows/RLM_CreateContractFromQuote.flow-meta.xml`:669-679]; it is the repo's way of getting a renewal term on the contract, which
  [`renewal-asset-creation`](../../renewal-asset-creation/SKILL.md) rule 6 needs.
- `createOrdersFromQuote` takes `quoteId`, `quoteLineItemIds`, `orderCreationMethod` and `orderCreationParameters`
  (which carries only `splitFieldName`); it has no date input; how the order's `EffectiveDate` is set is in
  [`asset-lifecycle-changes/references/verification.md`](../../asset-lifecycle-changes/references/verification.md) step 4
  [Platform behaviour, traced].
  A call without `orderCreationMethod` succeeded. [Measured: 2026-12-18, 264.15.6 (USA1016), ent-r1 harness build]
- Setting `Order.ContractId` directly to a contract from a bare `createContract` leaves the asset's `RenewalTerm`
  null, and so did a contract carrying `RenewalTerm2` 1 and unit Annual before activation
  [Measured: 2026-12-18, 264.15.6 (USA1016), ent-r1 harness build]. `initiateRenewal` on such an asset fails
  unless the contract carries `RenewalTerm2` (the renewal then succeeded with the asset still null) or the asset is given its own values; the check is skipped for co-term contracts (rule 6 of
  [`renewal-asset-creation`](../../renewal-asset-creation/SKILL.md)); use the flow above to get `RenewalTerm2` on the contract. An order given a
  contract directly also made assets and no renewal Opportunity
  ([`cancel-swap-and-linking.md`](../../asset-lifecycle-changes/references/cancel-swap-and-linking.md)).
- A contract is not an input to order creation: `createOrdersFromQuote` takes no contract id (trace above), and the
  Draft order above existed before `Order.ContractId` was set on it. Contract before order is a build pattern, not a
  platform rule; the activation requirements on a contract-linked order are in
  [`cancel-swap-and-linking.md`](../../asset-lifecycle-changes/references/cancel-swap-and-linking.md).
- `Contract.RenewalTermUnit` and `Asset.RenewalTermUnit` hold the same values: Months, Quarterly, Semi-Annual,
  Weekly, Annual; the dev guide documents Annual and Months only, so this list goes beyond it. [Measured: 2026-12-18, 264.15.6 (USA1016), ent-r1 harness build]
- `syncQuoteOpportunity` is listed under `/services/data/v68.0/actions/standard` and is callable over REST; on a quote
  with no opportunity it returns "We couldn't find any opportunity associated with" the quote. [Measured: 2026-12-18, 264.15.6 (USA1016), ent-r1 harness build]
- Both create paths stamp today's date as the start date, except for a quote with an earlier line start
  ([Quote-to-contract start date](#quote-to-contract-start-date)). Cheapest route to a chosen date: create the contract
  header-only, set the dates, add item prices, then activate. [Measured: 2026-12-15 to 2026-12-16, 264.15.3, ent-r1 harness build]

## Locks on an activated contract

[Measured: 2026-12-15 to 2026-12-16, 264.15.3, ent-r1 harness build]
- Start date: movable on a bare activated contract. Refused with a linked order ("You can't change a contract
  start date when the contract has active orders.", a Draft order counts) and with an ACR ("...has asset contract
  relationships defined."). With item prices a later date is refused and an earlier one succeeds.
- End date (ContractTerm, auto-calculated end): later succeeds; earlier than the item-price end is refused
  ("Enter a contract term that's associated with a related child contract item price or price adjustment
  schedule containing a valid end date."); earlier than an ACR end is refused ("End Date cannot be earlier than
  End date of related Asset Contract Relationship records.").
- Status: any change from Activated is refused ("You can't change the contract status on an active contract."),
  including to Draft, Negotiating and Contract Terminated; the page has no Terminate action.
- An ACR cannot be re-pointed to another contract ("Contract cannot be changed.") and can be created only on an
  active contract ("...isn't active.").
- A Draft order's ContractId can be changed. On a Draft-status contract start can move earlier freely and later
  only until it passes an item price's start (price postponement error); order, asset and end-date checks do not
  run, but no ACR can be created on it.
- [Open: auto-calculate contract end off, and a custom Draft-category status value, not run (org-wide settings).]

